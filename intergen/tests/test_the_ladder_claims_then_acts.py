# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The ladder decides, then one place acts: the walk's own rules, and the entries already separated.

An entry of the ladder that has been separated returns a Claim — what it knows about the turn before anything acts on
it — and the walk does the rest. It writes what the claim owes the trace; for an entry that does not claim it commits
the change that entry makes when it does not win; for an entry that claims it runs the claim's act at ONE call site;
and an act that answers nothing lets the ladder resume at the next entry (THE RESUME ROW, one function with one call
site).

What these cases hold:

* a Claim is a value (frozen), and an entry that does not claim is never acted on;
* the walk's order on a table of three stand-in entries: decline (its change committed), a conditional claim whose act
  answers nothing (the walk resumes at the NEXT entry: not the same one, not the one after, and it does not end), a
  firm claim (its act's answer is the turn's); three wrong resume rows are the control;
* the walk acts at one call site and resumes at one; an act outside the table of acts is refused; a firm claim whose
  act answers nothing is an error, and the ladder does not walk on to the entries below it;
* a claim's notes: the writers they may name are a closed table of four trace writers; the walk writes them in their
  order and before the entry's act; a writer outside the table, a note that holds anything but immutable data, or a
  writer that cannot write stops the walk before the act; a mapping in a note is held as pairs and written as the
  dict it stands for;
* a standing web-search offer: a no, or a yes that consents, is claimed without the offer being touched; any other
  reply lapses it, and the lapse's record is the claim's note, written by the walk as it was written before;
* the state cache's entry: a question the cache may serve and holds one line for is claimed from the held value, about
  this machine and about another place, while the cache, the conversation and the trace stay unwritten; the entry
  says a probe answers exactly when the place's clock must be read; the parts of a question about another place are
  read apart from their answer, in the order they are answered;
* a declining change names a slot the walk knows, or it is refused; an entry that does not claim gives its path-stage
  note;
* every separated entry of the tree's own table, on phrasings that reach each of them both ways: while the entry
  claims, the conversation is not written (a digest of every field before and after), no tool is dispatched and the
  model is not asked; and each still answers what it answered (the source and the stage that matched).
"""
from __future__ import annotations

import ast
import dataclasses
import hashlib
import inspect
import json
import textwrap
import time
import types

import pytest

from intergen import router as router_mod
from intergen.interfaces.types import RouteResult
from intergen.router import Claim, ConversationRouter
from intergen.tests.routing_suite import harness

INVENTORY = frozenset({"sshd.service", "nginx.service"})


@pytest.fixture(scope="module")
def h():
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, "locked", INVENTORY)
    try:
        yield made
    finally:
        made.close()


def _canon(value, depth=0):
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if depth > 6:
        return repr(value)
    if isinstance(value, dict):
        return {repr(k): _canon(v, depth + 1) for k, v in sorted(value.items(), key=lambda kv: repr(kv[0]))}
    if isinstance(value, (list, tuple)):
        return [_canon(v, depth + 1) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted(repr(v) for v in value)
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _canon(getattr(value, f.name), depth + 1) for f in dataclasses.fields(value)}
    return repr(value)


def _digest(router) -> str:
    """Every field of the conversation the router is serving, the turn's notes among them."""
    fields = {name: _canon(value) for name, value in sorted(vars(router._conv).items())}
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode("utf-8")).hexdigest()


def _separated() -> list[str]:
    return [name for name in router_mod.LADDER_STEPS if name.startswith("_claim_")]


def _answer(text: str = "a stand-in answer") -> RouteResult:
    return RouteResult(text=text, source="stand_in", handled=True)


def _walk_stand_ins(h, monkeypatch, entries, acts=None, *, table=None, resume=None):
    """Route one turn over a table of stand-in entries: `entries` maps each step's name to its function, `acts` each
    act's kind to its function (`table`: the kinds the table of acts holds, where that is not every kind bound)."""
    router = h.router
    acts = acts or {}
    router.reset_conversation_state()
    monkeypatch.setattr(router_mod, "LADDER_STEPS", tuple(entries))
    monkeypatch.setattr(router_mod, "LADDER_ACTS", tuple(acts) if table is None else tuple(table))
    for name, fn in entries.items():
        monkeypatch.setattr(router, name, fn, raising=False)
    for kind, fn in acts.items():
        monkeypatch.setattr(router, f"_act_{kind}", fn, raising=False)
    if resume is not None:
        monkeypatch.setattr(router, "_resume_after", resume)
    return router._route_impl("a turn for the stand-in entries")


def _one_claiming_entry(seen: list, **fields):
    """A table of one entry that claims firmly, and its act: each appends to `seen` when it runs."""
    def claim(turn):
        seen.append("claim")
        return Claim("stand_in", "firm", answerer="code", act=("stand_in",), **fields)

    def act(turn, made):
        seen.append("act")
        return _answer()

    return {"_claim_stand_in": claim}, {"stand_in": act}


# ----------------------------------------------------------------------------- the claim

def test_a_claim_is_a_value_and_claims_nothing_unless_it_says_so():
    claim = Claim("identity")
    assert claim.outcome == "none" and claim.act is None
    assert claim.declining == () and claim.notes == () and claim.why == ()
    with pytest.raises(dataclasses.FrozenInstanceError):
        claim.outcome = "firm"  # type: ignore[misc]
    assert [f.name for f in dataclasses.fields(Claim)] == [
        "stage", "outcome", "answerer", "intent", "tool", "arguments", "decline", "gates", "declining", "why",
        "notes", "act"]


