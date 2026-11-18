# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The decision path: each turn's whole walk, in one glass record.

A turn used to be explained by its winner. The glass said which route answered
("route/decided") and nothing about the stages tried before it, the pattern
that decided each one, or the stages that never got the turn: "what's running
right now" was recorded as answered by the live-data offer, and nobody could
read from the record that the system map — whose own phrase list names that
question — was never reached. One row per turn now carries the walk
(decision/path): every stage of router.LADDER_STAGES in order, as matched,
declined, skipped (with the condition) or not_reached, and a stage before the
deciding one that recorded nothing as unrecorded; the retrieval with its
candidates, scores and threshold; each tool call with its consent state,
arguments and output; the prompt's sources; each screen's verdict and what it
changed.

These tests read the record a turn writes, from the file, as a reader would.
The model is a stub; nothing is dispatched for real.

What test finds each B-2 finding's CLASS (the success criterion is that each
failure is explainable from this record alone; the class is found elsewhere):
  F-A, a machine-state ask offered a web search: the generated suite's property
      "no class-2 phrasing is ever offered a web search" over the route (B-2
      leg 2); this record shows the offer declining and the local reader reached.
  F-B, a what-takes-the-space ask answered with free space: generated class-3
      phrasings asserting a usage reading answers them; the ladder has no such
      stage, which this record shows by listing every stage it has.
  F-G, a referent-less question grounded on an unrelated passage: generated
      referent-less phrasings ("this file", "this folder") asserting one
      clarifying question, and a retrieval property that an admitted passage
      shares the question's referent; this record shows the passage, its score
      and the threshold that admitted it.
