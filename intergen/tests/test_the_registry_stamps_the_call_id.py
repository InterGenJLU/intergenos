# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A tool's result carries the id of the call that ran it.

The keyword and semantic stages build their call with an id
(ConversationRouter._execute_tool_call), the path's row for the run carries
it, and the stage's answer linkage takes its id from the result. Every
built-in tool builds its result with an empty call_id, since a tool is handed
the arguments and never the call, and ToolRegistry handed that result back as
the tool built it. So the linkage of every fast-path answer read "", and the
answer-to-dispatch check joined the answer to its dispatch on the tool name
alone, which cannot tell two calls of one tool apart. Measured 2026-10-29 in a
firing on the 9B lane: "list the printers" was answered from the semantic
stage with the linkage's call_id "" beside the path's call 758d23e0054041dd.

THE TEST THAT FINDS THIS CLASS: a call with an id through the shipped
ToolRegistry.execute (only the tool's own body is stubbed), read on its
result; a read served from the cache, read on the result of the call that hit
it; and the fast-path turn on the bus and the panel, read on the stage's
linkage and the path's ending against the path's own row for the run. The
control: a refusal the registry builds itself, which always named its call.
The two code-owned dispatches that built their call with no id, a direct-
answer probe and an accepted offer, are read the same way.
"""
from __future__ import annotations

import pytest

import intergen.tests.test_both_surfaces_send_the_model_the_same_request as bs
from intergen import tool_registry as registry_module
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall, ToolResult
from intergen.tests.test_a_failed_probe_is_recorded_and_answered import (
    QUESTION, _last_path, failing_probe, failing_probes)
from intergen.tool_registry import CallOrigin, ToolRegistry
from intergen.tools.manage_services import ManageServicesTool
from intergen.tools.run_command import RunCommandTool

state = bs.state


@pytest.fixture
def registry(monkeypatch):
    """The shipped registry with its real tools. Nothing runs on the machine:
    the audit writer keeps nothing, each tool's own body is a recorder whose
    result carries no call id (as every built-in tool's does), and the service
    manager knows every unit it is asked about."""
    ran = []

    def recorder(name):
        def execute(self, arguments):
            ran.append((name, dict(arguments)))
            return ToolResult(call_id="", name=name, content=f"{name} ran",
                              success=True)
        return execute

    monkeypatch.setattr(registry_module, "write_record", lambda *a, **k: True)
    monkeypatch.setattr(RunCommandTool, "execute", recorder("run_command"))
    monkeypatch.setattr(ManageServicesTool, "execute",
                        recorder("manage_services"))
    monkeypatch.setattr(ManageServicesTool, "_read_service_unit", staticmethod(
        lambda name, *, user_mode=False: ("known", name, "")))
    reg = ToolRegistry()
    reg.discover_tools()
    reg.ran = ran
    return reg


def _call(name: str, arguments: dict, call_id: str) -> ToolCall:
    return ToolCall(name=name, arguments=arguments, call_id=call_id,
                    source_of_request=Provenance.USER_DIRECT)


def test_a_tools_own_result_carries_the_id_of_the_call_that_ran_it(registry):
    call = _call("run_command", {"command": "uname -r"}, "3f1c0a9e5b7d2c64")
    result = registry.execute(call, origin=CallOrigin.CODE)
    assert registry.ran == [("run_command", call.arguments)], result.content
    assert result.executed and result.success, result.content
    assert result.call_id == call.call_id, (
        f"the result names call {result.call_id!r}; the call is {call.call_id!r}")


def test_a_read_served_from_the_cache_carries_the_id_of_the_call_it_answers(
        registry):
    """The cache keeps a copy of the first call's result; the second call is
    answered from it, and its result is the second call's, not the first's."""
    status = {"action": "status", "service": "cups"}
    first, second = (_call("manage_services", status, "a1"),
                     _call("manage_services", status, "b2"))
    one = registry.execute(first, origin=CallOrigin.CODE)
    two = registry.execute(second, origin=CallOrigin.CODE)
    assert len(registry.ran) == 1, (
        f"the second read was not served from the cache: {registry.ran}")
    assert (one.call_id, two.call_id) == (first.call_id, second.call_id)


def test_the_control_a_refusal_the_registry_builds_names_its_call(registry):
    call = _call("run_command", {"command": "rm -rf /"}, "c3")
    result = registry.execute(call, origin=CallOrigin.CODE)
    assert result.blocked and registry.ran == [], result.content
    assert result.call_id == call.call_id


# ── The fast-path turn ───────────────────────────────────────────────────────

def _problems(path, stage):
    """The stage that answered names, on its linkage and on the path's ending,
    the call the path's own row records for the run."""
    runs = [t for t in path.get("tools", [])
            if t.get("event") == "result" and t.get("tool") == "run_command"]
    if len(runs) != 1:
        return [f"expected one run on the path, found {len(runs)}: {runs}"]
    call_id = runs[0].get("call_id")
    problems = [] if call_id else ["the path's row for the run names no call"]
    row = next((r for r in path.get("ladder", []) if r.get("stage") == stage), {})
    if row.get("outcome") != "matched":
        problems.append(f"the {stage} row is {row.get('outcome')}: "
                        f"{row.get('reason')!r}")
    final = path.get("final") or {}
    for where, link in (
            (f"the {stage} row's linkage", row.get("linkage") or {}),
            ("the path's ending",
             final.get("answer_linkage") or final.get("linkage") or {})):
        if link.get("call_id") != call_id:
            problems.append(f"{where} names call {link.get('call_id')!r}; "
                            f"the run was call {call_id!r}")
    return problems


@pytest.mark.reaches_a_server_it_starts_itself
@pytest.mark.parametrize("locked", [True, False],
                         ids=["locked_floor", "native_floor"])
@pytest.mark.parametrize("surface", ["console", "panel"])
def test_a_semantic_answer_names_the_call_it_answered_with(
        surface, locked, failing_probe, state, monkeypatch):
    """The firing's turn: the semantic stage matched run_command, ran lpstat
    -p, and answered with the run's own result."""
    from intergen.interfaces.semantic import MatchResult
    from intergen.semantic import SemanticMatcher

    def matched(self, query):
        return MatchResult(intent_id="run_command", score=0.9999997,
                           layer="embedding", tool_name="run_command")
    monkeypatch.setattr(SemanticMatcher, "_match_embeddings", matched)
    case = bs.Case("semantic_linkage", QUESTION, "", "", locked=locked)
    (bs.console if surface == "console" else bs.panel)(case, state)
    problems = _problems(_last_path(state), "semantic")
    assert not problems, "\n".join(problems)


@pytest.fixture
def succeeding_probe(monkeypatch):
    def execute(self, arguments):
        return ToolResult(call_id="", name="run_command", success=True,
                          content="printer office is idle.  enabled since today")
    monkeypatch.setattr(RunCommandTool, "execute", execute)
    real = bs._router

    def with_the_shipped_registry(case, root, capture, *lane):
        router, registry, cache, assemblies = real(case, root, capture, *lane)
        del registry.execute  # the harness's refusing mock; the class's runs
        return router, registry, cache, assemblies

    monkeypatch.setattr(bs, "_router", with_the_shipped_registry)


@pytest.mark.reaches_a_server_it_starts_itself
@pytest.mark.parametrize("surface", ["console", "panel"])
def test_a_guard_answer_names_the_call_it_answered_with(
        surface, succeeding_probe, state):
    """The state-question guard runs the probe and answers from it."""
    case = bs.Case("guard_linkage", QUESTION, "", "", locked=True)
    (bs.console if surface == "console" else bs.panel)(case, state)
    problems = _problems(_last_path(state), "state_question_guard")
    assert not problems, "\n".join(problems)


# ── The two code-owned dispatches that built their call with no id ───────────
# A call that carries no id gives its result none to carry, so the registry's
# stamp alone left these answers joined on the tool name.

@pytest.mark.reaches_a_server_it_starts_itself
@pytest.mark.parametrize("question", ["what is my uptime",
                                      "is my disk encrypted?"],
                         ids=["local_class", "posture_encryption"])
@pytest.mark.parametrize("surface", ["console", "panel"])
def test_a_direct_answer_probe_names_the_call_it_answered_with(
        surface, question, failing_probes, state):
    """A fixed probe ran and failed, and its own words are the answer."""
    case = bs.Case("probe_linkage", question, "", "", locked=True)
    (bs.console if surface == "console" else bs.panel)(case, state)
    problems = _problems(_last_path(state), "direct_answer")
    assert not problems, "\n".join(problems)


@pytest.mark.reaches_a_server_it_starts_itself
def test_an_accepted_offer_names_the_call_it_ran(succeeding_probe, state):
    """The staged action runs the command the person was shown and accepted."""
    capture = bs._Capture([(200, "text/event-stream", bs._sse(bs.ANSWER))])
    try:
        case = bs.Case("staged_linkage", "yes", "", "", locked=True)
        router, _registry, _cache, _assemblies = bs._router(
            case, state / "console", capture)
        result = router._run_staged_action("lpstat -p", "run_command")
    finally:
        capture.close()
    assert [c.name for c in result.tool_calls] == ["run_command"], result
    call, ran = result.tool_calls[0], result.tool_results[0]
    assert call.call_id, "the call the offer ran carries no id"
    assert (ran.call_id, result.answer_linkage.call_id) == (
        call.call_id, call.call_id), result.answer_linkage