def test_the_table_names_the_separated_entries_and_each_act_it_names_is_in_the_table_of_acts():
    names = _separated()
    assert {"_claim_empty_input", "_claim_pending_ipv6_offer", "_claim_pending_search_offer",
            "_claim_bare_affirmative_guard", "_claim_forget_in_compound", "_claim_state_cache",
            "_claim_identity"} <= set(names), names
    named = set()
    for name in names:
        source = textwrap.dedent(inspect.getsource(getattr(ConversationRouter, name)))
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "Claim":
                for keyword in node.keywords:
                    if keyword.arg == "act":
                        assert isinstance(keyword.value, ast.Tuple) and isinstance(keyword.value.elts[0], ast.Constant), \
                            f"{name}: an act that is not (kind, *inputs) with the kind written out"
                        named.add(keyword.value.elts[0].value)
    assert named == set(router_mod.LADDER_ACTS), named ^ set(router_mod.LADDER_ACTS)


# ----------------------------------------------------------------------------- the walk, on stand-in entries

RIGHT_ORDER = ["claim first", "claim second (slot lapsed)", "act second", "resume after 1", "claim third", "act third"]


def _three_entries(h, monkeypatch, *, moved=None):
    """Decline with a change, a conditional claim whose act answers nothing, a firm claim: the result, the third
    entry's answer and the order of what happened."""
    seen: list = []
    answer = _answer("the third entry's answer")
    real_resume = h.router._resume_after

    def claim_first(turn):
        seen.append("claim first")
        return Claim(None, declining=(("turn:user_input", "lapsed"),))

    def claim_second(turn):
        seen.append(f"claim second (slot {turn.user_input})")
        assert len(seen) < 40, "the ladder keeps coming back to the same entry"
        return Claim(None, "conditional", answerer="tool", act=("stand_in_second",))

    def claim_third(turn):
        seen.append("claim third")
        return Claim(None, "firm", answerer="code", act=("stand_in_third",))

    def act_second(turn, claim):
        seen.append("act second")
        return None

    def act_third(turn, claim):
        seen.append("act third")
        return answer

    def resume_after(at, turn, claim):
        seen.append(f"resume after {at}")
        return real_resume(at, turn, claim) if moved is None else moved(at)

    result = _walk_stand_ins(
        h, monkeypatch,
        {"_claim_first": claim_first, "_claim_second": claim_second, "_claim_third": claim_third},
        {"stand_in_second": act_second, "stand_in_third": act_third}, resume=resume_after)
    return result, answer, seen


def test_the_walk_declines_then_resumes_after_an_act_that_answers_nothing_then_answers(h, monkeypatch):
    result, answer, seen = _three_entries(h, monkeypatch)
    assert result is answer
    assert seen == RIGHT_ORDER, seen


@pytest.mark.parametrize("name, moved", [
    ("the row ends the walk", lambda at: 99),
    ("the row resumes at the same entry", lambda at: at),
    ("the row skips an entry", lambda at: at + 2),
])
def test_a_resume_row_that_does_anything_else_is_seen(h, monkeypatch, name, moved):
    """The control for the case above: each wrong row gives another order or another answer."""
    calls = {"n": 0}

    def once(at):
        calls["n"] += 1
        return moved(at) if calls["n"] == 1 else at + 1

    result, answer, seen = _three_entries(h, monkeypatch, moved=once)
    assert (result is not answer) or seen != RIGHT_ORDER, name


def test_the_walk_acts_at_one_call_site_and_resumes_at_one():
    """_act and _resume_after are each called once in router.py, and both calls are the walk's own."""
    tree = ast.parse(inspect.getsource(router_mod))
    sites: dict[str, list[str]] = {"_act": [], "_resume_after": []}
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for node in ast.walk(fn):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in sites:
                sites[node.func.attr].append(fn.name)
    assert sites == {"_act": ["_route_impl"], "_resume_after": ["_route_impl"]}, sites


def test_an_act_outside_the_table_of_acts_is_refused_and_does_not_run(h, monkeypatch):
    seen: list = []
    entries, acts = _one_claiming_entry(seen)
    with pytest.raises(ValueError, match="names an act outside the table"):
        _walk_stand_ins(h, monkeypatch, entries, acts, table=("another_kind",))
    assert seen == ["claim"], seen


def test_a_firm_claim_whose_act_answers_nothing_is_an_error_and_the_ladder_does_not_walk_on(h, monkeypatch):
    seen: list = []

    def claim_first(turn):
        seen.append("claim first")
        return Claim("stand_in", "firm", answerer="decline", act=("answers_nothing",))

    def claim_second(turn):
        seen.append("claim second")
        return Claim(None, "firm", answerer="model", act=("answers",))

    def answers_nothing(turn, claim):
        seen.append("act first")
        return None

    def answers(turn, claim):
        seen.append("act second")
        return _answer()

    with pytest.raises(RuntimeError, match="claimed the turn firmly"):
        _walk_stand_ins(h, monkeypatch, {"_claim_first": claim_first, "_claim_second": claim_second},
                        {"answers_nothing": answers_nothing, "answers": answers})
    assert seen == ["claim first", "act first"], seen


# ----------------------------------------------------------------------------- a claim's notes