"""
from __future__ import annotations

import ast
import inspect
import json
import textwrap
from unittest import mock

import pytest

import intergen.glass as glass
import intergen.router as router_mod
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import (HardwareTierLevel, LLMResponse,
                                       ToolCall, ToolResult)
from intergen.intents import register_all_intents
from intergen.llm import LLMRouter
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher
from intergen.tests import glass_rows
from intergen.tool_registry import ToolRegistry

# A conversational ask no code-owned stage answers: on the locked floor it
# walks every stage and is answered by the model's free turn.
SYNTHETIC = "tell me a short story about a lighthouse keeper"


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.delenv("INTERGEN_GLASS", raising=False)
    glass._glass = None
    yield tmp_path
    glass._glass = None


def _router(*, locked: bool = True, chat_text: str = "stub answer",
            tool_stream=None) -> ConversationRouter:
    registry = ToolRegistry()
    registry.discover_tools()
    matcher = SemanticMatcher(embedder=None)
    register_all_intents(matcher)
    llm = LLMRouter(config=None)
    llm.chat = mock.Mock(return_value=LLMResponse(text=chat_text, model="stub"))
    llm.stream_with_tools = mock.Mock(
        side_effect=tool_stream or AssertionError("unexpected tool stream"))
    return ConversationRouter(
        tool_registry=registry, semantic_matcher=matcher, llm=llm,
        hardware_tier=HardwareTierLevel.TIER_2, lock_dispatch=locked)


def _paths(state) -> list[dict]:
    return [r["detail"] for r in glass_rows.read(state)
            if r.get("phase") == "decision" and r.get("event") == "path"]


def _walk(path: dict) -> dict[str, dict]:
    return {e["stage"]: e for e in path["ladder"] if e.get("pass") == 1}


# ── (a) every stage records its verdict, in the ladder's order ─────────────

def test_the_router_declares_its_ladder():
    stages = getattr(router_mod, "LADDER_STAGES", None)
    assert stages, "router.py declares no LADDER_STAGES"
    assert len(stages) == len(set(stages))


def test_the_walk_names_each_of_its_steps_once_and_every_step_is_a_method():
    """LADDER_STEPS is the walk: each name is a method of the router, none is
    named twice, and no step method is left out of the table. An entry that
    returns its claim (_claim_<stage>) is a step like one that still returns
    its answer (_ladder_<stage>). LADDER_ACTS is the walk's acts the same way:
    each kind is the method _act_<kind>, and no act method is left out."""
    steps = getattr(router_mod, "LADDER_STEPS", ())
    assert steps, "router.py declares no LADDER_STEPS"
    assert len(steps) == len(set(steps))
    for step in steps:
        assert callable(getattr(ConversationRouter, step, None)), step
    defined = {name for name in vars(ConversationRouter)
               if name.startswith(("_ladder_", "_claim_"))}
    assert defined == set(steps), (defined ^ set(steps))
    acts = getattr(router_mod, "LADDER_ACTS", ())
    assert acts, "router.py declares no LADDER_ACTS"
    assert len(acts) == len(set(acts))
    for kind in acts:
        assert callable(getattr(ConversationRouter, f"_act_{kind}", None)), kind
    # _act_on_resolved is the follow-up resolver's helper, not an act of the walk.
    acting = {name for name in vars(ConversationRouter)
              if name.startswith("_act_")} - {"_act_on_resolved"}
    assert acting == {f"_act_{kind}" for kind in acts}, acting


def test_every_declared_stage_is_recorded_somewhere_in_the_ladder():
    """Each stage name appears in a _stage(...) call in one of the walk's steps
    (the methods LADDER_STEPS names) or one of its acts (LADDER_ACTS), or is
    the stage a step's Claim(...) names, and every name used there is
    declared: the list and the code cannot drift apart without this failing."""
    stages = getattr(router_mod, "LADDER_STAGES", ())
    assert stages, "router.py declares no LADDER_STAGES"
    steps = getattr(router_mod, "LADDER_STEPS", ())
    assert steps, "router.py declares no LADDER_STEPS"
    acts = [f"_act_{kind}" for kind in getattr(router_mod, "LADDER_ACTS", ())]
    called = set()
    claimed = set()
    for step in [*steps, *acts]:
        source = textwrap.dedent(
            inspect.getsource(getattr(ConversationRouter, step)))
        for node in ast.walk(ast.parse(source)):
            if not (isinstance(node, ast.Call) and node.args
                    and isinstance(node.args[0], ast.Constant)):
                continue
            if (isinstance(node.func, ast.Attribute)
                    and node.func.attr == "_stage"):
                called.add(node.args[0].value)
            elif (isinstance(node.func, ast.Name) and node.func.id == "Claim"
                  and node.args[0].value is not None):
                # Claim(None, ...) is an entry the decision path does not
                # record (a reading the later entries share): it names no stage.
                claimed.add(node.args[0].value)
    assert set(stages) == called | claimed, (set(stages) ^ (called | claimed))
    # An entry that claims records its own win: every stage a Claim names is
    # also the stage of a _stage(...) call in an act.
    assert claimed <= called, (claimed - called)


def test_every_ladder_stage_emits_its_verdict_for_a_synthetic_input(state):
    stages = getattr(router_mod, "LADDER_STAGES", None)
    assert stages, "router.py declares no LADDER_STAGES"
    _router().route(SYNTHETIC)
    paths = _paths(state)
    assert len(paths) == 1, f"{len(paths)} decision/path rows for one route()"
    walk = [e for e in paths[0]["ladder"] if e.get("pass") == 1]
    assert [e["stage"] for e in walk] == list(stages)
    by_outcome = {}
    for e in walk:
        by_outcome.setdefault(e["outcome"], []).append(e["stage"])
    assert "unrecorded" not in by_outcome, by_outcome["unrecorded"]
    assert "not_reached" not in by_outcome, by_outcome["not_reached"]
    assert walk[-1]["outcome"] == "matched"
    for e in walk[:-1]:
        assert e["outcome"] in ("declined", "skipped"), e
        assert e.get("reason") or e.get("failed_out") or e.get("pattern"), e
        assert isinstance(e.get("dur_ms"), (int, float)) or e["stage"] in (
            "empty_input", "forget_in_compound"), e


def test_the_stages_after_the_deciding_one_are_written_not_reached(state):
    _router().route("")
    walk = [e for e in _paths(state)[0]["ladder"] if e.get("pass") == 1]
    assert walk[0] == {**walk[0], "stage": "empty_input", "outcome": "matched"}
    assert {e["outcome"] for e in walk[1:]} == {"not_reached"}
    assert len(walk) == len(router_mod.LADDER_STAGES)


# ── (b) the three B-2 findings, explainable from the record alone ──────────

def test_fa_whats_running_right_now_reaches_the_local_reader(state):
    from types import SimpleNamespace
    router = _router()
    reading = "Running processes: example-process"
    router._state_cache = SimpleNamespace(
        matches_state_keyword=lambda text: False,
        lookup_for_query=lambda text: None,
        get_system_map_data=lambda text: reading,
    )
    result = router.route("what's running right now", decide_only=True)
    assert result.source == "system_map"
    assert result.handed_on.grounding == reading
    walk = _walk(_paths(state)[0])
    offer = walk["current_data_offer"]
    assert offer["outcome"] == "declined"
    assert offer["failed_out"] == "_asks_for_external_data"
    assert "_SYSTEM_SCOPE_RE" in offer["fail_outs_tested"]
    assert "_MACHINE_STATE_RE" in offer["fail_outs_tested"]
    assert walk["system_map"]["outcome"] == "matched"


def test_fb_the_usage_question_is_answered_by_the_probe_and_no_tool_runs(state):
    """"What's taking up all my disk space" asks where the space went: the bounded
    read-only disk-usage probe answers it inside the direct answer, so the tool
    stage is never reached and no command runs. (Before the probe, the free-space
    tool was chosen for this question; the decision path records the change.)"""
    def model_picks_df(messages, **_kw):
        yield ToolCall(name="run_command", arguments={"command": "df -h"},
                       call_id="call-fb",
                       source_of_request=Provenance.USER_DIRECT)

    r = _router(locked=False, tool_stream=model_picks_df)
    tool = r._tools.get_tool("run_command")
    tool.execute = mock.Mock(return_value=ToolResult(
        call_id="call-fb", name="run_command", success=True,
        content="Filesystem Size Used Avail Use%\n/dev/nvme0n1p3 435G 35G 397G 8% /"))
    r.route("what's taking up all my disk space")
    path = _paths(state)[0]
    walk = _walk(path)
    assert walk["direct_answer"]["outcome"] == "matched"
    assert walk["llm_tools"]["outcome"] == "not_reached"
    tool.execute.assert_not_called()

def test_fg_the_admitted_passage_its_score_and_threshold_are_recorded(
        state, tmp_path):
    from intergen.tests.test_wiki_retrieval import _Fixture

    fx = _Fixture(str(tmp_path / "wiki"))
    fx._write("security/advisory.html", (
        "<html><body><main><h1>Security advisory</h1><p>The vulnerable code "
        "is located in the crypto af_alg file of the kernel.</p></main>"
        "</body></html>"))
    pages = json.loads((fx.root / "pages-manifest.json").read_text())
    pages["pages"]["security/advisory.html"] = fx._sha("security/advisory.html")
    (fx.root / "pages-manifest.json").write_text(json.dumps(pages))
    r = _router()
    r._howto = None
    r._wiki_retrieval = fx.retrieval()
    r.route("where is this file located")
    path = _paths(state)[0]
    hits = [e for e in path["retrieval"] if e.get("store") == "wiki"]
    assert len(hits) == 1
    hit = hits[0]
    assert hit["admitted"] is True
    assert hit["backend"] == "keyword"
    assert hit["threshold"] == pytest.approx(0.45)
    assert hit["best_score"] >= hit["threshold"]
    assert hit["page"] == "security/advisory.html"
    assert "crypto af_alg" in hit["passage"]
    assert hit["candidates"][0]["page"] == "security/advisory.html"
    assert hit["reason"] == "the best score reached the threshold"
    sources = [s["source"] for p in path["prompts"] if p.get("kind") == "assembly"
               for s in p["sources"]]
    assert "grounding:wiki" in sources


def test_a_below_threshold_miss_is_recorded_with_its_score(state, tmp_path):
    from intergen.tests.test_wiki_retrieval import _Fixture

    r = _router()
    r._howto = None
    r._wiki_retrieval = _Fixture(str(tmp_path / "wiki")).retrieval()
    r.route(SYNTHETIC)
    hit = [e for e in _paths(state)[0]["retrieval"] if e.get("store") == "wiki"][0]
    assert hit["admitted"] is False
    assert hit["reason"] in ("no passage shares a content word",
                             "the best score is below the threshold")
    assert "threshold" in hit and "best_score" in hit


def test_the_how_to_corpus_that_answers_is_recorded_with_its_score(state):
    _router().route("where is this file located")
    path = _paths(state)[0]
    assert _walk(path)["explain"]["outcome"] == "matched"
    hit = [e for e in path["retrieval"] if e.get("store") == "howto"][0]
    assert hit["admitted"] is True and hit["entry"]
    assert hit["backend"] == "keyword"
    assert hit["score"] == hit["best_score"] >= hit["threshold"]
    assert hit["candidates"][0]["entry"] == hit["entry"]
    assert hit["reason"] == "the best score reached the threshold"


def test_a_decided_only_route_hands_its_wiki_grounding_on(state, tmp_path):
    from intergen.tests.test_wiki_retrieval import _Fixture

    fx = _Fixture(str(tmp_path / "wiki"))
    fx._write("security/advisory.html", (
        "<html><body><main><h1>Security advisory</h1><p>The vulnerable code "
        "is located in the crypto af_alg file of the kernel.</p></main>"
        "</body></html>"))
    pages = json.loads((fx.root / "pages-manifest.json").read_text())
    pages["pages"]["security/advisory.html"] = fx._sha("security/advisory.html")
    (fx.root / "pages-manifest.json").write_text(json.dumps(pages))
    r = _router()
    r._howto = None
    r._wiki_retrieval = fx.retrieval()
    res = r.route("where is this file located", decide_only=True)
    assert (res.source, res.handled) == ("llm_freeform", False)
    assert res.handed_on.grounding_kind == "wiki"
    assert "crypto af_alg" in res.handed_on.passage
    path = _paths(state)[0]
    assert [e["admitted"] for e in path["retrieval"]
            if e.get("store") == "wiki"] == [True]
    handed = [p for p in path["prompts"] if p.get("kind") == "grounding_handed_on"]
    assert len(handed) == 1 and handed[0]["source"] == "wiki"
    assert handed[0]["citation"] == res.handed_on.citation
    assert handed[0]["to"] == "the caller's assembly"
    assert not [p for p in path["prompts"] if p.get("kind") == "assembly"]


# ── (c) one record per served turn, before its terminal row ────────────────

def test_a_served_turn_writes_one_path_just_before_its_terminal(state):
    r = _router()
    with glass.turn("t-served", "dbus"):
        glass.emit("route", "turn_start", detail={"user_msg": SYNTHETIC})
        res = r.route(SYNTHETIC)
        glass.emit("delivery", "final", detail={"text": res.text,
                                                "source": res.source})
    rows = [x for x in glass_rows.read(state) if x.get("turn_id") == "t-served"]
    kinds = [(x["phase"], x["event"]) for x in rows]
    assert kinds.count(("decision", "path")) == 1
    i = kinds.index(("decision", "path"))
    assert kinds[i + 1] == ("delivery", "final")
    final = rows[i]["detail"]["final"]
    assert final["event"] == "final" and final["source"] == "llm_freeform"


def test_an_entry_after_the_path_was_written_is_kept_as_path_late(state):
    with glass.turn("t-late", "web"):
        glass.emit("delivery", "final", detail={"text": "x"})
        glass.path_entry("tools", event="result", tool="late_tool")
    rows = [x for x in glass_rows.read(state) if x.get("turn_id") == "t-late"]
    late = [x for x in rows if x["event"] == "path_late"]
    assert late and late[0]["detail"]["entry"]["tool"] == "late_tool"


# ── (c2) what a screen changed is on the path; its own row is as it was ─────

def test_a_screen_row_keeps_its_detail_and_the_path_carries_its_texts(state):
    with glass.turn("t-screen", "web"):
        glass.path_note("screens", screen="refusal_screen", before="no",
                        after="not this one")
        glass.path_note("screens", screen="claim_screen", before="I ran it.",
                        after="I did not run it.")
        glass.emit("decision", "claim_screen", detail={
            "verdict": "violation_regenerated", "marker": "ran",
            "dispatched": False, "source": "llm_freeform"})
        glass.emit("delivery", "final", detail={"text": "I did not run it."})
    rows = [x for x in glass_rows.read(state) if x.get("turn_id") == "t-screen"]
    screen_rows = [x["detail"] for x in rows if x["event"] == "claim_screen"]
    assert screen_rows == [{"verdict": "violation_regenerated", "marker": "ran",
                            "dispatched": False, "source": "llm_freeform"}]
    entry = _paths(state)[0]["screens"][0]
    assert entry["screen"] == "claim_screen"
    assert (entry["before"], entry["after"]) == ("I ran it.", "I did not run it.")


def test_a_note_left_for_another_screen_is_not_taken(state):
    with glass.turn("t-other", "web"):
        glass.path_note("screens", screen="refusal_screen", before="a", after="b")
        glass.emit("decision", "claim_screen", detail={"verdict": "clean"})
        glass.emit("delivery", "final", detail={"text": "x"})
    entry = _paths(state)[0]["screens"][0]
    assert "before" not in entry and "after" not in entry


def test_a_retrieval_that_leaves_no_account_is_said_to(state):
    r = _router()
    r._howto = None
    r._wiki_retrieval = mock.Mock()
    r._wiki_retrieval.retrieve.return_value = None
    r.route("where is this file located")
    r._wiki_retrieval.retrieve.assert_called_once_with("where is this file located")
    hit = [e for e in _paths(state)[0]["retrieval"] if e.get("store") == "wiki"][0]
    assert hit["admitted"] is False
    assert hit["explained"] is False and hit["reason_unexplained"]


# ── (d) the new fields are redacted like every other field ─────────────────

def test_a_secret_shaped_tool_output_is_redacted_in_the_path(state):
    secret = "ghp_" + "A" * 36
    with glass.turn("t-secret", "web"):
        glass.path_entry("tools", event="result", tool="read_file",
                         arguments={"path": "/home/u/.netrc"},
                         output=f"machine github.com password {secret}\n"
                                f"PGPASSWORD=hunter2hunter2")
        glass.emit("delivery", "final", detail={"text": "done"})
    raw = (state / "intergen" / "glass.jsonl").read_text()
    assert secret not in raw
    assert "hunter2hunter2" not in raw
    path = _paths(state)[0]
    out = path["tools"][0]["output"]
    assert "<redacted:provider-token>" in out
    assert "PGPASSWORD=<redacted:credential-assignment>" in out
