# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A state question whose probe command exits non-zero, on both surfaces.

A router stage that runs a command before it decides (the state-question
guard; the semantic stage by the same code) takes a failed run as no answer:
it returns handled=False with no tool call, the ladder row says the command
selector resolved no read-only command, and the turn falls to the model, so
the answer carries none of the probe's own result.

THE TEST THAT FINDS THIS CLASS: "list the printers" with lpstat -p failing as
it does on a machine with no printer, through the shipped ToolRegistry.execute
(only the tool's own body is stubbed), on the bus and the panel and on both
floors. Asserted: the probe ran; the glass path carries its execution; the
ladder row of the stage that ran it names the call; that row's reason does
not deny the command; the answer states the probe's own result.
"""
from __future__ import annotations

import dataclasses
import json

import pytest

import intergen.tests.test_both_surfaces_send_the_model_the_same_request as bs
from intergen.interfaces.types import ToolResult
from intergen.tools.run_command import RunCommandTool

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

PROBE_OUTPUT = "[stderr]\nlpstat: No destinations added.\n\n[exit code: 1]"
QUESTION = "list the printers"
state = bs.state


@pytest.fixture
def failing_probe(monkeypatch):
    ran = []

    def execute(self, arguments):
        ran.append(arguments.get("command"))
        names = {f.name for f in dataclasses.fields(ToolResult)}
        kw = dict(call_id="", name="run_command", content=PROBE_OUTPUT,
                  success=False)
        if "executed" in names:
            kw["executed"] = True
        if "exit_code" in names:
            kw["exit_code"] = 1
        return ToolResult(**kw)

    monkeypatch.setattr(RunCommandTool, "execute", execute)
    real = bs._router

    def with_the_shipped_registry(case, root, capture, *lane):
        router, registry, cache, assemblies = real(case, root, capture, *lane)
        del registry.execute  # the harness's refusing mock; the class's runs
        return router, registry, cache, assemblies

    monkeypatch.setattr(bs, "_router", with_the_shipped_registry)
    return ran


def _last_path(root):
    rows = [json.loads(line) for line in
            (root / "state" / "intergen" / "glass.jsonl").read_text().splitlines()]
    paths = [r["detail"] for r in rows
             if r.get("phase") == "decision" and r.get("event") == "path"]
    assert paths, "no decision/path row in the glass"
    return paths[-1]


def _stage_of(path, tool_row):
    """The ladder row whose window holds the tool row's time: the stage in
    progress when the tool ran. A stage here takes microseconds, so a
    half-millisecond margin can hold a run in the window of a row written
    just before it; a window that holds the time exactly is taken first, and
    the margin only reaches the nearest row when none does."""
    t = tool_row.get("t_ms", 0)
    rows = [(row.get("t_ms", 0) - row.get("dur_ms", 0), row.get("t_ms", 0), row)
            for row in path.get("ladder", [])]
    exact = [(end - start, row) for start, end, row in rows if start <= t <= end]
    if exact:
        return min(exact, key=lambda pair: pair[0])[1]
    near = [(min(abs(t - start), abs(t - end)), row) for start, end, row in rows
            if start - 0.5 <= t <= end + 0.5]
    return min(near, key=lambda pair: pair[0])[1] if near else None


@pytest.mark.parametrize("locked", [True, False],
                         ids=["locked_floor", "native_floor"])
@pytest.mark.parametrize("surface", ["console", "panel"])
def test_a_failed_probe_is_recorded_and_answered(surface, locked,
                                                 failing_probe, state):
    case = bs.Case("failed_state_probe", QUESTION, "", "", locked=locked)
    got = (bs.console if surface == "console" else bs.panel)(case, state)
    problems = []
    if not failing_probe:
        problems.append("the probe never ran (the case did not reach the class)")
    path = _last_path(state / surface)  if (state / surface / "state").exists() else _last_path(state)
    runs = [t for t in path.get("tools", [])
            if t.get("event") == "result" and t.get("tool") == "run_command"]
    if not runs:
        problems.append("the glass path carries no execution row")
    for run in runs:
        row = _stage_of(path, run)
        name = row.get("stage") if row else None
        if row is None:
            problems.append(f"no ladder row holds the execution at t_ms={run.get('t_ms')}")
            continue
        calls = json.dumps(row.get("tool_calls", [])) + json.dumps(row.get("call_id", ""))
        if "run_command" not in calls and run.get("call_id", "?") not in calls:
            problems.append(f"the {name} row ({row.get('outcome')}) names no call: {row.get('reason')!r}")
        if "resolved no" in (row.get("reason") or ""):
            problems.append(f"the {name} row denies the command it ran: {row.get('reason')!r}")
    if "No destinations added" not in (got.answer or ""):
        problems.append(f"the answer ({got.source}) omits the probe's own result: {got.answer!r}")
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("surface", ["console", "panel"])
def test_the_control_a_probe_that_succeeds_is_matched_with_its_call(
        surface, monkeypatch, state):
    """The instrument's control: the same turn with the probe succeeding. The
    guard answers (source keyword), its ladder row names the call and no
    reason denies it — the checks above pass where the behaviour is right."""
    def execute(self, arguments):
        return ToolResult(call_id="", name="run_command", success=True,
                          content="printer office is idle.  enabled since today")
    monkeypatch.setattr(RunCommandTool, "execute", execute)
    real = bs._router

    def with_the_shipped_registry(case, root, capture, *lane):
        router, registry, cache, assemblies = real(case, root, capture, *lane)
        del registry.execute
        return router, registry, cache, assemblies

    monkeypatch.setattr(bs, "_router", with_the_shipped_registry)
    case = bs.Case("succeeding_state_probe", QUESTION, "", "", locked=True)
    got = (bs.console if surface == "console" else bs.panel)(case, state)
    path = _last_path(state)
    runs = [t for t in path.get("tools", [])
            if t.get("event") == "result" and t.get("tool") == "run_command"]
    assert runs, "the glass path carries no execution row"
    row = _stage_of(path, runs[0])
    assert row is not None and row.get("stage") == "state_question_guard", row
    assert row.get("outcome") == "matched", row
    assert "run_command" in json.dumps(row.get("tool_calls", [])), row
    assert "resolved no" not in (row.get("reason") or ""), row
    # The panel's reader (bs.panel) takes the source from a stream_end frame,
    # and a code-owned answer is not streamed, so the source is read on the bus.
    if surface == "console":
        assert got.source == "keyword", got.source


# ── Every other stage that runs a command before it decides ──────────────────
# The same checks over the stage's own branch: the run is on the row that holds
# it, that row does not deny it, and the answer carries the run's own result.

def _problems(got, path, ran, said="No destinations added"):
    problems = []
    if not ran:
        problems.append("the probe never ran (the case did not reach the class)")
    runs = [t for t in path.get("tools", [])
            if t.get("event") == "result" and t.get("tool") == "run_command"]
    if not runs:
        problems.append("the glass path carries no execution row")
    for run in runs:
        row = _stage_of(path, run)
        if row is None:
            problems.append(f"no ladder row holds the execution at t_ms={run.get('t_ms')}")
            continue
        calls = json.dumps(row.get("tool_calls", [])) + json.dumps(row.get("call_id", ""))
        if "run_command" not in calls and run.get("call_id", "?") not in calls:
            problems.append(f"the {row.get('stage')} row ({row.get('outcome')}) names no call: {row.get('reason')!r}")
        if "resolved no" in (row.get("reason") or ""):
            problems.append(f"the {row.get('stage')} row denies the command it ran: {row.get('reason')!r}")
    if said not in (got.answer or ""):
        problems.append(f"the answer ({got.source}) omits the probe's own result: {got.answer!r}")
    return problems


def _route(surface, locked, state, question=QUESTION):
    case = bs.Case("failed_state_probe", question, "", "", locked=locked)
    got = (bs.console if surface == "console" else bs.panel)(case, state)
    return got, _last_path(state)


@pytest.mark.parametrize("locked", [True, False],
                         ids=["locked_floor", "native_floor"])
@pytest.mark.parametrize("surface", ["console", "panel"])
def test_the_semantic_stage_answers_with_the_run_it_made(
        surface, locked, failing_probe, state, monkeypatch):
    """The measured 35B turn's first run: the semantic stage matched
    run_command, ran lpstat -p, and declined with 'the matched intent did not
    answer', dropping the result for the guard to run again."""
    from intergen.interfaces.semantic import MatchResult
    from intergen.semantic import SemanticMatcher

    def matched(self, query):
        return MatchResult(intent_id="run_command", score=0.9999997,
                           layer="embedding", tool_name="run_command")
    monkeypatch.setattr(SemanticMatcher, "_match_embeddings", matched)
    got, path = _route(surface, locked, state)
    problems = _problems(got, path, failing_probe)
    if len(failing_probe) != 1:
        problems.append(f"the command ran {len(failing_probe)} times: {failing_probe}")
    row = next((r for r in path.get("ladder", []) if r.get("stage") == "semantic"), {})
    if row.get("outcome") != "matched":
        problems.append(f"the semantic row is {row.get('outcome')}: {row.get('reason')!r}")
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("locked", [True, False],
                         ids=["locked_floor", "native_floor"])
@pytest.mark.parametrize("surface", ["console", "panel"])
def test_a_compound_clause_answers_with_the_run_its_guard_made(
        surface, locked, failing_probe, state):
    """The state-question guard in a decomposed clause (_route_single): the
    clause's run is linked on its own row and its result is in the answer."""
    got, path = _route(surface, locked, state,
                       question=QUESTION + " and why is the sky blue")
    problems = []
    if not failing_probe:
        problems.append("the probe never ran (the case did not reach the class)")
    clause = [r for r in path.get("sub_ladders", [])
              if r.get("sub_query") == QUESTION]
    linked = [r for r in clause
              if "run_command" in json.dumps(r.get("tool_calls", []))]
    if not linked:
        problems.append(f"no row of the clause names the run: {clause}")
    for r in clause:
        if "resolved no" in (r.get("reason") or ""):
            problems.append(f"the clause's {r.get('stage')} row denies the run")
    if "No destinations added" not in (got.answer or ""):
        problems.append(f"the answer ({got.source}) omits the probe's own result: {got.answer!r}")
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("locked", [True, False],
                         ids=["locked_floor", "native_floor"])
@pytest.mark.parametrize("surface", ["console", "panel"])
def test_a_raise_in_the_keyword_dispatch_is_named_as_a_raise(
        surface, locked, state, monkeypatch):
    """The keyword stage built a call whose execution raised: its row read
    arguments_indeterminate, a reason that denies the call it attempted."""
    from unittest import mock

    from intergen.interfaces.semantic import MatchResult
    from intergen.semantic import SemanticMatcher

    def matched(self, query):
        return MatchResult(intent_id="run_command", score=1.0, layer="keyword",
                           tool_name="run_command")
    monkeypatch.setattr(SemanticMatcher, "_match_keywords", matched)
    real = bs._router

    def raising(case, root, capture, *lane):
        router, registry, cache, assemblies = real(case, root, capture, *lane)
        registry.execute = mock.Mock(side_effect=RuntimeError("the executor broke"))
        return router, registry, cache, assemblies

    monkeypatch.setattr(bs, "_router", raising)
    _got, path = _route(surface, locked, state)
    row = next((r for r in path.get("ladder", []) if r.get("stage") == "keyword"), {})
    problems = []
    if row.get("decline_reason") != "dispatch_raised":
        problems.append(f"the keyword row's decline_reason is {row.get('decline_reason')!r}")
    if "raised" not in (row.get("reason") or ""):
        problems.append(f"the keyword row's reason does not say it raised: {row.get('reason')!r}")
    if "run_command" not in json.dumps(row.get("tool_calls", [])):
        problems.append(f"the keyword row names no call: {row}")
    assert not problems, "\n".join(problems)


# The direct answer's fixed probes: every probe fails, saying why in its own
# words, as a probe on a machine that cannot read the value does.
PROBE_FAILURE = "[stderr]\n{0}: cannot read the device table\n\n[exit code: 1]"


@pytest.fixture
def failing_probes(monkeypatch):
    from intergen import router as router_mod
    ran = []

    def execute(self, arguments):
        command = arguments.get("command") or ""
        ran.append(command)
        names = {f.name for f in dataclasses.fields(ToolResult)}
        kw = dict(call_id="", name="run_command", success=False,
                  content=PROBE_FAILURE.format(command.split()[0]))
        if "executed" in names:
            kw["executed"] = True
        return ToolResult(**kw)

    monkeypatch.setattr(RunCommandTool, "execute", execute)
    # The probes' binaries are taken as installed, whatever this machine has.
    monkeypatch.setattr(router_mod, "_readonly_command_available",
                        lambda command: True)
    # The posture list's readings that are not dispatches: one taken, the
    # rest unreadable, so the failed dispatches are the ones the case reads.
    monkeypatch.setattr(router_mod, "_posture_secure_boot",
                        lambda: "Secure Boot is enabled.")
    for name in ("_posture_apparmor", "_posture_pending_updates"):
        monkeypatch.setattr(router_mod, name, lambda: None)
    monkeypatch.setattr(router_mod, "_posture_render_listeners",
                        lambda listeners: None)
    real = bs._router

    def with_the_shipped_registry(case, root, capture, *lane):
        router, registry, cache, assemblies = real(case, root, capture, *lane)
        del registry.execute
        return router, registry, cache, assemblies

    monkeypatch.setattr(bs, "_router", with_the_shipped_registry)
    return ran


@pytest.mark.parametrize("question, said", [
    ("what is my uptime", "uptime: cannot read the device table"),
    ("is my disk encrypted?", "lsblk: cannot read the device table"),
    ("is my firewall on?", "systemctl: cannot read the device table"),
    ("how secure is my machine?", "lsblk: cannot read the device table"),
], ids=["local_class", "posture_encryption", "posture_firewall",
        "posture_list"])
@pytest.mark.parametrize("locked", [True, False],
                         ids=["locked_floor", "native_floor"])
@pytest.mark.parametrize("surface", ["console", "panel"])
def test_a_direct_answer_probe_that_fails_answers_with_its_result(
        surface, locked, question, said, failing_probes, state):
    """The direct answer's fixed probe ran and failed: the class declined as
    if no class had matched, and the probe's own words reached nothing."""
    got, path = _route(surface, locked, state, question=question)
    problems = _problems(got, path, failing_probes, said=said)
    row = next((r for r in path.get("ladder", [])
                if r.get("stage") == "direct_answer"), {})
    if row.get("outcome") != "matched":
        problems.append(f"the direct_answer row is {row.get('outcome')}: {row.get('reason')!r}")
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("locked", [True, False],
                         ids=["locked_floor", "native_floor"])
@pytest.mark.parametrize("surface", ["console", "panel"])
def test_a_teaching_question_runs_no_command_it_sets_aside(
        surface, locked, failing_probe, state, monkeypatch):
    """A definitional question about a system noun is taught, not read off the
    machine. The keyword stage was asked anyway: with a rule matching it, its
    command ran and the result was set aside. The rule and its arguments are
    pinned here, since what reaches the branch is a keyword rule that matches
    such a question, whichever rule that is."""
    from intergen.interfaces.semantic import MatchResult
    from intergen.router import ConversationRouter
    from intergen.semantic import SemanticMatcher

    def matched(self, query):
        return MatchResult(intent_id="system_info", score=1.0, layer="keyword",
                           tool_name="run_command")
    monkeypatch.setattr(SemanticMatcher, "_match_keywords", matched)
    monkeypatch.setattr(ConversationRouter, "_extract_arguments",
                        lambda self, tool, text, *a, **k: {"command": "uname -r"})
    _got, path = _route(surface, locked, state, question="what is a kernel")
    row = next((r for r in path.get("ladder", []) if r.get("stage") == "keyword"), {})
    problems = []
    if failing_probe:
        problems.append(f"a command ran for a teaching question: {failing_probe}")
    if row.get("outcome") != "skipped" or "system_noun_teach" not in (row.get("reason") or ""):
        problems.append(f"the keyword row: {row}")
    assert not problems, "\n".join(problems)