def test_the_writers_a_claims_notes_may_name_are_four_trace_writers_and_the_table_is_closed(h):
    router = h.router
    turn = types.SimpleNamespace(span=types.SimpleNamespace(set_attribute=lambda name, value: None))
    table = router_mod.CLAIM_NOTE_WRITERS
    assert sorted(table) == ["emit", "path_entry", "span", "trail"]
    assert table["trail"](router, turn) == router._trail_note
    assert table["emit"](router, turn) is router_mod.glass.emit
    assert table["path_entry"](router, turn) is router_mod.glass.path_entry
    assert table["span"](router, turn) is turn.span.set_attribute
    with pytest.raises(TypeError):
        table["record"] = lambda router, turn: router._record  # type: ignore[index]
    with pytest.raises(TypeError):
        del table["trail"]  # type: ignore[attr-defined]


def test_the_walk_writes_a_claims_notes_in_their_order_and_before_its_act(h, monkeypatch):
    seen: list = []
    monkeypatch.setattr(h.router, "_trail_note", lambda *a, **kw: seen.append(("trail", a, kw)))
    monkeypatch.setattr(router_mod.glass, "emit", lambda *a, **kw: seen.append(("emit", a, kw)))
    monkeypatch.setattr(router_mod.glass, "path_entry", lambda *a, **kw: seen.append(("path_entry", a, kw)))
    notes = (("trail", ("stand_in", "info"), (("held_whole", True),)),
             ("path_entry", ("screens",), (("screen", "stand_in"), ("verdict", "pass"))),
             ("emit", ("decision", "stand_in"),
              (("detail", router_mod._fields(a=1, b=router_mod._fields(c="x"))),)),
             ("trail", ("stand_in", "rejected"), ()))
    entries, acts = _one_claiming_entry(seen, notes=notes)
    assert _walk_stand_ins(h, monkeypatch, entries, acts).source == "stand_in"
    assert seen == ["claim",
                    ("trail", ("stand_in", "info"), {"held_whole": True}),
                    ("path_entry", ("screens",), {"screen": "stand_in", "verdict": "pass"}),
                    ("emit", ("decision", "stand_in"), {"detail": {"a": 1, "b": {"c": "x"}}}),
                    ("trail", ("stand_in", "rejected"), {}),
                    "act"], seen


def test_an_entry_that_does_not_claim_has_its_notes_then_its_path_stage_note_written_then_its_change_made(
        h, monkeypatch):
    seen: list = []
    monkeypatch.setattr(h.router, "_trail_note", lambda *a, **kw: seen.append(("trail", a, kw)))
    monkeypatch.setattr(h.router, "_stage", lambda *a, **kw: seen.append(("stage", a, kw)))

    def claim_first(turn):
        return Claim("stand_in", declining=(("turn:user_input", "changed"),),
                     why=("declined", 12.5, (("reason", "not this entry's turn"),)),
                     notes=(("trail", ("stand_in", "rejected"), (("matched", False),)),))

    def claim_second(turn):
        seen.append(f"the next entry reads {turn.user_input}")
        return Claim(None, "firm", answerer="code", act=("stand_in",))

    _walk_stand_ins(h, monkeypatch, {"_claim_first": claim_first, "_claim_second": claim_second},
                    {"stand_in": lambda turn, claim: _answer()})
    assert seen == [("trail", ("stand_in", "rejected"), {"matched": False}),
                    ("stage", ("stand_in", "declined", 12.5), {"reason": "not this entry's turn"}),
                    "the next entry reads changed"], seen


@pytest.mark.parametrize("writer", ["record", "_record", "conv", "path_stage", "glass", ""])
def test_a_note_that_names_a_writer_outside_the_table_stops_the_walk_before_any_note_and_before_the_act(
        h, monkeypatch, writer):
    seen: list = []
    monkeypatch.setattr(h.router, "_trail_note", lambda *a, **kw: seen.append("a note was written"))
    entries, acts = _one_claiming_entry(seen, notes=(("trail", ("stand_in", "info"), ()), (writer, ("x",), ())))
    with pytest.raises(ValueError, match="names a note writer outside the closed table"):
        _walk_stand_ins(h, monkeypatch, entries, acts)
    assert seen == ["claim"], seen


BAD_VALUES = (["a list"], {"a": "dict"}, {"a set"}, bytearray(b"bytes"), object(), len, (1, ["nested in a tuple"]),
              frozenset({(1, len)}))


@pytest.mark.parametrize("bad", BAD_VALUES, ids=[type(v).__name__ + str(i) for i, v in enumerate(BAD_VALUES)])
@pytest.mark.parametrize("where", ["an argument", "a field's value"])
def test_a_note_that_holds_anything_but_immutable_data_stops_the_walk_before_any_note_and_before_the_act(
        h, monkeypatch, bad, where):
    seen: list = []
    monkeypatch.setattr(h.router, "_trail_note", lambda *a, **kw: seen.append("a note was written"))
    held = ("trail", ("stand_in", bad), ()) if where == "an argument" else ("trail", ("stand_in",), (("value", bad),))
    entries, acts = _one_claiming_entry(seen, notes=(("trail", ("stand_in", "info"), ()), held))
    with pytest.raises(TypeError, match="immutable data only"):
        _walk_stand_ins(h, monkeypatch, entries, acts)
    assert seen == ["claim"], seen


def test_a_note_its_writer_cannot_write_stops_the_act(h, monkeypatch):
    """The screen entry of a barrier is the case that matters most: with no record of the screen, nothing is acted on."""
    seen: list = []

    def cannot_write(*args, **fields):
        seen.append("the writer was asked")
        raise OSError("the trace cannot be written")

    monkeypatch.setattr(router_mod.glass, "path_entry", cannot_write)
    entries, acts = _one_claiming_entry(
        seen, notes=(("path_entry", ("screens",), (("screen", "destructive_barrier"), ("verdict", "pass"))),))
    with pytest.raises(OSError, match="the trace cannot be written"):
        _walk_stand_ins(h, monkeypatch, entries, acts)
    assert seen == ["claim", "the writer was asked"], seen


# ----------------------------------------------------------------------------- what a claim must say

@pytest.mark.parametrize("slot", ["turn:no_such_reading", "conv:no_such_field", "store:a_fact", "user_input"])
def test_a_declining_change_to_a_slot_the_walk_does_not_know_is_refused(h, monkeypatch, slot):
    with pytest.raises(ValueError, match="names a slot the walk does not write"):
        _walk_stand_ins(h, monkeypatch, {"_claim_stand_in": lambda turn: Claim(None, declining=((slot, "x"),))})
    assert not hasattr(h.router._conv, "no_such_field")


@pytest.mark.parametrize("claim, said", [
    (Claim("stand_in", "frim", act=("stand_in",)), "returned an outcome the walk does not know"),
    (Claim("stand_in"), "gives no path-stage note"),
    (Claim("stand_in", why=("matched", None, ())), "its path-stage note says 'matched'"),
], ids=["an unknown outcome", "no path-stage note", "a path-stage note that is not skipped or declined"])
def test_a_claim_the_walk_cannot_read_is_refused_and_nothing_is_acted_on(h, monkeypatch, claim, said):
    seen: list = []

    def act(turn, made):
        seen.append("act")
        return _answer()

    with pytest.raises(ValueError, match=said):
        _walk_stand_ins(h, monkeypatch, {"_claim_stand_in": lambda turn: claim}, {"stand_in": act})
    assert seen == []


# ----------------------------------------------------------------------------- the tree's separated entries

PHRASINGS = (
    ("", "empty_input", "empty_input"),
    ("who are you?", "identity", "identity"),
    ("thanks", "gratitude_closure", "bare_affirmative_guard"),
    ("yes", "affirmative_no_offer", "bare_affirmative_guard"),
    ("what time is it", None, None),
    ("how much free space is on the disk", None, None),
)


@pytest.mark.parametrize("text, source, stage", PHRASINGS, ids=[p[0] or "(empty)" for p in PHRASINGS])
def test_a_separated_entry_claims_without_writing_dispatching_or_asking_the_model(h, monkeypatch, text, source, stage):
    router = h.router
    faults: list[str] = []
    claimed: list[str] = []
    for name in _separated():
        real = getattr(router, name)

        def spied(turn, _real=real, _name=name):
            before = (_digest(router), len(h.calls), h.model_calls["n"])
            claim = _real(turn)
            after = (_digest(router), len(h.calls), h.model_calls["n"])
            if before != after:
                faults.append(f"{_name}: conversation written {before[0] != after[0]}, tools dispatched "
                              f"{after[1] - before[1]}, model calls {after[2] - before[2]}")
            if not isinstance(claim, Claim):
                faults.append(f"{_name} returned {type(claim).__name__}, not a Claim")
            elif claim.outcome != "none":
                claimed.append(claim.stage)
            return claim

        monkeypatch.setattr(router, name, spied)
    whole, _ms = h.whole(text)
    assert "error" not in whole, whole
    assert faults == []
    if source is None:
        assert not set(claimed) & {"empty_input", "identity", "bare_affirmative_guard"}, claimed
    else:
        assert whole["source"] == source and whole["winner_stage"] == stage, whole
        assert claimed == [stage], claimed


def test_a_staged_ipv6_offer_is_claimed_on_yes_and_no_and_lapses_on_anything_else(h):
    router = h.router

    def turn(reply):
        return router_mod._LadderTurn(reply, decide_only=True, review_callback=None)

    for reply, accepted in (("yes", True), ("no", False)):
        router.reset_conversation_state()
        router._conv.pending_ipv6_offer = True
        before = _digest(router)
        claim = router._claim_pending_ipv6_offer(turn(reply))
        assert (claim.outcome, claim.act[0], claim.act[2]) == ("firm", "ipv6_offer_reply", accepted), claim
        assert claim.declining == () and _digest(router) == before      # the claim left the offer staged

    router.reset_conversation_state()
    claim = router._claim_pending_ipv6_offer(turn("yes"))
    assert (claim.outcome, claim.why[0], claim.declining) == ("none", "skipped", ()), claim

    router.reset_conversation_state()
    router._conv.pending_ipv6_offer = True
    before = _digest(router)
    claim = router._claim_pending_ipv6_offer(turn("what is the weather like on mars"))
    assert (claim.outcome, claim.why[0]) == ("none", "declined"), claim
    assert claim.declining == (("conv:pending_ipv6_offer", None),) and _digest(router) == before

    for reply, source in (("no", "ip_offer_declined"), ("what is the weather like on mars", None)):
        router.reset_conversation_state()
        router._conv.pending_ipv6_offer = True
        result = router.route(reply, decide_only=True)
        assert router._conv.pending_ipv6_offer is None, reply
        if source is not None:
            assert result.source == source and result.handled, (reply, result.source)
        else:
            assert result.source != "ip_offer_declined", result.source


OFFERED = "the weather in paris"
NEW_ASK = "yes, what is the capital of peru"


def test_a_standing_search_offer_is_claimed_on_a_no_or_a_consenting_yes_and_its_lapse_is_the_claims_note(
        h, monkeypatch):
    router = h.router

    def turn(reply):
        made = router_mod._LadderTurn(reply, decide_only=True, review_callback=None)
        made.original_input = reply
        return made

    def staged():
        router.reset_conversation_state()
        router._conv.pending_search_offer = OFFERED
        return _digest(router)

    before = staged()
    claim = router._claim_pending_search_offer(turn("no"))
    assert (claim.outcome, claim.act[0], claim.act[2]) == ("firm", "search_offer_declined", OFFERED), claim
    assert claim.notes == () and claim.declining == () and _digest(router) == before

    before = staged()
    claim = router._claim_pending_search_offer(turn("yes please"))
    assert (claim.outcome, claim.act[0], claim.tool) == ("firm", "search_offer_run", "web_search"), claim
    assert claim.act[3] and claim.arguments == (("query", claim.act[3]),) and _digest(router) == before

    for reply, more in (("what is the capital of peru", {}),
                        (NEW_ASK, {"tail": "what is the capital of peru", "reason": "new_ask"})):
        before = staged()
        claim = router._claim_pending_search_offer(turn(reply))
        assert (claim.outcome, claim.why[0]) == ("none", "declined"), claim
        assert claim.declining == (("conv:pending_search_offer", None),) and _digest(router) == before
        (writer, arguments, fields), = claim.notes
        assert (writer, arguments) == ("emit", ("decision", "search_offer_lapse"))
        assert router_mod._as_written(dict(fields)["detail"]) == {"offered_query": OFFERED, "user_msg": reply, **more}

    router.reset_conversation_state()
    claim = router._claim_pending_search_offer(turn("yes please"))
    assert (claim.outcome, claim.why[0], claim.declining, claim.notes) == ("none", "skipped", (), ()), claim

    emitted: list = []
    real_emit = router_mod.glass.emit

    def emit(*args, **fields):
        emitted.append((args, fields))
        return real_emit(*args, **fields)

    monkeypatch.setattr(router_mod.glass, "emit", emit)
    for reply, more in (("what is the capital of peru", {}),
                        (NEW_ASK, {"tail": "what is the capital of peru", "reason": "new_ask"})):
        staged()
        del emitted[:]
        result = router.route(reply, decide_only=True)
        assert router._conv.pending_search_offer is None and result.source != "search_offer_declined", reply
        lapses = [fields for args, fields in emitted if args == ("decision", "search_offer_lapse")]
        assert lapses == [{"detail": {"offered_query": OFFERED, "user_msg": reply, **more}}], lapses
    staged()
    result = router.route("no", decide_only=True)
    assert result.source == "search_offer_declined" and result.handled
    assert router._conv.pending_search_offer is None


HELD = {
    "kernel": "6.18.51-standin",
    "hostname": "standin-host",
    "gpu_info": "01:00.0 VGA compatible controller: Stand-in Graphics Adapter (rev a1)",
    "memory_usage": "               total        used        free\nMem:            62Gi       8.1Gi        40Gi",
}
KERNEL = "You're running kernel 6.18.51-standin."
NOT_ELSEWHERE = "This is this machine's answer; I didn't look anywhere else: "


def _a_state_cache(h, monkeypatch):
    """The tree's own state cache on the harness's router, never started, holding HELD; it polls nothing."""
    from intergen import state_cache

    class StandIn(state_cache.StateCache):
        def refresh_dynamic(self, **_kw) -> bool:
            return False

        @staticmethod
        def _run_pipeline(*_a, **_k):
            raise AssertionError("the stand-in state cache was asked to run a pipeline")

    cache = StandIn()
    for key, value in HELD.items():
        cache._cache[key] = state_cache.CachedValue(value=value, timestamp=time.monotonic(), command="(stand-in)",
                                                    stale_after=float("inf"))
    monkeypatch.setattr(h.router, "_state_cache", cache)
    return cache


CACHE_TURNS = (
    # the turn; what the entry says (the outcome, the path-stage word); who answers; this machine's answer; the place
    ("what kernel am I running?", ("firm", None), "code", KERNEL, None),
    ("I just got back. What's the kernel?", ("firm", None), "code", KERNEL, None),
    ("what kernel am i running on the server?", ("firm", None), "code", KERNEL, ("on the server", None)),
    ("how much memory do I have?", ("none", "declined"), None, None, None),              # held, in more than one line
    ("what kernel am i running in json?", ("none", "declined"), None, None, None),       # the place changes the question
    ("what version of the kernel package is installed?", ("none", "skipped"), None, None, None),
    ("what is a kernel?", ("none", "skipped"), None, None, None),
)


@pytest.mark.parametrize("text, said, answerer, own, elsewhere", CACHE_TURNS, ids=[t[0] for t in CACHE_TURNS])
def test_the_state_cache_entry_claims_from_the_held_value_and_writes_nothing(
        h, monkeypatch, text, said, answerer, own, elsewhere):
    router = h.router
    cache = _a_state_cache(h, monkeypatch)
    written: list = []
    for name in ("emit", "path_stage", "path_entry"):
        real = getattr(router_mod.glass, name)

        def spy(*args, _real=real, _name=name, **fields):
            written.append((_name, args[:2]))
            return _real(*args, **fields)

        monkeypatch.setattr(router_mod.glass, name, spy)
    real_claim = router._claim_state_cache
    claims: list = []

    def state():
        return (_digest(router), cache.get_all(), cache._last_refresh, list(router._route_trail), len(written),
                len(h.calls), h.model_calls["n"])

    def spied(turn):
        before = state()
        first, second = real_claim(turn), real_claim(turn)
        claims.append((first, second, before == state()))
        return first

    monkeypatch.setattr(router, "_claim_state_cache", spied)
    whole, _ms = h.whole(text)
    assert "error" not in whole, whole
    (claim, again, nothing_written), = claims
    assert nothing_written, "the entry wrote while it claimed"
    assert (claim.stage, claim.outcome, claim.notes, claim.declining) == ("state_cache", said[0], (), ()), claim
    elsewhere_records = [w for w in written if w == ("emit", ("decision", "another_place"))]
    if said[0] == "none":
        assert (claim.why[0], again.why[0], again.why[2]) == (said[1], said[1], claim.why[2]), (claim, again)
        assert claim.act is None and whole["source"] != "cache", whole
        assert ["state_cache", said[1]] in whole["stages"], whole["stages"]
        assert elsewhere_records == [], written
        return
    assert (claim.answerer, claim.act[0], claim.act[2:]) == (answerer, "state_cache_answer", (own, elsewhere)), claim
    assert again.act[2:] == claim.act[2:], (claim, again)            # the same reading whenever it is taken
    assert (whole["source"], whole["winner_stage"], whole["linkage"]["kind"]) == ("cache", "state_cache", "cache"), whole
    assert whole["dispatched"] == [] and whole["model_calls"] == 0, whole
    answer = (NOT_ELSEWHERE if elsewhere else "") + own
    assert [m.content for m in router._conv.history][1:] == [answer], router._conv.history
    assert len(elsewhere_records) == (1 if elsewhere else 0), written  # the act's record, made once and by the act


def test_the_parts_of_a_question_about_another_place_are_read_before_they_are_answered_and_a_clock_is_a_probe(
        h, monkeypatch):
    router = h.router
    _a_state_cache(h, monkeypatch)
    named = {"tokyo": ("Asia/Tokyo", "Tokyo", 1), "paris": ("Europe/Paris", "Paris", 1), "brazil": ("", "Brazil", 4)}
    monkeypatch.setattr(router_mod, "_zone_named", lambda words: named.get(words))
    tokyo, paris, brazil = named["tokyo"], named["paris"], named["brazil"]
    parts = ConversationRouter._another_place_parts
    assert parts("on the server", None) == (("on the server", None, None),)
    assert parts("in tokyo", None) == (("in tokyo", None, None),)            # no clock asked: no zone is looked up
    assert parts("in tokyo", "time") == (("in tokyo", "time", tokyo),)
    assert parts("in tokyo", "date_time") == (("in tokyo", "date", tokyo), ("in tokyo", "time", tokyo))
    assert parts("in tokyo and paris", "time") == (("in tokyo", "time", tokyo), ("in paris", "time", paris))
    assert parts("in tokyo and paris", "date_time") == (
        ("in tokyo", "date", tokyo), ("in paris", "date", paris), ("in tokyo", "time", tokyo),
        ("in paris", "time", paris))
    assert parts("in brazil", "date_time") == (("in brazil", "date_time", brazil),)   # several zones: no one clock
    assert parts("in atlantis", "time") == (("in atlantis", "time", None),)
    assert parts("in tokyo and atlantis", "time") == (("in tokyo and atlantis", "time", None),)

    router.reset_conversation_state()
    turn = router_mod._LadderTurn("what kernel am I running?", decide_only=True, review_callback=None)
    turn.carried_subject, turn.has_safety_trigger, turn.route_compound_whole = False, False, False
    turn.lower_input_raw = turn.user_input.lower()
    for elsewhere, answerer in ((None, "code"), (("on the server", None), "code"), (("in tokyo", None), "code"),
                                (("in tokyo", "time"), "probe"), (("in brazil", "time"), "code"),
                                (("in atlantis", "time"), "code"), (("in tokyo and paris", "date_time"), "probe")):
        monkeypatch.setattr(router, "_state_cache_reading", lambda user_input, _e=elsewhere: (KERNEL, _e))
        before = _digest(router)
        claim = router._claim_state_cache(turn)
        assert (claim.outcome, claim.answerer, claim.act[2:]) == ("firm", answerer, (KERNEL, elsewhere)), claim
        assert _digest(router) == before

    seen: list = []
    monkeypatch.setattr(router, "_read_zone_clock",
                        lambda zone, clock: (seen.append(("read", zone, clock)), f"<{clock} of {zone}>")[1])
    monkeypatch.setattr(router_mod.glass, "emit",
                        lambda *args, **fields: seen.append(("emit", args, fields["detail"]["zone"])))
    text, linkage = router._another_place_answer(
        "what is the date and time in tokyo and paris", "in tokyo and paris", "date_time", lambda: None)
    assert [s[2] for s in seen if s[0] == "emit"] == ["Asia/Tokyo", "Europe/Paris", "Asia/Tokyo", "Europe/Paris"], seen
    assert [s for s in seen if s[0] == "read"] == [
        ("read", "Asia/Tokyo", "date"), ("read", "Europe/Paris", "date"), ("read", "Asia/Tokyo", "time"),
        ("read", "Europe/Paris", "time")], seen
    assert [s[0] for s in seen] == ["emit", "read"] * 4, seen               # each part: its record, then its reading
    assert text == ("It's <date of Asia/Tokyo> in Tokyo (Asia/Tokyo). It's <date of Europe/Paris> in Paris "
                    "(Europe/Paris). It's <time of Asia/Tokyo> in Tokyo (Asia/Tokyo). It's <time of Europe/Paris> "
                    "in Paris (Europe/Paris).")
    assert (linkage.kind, linkage.tool, linkage.renderer) == ("dispatch", "run_command", "zone_clock")


CAPABILITY_HELPERS = ("_web_capability_reading", "_command_capability_reading",
                      "_tool_capability_reading")


def _capability_turn(h, monkeypatch, text):
    """The helpers asked, the exchanges written, the records made and the result of ONE capability turn."""
    router = h.router
    h._fresh("")
    asked: list[str] = []
    records: list[str] = []
    for name in CAPABILITY_HELPERS:
        real = getattr(router, name)
        monkeypatch.setattr(router, name,
                            lambda *a, _real=real, _name=name, **k: (asked.append(_name), _real(*a, **k))[1])
    real_record = router._record
    monkeypatch.setattr(router, "_record",
                        lambda result, t0, source: (records.append(source), real_record(result, t0, source))[1])
    before = len(router._conv.history)
    result = router.route(text, decide_only=True)
    return asked, [m.content for m in router._conv.history[before:]], records, result


@pytest.mark.parametrize("text", ("are you able to browse the web and read files?",
                                  "can you look things up online and open apps?"))
def test_a_capability_question_two_helpers_would_answer_is_written_once_by_the_first(h, monkeypatch, text):
    asked, said, records, result = _capability_turn(h, monkeypatch, text)
    assert asked == ["_web_capability_reading"], asked             # the first helper answers; no later one is asked
    assert said == [text, result.text], said                        # one exchange: the question, the answer returned
    assert records == ["capability_question"], records               # the turn is recorded once
    assert result.source == "capability_question" and "search the web" in result.text, result


def test_a_capability_question_the_first_helper_declines_is_asked_of_the_next_in_order(h, monkeypatch):
    asked, said, records, result = _capability_turn(h, monkeypatch, "can you read files?")
    assert asked == list(CAPABILITY_HELPERS), asked                 # web, then command, then tool: the tool answers
    assert said == ["can you read files?", result.text] and "read files" in result.text, said
    assert records == ["capability_question"], records


CAPABILITY_TURNS = (
    # the text; the claim's outcome and its path word; which reading answers; words of its answer; the topic of the
    # decision record the claim owes where a reading declines a question that names something to run
    ("are you running as root?", ("firm", None), "own_privilege", "root", None),
    ("can you browse the web?", ("firm", None), "web", "search the web", None),
    ("how do i use pkm add?", ("firm", None), "command", "pkm", None),
    ("can you read files?", ("firm", None), "tool", "read files", None),
    ("can you search the web for the weather in paris?", ("none", "declined"), None, None, "web_search"),
    ("what time is it", ("none", "declined"), None, None, None),
)
ANSWERED = ("emit", ("decision", "capability_question"))
RUN_NOT_DESCRIBED = ("emit", ("decision", "capability_question_declined_for_dispatch"))


def _trace_writes(monkeypatch, events: list) -> None:
    """Every trace write the router makes, onto `events` in order: (writer, its first two arguments, its detail)."""
    for name in ("emit", "path_stage", "path_entry"):
        real = getattr(router_mod.glass, name)

        def spy(*args, _real=real, _name=name, **fields):
            events.append((_name, args[:2], fields.get("detail")))
            return _real(*args, **fields)

        monkeypatch.setattr(router_mod.glass, name, spy)


@pytest.mark.parametrize("text, said, which, words, owed", CAPABILITY_TURNS, ids=[t[0] for t in CAPABILITY_TURNS])
def test_the_capability_entry_claims_from_its_readings_and_writes_nothing(h, monkeypatch, text, said, which, words, owed):
    router = h.router
    written: list = []
    _trace_writes(monkeypatch, written)
    real_claim = router._claim_capability_question
    claims: list = []

    def state():
        return _digest(router), list(router._route_trail), len(written), len(h.calls), h.model_calls["n"]

    def spied(turn, **given):
        before = state()
        first, second = real_claim(turn, **given), real_claim(turn, **given)
        claims.append((first, second, before == state()))
        return first

    monkeypatch.setattr(router, "_claim_capability_question", spied)
    whole, _ms = h.whole(text)
    assert "error" not in whole, whole
    (claim, again, nothing_written), = claims
    assert nothing_written, "the entry wrote while it claimed"
    assert (claim.stage, claim.outcome, claim.declining) == ("capability_question", said[0], ()), claim
    assert (again.outcome, again.notes, again.act and again.act[2:]) == (
        claim.outcome, claim.notes, claim.act and claim.act[2:]), (claim, again)   # the same claim whenever it is made
    answers = [w for w in written if w[:2] == ANSWERED]
    run = [w for w in written if w[:2] == RUN_NOT_DESCRIBED]
    assert [w[2]["topic"] for w in run] == ([owed] if owed else []), written      # the claim's note, written once
    assert [(note[0],) + (note[1],) for note in claim.notes] == [RUN_NOT_DESCRIBED] * len(run), claim.notes
    if said[0] == "none":
        assert claim.why[0] == said[1] and claim.act is None and answers == [], (claim, written)
        assert ["capability_question", said[1]] in whole["stages"], whole["stages"]
        assert whole["source"] != "capability_question", whole
        return
    kind, _since, answered_by, (word, answer, detail) = claim.act
    assert (claim.answerer, kind, answered_by, word) == ("code", "capability_answer", which, "answers"), claim
    assert words in answer, answer
    assert (whole["source"], whole["winner_stage"], whole["linkage"]["kind"]) == (
        "capability_question", "capability_question", "code"), whole
    assert whole["dispatched"] == [] and whole["model_calls"] == 0, whole
    assert [m.content for m in router._conv.history] == [text, answer], router._conv.history   # one exchange, the act's
    assert [w[2] for w in answers] == [dict(detail)], written                     # one decision record, the act's


def _a_web_question_the_keyword_table_cannot_settle(h, monkeypatch, says_search: bool):
    """A web capability question that names something to look up, on a keyword table that finds no intent for it:
    the turn's result, what it added to the conversation, and its trace writes and embedding calls in order."""
    router = h.router
    matcher = router._semantic
    real_keywords = matcher._match_keywords
    match = type(real_keywords("hello"))
    events: list = []
    _trace_writes(monkeypatch, events)
    monkeypatch.setattr(matcher, "_match_keywords", lambda query: (
        match(intent_id=None, score=0.0, layer="keyword") if query.startswith("web search for ")
        else real_keywords(query)))

    def embedding(query):
        events.append(("embedding", query))
        if says_search:
            return match(intent_id="web_search", score=1.0, layer="embedding", tool_name="web_search")
        return match(intent_id=None, score=0.0, layer="embedding")

    monkeypatch.setattr(matcher, "_match_embeddings", embedding)
    h._fresh("")
    before = len(router._conv.history)
    result = router.route(UNSETTLED, decide_only=True)
    return result, [m.content for m in router._conv.history[before:]], events


UNSETTLED = "can you search the web for the weather in paris?"
SAYS = pytest.mark.parametrize("says_search", (True, False), ids=("the embedding says a search", "it says none"))


@SAYS
def test_a_web_question_the_keyword_table_cannot_settle_asks_the_embedding_once_then_is_run_or_answered(
        h, monkeypatch, says_search):
    result, said, events = _a_web_question_the_keyword_table_cannot_settle(h, monkeypatch, says_search)
    noted = [i for i, e in enumerate(events) if e[0] == "path_stage" and e[1][0] == "capability_question"]
    assert len(noted) == 1, events
    entry = events[:noted[0] + 1]                                    # everything up to the entry's own path note
    assert [e for e in entry if e[0] == "embedding"] == [("embedding", "web search for the weather in paris")], entry
    asked = entry.index(("embedding", "web search for the weather in paris"))
    answers = [i for i, e in enumerate(entry) if e[:2] == ANSWERED]
    run = [i for i, e in enumerate(entry) if e[:2] == RUN_NOT_DESCRIBED]
    if says_search:                                                  # a search: the question is run, not described
        assert events[noted[0]][1] == ("capability_question", "declined"), events[noted[0]]
        assert answers == [] and len(run) == 1 and run[0] > asked, entry
        assert entry[run[0]][2] == {"topic": "web_search", "target": "the weather in paris"}, entry[run[0]]
        assert result.source != "capability_question", result
    else:                                                            # no search named: the capability is described
        assert events[noted[0]][1] == ("capability_question", "matched"), events[noted[0]]
        assert run == [] and len(answers) == 1 and answers[0] > asked, entry
        assert result.source == "capability_question" and said == [UNSETTLED, result.text], (result, said)


@SAYS
def test_the_capability_claim_leaves_the_embedding_to_its_act_and_is_made_again_with_what_it_said(
        h, monkeypatch, says_search):
    router = h.router
    real_claim, real_act = router._claim_capability_question, router._act_capability_answer
    claims: list = []
    asking: list = []

    def spied(turn, **given):
        asking.append("claim")
        try:
            claim = real_claim(turn, **given)
        finally:
            asking.pop()
        claims.append((given, claim))
        return claim

    def act(turn, claim):
        asking.append("act")
        try:
            return real_act(turn, claim)
        finally:
            asking.pop()

    monkeypatch.setattr(router, "_claim_capability_question", spied)
    monkeypatch.setattr(router, "_act_capability_answer", act)
    real_says = router._embedding_says_web_search
    asked: list = []
    monkeypatch.setattr(router, "_embedding_says_web_search",
                        lambda target: (asked.append((list(asking), target)), real_says(target))[1])
    _result, _said, _events = _a_web_question_the_keyword_table_cannot_settle(h, monkeypatch, says_search)
    (first_given, first), (second_given, second) = claims
    assert first_given == {} and (first.outcome, first.notes) == ("conditional", ()), first
    assert first.act[0] == "capability_answer" and first.act[2:] == ("web", ("unsettled", "the weather in paris")), first
    assert second_given == {"since": first.act[1], "embedding_says": says_search}, second_given
    assert second.outcome == ("none" if says_search else "firm"), second
    in_the_entry = [who for who, _target in asked if who]
    assert in_the_entry == [["act"]], asked                         # the act asks once; no claim ever asks
