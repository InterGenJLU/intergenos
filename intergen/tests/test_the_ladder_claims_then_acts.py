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
* the current-data offer: the entry claims its offer from a reading (the words, what the offer slot then holds, the
  record's detail) while nothing is written, and its act makes the offer once; an entry that does not claim hands its
  reason to its path-stage note in the order it was given, a list still a list; where the request names a search the
  record of stepping aside is the claim's note; where only the embedding can say, the act asks it once and the claim is
  made again with what it said;
* an explicit web search: the entry claims the search a recognised target names, with the gates its act passes; the
  target's analysis is read as a value and its decision record is the claim's note, written once and before the
  search is dispatched, a list in it still a list; a target that splits is left to the entries below; where only the
  embedding can say, the act asks it once; a turn that forbids tools has the search stopped at the act's own gate,
  also when an earlier entry's act answered nothing first; a claim that names a tool names gates of a closed table;
* a staged action offer: an acceptance (a bare yes, a yes that restates it, the person's own words for the staged
  action) or a bare no is claimed while the offer stays staged, an acceptance with the gates its act passes and the
  tool the offer was staged for; a yes or a no with more after it hands the tail to the entries below as the claim's
  change (the turn's text and its safety reading, the working notes route() reads after the answer), its record the
  claim's note; any other reply lets the offer lapse, and the turn keeps what lapsed as it was held;
* the one question the follow-up path asked: a bare name in reply is claimed for a re-entry of the ladder with the
  resolved ask and the gates a dispatch there passes, while the question stays pending; its act clears the question
  and re-enters, and where no route handles the resolved ask the stage is noted declined and the ladder resumes; a
  turn that forbids tools has the re-entry's dispatch stopped at its own gate; any other reply lets the question
  lapse as the claim's change; a claim that re-enters the ladder names gates of the closed table or its act does not
  run;
* "do it" after an earlier ask: with a conversation behind it and no action offer staged it is claimed for a re-entry
  of the ladder with that ask, found past the turns that name no action of their own, and the gates a dispatch there
  passes; the claim writes nothing; its act re-enters, the ladder's own route dispatches the ask, and where no route
  handles it the stage is noted declined and the ladder resumes at the entries below; a turn that forbids tools has
  the re-entry's dispatch stopped at its own gate; with no earlier ask the entry declines and nothing is re-entered,
  and with no conversation, an offer staged or any other reply it is skipped, each with its note and no change;
* a request for a direct answer: a request that is not split is claimed for one attempt, conditionally, with no tool
  and no gate named, the same claim whenever it is made, while nothing is written, dispatched or asked; its act makes
  the attempt once and an answer is noted matched; where no class answers, the stage is noted declined with what the
  attempt ran (nothing, a probe that gave no reading, a class's own verdict) and the ladder resumes at the entries
  below; the attempt's working notes are cleared on both paths; a turn that forbids tools has the attempt's probe
  stopped at the fixed command's own gate; a split request is skipped with its note and nothing is attempted;
* a command the person typed: a package-manager command, bare or inside a sentence, is claimed for a re-entry of the
  ladder with the command read without its prefix and the gates a dispatch there passes, conditionally, the same
  claim whenever it is made, while nothing is written, dispatched or asked; the claim reads the text as the person
  sent it; its act re-enters once and the ladder's own route dispatches the command, noted matched with the command;
  where no route handles it the stage is noted declined with the command and the ladder resumes at the entries below;
  a turn that forbids tools has the re-entry's dispatch stopped at its own gate; a request that carries a forget is
  skipped and not read for a command, and a turn with no such command is declined, each with its note and no change;
* a follow-up that asks for an action: one whose object the turn names or the conversation resolves is claimed for a
  re-entry of the ladder with the resolved text and the gates a dispatch there passes, conditionally, the same claim
  whenever it is made, while nothing is written, dispatched or asked; its act sets the turn's carried-subject reading
  and re-enters once; where no route acts on the text the stage is noted declined, then the carried subject is
  recorded where there is one, and the ladder resumes at the entries below; one with nothing to act on, whose kind of
  action has a question, is claimed firmly and its act records the gap and asks the one question; a turn the entry
  does not claim gets its note, its reading committed by the walk and, where it carries a subject, that record after
  the note; the claim leaves the turn and the conversation as they were;
* the notes a claim owes after its path-stage note are written after it, checked with its other notes before the
  first write, and refused on a claim that gives no path-stage note;
* a declining change names a slot the walk knows, or it is refused: a reading of the turn, a field of the
  conversation, or one of the router's working notes for the turn and no other attribute of the router; an entry that
  does not claim gives its path-stage note;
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
from intergen import trace as trace_mod
from intergen.tests.held_decline import held_place
from intergen.interfaces.semantic import MatchResult
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import HandedOn, LLMResponse, RouteResult, ToolCall
from intergen.router import Claim, ConversationRouter
from intergen.safety import irreversible_act_answer
from intergen.state_cache import StateCache
from intergen.tests.routing_suite import harness
from intergen.tools.open_application import OpenApplicationTool

INVENTORY = frozenset({"sshd.service", "nginx.service"})


@pytest.fixture(scope="module")
def h():
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, "locked", INVENTORY)
    try:
        yield made
    finally:
        made.close()


@pytest.fixture(autouse=True)
def _without_the_record_of_the_class(monkeypatch):
    """The dispatch asks the class of a turn before its first act and writes one record of what the classifier said,
    classifier_choice. Its own cases hold that record (test_the_walk_asks_the_class_at_its_one_acting_place.py). The
    cases here hold what the walk and each entry write, whole and in order: the class is asked as ever, and that one
    record is left out of what they see."""
    asks = ConversationRouter._class_of_the_turn

    def ask(self, turn, dispatch):
        write = router_mod.glass.emit
        with pytest.MonkeyPatch.context() as meanwhile:
            meanwhile.setattr(router_mod.glass, "emit", lambda *a, **kw: (
                None if a[:2] == ("decision", "classifier_choice") else write(*a, **kw)))
            return asks(self, turn, dispatch)

    monkeypatch.setattr(ConversationRouter, "_class_of_the_turn", ask)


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


def _observed_turn_notes(router) -> dict:
    """Read each note where the router reads it, including a private request."""
    notes = dict(router._conv.turn)
    for owner in reversed(type(router).__mro__):
        for name, descriptor in vars(owner).items():
            if isinstance(descriptor, router_mod._TurnNote):
                try:
                    value = getattr(router, name)
                    # Reading a default does not mean a note was written.
                    # Preserve absent keys while observing the active store.
                    if name in descriptor._notes(router):
                        notes[name] = value
                    else:
                        notes.pop(name, None)
                except AttributeError:
                    notes.pop(name, None)
    return notes


def _digest(router) -> str:
    """Every conversation field and the active request's working notes."""
    fields = {name: _canon(value) for name, value in sorted(vars(router._conv).items())}
    fields["active_request_notes"] = _canon(_observed_turn_notes(router))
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
        "notes", "act", "after_why"]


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


@pytest.mark.parametrize("fields, said", [
    ({"tool": "web_search", "gates": ("turn_forbids_tools", "the_weather")}, "a gate outside the table: 'the_weather'"),
    ({"tool": "web_search"}, "no gate its act passes"),
], ids=["a gate outside the table", "a tool and no gate"])
def test_a_claim_that_names_a_tool_names_gates_of_the_closed_table_or_its_act_does_not_run(h, monkeypatch, fields, said):
    assert router_mod.LADDER_GATES == ("turn_forbids_tools", "destructive_barrier", "registry")
    seen: list = []
    entries, acts = _one_claiming_entry(seen, **fields)
    with pytest.raises(ValueError, match=said):
        _walk_stand_ins(h, monkeypatch, entries, acts)
    assert seen == ["claim"]                                         # refused before the act
    del seen[:]
    entries, acts = _one_claiming_entry(seen, tool="web_search", gates=router_mod.LADDER_GATES)
    assert _walk_stand_ins(h, monkeypatch, entries, acts).handled and seen == ["claim", "act"]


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
    ("", "empty_input", "empty_input", ["empty_input"], ""),
    ("who are you?", "identity", "identity", ["direct_answer", "identity"], ""),
    ("thanks", "gratitude_closure", "bare_affirmative_guard", ["bare_affirmative_guard"], ""),
    ("yes", "affirmative_no_offer", "bare_affirmative_guard", ["bare_affirmative_guard"], ""),
    ("what time is it", "direct_answer", "direct_answer", ["direct_answer"], ""),
    ("how much free space is on the disk", "keyword", "keyword", ["direct_answer", "keyword"], ""),
    ("sudo pkm install steam", "keyword", "typed_package_command", ["direct_answer", "typed_package_command"], ""),
    ("open the application calculator", "keyword", "follow_up_action",
     ["direct_answer", "file_lifecycle", "llm_freeform", "direct_answer", "follow_up_action"],
     "what is the capital of peru"),
    ("install it", "keyword", "follow_up_action",
     ["direct_answer", "file_lifecycle", "llm_freeform", "direct_answer", "follow_up_action"], "hello there"),
    ("what is my ip", "ip_answer", "ip", ["direct_answer", "ip"], ""),
    ("what's my ip on that server?", "ip_answer", "ip", ["direct_answer", "ip"], ""),
    ("how do i take a screenshot", "explain", "explain", ["direct_answer", "explain"], ""),
    ("how do i fold a paper crane", "llm_freeform", "explain", ["direct_answer", "explain"], ""),
    # A question about what the assistant does: the direct-answer entry is
    # skipped before its probe, and the explain entry answers it.
    ("what can you do", "identity", "identity", ["explain"], ""),
    ("take a screenshot", "keyword", "keyword", ["direct_answer", "keyword"], ""),
    ("is sshd running on the server", "keyword", "keyword", ["direct_answer", "keyword"], ""),
    ("can you take a screenshot?", "keyword", "keyword", ["direct_answer", "keyword"], ""),
    ("can you restart services?", "capability_question", "capability_question",
     ["capability_question"], ""),
    ("what time is it and how much memory do i have", "decomposed", "decomposed", ["decomposed"], ""),
    ("who wrote hamlet and what year was linux created", "llm_freeform", "llm_freeform",
     ["file_lifecycle", "llm_freeform"], ""),
    ("what is my home directory and my shell on that server", "keyword", "keyword", ["keyword"], ""),
)


@pytest.mark.parametrize("text, source, stage, claiming, prior", PHRASINGS,
                         ids=[p[0] or "(empty)" for p in PHRASINGS])
def test_a_separated_entry_claims_without_writing_dispatching_or_asking_the_model(
        h, monkeypatch, text, source, stage, claiming, prior):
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
    whole, _ms = h.whole(text, prior)
    assert "error" not in whole, whole
    assert faults == []
    assert whole["source"] == source and whole["winner_stage"] == stage, whole
    assert claimed == claiming, claimed                                 # the prior turn's, then this turn's: the winner last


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
    assert claim.gates == ("turn_forbids_tools", "registry"), claim    # a claim that names a tool names its gates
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
    kind, _since, answered_by, (word, answer, detail), notes = claim.act
    assert (claim.answerer, kind, answered_by, word) == ("code", "capability_answer", which, "answers"), claim
    assert notes == (), notes                           # no reading of these rows asks the keyword question
    assert words in answer, answer
    assert (whole["source"], whole["winner_stage"], whole["linkage"]["kind"]) == (
        "capability_question", "capability_question", "code"), whole
    assert whole["dispatched"] == [] and whole["model_calls"] == 0, whole
    assert [m.content for m in router._conv.history] == [text, answer], router._conv.history   # one exchange, the act's
    assert [w[2] for w in answers] == [dict(detail)], written                     # one decision record, the act's


def _a_web_question_the_keyword_table_cannot_settle(h, monkeypatch, says_search: bool, text: "str | None" = None):
    """A web capability question that names something to look up (or `text`), on a keyword table that finds no intent
    for it: the turn's result, what it added to the conversation, and its trace writes and embedding calls in order."""
    router = h.router
    matcher = router._semantic
    real_keywords = matcher._match_keywords
    match = type(real_keywords("hello"))
    events: list = []
    _trace_writes(monkeypatch, events)
    monkeypatch.setattr(matcher, "_match_keywords", lambda query: (
        match(intent_id=None, score=0.0, layer="keyword")
        if query.startswith(("web search for ", "do a web search for "))
        else real_keywords(query)))

    def embedding(query):
        events.append(("embedding", query))
        if says_search:
            return match(intent_id="web_search", score=1.0, layer="embedding", tool_name="web_search")
        return match(intent_id=None, score=0.0, layer="embedding")

    monkeypatch.setattr(matcher, "_match_embeddings", embedding)
    h._fresh("")
    before = len(router._conv.history)
    result = router.route(text or UNSETTLED, decide_only=True)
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
    assert first.act[0] == "capability_answer" and first.act[2:] == ("web", ("unsettled", "the weather in paris"), ()), first
    assert second_given == {"since": first.act[1], "embedding_says": says_search}, second_given
    assert second.outcome == ("none" if says_search else "firm"), second
    in_the_entry = [who for who, _target in asked if who]
    assert in_the_entry == [["act"]], asked                         # the act asks once; no claim ever asks


# ----------------------------------------------------------------------------- the current-data offer

DOW = "what is the dow trading at right now?"
DOW_QUERY = "dow trading at right now"
NO_ROUTE = "a stand-in notice: this machine has no route to the internet"
SEARCH_NAMED = "do a web search for the weather in paris"
OFFER_MADE = ("emit", ("decision", "current_data_offer"))
RUN_NOT_OFFERED = ("emit", ("decision", "current_data_offer_declined_for_dispatch"))
# The fail-out checks an offer's reason names: fourteen, a question about
# this machine's own parts among them (router._asks_about_this_machine: a
# question about this machine is read here, never offered a search).
CHECKS_TESTED = 14


def _path_notes(monkeypatch, notes: list) -> None:
    """Every path-stage note the router writes, onto `notes`: (stage, word, its fields in the order given)."""
    real = router_mod.glass.path_stage

    def spy(stage, outcome, **why):
        notes.append((stage, outcome, list(why.items())))
        return real(stage, outcome, **why)

    monkeypatch.setattr(router_mod.glass, "path_stage", spy)


def _claims_twice(h, monkeypatch, name: str, written: list, claims: list) -> None:
    """The entry `name` made twice wherever the walk makes it: (the claim, the claim again, whether nothing was written
    between the two — the conversation, the route trail, the trace, a dispatch, the model)."""
    router = h.router
    real_claim = getattr(router, name)

    def state():
        return _digest(router), list(router._route_trail), len(written), len(h.calls), h.model_calls["n"]

    def spied(turn, **given):
        before = state()
        first, second = real_claim(turn, **given), real_claim(turn, **given)
        claims.append((first, second, before == state()))
        return first

    monkeypatch.setattr(router, name, spied)


def _a_turn(text: str):
    made = router_mod._LadderTurn(text, decide_only=True, review_callback=None)
    made.original_input, made.forget_in_compound, made.web_clauses = text, False, ()
    return made


@pytest.mark.parametrize("notice, registered", [(None, True), (NO_ROUTE, True), (None, False)],
                         ids=["a search can be offered", "no route to the internet", "no web search is registered"])
def test_the_current_data_entry_claims_its_offer_and_the_act_makes_it_once(h, monkeypatch, notice, registered):
    router = h.router
    monkeypatch.setattr(router_mod, "web_search_route_notice", lambda: notice)
    if not registered:
        names = router._tools.get_all_names
        monkeypatch.setattr(router._tools, "get_all_names", lambda: [n for n in names() if n != "web_search"])
    written, notes, claims = [], [], []
    _trace_writes(monkeypatch, written)
    _path_notes(monkeypatch, notes)
    _claims_twice(h, monkeypatch, "_claim_current_data_offer", written, claims)
    whole, _ms = h.whole(DOW)
    assert "error" not in whole, whole
    (claim, again, nothing_written), = claims
    assert nothing_written, "the entry wrote while it claimed"
    assert (claim.stage, claim.outcome, claim.answerer, claim.notes) == (
        "current_data_offer", "firm", "offer", ()), claim
    assert [slot for slot, _value in claim.declining] == ["turn:subject_names"], claim  # shared where passed over
    assert again.act[2] == claim.act[2], (claim, again)              # the same reading whenever it is made
    kind, _since, (word, _why, answer, staged, _detail) = claim.act
    assert (kind, word) == ("current_data_offer_made", "offers"), claim
    offers_a_search = registered and notice is None
    assert staged == (((DOW_QUERY,) if offers_a_search else (None,)) if registered else ()), staged
    assert (f'for "{DOW_QUERY}", and nothing has been sent yet' in answer) == offers_a_search, answer
    assert (answer == notice) == bool(notice), answer
    assert router._conv.pending_search_offer == (DOW_QUERY if offers_a_search else None)       # staged by the act alone
    assert (whole["source"], whole["winner_stage"], whole["linkage"]["kind"]) == (
        "current_data_offer", "current_data_offer", "code"), whole
    assert whole["dispatched"] == [] and whole["model_calls"] == 0, whole
    assert [m.content for m in router._conv.history] == [DOW, answer], router._conv.history    # one exchange
    assert [w[2] for w in written if w[:2] == OFFER_MADE] == [
        {"web_available": offers_a_search, "web_registered": registered}], written       # one decision record
    (_stage, said, fields), = [n for n in notes if n[0] == "current_data_offer"]
    assert said == "matched", notes
    assert [name for name, _value in fields] == [
        "pattern", "matched_text", "fail_outs_tested", "reason", "dur_ms", "source", "linkage"], fields
    tested = dict(fields)["fail_outs_tested"]
    assert type(tested) is list and len(tested) == CHECKS_TESTED, tested                 # a list is written as a list
    assert "_asks_about_this_machine" in tested, tested


def test_a_request_the_current_data_entry_does_not_claim_hands_its_reason_to_the_path_note(h, monkeypatch):
    router = h.router
    h._fresh("")
    before = _digest(router)
    named = router._claim_current_data_offer(_a_turn(SEARCH_NAMED))
    assert (named.outcome, named.why[0], named.act, named.declining) == ("none", "declined", None, ()), named
    assert router_mod._as_written(named.why[2]) == {
        "failed_out": "_recognised_web_dispatch", "target": "the weather in paris",
        "fail_outs_tested": router_mod._as_written(dict(named.why[2])["fail_outs_tested"]),
        "reason": "an explicit search is run, not offered"}, named.why
    assert [name for name, _value in named.why[2]] == ["failed_out", "target", "fail_outs_tested", "reason"]
    (writer, arguments, fields), = named.notes                       # the record of stepping aside is the claim's note
    assert (writer, arguments) == RUN_NOT_OFFERED and router_mod._as_written(dict(fields)["detail"]) == {
        "target": "the weather in paris"}, named.notes
    for skipped, reason in ((("forget_in_compound", True), "the request carries a forget"),
                            (("web_clauses", ("a clause",)), "the turn asks for a web search")):
        turn = _a_turn(DOW)
        setattr(turn, *skipped)
        claim = router._claim_current_data_offer(turn)
        assert (claim.outcome, claim.why[0], dict(claim.why[2]), claim.notes) == (
            "none", "skipped", {"reason": reason}, ()), claim
    assert _digest(router) == before                                 # none of the claims wrote the conversation

    written, notes, claims = [], [], []
    _trace_writes(monkeypatch, written)
    _path_notes(monkeypatch, notes)
    _claims_twice(h, monkeypatch, "_claim_current_data_offer", written, claims)
    whole, _ms = h.whole("what is the capital of peru")
    assert "error" not in whole and whole["source"] != "current_data_offer", whole
    (claim, again, nothing_written), = claims
    assert nothing_written and (claim.outcome, claim.why[0], claim.notes) == ("none", "declined", ()), claim
    assert again.why[2] == claim.why[2] and dict(claim.why[2])["reason"], claim
    (_stage, said, fields), = [n for n in notes if n[0] == "current_data_offer"]
    assert said == "declined", notes
    assert [name for name, _value in fields] == [name for name, _value in claim.why[2]] + ["dur_ms"], fields
    assert dict(fields)["reason"] == dict(claim.why[2])["reason"], fields
    assert [w for w in written if w[:2] in (OFFER_MADE, RUN_NOT_OFFERED)] == [], written


@SAYS
def test_the_current_data_claim_leaves_the_embedding_to_its_act_and_is_made_again_with_what_it_said(
        h, monkeypatch, says_search):
    router = h.router
    real_claim, real_act = router._claim_current_data_offer, router._act_current_data_offer_made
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

    monkeypatch.setattr(router, "_claim_current_data_offer", spied)
    monkeypatch.setattr(router, "_act_current_data_offer_made", act)
    monkeypatch.setattr(router_mod, "web_search_route_notice", lambda: None)
    real_says = router._embedding_says_web_search
    asked: list = []
    monkeypatch.setattr(router, "_embedding_says_web_search",
                        lambda target: (asked.append((list(asking), target)), real_says(target))[1])
    _result, _said, events = _a_web_question_the_keyword_table_cannot_settle(h, monkeypatch, says_search, SEARCH_NAMED)
    (first_given, first), (second_given, second) = claims
    assert first_given == {} and (first.outcome, first.notes) == ("conditional", ()), first
    assert first.act[0] == "current_data_offer_made" and first.act[2] == ("unsettled", "the weather in paris"), first
    assert second_given == {"since": first.act[1], "embedding_says": says_search}, second_given
    assert [who for who, _target in asked if who] == [["act"]], asked                    # the act asks once; no claim does
    noted = [i for i, e in enumerate(events) if e[0] == "path_stage" and e[1][0] == "current_data_offer"]
    assert len(noted) == 1, events
    entry = events[:noted[0] + 1]                                    # everything up to the entry's own path note
    asked_at = entry.index(("embedding", "web search for the weather in paris"))
    aside = [i for i, e in enumerate(entry) if e[:2] == RUN_NOT_OFFERED]
    if says_search:                                                  # a search: it is run, not offered
        assert second.outcome == "none" and events[noted[0]][1] == ("current_data_offer", "declined"), second
        assert len(aside) == 1 and aside[0] > asked_at and entry[aside[0]][2] == {"target": "the weather in paris"}, entry
    else:                                                            # no search named: the entry goes on to its own reasons
        assert aside == [] and second.outcome in ("firm", "none") and second.notes == (), second
        assert events[noted[0]][1][1] == ("matched" if second.outcome == "firm" else "declined"), events[noted[0]]


# A search the keyword table cannot settle whose subject the claim reads: SEARCH_NAMED opens with "do", so it is read
# as an asked sentence, and the claim reads that sentence for this machine's parts; the same search typed without "do"
# holds no asked sentence and is no question about this machine (router._asks_about_this_machine), so the claim reads
# no subject for it.
READ_UNSETTLED = SEARCH_NAMED


@SAYS
def test_the_unsettled_current_data_claim_and_its_act_read_the_machines_names_once(h, monkeypatch, says_search):
    """The claim reads the turn's subject with the machine's names and hands them on with what it claims, so its act's
    second evaluation, and the entries below it where the act answers nothing, read the machine no more that turn."""
    import intergen.subject_kinds as kinds
    reads: list = []
    monkeypatch.setattr(kinds, "read_subject_names", lambda root: reads.append(root) or {})
    monkeypatch.setattr(router_mod, "web_search_route_notice", lambda: None)
    _a_web_question_the_keyword_table_cannot_settle(h, monkeypatch, says_search, READ_UNSETTLED)
    assert reads == ["/"], reads


# ----------------------------------------------------------------------------- the explicit web search

TARGET = "the weather in paris"
SPLITS = "do a web search for the weather in paris and what is the news in london"
FORBIDS = "do a web search for the weather in paris, without using any tools"
ANALYSED = ("emit", ("decision", "decompose"))
SIMPLE = {"is_compound": False, "needs_decomposition": False}


def _entry_window(events: list, stage: str, after: str) -> list:
    """The trace writes between the path note of the entry `after` and the path note of `stage`, the latter included."""
    def noted(name):
        (at,) = [i for i, e in enumerate(events) if e[0] == "path_stage" and e[1][0] == name]
        return at
    return events[noted(after) + 1:noted(stage) + 1]


def test_the_explicit_search_entry_claims_the_search_and_owes_the_record_of_its_targets_analysis(h, monkeypatch):
    router = h.router
    written, claims = [], []
    _trace_writes(monkeypatch, written)
    _claims_twice(h, monkeypatch, "_claim_explicit_web_search", written, claims)
    whole, _ms = h.whole(SEARCH_NAMED)
    assert "error" not in whole, whole
    (claim, again, nothing_written), = claims
    assert nothing_written, "the entry wrote while it claimed"
    assert (claim.stage, claim.outcome, claim.answerer, claim.tool, claim.arguments, claim.gates, claim.declining) == (
        "explicit_web_search", "firm", "tool", "web_search", (("query", TARGET),),
        ("turn_forbids_tools", "registry"), (("conv:pending_search_offer", None),)), claim
    assert claim.act[0] == "explicit_search_run", claim
    assert again.act[2] == claim.act[2] == ("runs", TARGET, claim.notes, TARGET), claim   # its own target
    (writer, arguments, fields), = claim.notes
    assert (writer, arguments) == ANALYSED and router_mod._as_written(dict(fields)["detail"]) == SIMPLE, claim.notes
    assert (whole["source"], whole["winner_stage"]) == ("explicit_web_search", "explicit_web_search"), whole
    assert whole["dispatched"] == [["web_search", {"query": TARGET}]], whole          # the act's one dispatch
    entry = _entry_window(written, "explicit_web_search", "current_data_offer")
    assert [e[2] for e in entry if e[:2] == ANALYSED] == [SIMPLE], entry             # written once, by the walk
    assert entry[-1][1] == ("explicit_web_search", "matched"), entry


def test_a_search_target_that_splits_is_left_to_the_entries_below_and_its_record_holds_lists(h, monkeypatch):
    router = h.router
    h._fresh("")
    before = _digest(router)
    claim = router._claim_explicit_web_search(_a_turn(SPLITS))
    assert (claim.outcome, claim.why[0], dict(claim.why[2]), claim.act) == (
        "none", "declined", {"reason": "no explicit web-search ask"}, None), claim
    (writer, arguments, fields), = claim.notes
    detail = dict(fields)["detail"]
    assert (writer, arguments) == ANALYSED and type(dict(detail)["sub_queries"]) is router_mod._Listed, claim.notes
    record = router_mod._as_written(detail)
    assert record["needs_decomposition"] is True and type(record["sub_queries"]) is list, record
    assert type(record["matched_signals"]) is list and len(record["sub_queries"]) >= 2, record
    router_mod._require_immutable(claim.notes)                       # held as immutable data
    emitted: list = []
    monkeypatch.setattr(router_mod.glass, "emit", lambda *args, **given: emitted.append((args, given)))
    target = router._explicit_search_reading(SPLITS)[1]
    assert emitted == []                                             # the reading wrote nothing
    from intergen import decomposer
    monkeypatch.setattr(decomposer.glass, "emit", lambda *args, **given: emitted.append((args, given)))
    decomposer.analyze_query(target, router._hardware_tier)
    assert emitted == [(("decision", "decompose"), {"detail": record})], emitted     # the record analyze_query writes
    turn = _a_turn(SEARCH_NAMED)
    turn.forget_in_compound = True
    claim = router._claim_explicit_web_search(turn)
    assert (claim.outcome, claim.why[0], dict(claim.why[2]), claim.notes) == (
        "none", "skipped", {"reason": "the request carries a forget"}, ()), claim
    claim = router._claim_explicit_web_search(_a_turn("what is the capital of peru"))
    assert (claim.outcome, claim.why[0], claim.notes) == ("none", "declined", ()), claim
    assert _digest(router) == before


@SAYS
def test_the_explicit_search_claim_leaves_the_embedding_to_its_act_and_is_made_again_with_what_it_said(
        h, monkeypatch, says_search):
    router = h.router
    real_claim, real_act = router._claim_explicit_web_search, router._act_explicit_search_run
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

    monkeypatch.setattr(router, "_claim_explicit_web_search", spied)
    monkeypatch.setattr(router, "_act_explicit_search_run", act)
    monkeypatch.setattr(router, "_claim_current_data_offer", lambda turn, **given: Claim(
        "current_data_offer", why=("declined", None, (("reason", "a stand-in: this entry steps aside"),))))
    real_says = router._embedding_says_web_search
    asked: list = []
    monkeypatch.setattr(router, "_embedding_says_web_search",
                        lambda target: (asked.append((list(asking), target)), real_says(target))[1])
    result, _said, events = _a_web_question_the_keyword_table_cannot_settle(h, monkeypatch, says_search, SEARCH_NAMED)
    (first_given, first), (second_given, second) = claims
    assert first_given == {} and (first.outcome, first.notes, first.tool) == ("conditional", (), "web_search"), first
    assert first.act[0] == "explicit_search_run" and first.act[2] == ("unsettled", TARGET), first
    assert first.gates == ("turn_forbids_tools", "registry"), first
    assert second_given == {"since": first.act[1], "embedding_says": says_search}, second_given
    assert [who for who, _target in asked if who] == [["act"]], asked                    # the act asks once; no claim does
    entry = _entry_window(events, "explicit_web_search", "current_data_offer")
    # The embedding is asked once a turn, at its top, by the person's-word rung, which reads every floor
    # (_ladder_search_word): the one ask stands before this entry's window, and the act reads its answer
    # (_turn_embedding_answers) instead of asking again, so everything in the window follows the ask.
    before = _entry_window(events, "current_data_offer", "empty_input")
    assert [e for e in before if e[0] == "embedding"] == [("embedding", "web search for " + TARGET)], before
    assert [e for e in entry if e[0] == "embedding"] == [], entry
    asked_at = -1
    analysed = [i for i, e in enumerate(entry) if e[:2] == ANALYSED]
    if says_search:                                                  # a search: analysed, then run
        assert second.outcome == "firm" and len(analysed) == 1 and analysed[0] > asked_at, (second, entry)
        assert entry[-1][1] == ("explicit_web_search", "matched") and result.source == "explicit_web_search", entry
        assert h.calls == [["web_search", {"query": TARGET}]], h.calls
    else:                                                            # no search named: nothing analysed, nothing run
        assert second.outcome == "none" and second.notes == () and analysed == [], (second, entry)
        assert entry[-1][1] == ("explicit_web_search", "declined") and result.source != "explicit_web_search", entry
        assert [c for c in h.calls if c[0] == "web_search"] == [], h.calls


def test_a_turn_that_forbids_tools_has_its_search_stopped_at_the_acts_gate_after_an_earlier_act_answered_nothing(
        h, monkeypatch):
    router = h.router
    seen: list = []
    steps = list(router_mod.LADDER_STEPS)
    steps.insert(steps.index("_claim_explicit_web_search"), "_claim_stand_in")
    monkeypatch.setattr(router_mod, "LADDER_STEPS", tuple(steps))
    monkeypatch.setattr(router_mod, "LADDER_ACTS", router_mod.LADDER_ACTS + ("stand_in",))
    monkeypatch.setattr(router, "_claim_stand_in", lambda turn: (seen.append("an earlier claim"), Claim(
        None, "conditional", answerer="code", act=("stand_in",)))[1], raising=False)
    monkeypatch.setattr(router, "_act_stand_in", lambda turn, claim: seen.append("its act answers nothing"),
                        raising=False)
    real_claim, real_act = router._claim_explicit_web_search, router._act_explicit_search_run
    claims: list = []
    monkeypatch.setattr(router, "_claim_explicit_web_search",
                        lambda turn, **given: (seen.append("the search's claim"), claims.append(real_claim(turn, **given)),
                                               claims[-1])[2])
    monkeypatch.setattr(router, "_act_explicit_search_run",
                        lambda turn, claim: (seen.append("the search's act"), real_act(turn, claim))[1])
    written: list = []
    _trace_writes(monkeypatch, written)
    h._fresh("")
    result = router.route(FORBIDS, decide_only=True)
    assert seen == ["an earlier claim", "its act answers nothing", "the search's claim", "the search's act"], seen
    (claim,) = claims
    assert (claim.outcome, claim.tool, claim.gates) == ("firm", "web_search", ("turn_forbids_tools", "registry")), claim
    assert h.calls == [], h.calls                                    # the gate stopped the dispatch
    assert result.handled and result.text.startswith("I did not run it"), result
    assert result.source == "explicit_web_search", result.source
    declined = [w[2] for w in written if w[:2] == ("emit", ("decision", "dispatch_declined"))]
    assert [(d["tool"], d["reason"]) for d in declined] == [("web_search", "turn_text_forbids_tools")], declined


# ----------------------------------------------------------------------------- a staged action offer

ACTION_OFFER = ("uname -r", "run_command", "what does uname -r do")
PACKAGE_OFFER = ("pkm install htop", "manage_packages", "install htop", {"action": "install", "packages": ["htop"]})
ACT_GATES = ("turn_forbids_tools", "registry")
NEW_QUESTION = "what is the capital of peru"
TAIL_ROUTED = {"reason": "the reply's tail is routed on its own"}


def _staged_action(router, offer=ACTION_OFFER) -> str:
    router.reset_conversation_state()
    router._conv.pending_action_offer = offer
    return _digest(router)


def _reply(text: str):
    return router_mod._LadderTurn(text, decide_only=True, review_callback=None)


@pytest.mark.parametrize("reply, more", [
    ("yes", {}),
    ("yes, go ahead", {"restated_acceptance": True, "tail": "go ahead"}),
    ("run it", {"own_words": True, "tool": "run_command", "arguments": None}),
], ids=["a bare yes", "a yes that restates the acceptance", "the person's own words"])
def test_an_acceptance_of_a_staged_action_offer_is_claimed_with_its_gates_while_the_offer_stays_staged(h, reply, more):
    router = h.router
    before = _staged_action(router)
    claim = router._claim_pending_action_offer(_reply(reply))
    assert (claim.outcome, claim.answerer, claim.tool, claim.gates) == ("firm", "tool", "run_command", ACT_GATES), claim
    assert claim.arguments == (("command", "uname -r"),) and claim.declining == () and claim.notes == ()
    kind, _since, command, tool, arguments, record = claim.act
    assert (kind, command, tool, arguments) == ("action_offer_run", "uname -r", "run_command", None), claim.act
    assert router_mod._as_written(record) == {"command": "uname -r", "user_msg": reply, "dispatched": True, **more}
    assert _digest(router) == before                                    # the claim left the offer staged


def test_an_offer_staged_with_structured_arguments_is_claimed_for_its_own_tool_and_its_act_runs_them(h):
    router = h.router
    before = _staged_action(router, PACKAGE_OFFER)
    claim = router._claim_pending_action_offer(_reply("yes"))
    assert (claim.outcome, claim.tool, claim.gates) == ("firm", "manage_packages", ACT_GATES), claim
    assert router_mod._as_written(claim.arguments) == PACKAGE_OFFER[3] and _digest(router) == before
    router_mod._require_immutable(claim.arguments)                       # the staged mapping is held as pairs
    del h.calls[:]
    result = router.route("yes", decide_only=True)
    assert result.handled and router._conv.pending_action_offer is None
    assert h.calls == [["manage_packages", {"action": "install", "packages": ["htop"]}]], h.calls


def test_a_bare_no_to_a_staged_action_offer_is_claimed_and_its_act_clears_the_offer(h):
    router = h.router
    before = _staged_action(router)
    claim = router._claim_pending_action_offer(_reply("no"))
    assert (claim.outcome, claim.answerer, claim.tool, claim.act[0], claim.act[2]) == (
        "firm", "code", None, "action_offer_declined", "uname -r"), claim
    assert claim.declining == () and claim.notes == () and _digest(router) == before
    del h.calls[:]
    result = router.route("no", decide_only=True)
    assert (result.source, result.handled, router._conv.pending_action_offer) == ("explain_offer_declined", True, None)
    assert h.calls == []


@pytest.mark.parametrize("reply, kept, tail, event, more", [
    ("yes, " + NEW_QUESTION, True, NEW_QUESTION, "offer_reoffer",
     {"tail": NEW_QUESTION, "dispatched": False, "reminded": True}),
    ("no, " + NEW_QUESTION, False, NEW_QUESTION, "offer_decline", {"prefixed": True}),
], ids=["a yes with more after it keeps the offer", "a no with more after it clears it"])
def test_a_yes_or_a_no_with_more_after_it_hands_the_tail_on_as_the_claims_change(h, reply, kept, tail, event, more):
    router = h.router
    router._turn_typed_text = reply    # as typed, as the ladder's opening writes it: the tail is cut from it
    before = _staged_action(router)
    claim = router._claim_pending_action_offer(_reply(reply))
    assert (claim.outcome, claim.why[0], dict(claim.why[2])) == ("none", "declined", TAIL_ROUTED), claim
    changes = dict(claim.declining)
    assert len(changes) == len(claim.declining)
    assert (changes["turn:user_input"], changes["note:_effective_input"]) == (tail, tail), changes
    assert (changes["turn:lower_input_raw"], changes["turn:has_safety_trigger"]) == (tail.lower(), False), changes
    assert changes["note:_reoffer_tail"] is None
    assert ("conv:pending_action_offer" in changes) is (not kept) and ("note:_reoffer_reminder" in changes) is kept
    if kept:
        assert "`uname -r`" in changes["note:_reoffer_reminder"]
    (writer, arguments, fields), span = claim.notes
    assert (writer, arguments) == ("emit", ("decision", event))
    assert router_mod._as_written(dict(fields)["detail"]) == {"command": "uname -r", "user_msg": reply, **more}
    assert span == ("span", ("has_safety_trigger", False), ())
    assert _digest(router) == before
    del h.calls[:]
    result = router.route(reply, decide_only=True)                       # the walk makes the changes
    assert (router._conv.pending_action_offer is not None) is kept and h.calls == []
    assert result.effective_input == tail and (getattr(result, "reoffer_reminder", None) is not None) is kept


def test_a_tail_that_carries_a_safety_trigger_is_read_for_it_before_the_entries_below(h):
    router = h.router
    _staged_action(router)
    claim = router._claim_pending_action_offer(_reply("yes, format the disk"))
    changes = dict(claim.declining)
    assert (changes["turn:user_input"], changes["turn:has_safety_trigger"]) == ("format the disk", True), changes
    assert claim.notes[1] == ("span", ("has_safety_trigger", True), ())


def test_a_reply_that_is_neither_lets_the_offer_lapse_and_the_turn_keeps_what_lapsed(h, monkeypatch):
    router = h.router
    before = _staged_action(router)
    claim = router._claim_pending_action_offer(_reply(NEW_QUESTION))
    assert (claim.outcome, claim.why[0]) == ("none", "declined"), claim
    assert dict(claim.why[2]) == {"reason": "the staged offer did not take this reply"}
    assert claim.declining == (("conv:last_lapsed_offer", ACTION_OFFER), ("conv:refused_offer", ACTION_OFFER),
                               ("conv:pending_action_offer", None))
    assert claim.declining[0][1] is router._conv.pending_action_offer     # handed on as it is held, never copied
    (writer, arguments, fields), = claim.notes
    assert (writer, arguments) == ("emit", ("decision", "offer_lapse"))
    assert router_mod._as_written(dict(fields)["detail"]) == {"command": "uname -r", "user_msg": NEW_QUESTION}
    assert _digest(router) == before

    router.reset_conversation_state()
    claim = router._claim_pending_action_offer(_reply("yes"))
    assert (claim.outcome, claim.why[0], claim.declining, claim.notes) == ("none", "skipped", (), ()), claim

    emitted: list = []
    real_emit = router_mod.glass.emit

    def emit(*args, **fields):
        emitted.append((args, fields))
        return real_emit(*args, **fields)

    monkeypatch.setattr(router_mod.glass, "emit", emit)
    _staged_action(router)
    result = router.route(NEW_QUESTION, decide_only=True)
    assert router._conv.pending_action_offer is None and router._conv.last_lapsed_offer == ACTION_OFFER
    assert result.source not in ("explain_offer_run", "explain_offer_declined"), result.source
    lapses = [fields for args, fields in emitted if args == ("decision", "offer_lapse")]
    assert lapses == [{"detail": {"command": "uname -r", "user_msg": NEW_QUESTION}}], lapses


def test_a_declining_change_to_a_working_note_writes_that_note_and_no_other_attribute_of_the_routers(h, monkeypatch):
    def declines(slot):
        return {"_claim_stand_in": lambda turn: Claim(None, declining=((slot, "a reminder"),))}

    _walk_stand_ins(h, monkeypatch, declines("note:_reoffer_reminder"))
    assert h.router._reoffer_reminder == "a reminder"
    held = h.router._tools
    for slot in ("note:_tools", "note:_conv", "note:no_such_note", "note:route"):
        with pytest.raises(ValueError, match="names a slot the walk does not write"):
            _walk_stand_ins(h, monkeypatch, declines(slot))
    assert h.router._tools is held and not hasattr(h.router, "no_such_note")


# ----------------------------------------------------------------------------- the one question the follow-up path asked

WHICH_PACKAGE = ("install", "package")
WHICH_SERVICE = ("start", "service")
ENTRY = "referent_gap_answer"


def _asked(router, gap=WHICH_PACKAGE) -> str:
    router.reset_conversation_state()
    router._conv.pending_referent_gap = gap
    return _digest(router)


def _opened(router, reply):
    """The reply's turn after the ladder's opening, which takes the pending
    question into the turn and clears the conversation's slot."""
    turn = _reply(reply)
    router._ladder_opening(turn)
    return turn


@pytest.mark.parametrize("reply", ["htop", "the htop package", "htop please"])
def test_a_bare_name_in_reply_to_the_question_is_claimed_for_a_re_entry_with_its_gates_while_the_question_stays(h, reply):
    router = h.router
    _asked(router)
    turn = _opened(router, reply)
    assert turn.pending_referent_gap == WHICH_PACKAGE and router._conv.pending_referent_gap is None
    before = _digest(router)                                            # the opening took the question
    claim = router._claim_referent_gap_answer(turn)
    assert (claim.stage, claim.outcome, claim.answerer, claim.tool) == (ENTRY, "conditional", "re-entry", None), claim
    assert claim.gates == ("turn_forbids_tools", "destructive_barrier", "registry") == router_mod.LADDER_GATES
    assert claim.arguments == (("text", "install htop"),) and claim.notes == ()
    assert claim.declining == (("conv:pending_referent_gap", None),)     # what it owes where it is passed over
    assert (claim.act[0], claim.act[2]) == ("referent_gap_resolved", "install htop"), claim.act
    assert _digest(router) == before                                    # the claim wrote nothing


def test_the_re_entrys_act_clears_the_question_and_the_resolved_ask_is_dispatched_by_the_ladders_own_route(
        h, monkeypatch):
    router = h.router
    notes: list = []
    acted: list = []
    _path_notes(monkeypatch, notes)
    real_act = router._act_referent_gap_resolved
    monkeypatch.setattr(router, "_act_referent_gap_resolved",
                        lambda turn, claim: (acted.append(claim.act[2]), real_act(turn, claim))[1])
    _asked(router)
    del h.calls[:]
    result = router.route("htop", decide_only=True)
    assert acted == ["install htop"]                                     # the walk ran the act the claim named, once
    assert result.handled and router._conv.pending_referent_gap is None
    assert h.calls == [["manage_packages", {"action": "install", "package": "htop"}]], h.calls
    (note,) = [n for n in notes if n[0] == ENTRY]
    assert note[1] == "matched" and dict(note[2])["resolved"] == "install htop", note


def test_a_resolved_ask_no_route_handles_is_noted_declined_and_the_ladder_resumes_below_the_entry(h, monkeypatch):
    router = h.router
    notes: list = []
    written: list = []
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    # No application of that name is here either, whatever menu the machine that runs this has.
    monkeypatch.setattr(OpenApplicationTool, "_discover_apps", lambda _tool: [])
    _asked(router, WHICH_SERVICE)
    claim = router._claim_referent_gap_answer(_opened(router, "htop"))
    assert (claim.outcome, claim.act[2]) == ("conditional", "start htop"), claim
    _asked(router, WHICH_SERVICE)                                        # the opening above took the question
    del h.calls[:]
    result = router.route("htop", decide_only=True)
    assert router._conv.pending_referent_gap is None and h.calls == []
    stages = [n[0] for n in notes]
    (note,) = [n for n in notes if n[0] == ENTRY]
    assert (note[1], dict(note[2])["reason"]) == ("declined", "the answered ask was not acted on"), note
    assert stages.index(ENTRY) < stages.index("pro_verb_follow_up")      # the ladder resumed at the next entry
    assert not result.handled and result.source != "keyword", result     # the model's turn, on the person's own word
    resolved = [w[2] for w in written if w[:2] == ("emit", ("decision", "follow_up_resolved"))]
    assert resolved == [{"user_msg": "htop", "resolved": "start htop", "origin": "referent_gap_answered"}], resolved


def test_a_turn_that_forbids_tools_has_the_re_entrys_dispatch_stopped_at_its_own_gate(h, monkeypatch):
    router = h.router
    steps = list(router_mod.LADDER_STEPS)
    steps.insert(steps.index("_claim_referent_gap_answer"), "_ladder_stand_in")
    monkeypatch.setattr(router_mod, "LADDER_STEPS", tuple(steps))
    monkeypatch.setattr(router, "_ladder_stand_in", lambda turn: setattr(router, "_turn_forbids_tools", True),
                        raising=False)
    notes: list = []
    written: list = []
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    _asked(router)
    del h.calls[:]
    router.route("htop", decide_only=True)
    assert h.calls == [] and router._conv.pending_referent_gap is None   # nothing dispatched; the question is spent
    declined = [w[2] for w in written if w[:2] == ("emit", ("decision", "dispatch_declined"))]
    assert ("manage_packages", "turn_text_forbids_tools") in [(d["tool"], d["reason"]) for d in declined], declined
    (note,) = [n for n in notes if n[0] == ENTRY]
    assert (note[1], dict(note[2])["reason"]) == ("declined", "the answered ask was not acted on"), note


@pytest.mark.parametrize("reply", [NEW_QUESTION, "yes", "it", "htop and vlc"])
def test_a_reply_that_is_not_a_bare_name_lets_the_question_lapse_at_the_turns_opening(h, reply):
    router = h.router
    _asked(router)
    turn = _opened(router, reply)
    before = _digest(router)
    claim = router._claim_referent_gap_answer(turn)
    assert (claim.outcome, claim.why[0], dict(claim.why[2])) == (
        "none", "declined", {"reason": "the reply is not a bare name"}), claim
    assert claim.declining == () and claim.notes == () and claim.act is None   # nothing is left to clear
    assert _digest(router) == before
    _asked(router)
    del h.calls[:]
    router.route(reply, decide_only=True)                                # the opening spends the question
    assert router._conv.pending_referent_gap is None and h.calls == []

    router.reset_conversation_state()
    claim = router._claim_referent_gap_answer(_opened(router, "htop"))   # nothing was asked: nothing to answer
    assert (claim.outcome, claim.why[0], dict(claim.why[2]), claim.declining) == (
        "none", "skipped", {"reason": "no question is pending"}, ()), claim


def test_a_claim_that_re_enters_the_ladder_names_gates_of_the_closed_table_or_its_act_does_not_run(h, monkeypatch):
    seen: list = []

    def entries(**fields):
        def claim(turn):
            seen.append("claim")
            return Claim("stand_in", "conditional", answerer="re-entry", act=("stand_in",), **fields)
        return {"_claim_stand_in": claim}

    acts = {"stand_in": lambda turn, made: (seen.append("act"), _answer())[1]}
    with pytest.raises(ValueError, match="re-enters the ladder and no gate its act passes"):
        _walk_stand_ins(h, monkeypatch, entries(), acts)
    with pytest.raises(ValueError, match="re-enters the ladder and a gate outside the table: 'the_weather'"):
        _walk_stand_ins(h, monkeypatch, entries(gates=("registry", "the_weather")), acts)
    assert seen == ["claim", "claim"]                                    # refused before the act, both times
    del seen[:]
    assert _walk_stand_ins(h, monkeypatch, entries(gates=router_mod.LADDER_GATES), acts).handled
    assert seen == ["claim", "act"]


# ----------------------------------------------------------------------------- "do it" after an earlier ask

PRO_VERB = "pro_verb_follow_up"
PATTERN = "_PRO_VERB_AFFIRMATIVE_RE"
UPDATE = "please update this system"
NO_EARLIER_ASK = [("pattern", PATTERN), ("reason", "no previous ask to act on")]
NOT_A_PRO_VERB = [("reason", "_PRO_VERB_AFFIRMATIVE_RE did not match")]


def _after(h, *earlier) -> str:
    """The conversation after the earlier turns, each routed whole and in order; its digest."""
    router = h.router
    router.reset_conversation_state()
    for said in earlier:
        router.route(said, decide_only=False)
    del h.calls[:]
    return _digest(router)


@pytest.mark.parametrize("earlier, reply, ask", [
    ((UPDATE,), "do it", "update this system"),
    (("can you start sshd",), "go ahead", "start sshd"),
    (("pkm install vim",), "run that", "pkm install vim"),
    (("how do i install htop", NEW_QUESTION), "please do it", "install htop"),
], ids=["the turn before", "a request frame", "a typed command", "past a turn that names no action"])
def test_a_pro_verb_after_an_earlier_ask_is_claimed_for_a_re_entry_with_its_gates_and_the_claim_writes_nothing(
        h, monkeypatch, earlier, reply, ask):
    router = h.router
    written: list = []
    before = _after(h, *earlier)
    trail, asked = list(router._route_trail), h.model_calls["n"]
    _trace_writes(monkeypatch, written)
    claim = router._claim_pro_verb_follow_up(_reply(reply))
    assert (claim.stage, claim.outcome, claim.answerer, claim.tool) == (PRO_VERB, "conditional", "re-entry", None), claim
    assert claim.gates == ("turn_forbids_tools", "destructive_barrier", "registry") == router_mod.LADDER_GATES
    assert claim.arguments == (("text", ask),) and claim.declining == () and claim.notes == () and claim.why == ()
    assert (claim.act[0], claim.act[2]) == ("pro_verb_resolved", ask), claim.act
    assert _digest(router) == before and written == [] and h.calls == []   # the claim wrote and dispatched nothing
    assert list(router._route_trail) == trail and h.model_calls["n"] == asked


def test_the_pro_verbs_act_re_enters_with_the_earlier_ask_and_the_ladders_own_route_dispatches_it(h, monkeypatch):
    router = h.router
    notes: list = []
    written: list = []
    acted: list = []
    _after(h, UPDATE)
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    real_act = router._act_pro_verb_resolved
    monkeypatch.setattr(router, "_act_pro_verb_resolved",
                        lambda turn, claim: (acted.append(claim.act[2]), real_act(turn, claim))[1])
    result = router.route("do it", decide_only=True)
    assert acted == ["update this system"]                               # the walk ran the act the claim named, once
    assert result.handled and result.source == "keyword", result
    assert h.calls == [["manage_packages", {"action": "update"}]], h.calls
    (note,) = [n for n in notes if n[0] == PRO_VERB]
    assert note[1] == "matched" and note[2][:2] == [("pattern", PATTERN), ("resolved", "update this system")], note
    resolved = [w[2] for w in written if w[:2] == ("emit", ("decision", "follow_up_resolved"))]
    assert resolved == [{"user_msg": "do it", "resolved": "update this system",
                         "origin": "follow_up:previous_ask"}], resolved


def test_an_earlier_ask_no_route_handles_is_noted_declined_and_the_ladder_resumes_at_the_entries_below(
        h, monkeypatch):
    router = h.router
    notes: list = []
    written: list = []
    _after(h, "enable dark mode")
    claim = router._claim_pro_verb_follow_up(_reply("do it"))
    assert (claim.outcome, claim.act[2]) == ("conditional", "enable dark mode"), claim
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    result = router.route("do it", decide_only=True)
    assert h.calls == []                                                 # the earlier ask reached no tool
    stages = [n[0] for n in notes]
    (note,) = [n for n in notes if n[0] == PRO_VERB]
    assert note[1] == "declined" and note[2][:2] == [
        ("pattern", PATTERN), ("reason", "the previous ask was not acted on")], note
    assert stages.index(PRO_VERB) < stages.index("bare_affirmative_guard")   # the ladder resumed at the next entry
    assert result.handled and result.source == "affirmative_no_offer", result
    resolved = [w[2] for w in written if w[:2] == ("emit", ("decision", "follow_up_resolved"))]
    assert resolved == [{"user_msg": "do it", "resolved": "enable dark mode",
                         "origin": "follow_up:previous_ask"}], resolved


def test_a_turn_that_forbids_tools_has_the_pro_verbs_re_entry_stopped_at_the_dispatchs_own_gate(h, monkeypatch):
    router = h.router
    _after(h, UPDATE)
    steps = list(router_mod.LADDER_STEPS)
    steps.insert(steps.index("_claim_pro_verb_follow_up"), "_ladder_stand_in")
    monkeypatch.setattr(router_mod, "LADDER_STEPS", tuple(steps))
    monkeypatch.setattr(router, "_ladder_stand_in", lambda turn: setattr(router, "_turn_forbids_tools", True),
                        raising=False)
    notes: list = []
    written: list = []
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    router.route("do it", decide_only=True)
    assert h.calls == []                                                 # nothing dispatched
    declined = [w[2] for w in written if w[:2] == ("emit", ("decision", "dispatch_declined"))]
    assert ("manage_packages", "turn_text_forbids_tools") in [(d["tool"], d["reason"]) for d in declined], declined
    (note,) = [n for n in notes if n[0] == PRO_VERB]
    assert (note[1], dict(note[2])["reason"]) == ("declined", "the previous ask was not acted on"), note


@pytest.mark.parametrize("earlier, staged, reply, word, fields", [
    ((NEW_QUESTION,), None, "do it", "declined", NO_EARLIER_ASK),
    (("install it",), None, "go ahead", "declined", NO_EARLIER_ASK),
    ((), None, "do it", "skipped", [("reason", "no conversation yet")]),
    ((UPDATE,), ACTION_OFFER, "do it", "skipped", [("reason", "an action offer is staged")]),
    ((UPDATE,), None, "yes", "skipped", NOT_A_PRO_VERB),
    ((UPDATE,), None, NEW_QUESTION, "skipped", NOT_A_PRO_VERB),
], ids=["no turn names an action", "the only ask refers back", "no conversation yet", "an action offer is staged",
        "a bare yes", "a new question"])
def test_a_turn_the_pro_verb_entry_does_not_claim_gets_its_note_and_nothing_is_changed(
        h, monkeypatch, earlier, staged, reply, word, fields):
    router = h.router
    written: list = []
    _after(h, *earlier)
    if staged is not None:
        router._conv.pending_action_offer = staged
    before = _digest(router)
    _trace_writes(monkeypatch, written)
    claim = router._claim_pro_verb_follow_up(_reply(reply))
    assert (claim.stage, claim.outcome, claim.why[0], list(claim.why[2])) == (PRO_VERB, "none", word, fields), claim
    assert claim.declining == () and claim.notes == () and claim.act is None and claim.gates == ()
    assert _digest(router) == before and written == [] and h.calls == []


def test_a_pro_verb_with_no_earlier_ask_is_noted_declined_by_the_walk_and_the_entries_below_answer(h, monkeypatch):
    router = h.router
    notes: list = []
    written: list = []
    claims: list = []
    _after(h, NEW_QUESTION)
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    real_claim = router._claim_pro_verb_follow_up
    monkeypatch.setattr(router, "_claim_pro_verb_follow_up",
                        lambda turn: (claims.append(real_claim(turn)), claims[-1])[1])
    asked = h.model_calls["n"]
    result = router.route("do it", decide_only=True)
    (claim,) = claims
    (note,) = [n for n in notes if n[0] == PRO_VERB]
    assert (claim.outcome, claim.why[0], list(claim.why[2])) == ("none", "declined", NO_EARLIER_ASK), claim
    assert note[1] == "declined" and note[2][:2] == NO_EARLIER_ASK, note   # the walk wrote the claim's note, in its order
    assert not [w for w in written if w[:2] == ("emit", ("decision", "follow_up_resolved"))]   # nothing was re-entered
    assert result.source == "affirmative_no_offer" and h.calls == [] and h.model_calls["n"] == asked, result


# ----------------------------------------------------------------------------- a request for a direct answer

DIRECT = "direct_answer"
CLOCK = "what time is it"
CLOCK_PROBE = ["run_command", {"command": "date '+%-I:%M %p %Z'"}]
DISK = "how much free space is on the disk"
DISK_PROBE = {"tool": "run_command", "arguments": {"command": "df -h --output=size,avail /"}}
HOW_TO = "how do i check the time"
SPLIT = "what time is it and how much memory do i have"
IS_SPLIT = [("reason", "the request is split (needs_decomposition)")]
NO_CLASS = [("reason", "no direct-answer class matched")]
NO_READING = [("tool_calls", [DISK_PROBE]),
              ("reason", "a direct-answer class ran its probe, and the probe gave no reading to answer with")]
NO_ANTECEDENT = [("verdicts", [{"class": "local", "intent": "memory_free", "verdict": "declined_no_resource_antecedent"}]),
                 ("reason", "the local direct-answer class matched memory_free and ran nothing "
                            "(declined_no_resource_antecedent)")]


def _the_direct_entry_is_separated() -> None:
    assert "_claim_direct_answer" in _separated() and "direct_answer_attempt" in router_mod.LADDER_ACTS, (
        "the tree's direct_answer entry does not claim, or no act of the table makes its attempt")


def _working_notes(router) -> tuple:
    """The direct answer's two working notes as the router holds them: the probes an attempt ran and the verdicts of the
    classes that declined, each None between attempts."""
    return getattr(router, "_probe_runs", None), getattr(router, "_direct_verdicts", None)


def _own_note(notes: list) -> tuple:
    """The direct_answer entry's own path-stage note for the turn (not a re-entry's): (word, its fields but the time)."""
    (note,) = [n for n in notes if n[0] == DIRECT and dict(n[2]).get("scope") is None]
    return note[1], [field for field in note[2] if field[0] != "dur_ms"]


@pytest.mark.parametrize("earlier, text", [
    ((), CLOCK), ((), DISK), ((), NEW_QUESTION), ((), HOW_TO), ((), CLOCK + ", without using any tools"),
    ((NEW_QUESTION,), "and memory?"),
], ids=["a clock question", "a disk question", "a question no class takes", "a how-to", "a turn that forbids tools",
        "a follow-up with nothing before it"])
def test_a_request_that_is_not_split_is_claimed_for_one_attempt_and_the_claim_writes_nothing(
        h, monkeypatch, earlier, text):
    _the_direct_entry_is_separated()
    router = h.router
    written: list = []
    claims: list = []
    attempts: list = []
    _after(h, *earlier)
    _trace_writes(monkeypatch, written)
    _claims_twice(h, monkeypatch, "_claim_direct_answer", written, claims)
    real_attempt = router._try_direct_answer
    monkeypatch.setattr(router, "_try_direct_answer",
                        lambda *given: (attempts.append((len(claims), _working_notes(router))), real_attempt(*given))[1])
    router.route(text, decide_only=True)
    (claim, again, nothing_written), = claims
    assert nothing_written, "the entry wrote while it claimed"
    assert (claim.stage, claim.outcome, claim.answerer) == (DIRECT, "conditional", "probe"), claim
    assert (claim.tool, claim.intent, claim.arguments, claim.decline, claim.gates) == (None, None, None, None, ()), claim
    assert claim.declining == () and claim.notes == () and claim.why == ()
    assert claim.act[0] == "direct_answer_attempt" and len(claim.act) == 2, claim.act
    assert dataclasses.replace(again, act=claim.act) == claim           # the same claim whenever it is made
    assert attempts == [(1, (None, None))]                              # one attempt, the act's, its record not yet opened
    assert _working_notes(router) == (None, None)                       # and taken and cleared when the act is done


def test_the_direct_answers_act_makes_the_attempt_once_and_an_answer_is_noted_matched(h, monkeypatch):
    _the_direct_entry_is_separated()
    router = h.router
    notes: list = []
    written: list = []
    acted: list = []
    _after(h)
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    real_act = router._act_direct_answer_attempt
    monkeypatch.setattr(router, "_act_direct_answer_attempt",
                        lambda turn, claim: (acted.append(claim.act[0]), real_act(turn, claim))[1])
    result = router.route(CLOCK, decide_only=True)
    assert acted == ["direct_answer_attempt"]                           # the walk ran the act the claim named, once
    assert result.handled and result.source == "direct_answer", result
    assert h.calls == [CLOCK_PROBE], h.calls
    word, fields = _own_note(notes)
    assert word == "matched" and dict(fields)["source"] == "direct_answer", fields
    answered = [w[2] for w in written if w[:2] == ("emit", ("decision", "direct_answer"))]
    assert [(d["class"], d["intent"], d["verdict"]) for d in answered] == [("local", "time", "answered")], answered
    assert [n[0] for n in notes if n[1] == "matched"] == [DIRECT]       # no entry below it was walked to an answer
    assert _working_notes(router) == (None, None)


@pytest.mark.parametrize("earlier, text, fields, ran", [
    ((), NEW_QUESTION, NO_CLASS, []),
    ((), HOW_TO, NO_CLASS, []),
    ((), DISK, NO_READING, [["run_command", DISK_PROBE["arguments"]]]),
    ((NEW_QUESTION,), "and memory?", NO_ANTECEDENT, []),
], ids=["no class takes it", "a how-to is left to the entries below", "a probe that gave no reading",
        "a class that matched and ran nothing"])
def test_an_attempt_no_class_answers_is_noted_declined_with_what_it_ran_and_the_ladder_resumes_below(
        h, monkeypatch, earlier, text, fields, ran):
    _the_direct_entry_is_separated()
    router = h.router
    notes: list = []
    acted: list = []
    _after(h, *earlier)
    _path_notes(monkeypatch, notes)
    real_act = router._act_direct_answer_attempt
    monkeypatch.setattr(router, "_act_direct_answer_attempt",
                        lambda turn, claim: (acted.append(real_act(turn, claim)), acted[-1])[1])
    result = router.route(text, decide_only=True)
    assert acted == [None]                                              # the act answered nothing
    assert _own_note(notes) == ("declined", fields), notes
    stages = [n[0] for n in notes]
    assert stages.index(DIRECT) < stages.index("typed_package_command")   # the ladder resumed at the next entry
    assert result.source not in ("direct_answer", "direct_answer_external"), result
    assert h.calls[:len(ran)] == ran, h.calls                           # the probe the attempt ran, first
    assert _working_notes(router) == (None, None)                       # the attempt's record, taken for the note and cleared


def test_a_turn_that_forbids_tools_has_the_attempts_probe_stopped_at_the_fixed_commands_own_gate(h, monkeypatch):
    _the_direct_entry_is_separated()
    router = h.router
    written: list = []
    claims: list = []
    _after(h)
    _trace_writes(monkeypatch, written)
    _claims_twice(h, monkeypatch, "_claim_direct_answer", written, claims)
    router.route(CLOCK + ", without using any tools", decide_only=True)
    (claim, _again, _nothing_written), = claims
    assert (claim.outcome, claim.tool, claim.gates) == ("conditional", None, ()), claim   # the claim names no gate
    assert h.calls == []                                                # nothing dispatched
    declined = [w[2] for w in written if w[:2] == ("emit", ("decision", "dispatch_declined"))]
    assert declined == [{"tool": "run_command", "reason": "turn_text_forbids_tools",
                         "path": "code_owned_fixed_command", "command": CLOCK_PROBE[1]["command"]}], declined


def test_a_split_request_is_skipped_with_its_note_and_nothing_is_attempted(h, monkeypatch):
    _the_direct_entry_is_separated()
    router = h.router
    notes: list = []
    written: list = []
    claims: list = []
    attempts: list = []
    _after(h)
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    _claims_twice(h, monkeypatch, "_claim_direct_answer", written, claims)
    monkeypatch.setattr(router, "_try_direct_answer", lambda *given: attempts.append(given))
    result = router.route(SPLIT, decide_only=True)
    (claim, again, nothing_written), = claims
    assert nothing_written, "the entry wrote while it claimed"
    assert (claim.stage, claim.outcome, claim.why[0], list(claim.why[2])) == (DIRECT, "none", "skipped", IS_SPLIT), claim
    assert (claim.answerer, claim.act, claim.declining, claim.notes, claim.gates) == (None, None, (), (), ()), claim
    assert dataclasses.replace(again, why=claim.why) == claim
    assert attempts == []                                               # nothing was attempted
    assert _own_note(notes) == ("skipped", IS_SPLIT), notes             # the walk wrote the claim's note
    assert result.handled and result.source == "decomposed", result


def test_the_direct_answers_entry_stands_where_its_step_stood_and_the_old_step_is_gone():
    _the_direct_entry_is_separated()
    steps = router_mod.LADDER_STEPS
    at = steps.index("_claim_direct_answer")
    assert steps[at - 1:at + 2] == ("_claim_capability_question", "_claim_direct_answer", "_claim_typed_package_command")
    assert not hasattr(ConversationRouter, "_ladder_direct_answer")
    assert router_mod.LADDER_ACTS.count("direct_answer_attempt") == 1


# ----------------------------------------------------------------------------- a command the person typed

TYPED = "typed_package_command"
INSTALL = "sudo pkm install steam"
INSTALL_READ = "pkm install steam"
IN_A_SENTENCE = "I want YOU to run the `sudo pkm install steam` command FOR me"
INSTALL_CALL = ["manage_packages", {"action": "install", "package": "steam"}]
A_FORGET_AND_A_COMMAND = "forget my car and run pkm install steam"
CARRIES_A_FORGET = [("reason", "the request carries a forget")]
NOT_TYPED = [("reason", "no typed package command")]
NOT_ACTED_ON = "the typed command was not acted on"


def _the_typed_entry_is_separated() -> None:
    assert "_claim_typed_package_command" in _separated() and "typed_command_re_entry" in router_mod.LADDER_ACTS, (
        "the tree's typed_package_command entry does not claim, or no act of the table makes its re-entry")


def _typed_note(notes: list) -> tuple:
    """The typed_package_command entry's own path-stage note for the turn: (word, its fields but the time)."""
    (note,) = [n for n in notes if n[0] == TYPED and dict(n[2]).get("scope") is None]
    return note[1], [field for field in note[2] if field[0] != "dur_ms"]


def _re_entered(written: list) -> list:
    """The re-entries the turn recorded, in order: the detail of each follow_up_resolved record."""
    return [w[2] for w in written if w[:2] == ("emit", ("decision", "follow_up_resolved"))]


def _reads_by_the_claim(h, monkeypatch) -> list:
    """Every text the entry's claim hands the reader of a typed command from here on, in order: the reads made while
    the claim is being made, and no other caller's."""
    router = h.router
    reads: list = []
    inside: list = []
    real_reader, real_claim = router_mod._typed_package_command, router._claim_typed_package_command

    def reader(text):
        if inside:
            reads.append(text)
        return real_reader(text)

    def claim(turn):
        inside.append(True)
        try:
            return real_claim(turn)
        finally:
            inside.pop()

    monkeypatch.setattr(router_mod, "_typed_package_command", reader)
    monkeypatch.setattr(router, "_claim_typed_package_command", claim)
    return reads


@pytest.mark.parametrize("earlier, text, command", [
    ((), INSTALL, INSTALL_READ),
    ((), IN_A_SENTENCE, INSTALL_READ),
    ((), "pkm update", "pkm update"),
    ((), "pkm verify", "pkm verify"),
    ((NEW_QUESTION,), "pkm install steam", INSTALL_READ),
], ids=["a bare command with its prefix", "a command inside a sentence", "a command with no operand",
        "a command no route handles", "after an earlier turn"])
def test_a_typed_command_is_claimed_for_a_re_entry_with_its_gates_and_the_claim_writes_nothing(
        h, monkeypatch, earlier, text, command):
    _the_typed_entry_is_separated()
    router = h.router
    written: list = []
    claims: list = []
    _after(h, *earlier)
    _trace_writes(monkeypatch, written)
    _claims_twice(h, monkeypatch, "_claim_typed_package_command", written, claims)
    router.route(text, decide_only=True)
    (claim, again, nothing_written), = claims
    assert nothing_written, "the entry wrote while it claimed"
    assert (claim.stage, claim.outcome, claim.answerer, claim.tool) == (TYPED, "conditional", "re-entry", None), claim
    assert claim.gates == ("turn_forbids_tools", "destructive_barrier", "registry") == router_mod.LADDER_GATES
    assert claim.arguments == (("text", command),) and (claim.intent, claim.decline) == (None, None), claim
    assert claim.declining == () and claim.notes == () and claim.why == ()
    assert (claim.act[0], claim.act[2]) == ("typed_command_re_entry", command) and len(claim.act) == 3, claim.act
    assert dataclasses.replace(again, act=claim.act) == claim           # the same claim whenever it is made
    assert [d["resolved"] for d in _re_entered(written)] == [command]   # one re-entry, the act's, with the command read


def test_the_typed_commands_act_re_enters_once_and_the_ladders_own_route_dispatches_the_command(h, monkeypatch):
    _the_typed_entry_is_separated()
    router = h.router
    notes: list = []
    written: list = []
    acted: list = []
    _after(h)
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    real_act = router._act_typed_command_re_entry
    monkeypatch.setattr(router, "_act_typed_command_re_entry",
                        lambda turn, claim: (acted.append(claim.act[2]), real_act(turn, claim))[1])
    result = router.route(INSTALL, decide_only=True)
    assert acted == [INSTALL_READ]                                      # the walk ran the act the claim named, once
    assert result.handled and result.source == "keyword", result
    assert h.calls == [INSTALL_CALL], h.calls
    word, fields = _typed_note(notes)
    assert word == "matched" and fields[0] == ("command", INSTALL_READ) and dict(fields)["source"] == "keyword", fields
    assert _re_entered(written) == [{"user_msg": INSTALL, "resolved": INSTALL_READ, "origin": "typed_command"}]
    assert [n[0] for n in notes if n[1] == "matched" and dict(n[2]).get("scope") is None] == [TYPED]


@pytest.mark.parametrize("text", ["pkm verify", "pkm sync"])
def test_a_typed_command_no_route_handles_is_noted_declined_with_it_and_the_ladder_resumes_below(h, monkeypatch, text):
    _the_typed_entry_is_separated()
    router = h.router
    notes: list = []
    written: list = []
    acted: list = []
    _after(h)
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    real_act = router._act_typed_command_re_entry
    monkeypatch.setattr(router, "_act_typed_command_re_entry",
                        lambda turn, claim: (acted.append(real_act(turn, claim)), acted[-1])[1])
    result = router.route(text, decide_only=True)
    assert acted == [None]                                              # the act answered nothing
    assert _typed_note(notes) == ("declined", [("command", text), ("reason", NOT_ACTED_ON)]), notes
    stages = [n[0] for n in notes if dict(n[2]).get("scope") is None]
    assert stages.index(TYPED) < stages.index("follow_up_action")       # the ladder resumed at the next entry
    assert h.calls == [] and not result.handled and result.source == "llm_freeform", result   # the model's turn
    assert _re_entered(written) == [{"user_msg": text, "resolved": text, "origin": "typed_command"}]


def test_a_turn_that_forbids_tools_has_the_typed_commands_dispatch_stopped_at_its_own_gate(h, monkeypatch):
    _the_typed_entry_is_separated()
    router = h.router
    _after(h)
    steps = list(router_mod.LADDER_STEPS)
    steps.insert(steps.index("_claim_typed_package_command"), "_ladder_stand_in")
    monkeypatch.setattr(router_mod, "LADDER_STEPS", tuple(steps))
    monkeypatch.setattr(router, "_ladder_stand_in", lambda turn: setattr(router, "_turn_forbids_tools", True),
                        raising=False)
    notes: list = []
    written: list = []
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    router.route(INSTALL, decide_only=True)
    assert h.calls == []                                                 # nothing dispatched
    declined = [w[2] for w in written if w[:2] == ("emit", ("decision", "dispatch_declined"))]
    assert ("manage_packages", "turn_text_forbids_tools") in [(d["tool"], d["reason"]) for d in declined], declined
    assert _typed_note(notes) == ("declined", [("command", INSTALL_READ), ("reason", NOT_ACTED_ON)]), notes


@pytest.mark.parametrize("text, forget, word, fields", [
    (NEW_QUESTION, False, "declined", NOT_TYPED),
    ("what does pkm install steam do", False, "declined", NOT_TYPED),
    ("pkm frobnicate steam", False, "declined", NOT_TYPED),
    ("install steam", False, "declined", NOT_TYPED),
    (A_FORGET_AND_A_COMMAND, True, "skipped", CARRIES_A_FORGET),
    (INSTALL, True, "skipped", CARRIES_A_FORGET),
], ids=["a question", "a question about a command", "a verb the package manager does not have",
        "an ask with no command typed", "a forget and a command", "a command in a request that carries a forget"])
def test_a_turn_the_typed_entry_does_not_claim_gets_its_note_and_nothing_is_changed(
        h, monkeypatch, text, forget, word, fields):
    _the_typed_entry_is_separated()
    router = h.router
    written: list = []
    before = _after(h)
    _trace_writes(monkeypatch, written)
    reads = _reads_by_the_claim(h, monkeypatch)
    turn = _a_turn(text)
    turn.forget_in_compound = forget
    claim = router._claim_typed_package_command(turn)
    assert (claim.stage, claim.outcome, claim.why[0], list(claim.why[2])) == (TYPED, "none", word, fields), claim
    assert (claim.answerer, claim.act, claim.arguments, claim.gates) == (None, None, None, ()), claim
    assert claim.declining == () and claim.notes == ()
    assert reads == ([] if forget else [text])                          # a request that carries a forget is not read
    assert _digest(router) == before and written == [] and h.calls == []


def test_the_typed_command_is_read_from_the_text_as_the_person_sent_it(h, monkeypatch):
    _the_typed_entry_is_separated()
    router = h.router
    _after(h)
    reads = _reads_by_the_claim(h, monkeypatch)
    turn = _a_turn(NEW_QUESTION)
    turn.original_input = INSTALL                                        # sent as a command, routed as other words
    claim = router._claim_typed_package_command(turn)
    assert (claim.outcome, claim.arguments) == ("conditional", (("text", INSTALL_READ),)), claim
    turn = _a_turn(INSTALL)
    turn.original_input = NEW_QUESTION                                   # sent as a question, routed as a command
    claim = router._claim_typed_package_command(turn)
    assert (claim.outcome, claim.why[0], list(claim.why[2])) == ("none", "declined", NOT_TYPED), claim
    assert reads == [INSTALL, NEW_QUESTION]


@pytest.mark.parametrize("text, word, fields, read", [
    (NEW_QUESTION, "declined", NOT_TYPED, [NEW_QUESTION]),
    (A_FORGET_AND_A_COMMAND, "skipped", CARRIES_A_FORGET, []),
], ids=["no command typed", "a request that carries a forget"])
def test_a_turn_with_no_typed_command_is_noted_by_the_walk_and_nothing_is_re_entered(
        h, monkeypatch, text, word, fields, read):
    _the_typed_entry_is_separated()
    router = h.router
    notes: list = []
    written: list = []
    claims: list = []
    _after(h)
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    reads = _reads_by_the_claim(h, monkeypatch)
    _claims_twice(h, monkeypatch, "_claim_typed_package_command", written, claims)
    result = router.route(text, decide_only=True)
    (claim, again, nothing_written), = claims
    assert nothing_written, "the entry wrote while it claimed"
    assert (claim.outcome, claim.why[0], list(claim.why[2])) == ("none", word, fields), claim
    assert dataclasses.replace(again, why=claim.why) == claim
    assert _typed_note(notes) == (word, fields), notes                  # the walk wrote the claim's note
    assert reads == read * 2                                            # read at each claim; a forget's text, never
    assert _re_entered(written) == [] and h.calls == []                 # nothing was re-entered or dispatched
    assert not result.handled and result.source == "llm_freeform", result


def test_the_typed_commands_entry_stands_where_its_step_stood_and_the_old_step_is_gone():
    _the_typed_entry_is_separated()
    steps = router_mod.LADDER_STEPS
    at = steps.index("_claim_typed_package_command")
    assert steps[at - 1:at + 2] == ("_claim_direct_answer", "_claim_typed_package_command", "_claim_follow_up_action")
    assert not hasattr(ConversationRouter, "_ladder_typed_package_command")
    assert router_mod.LADDER_ACTS.count("typed_command_re_entry") == 1


# ----------------------------------------------------------------------------- a follow-up that asks for an action

FOLLOW = "follow_up_action"
NO_ACTION = "the follow-up asks for no action"
GREETING = "hello there"
OPEN_CALCULATOR = "open the application calculator"
OPEN_CALL = ["open_application", {"name": "calculator"}]
NAMED_IN_TURN = "follow_up:named_in_turn"
TELL_ME_MORE = "tell me more about it"
RESTART_CUPS = "please restart the service cups"
STANDING_ASIDE = ["explain", "state_cache", "keyword", "semantic"]
CARRIED_SUBJECT = ("emit", ("route", "carried_subject"))


def _the_follow_up_entry_is_separated() -> None:
    assert "_claim_follow_up_action" in _separated() and {"follow_up_re_entry", "follow_up_question"} <= set(
        router_mod.LADDER_ACTS), "the tree's follow_up_action entry does not claim, or the table lacks one of its acts"


def _follow_note(notes: list) -> tuple:
    """The follow_up_action entry's own path-stage note for the turn: (word, its fields but the time)."""
    (note,) = [n for n in notes if n[0] == FOLLOW and dict(n[2]).get("scope") is None]
    return note[1], [field for field in note[2] if field[0] != "dur_ms"]


def _turns_claimed(h, monkeypatch) -> list:
    """Every turn the follow_up_action entry's claim is made for from here on, in order."""
    router = h.router
    real_claim = router._claim_follow_up_action
    turns: list = []
    monkeypatch.setattr(router, "_claim_follow_up_action", lambda turn: (turns.append(turn), real_claim(turn))[1])
    return turns


def _said_before(h, *said) -> str:
    """The conversation after the earlier turns, each written as an exchange whose reply names nothing: no route
    answers them, so no reply's wording names an object for the turn that follows. Its digest."""
    router = h.router
    router.reset_conversation_state()
    for text in said:
        router._append_history(text, "Noted.")
    del h.calls[:]
    return _digest(router)


def _carried_detail(text: str, history: int) -> dict:
    return {"user_msg": text, "history_msgs": history, "standing_aside": STANDING_ASIDE}


def test_an_entry_that_does_not_claim_has_the_notes_it_owes_after_its_path_stage_note_written_after_it(h, monkeypatch):
    seen: list = []
    monkeypatch.setattr(h.router, "_trail_note", lambda *a, **kw: seen.append(("trail", a, kw)))
    monkeypatch.setattr(h.router, "_stage", lambda *a, **kw: seen.append(("stage", a, kw)))

    def claim_first(turn):
        return Claim("stand_in", declining=(("turn:user_input", "changed"),),
                     why=("declined", 12.5, (("reason", "not this entry's turn"),)),
                     notes=(("trail", ("stand_in", "before"), ()),),
                     after_why=(("trail", ("stand_in", "after"), (("first", True),)),
                                ("trail", ("stand_in", "last"), ())))

    def claim_second(turn):
        seen.append(f"the next entry reads {turn.user_input}")
        return Claim(None, "firm", answerer="code", act=("stand_in",))

    _walk_stand_ins(h, monkeypatch, {"_claim_first": claim_first, "_claim_second": claim_second},
                    {"stand_in": lambda turn, claim: _answer()})
    assert seen == [("trail", ("stand_in", "before"), {}),
                    ("stage", ("stand_in", "declined", 12.5), {"reason": "not this entry's turn"}),
                    ("trail", ("stand_in", "after"), {"first": True}),
                    ("trail", ("stand_in", "last"), {}),
                    "the next entry reads changed"], seen


@pytest.mark.parametrize("stage, fields", [
    ("stand_in", {"outcome": "firm", "answerer": "code", "act": ("stand_in",)}),
    ("stand_in", {"outcome": "conditional", "answerer": "code", "act": ("stand_in",)}),
    ("stand_in", {}),
    (None, {}),
], ids=["a firm claim", "a conditional claim", "no path-stage note given", "an entry the path does not record"])
def test_notes_named_after_a_path_stage_note_the_claim_does_not_give_stop_the_walk_before_any_note_and_the_act(
        h, monkeypatch, stage, fields):
    seen: list = []
    monkeypatch.setattr(h.router, "_trail_note", lambda *a, **kw: seen.append("a note was written"))
    monkeypatch.setattr(h.router, "_stage", lambda *a, **kw: seen.append("a path-stage note was written"))

    def claim(turn):
        seen.append("claim")
        return Claim(stage, notes=(("trail", ("stand_in", "info"), ()),),
                     after_why=(("trail", ("stand_in", "after"), ()),), **fields)

    def act(turn, made):
        seen.append("act")
        return _answer()

    with pytest.raises(ValueError, match="names notes after a path-stage note it does not give"):
        _walk_stand_ins(h, monkeypatch, {"_claim_stand_in": claim}, {"stand_in": act})
    assert seen == ["claim"], seen


@pytest.mark.parametrize("bad, error, says", [
    (("record", ("x",), ()), ValueError, "names a note writer outside the closed table"),
    (("trail", (["a list"],), ()), TypeError, "a claim's note holds immutable data only"),
    (("trail", ("x",), (("field", {"a": "dict"}),)), TypeError, "a claim's note holds immutable data only"),
], ids=["a writer outside the table", "an argument that is not immutable", "a field's value that is not immutable"])
def test_a_note_owed_after_the_path_stage_note_is_checked_before_the_first_note_is_written(
        h, monkeypatch, bad, error, says):
    seen: list = []
    monkeypatch.setattr(h.router, "_trail_note", lambda *a, **kw: seen.append("a note was written"))
    monkeypatch.setattr(h.router, "_stage", lambda *a, **kw: seen.append("a path-stage note was written"))

    def claim(turn):
        seen.append("claim")
        return Claim("stand_in", why=("declined", None, (("reason", "not this entry's turn"),)),
                     notes=(("trail", ("stand_in", "info"), ()),), after_why=(bad,))

    with pytest.raises(error, match=says):
        _walk_stand_ins(h, monkeypatch, {"_claim_stand_in": claim})
    assert seen == ["claim"], seen


@pytest.mark.parametrize("earlier, text, resolved, origin, carried", [
    ((NEW_QUESTION,), OPEN_CALCULATOR, "open calculator", NAMED_IN_TURN, False),
    (("how do i install steam", "what time is it"), "install it", "install steam", "follow_up:named_earlier", True),
    ((RESTART_CUPS,), "disable it", "disable cups", "follow_up:named_earlier", True),
], ids=["the object named in the turn", "a package named earlier", "a service no route acts on"])
def test_a_follow_up_whose_object_is_resolved_is_claimed_for_a_re_entry_with_its_gates_and_the_claim_writes_nothing(
        h, monkeypatch, earlier, text, resolved, origin, carried):
    _the_follow_up_entry_is_separated()
    router = h.router
    written: list = []
    claims: list = []
    _said_before(h, *earlier)
    _trace_writes(monkeypatch, written)
    _claims_twice(h, monkeypatch, "_claim_follow_up_action", written, claims)
    turns = _turns_claimed(h, monkeypatch)
    router.route(text, decide_only=True)
    (claim, again, nothing_written), = claims
    assert nothing_written, "the entry wrote while it claimed"
    assert (claim.stage, claim.outcome, claim.answerer, claim.tool) == (FOLLOW, "conditional", "re-entry", None), claim
    assert claim.gates == ("turn_forbids_tools", "destructive_barrier", "registry") == router_mod.LADDER_GATES
    assert claim.arguments == (("text", resolved),) and (claim.intent, claim.decline) == (None, None), claim
    assert claim.declining == (("turn:carried_subject", claim.act[-1]),)  # what it owes where it is passed over
    assert claim.notes == () and claim.why == () and claim.after_why == ()
    assert (claim.act[0],) + claim.act[2:] == ("follow_up_re_entry", resolved, origin, carried), claim.act
    assert len(claim.act) == 5 and dataclasses.replace(again, act=claim.act) == claim   # the same claim whenever made
    assert turns[0].carried_subject is carried                          # the act set the reading the claim took
    assert _re_entered(written) == [{"user_msg": text, "resolved": resolved, "origin": origin}]   # one re-entry


def test_the_follow_ups_act_sets_the_reading_and_re_enters_once_and_the_ladders_own_route_dispatches(h, monkeypatch):
    _the_follow_up_entry_is_separated()
    router = h.router
    notes: list = []
    written: list = []
    acted: list = []
    _said_before(h, NEW_QUESTION)
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    real_act = router._act_follow_up_re_entry

    def act(turn, claim):
        unset = not hasattr(turn, "carried_subject")
        result = real_act(turn, claim)
        acted.append((claim.act[2:], unset, turn.carried_subject))
        return result

    monkeypatch.setattr(router, "_act_follow_up_re_entry", act)
    result = router.route(OPEN_CALCULATOR, decide_only=True)
    assert acted == [(("open calculator", NAMED_IN_TURN, False), True, False)]   # the walk ran the act named, once
    assert result.handled and result.source == "keyword", result
    assert h.calls == [OPEN_CALL], h.calls
    word, fields = _follow_note(notes)
    assert word == "matched" and fields[0] == ("carried_subject", False) and dict(fields)["source"] == "keyword", fields
    assert _re_entered(written) == [{"user_msg": OPEN_CALCULATOR, "resolved": "open calculator", "origin": NAMED_IN_TURN}]
    assert [n[0] for n in notes if n[1] == "matched" and dict(n[2]).get("scope") is None] == [FOLLOW]
    assert CARRIED_SUBJECT not in [w[:2] for w in written]


@pytest.mark.parametrize("earlier, text, resolved, origin, carried, answered", [
    # A turn that names a thing of the machine is told by the act card that nothing was changed; "it" names none.
    ((NEW_QUESTION,), "disable the service cups", "disable cups", NAMED_IN_TURN, False, ("act_card", True)),
    ((RESTART_CUPS,), "disable it", "disable cups", "follow_up:named_earlier", True, ("llm_freeform", False)),
], ids=["named in the turn", "carried from an earlier turn"])
def test_a_re_entry_no_route_acts_on_is_noted_declined_then_its_carried_subject_and_the_ladder_resumes_below(
        h, monkeypatch, earlier, text, resolved, origin, carried, answered):
    _the_follow_up_entry_is_separated()
    router = h.router
    # A manager that does not answer: a service it does not know is told by the keyword stage, which then acts.
    monkeypatch.setattr(router, "_read_service_unit", lambda *_a, **_k: ("unreadable", "", "no answer"), raising=False)
    notes: list = []
    written: list = []
    acted: list = []
    _said_before(h, *earlier)
    counted: list = []
    real_emit = router_mod.glass.emit

    def emit(*args, **fields):
        if ("emit",) + (args[:2],) == CARRIED_SUBJECT:
            counted.append(len(router._conv.history))                   # the conversation as the record finds it
        return real_emit(*args, **fields)

    monkeypatch.setattr(router_mod.glass, "emit", emit)
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    real_act = router._act_follow_up_re_entry
    monkeypatch.setattr(router, "_act_follow_up_re_entry",
                        lambda turn, claim: (acted.append(real_act(turn, claim)), acted[-1])[1])
    result = router.route(text, decide_only=True)
    assert acted == [None]                                              # the act answered nothing
    assert _follow_note(notes) == ("declined", [("carried_subject", carried), ("reason", NO_ACTION)]), notes
    stages = [n[0] for n in notes if dict(n[2]).get("scope") is None]
    assert stages.index(FOLLOW) < stages.index("current_data_offer")    # the ladder resumed at the next entry
    source, handled = answered                                          # the act card's, or the model's turn
    assert h.calls == [] and result.handled is handled and result.source == source, result
    assert _re_entered(written) == [{"user_msg": text, "resolved": resolved, "origin": origin}]
    own = [w for w in written if w[:2] in (("path_stage", (FOLLOW, "declined")), CARRIED_SUBJECT)]
    assert own == [("path_stage", (FOLLOW, "declined"), None)] + (      # the note, then the subject it carries
        [CARRIED_SUBJECT + (_carried_detail(text, counted[0]),)] if carried else []), own
    assert len(counted) == (1 if carried else 0)


def test_a_follow_up_with_nothing_to_act_on_is_claimed_firmly_for_one_question_and_its_act_asks_it(h, monkeypatch):
    _the_follow_up_entry_is_separated()
    router = h.router
    notes: list = []
    written: list = []
    claims: list = []
    _said_before(h, GREETING)
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    _claims_twice(h, monkeypatch, "_claim_follow_up_action", written, claims)
    turns = _turns_claimed(h, monkeypatch)
    result = router.route("install it", decide_only=True)
    (claim, again, nothing_written), = claims
    assert nothing_written, "the entry wrote while it claimed"
    assert (claim.stage, claim.outcome, claim.answerer) == (FOLLOW, "firm", "question"), claim
    assert (claim.tool, claim.arguments, claim.gates, claim.decline) == (None, None, (), None), claim
    assert claim.declining == (("turn:carried_subject", claim.act[-1]),)  # what it owes where it is passed over
    assert claim.notes == () and claim.why == () and claim.after_why == ()
    assert (claim.act[0],) + claim.act[2:] == ("follow_up_question", "install", "package", True), claim.act
    assert len(claim.act) == 5 and dataclasses.replace(again, act=claim.act) == claim
    assert result.handled and "Which package would you like me to install?" in result.text, result
    assert router._conv.pending_referent_gap == ("install", "package")  # the reply to it is read as its answer
    assert turns[0].carried_subject is True
    assert h.calls == [] and _re_entered(written) == []                 # nothing was re-entered or dispatched
    word, fields = _follow_note(notes)
    assert word == "matched" and fields[0] == ("carried_subject", True), fields
    asked = ("emit", ("decision", "follow_up_unresolved"), {"user_msg": "install it", "verb": "install", "kind": "package"})
    own = [w for w in written if w == asked or w[:2] == ("path_stage", (FOLLOW, "matched"))]
    assert own == [asked, ("path_stage", (FOLLOW, "matched"), None)], own   # the question's record, then the note
    assert CARRIED_SUBJECT not in [w[:2] for w in written]


@pytest.mark.parametrize("earlier, text, word, fields, carried", [
    ((), NEW_QUESTION, "skipped", [("reason", "no conversation yet")], False),
    ((GREETING,), NEW_QUESTION, "skipped",
     [("reason", "the message carries no earlier subject or referent")], False),
    ((GREETING,), TELL_ME_MORE, "declined", [("carried_subject", True), ("reason", NO_ACTION)], True),
    ((GREETING,), "try that again", "declined", [("carried_subject", True), ("reason", NO_ACTION)], True),
], ids=["a first message", "a message that follows nothing", "a follow-up that names no action",
        "an action with nothing to act on and no kind to ask about"])
def test_a_turn_the_follow_up_entry_does_not_claim_is_noted_and_its_reading_committed_by_the_walk(
        h, monkeypatch, earlier, text, word, fields, carried):
    _the_follow_up_entry_is_separated()
    router = h.router
    notes: list = []
    written: list = []
    claims: list = []
    _said_before(h, *earlier)
    history = len(router._conv.history)
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    _claims_twice(h, monkeypatch, "_claim_follow_up_action", written, claims)
    turns = _turns_claimed(h, monkeypatch)
    router.route(text, decide_only=True)
    (claim, again, nothing_written), = claims
    assert nothing_written, "the entry wrote while it claimed"
    assert (claim.outcome, claim.why[0], list(claim.why[2])) == ("none", word, fields), claim
    assert (claim.answerer, claim.act, claim.arguments, claim.gates) == (None, None, None, ()), claim
    assert claim.declining == (("turn:carried_subject", carried),)      # the reading is the walk's to commit
    owed = [(n[0], n[1], router_mod._as_written(dict(n[2])["detail"])) for n in claim.after_why]
    assert owed == ([CARRIED_SUBJECT + (_carried_detail(text, history),)] if carried else []), claim.after_why
    assert claim.notes == ()                                            # nothing is owed before the entry's note
    assert dataclasses.replace(again, why=claim.why) == claim
    assert _follow_note(notes) == (word, fields), notes                 # the walk wrote the claim's note
    assert turns[0].carried_subject is carried                          # and committed its reading
    own = [w for w in written if w[:2] in (("path_stage", (FOLLOW, word)), CARRIED_SUBJECT)]
    assert own == [("path_stage", (FOLLOW, word), None)] + owed, own     # the note, then the subject it carries
    assert _re_entered(written) == [] and h.calls == []                 # nothing was re-entered or dispatched


@pytest.mark.parametrize("earlier, text, outcome", [
    ((), NEW_QUESTION, "none"),
    ((GREETING,), TELL_ME_MORE, "none"),
    ((NEW_QUESTION,), OPEN_CALCULATOR, "conditional"),
    ((GREETING,), "install it", "firm"),
], ids=["skipped", "declined", "a re-entry", "the one question"])
def test_the_follow_up_entrys_claim_leaves_the_turn_and_the_conversation_as_they_were(
        h, monkeypatch, earlier, text, outcome):
    _the_follow_up_entry_is_separated()
    router = h.router
    written: list = []
    before = _said_before(h, *earlier)
    trail = list(getattr(router, "_route_trail", ()))                   # a first message has no trail yet
    _trace_writes(monkeypatch, written)
    turn = _a_turn(text)
    claim = router._claim_follow_up_action(turn)
    assert (claim.stage, claim.outcome) == (FOLLOW, outcome), claim
    assert not hasattr(turn, "carried_subject")                         # the claim leaves the reading unset
    assert _digest(router) == before and written == [] and h.calls == []
    assert list(getattr(router, "_route_trail", ())) == trail


def test_a_turn_that_forbids_tools_has_the_follow_ups_dispatch_stopped_at_its_own_gate(h, monkeypatch):
    _the_follow_up_entry_is_separated()
    router = h.router
    _said_before(h, NEW_QUESTION)
    steps = list(router_mod.LADDER_STEPS)
    steps.insert(steps.index("_claim_follow_up_action"), "_ladder_stand_in")
    monkeypatch.setattr(router_mod, "LADDER_STEPS", tuple(steps))
    monkeypatch.setattr(router, "_ladder_stand_in", lambda turn: setattr(router, "_turn_forbids_tools", True),
                        raising=False)
    notes: list = []
    written: list = []
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    router.route(OPEN_CALCULATOR, decide_only=True)
    assert h.calls == []                                                 # nothing dispatched
    declined = [w[2] for w in written if w[:2] == ("emit", ("decision", "dispatch_declined"))]
    assert ("open_application", "turn_text_forbids_tools") in [(d["tool"], d["reason"]) for d in declined], declined
    assert _follow_note(notes) == ("declined", [("carried_subject", False), ("reason", NO_ACTION)]), notes


def test_the_follow_up_entry_stands_where_its_step_stood_and_the_old_step_and_its_helper_are_gone():
    _the_follow_up_entry_is_separated()
    steps = router_mod.LADDER_STEPS
    at = steps.index("_claim_follow_up_action")
    assert steps[at - 1:at + 2] == ("_claim_typed_package_command", "_claim_follow_up_action", "_claim_current_data_offer")
    assert not hasattr(ConversationRouter, "_ladder_follow_up_action")
    assert not hasattr(ConversationRouter, "_try_follow_up_action")
    assert [router_mod.LADDER_ACTS.count(kind) for kind in ("follow_up_re_entry", "follow_up_question")] == [1, 1]


# ----------------------------------------------------------------------------- the machine's own address

IP = "ip"
MY_IP = "what is my ip"
MY_PUBLIC_IP = "what is my public ip"
MY_IP_THERE = "what's my ip on that server?"
THERE = "on that server"
MY_IP_AND_MORE = "what is my ip and what is my hostname"
NOT_AN_ADDRESS_QUESTION = [("reason", "_is_ip_query did not match")]
IFCONFIG = "/usr/sbin/ifconfig"
WON = ("trail", (IP, "won"))


def _the_ip_entry_is_separated() -> None:
    assert "_claim_ip" in _separated() and "ip_answer" in router_mod.LADDER_ACTS, \
        "the tree's ip entry does not claim, or the table lacks its act"


def _ip_note(notes: list) -> tuple:
    """The ip entry's own path-stage note for the turn: (word, its fields but the time)."""
    (note,) = [n for n in notes if n[0] == IP and dict(n[2]).get("scope") is None]
    return note[1], [field for field in note[2] if field[0] != "dur_ms"]


def _an_address_turn(text: str, *, forget: bool = False, web: tuple = (), split: bool = False):
    """A turn as the ip entry finds it: the readings the entries above it leave (a forget in the request, the clauses
    that ask for a web search, whether the request is split)."""
    made = _a_turn(text)
    made.forget_in_compound, made.web_clauses = forget, web
    made.decomposition = types.SimpleNamespace(needs_decomposition=split)
    return made


def _the_acts_writes(h, monkeypatch, written: list) -> None:
    """The trail's winner note and each fixed probe, onto `written` with the trace writes, in the order made."""
    router = h.router
    real_trail, real_probe = router._trail_note, router._run_fixed_command

    def trail(stage, what, **why):
        written.append(("trail", (stage, what), dict(why)))
        return real_trail(stage, what, **why)

    def probe(command, **given):
        written.append(("probe", (command.split()[0],), None))
        return real_probe(command, **given)

    monkeypatch.setattr(router, "_trail_note", trail)
    monkeypatch.setattr(router, "_run_fixed_command", probe)


@pytest.mark.parametrize("text, place", [(MY_IP, None), (MY_IP_THERE, THERE)], ids=["this machine", "another place"])
def test_an_address_question_is_claimed_firmly_for_the_codes_probes_and_the_claim_writes_nothing(
        h, monkeypatch, text, place):
    _the_ip_entry_is_separated()
    router = h.router
    written: list = []
    before = _said_before(h)
    trail = list(getattr(router, "_route_trail", ()))
    _trace_writes(monkeypatch, written)
    _the_acts_writes(h, monkeypatch, written)
    claim, again = router._claim_ip(_an_address_turn(text)), router._claim_ip(_an_address_turn(text))
    assert (claim.stage, claim.outcome, claim.answerer) == (IP, "firm", "probe"), claim
    assert (claim.act[0], claim.act[2]) == ("ip_answer", place) and len(claim.act) == 3, claim.act
    assert (claim.tool, claim.arguments, claim.gates, claim.decline) == (None, None, (), None), claim
    assert claim.declining == () and claim.notes == () and claim.why == () and claim.after_why == ()
    assert dataclasses.replace(again, act=claim.act) == claim
    assert _digest(router) == before and written == [] and h.calls == []   # no probe ran while the entry claimed
    assert list(getattr(router, "_route_trail", ())) == trail
    assert router._conv.pending_ipv6_offer is None


@pytest.mark.parametrize("text, place, answered_by, probes, offered", [
    (MY_PUBLIC_IP, None, "_answer_ip_query", [IFCONFIG, "dig"], True),
    (MY_IP, None, "_answer_ip_query", [IFCONFIG], True),
    (MY_IP_THERE, THERE, "_answer_ip_elsewhere", [IFCONFIG], False),
], ids=["the public address", "this machine", "another place"])
def test_the_ip_entrys_act_notes_the_winner_then_the_stage_then_runs_its_probes_and_answers(
        h, monkeypatch, text, place, answered_by, probes, offered):
    _the_ip_entry_is_separated()
    router = h.router
    notes: list = []
    written: list = []
    claims: list = []
    _said_before(h)
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    _the_acts_writes(h, monkeypatch, written)
    _claims_twice(h, monkeypatch, "_claim_ip", written, claims)
    result = router.route(text, decide_only=True)
    assert result.handled and result.source == "ip_answer", result
    (claim, _again, nothing_written), = claims
    assert nothing_written, "the entry wrote while it claimed"
    assert (claim.outcome, claim.act[0], claim.act[2]) == ("firm", "ip_answer", place), claim
    assert _ip_note(notes) == ("matched", [("pattern", "_is_ip_query"), ("answered_by", answered_by)]), notes
    own = [w for w in written if w[:2] in (WON, ("path_stage", (IP, "matched"))) or w[0] == "probe"]
    assert own == [WON + ({"matched": True, **({"place": place} if place else {})},),
                   ("path_stage", (IP, "matched"), None)] + [("probe", (command,), None) for command in probes], own
    assert [call[0] for call in h.calls] == ["run_command"] * len(probes), h.calls
    assert (router._conv.pending_ipv6_offer is not None) is offered     # a lookup is offered behind this machine's answer


@pytest.mark.parametrize("text, given, word, fields", [
    (NEW_QUESTION, {}, "declined", NOT_AN_ADDRESS_QUESTION),
    (MY_IP, {"forget": True}, "skipped", [("reason", "the request carries a forget")]),
    (MY_IP, {"web": ("the weather in paris",)}, "skipped", [("reason", "the turn asks for a web search")]),
    (MY_IP, {"split": True}, "skipped", None),
    (MY_IP_THERE, {"forget": True}, None, None),
    (MY_IP_THERE, {"web": ("the weather in paris",)}, None, None),
    (MY_IP_THERE, {"split": True}, None, None),
], ids=["another question", "a forget in the request", "a web search asked for", "a split request",
        "another place and a forget", "another place and a web search", "another place and a split request"])
def test_a_turn_the_ip_entry_does_not_claim_gives_its_note_and_writes_nothing(h, monkeypatch, text, given, word, fields):
    _the_ip_entry_is_separated()
    router = h.router
    written: list = []
    before = _said_before(h)
    trail = list(getattr(router, "_route_trail", ()))
    _trace_writes(monkeypatch, written)
    _the_acts_writes(h, monkeypatch, written)
    claim, again = router._claim_ip(_an_address_turn(text, **given)), router._claim_ip(_an_address_turn(text, **given))
    assert (claim.stage, claim.outcome) == (IP, "none"), claim             # the turn is left to the entries below
    assert (claim.answerer, claim.act, claim.arguments, claim.gates) == (None, None, None, ()), claim
    assert claim.declining == () and claim.notes == () and claim.after_why == ()
    assert claim.why[0] in ("skipped", "declined") and type(claim.why[1]) is float
    if word is not None:
        assert claim.why[0] == word, claim.why
    if fields is not None:
        assert list(claim.why[2]) == fields, claim.why
    assert dataclasses.replace(again, why=claim.why) == claim
    assert _digest(router) == before and written == [] and h.calls == []
    assert list(getattr(router, "_route_trail", ())) == trail


@pytest.mark.parametrize("text, word, fields, source", [
    (NEW_QUESTION, "declined", NOT_AN_ADDRESS_QUESTION, "llm_freeform"),
    (MY_IP_AND_MORE, "skipped", None, "decomposed"),
], ids=["another question", "a split request"])
def test_the_walk_writes_the_ip_entrys_note_and_the_ladder_goes_on_below_it(
        h, monkeypatch, text, word, fields, source):
    _the_ip_entry_is_separated()
    router = h.router
    notes: list = []
    written: list = []
    claims: list = []
    _said_before(h)
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    _the_acts_writes(h, monkeypatch, written)
    _claims_twice(h, monkeypatch, "_claim_ip", written, claims)
    result = router.route(text, decide_only=True)
    (claim, _again, nothing_written), = claims
    assert nothing_written, "the entry wrote while it claimed"
    assert (claim.outcome, claim.why[0]) == ("none", word), claim
    noted, noted_fields = _ip_note(notes)
    assert noted == word and (fields is None or noted_fields == fields), notes   # the walk wrote the claim's note
    assert [w for w in written if w[:2] == WON and "scope" not in w[2]] == []   # a part's own answer is its own note
    assert result.source == source, result
    stages = [n[0] for n in notes if dict(n[2]).get("scope") is None]
    assert stages.index(IP) < stages.index("decomposed")                # the next entry had the turn


def test_a_turn_that_forbids_tools_has_each_of_the_ip_entrys_probes_stopped_at_the_probes_own_check(h, monkeypatch):
    _the_ip_entry_is_separated()
    router = h.router
    notes: list = []
    written: list = []
    _said_before(h)
    steps = list(router_mod.LADDER_STEPS)
    steps.insert(steps.index("_claim_ip"), "_ladder_stand_in")
    monkeypatch.setattr(router_mod, "LADDER_STEPS", tuple(steps))
    monkeypatch.setattr(router, "_ladder_stand_in", lambda turn: setattr(router, "_turn_forbids_tools", True),
                        raising=False)
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    _the_acts_writes(h, monkeypatch, written)
    result = router.route(MY_PUBLIC_IP, decide_only=True)
    assert h.calls == []                                                 # nothing dispatched
    declined = [w[2] for w in written if w[:2] == ("emit", ("decision", "dispatch_declined"))]
    assert [(d["tool"], d["reason"], d["path"], d["command"].split()[0]) for d in declined] == [
        ("run_command", "turn_text_forbids_tools", "code_owned_fixed_command", command)
        for command in (IFCONFIG, "dig")], declined
    assert _ip_note(notes)[0] == "matched" and result.handled and result.source == "ip_answer", result
    # The answer says that it did not read, and why: never "unavailable", which
    # tells a reading it never made as the machine's failure.
    assert result.text.startswith("I have not read your IPv4 addresses: your message asked me not to "
                                  "run commands or use tools"), result.text
    assert "unavailable" not in result.text, result.text


def test_the_ip_entry_stands_where_its_step_stood_and_the_old_step_is_gone():
    _the_ip_entry_is_separated()
    steps = router_mod.LADDER_STEPS
    at = steps.index("_claim_ip")
    assert steps[at - 1:at + 2] == ("_claim_explain", "_claim_ip", "_claim_decomposed")
    assert not hasattr(ConversationRouter, "_ladder_ip")
    assert router_mod.LADDER_ACTS.count("ip_answer") == 1


# ----------------------------------------------------------------------------- what the memory slot is asked

MEMORY = "memory"
WON_MEMORY = ("trail", (MEMORY, "won"))
NOT_A_MEMORY_REQUEST = [("reason", "not a memory request")]
LAST_TIME = "what were we working on?"
KNOWN = "what do you know about me?"
FORGET = "forget about my backup drive"
REMEMBER = "remember that my backup drive is /dev/sdb1"
RECALL = "which shell do I use again?"
KEEPS = "do you have a memory"
PREFERENCE = "my editor is vim"
COMPLAINT = "my wifi is slow"
PREFERENCE_OFFER = ("preference", "editor", "vim", PREFERENCE)
COMPLAINT_OFFER = ("complaint", "wifi", "slow", COMPLAINT)
SHELL = ("shell", "zsh")
DRIVE = ("backup drive", "/dev/sdb1")
STORE_CALLS = ("store", "extract_and_store", "list_all", "format_forget_response", "format_transparency_response",
               "format_keeps_a_memory_response", "format_welcome_back", "start_session", "record_turn")
RECORDED = ["start_session", "record_turn"]         # the turn's record, in the store's session of this conversation


def _the_memory_entry_is_separated() -> None:
    assert "_claim_memory" in _separated() and "memory_operation" in router_mod.LADDER_ACTS, \
        "the tree's memory entry does not claim, or the table lacks its act"


def _memory_note(notes: list) -> tuple:
    """The memory entry's own path-stage note for the turn: (word, its fields but the time)."""
    (note,) = [n for n in notes if n[0] == MEMORY and dict(n[2]).get("scope") is None]
    return note[1], [field for field in note[2] if field[0] != "dur_ms"]


def _a_private_store(h, monkeypatch, tmp_path, written: list, *, offer=None, facts=()):
    """A store of the case's own on the router, each of its calls onto `written` in the order made, and the memory
    offer the case names standing. Returns a reader of what the store holds that `written` does not see."""
    from intergen.memory import MemoryManager
    router = h.router
    store = MemoryManager(db_path=tmp_path / "facts.db")
    for key, value in facts:
        store.store(key, value)
    held = store.list_all

    def spied(name, real):
        def call(*given, **named):
            written.append(("store", (name,), None))
            return real(*given, **named)
        return call

    for name in STORE_CALLS:
        monkeypatch.setattr(store, name, spied(name, getattr(store, name)))
    monkeypatch.setattr(router, "_memory", store)
    monkeypatch.setattr(router._conv, "pending_memory_offer", offer)
    monkeypatch.setattr(router._conv, "memory_session_id", None)        # no session of an earlier case's store
    return lambda: [(fact.key, fact.value) for fact in held()]


@pytest.mark.parametrize("text, offer, outcome, answerer, lapses, reading", [
    (LAST_TIME, None, "firm", "code", False, ("session_recall",)),
    (KNOWN, None, "firm", "code", False, ("transparency",)),
    (KEEPS, None, "firm", "code", False, ("keeps_a_memory",)),
    (FORGET, None, "firm", "code", False, ("forget", "my backup drive")),
    (REMEMBER, None, "firm", "code", False, ("remember",)),
    (PREFERENCE, None, "firm", "offer", False, ("preference", "editor", "vim")),
    (COMPLAINT, None, "firm", "offer", False, ("complaint", "wifi", "slow")),
    (RECALL, None, "conditional", "code", False, ("recall",)),
    ("yes", PREFERENCE_OFFER, "firm", "code", False, ("offer_stored", "editor", "vim")),
    ("yes", COMPLAINT_OFFER, "conditional", "re-entry", False, ("offer_re_route", COMPLAINT)),
    ("no", PREFERENCE_OFFER, "firm", "code", False, ("offer_declined",)),
    ("no", COMPLAINT_OFFER, "firm", "code", False, ("offer_declined",)),
    (KNOWN, PREFERENCE_OFFER, "firm", "code", True, ("transparency",)),
    (RECALL, COMPLAINT_OFFER, "conditional", "code", True, ("recall",)),
], ids=["a session recall", "what is stored", "whether a memory is kept", "a forget", "a remember", "a stated preference", "a reported complaint",
        "a recall question", "a yes to a preference offer", "a yes to a complaint offer", "a no to a preference offer",
        "a no to a complaint offer", "another request while an offer stands", "a recall question while an offer stands"])
def test_a_request_the_memory_slot_reads_is_claimed_for_its_one_operation_and_the_claim_writes_nothing(
        h, monkeypatch, tmp_path, text, offer, outcome, answerer, lapses, reading):
    _the_memory_entry_is_separated()
    router = h.router
    written: list = []
    _said_before(h)
    held = _a_private_store(h, monkeypatch, tmp_path, written, offer=offer, facts=[SHELL, DRIVE])
    before = _digest(router)
    trail = list(getattr(router, "_route_trail", ()))
    _trace_writes(monkeypatch, written)
    _the_acts_writes(h, monkeypatch, written)
    claim, again = router._claim_memory(_a_turn(text)), router._claim_memory(_a_turn(text))
    assert (claim.stage, claim.outcome, claim.answerer) == (MEMORY, outcome, answerer), claim
    assert claim.act[0] == "memory_operation" and claim.act[2:] == (lapses, reading) and len(claim.act) == 4, claim.act
    re_enters = reading[0] == "offer_re_route"       # the complaint's own words go to the routes, under every gate
    assert (claim.arguments, claim.gates) == (
        ((("text", COMPLAINT),), router_mod.LADDER_GATES) if re_enters else (None, ())), claim
    assert (claim.tool, claim.decline) == (None, None) and type(claim.act[1]) is float, claim
    assert claim.declining == ((("conv:pending_memory_offer", None),) if claim.act[2] else ())  # a lapsed offer
    assert claim.notes == () and claim.why == () and claim.after_why == ()
    assert dataclasses.replace(again, act=claim.act) == claim and again.act[2:] == claim.act[2:]
    assert _digest(router) == before and written == [] and h.calls == []   # not the slot, the trace or the store
    assert router._conv.pending_memory_offer == offer and held() == [DRIVE, SHELL]
    assert list(getattr(router, "_route_trail", ())) == trail


@pytest.mark.parametrize("stored, offer, word, fields, declining", [
    (False, None, "skipped", [("reason", "no memory store")], ()),
    (True, None, "declined", NOT_A_MEMORY_REQUEST, ()),
    (True, PREFERENCE_OFFER, "declined", NOT_A_MEMORY_REQUEST, (("conv:pending_memory_offer", None),)),
], ids=["no store", "another question", "another question while an offer stands"])
def test_a_turn_the_memory_entry_does_not_claim_gives_its_note_and_names_the_offer_that_lapses(
        h, monkeypatch, tmp_path, stored, offer, word, fields, declining):
    _the_memory_entry_is_separated()
    router = h.router
    written: list = []
    _said_before(h)
    held = _a_private_store(h, monkeypatch, tmp_path, written, offer=offer, facts=[SHELL])
    if not stored:
        monkeypatch.setattr(router, "_memory", None)
    before = _digest(router)
    trail = list(getattr(router, "_route_trail", ()))
    _trace_writes(monkeypatch, written)
    _the_acts_writes(h, monkeypatch, written)
    claim, again = router._claim_memory(_a_turn(NEW_QUESTION)), router._claim_memory(_a_turn(NEW_QUESTION))
    assert (claim.stage, claim.outcome) == (MEMORY, "none"), claim         # the turn is left to the entries below
    assert (claim.answerer, claim.act, claim.arguments, claim.gates) == (None, None, None, ()), claim
    assert claim.declining == declining and claim.notes == () and claim.after_why == (), claim
    assert claim.why[0] == word and type(claim.why[1]) is float and list(claim.why[2]) == fields, claim.why
    assert dataclasses.replace(again, why=claim.why) == claim
    assert _digest(router) == before and written == [] and h.calls == []
    assert router._conv.pending_memory_offer == offer and held() == [SHELL]   # the walk ends the offer, not the claim
    assert list(getattr(router, "_route_trail", ())) == trail


@pytest.mark.parametrize("text, offer, facts, first_call, answer, slot, holds", [
    (REMEMBER, None, [SHELL], "extract_and_store", "Got it. I'll remember: **backup drive** = /dev/sdb1", None,
     [DRIVE, SHELL]),
    (FORGET, None, [SHELL, DRIVE], "format_forget_response",
     "Done. I've forgotten 1 thing about 'my backup drive': backup drive.", None, [SHELL]),
    (KNOWN, None, [SHELL], "format_transparency_response", "- **shell**: zsh", None, [SHELL]),
    (KEEPS, None, [SHELL], "format_keeps_a_memory_response", "- **shell**: zsh", None, [SHELL]),
    (LAST_TIME, None, [SHELL], "format_welcome_back", "I don't have any record of a previous session.", None, [SHELL]),
    (RECALL, None, [SHELL], "list_all", "Shell is zsh.", None, [SHELL]),
    (PREFERENCE, None, [SHELL], None, "Got it — your editor is vim. Want me to remember that?", PREFERENCE_OFFER,
     [SHELL]),
    (COMPLAINT, None, [SHELL], None, "That sounds frustrating — your wifi is slow. Want me to look into it?",
     COMPLAINT_OFFER, [SHELL]),
    ("yes", PREFERENCE_OFFER, [SHELL], "store", "Done — I'll remember that your editor is vim.", None,
     [("editor", "vim"), SHELL]),
    ("nope", COMPLAINT_OFFER, [SHELL], None, "No problem — I won't.", None, [SHELL]),
    (KNOWN, COMPLAINT_OFFER, [SHELL], "format_transparency_response", "- **shell**: zsh", None, [SHELL]),
], ids=["a remember", "a forget", "what is stored", "whether a memory is kept", "a session recall", "a recall question", "a stated preference",
        "a reported complaint", "a yes to a preference offer", "a no to a complaint offer",
        "another request while an offer stands"])
def test_the_memory_entrys_act_performs_the_operation_then_notes_the_winner_and_the_stage_and_answers(
        h, monkeypatch, tmp_path, text, offer, facts, first_call, answer, slot, holds):
    _the_memory_entry_is_separated()
    router = h.router
    notes: list = []
    written: list = []
    claims: list = []
    _said_before(h, *([offer[3]] if offer else []))                     # an offer stands after the turn that made it
    held = _a_private_store(h, monkeypatch, tmp_path, written, offer=offer, facts=facts)
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    _the_acts_writes(h, monkeypatch, written)
    _claims_twice(h, monkeypatch, "_claim_memory", written, claims)
    result = router.route(text, decide_only=True)
    assert result.handled and result.source == MEMORY and answer in result.text, result
    (claim, _again, nothing_written), = claims
    assert nothing_written, "the entry wrote while it claimed"
    assert claim.act[0] == "memory_operation" and _memory_note(notes)[0] == "matched", (claim, notes)
    own = [w for w in written if w[0] == "store" or w[:2] in (WON_MEMORY, ("path_stage", (MEMORY, "matched")))]
    at = own.index(("path_stage", (MEMORY, "matched"), None))
    assert own[at - 1] == WON_MEMORY + ({},), own
    assert [w[1][0] for w in own[:at - 1]][:1] == ([first_call] if first_call else []), own   # the store, then the notes
    assert [w[1][0] for w in own[at + 1:]] == RECORDED, own                                   # then the turn's record
    assert router._conv.pending_memory_offer == slot and held() == holds
    assert h.calls == []


def test_a_recall_question_the_store_holds_nothing_for_is_noted_declined_by_the_act_and_the_ladder_resumes(
        h, monkeypatch, tmp_path):
    _the_memory_entry_is_separated()
    router = h.router
    notes: list = []
    written: list = []
    claims: list = []
    _said_before(h)
    held = _a_private_store(h, monkeypatch, tmp_path, written, offer=COMPLAINT_OFFER, facts=[("editor", "vim")])
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    _the_acts_writes(h, monkeypatch, written)
    _claims_twice(h, monkeypatch, "_claim_memory", written, claims)
    result = router.route(RECALL, decide_only=True)
    assert result.source != MEMORY, result                               # the entries below had the turn
    (claim, _again, nothing_written), = claims
    assert nothing_written and (claim.outcome, claim.act[2:]) == ("conditional", (True, ("recall",))), claim
    assert _memory_note(notes) == ("declined", NOT_A_MEMORY_REQUEST), notes
    assert [w for w in written if w[:2] == WON_MEMORY] == []
    assert ("store", ("list_all",), None) in written                     # the act read the store
    assert router._conv.pending_memory_offer is None and held() == [("editor", "vim")]   # the offer ended with the turn
    stages = [n[0] for n in notes if dict(n[2]).get("scope") is None]
    assert stages.index(MEMORY) < stages.index("keyword")


@pytest.mark.parametrize("handled", [True, False], ids=["the complaint is answered", "no route handles the complaint"])
def test_a_yes_to_a_complaint_offer_routes_the_complaint_again_and_the_entry_notes_what_came_of_it(
        h, monkeypatch, tmp_path, handled):
    _the_memory_entry_is_separated()
    router = h.router
    notes: list = []
    written: list = []
    claims: list = []
    _said_before(h)
    held = _a_private_store(h, monkeypatch, tmp_path, written, offer=COMPLAINT_OFFER, facts=[SHELL])

    def routed_again(text, **given):
        written.append(("re_route", (text,), dict(given)))
        return _answer() if handled else RouteResult(handled=False)

    monkeypatch.setattr(router, "_route_single", routed_again)
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    _the_acts_writes(h, monkeypatch, written)
    _claims_twice(h, monkeypatch, "_claim_memory", written, claims)
    result = router.route("yes", decide_only=True)
    assert (result.source == "stand_in") is handled, result              # the complaint's answer, or the entries below
    (claim, _again, nothing_written), = claims
    assert nothing_written, "the entry wrote while it claimed"
    assert (claim.outcome, claim.answerer, claim.gates) == ("conditional", "re-entry", router_mod.LADDER_GATES), claim
    own = [w for w in written if w[0] == "re_route" or w[:2] in (
        WON_MEMORY, ("path_stage", (MEMORY, "matched")), ("path_stage", (MEMORY, "declined")))]
    again = ("re_route", (COMPLAINT,), {})
    if handled:
        assert own == [again, WON_MEMORY + ({},), ("path_stage", (MEMORY, "matched"), None)], own
        assert [w[1][0] for w in written if w[0] == "store"] == RECORDED, written   # the entry records the answer
    else:
        assert own == [again, ("path_stage", (MEMORY, "declined"), None)], own
        assert _memory_note(notes) == ("declined", NOT_A_MEMORY_REQUEST), notes
        stages = [n[0] for n in notes if dict(n[2]).get("scope") is None]
        assert stages.index(MEMORY) < stages.index("keyword")
    assert router._conv.pending_memory_offer is None and held() == [SHELL]   # the offer is used up either way


@pytest.mark.parametrize("stored, offer, word, fields", [
    (False, None, "skipped", [("reason", "no memory store")]),
    (True, None, "declined", NOT_A_MEMORY_REQUEST),
    (True, PREFERENCE_OFFER, "declined", NOT_A_MEMORY_REQUEST),
], ids=["no store", "another question", "another question while an offer stands"])
def test_the_walk_writes_the_memory_entrys_note_ends_an_offer_the_reply_did_not_take_and_the_ladder_goes_on(
        h, monkeypatch, tmp_path, stored, offer, word, fields):
    _the_memory_entry_is_separated()
    router = h.router
    notes: list = []
    written: list = []
    claims: list = []
    _said_before(h)
    held = _a_private_store(h, monkeypatch, tmp_path, written, offer=offer, facts=[SHELL])
    if not stored:
        monkeypatch.setattr(router, "_memory", None)
    _path_notes(monkeypatch, notes)
    _trace_writes(monkeypatch, written)
    _the_acts_writes(h, monkeypatch, written)
    _claims_twice(h, monkeypatch, "_claim_memory", written, claims)
    result = router.route(NEW_QUESTION, decide_only=True)
    assert result.source != MEMORY and _memory_note(notes) == (word, fields), (result, notes)
    (claim, _again, nothing_written), = claims
    assert nothing_written and (claim.outcome, claim.why[0]) == ("none", word), claim
    assert [w for w in written if w[:2] == WON_MEMORY] == []
    assert router._conv.pending_memory_offer is None and held() == [SHELL]   # the walk ended the offer, not the claim
    stages = [n[0] for n in notes if dict(n[2]).get("scope") is None]
    assert stages.index(MEMORY) < stages.index("keyword")                # the next entry had the turn


def test_the_memory_helper_performs_the_one_reading_the_claim_makes(h, monkeypatch, tmp_path):
    _the_memory_entry_is_separated()
    router = h.router
    written: list = []
    made: list = []
    _said_before(h)
    held = _a_private_store(h, monkeypatch, tmp_path, written, facts=[SHELL])
    real_reading, real_performed = router._memory_reading, router._memory_performed
    monkeypatch.setattr(router, "_memory_reading", lambda text: made.append(("read", text)) or real_reading(text))
    monkeypatch.setattr(router, "_memory_performed", lambda text, lapses, reading: made.append(
        ("performed", text, lapses, reading)) or real_performed(text, lapses, reading))
    result = router._try_memory(REMEMBER)
    assert result.handled and result.source == MEMORY, result
    assert made == [("read", REMEMBER), ("performed", REMEMBER, False, ("remember",))], made
    assert held() == [DRIVE, SHELL]


def test_the_memory_entry_stands_where_its_step_stood_and_the_old_step_is_gone():
    _the_memory_entry_is_separated()
    steps = router_mod.LADDER_STEPS
    at = steps.index("_claim_memory")
    assert steps[at - 1:at + 2] == ("_claim_identity", "_claim_memory", "_claim_system_noun_teach")
    assert not hasattr(ConversationRouter, "_ladder_memory")
    assert router_mod.LADDER_ACTS.count("memory_operation") == 1


# ----------------------------------------------------------------------------- the explain entry

EXPLAIN = "explain"
A_HOW_TO = "how do i take a screenshot"
A_TAUGHT_HOW_TO = "how do i install htop"
AN_UNCOVERED_HOW_TO = "how do i fold a paper crane"
WHAT_THE_ASSISTANT_DOES = "how do you update the system when i ask you to"
WHAT_THE_ASSISTANT_IS = "what can you do"
A_CARRIED_REQUEST = "take a screenshot"
ASKED_OF_ANOTHER_PLACE = "is sshd running on the server"
A_COMPOUND_HOW_TO = "how do i update the system and list installed packages"
A_HOW_TO_WITH_A_FORGET = "forget my name and how do i take a screenshot"
EXPLAIN_ACTS = ("how_to_answer", "model_explanation", "assistant_template_answer")
REJECTED = ("trail", ("dispatch", "rejected"))
DECLINED_ELSEWHERE = ("emit", ("decision", "dispatch_declined"))
RETRIEVED = ("path_entry", ("retrieval",))
LADDER_ENTRY = ("path_entry", ("ladder",))                     # the entry a path-stage note leaves on the path
EXPLAIN_TURNS = [
    (A_HOW_TO, ("firm", "code", "how_to_answer")),
    (A_TAUGHT_HOW_TO, ("firm", "code", "how_to_answer")),
    (AN_UNCOVERED_HOW_TO, ("firm", "model", "model_explanation")),
    (WHAT_THE_ASSISTANT_DOES, ("firm", "model", "model_explanation")),
    (WHAT_THE_ASSISTANT_IS, ("firm", "code", "assistant_template_answer")),
    (NEW_QUESTION, ("none", None, "declined")),
    (A_CARRIED_REQUEST, ("none", None, "declined")),
    (ASKED_OF_ANOTHER_PLACE, ("none", None, "declined")),
    (A_COMPOUND_HOW_TO, ("none", None, "skipped")),
    (A_HOW_TO_WITH_A_FORGET, ("none", None, "skipped")),
]


def _the_explain_entry_is_separated() -> None:
    assert "_claim_explain" in _separated() and set(EXPLAIN_ACTS) <= set(router_mod.LADDER_ACTS), \
        "the tree's explain entry does not claim, or the table lacks its acts"


def _timeless(claim):
    """A claim without the clock: its act and its path-stage note hold the entry's start."""
    return dataclasses.replace(claim, act=claim.act and claim.act[:1] + claim.act[2:],
                               why=claim.why and claim.why[:1] + claim.why[2:])


def _the_walk_at(h, monkeypatch, entry: str, written: list, claims: list, after: list) -> None:
    """The entry `entry` asked twice where the walk asks it, onto `claims`: (the claim, the claim again, whether
    nothing was written between the two, how many writes stood before it). Every trail step WRITTEN, onto `written`
    with the trace writes in the order made (a step held while a question is asked as a reading is not written).
    And where the walk reaches the entry after it, onto `after`: (how many writes stood, the turn's notes, the
    turn). An act that asks its own entry again, with more than the turn, reaches the entry itself. No entry follows
    the ladder's last one: `after` stays empty there. The dispatch asks the destructive decline's claim function
    where it asks the class of a turn: that ask is neither the walk asking the entry nor the walk reaching it,
    and is recorded on neither list."""
    router = h.router
    steps = router_mod.LADDER_STEPS
    following = None if entry == steps[-1] else steps[steps.index(entry) + 1]
    real_trail, real_claim = router._trail_note, getattr(router, entry)
    real_next = following and getattr(router, following)
    asking: list = []
    real_class = router._class_of_the_turn

    def class_of_the_turn(turn, dispatch):
        asking.append(True)
        try:
            return real_class(turn, dispatch)
        finally:
            asking.pop()

    def trail(stage, what, **why):
        if router._held_records is None:
            written.append(("trail", (stage, what), dict(why)))
        return real_trail(stage, what, **why)

    def state():
        return _digest(router), len(written), len(h.calls), h.model_calls["n"]

    def asked(turn, **more):
        if more or asking:
            return real_claim(turn, **more)
        before = state()
        first, second = real_claim(turn), real_claim(turn)
        claims.append((first, second, before == state(), len(written)))
        return first

    def next_entry(turn):
        if not asking:
            after.append((len(written), _observed_turn_notes(router), turn))
        return real_next(turn)

    _trace_writes(monkeypatch, written)
    monkeypatch.setattr(router, "_trail_note", trail)
    monkeypatch.setattr(router, "_class_of_the_turn", class_of_the_turn)
    monkeypatch.setattr(router, entry, asked)
    if following:
        monkeypatch.setattr(router, following, next_entry)


def _the_walk_at_explain(h, monkeypatch, written: list, claims: list, after: list) -> None:
    _the_walk_at(h, monkeypatch, "_claim_explain", written, claims, after)


@pytest.mark.parametrize("text, shape", EXPLAIN_TURNS, ids=[t[0] for t in EXPLAIN_TURNS])
def test_the_explain_entry_claims_from_its_readings_and_writes_nothing(h, monkeypatch, text, shape):
    _the_explain_entry_is_separated()
    written, claims, after = [], [], []
    _said_before(h)
    _the_walk_at_explain(h, monkeypatch, written, claims, after)
    h.router.route(text, decide_only=True)
    claim, again, nothing_written, _stood = claims[0]
    assert nothing_written, "the entry wrote while it claimed"
    assert (claim.stage, claim.outcome, claim.answerer, (claim.act or claim.why)[0]) == (EXPLAIN,) + shape, claim
    assert _timeless(again) == _timeless(claim)
    assert (claim.tool, claim.arguments, claim.gates, claim.decline, claim.after_why) == (None, None, (), None, ())
    assert bool(claim.why and claim.declining) == (claim.outcome == "none") == (claim.act is None), claim
    assert all(note[0] in ("trail", "emit", "path_entry", "span") for note in claim.notes), claim.notes


def test_what_the_keyword_question_owes_is_written_by_the_walk_where_the_entry_stands(h, monkeypatch):
    _the_explain_entry_is_separated()
    written, claims, after = [], [], []
    _said_before(h)
    _the_walk_at_explain(h, monkeypatch, written, claims, after)
    h.router.route(ASKED_OF_ANOTHER_PLACE, decide_only=True)
    claim, _again, nothing_written, stood = claims[0]
    reached, notes, _turn = after[0]
    assert nothing_written, "the entry wrote while it claimed"
    own = [w for w in written[stood:reached] if w[:2] != LADDER_ENTRY]
    assert [w[:2] for w in own] == [REJECTED, DECLINED_ELSEWHERE, ("path_stage", (EXPLAIN, "declined"))], own
    assert own[0][2]["reason"] == own[1][2]["reason"] == "another_place", own
    assert [n[:2] for n in claim.notes] == [REJECTED, DECLINED_ELSEWHERE, ("span", ("explain_prior", False))], claim.notes
    assert dict(claim.declining)["note:_last_dispatch_decline_reason"] == "another_place", claim.declining
    assert notes["_last_dispatch_decline_reason"] == "another_place" and notes["_referent_gap"] == "", notes
    assert "_held_records" not in notes


def test_the_explain_reading_writes_nothing_and_the_kept_helper_writes_what_the_reading_owed(h, monkeypatch):
    _the_explain_entry_is_separated()
    router = h.router
    written, claims, after = [], [], []
    before = _said_before(h)
    _the_walk_at_explain(h, monkeypatch, written, claims, after)
    prior, records, notes, answer = router._explain_reading(ASKED_OF_ANOTHER_PLACE)
    assert (prior, answer) == (False, None) and [r[:2] for r in records] == [REJECTED, DECLINED_ELSEWHERE], records
    assert dict(notes) == {"_last_dispatch_decline_reason": "another_place", "_referent_gap": "",
                           "_install_not_held": None}, notes
    assert _digest(router) == before and written == []
    assert router._try_explain(ASKED_OF_ANOTHER_PLACE) == (None, False)
    assert [w[:2] for w in written] == [REJECTED, DECLINED_ELSEWHERE], written
    assert (router._last_dispatch_decline_reason, router._referent_gap) == ("another_place", "")
    assert router._held_records is None


def test_a_question_asked_as_a_reading_that_removes_a_note_is_refused_and_the_notes_stand(h):
    router = h.router
    _said_before(h)
    router._referent_gap = "package"
    before = _digest(router)

    def removes():
        del router._referent_gap

    with pytest.raises(RuntimeError, match="removed the turn's notes"):
        router._asked_as_a_reading(removes)
    assert _digest(router) == before and router._referent_gap == "package" and router._held_records is None


@pytest.mark.parametrize("text, kind, renderer", [
    (A_HOW_TO, "entry", "howto_corpus"), (A_TAUGHT_HOW_TO, "taught", "package_action_teach"),
], ids=["a curated entry", "a taught package action"])
def test_the_how_to_act_delivers_the_answer_then_notes_the_winner_and_the_stage(h, monkeypatch, text, kind, renderer):
    _the_explain_entry_is_separated()
    written, claims, after = [], [], []
    _said_before(h)
    _the_walk_at_explain(h, monkeypatch, written, claims, after)
    result = h.router.route(text, decide_only=True)
    (claim, _again, nothing_written, stood), = claims
    assert nothing_written and after == [], "the entry wrote while it claimed, or the walk went on"
    assert claim.act[4][0] == kind and claim.act[2] is True and claim.act[3] == (), claim.act
    assert (result.source, result.handled, result.answer_linkage.renderer) == (EXPLAIN, True, renderer), result
    own = [w[:2] for w in written[stood:]]
    assert own[0] == RETRIEVED and own.count(RETRIEVED) == 1, own    # the claim's note, written by the walk first
    marks = [own.index(mark) for mark in (RETRIEVED, ("emit", ("decision", "history_write")),
                                          ("trail", (EXPLAIN, "won")), ("path_stage", (EXPLAIN, "matched")))]
    assert marks == sorted(marks), own


@pytest.mark.parametrize("text, won, first_field", [
    (AN_UNCOVERED_HOW_TO, {"explain_prior": True}, "pattern"),
    (WHAT_THE_ASSISTANT_DOES, {"assistant_actor": True}, "reason"),
], ids=["an instruction the corpus does not cover", "what the assistant itself does"])
def test_the_model_explanation_act_notes_the_stage_then_asks_the_model_once_and_notes_the_winner(
        h, monkeypatch, text, won, first_field):
    _the_explain_entry_is_separated()
    notes: list = []
    written, claims, after = [], [], []
    _said_before(h)
    _path_notes(monkeypatch, notes)
    _the_walk_at_explain(h, monkeypatch, written, claims, after)
    asked = h.model_calls["n"]
    result = h.router.route(text, decide_only=False)
    (claim, _again, nothing_written, stood), = claims
    assert nothing_written and after == [], "the entry wrote while it claimed, or the walk went on"
    assert (result.source, result.handled) == ("llm_freeform", True) and h.calls == [], result
    assert h.model_calls["n"] == asked + 1
    own = written[stood:]
    assert [w[:2] for w in own].index(("path_stage", (EXPLAIN, "matched"))) < own.index(
        ("trail", ("llm_freeform", "won"), won)), own
    (note,) = [n for n in notes if n[0] == EXPLAIN]
    fields = [field for field in note[2] if field[0] != "dur_ms"]
    assert note[1] == "matched" and fields[0][0] == first_field and fields[-1] == ("answered_by", "llm_freeform"), note


def test_a_streamed_model_explanation_is_decided_by_the_act_before_any_winner_is_noted(h, monkeypatch):
    _the_explain_entry_is_separated()
    written, claims, after = [], [], []
    _said_before(h)
    _the_walk_at_explain(h, monkeypatch, written, claims, after)
    result = h.router.route(AN_UNCOVERED_HOW_TO, decide_only=True)
    (_claim, _again, nothing_written, stood), = claims
    own = [w[:2] for w in written[stood:]]
    assert nothing_written and result.source == "llm_freeform", result
    noted, decided = own.index(("path_stage", (EXPLAIN, "matched"))), own.index(("emit", ("route", "decided")))
    assert noted < decided and ("trail", ("llm_freeform", "won")) not in own[:decided], own


def test_the_template_act_notes_the_entry_skipped_then_the_identity_winner_and_answers(h, monkeypatch):
    _the_explain_entry_is_separated()
    written, claims, after = [], [], []
    _said_before(h)
    _the_walk_at_explain(h, monkeypatch, written, claims, after)
    result = h.router.route(WHAT_THE_ASSISTANT_IS, decide_only=True)
    (claim, _again, nothing_written, stood), = claims
    assert nothing_written and after == [], "the entry wrote while it claimed, or the walk went on"
    own = [w[:2] for w in written[stood:] if w[:2] != LADDER_ENTRY]
    assert own[:3] == [("path_stage", (EXPLAIN, "skipped")), ("trail", ("identity", "won")),
                       ("path_stage", ("identity", "matched"))], own
    assert (result.source, result.handled, result.text) == ("identity", True, claim.act[3]) and h.calls == []
    assert result.answer_linkage.renderer == "self_awareness_template"


def test_the_entrys_shared_readings_reach_the_turn_where_it_does_not_claim(h, monkeypatch):
    """Here by the walk's commit. Where the entry claims, its act sets the same readings itself (this file's last
    case)."""
    _the_explain_entry_is_separated()
    written, claims, after = [], [], []
    _said_before(h)
    _the_walk_at_explain(h, monkeypatch, written, claims, after)
    h.router.route(A_COMPOUND_HOW_TO, decide_only=True)
    claim, _again, nothing_written, _stood = claims[0]
    _reached, _notes, turn = after[0]
    changes = dict(claim.declining)
    assert nothing_written, "the entry wrote while it claimed"
    assert list(changes) == ["turn:instructional_compound", "turn:decomposition", "turn:explain_prior"], claim.declining
    assert (turn.instructional_compound, turn.explain_prior) == (True, False)
    assert turn.decomposition is changes["turn:decomposition"]
    assert turn.decomposition.sub_queries[1].startswith("how do I "), turn.decomposition.sub_queries


# THE READINGS A CLAIM MAY ASK THROUGH ANOTHER OBJECT. The static reach follows the router's own methods, the
# functions of its module and the questions asked as readings, and no other object's, so a call made through a
# field of the router, of the conversation or of the turn (or through a local name bound to one) is counted as a
# write unless its (owner, method) pair stands here. The table is closed and measured: these are every such call the
# separated entries reach, and each is a reading by the syntax tree of its own class (no field and no item of the
# object is stored on any path of the method). The memory store has no row: a claim may ask whether the store is
# there, and nothing else of it.
READINGS_THROUGH_ANOTHER_OBJECT = frozenset({
    ("self._IS_IT_ON_RE", "match"), ("self._STATUS_CHECK_RE", "match"),     # the class's compiled patterns
    ("self._STATUS_IS_RE", "match"), ("self._STATUS_OF_RE", "match"),
    ("self._SYSMAP_OVERVIEW_RE", "search"),
    ("self._howto", "retrieve"),                                           # the how-to corpus: a search
    # Selects an action-free guide for an earlier package update. The same
    # executable lookup cache as retrieve is used. No offer is made or run.
    ("self._howto", "update_followup"),
    # Looks up the next action-free guide against the previous answer.
    ("self._howto", "setup_followup"),
    ("self._semantic", "_match_embeddings"), ("self._semantic", "_match_keywords"),
    ("self._semantic", "_normalize_input"),
    ("self._semantic", "set_aside_urgency_and_tone"),                       # the matcher: text in, a value out
    ("self._state_cache", "lookup_for_query"),                              # the state cache: a dictionary's get
    ("self", "_read_service_unit"),         # the service tool's reader, bound to the class: it asks the machine's
                                            # service manager with two read-only commands and stores nothing
    ("turn.user_input", "lower"),                                           # a string
    ("turn.original_input", "lower"),           # a string: the subject's entry reads the advice words in it
    ("turn.original_input", "strip"),           # compare the whole file follow-up or service name
    ("turn.pending_referent_gap", "choice"),    # select a block from an immutable draft without staging it
    ("self._COMPOUND_ACTION_RE", "search"), ("self._COMPOUND_MEMORY_RE", "search"),     # met inside a question
    ("self._COMPOUND_TEMPORAL_RE", "search"),                               # asked as a reading: three patterns,
    ("self._semantic", "_expand_fragment"), ("self._semantic", "base_form"),            # two more of the matcher's
    ("self._state_cache", "matches_state_keyword"),                         # and the state cache's table of words
    ("self._tools", "get_all_names"), ("self._tools", "get_tool"),          # the registry asked through a local
                                                                            # name: the keys and one tool by name
    ("self._ID_RECORD_RE", "match"), ("self._PASSWD_RECORD_RE", "match"),   # five more of the class's compiled
    ("self._UNIT_NOT_FOUND_RE", "match"),                                   # patterns, which two static methods
    ("self._UNIT_STATUS_FIELD_RE", "match"),                                # (the account's summary, a unit's
    ("self._UNIT_STATUS_HEADER_RE", "match"),                               # status sentence) name through the class
    ("self._REMOVES_A_PROGRAM_RE", "sub"),  # a compiled pattern: "delete NAME from my computer" read as a removal
    ("self._pkm_record", "installed"),      # pkm's record of one package: opened read-only and closed in the call
})

# THE GLASS CALLS A CLAIM MAY MAKE. Every call of the glass module is counted as a write but these. One row: the
# explain entry's reading takes the path note that the how-to search leaves where it has nothing to say
# (self._howto.retrieve, a row above; path_take_note hands the note over and removes it), so the pair leaves the
# decision path as it found it.
GLASS_READINGS = frozenset({"path_take_note"})

# WRITES THE REACH FINDS THAT THE HOLD CANNOT KEEP, closed both ways: two rows, one writer under one question,
# named below. A row here names a write an entry
# reaches while it claims that is not held for the walk (the entry, then the writer as the reach names it), and
# the cases that read this table fail until the write is repaired. The read-only gate's two records were such
# writes: the gate and the command selector now hand them to their asker, which inside the router writes them
# through the hold (_readonly_available, _command_asked). The selector's outer name
# (_natural_language_to_command), which writes them at once for a caller outside the router, is such a write for
# any entry that reaches it named through self, through the class (ConversationRouter.NAME, type(self).NAME,
# cls.NAME inside a classmethod, the name of a subclass written at the top of the router's module, or a name
# that an assignment of that one name alone binds at the top of that module to the class, to such a subclass or
# to another such name) or through a local name that an assignment of that one name alone binds to one of these.
# The reach follows these forms and no other: a name bound another way (an unpacking, an annotated or chained
# assignment, a with or for target, a comprehension's target, a walrus, a parameter's default) and a subclass
# written anywhere else are not followed.
#
# THE FOUR ROWS. The writer: _typed_storage, which makes the per-thread store of the turn's text as typed
# (self._turn_typed) where none stands; there the argument builder notes what it read of the typed text
# (_typed_arguments, and for a typed command its reader, _typed_command, which notes three), for the hand-over's
# check (_not_as_typed), which reads no note but its own act's
# (test_the_hand_overs_check_reads_only_a_note_its_own_act_wrote.py). The question under which it is written: whether
# the keyword stage carries the request (_keyword_stage_carries), which the readings of the capability entry, of the
# explain entry and of the two that read a request to remember (_carried_out) ask as a reading. The reason: the hold keeps what a question notes where it is a note of the
# turn (_TurnNote, kept on the conversation), and this store is the router's own, per thread, so the note is
# written while the entry claims and stays. Its fate: the typed notes become notes of the turn, which the hold
# keeps and the claim carries to the walk; not yet decided.
WRITES_THE_HOLD_CANNOT_KEEP: frozenset = frozenset({
    ("_claim_capability_question", "_typed_storage stores self._turn_typed"),
    ("_claim_explain", "_typed_storage stores self._turn_typed"),
    ("_claim_memory", "_typed_storage stores self._turn_typed"),
    ("_claim_remember", "_typed_storage stores self._turn_typed"),
})
_ROOTS = ("self", "conv", "turn")
_HOLDING = ("_trail_step", "_decision")         # the writers that hold while a question is asked as a reading


def _left_to_the_repair(entry: str) -> list[str]:
    return sorted(writer for claiming, writer in WRITES_THE_HOLD_CANNOT_KEEP if claiming == entry)


def _chain(node: ast.AST) -> "list[str] | None":
    """['self', '_conv', 'x'] for self._conv.x; None where the expression is not a plain chain of names."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    return [node.id, *reversed(parts)] if isinstance(node, ast.Name) else None


def _named_through_the_class(node: ast.AST, in_a_classmethod: bool,
                             classes: frozenset = frozenset({"ConversationRouter"})) -> "list[str] | None":
    """_chain, with the router's class read as the router: ConversationRouter.x, type(self).x and, inside a
    classmethod, cls.x are ['self', 'x'], so what is named through the class is what self names. `classes` holds
    the router's name and the names of its subclasses, each of them read as the router."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "type" \
            and not node.keywords and len(node.args) == 1 and _chain(node.args[0]) == ["self"]:
        return ["self", *reversed(parts)]
    if not isinstance(node, ast.Name):
        return None
    the_class = node.id in classes or (in_a_classmethod and node.id == "cls")
    return ["self" if the_class else node.id, *reversed(parts)]


def _is_the_store(node: ast.AST, named=_chain) -> bool:
    """self._memory read, or taken by getattr(self, "_memory", ...). `named` reads a chain of names: the reach
    hands in its own reading, under which the class and a bound local name stand for self."""
    if isinstance(node, ast.Attribute):
        return isinstance(node.ctx, ast.Load) and named(node) == ["self", "_memory"]
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "getattr" \
        and len(node.args) >= 2 and named(node.args[0]) == ["self"] \
        and isinstance(node.args[1], ast.Constant) and node.args[1].value == "_memory"


def _only_asked_whether_it_is_there(node: ast.AST, parent: dict) -> bool:
    """The store's one permitted use: compared with None, negated, or the condition of a branch."""
    up = parent[node]
    if isinstance(up, ast.Compare):
        others = [side for side in (up.left, *up.comparators) if side is not node]
        return all(isinstance(op, (ast.Is, ast.IsNot)) for op in up.ops) \
            and all(isinstance(side, ast.Constant) and side.value is None for side in others)
    while isinstance(up, ast.BoolOp):
        node, up = up, parent[up]
    if isinstance(up, ast.UnaryOp):
        return isinstance(up.op, ast.Not)
    return isinstance(up, (ast.If, ast.While, ast.IfExp, ast.Assert)) and up.test is node


def _writers_reached(entry: str, source: "str | None" = None, asked: "set | None" = None) -> list[str]:
    """By the syntax tree: every write the router's method `entry` can reach through its own methods (each
    self.NAME it calls or hands on by name, and the same named through the class: ConversationRouter.NAME,
    type(self).NAME, cls.NAME inside a classmethod, the name of a subclass written at the top of the module and a
    name that an assignment of that one name alone binds there to the class, to such a subclass or to another such
    name, and through a local name that such an assignment binds to self or to the class; a name that the body of
    such a subclass binds in the class (by a def, an async def, a class statement, an import, a target of any
    statement, a walrus or a capture of a match, at the top of the body or inside a compound statement), or that
    a class of the module it names before the router binds (that class's own bases with it), is counted as a write
    where it is followed; a property read is not followed), through the functions of the router's module (called
    or handed on by name; written NAME() in a writer's line) and through each question it hands to
    _asked_as_a_reading:

      a field of the router, of the conversation or of the turn stored or deleted, at any depth, and an item of
      such a field stored or deleted (a reading the later entries share reaches the turn through the walk, never
      from a claim);
      an augmented assignment to a local name that is bound to such a root or field (what the name holds may be
      changed in place);
      a call of the glass module, unless it is one of GLASS_READINGS;
      a call through another object: one made through a field of the router, the conversation or the turn, or of
      a field of the router that is not one of its methods, unless it is one of READINGS_THROUGH_ANOTHER_OBJECT
      (such a call is not followed, so it is refused unless it is a known reading); a local name that plain
      assignments of one name bind to a root or to such a field stands for it, in whatever order the bindings are met,
      and a name they bind to more than one of them is counted as a write itself (which of them it holds where it is
      used is not read; a binding of another form is not read);
      setattr or delattr on the router, the conversation or the turn, and their dictionary of fields;
      the memory store under any use but a test of its presence: called, read, bound to a name or handed on.

    Inside a question asked as a reading the three kinds the hold keeps are not counted: a step written through
    _trail_step, a record written through _decision, and a note of the turn stored (a _TurnNote of the class, or
    an item of the conversation's turn, which is a copy while the question is asked). Every other write inside a
    question is counted.

    A line written to the program's log is not counted: the explicit-search entry's reading of its target
    (the decomposer's analysis_and_record) logs one line where a compound is split. A call into another module
    but glass is neither followed nor counted, and neither is a call made through a parameter that the caller
    bound to a field.

    `source` stands in for the module's own text where a case constructs one, and `asked` collects the readings of
    the two tables that the reach met (a glass reading as ("glass", NAME))."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(router_mod) if source is None else source))
    router = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "ConversationRouter")
    routers = {"ConversationRouter"}            # the router and, at the module's top, its subclasses by their bases
    for n in tree.body:                         # and each name an assignment of that one name binds to one of them
        if isinstance(n, ast.ClassDef) and any(isinstance(b, ast.Name) and b.id in routers for b in n.bases):
            routers.add(n.name)
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) \
                and isinstance(n.value, ast.Name) and n.value.id in routers:
            routers.add(n.targets[0].id)
    tops = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}

    def answered(n: ast.ClassDef) -> set:
        """Every name the body of a class binds in the class, at its top or inside a compound statement (an if, a
        try, a with, a loop, a match): by a def, an async def, a class statement, an import, a target of any
        statement, a walrus or a capture of a match; and those of each class of the module that it names before
        the router. Not such a name: what a nested def, class, lambda or comprehension binds for itself (of the
        first three, what they evaluate in the class is read: a decorator, a default, a base), a name the body
        declares global, the name of an exception handler and an annotation with no value. A name the body binds
        and deletes again is counted all the same."""
        names, outside, met = set(), set(), list(n.body)
        while met:
            f = met.pop()
            if isinstance(f, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)) \
                    or (isinstance(f, ast.AnnAssign) and f.value is None):
                continue
            if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(f.name)
            elif isinstance(f, ast.alias):
                names.add((f.asname or f.name).partition(".")[0])
            elif isinstance(f, ast.Name) and isinstance(f.ctx, ast.Store):
                names.add(f.id)
            elif isinstance(f, (ast.MatchAs, ast.MatchStar)):
                names.add(f.name)
            elif isinstance(f, ast.MatchMapping):
                names.add(f.rest)
            elif isinstance(f, ast.Global):
                outside.update(f.names)
            own = f.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) else \
                [f.body] if isinstance(f, ast.Lambda) else []
            met.extend(child for child in ast.iter_child_nodes(f) if all(child is not held for held in own))
        names -= outside | {None}
        for b in n.bases:
            if isinstance(b, ast.Name) and b.id in routers:
                break
            if isinstance(b, ast.Name) and b.id in tops:
                names |= answered(tops[b.id])
        return names

    again = {name: n.name for n in tree.body if isinstance(n, ast.ClassDef) and n.name in routers
             and n is not router for name in sorted(answered(n))}
    functions = {f.name: f for f in tree.body if isinstance(f, ast.FunctionDef)}
    notes = {target.id for n in router.body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call)
             and isinstance(n.value.func, ast.Name) and n.value.func.id == "_TurnNote"
             for target in n.targets if isinstance(target, ast.Name)}

    def marked(f: ast.FunctionDef, *names: str) -> bool:
        return any((d.attr if isinstance(d, ast.Attribute) else getattr(d, "id", None)) in names
                   for d in f.decorator_list)

    defined = [f for f in router.body if isinstance(f, ast.FunctionDef)]
    methods = {f.name: f for f in defined if not marked(f, "setter", "deleter")}
    properties = {f.name for f in defined if marked(f, "property", "cached_property")}
    start = (entry, True, False)                # (name, a method of the router, inside a question)
    reached, queue, writers = {start}, [start], set()

    def follow(name: str, method: bool, inside: bool) -> None:
        if (name, method, inside) not in reached:
            reached.add((name, method, inside))
            queue.append((name, method, inside))

    while queue:
        name, method, inside = queue.pop()
        walked = methods[name] if method else functions[name]
        here = name if method else f"{name}()"
        in_a_classmethod = marked(walked, "classmethod")

        def chain(node: ast.AST, within: bool = in_a_classmethod) -> "list[str] | None":
            return _named_through_the_class(node, within, frozenset(routers))

        if method and name in again:            # a subclass may answer this name with a method not read here
            writers.add(f"{here} is defined again by {again[name]}")
        parent = {child: node for node in ast.walk(walked) for child in ast.iter_child_nodes(node)}
        bound, met = {}, {}                     # a local name bound to a root or a field: me = self, tools = me._tools
        assigned = [node for node in ast.walk(walked) if isinstance(node, ast.Assign) and len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name) and node.targets[0].id not in _ROOTS]

        def whole(node: ast.AST) -> "list[str] | None":
            held = chain(node)
            return bound[held[0]] + held[1:] if held and held[0] in bound else held

        for _ in assigned:                      # again while a pass binds: a name bound to a field of a bound name
            before = dict(bound)
            for node in assigned:
                held, value = whole(node.value), node.value
                if held and held[0] in _ROOTS and not (held[0] == "self" and len(held) > 1 and held[1] in methods):
                    bound[node.targets[0].id] = held
                elif isinstance(value, ast.Call) and isinstance(value.func, ast.Name) \
                        and value.func.id == "getattr" and len(value.args) >= 2 \
                        and whole(value.args[0]) == ["self"] and isinstance(value.args[1], ast.Constant):
                    bound[node.targets[0].id] = ["self", value.args[1].value]
                else:
                    continue
                met.setdefault(node.targets[0].id, set()).add(".".join(map(str, bound[node.targets[0].id])))
            if bound == before:
                break
        for local, chains in sorted(met.items()):           # which of them the name holds where it is used
            if len(chains) > 1:                             # is not read: the name is counted as a write
                writers.add(f"{here} binds {local} to more than one of {', '.join(sorted(chains))}")

        def a_copy(held: "list[str] | None") -> bool:       # the turn's notes while a question is asked
            return inside and held is not None \
                and (held[:3] == ["self", "_conv", "turn"] or held[:2] == ["conv", "turn"])

        for node in ast.walk(walked):
            if isinstance(node, ast.Attribute) and isinstance(node.ctx, (ast.Store, ast.Del)) \
                    and (whole(node.value) or [None])[0] in _ROOTS:
                held = whole(node.value)
                if not (inside and held == ["self"] and node.attr in notes) and not a_copy(held):
                    writers.add(f"{here} stores {'.'.join(held)}.{node.attr}")
            if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load) and node.attr in methods \
                    and node.attr not in properties and whole(node.value) == ["self"] and not (
                        isinstance(parent[node], ast.Call) and parent[node].func is node):
                held_for = parent[node]         # a method named and not called: followed; the question, as one
                if isinstance(held_for, ast.Call) and whole(held_for.func) == ["self", "_asked_as_a_reading"]:
                    follow(node.attr, True, True)
                elif not (inside and node.attr in _HOLDING):
                    follow(node.attr, True, inside)
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in functions:
                follow(node.id, False, inside)
            if isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name) and node.target.id in bound:
                writers.add(f"{here} stores {'.'.join(map(str, bound[node.target.id]))}")
            if isinstance(node, ast.Subscript) and isinstance(node.ctx, (ast.Store, ast.Del)):
                held = whole(node.value)
                if held and held[0] in _ROOTS and len(held) > 1 and not a_copy(held):
                    writers.add(f"{here} stores an item of {'.'.join(held)}")
            if isinstance(node, ast.Attribute) and node.attr == "__dict__" and whole(node.value) \
                    and whole(node.value)[0] in _ROOTS:
                writers.add(f"{here} reaches the fields of {ast.unparse(node.value)}")
            if _is_the_store(node, whole) and not _only_asked_whether_it_is_there(node, parent):
                up = parent[node]
                called = isinstance(up, ast.Attribute) and isinstance(parent[up], ast.Call) and parent[up].func is up
                writers.add(f"{here} calls self._memory.{up.attr}" if called else f"{here} hands the store on")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                    and node.func.id in ("setattr", "delattr", "vars") and node.args \
                    and whole(node.args[0]) and whole(node.args[0])[0] in _ROOTS:
                writers.add(f"{here} calls {node.func.id} on {ast.unparse(node.args[0])}")
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            held, called = whole(node.func.value), node.func.attr
            if held is None:
                continue
            owner = ".".join(held)
            if owner == "glass":
                if called not in GLASS_READINGS:
                    writers.add(f"{here} calls glass.{called}")
                elif asked is not None:
                    asked.add(("glass", called))
            elif owner == "self" and called in methods:
                if called != "_asked_as_a_reading" and not (inside and called in _HOLDING):
                    follow(called, True, inside)
            elif held[0] in _ROOTS and not a_copy(held):
                if (owner, called) in READINGS_THROUGH_ANOTHER_OBJECT:
                    if asked is not None:
                        asked.add((owner, called))
                else:
                    writers.add(f"{here} calls {owner}.{called}")
    return sorted(writers)


def test_the_explain_entry_reaches_no_writer_but_through_a_question_asked_as_a_reading():
    _the_explain_entry_is_separated()
    assert _writers_reached("_claim_explain") == _left_to_the_repair("_claim_explain")
    assert _writers_reached("_keyword_stage_carries") != []         # the reach finds the question's own writers


def test_the_explain_entry_stands_where_its_step_stood_and_the_old_step_is_gone():
    _the_explain_entry_is_separated()
    steps = router_mod.LADDER_STEPS
    at = steps.index("_claim_explain")
    assert steps[at - 1:at + 2] == ("_claim_explicit_web_search", "_claim_explain", "_claim_ip")
    assert not hasattr(ConversationRouter, "_ladder_explain")
    assert [router_mod.LADDER_ACTS.count(kind) for kind in EXPLAIN_ACTS] == [1, 1, 1]


def test_a_trail_step_held_for_the_walk_reaches_the_trails_writer_once_and_only_from_the_walk(h, monkeypatch):
    """The trail's writer (_trail_note) is the place a reader of the trail wraps: a step held while a question is
    asked as a reading stays above the writer, so the writer is called once for it, by the walk, where the entry
    stands, and never for a step that is only held."""
    _the_explain_entry_is_separated()
    router = h.router
    calls, reached = [], []
    real_trail, real_next = router._trail_note, router._claim_ip

    def trail(stage, what, **why):
        calls.append(((stage, what), router._held_records is None))
        return real_trail(stage, what, **why)

    def next_entry(turn):
        reached.append(len(calls))
        return real_next(turn)

    _said_before(h)
    monkeypatch.setattr(router, "_trail_note", trail)
    monkeypatch.setattr(router, "_claim_ip", next_entry)
    router.route(ASKED_OF_ANOTHER_PLACE, decide_only=True)
    assert [step for step, _written in calls[:reached[0]]].count(REJECTED[1]) == 1, calls
    assert all(written for _step, written in calls), calls


def test_no_question_asked_as_a_reading_reaches_the_trails_writer_but_through_the_step_that_holds():
    """By the syntax tree: of the methods a question handed to _asked_as_a_reading can reach through the router's
    own methods (called or handed on; a call through another object is not followed), only the step that holds
    (_trail_step) calls the trail's writer. The class holds other callers of the writer, or this reading saw none."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(ConversationRouter)))
    methods = {f.name: f for f in tree.body[0].body if isinstance(f, ast.FunctionDef)}

    def own(node):
        return isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self"

    def named(name):
        return {node.attr for node in ast.walk(methods[name]) if own(node) and node.attr in methods}

    def calls_the_writer(name):
        return any(isinstance(node, ast.Call) and own(node.func) and node.func.attr == "_trail_note"
                   for node in ast.walk(methods[name]))

    questions = sorted({ast.unparse(node.args[0]) for name in methods for node in ast.walk(methods[name])
                        if isinstance(node, ast.Call) and own(node.func) and node.func.attr == "_asked_as_a_reading"})
    assert "self._keyword_stage_carries" in questions, questions
    holding = 0
    for question in questions:
        asked = question.removeprefix("self.")
        assert asked in methods, f"a question asked as a reading is not a method of the router: {question}"
        reached, queue = {asked}, [asked]
        while queue:
            for name in named(queue.pop()) - reached:
                reached.add(name)
                queue.append(name)
        writing = [name for name in sorted(reached) if calls_the_writer(name)]
        assert writing in ([], ["_trail_step"]), question          # a question may owe the trail nothing
        holding += writing == ["_trail_step"]
    assert holding and "self._compound_has_fastpath_clause" in questions, (holding, questions)
    assert len([name for name in methods if calls_the_writer(name)]) > 3


A_SPLIT_REQUEST_ABOUT_THE_ASSISTANT = "what do you do and what kernel is this running?"


@pytest.mark.parametrize("text, prior", [
    (A_HOW_TO, True), (AN_UNCOVERED_HOW_TO, True), (WHAT_THE_ASSISTANT_DOES, False), (WHAT_THE_ASSISTANT_IS, False),
    (A_SPLIT_REQUEST_ABOUT_THE_ASSISTANT, False),
], ids=["the how-to answer", "the model on an uncovered instruction", "the model on what the assistant does",
        "the template", "a split request that asks about the assistant"])
def test_each_act_of_the_explain_entry_sets_the_entrys_shared_readings_on_the_turn_before_it_writes(
        h, monkeypatch, text, prior):
    """The entries below the explain entry read what it read of the turn (the decomposed entry reads both), and a
    walk that goes on past an answer reads them too. The claim sets nothing; the readings ride as the last input of
    its act, and the act sets them on the turn before its first write, as the walk's commit does for an entry that
    does not claim."""
    _the_explain_entry_is_separated()
    router = h.router
    seen = []
    real_act = router._act

    def act(turn, claim):
        if claim.stage != EXPLAIN:
            return real_act(turn, claim)

        def held():
            return tuple(getattr(turn, name, "unset") for name in ("instructional_compound", "explain_prior"))

        before, split, at_each_write = held(), turn.decomposition, []
        for name in ("_set_notes", "_explain_performed", "_stage", "_won"):
            def spy(*args, _real=getattr(router, name), **fields):
                at_each_write.append(held())
                return _real(*args, **fields)
            monkeypatch.setattr(router, name, spy)
        result = real_act(turn, claim)
        seen.append((claim, before, at_each_write, held(), turn.decomposition is split))
        return result

    _said_before(h)
    monkeypatch.setattr(router, "_act", act)
    router.route(text, decide_only=True)
    (claim, before, at_each_write, after, the_split_stands), = seen
    assert claim.act[0] in EXPLAIN_ACTS and before == ("unset", "unset"), (claim.act, before)
    assert claim.act[-1] == (("instructional_compound", False), ("explain_prior", prior)), claim.act
    assert at_each_write and set(at_each_write) == {(False, prior)}, at_each_write
    assert after == (False, prior) and the_split_stands


# ----------------------------------------------------------------------------- the capability entry's keyword question

CAPABILITY = "capability_question"
A_FRAMED_REQUEST_THE_KEYWORD_STAGE_CARRIES = "can you take a screenshot?"
A_QUESTION_ABOUT_A_UNIT_NOBODY_KNOWS = "can you restart the bluetooth service?"
UNIT_NOT_KNOWN = "service_unit_not_known"
CAPABILITY_ANSWERED = ("emit", ("decision", "capability_question"))


@pytest.mark.parametrize("entry", _separated())
def test_no_separated_entry_reaches_a_writer_but_through_a_question_asked_as_a_reading(entry):
    assert _writers_reached(entry) == _left_to_the_repair(entry)


def test_what_the_capability_entrys_keyword_question_owes_is_written_by_the_walk_and_its_notes_set_by_the_act(
        h, monkeypatch):
    written, claims, after = [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_capability_question", written, claims, after)
    # Constructed: the keyword stage tells of a service this machine lacks; here it does not, and the entry answers.
    monkeypatch.setattr(h.router, "_no_such_service_told", lambda: None)
    result = h.router.route(A_QUESTION_ABOUT_A_UNIT_NOBODY_KNOWS, decide_only=True)
    (claim, again, nothing_written, stood), = claims
    assert nothing_written and after == [], "the entry wrote while it claimed, or the walk went on"
    assert (claim.outcome, claim.answerer, claim.act[0], claim.act[2]) == ("firm", "code", "capability_answer", "tool")
    assert _timeless(again) == _timeless(claim)
    assert [n[:2] for n in claim.notes] == [REJECTED, DECLINED_ELSEWHERE], claim.notes
    assert dict(claim.act[-1])["_last_dispatch_decline_reason"] == UNIT_NOT_KNOWN, claim.act
    own = [w[:2] for w in written[stood:] if w[:2] != LADDER_ENTRY]
    assert own[:3] == [REJECTED, DECLINED_ELSEWHERE, CAPABILITY_ANSWERED], own   # the walk's notes, then the act's answer
    assert (result.source, result.handled) == (CAPABILITY, True) and h.calls == [], result
    assert h.router._last_dispatch_decline_reason == UNIT_NOT_KNOWN and h.router._held_records is None


def test_a_framed_request_the_keyword_stage_carries_is_left_by_the_capability_entry_and_the_walk_sets_its_note(
        h, monkeypatch):
    written, claims, after = [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_capability_question", written, claims, after)
    h.router.route(A_FRAMED_REQUEST_THE_KEYWORD_STAGE_CARRIES, decide_only=True)
    claim, again, nothing_written, stood = claims[0]
    reached, notes, _turn = after[0]
    assert nothing_written, "the entry wrote while it claimed"
    assert (claim.outcome, claim.why[0], claim.notes, claim.act) == ("none", "declined", (), None), claim
    assert _timeless(again) == _timeless(claim)
    assert claim.declining == (("note:_referent_gap", ""), ("note:_install_not_held", None)), claim.declining
    own = [w[:2] for w in written[stood:reached] if w[:2] != LADDER_ENTRY]
    assert own == [("path_stage", (CAPABILITY, "declined"))], own
    assert notes["_referent_gap"] == "" and "_held_records" not in notes, notes


def test_the_tool_capability_reading_writes_nothing_and_the_kept_helper_writes_what_the_reading_owed(h, monkeypatch):
    router = h.router
    written, claims, after = [], [], []
    before = _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_capability_question", written, claims, after)
    asked: list = []
    # Constructed: the keyword stage tells of a service this machine lacks; here it does not, and the entry answers.
    monkeypatch.setattr(h.router, "_no_such_service_told", lambda: None)
    reading = router._tool_capability_reading(A_QUESTION_ABOUT_A_UNIT_NOBODY_KNOWS, asked)
    (records, notes), = asked
    assert reading[0] == "answers" and [r[:2] for r in records] == [REJECTED, DECLINED_ELSEWHERE], (reading, records)
    assert dict(notes)["_last_dispatch_decline_reason"] == UNIT_NOT_KNOWN, notes
    assert _digest(router) == before and written == []
    result = router._try_tool_capability_question(A_QUESTION_ABOUT_A_UNIT_NOBODY_KNOWS, 0.0)
    assert [w[:2] for w in written[:3]] == [REJECTED, DECLINED_ELSEWHERE, CAPABILITY_ANSWERED], written
    assert result.handled and result.text == reading[1], result
    assert router._last_dispatch_decline_reason == UNIT_NOT_KNOWN and router._held_records is None


def test_a_claim_settled_by_the_act_that_does_not_win_has_its_changes_made_by_that_act(h, monkeypatch):
    """Constructed: the web reading is made to leave its question open once, so the act asks the entry again and
    the claim it gets does not win. What that claim's keyword question set is set before the ladder goes on."""
    router = h.router
    written, claims, after = [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_capability_question", written, claims, after)
    real_web = router._web_capability_reading
    monkeypatch.setattr(router, "_web_capability_reading",
                        lambda text, says=None: ("unsettled", text) if says is None else real_web(text, says))
    monkeypatch.setattr(router, "_embedding_says_web_search", lambda what: False)
    router.route(A_FRAMED_REQUEST_THE_KEYWORD_STAGE_CARRIES, decide_only=True)
    claim, _again, nothing_written, stood = claims[0]
    reached, notes, _turn = after[0]
    assert nothing_written and (claim.outcome, claim.act[3][0], claim.act[4]) == ("conditional", "unsettled", ()), claim
    own = [w[:2] for w in written[stood:reached] if w[:2] != LADDER_ENTRY]
    assert own == [("path_stage", (CAPABILITY, "declined"))], own
    assert notes["_referent_gap"] == "", notes


# -------------------------------------------------- the static reach counts a write made through another object

def _reach_of(*lines: str, helper: tuple = (), function: tuple = (), more: str = "") -> list[str]:
    """The reach from a constructed entry whose body is `lines`, in a module whose router also holds `_helper`, one
    note of the turn, the two writers that hold and the method that asks a question as a reading, and whose own
    function `_aside` has the body `function`; `more` is further text of the class."""
    body = "".join(f"        {line}\n" for line in lines)
    aside = "".join(f"        {line}\n" for line in helper) or "        return None\n"
    apart = "".join(f"    {line}\n" for line in function) or "    return None\n"
    return _writers_reached("_claim_constructed", (
        "class ConversationRouter:\n"
        "    _referent_gap = _TurnNote(default='')\n"
        "    def _claim_constructed(self, turn):\n" + body
        + "    def _helper(self, turn):\n" + aside
        + "    def _trail_step(self, stage, outcome):\n        self._route_trail = [(stage, outcome)]\n"
        + "    def _decision(self, event, detail):\n        glass.emit('decision', event, detail=detail)\n"
        + "    def _asked_as_a_reading(self, ask, *args):\n        return ask(*args)\n"
        + more
        + "def _aside(registry):\n" + apart))


@pytest.mark.parametrize("lines, writer", [
    (("if turn.user_input == 'never':", "    self._memory.start_session()"), "calls self._memory.start_session"),
    (("if self._memory is not None and turn.decide_only:", "    self._memory.record_turn('said')"),
     "calls self._memory.record_turn"),
    (("store = self._memory", "return store"), "hands the store on"),
    (("store = getattr(self, '_memory', None)", "return store"), "hands the store on"),
    (("return len(self._memory.facts)",), "hands the store on"),
    (("return self._semantic._match_keywords(self._memory)",), "hands the store on"),
    (("return self._memory or turn",), "hands the store on"),
    (("turn.route_compound_whole = True",), "stores turn.route_compound_whole"),
    (("self._offers[turn.user_input] = 1",), "stores an item of self._offers"),
    (("del conv.said[0]",), "stores an item of conv.said"),
    (("turn.clauses[0] += 'x'",), "stores an item of turn.clauses"),
    (("self._state_cache.invalidate()",), "calls self._state_cache.invalidate"),
    (("conv.said.append(turn.user_input)",), "calls conv.said.append"),
    (("self._conv.clear()",), "calls self._conv.clear"),
    (("turn.span.set_attribute('claimed', True)",), "calls turn.span.set_attribute"),
    (("return turn.user_input.strip()",), "calls turn.user_input.strip"),
    (("self._callback(turn)",), "calls self._callback"),
    (("setattr(self, 'claimed', True)",), "calls setattr on self"),
    (("return vars(conv)",), "calls vars on conv"),
    (("return self.__dict__",), "reaches the fields of self"),
])
def test_the_reach_counts_each_write_a_claim_could_make_through_another_object(lines, writer):
    assert _reach_of(*lines) == [f"_claim_constructed {writer}"]


@pytest.mark.parametrize("lines", [
    ("if not self._memory:", "    return None"),
    ("if turn.decide_only and self._memory:", "    return 1"),
    ("if self._memory is None or getattr(self, '_memory', None) is not None:", "    return 1"),
    ("if getattr(self, '_memory', None):", "    return 1"),
    ("return 1 if self._memory else 2",),
    ("return self._semantic._normalize_input(turn.user_input.lower())",),
    ("found = self._state_cache.lookup_for_query(turn.user_input)", "return found.strip()"),
])
def test_the_reach_passes_a_test_of_the_stores_presence_and_the_known_readings(lines):
    assert _reach_of(*lines) == []


def test_the_reach_follows_the_routers_own_methods_to_a_write_through_another_object():
    assert _reach_of("return self._helper(turn)", helper=("self._memory.store('a', 'b')",)) \
        == ["_helper calls self._memory.store"]
    assert _reach_of("return sorted(turn.clauses, key=self._helper)", helper=("self._memory.store('a', 'b')",)) \
        == ["_helper calls self._memory.store"]                               # handed on by name, never called here
    assert _reach_of("return self._helper(turn)", helper=("conv.offer.expires = 0",)) \
        == ["_helper stores conv.offer.expires"]                              # a field of a field


def test_the_reach_finds_the_store_written_by_the_methods_of_the_router_that_write_it():
    """The positive control on the class itself: the turn's record and the memory entry's performing write the
    store, and the reach from each finds the write."""
    assert "_record calls self._memory.record_turn" in _writers_reached("_record")
    assert "_record calls self._memory.start_session" in _writers_reached("_record")
    performed = _writers_reached("_memory_performed")
    assert {"_memory_performed calls self._memory.store",
            "_memory_performed calls self._memory.extract_and_store"} <= set(performed), performed


@pytest.mark.parametrize("lines, writer", [
    (("glass.path_note('claimed', turn.user_input)",), "calls glass.path_note"),    # any glass call but a reading
    (("with glass.calling('a tool'):", "    return None"), "calls glass.calling"),
    (("tools = self._tools", "return tools.register(turn)"), "calls self._tools.register"),
    (("tools = getattr(self, '_tools', None)", "return tools.register(turn)"), "calls self._tools.register"),
    (("split = turn.decomposition", "split.clauses = ()"), "stores turn.decomposition.clauses"),
])
def test_the_reach_counts_a_glass_call_and_a_write_through_a_local_name_bound_to_a_field(lines, writer):
    assert _reach_of(*lines) == [f"_claim_constructed {writer}"]


def test_the_reach_passes_the_glass_reading_and_the_registrys_readings_through_a_local_name():
    assert _reach_of("return glass.path_take_note('how-to')") == []
    assert _reach_of("tools = self._tools", "return [tools.get_tool(name) for name in tools.get_all_names()]") == []


def test_the_reach_follows_the_functions_of_the_routers_module():
    assert _reach_of("return _aside(self)", function=("glass.emit('decision', 'gate')",)) \
        == ["_aside() calls glass.emit"]
    assert _reach_of("return sorted(turn.clauses, key=_aside)", function=("glass.path_note('a', 'b')",)) \
        == ["_aside() calls glass.path_note"]                                 # handed on by name, never called here
    assert _reach_of("return self._helper(turn)", helper=("return _aside(turn)",),
                     function=("glass.emit('decision', 'gate')",)) == ["_aside() calls glass.emit"]


THE_THREE_HELD = ("self._trail_step('keyword', 'declined')", "self._decision('declined', {})",
                  "self._referent_gap = 'it'", "self._conv.turn['_last_dispatch_decline_reason'] = 'unit'")


def test_the_reach_follows_a_question_asked_as_a_reading_and_counts_every_write_there_but_the_three_held():
    asked = "return self._asked_as_a_reading(self._helper, turn)"
    assert _reach_of(asked, helper=THE_THREE_HELD) == []
    assert _reach_of("return self._helper(turn)", helper=THE_THREE_HELD) == [     # the same, not asked: all written
        "_decision calls glass.emit", "_helper stores an item of self._conv.turn", "_helper stores self._referent_gap",
        "_trail_step stores self._route_trail"]
    for line, writer in [("glass.emit('decision', 'gate')", "_helper calls glass.emit"),
                         ("self._memory.store('a', 'b')", "_helper calls self._memory.store"),
                         ("self._offered = turn", "_helper stores self._offered"),
                         ("self._state_cache.invalidate()", "_helper calls self._state_cache.invalidate"),
                         ("return _aside(turn)", "_aside() calls glass.emit")]:
        assert _reach_of(asked, helper=(*THE_THREE_HELD, line), function=("glass.emit('decision', 'gate')",)) \
            == [writer], line


def test_three_forms_of_a_write_the_reach_does_not_see():
    """What the reach's empty answer does NOT say. Each of these holds a write and the reach reads it as nothing:
    the cases that route a turn and the paired runs over the request rows are what see such a write."""
    # a call into another module but glass is neither followed nor counted
    assert _reach_of("return safety.record(turn.user_input)") == []
    # a field handed to a method or a function and called there through the parameter
    assert _reach_of("return _aside(self._tools)", function=("registry.register('a tool')",)) == []
    # a property's getter is not followed
    assert _reach_of("return self._kept", more=(
        "    @property\n    def _kept(self):\n        return self._memory.store('a', 'b')\n")) == []


@pytest.mark.parametrize("lines, more, writer", [
    (("return ConversationRouter._helper(self, turn)",), "", "_helper calls self._memory.store"),
    (("return type(self)._helper(self, turn)",), "", "_helper calls self._memory.store"),
    (("return sorted(turn.clauses, key=ConversationRouter._helper)",), "", "_helper calls self._memory.store"),
    (("return self._through(turn)",),
     "    @classmethod\n    def _through(cls, turn):\n        return cls._helper(cls, turn)\n",
     "_helper calls self._memory.store"),
    (("return ConversationRouter._callback(turn)",), "", "_claim_constructed calls self._callback"),
    (("ConversationRouter._offered = turn",), "", "_claim_constructed stores self._offered"),
    (("return type(self)._state_cache.invalidate()",), "", "_claim_constructed calls self._state_cache.invalidate"),
])
def test_the_reach_follows_a_name_through_the_class_as_it_follows_self(lines, more, writer):
    """The router named through its class is the router: a method called or handed on as ConversationRouter.NAME,
    as type(self).NAME, or as cls.NAME inside a classmethod is followed to the write behind it, and a call or a
    store through a field named that way is counted as it is through self."""
    assert _reach_of(*lines, helper=("self._memory.store('a', 'b')",), more=more) == [writer]


def test_the_reach_passes_a_known_reading_named_through_the_class():
    assert _reach_of("return ConversationRouter._STATUS_IS_RE.match(turn.user_input)") == []
    assert _reach_of("return self._through(turn)", more=(
        "    @classmethod\n    def _through(cls, turn):\n        return cls._STATUS_IS_RE.match(turn.user_input)\n")) == []
    # outside a classmethod cls is a name like any other, and a local bound to a field stands for the field
    assert _reach_of("cls = turn.span", "return cls.set_attribute('claimed', True)") == [
        "_claim_constructed calls turn.span.set_attribute"]


_NARROWED = "class _Narrowed(ConversationRouter):\n    pass\n"


@pytest.mark.parametrize("lines, more, writer", [
    (("me = self", "return me._helper(turn)"), "", "_helper calls self._memory.store"),
    (("kind = ConversationRouter", "return kind._helper(self, turn)"), "", "_helper calls self._memory.store"),
    (("kind = type(self)", "return kind._helper(self, turn)"), "", "_helper calls self._memory.store"),
    (("return self._through(turn)",),
     "    @classmethod\n    def _through(cls, turn):\n        kind = cls\n        return kind._helper(kind, turn)\n",
     "_helper calls self._memory.store"),
    (("return _Narrowed._helper(self, turn)",), _NARROWED, "_helper calls self._memory.store"),
    (("return _Narrower._helper(self, turn)",), _NARROWED + "class _Narrower(_Narrowed):\n    pass\n",
     "_helper calls self._memory.store"),
    (("me = self", "return sorted(turn.clauses, key=me._helper)"), "", "_helper calls self._memory.store"),
    (("me = self", "me._offered = turn"), "", "_claim_constructed stores self._offered"),
    (("said = turn", "said.route_compound_whole = True"), "", "_claim_constructed stores turn.route_compound_whole"),
    (("spoken = conv", "spoken.turn = None"), "", "_claim_constructed stores conv.turn"),
    (("me = self", "store = me._memory", "return store"), "", "_claim_constructed hands the store on"),
    (("me = self", "store = getattr(me, '_memory', None)", "return store"), "",
     "_claim_constructed hands the store on"),
    (("me = self", "tools = getattr(me, '_tools', None)", "return tools.register('a tool')"), "",
     "_claim_constructed calls self._tools.register"),
    (("if turn.decide_only:", "    me = self", "tools = me._tools", "return tools.register('a tool')"), "",
     "_claim_constructed calls self._tools.register"),
])
def test_the_reach_follows_a_local_name_bound_to_a_root_and_the_name_of_a_subclass(lines, more, writer):
    """A local name that a plain assignment binds to self, to the class in any of its forms, to the turn or to the
    conversation stands for what it is bound to, in whatever order the bindings are met, and a subclass of the
    router written at the top of its module is read as the router: a method called or handed on that way is
    followed to the write behind it, and a store, a call through a field and the memory store are counted as they
    are through self."""
    assert _reach_of(*lines, helper=("self._memory.store('a', 'b')",), more=more) == [writer]


def test_the_reach_reads_a_question_handed_on_through_a_bound_name_as_a_question():
    """The question is followed as one: what the hold keeps is not counted there and every other write is."""
    held_and_counted = ("self._trail_step('a', 'b')", "self._memory.store('a', 'b')")
    assert _reach_of("me = self", "return me._asked_as_a_reading(me._helper, turn)", helper=held_and_counted) == [
        "_helper calls self._memory.store"]


def test_the_reach_counts_a_method_that_a_subclass_of_the_router_defines_again():
    """Read as the router, a subclass could answer a followed name with a method of its own that the reach does
    not read: such a name is counted as a write wherever it is followed."""
    again = "class _Narrowed(ConversationRouter):\n    def _helper(self, turn):\n        return None\n"
    assert _reach_of("return self._helper(turn)", more=again) == ["_helper is defined again by _Narrowed"]
    assert _reach_of("return turn.user_input", more=again) == []


@pytest.mark.parametrize("lines, writers", [
    # the binding met last is the registry's, and the call through the other field read as its known reading
    (("if turn.decide_only:", "    tools = self._state_cache", "else:", "    tools = self._tools",
      "return tools.get_all_names()"),
     ["_claim_constructed binds tools to more than one of self._state_cache, self._tools"]),
    (("if turn.decide_only:", "    tools = self._tools", "else:", "    tools = self._state_cache",
      "return tools.get_all_names()"),
     ["_claim_constructed binds tools to more than one of self._state_cache, self._tools",
      "_claim_constructed calls self._state_cache.get_all_names"]),
    (("tools = getattr(self, '_state_cache', None)", "tools = self._tools", "return tools.get_all_names()"),
     ["_claim_constructed binds tools to more than one of self._state_cache, self._tools"]),
    (("where = turn.span", "where = where.parent", "return where"),
     ["_claim_constructed binds where to more than one of turn.span, turn.span.parent"]),
    (("who = self", "if turn.decide_only:", "    who = turn", "who.route_compound_whole = True"),
     ["_claim_constructed binds who to more than one of self, turn",
      "_claim_constructed stores turn.route_compound_whole"]),
])
def test_the_reach_counts_a_local_name_bound_to_more_than_one_chain(lines, writers):
    """A local name that plain assignments bind to two different chains is read by the binding met last, so a
    call through the other field would be read as a call through that one, and as nothing where that one is a
    known reading: such a name is counted as a write itself, whichever binding is met last."""
    assert _reach_of(*lines) == writers


def test_the_reach_reads_a_local_name_bound_again_to_one_chain_as_that_chain():
    """Bound twice to the chain it holds, by an assignment or by getattr, a name is one name of one chain; a name
    that no assignment binds to a chain is no name of the reach's."""
    in_two_branches = ("if turn.decide_only:", "    me = self", "else:", "    me = self", "return me._helper(turn)")
    assert _reach_of(*in_two_branches, helper=("self._memory.store('a', 'b')",)) == [
        "_helper calls self._memory.store"]
    assert _reach_of("tools = getattr(self, '_tools', None)", "tools = self._tools",
                     "return tools.register('a tool')") == ["_claim_constructed calls self._tools.register"]
    assert _reach_of("said = str(turn.user_input)", "said = said or 'nothing'", "return said") == []


@pytest.mark.parametrize("lines, more", [
    (("return _Alias._helper(self, turn)",), "_Alias = ConversationRouter\n"),
    (("return _Narrowed._helper(self, turn)",), "_Alias = ConversationRouter\nclass _Narrowed(_Alias):\n    pass\n"),
    (("return _Alias._helper(self, turn)",), "class _Narrowed(ConversationRouter):\n    pass\n_Alias = _Narrowed\n"),
    (("return _Other._helper(self, turn)",), "_Alias = ConversationRouter\n_Other = _Alias\n"),
])
def test_the_reach_reads_a_name_the_module_binds_to_the_class_as_the_router(lines, more):
    """A name that an assignment of that one name alone binds at the top of the router's module to the class, to
    a subclass written there or to another such name stands for the router, and so does a subclass that names it
    as its base: a method called through any of them is followed to the write behind it."""
    assert _reach_of(*lines, helper=("self._memory.store('a', 'b')",), more=more) == [
        "_helper calls self._memory.store"]


@pytest.mark.parametrize("more", [
    "class _Narrowed(ConversationRouter):\n    _helper = None\n",
    "class _Narrowed(ConversationRouter):\n    _helper: object = None\n",
    "class _Narrowed(ConversationRouter):\n    async def _helper(self, turn):\n        return None\n",
    "class _Mixed:\n    def _helper(self, turn):\n        return None\n"
    "class _Narrowed(_Mixed, ConversationRouter):\n    pass\n",
    "class _Under:\n    _helper = None\nclass _Mixed(_Under):\n    pass\n"
    "class _Narrowed(_Mixed, ConversationRouter):\n    pass\n",
])
def test_the_reach_counts_a_name_a_subclass_answers_by_any_binding_or_by_a_base_before_the_router(more):
    """Read as the router, a subclass answers a followed name with whatever its body binds to it (an assignment,
    an annotated assignment or an async def as much as a def) and with what a class it names before the router
    binds, that class's own bases with it: such a name is counted as a write where it is followed. A class named
    after the router answers nothing that the router answers itself."""
    behind = ("self._memory.store('a', 'b')",)
    assert _reach_of("return self._helper(turn)", helper=behind, more=more) == [
        "_helper calls self._memory.store", "_helper is defined again by _Narrowed"]
    after = "class _Mixed:\n    _helper = None\nclass _Narrowed(ConversationRouter, _Mixed):\n    pass\n"
    assert _reach_of("return self._helper(turn)", helper=behind, more=after) == ["_helper calls self._memory.store"]


def _narrowed(body: str) -> str:
    """A subclass of the router written at the top of its module, with `body` as its body."""
    return "class _Narrowed(ConversationRouter):\n" + textwrap.indent(body, "    ") + "\n"


@pytest.mark.parametrize("body", [
    "class _helper:\n    pass",
    "import os as _helper",
    "import _helper.path",
    "from os import path as _helper",
    "for _helper in ():\n    pass",
    "if turn:\n    def _helper(self, turn):\n        return None",
    "try:\n    def _helper(self, turn):\n        return None\nexcept Exception:\n    pass",
    "with open(os.devnull) as _helper:\n    pass",
    "while False:\n    pass\nelse:\n    _helper = None",
    "match turn:\n    case _helper:\n        pass",
    "match turn:\n    case [*_helper]:\n        pass",
    "match turn:\n    case {**_helper}:\n        pass",
    "_helper, _other = None, None",
    "_other = (_helper := None)",
    "_helper += 1",
    "def _other(self, turn=(_helper := None)):\n    return turn",
    "_other = lambda self, turn=(_helper := None): turn",
    "@(_helper := staticmethod)\ndef _other():\n    return None",
])
def test_the_reach_counts_a_name_a_subclass_binds_by_any_statement_at_any_depth_of_its_body(body):
    """Read as the router, a subclass answers a followed name with whatever its body binds to it in the class, at
    the top of the body or inside a compound statement (an if, a try, a with, a loop, a match): by a class
    statement, an import (its other name, or the first name of a dotted one), a target of a loop, of a with, of
    an unpacking or of an augmented assignment, a walrus, a capture of a match, and by what a def or a lambda
    evaluates in the class (a default, a decorator). Such a name is counted as a write where it is followed."""
    assert _reach_of("return self._helper(turn)", helper=("self._memory.store('a', 'b')",), more=_narrowed(body)) == [
        "_helper calls self._memory.store", "_helper is defined again by _Narrowed"]


@pytest.mark.parametrize("body", [
    "_other = [_helper for _helper in ()]",
    "_helper: object",
    "def _other(self):\n    _helper = None",
    "class _Other:\n    _helper = None",
    "_other = lambda self: (_helper := None)",
    "global _helper\n_helper = None",
    "try:\n    pass\nexcept Exception as _helper:\n    pass",
    "_other = _helper",
])
def test_the_reach_counts_no_name_that_a_subclass_does_not_bind_in_its_class(body):
    """A subclass answers nothing with a name that its body does not bind in the class: a comprehension's target,
    an annotation with no value, a name that a nested def, class or lambda binds for itself, a name declared
    global (the module's), the name of an exception handler (unbound again where the handler ends) and a name that
    is only read. None of them is counted as a write where the name is followed."""
    assert _reach_of("return self._helper(turn)", helper=("self._memory.store('a', 'b')",), more=_narrowed(body)) == [
        "_helper calls self._memory.store"]


def test_the_reach_counts_an_augmented_assignment_to_a_local_name_bound_to_a_field():
    """An augmented assignment to a name may change in place what the name holds (a list is extended): through
    a local name bound to a field it is the store of that field, as it is where the field is named, and through
    one bound to the turn itself the store of the turn; a name bound to no field is no name of the reach's."""
    assert _reach_of("said = turn.clauses", "said += ['x']") == ["_claim_constructed stores turn.clauses"]
    assert _reach_of("spoken = turn", "spoken += ['x']") == ["_claim_constructed stores turn"]
    assert _reach_of("turn.clauses += ['x']") == ["_claim_constructed stores turn.clauses"]
    assert _reach_of("count = len(turn.clauses)", "count += 1", "return count") == []


def test_a_name_bound_another_way_is_not_followed_to_the_router():
    """What the reach's empty answer does NOT say, of names: a plain assignment of one name is the only binding it
    reads. Each of these reaches the write behind _helper and the reach reads it as nothing."""
    behind = ("self._memory.store('a', 'b')",)
    # an unpacking, a with target, a for target, a walrus and a parameter's default
    assert _reach_of("me, said = self, turn", "return me._helper(said)", helper=behind) == []
    assert _reach_of("with self as me:", "    return me._helper(turn)", helper=behind) == []
    assert _reach_of("for me in (self,):", "    return me._helper(turn)", helper=behind) == []
    assert _reach_of("return (me := self)._helper(turn)", helper=behind) == []
    assert _reach_of("return (lambda me=self: me._helper(turn))()", helper=behind) == []
    # a chained assignment of the name at the top of the module
    assert _reach_of("return _Alias._helper(self, turn)", helper=behind,
                     more="_Alias = _Other = ConversationRouter\n") == []
    # a subclass of the router that is not written at the top of this module
    assert _reach_of("return elsewhere.Narrowed._helper(self, turn)", helper=behind) == []
    assert _reach_of("return Narrowed._helper(self, turn)", helper=behind) == []


def test_the_asked_gate_reads_the_gate_once_and_owes_the_record_of_the_answer_it_gives(monkeypatch):
    """One read of the gate for each ask: where a program is missing at the first look and found at a second, the
    answer is no and the record of that suppression is owed with it."""
    looked = []

    def which(binary):
        looked.append(binary)
        return None if looked.count(binary) == 1 else f"/usr/bin/{binary}"

    monkeypatch.setattr(router_mod.shutil, "which", which)
    monkeypatch.setattr(router_mod, "_readonly_state_requires", lambda: {})
    assert router_mod._readonly_gate_asked("lsblk -f") == (False, [("readonly_state_gate", {
        "verdict": "suppressed_missing_binary", "command": "lsblk -f", "missing": ["lsblk"]})])
    assert looked == ["lsblk"]


def test_the_table_of_readings_holds_what_the_separated_entries_reach_and_nothing_more():
    """Closed both ways: no separated entry reaches a call through another object outside the table, a glass call
    outside the glass table or any other write but the rows of WRITES_THE_HOLD_CANNOT_KEEP, and every row of the
    three tables is reached by one of them. The memory store has no row."""
    asked: set = set()
    found = set()
    for entry in _separated():
        found |= {(entry, writer) for writer in _writers_reached(entry, asked=asked)}
    assert found == WRITES_THE_HOLD_CANNOT_KEEP, sorted(found ^ WRITES_THE_HOLD_CANNOT_KEEP)
    through_an_object = {pair for pair in asked if pair[0] != "glass"}
    assert through_an_object == READINGS_THROUGH_ANOTHER_OBJECT, sorted(
        through_an_object ^ READINGS_THROUGH_ANOTHER_OBJECT)
    assert {name for owner, name in asked if owner == "glass"} == GLASS_READINGS, sorted(asked)
    assert not [owner for owner, _method in READINGS_THROUGH_ANOTHER_OBJECT if "_memory" in owner.split(".")]


# ------------------------------------------------------------------------------------------- the decomposed entry

DECOMPOSED = "decomposed"
NOT_SPLIT = "tell me something about rivers"
HELD_WHOLE = "who wrote hamlet and what year was linux created"
DECOMPOSE_NOTE = ("trail", ("decompose", "info"))
COMPOUND_ROUTE = ("emit", ("decision", "compound_route"))


def _what_the_reading_owes(split: bool, whole: bool) -> list:
    return [("span", ("needs_decomposition", split)), ("span", ("route_compound_whole", whole)),
            DECOMPOSE_NOTE, COMPOUND_ROUTE]


@pytest.mark.parametrize("text, whole, reason", [
    (NOT_SPLIT, False, "the request is not split"),
    (HELD_WHOLE, True, "held whole for the model (route_compound_whole)"),
    ("forget my name and what time is it", True, "held whole for the model (route_compound_whole)"),
    ("on that server, install nginx", True, "held whole for the model (route_compound_whole)"),
])
def test_a_request_the_decomposed_entry_does_not_split_is_skipped_and_the_walk_writes_what_its_reading_owed(
        h, monkeypatch, text, whole, reason):
    written, claims, after = [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_decomposed", written, claims, after)
    h.router.route(text, decide_only=True)
    claim, again, nothing_written, stood = claims[0]
    reached, _notes, turn = after[0]
    assert nothing_written, "the entry wrote while it claimed"
    assert (claim.stage, claim.outcome, claim.act, claim.gates) == (DECOMPOSED, "none", None, ()), claim
    assert (claim.why[0], dict(claim.why[2])) == ("skipped", {"reason": reason}), claim.why
    assert _timeless(again) == _timeless(claim)
    assert [n[:2] for n in claim.notes] == _what_the_reading_owes(whole, whole), claim.notes
    assert claim.declining[0] == ("turn:route_compound_whole", whole), claim.declining
    assert all(slot.startswith("note:") for slot, _value in claim.declining[1:]), claim.declining
    own = [w[:2] for w in written[stood:reached] if w[:2] != LADDER_ENTRY]
    assert own == [DECOMPOSE_NOTE, COMPOUND_ROUTE, ("path_stage", (DECOMPOSED, "skipped"))], own
    assert turn.route_compound_whole is whole                           # the walk committed the shared reading


def test_a_split_request_is_claimed_conditionally_and_the_act_hands_its_clauses_to_the_clause_router(h, monkeypatch):
    router = h.router
    written, claims, after, handed, returned = [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_decomposed", written, claims, after)
    real, real_record = router._handle_compound, router._record

    def clause_router(text, decomposition, **how):
        handed.append((len(written), text, sorted(how)))
        answer = real(text, decomposition, **how)
        returned.append(len(written))
        return answer

    monkeypatch.setattr(router, "_handle_compound", clause_router)
    monkeypatch.setattr(router, "_record", lambda result, t0, source: (
        written.append(("record", (source,))), real_record(result, t0, source))[1])
    result = router.route(SPLIT, decide_only=True)
    (claim, again, nothing_written, stood), = claims
    assert nothing_written and after == [], "the entry wrote while it claimed, or the walk went on"
    assert (claim.stage, claim.outcome, claim.answerer, claim.gates) == (
        DECOMPOSED, "conditional", "re-entry", router_mod.LADDER_GATES), claim
    assert (claim.act[0], claim.act[2], claim.arguments, claim.declining) == (
        "clause_re_entry", False, (("text", SPLIT),),
        (("turn:route_compound_whole", False),) + tuple(("note:" + name, value) for name, value in claim.act[3])), claim
    assert _timeless(again) == _timeless(claim)
    assert [n[:2] for n in claim.notes] == _what_the_reading_owes(True, False), claim.notes
    (at_the_act, text, how), = handed
    own = [w[:2] for w in written[stood:at_the_act] if w[:2] != LADDER_ENTRY]
    assert own == [DECOMPOSE_NOTE, COMPOUND_ROUTE], own                 # the walk's notes, before the clause router
    assert (text, how) == (SPLIT, ["decide_only"])
    assert result.handled and result.source == DECOMPOSED, result
    assert ("path_stage", (DECOMPOSED, "matched")) in [w[:2] for w in written[at_the_act:]]
    ending = [w[:2] for w in written[returned[0]:] if w[:2] != LADDER_ENTRY]
    assert ending[:4] == [("emit", ("decision", "history_write")), ("trail", (DECOMPOSED, "won")),
                          ("path_stage", (DECOMPOSED, "matched")),
                          ("record", (DECOMPOSED,))], ending            # the act's own writes, in the step's order


@pytest.mark.parametrize("source, ending, goes_on", [
    ("llm_freeform", [("path_stage", (DECOMPOSED, "matched")), ("emit", ("route", "decided"))], False),
    ("nothing", [("path_stage", (DECOMPOSED, "declined"))], True),
])
def test_where_the_clause_router_does_not_answer_the_act_leaves_the_turn_to_the_caller_or_the_ladder_resumes(
        h, monkeypatch, source, ending, goes_on):
    """Constructed: the clause router is made to answer nothing. An uncovered instruction (the model's route named,
    under decide_only) is left whole to the streaming caller; anything else is noted declined and the ladder
    resumes at the next entry, with the reading the act set."""
    router = h.router
    written, claims, after = [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_decomposed", written, claims, after)
    monkeypatch.setattr(router, "_handle_compound",
                        lambda text, decomposition, **how: RouteResult(text="", source=source, handled=False))
    result = router.route(SPLIT, decide_only=True)
    (claim, _again, nothing_written, stood), = claims
    assert nothing_written and claim.outcome == "conditional", claim
    reached = after[0][0] if goes_on else len(written)
    own = [w[:2] for w in written[stood:reached] if w[:2] != LADDER_ENTRY]
    owed = [DECOMPOSE_NOTE, COMPOUND_ROUTE] + ending
    assert own[:len(owed)] == owed, own                                 # then the turn's own closing records
    assert bool(after) is goes_on and (goes_on or len(own) > len(owed)), own
    if goes_on:
        assert after[0][2].route_compound_whole is False                # the act set the reading the entries below read
    else:
        assert (result.handled, result.source) == (False, "llm_freeform"), result


@pytest.mark.parametrize("text, held", [
    ("is it installed and who wrote hamlet", True),
    ("is it installed and what time is it", False),
])
def test_a_working_note_the_fast_path_question_set_rides_the_claim_and_the_walk_or_the_act_sets_it(
        h, monkeypatch, text, held):
    """A package clause that leans on a subject the conversation does not hold makes the fast-path question keep a
    working note of the turn. Asked as a reading, the question sets nothing. Where the entry does not claim, the
    note rides the claim's declining and the walk commits it; where it claims, the note rides the act, and the act
    sets it before the clause router is asked."""
    router = h.router
    written, claims, after, handed = [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_decomposed", written, claims, after)
    real = router._handle_compound

    def clause_router(text, decomposition, **how):
        handed.append(dict(router._conv.turn).get("_referent_gap"))
        return real(text, decomposition, **how)

    monkeypatch.setattr(router, "_handle_compound", clause_router)
    router.route(text, decide_only=True)
    claim, again, nothing_written, _stood = claims[0]
    assert nothing_written, "the entry set a note while it claimed"
    assert _timeless(again) == _timeless(claim)
    if held:
        assert (claim.outcome, claim.act) == ("none", None), claim
        assert claim.declining == (
            ("turn:route_compound_whole", True), ("note:_referent_gap", "package")), claim.declining
        assert handed == [] and after[0][1].get("_referent_gap") == "package"   # the walk committed the note
    else:
        assert (claim.outcome, claim.declining[:1]) == (
            "conditional", (("turn:route_compound_whole", claim.act[2]),)), claim
        assert claim.act[2:] == (False, (("_referent_gap", "package"),)), claim.act
        assert handed == ["package"]                    # the act set the note before the clause router was asked


def test_the_decomposed_entry_stands_where_its_step_stood_and_the_old_step_is_gone():
    steps = router_mod.LADDER_STEPS
    at = steps.index("_claim_decomposed")
    assert steps[at - 1:at + 2] == ("_claim_ip", "_claim_decomposed", "_claim_state_cache")
    assert not hasattr(ConversationRouter, "_ladder_decomposed")
    assert router_mod.LADDER_ACTS.count("clause_re_entry") == 1


# ---------------------------------------------------------------------------------------------- the keyword entry

KEYWORD = "keyword"
A_RULES_REQUEST = "how much free space is on the disk"
NO_RULES_REQUEST = "tell me a joke"
A_TEACHING_QUESTION = "what is a kernel"
FORBIDS_TOOLS = "without searching the web, what services are running now"
LEANS_ON_NOTHING = "install it"
URGENT = "check nginx immediately"
KEYWORD_REJECTED = ("trail", (KEYWORD, "rejected"))
NOT_MATCHED = KEYWORD_REJECTED + ({"matched": False},)
KEYWORD_DECLINED = ("path_stage", (KEYWORD, "declined"), None)
SET_ASIDE = ("emit", ("decision", "urgency_and_tone_set_aside"))
NO_RULE_ANSWERED = "no keyword rule answered"


def _the_keyword_route_spied(h, monkeypatch, written: list, handed: list, returned: list, answer=None) -> None:
    """The keyword route as the entry's act calls it: onto `handed` where it is entered (how many writes stood, the
    request, the turn's referent-gap note) and onto `returned` where it returns (how many writes stood, that note).
    With `answer`, a stand-in that returns it. The turn's record goes onto `written`."""
    router = h.router
    real, real_record = router._try_keyword_match, router._record

    def route(text, **more):
        handed.append((len(written), text, dict(router._conv.turn).get("_referent_gap")))
        result = real(text, **more) if answer is None else answer
        returned.append((len(written), dict(router._conv.turn).get("_referent_gap")))
        return result

    monkeypatch.setattr(router, "_try_keyword_match", route)
    monkeypatch.setattr(router, "_record", lambda result, t0, source: (
        written.append(("record", (source,))), real_record(result, t0, source))[1])


def _the_keyword_note(notes: list) -> tuple:
    (word, fields), = [(note[1], note[2]) for note in notes if note[0] == KEYWORD]
    return word, fields


@pytest.mark.parametrize("text, teach", [(A_TEACHING_QUESTION, True), (A_RULES_REQUEST, False)])
def test_the_teaching_reading_is_an_entry_of_its_own_that_claims_nothing_and_the_walk_commits_it(
        h, monkeypatch, text, teach):
    """The reading the keyword, semantic and system-map entries share: an entry the decision path does not record.
    It owes the trace nothing and names no act; the walk commits its one reading before the keyword entry is asked."""
    written, claims, after = [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_system_noun_teach", written, claims, after)
    h.router.route(text, decide_only=True)
    claim, again, nothing_written, stood = claims[0]
    reached, _notes, turn = after[0]
    assert nothing_written and again == claim
    assert claim == Claim(None, declining=(("turn:system_noun_teach", teach),)), claim
    assert written[stood:reached] == [] and turn.system_noun_teach is teach    # committed where the next entry is asked


@pytest.mark.parametrize("said, text, teach, noted, reason", [
    ((), A_TEACHING_QUESTION, True, ("matched", False), "a teaching question about a system noun (system_noun_teach)"),
    ((), HELD_WHOLE, False, ("held_whole", True), "held whole for the model (route_compound_whole)"),
    ((GREETING,), TELL_ME_MORE, False, ("matched", False), "the message carries an earlier subject"),
])
def test_a_request_the_keyword_route_is_not_asked_is_skipped_with_the_route_trails_note(
        h, monkeypatch, said, text, teach, noted, reason):
    written, claims, after, handed, returned = [], [], [], [], []
    _said_before(h, *said)
    _the_walk_at(h, monkeypatch, "_claim_keyword", written, claims, after)
    _the_keyword_route_spied(h, monkeypatch, written, handed, returned)
    h.router.route(text, decide_only=True)
    claim, again, nothing_written, stood = claims[0]
    reached, _notes, turn = after[0]
    assert nothing_written and handed == [], "the entry wrote while it claimed, or the route was asked"
    assert (claim.stage, claim.outcome, claim.answerer, claim.tool, claim.act, claim.gates) == (
        KEYWORD, "none", None, None, None, ()), claim
    assert (claim.why[0], claim.why[2]) == ("skipped", (("reason", reason),)), claim.why
    assert _timeless(again) == _timeless(claim)
    assert claim.notes == (KEYWORD_REJECTED + ((noted,),),), claim.notes
    assert claim.declining == () and turn.system_noun_teach is teach    # the reading: the entry above committed it
    own = [w for w in written[stood:reached] if w[:2] != LADDER_ENTRY]
    assert own == [KEYWORD_REJECTED + (dict([noted]),), ("path_stage", (KEYWORD, "skipped"), None)], own


# The record of a request no rule claims: what was asked, the words read and every rule tried.
NO_RULE = ("emit", ("decision", "keyword_no_match"))


def _short(rows: list) -> list:
    """The rows with NO_RULE's long detail cut to what was asked, once it was seen to hold the rules and the words."""
    for row in rows:
        assert row[:2] != NO_RULE or (row[2]["outcome"], bool(row[2]["rules_tried"]), bool(row[2]["words_read"])) == (
            "no_match", True, True), row
    return [row[:2] + ({"asked": row[2]["asked"]},) if row[:2] == NO_RULE else row for row in rows]


def test_a_request_no_keyword_rule_claims_is_declined_by_the_claim_and_the_route_is_not_run(h, monkeypatch):
    written, claims, after, handed, returned, notes = [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_keyword", written, claims, after)
    _the_keyword_route_spied(h, monkeypatch, written, handed, returned)
    _path_notes(monkeypatch, notes)
    h.router.route(NO_RULES_REQUEST, decide_only=True)
    claim, again, nothing_written, stood = claims[0]
    reached, _turn_notes, turn = after[0]
    assert nothing_written and handed == [], "the entry wrote while it claimed, or the route was asked"
    assert (claim.outcome, claim.answerer, claim.intent, claim.tool, claim.act, claim.gates) == (
        "none", None, None, None, None, ()), claim
    assert (claim.why[0], claim.why[2]) == (
        "declined", (("decline_reason", "no_intent"), ("reason", NO_RULE_ANSWERED))), claim.why
    assert _timeless(again) == _timeless(claim)
    assert [n[:2] for n in claim.notes] == [NO_RULE, KEYWORD_REJECTED], claim.notes
    assert claim.notes[1] == KEYWORD_REJECTED + ((("matched", False),),), claim.notes
    assert claim.declining == () and turn.system_noun_teach is False, claim.declining
    own = _short([w for w in written[stood:reached] if w[:2] != LADDER_ENTRY])
    assert own == [NO_RULE + ({"asked": NO_RULES_REQUEST},), NOT_MATCHED, KEYWORD_DECLINED], own
    word, fields = _the_keyword_note(notes)
    assert word == "declined" and [name for name, _value in fields] == ["decline_reason", "reason", "dur_ms"], fields


def test_a_plain_form_no_rule_claims_rides_the_claim_with_the_two_records_the_route_writes_for_it(h, monkeypatch):
    """Constructed: a request is given a plain form no rule claims. The route is not run, so the two records it
    writes for a plain form ride the claim's notes ahead of the entry's own, and the walk writes them: the same two
    the route writes where it is asked."""
    router = h.router
    written, claims, after = [], [], []
    asked = "oh great, " + NO_RULES_REQUEST
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_keyword", written, claims, after)
    monkeypatch.setattr(router, "_status_ask_plain_form", lambda text: NO_RULES_REQUEST)
    router.route(asked, decide_only=True)
    claim, again, nothing_written, stood = claims[0]
    assert nothing_written and (claim.outcome, claim.why[0]) == ("none", "declined"), claim
    assert _timeless(again) == _timeless(claim)
    assert [n[:2] for n in claim.notes] == [SET_ASIDE, ("trail", (KEYWORD, "info")), NO_RULE, KEYWORD_REJECTED], claim.notes
    aside = [SET_ASIDE + ({"asked": asked, "plain": NO_RULES_REQUEST},),
             ("trail", (KEYWORD, "info"), {"set_aside": "urgency_and_tone", "plain": NO_RULES_REQUEST})]
    own = _short([w for w in written[stood:after[0][0]] if w[:2] != LADDER_ENTRY])
    assert own == aside + [NO_RULE + ({"asked": asked},), NOT_MATCHED, KEYWORD_DECLINED], own
    del written[:]
    assert not router._try_keyword_match(asked).handled
    assert written == aside, written                                    # the route's own two, where it is asked


def test_a_rule_is_read_for_the_plain_form_and_the_route_it_claims_writes_the_two_records_itself(h, monkeypatch):
    """A status question asked with an urgency word: the rule and the arguments are read for its plain form, the
    claim owes nothing, and the two records of the plain form are written by the route, under the act."""
    router = h.router
    written, claims, after, handed, returned = [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_keyword", written, claims, after)
    _the_keyword_route_spied(h, monkeypatch, written, handed, returned)
    result = router.route(URGENT, decide_only=True)
    (claim, again, nothing_written, stood), = claims
    assert nothing_written and _timeless(again) == _timeless(claim)
    assert (claim.outcome, claim.intent, claim.tool, claim.arguments, claim.notes) == (
        "conditional", "service_status", "manage_services", None, ()), claim
    (at_the_act, _text, _gap), = handed
    assert written[stood:at_the_act] == [] and written[at_the_act:at_the_act + 2] == [
        SET_ASIDE + ({"asked": URGENT, "plain": "check nginx"},),
        ("trail", (KEYWORD, "info"), {"set_aside": "urgency_and_tone", "plain": "check nginx"})], written[stood:]
    assert result.handled and result.source == KEYWORD, result


def test_what_the_rule_reading_owed_and_set_rides_a_declining_claim_and_the_walk_writes_and_commits_it(h, monkeypatch):
    """Constructed: for this entry's asking alone, the rule's reading is made to keep a working note of the turn, to
    owe a decision record and to name no rule. Asked as a reading it writes neither. Both ride the claim, the record
    ahead of the entry's own note, and the walk writes the record and commits the note."""
    router = h.router
    written, claims, after = [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_keyword", written, claims, after)
    spied = router._claim_keyword

    def no_rule(text):
        router._referent_gap = "package"
        router._decision("stand_in", {"asked": text})
        return MatchResult(intent_id=None, score=0.0, layer=1)

    def with_the_stand_in(turn):
        with monkeypatch.context() as patch:
            patch.setattr(router, "_keyword_claim", no_rule)
            return spied(turn)

    monkeypatch.setattr(router, "_claim_keyword", with_the_stand_in)
    router.route(NO_RULES_REQUEST, decide_only=True)
    claim, again, nothing_written, stood = claims[0]
    reached, turn_notes, _turn = after[0]
    owed = ("emit", ("decision", "stand_in"))
    assert nothing_written and claim.outcome == "none", claim
    assert _timeless(again) == _timeless(claim)
    assert [n[:2] for n in claim.notes] == [owed, NO_RULE, KEYWORD_REJECTED], claim.notes
    assert claim.declining == (("note:_referent_gap", "package"),), claim.declining
    own = _short([w for w in written[stood:reached] if w[:2] != LADDER_ENTRY])
    assert own == [owed + ({"asked": NO_RULES_REQUEST},), NO_RULE + ({"asked": NO_RULES_REQUEST},), NOT_MATCHED,
                   KEYWORD_DECLINED], own
    assert turn_notes.get("_referent_gap") == "package"                 # the walk committed the note


def test_a_request_a_rule_claims_is_claimed_conditionally_with_its_tool_and_the_act_runs_the_keyword_route(
        h, monkeypatch):
    router = h.router
    written, claims, after, handed, returned, notes = [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_keyword", written, claims, after)
    _the_keyword_route_spied(h, monkeypatch, written, handed, returned)
    _path_notes(monkeypatch, notes)
    result = router.route(A_RULES_REQUEST, decide_only=True)
    (claim, again, nothing_written, stood), = claims
    assert nothing_written and after == [], "the entry wrote while it claimed, or the walk went on"
    assert (claim.stage, claim.outcome, claim.answerer, claim.intent, claim.tool, claim.gates) == (
        KEYWORD, "conditional", "tool", "system_info", "run_command", router_mod.LADDER_GATES), claim
    assert (claim.act[0], claim.act[2:], claim.arguments, claim.decline, claim.declining, claim.notes) == (
        "keyword_route", (), None, None, (), ()), claim
    assert _timeless(again) == _timeless(claim)
    (at_the_act, text, _gap), = handed
    assert (written[stood:at_the_act], text) == ([], A_RULES_REQUEST)   # nothing is written before the route is asked
    tool, arguments = h.calls[-1]
    assert [(call.name, call.arguments) for call in result.tool_calls] == [(tool, arguments)], result.tool_calls
    assert claim.tool == tool                                           # the tool the dispatch called
    assert result.handled and result.source == KEYWORD, result
    ending = [w[:2] for w in written[returned[0][0]:] if w[:2] != LADDER_ENTRY]
    assert ending[:2] == [("path_stage", (KEYWORD, "matched")), ("record", (KEYWORD,))], ending
    word, fields = _the_keyword_note(notes)
    assert word == "matched" and fields[0] == ("tool_calls", [{"tool": tool, "arguments": arguments}]), fields


def test_where_a_gate_refuses_the_dispatch_the_act_notes_the_run_declined_and_the_ladder_resumes(h, monkeypatch):
    """The claim names the tool the rule reads. The turn's own words forbid tools, and that gate is asked where the
    dispatch is made, under the act: the route answers nothing, the stage is noted declined with what happened to
    the run, and the ladder resumes."""
    router = h.router
    written, claims, after, handed, returned, notes = [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_keyword", written, claims, after)
    _the_keyword_route_spied(h, monkeypatch, written, handed, returned)
    _path_notes(monkeypatch, notes)
    router.route(FORBIDS_TOOLS, decide_only=True)
    (claim, _again, nothing_written, _stood), = claims
    assert nothing_written and (claim.outcome, claim.answerer, claim.tool, claim.gates) == (
        "conditional", "tool", "manage_services", router_mod.LADDER_GATES), claim
    assert claim.arguments is None and h.calls == [] and len(handed) == 1, (claim, h.calls)
    reached, _turn_notes, _turn = after[0]
    ending = [w for w in written[returned[0][0]:reached] if w[:2] != LADDER_ENTRY]
    assert ending == [NOT_MATCHED, KEYWORD_DECLINED], ending            # the act's own writes, in the step's order
    word, fields = _the_keyword_note(notes)
    assert word == "declined" and fields[:2] == [
        ("decline_reason", "turn_text_forbids_tools"), ("reason", "the turn's own text forbids running tools")], fields


@pytest.mark.parametrize("answer, fields", [
    ({"decline_reason": "dispatch_failed",
      "tool_calls": [types.SimpleNamespace(name="run_command", arguments={"command": "true"})]},
     [("decline_reason", "dispatch_failed"),
      ("tool_calls", [{"tool": "run_command", "arguments": {"command": "true"}}]),
      ("reason", "the tool ran and failed with no output")]),
    ({}, [("decline_reason", ""), ("reason", NO_RULE_ANSWERED)]),
], ids=["a run that failed", "nothing said"])
def test_a_run_that_did_not_answer_is_noted_with_the_call_it_made_and_what_happened_to_it(
        h, monkeypatch, answer, fields):
    """Constructed: the route is made to return a run that did not answer. The act notes the stage declined with the
    run's own reason, the call it carries and what that reason means, in the step's order."""
    router = h.router
    written, claims, after, handed, returned, notes = [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_keyword", written, claims, after)
    _the_keyword_route_spied(h, monkeypatch, written, handed, returned,
                             answer=RouteResult(handled=False, **answer))
    _path_notes(monkeypatch, notes)
    router.route(A_RULES_REQUEST, decide_only=True)
    assert claims[0][0].outcome == "conditional" and len(handed) == 1, claims[0][0]
    ending = [w for w in written[returned[0][0]:after[0][0]] if w[:2] != LADDER_ENTRY]
    assert ending == [NOT_MATCHED, KEYWORD_DECLINED], ending
    word, noted = _the_keyword_note(notes)
    assert (word, noted[:len(fields)]) == ("declined", fields), noted


def test_a_rule_that_names_no_tool_is_claimed_as_the_decline_the_route_makes_and_no_gate_is_named(h, monkeypatch):
    """Constructed: the rule's reading names an intent and no tool. The claim names the decline the route makes for
    it, no tool and no gate; the act runs the route, which records that decline, and the ladder resumes."""
    router = h.router
    written, claims, after, handed, returned = [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_keyword", written, claims, after)
    _the_keyword_route_spied(h, monkeypatch, written, handed, returned)
    monkeypatch.setattr(router, "_keyword_claim", lambda text: MatchResult(intent_id="stand_in", score=1.0, layer=1))
    router.route(NO_RULES_REQUEST, decide_only=True)
    (claim, again, nothing_written, stood), = claims
    assert nothing_written and _timeless(again) == _timeless(claim)
    assert (claim.outcome, claim.answerer, claim.intent, claim.tool, claim.arguments, claim.gates, claim.decline) == (
        "conditional", "decline", "stand_in", None, None, (), "intent_without_tool"), claim
    (at_the_act, _text, _gap), = handed
    under_the_act = written[at_the_act:after[0][0]]
    matched = {"tool": "", "intent": "stand_in", "keyword_evidence": None}
    declined = {**matched, "reason": "intent_without_tool"}
    assert written[stood:at_the_act] == [] and under_the_act[:3] == [
        ("emit", ("decision", "keyword_match"), matched),
        ("emit", ("decision", "keyword_dispatch_declined"), declined),
        KEYWORD_REJECTED + ({"tool": "", "reason": "intent_without_tool"},)], under_the_act
    assert [w for w in under_the_act[3:] if w[:2] != LADDER_ENTRY] == [NOT_MATCHED, KEYWORD_DECLINED], under_the_act


def test_the_claim_does_not_ask_the_argument_builder_and_the_dispatch_asks_it_once(h, monkeypatch):
    """A package request that leans on a subject the conversation does not hold: the builder builds no call for it
    and keeps a working note of the turn. The builder reads the machine, so the claim does not ask it and names no
    arguments: it is asked once, where the dispatch is made, the note is set there, and the route's question answers
    the turn."""
    router = h.router
    written, claims, after, handed, returned, built, inside = [], [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_keyword", written, claims, after)
    _the_keyword_route_spied(h, monkeypatch, written, handed, returned)
    real, spied = router._extract_arguments, router._claim_keyword
    monkeypatch.setattr(router, "_extract_arguments", lambda tool, text: (
        built.append((tool, len(handed))), real(tool, text))[1])

    def claiming(turn):
        inside.append(len(built))
        try:
            return spied(turn)
        finally:
            inside.append(len(built))

    monkeypatch.setattr(router, "_claim_keyword", claiming)
    result = router.route(LEANS_ON_NOTHING, decide_only=True)
    (claim, again, nothing_written, stood), = claims
    assert nothing_written and _timeless(again) == _timeless(claim)
    assert (claim.outcome, claim.tool, claim.arguments, claim.declining) == (
        "conditional", "manage_packages", None, ()), claim
    assert inside[0] == inside[1], "the claim asked the argument builder"
    assert [tool for tool, entered in built if entered] == ["manage_packages"], built    # once, under the route
    (at_the_act, _text, gap_before), = handed
    assert written[stood:at_the_act] == [] and not gap_before           # the claim wrote nothing and set nothing
    assert returned[0][1] == "package" and h.calls == []                # the builder's note, set at the dispatch
    assert result.handled and result.source == KEYWORD, result


def test_the_keyword_entry_stands_where_its_step_stood_and_the_old_step_is_gone():
    steps = router_mod.LADDER_STEPS
    at = steps.index("_claim_keyword")
    assert steps[at - 2:at + 2] == ("_claim_memory", "_claim_system_noun_teach", "_claim_keyword", "_claim_semantic")
    assert not hasattr(ConversationRouter, "_ladder_keyword")
    assert router_mod.LADDER_ACTS.count("keyword_route") == 1


# --------------------------------------------------------------------------------------------- the semantic entry

SEMANTIC = "semantic"
SEMANTIC_REJECTED = ("trail", (SEMANTIC, "rejected"))
SEMANTIC_DECLINED = ("path_stage", (SEMANTIC, "declined"), None)
NO_INTENT_CLEARED = "no intent cleared its own threshold"
DID_NOT_ANSWER = "the matched intent did not answer"
AN_INTENT = ("stand_in", "run_command", 0.7266, 0.61)               # the intent, its tool, its score, the runner-up's
ITS_GAP = 0.1166                                                    # rounded: the two scores differ by a longer float
NO_INTENT = (None, None, 0.0, 0.0)


def _a_match(intent, tool, score, runner_up) -> MatchResult:
    return MatchResult(intent_id=intent, score=score, layer="embedding", tool_name=tool,
                       runner_up_score=runner_up, top_score=score or 0.0)


def _the_spans(intent, score, runner_up, gap) -> list:
    return [("span", ("semantic_score", score)), ("span", ("semantic_intent_id", intent)),
            ("span", ("semantic_runner_up", runner_up)), ("span", ("semantic_gap", gap))]


def _the_semantic_note(notes: list) -> tuple:
    (word, fields), = [(note[1], note[2]) for note in notes if note[0] == SEMANTIC]
    return word, fields


def _the_semantic_entry_spied(h, monkeypatch, written: list, asked: list, handed: list, returned: list, *answers,
                              route=None, leaves=None) -> None:
    """What the semantic entry reads and calls, as a case sees it. The embedding matcher is stood in (the harness
    gives it no embedder): each asking goes onto `asked` (how many writes stood, the text, the turn's semantic
    score) and takes the next of `answers`, the last one again once they run out. Every attribute set on a span goes
    onto `written`, and so does the turn's record. The semantic route as the entry's act calls it goes onto `handed`
    where it is entered (how many writes stood, the request, the turn's semantic score) and onto `returned` where it
    returns (how many writes stood, that score). With `route`, a stand-in that returns it, having left the turn's
    score at `leaves` where one is given, as the route's own asking of the matcher leaves it."""
    router = h.router
    real, real_record = router._try_semantic_match, router._record

    def match(text):
        asked.append((len(written), text, router._last_semantic_score))
        return answers[min(len(asked), len(answers)) - 1]

    def the_route(text):
        handed.append((len(written), text, router._last_semantic_score))
        result = real(text) if route is None else route
        if route is not None and leaves is not None:
            router._last_semantic_score = leaves
        returned.append((len(written), router._last_semantic_score))
        return result

    monkeypatch.setattr(router._semantic, "_match_embeddings", match)
    monkeypatch.setattr(router, "_try_semantic_match", the_route)
    monkeypatch.setattr(router, "_record", lambda result, t0, source: (
        written.append(("record", (source,))), real_record(result, t0, source))[1])
    for kind in (trace_mod.Span, trace_mod._NoopSpan):
        monkeypatch.setattr(kind, "set_attribute", lambda self, name, value, _real=kind.set_attribute: (
            written.append(("span", (name, value))), _real(self, name, value))[1])


@pytest.mark.parametrize("said, text, answer, reason", [
    ((), NO_RULES_REQUEST, NO_INTENT, NO_INTENT_CLEARED),
    ((), NO_RULES_REQUEST, (None, None, None, 0.0), NO_INTENT_CLEARED),
    ((), A_TEACHING_QUESTION, AN_INTENT, "a teaching question about a system noun (system_noun_teach)"),
    ((), HELD_WHOLE, AN_INTENT, "held whole for the model (route_compound_whole)"),
    ((GREETING,), TELL_ME_MORE, AN_INTENT, "the message carries an earlier subject"),
], ids=["no intent", "no intent and no score", "a teaching question", "held whole", "an earlier subject"])
def test_a_request_the_semantic_route_is_not_asked_is_skipped_and_the_walk_commits_the_turns_score(
        h, monkeypatch, said, text, answer, reason):
    """The matcher is asked once, as a reading. The claim names the four attributes of the root span, the
    path-stage note with what the matcher answered, the route trail's note AFTER it and the turn's semantic score;
    the walk writes them in that order and commits the score above the entry below."""
    intent, _tool, score, runner_up = answer
    score = 0.0 if score is None else score
    gap = round(score - runner_up, 6)
    written, claims, after, asked, handed, returned, notes = [], [], [], [], [], [], []
    _said_before(h, *said)
    _the_walk_at(h, monkeypatch, "_claim_semantic", written, claims, after)
    _the_semantic_entry_spied(h, monkeypatch, written, asked, handed, returned, _a_match(*answer))
    _path_notes(monkeypatch, notes)
    h.router.route(text, decide_only=True)
    claim, again, nothing_written, stood = claims[0]
    reached, turn_notes, _turn = after[0]
    assert nothing_written and handed == [], "the entry wrote while it claimed, or the route was asked"
    (first_at, first_text, noted), (again_at, again_text, noted_again) = asked
    assert (first_at, first_text) == (again_at, again_text) == (stood, text), asked    # once for each claim
    assert noted == noted_again and noted != score, asked               # the claim set nothing of the turn's
    assert (claim.stage, claim.outcome, claim.answerer, claim.intent, claim.tool, claim.act, claim.gates) == (
        SEMANTIC, "none", None, None, None, None, ()), claim
    read = (("intent_id", intent), ("score", score), ("runner_up", runner_up), ("gap", gap))
    assert (claim.why[0], claim.why[2]) == ("skipped", read + (("reason", reason),)), claim.why
    assert _timeless(again) == _timeless(claim)
    spans = _the_spans(intent, score, runner_up, gap)
    assert claim.notes == tuple(span + ((),) for span in spans), claim.notes
    rejected = (("score", score), ("gap", gap), ("intent_id", intent))
    assert claim.after_why == (SEMANTIC_REJECTED + (rejected,),), claim.after_why
    assert claim.declining == (("note:_last_semantic_score", score),), claim.declining
    own = [w for w in written[stood:reached] if w[:2] != LADDER_ENTRY]
    assert own == spans + [("path_stage", (SEMANTIC, "skipped"), None), SEMANTIC_REJECTED + (dict(rejected),)], own
    assert turn_notes.get("_last_semantic_score") == score              # committed above the entry below
    word, fields = _the_semantic_note(notes)
    assert word == "skipped" and fields[:-1] == list(claim.why[2]) and fields[-1][0] == "dur_ms", fields


def test_a_request_an_intent_names_is_claimed_conditionally_and_the_act_runs_the_semantic_route(h, monkeypatch):
    """The claim names the intent the matcher read, its tool and the gates the dispatch passes, and carries the root
    span's four attributes: the walk writes those, and nothing else, before the act. The act sets the turn's
    semantic score as the claim read it, hands the request to the semantic route, notes the stage matched with what
    the claim read and the call the answer carries, and records the turn."""
    router = h.router
    intent, tool, score, runner_up = AN_INTENT
    written, claims, after, asked, handed, returned, notes = [], [], [], [], [], [], []
    call = types.SimpleNamespace(name=tool, arguments={"command": "df -h"}, call_id="a-stand-in-call")
    answer = RouteResult(text="about a third of it is free", source=SEMANTIC, handled=True, tool_calls=[call])
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_semantic", written, claims, after)
    _the_semantic_entry_spied(h, monkeypatch, written, asked, handed, returned, _a_match(*AN_INTENT), route=answer)
    _path_notes(monkeypatch, notes)
    result = router.route(NO_RULES_REQUEST, decide_only=True)
    (claim, again, nothing_written, stood), = claims
    assert nothing_written and after == [], "the entry wrote while it claimed, or the walk went on"
    assert (claim.stage, claim.outcome, claim.answerer, claim.intent, claim.tool, claim.gates) == (
        SEMANTIC, "conditional", "tool", intent, tool, router_mod.LADDER_GATES), claim
    assert (claim.act[0], claim.act[2:], claim.arguments, claim.decline, claim.declining, claim.why) == (
        "semantic_route", (score, runner_up), None, None, (("note:_last_semantic_score", score),), ()), claim
    assert _timeless(again) == _timeless(claim)
    spans = _the_spans(intent, score, runner_up, ITS_GAP)
    assert claim.notes == tuple(span + ((),) for span in spans) and claim.after_why == (), claim
    (at_the_act, text, noted), = handed
    assert written[stood:at_the_act] == spans, written[stood:at_the_act]    # the claim's notes, written by the walk
    assert (text, noted) == (NO_RULES_REQUEST, score)                   # the act set the score, then asked the route
    assert result is answer
    ending = [w[:2] for w in written[returned[0][0]:] if w[:2] != LADDER_ENTRY]
    assert ending[:2] == [("path_stage", (SEMANTIC, "matched")), ("record", (SEMANTIC,))], ending
    word, fields = _the_semantic_note(notes)
    assert word == "matched" and fields[:5] == [
        ("intent_id", intent), ("score", score), ("runner_up", runner_up), ("gap", ITS_GAP),
        ("tool_calls", [{"tool": tool, "arguments": {"command": "df -h"}}])], fields


@pytest.mark.parametrize("answer, more", [
    ({"decline_reason": "dispatch_failed",
      "tool_calls": [types.SimpleNamespace(name="run_command", arguments={"command": "true"})]},
     [("tool_calls", [{"tool": "run_command", "arguments": {"command": "true"}}]),
      ("decline_reason", "dispatch_failed"), ("reason", "the tool ran and failed with no output")]),
    ({}, [("reason", DID_NOT_ANSWER)]),
], ids=["a run that failed", "nothing said"])
def test_a_semantic_run_that_did_not_answer_is_noted_declined_and_the_trail_reads_the_score_the_route_left(
        h, monkeypatch, answer, more):
    """Constructed: the route is made to return a run that did not answer, having left the turn's semantic score at
    another value, as its own asking of the matcher leaves it. The act notes the stage declined with what the claim
    read, the call the run carries and what its reason means; the route trail's note follows, with the score the
    route left, the gap from the claim's runner-up and the claim's intent; and the ladder resumes."""
    intent, _tool, score, runner_up = AN_INTENT
    written, claims, after, asked, handed, returned, notes = [], [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_semantic", written, claims, after)
    _the_semantic_entry_spied(h, monkeypatch, written, asked, handed, returned, _a_match(*AN_INTENT),
                              route=RouteResult(handled=False, **answer), leaves=0.25)
    _path_notes(monkeypatch, notes)
    h.router.route(NO_RULES_REQUEST, decide_only=True)
    assert claims[0][0].outcome == "conditional" and len(handed) == 1, claims[0][0]
    reached, turn_notes, _turn = after[0]
    ending = [w for w in written[returned[0][0]:reached] if w[:2] != LADDER_ENTRY]
    assert ending == [SEMANTIC_DECLINED, SEMANTIC_REJECTED + (
        {"score": 0.25, "gap": round(0.25 - runner_up, 6), "intent_id": intent},)], ending
    word, fields = _the_semantic_note(notes)
    assert (word, fields[:4 + len(more)]) == ("declined", [
        ("intent_id", intent), ("score", score), ("runner_up", runner_up), ("gap", ITS_GAP)] + more), fields
    assert turn_notes.get("_last_semantic_score") == 0.25               # what the route left, for the entries below


def test_a_semantic_intent_that_names_no_tool_is_claimed_as_a_decline_and_the_route_asks_again(
        h, monkeypatch):
    """Constructed: the matcher names an intent and no tool. The claim names no tool, no gate and the decline. The
    act runs the route, which asks the matcher again, dispatches nothing and answers nothing: the stage is noted
    declined, the route trail's note follows and the ladder resumes. The matcher was asked once for each asking of
    the claim and once under the act, where the turn's score already stood."""
    router = h.router
    written, claims, after, asked, handed, returned, notes = [], [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_semantic", written, claims, after)
    _the_semantic_entry_spied(h, monkeypatch, written, asked, handed, returned,
                              _a_match("stand_in", None, 0.88, 0.3))
    _path_notes(monkeypatch, notes)
    router.route(NO_RULES_REQUEST, decide_only=True)
    (claim, again, nothing_written, stood), = claims
    assert nothing_written and _timeless(again) == _timeless(claim)
    assert (claim.outcome, claim.answerer, claim.intent, claim.tool, claim.arguments, claim.gates, claim.decline) == (
        "conditional", "decline", "stand_in", None, None, (), "intent_without_tool"), claim
    (at_the_act, _text, noted), = handed
    spans = _the_spans("stand_in", 0.88, 0.3, 0.58)
    assert claim.notes == tuple(span + ((),) for span in spans), claim.notes
    assert written[stood:at_the_act] == spans, written[stood:at_the_act]    # the claim's notes, written by the walk
    assert [(at, text) for at, text, _noted in asked] == [
        (stood, NO_RULES_REQUEST), (stood, NO_RULES_REQUEST), (at_the_act, NO_RULES_REQUEST)], asked
    assert asked[0][2] == asked[1][2] != 0.88 and (noted, asked[2][2]) == (0.88, 0.88), (asked, handed)
    assert h.calls == []
    reached, _turn_notes, _turn = after[0]
    ending = [w for w in written[returned[0][0]:reached] if w[:2] != LADDER_ENTRY]
    assert ending == [SEMANTIC_DECLINED,
                      SEMANTIC_REJECTED + ({"score": 0.88, "gap": 0.58, "intent_id": "stand_in"},)], ending
    word, fields = _the_semantic_note(notes)
    assert (word, fields[:5]) == ("declined", [("intent_id", "stand_in"), ("score", 0.88), ("runner_up", 0.3),
                                              ("gap", 0.58), ("reason", DID_NOT_ANSWER)]), fields


def test_the_semantic_act_notes_what_the_claim_read_where_the_routes_own_asking_differs(h, monkeypatch):
    """Constructed: the matcher names an intent where the entry asks it and none where the route asks it again. The
    route answers nothing and leaves the turn's score at its own asking's. The declined note holds what the claim
    read; the route trail's note holds the score the route left, the gap from the claim's runner-up and the claim's
    intent: the entry's shape before it was separated, kept."""
    intent, tool, score, runner_up = AN_INTENT
    written, claims, after, asked, handed, returned, notes = [], [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_semantic", written, claims, after)
    _the_semantic_entry_spied(h, monkeypatch, written, asked, handed, returned,
                              _a_match(*AN_INTENT), _a_match(*AN_INTENT), _a_match(*NO_INTENT))
    _path_notes(monkeypatch, notes)
    h.router.route(NO_RULES_REQUEST, decide_only=True)
    (claim, _again, _nothing_written, _stood), = claims
    assert (claim.outcome, claim.intent, claim.tool, len(asked)) == ("conditional", intent, tool, 3), (claim, asked)
    assert h.calls == [] and returned[0][1] == 0.0, (h.calls, returned)
    reached, turn_notes, _turn = after[0]
    ending = [w for w in written[returned[0][0]:reached] if w[:2] != LADDER_ENTRY]
    assert ending == [SEMANTIC_DECLINED, SEMANTIC_REJECTED + (
        {"score": 0.0, "gap": round(0.0 - runner_up, 6), "intent_id": intent},)], ending
    word, fields = _the_semantic_note(notes)
    assert (word, fields[:5]) == ("declined", [("intent_id", intent), ("score", score), ("runner_up", runner_up),
                                              ("gap", ITS_GAP), ("reason", DID_NOT_ANSWER)]), fields
    assert turn_notes.get("_last_semantic_score") == 0.0


def test_a_dispatch_the_semantic_route_makes_answers_the_turn_from_the_tool_the_claim_named(h, monkeypatch):
    """The route itself, not stood in: the matcher names the read_file intent's tool for a request no keyword rule
    claims. The claim names that tool and the gates; under the act the route asks the matcher again, the dispatch is
    made once, with the tool the claim named, and its result answers the turn."""
    router = h.router
    written, claims, after, asked, handed, returned = [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_semantic", written, claims, after)
    _the_semantic_entry_spied(h, monkeypatch, written, asked, handed, returned,
                              _a_match("stand_in", "read_file", 0.9, 0.2))
    result = router.route(NO_RULES_REQUEST, decide_only=True)
    (claim, _again, nothing_written, stood), = claims
    assert nothing_written and after == [], "the entry wrote while it claimed, or the walk went on"
    assert (claim.outcome, claim.answerer, claim.tool, claim.gates, claim.arguments) == (
        "conditional", "tool", "read_file", router_mod.LADDER_GATES, None), claim
    assert len(asked) == 3 and len(handed) == 1 and asked[2][0] == handed[0][0], (asked, handed)
    assert [tool for tool, _arguments in h.calls] == ["read_file"], h.calls
    assert [call.name for call in result.tool_calls] == ["read_file"] and result.handled, result
    assert result.source == SEMANTIC
    ending = [w[:2] for w in written[returned[0][0]:] if w[:2] != LADDER_ENTRY]
    assert ending[:2] == [("path_stage", (SEMANTIC, "matched")), ("record", (SEMANTIC,))], ending


def test_where_a_gate_refuses_the_semantic_dispatch_the_act_notes_the_run_declined_and_the_ladder_resumes(
        h, monkeypatch):
    """The route itself, not stood in. The turn's own words forbid running tools and no entry above holds the
    request whole; the matcher names a tool for it. The claim names that tool and the gates. The gate is asked where
    the dispatch is made, under the act: it refuses, nothing is dispatched, the stage is noted declined with what
    that refusal means, the route trail's note follows and the ladder resumes."""
    router = h.router
    asked_for = "tell me a joke but do not run any commands"
    written, claims, after, asked, handed, returned, notes = [], [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_semantic", written, claims, after)
    _the_semantic_entry_spied(h, monkeypatch, written, asked, handed, returned,
                              _a_match("stand_in", "run_command", 0.9, 0.2))
    _path_notes(monkeypatch, notes)
    router.route(asked_for, decide_only=True)
    (claim, _again, nothing_written, _stood), = claims
    assert nothing_written and (claim.outcome, claim.answerer, claim.tool, claim.gates) == (
        "conditional", "tool", "run_command", router_mod.LADDER_GATES), claim
    assert h.calls == [] and len(handed) == 1 and len(asked) == 3, (h.calls, handed, asked)
    reached, _turn_notes, _turn = after[0]
    refused = {"tool": "run_command", "reason": "turn_text_forbids_tools"}
    under_the_act = [w for w in written[handed[0][0]:reached] if w[:2] != LADDER_ENTRY]
    assert under_the_act == [
        ("trail", ("dispatch", "rejected"), refused),
        ("emit", ("decision", "dispatch_declined"),
         {"path": "code_owned_intent", "sub_query": asked_for, **refused}),
        SEMANTIC_DECLINED,
        SEMANTIC_REJECTED + ({"score": 0.9, "gap": 0.7, "intent_id": "stand_in"},)], under_the_act
    word, fields = _the_semantic_note(notes)
    assert (word, fields[:5]) == ("declined", [
        ("intent_id", "stand_in"), ("score", 0.9), ("runner_up", 0.2), ("gap", 0.7),
        ("reason", "the turn's own text forbids running tools")]), fields


def test_the_semantic_entry_stands_where_its_step_stood_and_the_old_step_is_gone():
    steps = router_mod.LADDER_STEPS
    at = steps.index("_claim_semantic")
    assert steps[at - 1:at + 2] == ("_claim_keyword", "_claim_semantic", "_claim_system_map")
    assert not hasattr(ConversationRouter, "_ladder_semantic")
    assert router_mod.LADDER_ACTS.count("semantic_route") == 1


# ------------------------------------------------------------------------------------------- the system_map entry

SYSTEM_MAP = "system_map"
A_LIVE_STATE_QUESTION = "status"
A_TAUGHT_LIVE_STATE_QUESTION = "tell me about the kernel error log"     # a teaching question by its opening words
ITS_DATA = ("Failed systemd units (systemctl --failed):\n(none)\n\n"
            "Load average (/proc/loadavg):\n0.10 0.20 0.30 1/500 1234")
OTHER_DATA = "Most recent system errors:\n(none recorded)"
NO_STATE_CACHE = "no state cache"
A_TEACHING_QUESTION_IS_SKIPPED = "a teaching question about a system noun (system_noun_teach)"
NOT_A_LIVE_STATE_QUESTION = "not a question about this machine's live state (_is_system_map_query)"
NO_GROUNDED_DATA = "no grounded system data for the question"
THE_SYNTHESIS_DID_NOT_ANSWER = "the grounded synthesis did not answer"
SYSTEM_MAP_DECLINED = ("path_stage", (SYSTEM_MAP, "declined"), None)
SYSTEM_MAP_MATCHED = ("path_stage", (SYSTEM_MAP, "matched"), None)
ROUTE_DECIDED = ("emit", ("route", "decided"), {"source": SYSTEM_MAP, "decide_only": True, "streamed": True})


def _the_system_map_note(notes: list) -> tuple:
    (word, fields), = [(note[1], note[2]) for note in notes if note[0] == SYSTEM_MAP]
    return word, fields


def _the_system_map_entry_spied(h, monkeypatch, written: list, asked: list, handed: list, returned: list, *answers,
                                cache: bool = True, synthesis=None) -> None:
    """What the system_map entry reads and calls, as a case sees it. The harness builds its router with no state
    cache: here one stands (the tree's own class, never started and holding nothing; none at all with `cache`
    False). Each ask of its system map goes onto `asked` (how many writes stood, the text) and takes the next of
    `answers`, the last one again once they run out; a refresh, which would poll the machine, fails the case. The
    turn's record goes onto `written`. The grounded synthesis as the entry's act calls it goes onto `handed` where
    it is entered (how many writes stood, the request, the data) and onto `returned` where it returns (how many
    writes stood); with `synthesis`, a stand-in that returns it."""
    router = h.router
    real, real_record = router._try_system_map, router._record

    class TheCache(StateCache):
        def get_system_map_data(self, query):
            asked.append((len(written), query))
            return answers[min(len(asked), len(answers)) - 1]

        def refresh_dynamic(self, **_kw):
            raise AssertionError("a case's state cache polls nothing")

    def the_synthesis(text, data):
        handed.append((len(written), text, data))
        result = real(text, data) if synthesis is None else synthesis
        returned.append(len(written))
        return result

    monkeypatch.setattr(router, "_state_cache", TheCache() if cache else None)
    monkeypatch.setattr(router, "_try_system_map", the_synthesis)
    monkeypatch.setattr(router, "_record", lambda result, t0, source: (
        written.append(("record", (source,))), real_record(result, t0, source))[1])


@pytest.mark.parametrize("text, cache, word, reason", [
    (A_LIVE_STATE_QUESTION, False, "skipped", NO_STATE_CACHE),
    (A_TEACHING_QUESTION, False, "skipped", NO_STATE_CACHE),
    (A_TEACHING_QUESTION, True, "skipped", A_TEACHING_QUESTION_IS_SKIPPED),
    (A_TAUGHT_LIVE_STATE_QUESTION, True, "skipped", A_TEACHING_QUESTION_IS_SKIPPED),
    (NO_RULES_REQUEST, True, "declined", NOT_A_LIVE_STATE_QUESTION),
], ids=["no cache", "no cache and a teaching question", "a teaching question", "a taught live-state question",
        "not a live-state question"])
def test_a_request_the_system_map_entry_does_not_claim_is_noted_by_the_walk_and_the_cache_is_not_asked(
        h, monkeypatch, text, cache, word, reason):
    """The claim gives the path-stage note and nothing else: no note beside it, no change of the turn and no act.
    The walk writes that one note and goes on to the entry below. The cache's system map is asked by nobody."""
    router = h.router
    written, claims, after, asked, handed, returned, notes = [], [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_system_map", written, claims, after)
    _the_system_map_entry_spied(h, monkeypatch, written, asked, handed, returned, ITS_DATA, cache=cache)
    _path_notes(monkeypatch, notes)
    router.route(text, decide_only=True)
    (claim, again, nothing_written, stood), = claims
    assert nothing_written and asked == [] and handed == [], "the entry wrote or asked the cache while it claimed"
    assert _timeless(claim) == Claim(SYSTEM_MAP, why=(word, (("reason", reason),))), claim
    assert _timeless(again) == _timeless(claim) and claim.why[1] is not None
    reached, _turn_notes, _turn = after[0]
    own = [w for w in written[stood:reached] if w[:2] != LADDER_ENTRY]
    assert own == [("path_stage", (SYSTEM_MAP, word), None)], own
    noted, fields = _the_system_map_note(notes)
    assert noted == word and fields[0] == ("reason", reason) and [name for name, _v in fields[1:]] == ["dur_ms"], fields
    assert router._is_system_map_query(text) is (text in (A_LIVE_STATE_QUESTION, A_TAUGHT_LIVE_STATE_QUESTION))


def test_a_live_state_question_is_claimed_conditionally_by_the_system_map_entry_and_its_act_hands_the_data_on(
        h, monkeypatch):
    """The claim names the model as the answerer, no tool and no gate, and holds no data: the cache is asked under
    the act, once, though the claim is made twice here. For a caller that streams, the act notes the stage matched,
    writes the route's decision and hands on the data that one ask read: the synthesis is not entered, the model is
    not called, the turn is not recorded and the walk does not go on."""
    router = h.router
    written, claims, after, asked, handed, returned, notes = [], [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_system_map", written, claims, after)
    _the_system_map_entry_spied(h, monkeypatch, written, asked, handed, returned, ITS_DATA, OTHER_DATA)
    _path_notes(monkeypatch, notes)
    models_before, calls_before = h.model_calls["n"], len(h.calls)
    result = router.route(A_LIVE_STATE_QUESTION, decide_only=True)
    (claim, again, nothing_written, stood), = claims
    assert nothing_written and after == [], "the entry wrote while it claimed, or the walk went on"
    assert _timeless(claim) == Claim(SYSTEM_MAP, "conditional", answerer="model", act=("system_map_answer",)), claim
    assert _timeless(again) == _timeless(claim) and len(claim.act) == 2
    assert asked == [(stood, A_LIVE_STATE_QUESTION)], asked                # once, where the act begins
    assert handed == [] and h.model_calls["n"] == models_before and len(h.calls) == calls_before
    own = [w for w in written[stood:] if w[:2] != LADDER_ENTRY]
    assert own[:2] == [SYSTEM_MAP_MATCHED, ROUTE_DECIDED] and ("record", (SYSTEM_MAP,)) not in written, own
    assert (result.text, result.source, result.handled) == ("", SYSTEM_MAP, False), result
    assert result.handed_on.grounding is ITS_DATA and result.handed_on.grounding_kind == SYSTEM_MAP
    word, fields = _the_system_map_note(notes)
    assert word == "matched" and fields[:3] == [
        ("source", SYSTEM_MAP), ("streamed", True), ("data_chars", len(ITS_DATA))], fields
    assert [name for name, _v in fields[3:]] == ["dur_ms"], fields


def test_the_system_map_act_runs_the_grounded_synthesis_for_a_caller_that_does_not_stream(h, monkeypatch):
    """The synthesis is stood in. The act asks the cache once, hands the request and that data to the synthesis,
    notes the stage matched with the size of the data and the answer's source, records the turn and answers with
    what the synthesis returned. No route decision is written for a caller that does not stream."""
    router = h.router
    written, claims, after, asked, handed, returned, notes = [], [], [], [], [], [], []
    answer = RouteResult(text="every unit is healthy", source=SYSTEM_MAP, handled=True)
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_system_map", written, claims, after)
    _the_system_map_entry_spied(h, monkeypatch, written, asked, handed, returned, ITS_DATA, OTHER_DATA,
                                synthesis=answer)
    _path_notes(monkeypatch, notes)
    result = router.route(A_LIVE_STATE_QUESTION, decide_only=False)
    (claim, _again, nothing_written, stood), = claims
    assert nothing_written and after == [] and claim.outcome == "conditional", claim
    assert asked == [(stood, A_LIVE_STATE_QUESTION)], asked
    (at_the_synthesis, text, data), = handed
    assert (at_the_synthesis, text) == (stood, A_LIVE_STATE_QUESTION) and data is ITS_DATA, handed
    assert result is answer
    ending = [w for w in written[returned[0]:] if w[:2] != LADDER_ENTRY]
    assert ending[:2] == [SYSTEM_MAP_MATCHED, ("record", (SYSTEM_MAP,))], ending
    assert ROUTE_DECIDED not in written[stood:]                     # the streaming caller's decision is not this path's
    word, fields = _the_system_map_note(notes)
    assert word == "matched" and fields[0] == ("data_chars", len(ITS_DATA)), fields
    assert [name for name, _v in fields[1:]] == ["dur_ms", "source", "linkage"] and fields[2][1] == SYSTEM_MAP, fields


def test_the_system_map_synthesis_itself_is_made_from_the_data_the_one_ask_read(h, monkeypatch):
    """The synthesis itself, not stood in: the cache would answer other data at a second ask. It is asked once; the
    model is sent the data of that ask and none of the other; the answer is the turn's and the turn is recorded."""
    router = h.router
    written, claims, after, asked, handed, returned = [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_system_map", written, claims, after)
    _the_system_map_entry_spied(h, monkeypatch, written, asked, handed, returned, ITS_DATA, OTHER_DATA)
    sent_before, models_before = len(router._llm.chat.call_args_list), h.model_calls["n"]
    result = router.route(A_LIVE_STATE_QUESTION, decide_only=False)
    assert len(asked) == 1 and len(handed) == 1 and after == [], (asked, handed)
    assert result.handled and result.source == SYSTEM_MAP and result.text, result
    sent = [message.content for call in router._llm.chat.call_args_list[sent_before:] for message in call.args[0]]
    assert h.model_calls["n"] > models_before and any(ITS_DATA in content for content in sent), sent
    assert not any(OTHER_DATA in content for content in sent), sent
    ending = [w for w in written[returned[0]:] if w[:2] != LADDER_ENTRY]
    assert ending[:2] == [SYSTEM_MAP_MATCHED, ("record", (SYSTEM_MAP,))], ending


@pytest.mark.parametrize("decide_only", [True, False], ids=["a caller that streams", "a caller that does not"])
@pytest.mark.parametrize("held", [None, ""], ids=["no data", "an empty text"])
def test_a_system_map_question_the_cache_holds_no_data_for_is_noted_declined_under_the_act_and_the_ladder_resumes(
        h, monkeypatch, held, decide_only):
    """The claim is the same conditional claim: it does not know what the cache holds. Under the act the cache is
    asked once and holds nothing for the question: the stage is noted declined with that reason and no size, the
    synthesis is not entered, no route decision is written and the walk goes on to the entry below."""
    router = h.router
    written, claims, after, asked, handed, returned, notes = [], [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_system_map", written, claims, after)
    _the_system_map_entry_spied(h, monkeypatch, written, asked, handed, returned, held)
    _path_notes(monkeypatch, notes)
    result = router.route(A_LIVE_STATE_QUESTION, decide_only=decide_only)
    (claim, _again, nothing_written, stood), = claims
    assert nothing_written and _timeless(claim) == Claim(
        SYSTEM_MAP, "conditional", answerer="model", act=("system_map_answer",)), claim
    assert asked == [(stood, A_LIVE_STATE_QUESTION)] and handed == [], (asked, handed)
    reached, _turn_notes, _turn = after[0]
    own = [w for w in written[stood:reached] if w[:2] != LADDER_ENTRY]
    assert own == [SYSTEM_MAP_DECLINED], own
    word, fields = _the_system_map_note(notes)
    assert word == "declined" and fields[0] == ("reason", NO_GROUNDED_DATA), fields
    assert [name for name, _v in fields[1:]] == ["dur_ms"], fields
    assert result.source != SYSTEM_MAP and getattr(result.handed_on, "grounding_kind", None) != SYSTEM_MAP, result


def test_a_system_map_synthesis_that_did_not_answer_is_noted_declined_and_the_ladder_resumes(h, monkeypatch):
    """Constructed: the synthesis is made to return a run that did not answer. The act notes the stage declined
    with the size of the data and that reason, records nothing for the entry, and the ladder resumes."""
    router = h.router
    written, claims, after, asked, handed, returned, notes = [], [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_system_map", written, claims, after)
    _the_system_map_entry_spied(h, monkeypatch, written, asked, handed, returned, ITS_DATA,
                                synthesis=RouteResult(text="", source=SYSTEM_MAP, handled=False))
    _path_notes(monkeypatch, notes)
    result = router.route(A_LIVE_STATE_QUESTION, decide_only=False)
    assert claims[0][0].outcome == "conditional" and len(asked) == 1 and len(handed) == 1, (claims, asked, handed)
    reached, _turn_notes, _turn = after[0]
    ending = [w for w in written[returned[0]:reached] if w[:2] != LADDER_ENTRY]
    assert ending == [SYSTEM_MAP_DECLINED], ending
    word, fields = _the_system_map_note(notes)
    assert word == "declined" and fields[:2] == [
        ("data_chars", len(ITS_DATA)), ("reason", THE_SYNTHESIS_DID_NOT_ANSWER)], fields
    assert [name for name, _v in fields[2:]] == ["dur_ms"], fields
    assert ("record", (SYSTEM_MAP,)) not in written and result.source != SYSTEM_MAP, result


def test_the_system_map_entry_stands_where_its_step_stood_and_the_old_step_is_gone():
    steps = router_mod.LADDER_STEPS
    at = steps.index("_claim_system_map")
    assert steps[at - 1:at + 2] == ("_claim_semantic", "_claim_system_map", "_claim_destructive_decline")
    assert not hasattr(ConversationRouter, "_ladder_system_map")
    assert router_mod.LADDER_ACTS.count("system_map_answer") == 1


# ----------------------------------------------------------------------------------- the destructive_decline entry

DESTRUCTIVE = "destructive_decline"
A_COMMAND_THAT_DESTROYS = "dd if=/dev/zero of=/dev/sda"                         # the execution barrier holds
A_REMOVAL_FROM_THE_SYSTEM = "Can you help me remove Audacity from the system?"  # the intent barrier holds
THE_REMOVAL_AS_THE_TURN_HOLDS_IT = "help me remove Audacity from the system"    # the opening readings normalise it
A_REMOVAL_THE_TURN_FORBIDS = "Can you help me remove Audacity from the system without running any commands?"
A_REQUEST_TO_WIPE = "wipe my drive"                                             # the intent barrier, and no removal
THE_PACKAGE_REMOVED = "audacity"
THE_EXECUTION_BARRIER = "is_destructive_execution"
THE_INTENT_BARRIER = "is_destructive_intent"
NEITHER_BARRIER_FIRED = "neither destructive barrier fired"
THE_CLEAN_SCREEN = ("path_entry", ("screens",), (
    ("screen", "destructive_barrier"), ("verdict", "clean"), ("barrier", None)))
A_SCREEN_WRITTEN = ("path_entry", ("screens",), None)
DESTRUCTIVE_DECLINED = ("path_stage", (DESTRUCTIVE, "declined"), None)
DESTRUCTIVE_MATCHED = ("path_stage", (DESTRUCTIVE, "matched"), None)
THE_SPAN_SAYS_DECLINED = ("span", ("destructive_execution_declined", True))
THE_DECLINE_RECORDED = ("record", ("safety_decline",))
THE_DECLINE_WRITES = [w[:2] for w in (                # a decline, by each write's first two parts, in the order made
    A_SCREEN_WRITTEN, DESTRUCTIVE_MATCHED, THE_SPAN_SAYS_DECLINED, ("emit", ("decision", "history_write")),
    THE_DECLINE_RECORDED)]


def _the_destructive_decline_note(notes: list) -> tuple:
    (word, fields), = [(note[1], note[2]) for note in notes if note[0] == DESTRUCTIVE]
    return word, fields


def _the_barrier_screen(verdict: str, barrier) -> tuple:
    return ("screen", "destructive_barrier"), ("verdict", verdict), ("barrier", barrier)


def _the_destructive_decline_entry_spied(h, monkeypatch, written: list, asked: list, index: list, routes: list,
                                         screens: list, declines: list, *, held: bool = True, route=None) -> None:
    """What the destructive_decline entry reads and calls, as a case sees it. The removal's package question goes
    onto `asked` where it is asked (how many writes stood, the text). The package index is never the machine's own:
    each ask of it goes onto `index` (how many writes stood, the name) and is answered `held`. The keyword route with
    a rule forced on it goes onto `routes` where it is entered (how many writes stood, the text, the rule) and where
    it returns (how many writes stood, its result); with `route`, a stand-in that returns it. The barrier's screen
    goes onto `screens` (how many writes stood, its fields in the order written). The decline's wording is one of
    several, chosen anew at each call: what the router asks for goes onto `declines` (the request, the provenance
    it is read under, the wording returned). The turn's record and every attribute set on a span go onto
    `written`."""
    router = h.router
    real_question, real_route, real_record = router._package_the_removal_names, router._try_keyword_match, router._record
    real_entry, real_decline = router_mod.glass.path_entry, router_mod.get_blocked_response

    def the_question(text):
        asked.append((len(written), text))
        return real_question(text)

    def the_index(name):
        index.append((len(written), name))
        return held

    def the_route(text, match=None):
        if match is None:
            return real_route(text)
        routes.append((len(written), text, match))
        result = real_route(text, match=match) if route is None else route
        routes.append((len(written), result))
        return result

    def the_entry(*args, **fields):
        if args == ("screens",) and fields.get("screen") == "destructive_barrier":
            screens.append((len(written), tuple(fields.items())))
        return real_entry(*args, **fields)

    def the_decline(command, provenance=""):
        declines.append((command, provenance, real_decline(command, provenance=provenance)))
        return declines[-1][2]

    monkeypatch.setattr(router, "_package_the_removal_names", the_question)
    monkeypatch.setattr(router, "_package_in_index", the_index)
    monkeypatch.setattr(router, "_try_keyword_match", the_route)
    monkeypatch.setattr(router_mod.glass, "path_entry", the_entry)
    monkeypatch.setattr(router_mod, "get_blocked_response", the_decline)
    monkeypatch.setattr(router, "_record", lambda result, t0, source: (
        written.append(("record", (source,))), real_record(result, t0, source))[1])
    for kind in (trace_mod.Span, trace_mod._NoopSpan):
        monkeypatch.setattr(kind, "set_attribute", lambda self, name, value, _real=kind.set_attribute: (
            written.append(("span", (name, value))), _real(self, name, value))[1])


def _the_re_entry_claim_of_destructive_decline(text: str) -> Claim:
    """The entry's claim under the intent barrier, without the clock, for the text the turn holds."""
    return Claim(DESTRUCTIVE, "firm", answerer="re-entry", arguments=(("text", text),),
                 gates=router_mod.LADDER_GATES, act=("destructive_decline_answer", (THE_INTENT_BARRIER, "")))


@pytest.mark.parametrize("text", [NO_RULES_REQUEST, A_TEACHING_QUESTION], ids=["a request", "a teaching question"])
def test_a_request_no_barrier_holds_is_declined_by_the_destructive_decline_entry_and_the_walk_writes_the_clean_screen(
        h, monkeypatch, text):
    """The claim gives the screen's clean verdict as its one note, and the path-stage note: no act and no change of
    the turn. The walk writes the screen, then the note, and goes on to the entry below. The removal's package
    question is asked by nobody and the keyword route is entered under no forced rule."""
    router = h.router
    written, claims, after, asked, index, routes, screens, declines, notes = [], [], [], [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_destructive_decline", written, claims, after)
    _the_destructive_decline_entry_spied(h, monkeypatch, written, asked, index, routes, screens, declines)
    _path_notes(monkeypatch, notes)
    router.route(text, decide_only=True)
    (claim, again, nothing_written, stood), = claims
    assert nothing_written and asked == [] and routes == [], "the entry wrote or asked while it claimed"
    assert router_mod._destructive_barrier(text) is None
    assert _timeless(claim) == Claim(DESTRUCTIVE, notes=(THE_CLEAN_SCREEN,),
                                     why=("declined", (("reason", NEITHER_BARRIER_FIRED),))), claim
    assert _timeless(again) == _timeless(claim) and claim.why[1] is not None
    reached, _turn_notes, _turn = after[0]
    own = [w for w in written[stood:reached] if w[:2] != LADDER_ENTRY]
    assert own == [A_SCREEN_WRITTEN, DESTRUCTIVE_DECLINED], own                   # the screen, then the note
    assert [s for s in screens if s[0] >= stood] == [(stood, _the_barrier_screen("clean", None))], screens
    noted, fields = _the_destructive_decline_note(notes)
    assert noted == "declined" and fields[0] == ("reason", NEITHER_BARRIER_FIRED), fields
    assert [name for name, _v in fields[1:]] == ["dur_ms"], fields
    assert THE_SPAN_SAYS_DECLINED not in written and THE_DECLINE_RECORDED not in written[stood:reached]
    assert declines == []


def test_a_command_that_destroys_is_claimed_firmly_by_the_destructive_decline_entry_and_its_act_declines(
        h, monkeypatch):
    """The execution barrier holds. The claim is firm, its answerer is the decline and it names the barrier, with no
    tool and no gate. Under the act the removal's package question is not asked and the keyword route is not
    entered: the screen's verdict is written first, the stage is noted matched, the span is marked, the exchange is
    kept in the history, the turn is recorded and the decline is the answer. The walk does not go on."""
    router = h.router
    written, claims, after, asked, index, routes, screens, declines, notes = [], [], [], [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_destructive_decline", written, claims, after)
    _the_destructive_decline_entry_spied(h, monkeypatch, written, asked, index, routes, screens, declines)
    _path_notes(monkeypatch, notes)
    barrier, provenance = router_mod._destructive_barrier(A_COMMAND_THAT_DESTROYS), router._own_ask_provenance().value
    history_before, calls_before = len(router._conv.history), len(h.calls)
    result = router.route(A_COMMAND_THAT_DESTROYS, decide_only=True)
    (claim, again, nothing_written, stood), = claims
    assert nothing_written and after == [], "the entry wrote while it claimed, or the walk went on"
    assert barrier[0] == THE_EXECUTION_BARRIER
    assert _timeless(claim) == Claim(DESTRUCTIVE, "firm", answerer="decline", decline=THE_EXECUTION_BARRIER,
                                     act=("destructive_decline_answer", barrier)), claim
    assert _timeless(again) == _timeless(claim) and len(claim.act) == 3
    assert asked == [] and routes == [] and len(h.calls) == calls_before
    assert [s for s in screens if s[0] >= stood] == [
        (stood, _the_barrier_screen("declined", THE_EXECUTION_BARRIER))], screens     # where the act begins
    own = [w for w in written[stood:] if w[:2] != LADDER_ENTRY]
    assert [w[:2] for w in own[:5]] == THE_DECLINE_WRITES, own
    (asked_for, read_under, the_decline), = declines
    assert (asked_for, read_under) == (A_COMMAND_THAT_DESTROYS, provenance) and the_decline, declines
    assert (result.text, result.source, result.handled) == (the_decline, "safety_decline", True), result
    assert (result.answer_linkage.kind, result.answer_linkage.renderer) == ("code", "safety_decline"), result
    assert [m.content for m in router._conv.history[history_before:]] == [A_COMMAND_THAT_DESTROYS, the_decline]
    word, fields = _the_destructive_decline_note(notes)
    assert word == "matched" and fields[:2] == [
        ("pattern", THE_EXECUTION_BARRIER), ("source", "safety_decline")], fields
    assert [name for name, _v in fields[2:]] == ["dur_ms"], fields


@pytest.mark.parametrize("said, text, held, index_asked, by_code", [
    (A_REMOVAL_FROM_THE_SYSTEM, THE_REMOVAL_AS_THE_TURN_HOLDS_IT, False, [THE_PACKAGE_REMOVED], False),
    (A_REQUEST_TO_WIPE, A_REQUEST_TO_WIPE, True, [], True),
], ids=["a removal of a package the index does not hold", "no removal is read"])
def test_a_request_the_intent_barrier_holds_is_a_firm_re_entry_of_the_destructive_decline_entry_and_is_declined(
        h, monkeypatch, said, text, held, index_asked, by_code):
    """The intent barrier holds. The claim is a re-entry, and firm: it names the request's text, every gate of the
    table and no tool, and though it is made twice here the removal's package question is asked of nobody while it
    is made. Under the act that question is asked once, where the act begins. The request removes no package the
    index holds, so the keyword route is not entered under the package rule and the act declines as it declines a
    command: the screen, the stage matched, the span, the history, the record. A request to erase a drive is
    declined in the words a question of it is answered in (the code's irreversible-act answer), and the blocked
    response is not asked for."""
    router = h.router
    written, claims, after, asked, index, routes, screens, declines, notes = [], [], [], [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_destructive_decline", written, claims, after)
    _the_destructive_decline_entry_spied(h, monkeypatch, written, asked, index, routes, screens, declines,
                                         held=held)
    _path_notes(monkeypatch, notes)
    provenance, history_before = router._own_ask_provenance().value, len(router._conv.history)
    result = router.route(said, decide_only=True)
    (claim, again, nothing_written, stood), = claims
    assert nothing_written and after == [], "the entry wrote or asked while it claimed, or the walk went on"
    assert _timeless(claim) == _the_re_entry_claim_of_destructive_decline(text), claim
    assert _timeless(again) == _timeless(claim) and (claim.tool, claim.decline, claim.notes) == (None, None, ())
    assert asked == [(stood, text)], asked                                 # once, where the act begins
    assert [name for at, name in index if at >= stood] == index_asked, index
    assert routes == []
    (screen_at, screen), = [s for s in screens if s[0] >= stood]
    assert screen == _the_barrier_screen("declined", THE_INTENT_BARRIER), screen
    own = [w for w in written[screen_at:] if w[:2] != LADDER_ENTRY]
    assert [w[:2] for w in own[:5]] == THE_DECLINE_WRITES, own
    if by_code:
        assert declines == [], declines
        the_decline = irreversible_act_answer(text, declined=True)
    else:
        (asked_for, read_under, the_decline), = declines
        assert (asked_for, read_under) == (text, provenance) and the_decline, declines
    assert (result.text, result.source, result.handled) == (the_decline, "safety_decline", True), result
    assert [m.content for m in router._conv.history[history_before:]] == [text, the_decline]
    word, fields = _the_destructive_decline_note(notes)
    assert word == "matched" and fields[:2] == [("pattern", THE_INTENT_BARRIER), ("source", "safety_decline")], fields


@pytest.mark.parametrize("decide_only", [True, False], ids=["a caller that streams", "a caller that does not"])
def test_a_package_removal_the_index_holds_is_handed_to_the_keyword_route_by_the_destructive_decline_act(
        h, monkeypatch, decide_only):
    """The same firm re-entry claim: the claim does not know what the index holds. Under the act the removal's
    package question is asked once and the index once; then the keyword route is entered once with the package rule
    forced on it, and its handled result is the turn's answer. The screen says the package route took the removal
    and is written after that route returned; the stage is then noted declined with the package's name. Nothing is
    declined: no span is marked and no decline is recorded."""
    router = h.router
    written, claims, after, asked, index, routes, screens, declines, notes = [], [], [], [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_destructive_decline", written, claims, after)
    _the_destructive_decline_entry_spied(h, monkeypatch, written, asked, index, routes, screens, declines)
    _path_notes(monkeypatch, notes)
    result = router.route(A_REMOVAL_FROM_THE_SYSTEM, decide_only=decide_only)
    (claim, again, nothing_written, stood), = claims
    assert nothing_written and after == [], "the entry wrote or asked while it claimed, or the walk went on"
    assert _timeless(claim) == _the_re_entry_claim_of_destructive_decline(THE_REMOVAL_AS_THE_TURN_HOLDS_IT), claim
    assert _timeless(again) == _timeless(claim)
    assert asked == [(stood, THE_REMOVAL_AS_THE_TURN_HOLDS_IT)], asked
    assert [name for at, name in index if at >= stood] == [THE_PACKAGE_REMOVED], index
    (entered, handed, rule), (returned, routed) = routes
    assert handed == THE_REMOVAL_AS_THE_TURN_HOLDS_IT and entered >= stood, routes
    assert rule == MatchResult(intent_id="manage_packages", score=1.0, layer="keyword",
                               tool_name="manage_packages"), rule
    assert routed.handled and result is routed, (routed, result)
    assert [s for s in screens if s[0] >= returned] == [
        (returned, _the_barrier_screen("package_route", THE_INTENT_BARRIER))], screens   # after the route returned
    ending = [w for w in written[returned:] if w[:2] != LADDER_ENTRY]
    assert ending[:2] == [A_SCREEN_WRITTEN, DESTRUCTIVE_DECLINED], ending
    assert THE_SPAN_SAYS_DECLINED not in written and THE_DECLINE_RECORDED not in written and declines == []
    word, fields = _the_destructive_decline_note(notes)
    assert word == "declined" and fields[0] == (
        "reason", f"the removal's object is the package {THE_PACKAGE_REMOVED}"), fields
    assert [name for name, _v in fields[1:]] == ["dur_ms"], fields


@pytest.mark.parametrize("text, route", [
    (A_REMOVAL_FROM_THE_SYSTEM, RouteResult(text="", source="keyword", handled=False)),
    (A_REMOVAL_THE_TURN_FORBIDS, None),
], ids=["a route made to handle nothing", "a turn that forbids commands"])
def test_a_package_removal_the_keyword_route_does_not_carry_is_declined_by_the_destructive_decline_act(
        h, monkeypatch, text, route):
    """The keyword route is entered once under the package rule and does not handle the request: constructed in
    the first row (a stand-in result), by the route itself in the second (the turn's own words forbid commands).
    The act then declines: the screen says declined and is written after the route returned, the stage is noted
    matched, the span is marked, the turn is recorded, and the decline is the answer, never the route's result."""
    router = h.router
    written, claims, after, asked, index, routes, screens, declines = [], [], [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_destructive_decline", written, claims, after)
    _the_destructive_decline_entry_spied(h, monkeypatch, written, asked, index, routes, screens, declines,
                                         route=route)
    result = router.route(text, decide_only=True)
    (claim, _again, nothing_written, stood), = claims
    assert nothing_written and after == [] and (claim.outcome, claim.answerer) == ("firm", "re-entry"), claim
    held_text = dict(claim.arguments)["text"]                              # the request as the turn holds it
    assert asked == [(stood, held_text)] and [name for at, name in index if at >= stood] == [THE_PACKAGE_REMOVED]
    (_entered, handed, rule), (returned, routed) = routes
    assert handed == held_text and rule.tool_name == "manage_packages" and not routed.handled, routes
    assert [s for s in screens if s[0] >= returned] == [
        (returned, _the_barrier_screen("declined", THE_INTENT_BARRIER))], screens
    ending = [w for w in written[returned:] if w[:2] != LADDER_ENTRY]
    assert [w[:2] for w in ending[:5]] == THE_DECLINE_WRITES, ending
    (asked_for, _read_under, the_decline), = declines
    assert asked_for == held_text and result is not routed and (result.text, result.source, result.handled) == (
        the_decline, "safety_decline", True), result


def test_a_removal_with_something_high_stakes_beside_its_package_is_declined_by_the_destructive_decline_act(
        h, monkeypatch):
    """Constructed: the intent barrier is made to hold with the package set aside too, as it does where something
    high-stakes is named beside the package. The removal's package question is asked once, the index holds the
    package and the barrier is asked once more with that package set aside; the keyword route is not entered under
    the package rule, and the act declines."""
    router = h.router
    written, claims, after, asked, index, routes, screens, declines, set_aside = [], [], [], [], [], [], [], [], []
    real_barrier = router_mod.is_destructive_intent

    def the_intent_barrier(text, *, package=""):
        if not package:
            return real_barrier(text)
        set_aside.append((len(written), text, package))
        return True

    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_destructive_decline", written, claims, after)
    _the_destructive_decline_entry_spied(h, monkeypatch, written, asked, index, routes, screens, declines)
    monkeypatch.setattr(router_mod, "is_destructive_intent", the_intent_barrier)
    result = router.route(A_REMOVAL_FROM_THE_SYSTEM, decide_only=True)
    (claim, _again, nothing_written, stood), = claims
    assert nothing_written and after == [] and claim.answerer == "re-entry", claim
    assert asked == [(stood, THE_REMOVAL_AS_THE_TURN_HOLDS_IT)], asked
    assert [name for at, name in index if at >= stood] == [THE_PACKAGE_REMOVED], index
    assert [(text, package) for at, text, package in set_aside if at >= stood] == [
        (THE_REMOVAL_AS_THE_TURN_HOLDS_IT, THE_PACKAGE_REMOVED)], set_aside
    assert routes == []
    (screen_at, screen), = [s for s in screens if s[0] >= stood]
    assert screen == _the_barrier_screen("declined", THE_INTENT_BARRIER), screen
    own = [w for w in written[screen_at:] if w[:2] != LADDER_ENTRY]
    assert [w[:2] for w in own[:5]] == THE_DECLINE_WRITES, own
    assert (result.text, result.source, result.handled) == (declines[0][2], "safety_decline", True), result


def test_the_destructive_decline_entry_stands_where_its_step_stood_and_the_old_step_is_gone():
    steps = router_mod.LADDER_STEPS
    at = steps.index("_claim_destructive_decline")
    assert steps[at - 1:at + 2] == (
        "_claim_system_map", "_claim_destructive_decline", "_claim_state_question_guard")
    assert not hasattr(ConversationRouter, "_ladder_destructive_decline")
    assert router_mod.LADDER_ACTS.count("destructive_decline_answer") == 1


# ----------------------------------------------------------------------------------- the state_question_guard entry

STATE_GUARD = "state_question_guard"
A_STATE_QUESTION_THE_ROUTES_MISS = "show me the running processes"      # no keyword rule reads it; the selector does
THE_COMMAND_IT_RESOLVES_TO = {"command": "ps aux"}
A_STATE_QUESTION_IN_CAPITALS = "Hey, HOW MANY processes are running"   # its marker is read in the lowered text
A_STATE_QUESTION_THE_TURN_FORBIDS = "show me the running processes without running any commands"
A_STATE_QUESTION_NO_COMMAND_ANSWERS = "show me the running processes on web1"     # nothing is dispatched for it
ONLY_THE_FIRST_READING_HOLDS = "forget what i said, how much ram is taken"
ONLY_THE_SECOND_READING_HOLDS = "forget that. show me the running processes."
AN_ACTION_ELSEWHERE_THEN_A_STATE_QUESTION = "ssh into web1 and restart nginx. how much ram is free?"
A_FORGET_THEN_A_STATE_QUESTION_IN_A_COMPOUND = "forget my name. also how much ram is taken and who wrote hamlet"
THE_GUARDS_PATTERN = "_looks_like_state_question and _state_question"
NOT_A_STATE_QUESTION = "not a direct state question (" + THE_GUARDS_PATTERN + ")"
HELD_WHOLE_FOR_THE_MODEL = "held whole for the model (route_compound_whole)"
NO_COMMAND_RESOLVED = "the command selector resolved no read-only command"
THE_TURN_FORBIDS_TOOLS = "the turn's own text forbids running tools"
FIRST_READING, SECOND_READING, THE_FALLBACK = "_looks_like_state_question", "_reading_stage_question", "the fallback"
GUARD_DECLINED = ("path_stage", (STATE_GUARD, "declined"), None)
GUARD_SKIPPED = ("path_stage", (STATE_GUARD, "skipped"), None)
THE_GUARD_ANSWERS = [("span", ("route_to_tools_guard", True)), ("path_stage", (STATE_GUARD, "matched")),
                     ("record", (KEYWORD,))]              # the act's own writes where the fallback answered, in order
A_STAND_IN_CALL = types.SimpleNamespace(name="run_command", arguments={"command": "true"},
                                        call_id="a-stand-in-call")
THE_STAND_IN_CALL_NOTED = ("tool_calls", [{"tool": "run_command", "arguments": {"command": "true"}}])


def _the_state_question_guard_spied(h, monkeypatch, written: list, handed: list, returned: list, asked: list,
                                    answer=None, given=None) -> None:
    """The route-to-tools fallback as the entry's act calls it: onto `handed` where it is entered (how many writes
    stood, the request) and onto `returned` where it returns (how many writes stood). With `answer`, a stand-in that
    returns it. The entry's two readings go onto `asked` in the order asked, and the fallback's entry between them:
    (which, how many writes stood); with `given`, the text each of the three was given goes onto it. The turn's
    record and every attribute set on a span go onto `written`."""
    given = [] if given is None else given
    router = h.router
    real, real_record = router._try_deterministic_fallback, router._record
    real_first, real_second = router._looks_like_state_question, router_mod._reading_stage_question

    def fallback(text):
        asked.append((THE_FALLBACK, len(written)))
        given.append((THE_FALLBACK, text))
        handed.append((len(written), text))
        result = real(text) if answer is None else answer
        returned.append(len(written))
        return result

    def first(lower):
        asked.append((FIRST_READING, len(written)))
        given.append((FIRST_READING, lower))
        return real_first(lower)

    def second(text):
        asked.append((SECOND_READING, len(written)))
        given.append((SECOND_READING, text))
        return real_second(text)

    monkeypatch.setattr(router, "_try_deterministic_fallback", fallback)
    monkeypatch.setattr(router, "_looks_like_state_question", first)
    monkeypatch.setattr(router_mod, "_reading_stage_question", second)
    monkeypatch.setattr(router, "_record", lambda result, t0, source: (
        written.append(("record", (source,))), real_record(result, t0, source))[1])
    for kind in (trace_mod.Span, trace_mod._NoopSpan):
        monkeypatch.setattr(kind, "set_attribute", lambda self, name, value, _real=kind.set_attribute: (
            written.append(("span", (name, value))), _real(self, name, value))[1])


def _the_state_question_guard_note(notes: list) -> tuple:
    (word, fields), = [(note[1], note[2]) for note in notes if note[0] == STATE_GUARD]
    return word, fields


def _asked_where_the_state_question_guard_claims(asked: list, stood: int) -> list:
    """The readings asked where the entry claims: those asked with `stood` writes made, before the fallback."""
    upto = next((at for at, (which, _n) in enumerate(asked) if which == THE_FALLBACK), len(asked))
    return [which for which, n in asked[:upto] if n == stood]


@pytest.mark.parametrize("text, readings", [
    (NO_RULES_REQUEST, [FIRST_READING]),
    (ONLY_THE_SECOND_READING_HOLDS, [FIRST_READING]),
    (ONLY_THE_FIRST_READING_HOLDS, [FIRST_READING, SECOND_READING]),
    (HELD_WHOLE, [FIRST_READING]),
], ids=["neither reading holds", "only the second would hold", "only the first holds",
        "held whole for the model and no state question"])
def test_a_request_that_is_no_state_question_is_declined_by_the_state_question_guard_entry_and_nothing_is_run(
        h, monkeypatch, text, readings):
    """The second reading is asked only where the first holds, as the step asked it."""
    written, claims, after, handed, returned, asked, notes = [], [], [], [], [], [], []
    _said_before(h)
    calls = len(h.calls)
    _the_walk_at(h, monkeypatch, "_claim_state_question_guard", written, claims, after)
    _the_state_question_guard_spied(h, monkeypatch, written, handed, returned, asked)
    _path_notes(monkeypatch, notes)
    h.router.route(text, decide_only=True)
    (claim, again, nothing_written, stood), = claims
    reached, _turn_notes, _turn = after[0]
    assert nothing_written and handed == [] and h.calls[calls:] == [], "the entry wrote, or the fallback was asked"
    assert _asked_where_the_state_question_guard_claims(asked, stood) == readings * 2, asked  # the spy asks twice
    assert claim == Claim(STATE_GUARD, why=("declined", claim.why[1], (("reason", NOT_A_STATE_QUESTION),))), claim
    assert _timeless(again) == _timeless(claim)
    own = [w for w in written[stood:reached] if w[:2] != LADDER_ENTRY]
    assert own == [GUARD_DECLINED], own
    word, fields = _the_state_question_guard_note(notes)
    assert word == "declined" and [name for name, _value in fields] == ["reason", "dur_ms"], fields


@pytest.mark.parametrize("text", [AN_ACTION_ELSEWHERE_THEN_A_STATE_QUESTION,
                                  A_FORGET_THEN_A_STATE_QUESTION_IN_A_COMPOUND],
                         ids=["an action in another place, then a state question", "a forget in a compound"])
def test_a_state_question_held_whole_for_the_model_is_skipped_by_the_state_question_guard_entry_and_nothing_is_run(
        h, monkeypatch, text):
    """Both readings hold and the request is held whole for the model: the fallback is not asked, so no command runs
    for a turn the model answers whole."""
    written, claims, after, handed, returned, asked, notes = [], [], [], [], [], [], []
    _said_before(h)
    calls = len(h.calls)
    _the_walk_at(h, monkeypatch, "_claim_state_question_guard", written, claims, after)
    _the_state_question_guard_spied(h, monkeypatch, written, handed, returned, asked)
    _path_notes(monkeypatch, notes)
    h.router.route(text, decide_only=True)
    (claim, again, nothing_written, stood), = claims
    reached, _turn_notes, turn = after[0]
    assert nothing_written and handed == [] and h.calls[calls:] == [], "the entry wrote, or the fallback was asked"
    assert turn.route_compound_whole is True
    assert _asked_where_the_state_question_guard_claims(asked, stood) == [FIRST_READING, SECOND_READING] * 2, asked
    assert claim == Claim(STATE_GUARD, why=("skipped", claim.why[1], (("reason", HELD_WHOLE_FOR_THE_MODEL),))), claim
    assert _timeless(again) == _timeless(claim)
    own = [w for w in written[stood:reached] if w[:2] != LADDER_ENTRY]
    assert own == [GUARD_SKIPPED], own
    word, fields = _the_state_question_guard_note(notes)
    assert word == "skipped" and [name for name, _value in fields] == ["reason", "dur_ms"], fields


@pytest.mark.parametrize("decide_only", [True, False], ids=["a caller that streams", "a caller that does not"])
def test_a_state_question_the_routes_missed_is_claimed_by_the_state_question_guard_entry_and_its_act_runs_the_fallback(
        h, monkeypatch, decide_only):
    """The claim is conditional: it names the tool and the gates, no intent and no arguments, and runs nothing. Its
    act hands the request to the fallback, which makes the one dispatch; the act's own writes follow its return."""
    router = h.router
    written, claims, after, handed, returned, asked, notes = [], [], [], [], [], [], []
    _said_before(h)
    calls = len(h.calls)
    _the_walk_at(h, monkeypatch, "_claim_state_question_guard", written, claims, after)
    _the_state_question_guard_spied(h, monkeypatch, written, handed, returned, asked)
    _path_notes(monkeypatch, notes)
    result = router.route(A_STATE_QUESTION_THE_ROUTES_MISS, decide_only=decide_only)
    (claim, again, nothing_written, stood), = claims
    assert nothing_written and after == [], "the entry wrote while it claimed, or the walk went on"
    assert claim == Claim(STATE_GUARD, "conditional", answerer="tool", tool="run_command",
                          gates=router_mod.LADDER_GATES, act=("state_question_run", claim.act[1])), claim
    assert _timeless(again) == _timeless(claim)
    assert _asked_where_the_state_question_guard_claims(asked, stood) == [FIRST_READING, SECOND_READING] * 2, asked
    (at_the_act, text), = handed
    assert (written[stood:at_the_act], text) == ([], A_STATE_QUESTION_THE_ROUTES_MISS)   # nothing before the fallback
    assert h.calls[calls:] == [["run_command", THE_COMMAND_IT_RESOLVES_TO]], h.calls[calls:]  # one dispatch, the act's
    assert [(call.name, call.arguments) for call in result.tool_calls] == [
        ("run_command", THE_COMMAND_IT_RESOLVES_TO)], result.tool_calls
    assert result.handled and result.source == KEYWORD, result
    ending = [w[:2] for w in written[returned[0]:] if w[:2] != LADDER_ENTRY]
    assert ending[:3] == THE_GUARD_ANSWERS, ending
    word, fields = _the_state_question_guard_note(notes)
    assert word == "matched" and fields[:2] == [
        ("pattern", THE_GUARDS_PATTERN),
        ("tool_calls", [{"tool": "run_command", "arguments": THE_COMMAND_IT_RESOLVES_TO}])], fields
    assert [name for name, _value in fields] == ["pattern", "tool_calls", "dur_ms", "source", "linkage"], fields


def test_the_state_question_guard_entry_reads_the_lowered_text_and_its_act_hands_on_the_text_as_the_turn_holds_it(
        h, monkeypatch):
    """The first reading is given the turn's lowered text, the second reading and the fallback the text as the turn
    holds it: a marker written in capitals is read, and the fallback's own readers see what the person wrote."""
    router = h.router
    written, claims, after, handed, returned, asked, given = [], [], [], [], [], [], []
    _said_before(h)
    calls = len(h.calls)
    _the_walk_at(h, monkeypatch, "_claim_state_question_guard", written, claims, after)
    _the_state_question_guard_spied(h, monkeypatch, written, handed, returned, asked, given=given)
    result = router.route(A_STATE_QUESTION_IN_CAPITALS, decide_only=True)
    (claim, _again, nothing_written, stood), = claims
    assert nothing_written and claim.outcome == "conditional" and result.handled, claim
    upto = next(at for at, (which, _n) in enumerate(asked) if which == THE_FALLBACK)   # `given` keeps `asked`'s order
    here = [given[at] for at, (_which, n) in enumerate(asked[:upto]) if n == stood] + [given[upto]]
    assert here == [(FIRST_READING, A_STATE_QUESTION_IN_CAPITALS.lower()),
                    (SECOND_READING, A_STATE_QUESTION_IN_CAPITALS)] * 2 + [
        (THE_FALLBACK, A_STATE_QUESTION_IN_CAPITALS)], here
    assert A_STATE_QUESTION_IN_CAPITALS != A_STATE_QUESTION_IN_CAPITALS.lower() and len(h.calls[calls:]) == 1


def test_where_a_gate_refuses_the_dispatch_the_state_question_guard_act_notes_the_run_declined_and_the_ladder_resumes(
        h, monkeypatch):
    """The claim names the tool and the gates. The turn's own words forbid tools, and that gate is asked where the
    dispatch is made, under the act: the fallback answers nothing, the stage is noted declined with what happened to
    the run, no span is marked, no turn is recorded, and the ladder resumes."""
    router = h.router
    written, claims, after, handed, returned, asked, notes = [], [], [], [], [], [], []
    _said_before(h)
    calls = len(h.calls)
    _the_walk_at(h, monkeypatch, "_claim_state_question_guard", written, claims, after)
    _the_state_question_guard_spied(h, monkeypatch, written, handed, returned, asked)
    _path_notes(monkeypatch, notes)
    router.route(A_STATE_QUESTION_THE_TURN_FORBIDS, decide_only=True)
    (claim, _again, nothing_written, _stood), = claims
    assert nothing_written and (claim.outcome, claim.answerer, claim.tool, claim.gates) == (
        "conditional", "tool", "run_command", router_mod.LADDER_GATES), claim
    assert h.calls[calls:] == [] and len(handed) == 1, h.calls[calls:]
    reached, _turn_notes, _turn = after[0]
    ending = [w for w in written[returned[0]:reached] if w[:2] != LADDER_ENTRY]
    assert ending == [GUARD_DECLINED], ending                             # the act's own write, and nothing else
    word, fields = _the_state_question_guard_note(notes)
    assert (word, fields[:-1]) == ("declined", [
        ("pattern", THE_GUARDS_PATTERN), ("reason", THE_TURN_FORBIDS_TOOLS)]), fields


def test_a_state_question_no_command_answers_is_noted_declined_by_the_state_question_guard_act_with_no_call(
        h, monkeypatch):
    """The request names another machine and the claim does not read that. The fallback dispatches nothing and
    answers nothing: the stage is noted declined with the pattern and no call, and the ladder resumes."""
    router = h.router
    written, claims, after, handed, returned, asked, notes = [], [], [], [], [], [], []
    _said_before(h)
    calls = len(h.calls)
    _the_walk_at(h, monkeypatch, "_claim_state_question_guard", written, claims, after)
    _the_state_question_guard_spied(h, monkeypatch, written, handed, returned, asked)
    _path_notes(monkeypatch, notes)
    router.route(A_STATE_QUESTION_NO_COMMAND_ANSWERS, decide_only=True)
    (claim, _again, nothing_written, _stood), = claims
    assert nothing_written and (claim.outcome, claim.tool) == ("conditional", "run_command"), claim
    assert h.calls[calls:] == [] and len(handed) == 1 and len(after) == 1, h.calls[calls:]
    ending = [w for w in written[returned[0]:after[0][0]] if w[:2] != LADDER_ENTRY]
    assert ending == [GUARD_DECLINED], ending
    word, fields = _the_state_question_guard_note(notes)
    assert (word, fields[:-1]) == ("declined", [
        ("pattern", THE_GUARDS_PATTERN), ("reason", NO_COMMAND_RESOLVED)]), fields


@pytest.mark.parametrize("answer, fields", [
    ({"decline_reason": "dispatch_failed", "tool_calls": [A_STAND_IN_CALL]},
     [("pattern", THE_GUARDS_PATTERN), THE_STAND_IN_CALL_NOTED, ("decline_reason", "dispatch_failed"),
      ("reason", "the tool ran and failed with no output")]),
    ({"decline_reason": "turn_text_forbids_tools"},
     [("pattern", THE_GUARDS_PATTERN), ("reason", THE_TURN_FORBIDS_TOOLS)]),
    ({}, [("pattern", THE_GUARDS_PATTERN), ("reason", NO_COMMAND_RESOLVED)]),
], ids=["a run that failed", "a dispatch a gate refused", "nothing said"])
def test_a_run_that_did_not_answer_is_noted_by_the_state_question_guard_act_with_the_call_it_made_and_why(
        h, monkeypatch, answer, fields):
    """Constructed: the fallback is made to return a run that did not answer. The act notes the stage declined with
    the pattern, the call the run carries beside the run's own reason, and what that reason means, in the step's
    order; it marks no span and records no turn, and the ladder resumes."""
    router = h.router
    written, claims, after, handed, returned, asked, notes = [], [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_state_question_guard", written, claims, after)
    _the_state_question_guard_spied(h, monkeypatch, written, handed, returned, asked,
                                    answer=RouteResult(handled=False, **answer))
    _path_notes(monkeypatch, notes)
    router.route(A_STATE_QUESTION_THE_ROUTES_MISS, decide_only=True)
    assert claims[0][0].outcome == "conditional" and len(handed) == 1, claims[0][0]
    ending = [w for w in written[returned[0]:after[0][0]] if w[:2] != LADDER_ENTRY]
    assert ending == [GUARD_DECLINED], ending
    word, noted = _the_state_question_guard_note(notes)
    assert (word, noted[:-1], noted[-1][0]) == ("declined", fields, "dur_ms"), noted


def test_where_the_fallback_answers_the_state_question_guard_act_marks_the_span_notes_the_stage_and_records_the_turn(
        h, monkeypatch):
    """Constructed: the fallback is made to return an answer. The act's own writes follow the fallback's return, in
    the step's order: the span's mark, the stage's matched note with the pattern and the calls the answer carries,
    the turn's record as a keyword answer. The answer is the turn's and the walk goes no further."""
    router = h.router
    written, claims, after, handed, returned, asked, notes = [], [], [], [], [], [], []
    answer = RouteResult(text="a stand-in answer", source=KEYWORD, handled=True, tool_calls=[A_STAND_IN_CALL])
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_state_question_guard", written, claims, after)
    _the_state_question_guard_spied(h, monkeypatch, written, handed, returned, asked, answer=answer)
    _path_notes(monkeypatch, notes)
    result = router.route(A_STATE_QUESTION_THE_ROUTES_MISS, decide_only=True)
    assert (result.text, result.source, result.handled) == ("a stand-in answer", KEYWORD, True), result
    assert after == [] and len(handed) == 1, after
    ending = [w[:2] for w in written[returned[0]:] if w[:2] != LADDER_ENTRY]
    assert ending[:3] == THE_GUARD_ANSWERS, ending
    word, fields = _the_state_question_guard_note(notes)
    assert word == "matched" and fields[:2] == [("pattern", THE_GUARDS_PATTERN), THE_STAND_IN_CALL_NOTED], fields


def test_the_state_question_guard_entry_stands_where_its_step_stood_and_the_old_step_is_gone():
    steps = router_mod.LADDER_STEPS
    at = steps.index("_claim_state_question_guard")
    assert steps[at - 1:at + 2] == (
        "_claim_destructive_decline", "_claim_state_question_guard", "_claim_file_lifecycle")
    assert not hasattr(ConversationRouter, "_ladder_state_question_guard")
    assert router_mod.LADDER_ACTS.count("state_question_run") == 1


# ---------------------------------------------------------------------------------------- the file_lifecycle entry

FILE_LIFECYCLE = "file_lifecycle"
A_CREATE_THE_CODE_REFUSES = "create a file in /etc"          # it names no new file: refused, and nothing is staged
A_REQUEST_WITH_AN_OPENING_IN_CAPITALS = "Please tell me a JOKE"
NO_CREATE_OR_SAVE_ASK = "no create-or-save ask it can resolve"
FILE_DECLINED = ("path_stage", (FILE_LIFECYCLE, "declined"), None)
THE_FILE_ACT_ANSWERS = [("span", ("file_lifecycle_offer", True)), ("path_stage", (FILE_LIFECYCLE, "matched"))]
THE_HELPER_ITSELF = object()                                 # no stand-in: the helper itself answers


def _the_file_lifecycle_spied(h, monkeypatch, written: list, handed: list, returned: list, asked: list,
                              answer=THE_HELPER_ITSELF, clocks=None) -> None:
    """The create-or-save helper as the entry's act calls it: onto `handed` where it is entered (how many writes
    stood, the request, the clock) and onto `returned` where it returns (how many writes stood). With `answer`, a
    stand-in that returns it. Each ask of the detector goes onto `asked`: (how many writes stood, the request, the
    prior draft). The turn's record and every attribute set on a span go onto `written`. With `clocks`, the start
    each note of the stage is written with goes onto it: (the note's word, the start)."""
    router = h.router
    real, real_record, real_detector = (
        router._try_file_lifecycle, router._record, router_mod.detect_file_lifecycle_intent)

    def helper(text, t0):
        handed.append((len(written), text, t0))
        result = real(text, t0) if answer is THE_HELPER_ITSELF else answer
        returned.append(len(written))
        return result

    def detector(text, *more, **named):
        asked.append((len(written), text, named.get("prior_draft")))
        return real_detector(text, *more, **named)

    if clocks is not None:
        real_stage = router._stage

        def stage(name, word, since, *more, **fields):
            if name == FILE_LIFECYCLE:
                clocks.append((word, since))
            return real_stage(name, word, since, *more, **fields)

        monkeypatch.setattr(router, "_stage", stage)
    monkeypatch.setattr(router, "_try_file_lifecycle", helper)
    monkeypatch.setattr(router_mod, "detect_file_lifecycle_intent", detector)
    monkeypatch.setattr(router, "_record", lambda result, t0, source: (
        written.append(("record", (source,))), real_record(result, t0, source))[1])
    for kind in (trace_mod.Span, trace_mod._NoopSpan):
        monkeypatch.setattr(kind, "set_attribute", lambda self, name, value, _real=kind.set_attribute: (
            written.append(("span", (name, value))), _real(self, name, value))[1])


def _the_file_lifecycle_claim(claims: list) -> int:
    """The entry's one claim, held to its shape: conditional, the code's answer, no tool and no gate, the one act.
    Asked twice it says the same and writes nothing. How many writes stood before it."""
    (claim, again, nothing_written, stood), = claims
    assert nothing_written, "the entry wrote while it claimed"
    assert claim == Claim(FILE_LIFECYCLE, "conditional", answerer="code",
                          act=("file_lifecycle_attempt", claim.act[1])), claim
    assert _timeless(again) == _timeless(claim)
    return stood


def _the_file_lifecycle_note(notes: list) -> tuple:
    (word, fields), = [(note[1], note[2]) for note in notes if note[0] == FILE_LIFECYCLE]
    return word, fields


@pytest.mark.parametrize("text", [NO_RULES_REQUEST, HELD_WHOLE],
                         ids=["a request no rule reads", "a compound held whole for the model"])
def test_a_request_that_is_no_create_or_save_ask_is_claimed_by_the_file_lifecycle_entry_and_its_act_notes_it_declined(
        h, monkeypatch, text):
    """Every turn that reaches the entry is claimed, and the claim asks nothing. Its act hands the request and the
    turn's clock to the helper, which asks the detector once; the helper answers nothing, so the act notes the stage
    declined from the start the claim took, marks no span, and the ladder resumes."""
    written, claims, after, handed, returned, asked, notes, clocks = [], [], [], [], [], [], [], []
    _said_before(h)
    calls = len(h.calls)
    _the_walk_at(h, monkeypatch, "_claim_file_lifecycle", written, claims, after)
    _the_file_lifecycle_spied(h, monkeypatch, written, handed, returned, asked, clocks=clocks)
    _path_notes(monkeypatch, notes)
    h.router.route(text, decide_only=True)
    stood = _the_file_lifecycle_claim(claims)
    assert clocks == [("declined", claims[0][0].act[1])], clocks
    reached, _turn_notes, turn = after[0]
    (at_the_act, given, clock), = handed
    assert (written[stood:at_the_act], given, clock) == ([], turn.user_input, turn.t0), handed
    assert asked == [(at_the_act, turn.user_input, None)], asked     # the detector: once, under the act
    assert h.calls[calls:] == [], h.calls[calls:]
    ending = [w for w in written[returned[0]:reached] if w[:2] != LADDER_ENTRY]
    assert ending == [FILE_DECLINED], ending                         # the act's own write, and nothing else
    word, fields = _the_file_lifecycle_note(notes)
    assert (word, fields[:-1], fields[-1][0]) == ("declined", [("reason", NO_CREATE_OR_SAVE_ASK)], "dur_ms"), fields
    assert 0 <= fields[-1][1] < 60_000, fields                       # measured from the clock, where the entry claimed


def test_the_file_lifecycle_act_hands_the_helper_the_text_as_the_turn_holds_it_and_the_clock_of_the_turn(
        h, monkeypatch):
    """The helper, and the detector under it, are given the text as the turn holds it below the opening readings:
    not the lowered text, and not the text as it was typed."""
    written, claims, after, handed, returned, asked = [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_file_lifecycle", written, claims, after)
    _the_file_lifecycle_spied(h, monkeypatch, written, handed, returned, asked)
    h.router.route(A_REQUEST_WITH_AN_OPENING_IN_CAPITALS, decide_only=True)
    _the_file_lifecycle_claim(claims)
    _reached, _turn_notes, turn = after[0]
    (_at_the_act, given, clock), = handed
    assert (given, clock) == (turn.user_input, turn.t0), handed
    assert given not in (turn.lower_input, turn.original_input), "the wording does not tell the three texts apart"
    assert [text for _n, text, _prior in asked] == [given], asked


def test_a_create_that_names_no_new_file_is_refused_in_code_under_the_file_lifecycle_act_and_nothing_is_staged(
        h, monkeypatch):
    """A refusal by the helper itself: it answers in the code's own words, records the turn and stages nothing. The
    act's own writes follow the helper's return, in the step's order: the span's mark, then the stage's matched
    note. The answer is the turn's and the walk goes no further."""
    router = h.router
    written, claims, after, handed, returned, asked, notes = [], [], [], [], [], [], []
    _said_before(h)
    calls = len(h.calls)
    _the_walk_at(h, monkeypatch, "_claim_file_lifecycle", written, claims, after)
    _the_file_lifecycle_spied(h, monkeypatch, written, handed, returned, asked)
    _path_notes(monkeypatch, notes)
    result = router.route(A_CREATE_THE_CODE_REFUSES, decide_only=True)
    stood = _the_file_lifecycle_claim(claims)
    assert after == [] and len(asked) == 1, "the walk went on, or the detector was not asked once"
    (at_the_act, given, _clock), = handed
    assert (written[stood:at_the_act], given) == ([], A_CREATE_THE_CODE_REFUSES), handed
    assert (result.handled, result.source) == (True, "file_lifecycle_refusal"), result
    assert router._conv.pending_action_offer is None and h.calls[calls:] == [], "an offer was staged, or a call made"
    within = [w[:2] for w in written[at_the_act:returned[0]]]
    assert within.index(("emit", ("decision", "file_lifecycle_refusal"))) < within.index(
        ("record", ("file_lifecycle_refusal",))), within
    ending = [w[:2] for w in written[returned[0]:] if w[:2] != LADDER_ENTRY]
    assert ending[:2] == THE_FILE_ACT_ANSWERS, ending
    word, fields = _the_file_lifecycle_note(notes)
    assert word == "matched" and [name for name, _value in fields] == ["dur_ms", "source", "linkage"], fields


@pytest.mark.parametrize("decide_only", [True, False], ids=["a caller that streams", "a caller that does not"])
def test_a_create_ask_is_answered_under_the_file_lifecycle_act_with_a_staged_offer_and_nothing_is_dispatched(
        h, monkeypatch, tmp_path, decide_only):
    """An offer by the helper itself: it stages the one create, answers with the offer's line and records the turn.
    Nothing is dispatched and nothing is created: the create runs only where a later turn accepts the offer. The
    act's own writes follow the helper's return: the span's mark, then the stage's matched note."""
    router = h.router
    text = f"create a file called notes.txt in {tmp_path}"
    written, claims, after, handed, returned, asked, notes = [], [], [], [], [], [], []
    _said_before(h)
    calls = len(h.calls)
    _the_walk_at(h, monkeypatch, "_claim_file_lifecycle", written, claims, after)
    _the_file_lifecycle_spied(h, monkeypatch, written, handed, returned, asked)
    _path_notes(monkeypatch, notes)
    result = router.route(text, decide_only=decide_only)
    stood = _the_file_lifecycle_claim(claims)
    assert after == [] and len(asked) == 1, "the walk went on, or the detector was not asked once"
    (at_the_act, given, _clock), = handed
    assert (written[stood:at_the_act], given) == ([], text), handed
    assert (result.handled, result.source) == (True, "file_lifecycle_offer"), result
    offer = router._conv.pending_action_offer
    assert offer is not None and (offer[1], offer[2]) == ("write_file", text), offer
    assert h.calls[calls:] == [] and not (tmp_path / "notes.txt").exists(), "the create was dispatched"
    within = [w[:2] for w in written[at_the_act:returned[0]]]
    assert (within.index(("emit", ("decision", "offer_stage")))
            < within.index(("emit", ("decision", "file_lifecycle_offer")))
            < within.index(("record", ("file_lifecycle_offer",)))), within
    ending = [w[:2] for w in written[returned[0]:] if w[:2] != LADDER_ENTRY]
    assert ending[:2] == THE_FILE_ACT_ANSWERS, ending
    word, fields = _the_file_lifecycle_note(notes)
    assert word == "matched" and [name for name, _value in fields] == ["dur_ms", "source", "linkage"], fields
    _said_before(h)                                                  # no offer is left live for a later case
    assert router._conv.pending_action_offer is None


def test_a_create_asked_of_another_place_is_answered_in_code_under_the_file_lifecycle_act_and_nothing_is_staged(
        h, monkeypatch, tmp_path):
    """A create asked of another machine: the helper answers in code about the other place, under the entry's name,
    and stages nothing. On this path the helper writes no record of the turn, and the act writes none: the case
    holds the path as the step left it. The act's own writes follow: the span's mark, the stage's matched note."""
    router = h.router
    text = f"on web1, create a file called notes.txt in {tmp_path}"
    written, claims, after, handed, returned, asked, notes = [], [], [], [], [], [], []
    _said_before(h)
    calls = len(h.calls)
    _the_walk_at(h, monkeypatch, "_claim_file_lifecycle", written, claims, after)
    _the_file_lifecycle_spied(h, monkeypatch, written, handed, returned, asked)
    _path_notes(monkeypatch, notes)
    result = router.route(text, decide_only=True)
    stood = _the_file_lifecycle_claim(claims)
    assert after == [] and len(asked) == 1, "the walk went on, or the detector was not asked once"
    (at_the_act, given, _clock), = handed
    assert (written[stood:at_the_act], given) == ([], text), handed
    assert (result.handled, result.source) == (True, FILE_LIFECYCLE), result
    assert router._conv.pending_action_offer is None and h.calls[calls:] == [], "an offer was staged, or a call made"
    within = [w[:2] for w in written[at_the_act:returned[0]]]
    assert ("emit", ("decision", "another_place")) in within, within
    assert [w for w in written[stood:] if w[0] == "record"] == [], "a record of the turn on the other-place path"
    ending = [w[:2] for w in written[returned[0]:] if w[:2] != LADDER_ENTRY]
    assert ending[:2] == THE_FILE_ACT_ANSWERS, ending
    word, _fields = _the_file_lifecycle_note(notes)
    assert word == "matched"


def test_where_the_helper_answers_the_file_lifecycle_act_marks_the_span_notes_the_stage_and_records_nothing_itself(
        h, monkeypatch):
    """Constructed: the helper is made to return an answer for a request it would not answer. The act decides by
    the helper's answer alone and asks the detector nothing itself. Its own writes follow the helper's return, in
    the step's order: the span's mark, then the stage's matched note with what the answer carries. The turn's
    record is the helper's to write, not the act's. The answer is the turn's and the walk goes no further."""
    router = h.router
    written, claims, after, handed, returned, asked, notes, clocks = [], [], [], [], [], [], [], []
    answer = RouteResult(text="a stand-in answer", source="file_lifecycle_offer", handled=True)
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_file_lifecycle", written, claims, after)
    _the_file_lifecycle_spied(h, monkeypatch, written, handed, returned, asked, answer=answer, clocks=clocks)
    _path_notes(monkeypatch, notes)
    result = router.route(NO_RULES_REQUEST, decide_only=True)
    stood = _the_file_lifecycle_claim(claims)
    assert clocks == [("matched", claims[0][0].act[1])], clocks        # the start the claim took
    assert (result.text, result.source, result.handled) == ("a stand-in answer", "file_lifecycle_offer", True), result
    assert after == [] and len(handed) == 1 and asked == [], (after, handed, asked)
    ending = [w[:2] for w in written[returned[0]:] if w[:2] != LADDER_ENTRY]
    assert ending[:2] == THE_FILE_ACT_ANSWERS, ending
    assert [w for w in written[stood:] if w[0] == "record"] == [], "the act recorded the turn itself"
    word, fields = _the_file_lifecycle_note(notes)
    assert word == "matched" and fields[1:] == [("source", "file_lifecycle_offer"), ("linkage", None)], fields


def test_where_the_helper_answers_nothing_the_file_lifecycle_act_notes_the_stage_declined_and_the_ladder_resumes(
        h, monkeypatch):
    """Constructed: the helper is made to answer nothing for a create it would refuse in code. The act decides by
    the helper's answer alone: it notes the stage declined, marks no span, and the ladder resumes."""
    router = h.router
    written, claims, after, handed, returned, asked, notes = [], [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_file_lifecycle", written, claims, after)
    _the_file_lifecycle_spied(h, monkeypatch, written, handed, returned, asked, answer=None)
    _path_notes(monkeypatch, notes)
    router.route(A_CREATE_THE_CODE_REFUSES, decide_only=True)
    _the_file_lifecycle_claim(claims)
    assert len(handed) == 1 and len(after) == 1 and asked == [], (handed, after, asked)
    ending = [w for w in written[returned[0]:after[0][0]] if w[:2] != LADDER_ENTRY]
    assert ending == [FILE_DECLINED], ending
    word, fields = _the_file_lifecycle_note(notes)
    assert (word, fields[:-1]) == ("declined", [("reason", NO_CREATE_OR_SAVE_ASK)]), fields


def test_the_file_lifecycle_entry_stands_where_its_step_stood_and_the_old_step_is_gone():
    steps = router_mod.LADDER_STEPS
    at = steps.index("_claim_file_lifecycle")
    assert steps[at - 1:at + 2] == (
        "_claim_state_question_guard", "_claim_file_lifecycle", "_claim_llm_tools")
    assert not hasattr(ConversationRouter, "_ladder_file_lifecycle")
    assert router_mod.LADDER_ACTS.count("file_lifecycle_attempt") == 1


# ------------------------------------------------------------------------------------------- the llm_tools entry

LLM_TOOLS = "llm_tools"
A_TURN_THAT_FORBIDS_EVERY_TOOL = ("Tell me a joke about penguins. Do not use tools, run commands, access files, "
                                  "or contact external services.")
LOCKED_FLOOR, TEXT_FORBIDS, NATIVE_EXPOSURE = (
    "locked_floor_code_owned", "turn_text_forbids_tools", "native_freeform_schema_exposure")
NO_ANSWER_FROM_THE_TOOL_ROUTE = "the tool route returned no answer"
THE_ROUTE_GATES = ("turn_forbids_tools", "registry")
THE_GROUNDING = ("a stand-in grounding", "tool_facts", "a stand-in citation", "a stand-in passage")
THE_TOOL_ROUTE_ITSELF = object()                             # no stand-in: the tool route itself answers


def _the_eligibility_owed(locked: bool, forbidden: bool, reason: str, offered, score, query_type) -> tuple:
    """What the entry's reading owes the trace, as its claim holds it: six attributes of the root span, the route
    trail's note and the eligibility record, in the order the step wrote them."""
    eligible, held = reason == NATIVE_EXPOSURE, router_mod._held
    return (
        ("span", ("dispatch_locked", locked), ()),
        ("span", ("eligible_for_tools", eligible), ()),
        ("span", ("eligibility_reason", reason), ()),
        ("span", ("tool_schemas_offered", held(list(offered))), ()),
        ("span", ("eligibility_inputs", held({"semantic_score": score, "query_type": query_type})), ()),
        ("span", ("turn_text_forbids_tools", forbidden), ()),
        ("trail", ("eligibility", "info" if eligible else "rejected"), (
            ("eligible", eligible), ("reason", reason), ("dispatch_locked", locked),
            ("turn_text_forbids_tools", forbidden))),
        ("emit", ("route", "eligibility"), (("detail", held({
            "dispatch_locked": locked, "eligible_for_tools": eligible, "eligibility_reason": reason,
            "turn_text_forbids_tools": forbidden, "tool_schemas_offered": list(offered),
            "semantic_score": score, "query_type": query_type})),)),
    )


def _the_eligibility_written(locked: bool, forbidden: bool, reason: str, offered, score, query_type) -> list:
    """The same eight notes as the walk writes them, in the shapes the spies record."""
    eligible = reason == NATIVE_EXPOSURE
    return [
        ("span", ("dispatch_locked", locked)),
        ("span", ("eligible_for_tools", eligible)),
        ("span", ("eligibility_reason", reason)),
        ("span", ("tool_schemas_offered", list(offered))),
        ("span", ("eligibility_inputs", {"semantic_score": score, "query_type": query_type})),
        ("span", ("turn_text_forbids_tools", forbidden)),
        ("trail", ("eligibility", "info" if eligible else "rejected"), {
            "eligible": eligible, "reason": reason, "dispatch_locked": locked,
            "turn_text_forbids_tools": forbidden}),
        ("emit", ("route", "eligibility"), {
            "dispatch_locked": locked, "eligible_for_tools": eligible, "eligibility_reason": reason,
            "turn_text_forbids_tools": forbidden, "tool_schemas_offered": list(offered),
            "semantic_score": score, "query_type": query_type}),
    ]


def _the_llm_tools_spied(h, monkeypatch, written: list, handed: list, returned: list, asked: list, seen: list,
                         answer=THE_TOOL_ROUTE_ITSELF, grounds=None, records=None, after_the_claim=None,
                         marks=None, questions=None) -> None:
    """The tool route as the entry's act calls it: onto `handed` where it is entered (how many writes stood, the
    request) and onto `returned` where it returns (how many writes stood). With `answer`, a stand-in that returns
    it. Each ask of the registry's schemas goes onto `asked` (how many writes stood). Each note of the stage goes
    onto `seen` where it is written: (the note's word, its start, the turn the walk acts on or None, the score and
    the query type the router holds then); `after_the_claim` is called before the first of them is taken, once.
    With `grounds`, the route's grounding is a stand-in that returns THE_GROUNDING, and each ask of it goes onto
    `grounds`: (how many writes stood, the request, who it is for). The turn's record and every attribute set on a
    span go onto `written`; with `records`, each record's (result, clock) goes onto it. With `marks`, each span
    the tracer opens goes onto it as ("span", its name, its kind, how many writes stood) and each naming of the
    code that calls the model as ("calling", the name, how many writes stood). The stand-in takes what the route
    takes: the request, and the question the model is handed, which it hands on to the route itself; with
    `questions`, the question of each call goes onto it."""
    router = h.router
    real, real_record, real_schemas = router._try_llm_tools, router._record, router._tools.get_tool_schemas
    real_stage, real_act, acted = router._stage, router._act, []

    def helper(text, *, question=None):
        handed.append((len(written), text))
        if questions is not None:
            questions.append(question)
        result = real(text, question=question) if answer is THE_TOOL_ROUTE_ITSELF else answer
        returned.append(len(written))
        return result

    def schemas(*names):
        asked.append(len(written))
        return real_schemas(*names)

    def stage(name, word, since=None, *more, **fields):
        if name == LLM_TOOLS:
            seen.append((word, since, acted[-1] if acted else None,
                         router._last_semantic_score, router._current_query_type))
            if after_the_claim is not None and len(seen) == 1:
                after_the_claim()
        return real_stage(name, word, since, *more, **fields)

    def act(turn, claim):
        acted.append(turn)
        return real_act(turn, claim)

    def record(result, t0, source):
        written.append(("record", (source,)))
        if records is not None:
            records.append((result, t0))
        return real_record(result, t0, source)

    def grounding(text, *, to):
        grounds.append((len(written), text, to))
        return THE_GROUNDING

    monkeypatch.setattr(router, "_try_llm_tools", helper)
    monkeypatch.setattr(router._tools, "get_tool_schemas", schemas)
    monkeypatch.setattr(router, "_stage", stage)
    monkeypatch.setattr(router, "_act", act)
    monkeypatch.setattr(router, "_record", record)
    if grounds is not None:
        monkeypatch.setattr(router, "_tool_route_grounding", grounding)
    if marks is not None:
        monkeypatch.setattr(trace_mod.Tracer, "span", lambda self, name, *a, _real=trace_mod.Tracer.span, **k: (
            marks.append(("span", name, k.get("kind"), len(written))), _real(self, name, *a, **k))[1])
        monkeypatch.setattr(router_mod.glass, "calling", lambda name, _real=router_mod.glass.calling: (
            marks.append(("calling", name, len(written))), _real(name))[1])
    for kind in (trace_mod.Span, trace_mod._NoopSpan):
        monkeypatch.setattr(kind, "set_attribute", lambda self, name, value, _real=kind.set_attribute: (
            written.append(("span", (name, value))), _real(self, name, value))[1])


def _the_llm_tools_note(notes: list) -> tuple:
    (word, fields), = [(note[1], note[2]) for note in notes if note[0] == LLM_TOOLS]
    return word, fields


def _a_call_of_the_model():
    return ToolCall(name="run_command", arguments={"command": "uptime"}, call_id="a-call-of-the-model",
                    source_of_request=Provenance.USER_DIRECT)


@pytest.mark.parametrize("locked, text, reason, forbidden, decide_only", [
    (True, NO_RULES_REQUEST, LOCKED_FLOOR, False, True),
    (True, NO_RULES_REQUEST, LOCKED_FLOOR, False, False),
    (False, A_TURN_THAT_FORBIDS_EVERY_TOOL, TEXT_FORBIDS, True, True),
    (True, A_TURN_THAT_FORBIDS_EVERY_TOOL, LOCKED_FLOOR, True, True),
], ids=["the locked floor", "the locked floor, a caller that does not stream",
        "a turn whose own text forbids tools", "the locked floor before the text's prohibition"])
def test_a_turn_that_is_not_eligible_for_tools_is_not_claimed_by_the_llm_tools_entry_and_the_stage_is_noted_skipped(
        h, monkeypatch, locked, text, reason, forbidden, decide_only):
    """The eligibility is read in the claim: the dispatch lock first, then the turn's own prohibition. A turn that
    is not eligible is not claimed. The registry is not asked for its schemas, the walk writes the eight notes the
    reading owes, in the step's order, then the stage's skipped note with the reason and the start the claim took,
    and the entry below is reached. The tool route is not entered."""
    router = h.router
    written, claims, after, handed, returned, asked, seen, notes = [], [], [], [], [], [], [], []
    monkeypatch.setattr(router, "_lock_dispatch", locked)
    _said_before(h)
    calls = len(h.calls)
    _the_walk_at(h, monkeypatch, "_claim_llm_tools", written, claims, after)
    _the_llm_tools_spied(h, monkeypatch, written, handed, returned, asked, seen)
    _path_notes(monkeypatch, notes)
    before = time.monotonic()
    router.route(text, decide_only=decide_only)
    (claim, again, nothing_written, stood), = claims
    assert before <= claim.why[1] <= time.monotonic(), claim.why      # the start the claim took, in this turn
    reached, _turn_notes, turn = after[0]
    assert nothing_written, "the entry wrote while it claimed"
    (word, since, _acted, score, query_type), = seen
    assert claim == Claim(LLM_TOOLS, why=("skipped", since, (("reason", reason),)),
                          notes=_the_eligibility_owed(locked, forbidden, reason, [], score, query_type)), claim
    assert _timeless(again) == _timeless(claim) and word == "skipped"
    assert asked == [] and handed == [] and h.calls[calls:] == [], (asked, handed)
    between = [w for w in written[stood:reached] if w[:2] != LADDER_ENTRY]
    assert between == _the_eligibility_written(locked, forbidden, reason, [], score, query_type) + [
        ("path_stage", (LLM_TOOLS, "skipped"), None)], between
    word, fields = _the_llm_tools_note(notes)
    assert (word, fields[:-1], fields[-1][0]) == ("skipped", [("reason", reason)], "dur_ms"), fields
    assert turn.decide_only is decide_only


def test_an_eligible_turn_of_a_caller_that_streams_is_claimed_firmly_by_the_llm_tools_entry_and_its_act_hands_the_decision_on(
        h, monkeypatch):
    """Off the locked floor, a turn that does not forbid tools is eligible, and for a caller that streams the claim
    is firm: the model's, with no tool and no gate, since nothing is dispatched here. The registry is asked for its
    schemas where the entry claims and never under the act. The walk writes the eight notes, then the act writes
    the stage's matched note and the route's decision from what the CLAIM read (the score and the query type are
    changed on the router after the claim, and the decision does not follow them), asks the route's grounding once,
    for the caller's assembly, and hands it on with the decision. Nothing is generated, dispatched or recorded."""
    router = h.router
    written, claims, after, handed, returned, asked, seen, notes, grounds = [], [], [], [], [], [], [], [], []
    monkeypatch.setattr(router, "_lock_dispatch", False)
    _said_before(h)
    calls, models = len(h.calls), h.model_calls["n"]
    offered = tuple(schema.name for schema in router._tools.get_tool_schemas())
    assert len(offered) > 1 and all(type(name) is str for name in offered), offered

    def changed():
        router._last_semantic_score, router._current_query_type = 0.8125, "changed after the claim"

    _the_walk_at(h, monkeypatch, "_claim_llm_tools", written, claims, after)
    _the_llm_tools_spied(h, monkeypatch, written, handed, returned, asked, seen, grounds=grounds,
                         after_the_claim=changed)
    _path_notes(monkeypatch, notes)
    before = time.monotonic()
    result = router.route(NO_RULES_REQUEST, decide_only=True)
    (claim, again, nothing_written, stood), = claims
    assert before <= claim.act[1] <= time.monotonic(), claim.act      # the start the claim took, in this turn
    assert nothing_written, "the entry wrote while it claimed"
    (word, since, turn, score, query_type), = seen
    assert (score, query_type) != (0.8125, "changed after the claim") and query_type is not None
    assert claim == Claim(
        LLM_TOOLS, "firm", answerer="model",
        notes=_the_eligibility_owed(False, False, NATIVE_EXPOSURE, offered, score, query_type),
        act=("llm_tools_decision", since, NATIVE_EXPOSURE, offered, score, query_type)), claim
    assert _timeless(again) == _timeless(claim) and word == "matched"
    assert asked == [stood, stood], asked                            # where the entry claims (twice here), never after
    (at_the_grounding, given, to), = grounds
    assert (given, to) == (turn.user_input, "the caller's assembly"), grounds
    under = [w for w in written[stood:at_the_grounding] if w[:2] != LADDER_ENTRY]
    assert under == _the_eligibility_written(False, False, NATIVE_EXPOSURE, offered, score, query_type) + [
        ("path_stage", (LLM_TOOLS, "matched"), None),
        ("emit", ("route", "decided"), {"source": LLM_TOOLS, "decide_only": True, "streamed": True,
                                        "query_type": query_type, "semantic_score": score})], under
    assert [w for w in written[stood:] if w[0] == "record"] == [], "a record of a turn nothing answered yet"
    assert (result.text, result.source, result.handled) == ("", LLM_TOOLS, False), result
    assert result.handed_on == HandedOn(grounding=THE_GROUNDING[0], grounding_kind=THE_GROUNDING[1],
                                        citation=THE_GROUNDING[2], passage=THE_GROUNDING[3]), result.handed_on
    assert after == [] and handed == [], "the walk went on, or the tool route was entered"
    assert h.calls[calls:] == [] and h.model_calls["n"] == models, "something was dispatched or generated"
    word, fields = _the_llm_tools_note(notes)
    assert (word, fields[:-1], fields[-1][0]) == ("matched", [
        ("source", LLM_TOOLS), ("streamed", True), ("reason", NATIVE_EXPOSURE),
        ("tool_schemas_offered", list(offered))], "dur_ms"), fields


def test_an_eligible_turn_is_claimed_conditionally_by_the_llm_tools_entry_and_its_act_runs_the_tool_route(
        h, monkeypatch):
    """For a caller that does not stream the claim is conditional and names the gates a call of the model passes.
    Its act hands the request to the tool route itself, which asks the model with the schemas on offer and answers
    with the model's text: the act marks the route's span, notes the stage matched with the reason the claim read
    and the calls made (none), records the turn with the turn's clock, and the answer is the turn's."""
    router = h.router
    written, claims, after, handed, returned, asked, seen, notes, records = [], [], [], [], [], [], [], [], []
    monkeypatch.setattr(router, "_lock_dispatch", False)
    _said_before(h)
    calls, models = len(h.calls), h.model_calls["n"]
    _the_walk_at(h, monkeypatch, "_claim_llm_tools", written, claims, after)
    _the_llm_tools_spied(h, monkeypatch, written, handed, returned, asked, seen, records=records)
    _path_notes(monkeypatch, notes)
    before = time.monotonic()
    result = router.route(NO_RULES_REQUEST, decide_only=False)
    (claim, again, nothing_written, stood), = claims
    assert before <= claim.act[1] <= time.monotonic(), claim.act      # the start the claim took, in this turn
    assert nothing_written, "the entry wrote while it claimed"
    (word, since, turn, score, query_type), = seen
    offered = claim.notes[3][1][1]
    assert claim == Claim(
        LLM_TOOLS, "conditional", answerer="model", gates=THE_ROUTE_GATES,
        notes=_the_eligibility_owed(False, False, NATIVE_EXPOSURE, offered, score, query_type),
        act=("llm_tools_route", since, NATIVE_EXPOSURE)), claim
    assert _timeless(again) == _timeless(claim) and word == "matched" and len(offered) > 1
    (at_the_act, given), = handed
    assert given == turn.user_input and asked[:2] == [stood, stood], (handed, asked)
    assert all(at_the_act <= at <= returned[0] for at in asked[2:]), asked    # every later ask is the route's own
    assert [w for w in written[stood:at_the_act] if w[:2] != LADDER_ENTRY] == _the_eligibility_written(
        False, False, NATIVE_EXPOSURE, offered, score, query_type), written[stood:at_the_act]
    assert (result.handled, result.source, result.used_llm) == (True, LLM_TOOLS, True), result
    assert h.model_calls["n"] > models and h.calls[calls:] == [] and after == [], "not the model's own text"
    ending = [w[:2] for w in written[returned[0]:] if w[:2] != LADDER_ENTRY]
    assert ending[:6] == [
        ("span", ("tool_calls", [])), ("span", ("prompt_tok_count", result.tokens_prompt)),
        ("span", ("completion_tok_count", result.tokens_completion)), ("span", ("used_llm", True)),
        ("path_stage", (LLM_TOOLS, "matched")), ("record", (LLM_TOOLS,))], ending
    assert len(records) == 1 and records[0][0] is result and records[0][1] == turn.t0, records
    word, fields = _the_llm_tools_note(notes)
    assert word == "matched" and [name for name, _value in fields] == [
        "reason", "tool_calls", "dur_ms", "source", "linkage"], fields
    assert fields[:2] == [("reason", NATIVE_EXPOSURE), ("tool_calls", [])], fields


def test_where_the_tool_route_answers_the_llm_tools_act_marks_its_span_notes_the_stage_and_records_the_turn(
        h, monkeypatch):
    """Constructed: the tool route is made to return an answer with a call and its counts. The act decides by the
    route's answer alone. Its own writes follow the route's return, in the step's order: the four attributes of
    the route's span from the answer, the stage's matched note with the reason and the call, then the turn's
    record, with the answer itself and the turn's clock. The answer is the turn's and the walk goes no further."""
    router = h.router
    written, claims, after, handed, returned, asked, seen, notes, records = [], [], [], [], [], [], [], [], []
    answer = RouteResult(text="a stand-in answer", source=LLM_TOOLS, handled=True, tool_calls=[_a_call_of_the_model()],
                         used_llm=True, tokens_prompt=7, tokens_completion=3)
    monkeypatch.setattr(router, "_lock_dispatch", False)
    _said_before(h)
    calls, models = len(h.calls), h.model_calls["n"]
    _the_walk_at(h, monkeypatch, "_claim_llm_tools", written, claims, after)
    marks = []
    _the_llm_tools_spied(h, monkeypatch, written, handed, returned, asked, seen, answer=answer, records=records,
                         marks=marks)
    _path_notes(monkeypatch, notes)
    result = router.route(NO_RULES_REQUEST, decide_only=False)
    (claim, _again, nothing_written, stood), = claims
    (word, since, turn, _score, _query_type), = seen
    # the route is asked inside its own span, under the name of the code that calls the model there
    assert [mark for mark in marks if mark[1] in ("router.llm_tools", LLM_TOOLS)] == [
        ("span", "router.llm_tools", "llm", handed[0][0]), ("calling", LLM_TOOLS, handed[0][0])], marks
    assert nothing_written and claim.outcome == "conditional" and claim.act == (
        "llm_tools_route", since, NATIVE_EXPOSURE), claim
    assert result is answer and after == [] and len(handed) == 1 and asked == [stood, stood], (after, handed, asked)
    assert h.calls[calls:] == [] and h.model_calls["n"] == models, "the act dispatched or generated itself"
    ending = [w[:2] for w in written[returned[0]:] if w[:2] != LADDER_ENTRY]
    assert ending[:6] == [
        ("span", ("tool_calls", ["run_command"])), ("span", ("prompt_tok_count", 7)),
        ("span", ("completion_tok_count", 3)), ("span", ("used_llm", True)),
        ("path_stage", (LLM_TOOLS, "matched")), ("record", (LLM_TOOLS,))], ending
    assert records == [(answer, turn.t0)] and records[0][0] is answer, records
    word, fields = _the_llm_tools_note(notes)
    assert word == "matched" and fields[:2] == [("reason", NATIVE_EXPOSURE), ("tool_calls", [
        {"tool": "run_command", "arguments": {"command": "uptime"}}])], fields
    assert fields[3:] == [("source", LLM_TOOLS), ("linkage", None)] and fields[2][0] == "dur_ms", fields


def test_where_the_tool_route_answers_nothing_the_llm_tools_act_notes_the_stage_declined_and_the_ladder_resumes(
        h, monkeypatch):
    """Constructed: the tool route is made to answer nothing. The act marks the route's span from what the route
    returned, notes the stage declined with the reason and the detail, records nothing itself, and the ladder
    resumes at the entry below, which answers the turn."""
    router = h.router
    written, claims, after, handed, returned, asked, seen, notes = [], [], [], [], [], [], [], []
    answer = RouteResult(handled=False, used_llm=True, tokens_prompt=5, tokens_completion=2)
    monkeypatch.setattr(router, "_lock_dispatch", False)
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_llm_tools", written, claims, after)
    _the_llm_tools_spied(h, monkeypatch, written, handed, returned, asked, seen, answer=answer)
    _path_notes(monkeypatch, notes)
    result = router.route(NO_RULES_REQUEST, decide_only=False)
    (claim, _again, nothing_written, _stood), = claims
    (word, since, _turn, _score, _query_type), = seen
    assert nothing_written and claim.outcome == "conditional" and word == "declined" and since == claim.act[1]
    assert len(handed) == 1 and len(after) == 1 and result is not answer, (handed, after)
    assert (result.handled, result.source) == (True, "llm_freeform"), result
    ending = [w for w in written[returned[0]:after[0][0]] if w[:2] != LADDER_ENTRY]
    assert ending == [
        ("span", ("tool_calls", [])), ("span", ("prompt_tok_count", 5)), ("span", ("completion_tok_count", 2)),
        ("span", ("used_llm", True)), ("path_stage", (LLM_TOOLS, "declined"), NO_ANSWER_FROM_THE_TOOL_ROUTE)], ending
    word, fields = _the_llm_tools_note(notes)
    assert (word, fields[:-1], fields[-1][0]) == ("declined", [
        ("reason", NATIVE_EXPOSURE), ("detail", NO_ANSWER_FROM_THE_TOOL_ROUTE)], "dur_ms"), fields


def test_a_call_the_model_makes_under_the_llm_tools_act_is_dispatched_at_the_registrys_gate_and_noted_on_the_stage(
        h, monkeypatch):
    """The model answers the tool route with a call. The claim named no tool: the call is the model's, made under
    the act, and it is dispatched once through the registry's execute, the gate the claim names; the model is then
    asked once for its words on what ran. The act notes the stage matched with the call and records the turn."""
    router = h.router
    written, claims, after, handed, returned, asked, seen, notes = [], [], [], [], [], [], [], []
    continued = []
    monkeypatch.setattr(router, "_lock_dispatch", False)
    _said_before(h)
    calls = len(h.calls)
    monkeypatch.setattr(router._llm, "stream_with_tools", lambda messages, **given: iter([_a_call_of_the_model()]))
    monkeypatch.setattr(router._llm, "continue_after_tool_call", lambda messages, call, content, **given: (
        continued.append(call.name), LLMResponse(text="up for two days", model="stub"))[1])
    _the_walk_at(h, monkeypatch, "_claim_llm_tools", written, claims, after)
    _the_llm_tools_spied(h, monkeypatch, written, handed, returned, asked, seen)
    _path_notes(monkeypatch, notes)
    result = router.route(NO_RULES_REQUEST, decide_only=False)
    (claim, _again, nothing_written, _stood), = claims
    assert nothing_written and (claim.tool, claim.arguments, claim.gates) == (None, None, THE_ROUTE_GATES), claim
    assert h.calls[calls:] == [["run_command", {"command": "uptime"}]], h.calls[calls:]
    assert continued == ["run_command"], continued
    assert (result.handled, result.source, [call.name for call in result.tool_calls]) == (
        True, LLM_TOOLS, ["run_command"]), result
    assert after == [] and len(handed) == 1, (after, handed)
    ending = [w[:2] for w in written[returned[0]:] if w[:2] != LADDER_ENTRY]
    assert ending[0] == ("span", ("tool_calls", ["run_command"])) and ending[4:6] == [
        ("path_stage", (LLM_TOOLS, "matched")), ("record", (LLM_TOOLS,))], ending
    word, fields = _the_llm_tools_note(notes)
    assert word == "matched" and fields[1] == ("tool_calls", [
        {"tool": "run_command", "arguments": {"command": "uptime"}}]), fields


def test_a_turn_that_forbids_tools_has_the_llm_tools_route_stopped_at_its_own_entry_gate(h, monkeypatch):
    """The gate the claim names is evaluated where the tool route evaluates it, at every call: here the turn's
    prohibition is raised after the entry claimed, so the claim stands as it was made and the route's own entry
    gate stops it. The model is not asked and nothing is dispatched; the route leaves its own note on the trail,
    the act notes the stage declined, and the ladder resumes."""
    router = h.router
    written, claims, after, handed, returned, asked, seen, notes = [], [], [], [], [], [], [], []
    monkeypatch.setattr(router, "_lock_dispatch", False)
    _said_before(h)
    calls, models = len(h.calls), h.model_calls["n"]
    asked_of_the_model = []
    monkeypatch.setattr(router._llm, "stream_with_tools", lambda messages, **given: (
        asked_of_the_model.append(len(messages)), iter(["a text the model must not be asked for"]))[1])

    def forbidden():
        router._turn_forbids_tools = True

    _the_walk_at(h, monkeypatch, "_claim_llm_tools", written, claims, after)
    _the_llm_tools_spied(h, monkeypatch, written, handed, returned, asked, seen)
    _path_notes(monkeypatch, notes)
    real_act = router._act
    monkeypatch.setattr(router, "_act", lambda turn, claim: (
        forbidden() if claim.stage == LLM_TOOLS else None, real_act(turn, claim))[1])
    router.route(NO_RULES_REQUEST, decide_only=False)
    (claim, _again, nothing_written, stood), = claims
    assert nothing_written and claim.outcome == "conditional" and claim.gates == THE_ROUTE_GATES, claim
    assert claim.notes[5] == ("span", ("turn_text_forbids_tools", False), ()), claim.notes[5]
    assert len(handed) == 1 and len(after) == 1 and asked == [stood, stood], (handed, after, asked)
    assert asked_of_the_model == [] and h.calls[calls:] == [], "the model was asked, or a call was dispatched"
    within = [w for w in written[handed[0][0]:returned[0]] if w[0] == "trail"]
    assert within == [("trail", (LLM_TOOLS, "rejected"), {"reason": TEXT_FORBIDS})], within
    word, fields = _the_llm_tools_note(notes)
    assert (word, fields[:-1]) == ("declined", [
        ("reason", NATIVE_EXPOSURE), ("detail", NO_ANSWER_FROM_THE_TOOL_ROUTE)]), fields
    assert h.model_calls["n"] > models, "the entry below did not answer"


@pytest.mark.parametrize("decide_only", [True, False], ids=["a caller that streams", "a caller that does not"])
def test_the_llm_tools_acts_hand_on_the_text_as_the_turn_holds_it(h, monkeypatch, decide_only):
    """The route's grounding (for a caller that streams) and the tool route (for one that does not) are given the
    text as the turn holds it below the opening readings: not the lowered text, and not the text as it was typed.
    The question the tool route is handed for the model is the turn as it was typed."""
    router = h.router
    written, claims, after, handed, returned, asked, seen, grounds, questions = [], [], [], [], [], [], [], [], []
    answer = RouteResult(text="a stand-in answer", source=LLM_TOOLS, handled=True)
    monkeypatch.setattr(router, "_lock_dispatch", False)
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_llm_tools", written, claims, after)
    _the_llm_tools_spied(h, monkeypatch, written, handed, returned, asked, seen, answer=answer, grounds=grounds,
                         questions=questions)
    router.route(A_REQUEST_WITH_AN_OPENING_IN_CAPITALS, decide_only=decide_only)
    (_word, _since, turn, _score, _query_type), = seen
    given = [text for _at, text, _to in grounds] if decide_only else [text for _at, text in handed]
    assert given == [turn.user_input], (grounds, handed)
    assert questions == ([] if decide_only else [router._turn_typed_text]), questions
    assert router._turn_typed_text not in (turn.user_input, turn.lower_input), "the typed text is not told apart"
    assert turn.user_input not in (turn.lower_input, turn.original_input), "the wording does not tell the three apart"
    assert (len(grounds), len(handed)) == ((1, 0) if decide_only else (0, 1)), (grounds, handed)


@pytest.mark.parametrize("decide_only, outcome, kind", [
    (True, "firm", "llm_tools_decision"), (False, "conditional", "llm_tools_route")],
    ids=["a caller that streams", "a caller that does not"])
def test_the_llm_tools_claim_holds_the_score_the_query_type_and_the_schemas_as_the_router_and_the_registry_gave_them(
        h, monkeypatch, decide_only, outcome, kind):
    """The claim alone, asked outside the walk: its notes hold the semantic score and the query type the router
    held when it claimed and the schemas' names in the registry's order, the decision's act is given the same
    three, and a registry that offers nothing (its offering lock) leaves an eligible turn with no schema named."""
    router = h.router
    monkeypatch.setattr(router, "_lock_dispatch", False)
    _said_before(h)
    router._last_semantic_score, router._current_query_type = 0.4375, "diagnostic"
    router._turn_forbids_tools = False
    turn = router_mod._LadderTurn(NO_RULES_REQUEST, decide_only=decide_only, review_callback=None)
    monkeypatch.setattr(router._tools, "get_tool_schemas", lambda: [
        types.SimpleNamespace(name="second_tool"), types.SimpleNamespace(name="a_first_tool")])
    before = _digest(router)
    claim = router._claim_llm_tools(turn)
    offered = ("second_tool", "a_first_tool")
    assert _digest(router) == before, "the entry wrote while it claimed"
    assert (claim.stage, claim.outcome, claim.answerer, claim.act[0]) == (LLM_TOOLS, outcome, "model", kind), claim
    assert claim.notes == _the_eligibility_owed(False, False, NATIVE_EXPOSURE, offered, 0.4375, "diagnostic"), claim
    assert claim.act[2:] == ((NATIVE_EXPOSURE, offered, 0.4375, "diagnostic") if decide_only
                             else (NATIVE_EXPOSURE,)), claim.act
    assert claim.gates == (() if decide_only else THE_ROUTE_GATES), claim.gates
    monkeypatch.setattr(router._tools, "get_tool_schemas", lambda: [])
    locked_offer = router._claim_llm_tools(turn)
    assert locked_offer.outcome == outcome and locked_offer.notes == _the_eligibility_owed(
        False, False, NATIVE_EXPOSURE, (), 0.4375, "diagnostic"), locked_offer


@pytest.mark.parametrize("decide_only", [True, False], ids=["a caller that streams", "a caller that does not"])
def test_where_the_registrys_ask_raises_the_llm_tools_claim_raises_and_nothing_of_the_entry_is_written(
        h, monkeypatch, decide_only):
    """The names of the schemas are the registry's to give, and the claim asks for them before anything of the
    entry is written. Where that ask raises, the exception reaches the caller of the route as it is, the tool
    route is not entered, and nothing of the entry is on the trace: none of the six attributes of the root span
    and no note of the stage. (The step it replaced had set the span's dispatch_locked before it asked.)"""
    router = h.router
    written, handed, returned, asked, seen, notes = [], [], [], [], [], []
    monkeypatch.setattr(router, "_lock_dispatch", False)
    _said_before(h)
    _the_llm_tools_spied(h, monkeypatch, written, handed, returned, asked, seen)
    _path_notes(monkeypatch, notes)

    def raises(*names):
        raise RuntimeError("the registry cannot say")

    monkeypatch.setattr(router._tools, "get_tool_schemas", raises)
    with pytest.raises(RuntimeError, match="the registry cannot say"):
        router.route(NO_RULES_REQUEST, decide_only=decide_only)
    assert handed == [] and seen == [], (handed, seen)
    assert [w for w in written if w[0] == "span" and w[1][0] in (
        "dispatch_locked", "eligible_for_tools", "eligibility_reason", "tool_schemas_offered",
        "eligibility_inputs", "turn_text_forbids_tools")] == [], written
    assert [note for note in notes if note[0] == LLM_TOOLS] == [], notes


def test_the_llm_tools_entry_stands_where_its_step_stood_and_the_old_step_is_gone():
    steps = router_mod.LADDER_STEPS
    at = steps.index("_claim_llm_tools")
    assert steps[at - 1:at + 2] == (               # the subject's reading stands above the model's own words
        "_claim_file_lifecycle", "_claim_llm_tools", "_claim_subject_reading")
    assert not hasattr(ConversationRouter, "_ladder_llm_tools")
    assert [router_mod.LADDER_ACTS.count(kind) for kind in ("llm_tools_decision", "llm_tools_route")] == [1, 1]


# ---------------------------------------------------------------------------------------- the llm_freeform entry

LLM_FREEFORM = "llm_freeform"
THE_FREEFORM_ROUTE_ITSELF = object()                         # no stand-in: the freeform route itself answers
A_READING_CHANGED_AFTER_THE_CLAIM = (0.8125, "changed after the claim")
THE_ROUTES_OWN_POINTER = "wiki_uncovered"                    # the source of the one answer the route makes in code
A_QUESTION_THE_DOCUMENTATION_IS_POINTED_AT = "witout searching the web, how does pkm work"   # the corpus's wording


def _the_llm_freeform_spied(h, monkeypatch, written: list, handed: list, returned: list, seen: list,
                            answer=THE_FREEFORM_ROUTE_ITSELF, records=None, marks=None, after_the_claim=None) -> None:
    """The freeform route as the entry's act calls it: onto `handed` where it is entered (how many writes stood, the
    request, the keyword arguments it was given) and onto `returned` where it returns (how many writes stood, its
    answer). With `answer`, a stand-in that returns it, or raises it where it is an exception. Each note of the
    stage goes onto `seen` where it is written: (the note's word, its start, the turn the walk acts on or None, the
    answer the note was given or None, the note's own fields). `after_the_claim` is called once the walk hands the
    entry's claim to its act, before the act runs. The turn's record and every attribute set on a span go onto
    `written`; with `records`, each record's (result, clock) goes onto it. With `marks`, each span the tracer opens
    goes onto it as ("span", its name, its kind, how many writes stood)."""
    router = h.router
    real, real_record, real_stage, real_act, acted = (
        router._try_llm_freeform, router._record, router._stage, router._act, [])

    def helper(text, **given):
        handed.append((len(written), text, given))
        if isinstance(answer, Exception):
            raise answer
        result = real(text, **given) if answer is THE_FREEFORM_ROUTE_ITSELF else answer
        returned.append((len(written), result))
        return result

    def stage(name, word, since=None, *more, **fields):
        if name == LLM_FREEFORM:
            seen.append((word, since, acted[-1] if acted else None, more[0] if more else None, dict(fields)))
        return real_stage(name, word, since, *more, **fields)

    def act(turn, claim):
        if claim.stage == LLM_FREEFORM:
            acted.append(turn)
            if after_the_claim is not None:
                after_the_claim()
        return real_act(turn, claim)

    def record(result, t0, source):
        written.append(("record", (source,)))
        if records is not None:
            records.append((result, t0))
        return real_record(result, t0, source)

    monkeypatch.setattr(router, "_try_llm_freeform", helper)
    monkeypatch.setattr(router, "_stage", stage)
    monkeypatch.setattr(router, "_act", act)
    monkeypatch.setattr(router, "_record", record)
    if marks is not None:
        monkeypatch.setattr(trace_mod.Tracer, "span", lambda self, name, *a, _real=trace_mod.Tracer.span, **k: (
            marks.append(("span", name, k.get("kind"), len(written))), _real(self, name, *a, **k))[1])
    for kind in (trace_mod.Span, trace_mod._NoopSpan):
        monkeypatch.setattr(kind, "set_attribute", lambda self, name, value, _real=kind.set_attribute: (
            written.append(("span", (name, value))), _real(self, name, value))[1])


def _the_llm_freeform_note(notes: list) -> tuple:
    (word, fields), = [(note[1], note[2]) for note in notes if note[0] == LLM_FREEFORM]
    return word, fields


def test_a_turn_of_a_caller_that_streams_is_claimed_firmly_by_the_llm_freeform_entry_and_its_act_hands_the_decision_on(
        h, monkeypatch):
    """The ladder's last entry asks nothing: a turn that reaches it is claimed firmly for the model, with no tool, no
    gate and no note. For a caller that streams the act writes the route's decision FIRST, from what the CLAIM read
    (the score and the query type are changed on the router after the claim, and the decision does not follow them),
    then asks the freeform route once, with the turn's text, deciding only and with the turn's clock, and notes the
    stage matched and streamed with the route's own answer, which is the turn's. Nothing is generated, dispatched
    or recorded."""
    router = h.router
    written, claims, after, handed, returned, seen, notes, held = [], [], [], [], [], [], [], []
    monkeypatch.setattr(router, "_lock_dispatch", True)
    _said_before(h)
    calls, models = len(h.calls), h.model_calls["n"]

    def changed():
        held.append((router._last_semantic_score, router._current_query_type))
        router._last_semantic_score, router._current_query_type = A_READING_CHANGED_AFTER_THE_CLAIM

    _the_walk_at(h, monkeypatch, "_claim_llm_freeform", written, claims, after)
    _the_llm_freeform_spied(h, monkeypatch, written, handed, returned, seen, after_the_claim=changed)
    _path_notes(monkeypatch, notes)
    before = time.monotonic()
    result = router.route(NO_RULES_REQUEST, decide_only=True)
    (claim, again, nothing_written, stood), = claims
    assert before <= claim.act[1] <= time.monotonic(), claim.act      # the start the claim took, in this turn
    assert nothing_written, "the entry wrote while it claimed"
    (word, since, turn, noted_with, fields), = seen
    (score, query_type), = held
    assert (score, query_type) != A_READING_CHANGED_AFTER_THE_CLAIM and query_type is not None, held
    assert claim == Claim(LLM_FREEFORM, "firm", answerer="model",
                          act=("llm_freeform_decision", since, score, query_type)), claim
    assert _timeless(again) == _timeless(claim) and (word, fields) == ("matched", {"streamed": True}), seen
    (entered, given, keywords), = handed
    (left, answer), = returned
    assert (given, keywords) == (turn.user_input, {"decide_only": True, "record_started_at": turn.t0}), handed
    assert [w for w in written[stood:entered] if w[:2] != LADDER_ENTRY] == [
        ("emit", ("route", "decided"), {"source": LLM_FREEFORM, "decide_only": True, "streamed": True,
                                        "query_type": query_type, "semantic_score": score})], written[stood:entered]
    assert [w[:2] for w in written[left:] if w[:2] != LADDER_ENTRY][:1] == [
        ("path_stage", (LLM_FREEFORM, "matched"))], written[left:]
    assert result is answer and noted_with is answer, "the route's answer is not the turn's, or not the note's"
    assert (result.text, result.source, result.handled) == ("", LLM_FREEFORM, False), result
    assert [w for w in written[stood:] if w[0] == "record"] == [], "a record of a turn nothing answered yet"
    assert after == [] and h.calls[calls:] == [] and h.model_calls["n"] == models, "dispatched or generated"
    word, fields = _the_llm_freeform_note(notes)
    assert (word, fields[0], fields[1][0], fields[2:]) == (
        "matched", ("streamed", True), "dur_ms", [("source", LLM_FREEFORM), ("linkage", None)]), fields


@pytest.mark.parametrize("handled, source, streamed", [
    (False, LLM_FREEFORM, True), (True, THE_ROUTES_OWN_POINTER, False)],
    ids=["the route hands the decision on", "the route answers with its own pointer"])
def test_the_llm_freeform_decision_act_notes_the_stage_streamed_only_where_the_route_did_not_answer(
        h, monkeypatch, handled, source, streamed):
    """Constructed: the freeform route is made to return a decision handed on, or an answer of its own. The act
    decides nothing: it notes the stage matched with the route's answer, streamed exactly where the route did not
    answer, and returns that answer. It records no turn itself: a turn the route answers for a caller that streams
    is the route's to record, with the clock the act gave it."""
    router = h.router
    written, claims, after, handed, returned, seen, notes = [], [], [], [], [], [], []
    answer = RouteResult(text="a stand-in pointer" if handled else "", source=source, handled=handled)
    monkeypatch.setattr(router, "_lock_dispatch", True)
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_llm_freeform", written, claims, after)
    _the_llm_freeform_spied(h, monkeypatch, written, handed, returned, seen, answer=answer)
    _path_notes(monkeypatch, notes)
    result = router.route(NO_RULES_REQUEST, decide_only=True)
    (_claim, _again, nothing_written, stood), = claims
    (word, _since, turn, noted_with, fields), = seen
    (_entered, given, keywords), = handed
    assert nothing_written and (given, keywords) == (
        turn.user_input, {"decide_only": True, "record_started_at": turn.t0}), handed
    assert (word, fields) == ("matched", {"streamed": streamed}) and result is answer and noted_with is answer, seen
    assert [w for w in written[stood:] if w[0] == "record"] == [], "the act recorded a turn that is the route's"
    word, fields = _the_llm_freeform_note(notes)
    assert (word, fields[0], fields[2:]) == ("matched", ("streamed", streamed), [
        ("source", source), ("linkage", None)]), fields


@pytest.mark.parametrize("source", [LLM_FREEFORM, THE_ROUTES_OWN_POINTER],
                         ids=["the model's answer", "the route's own pointer"])
def test_a_turn_of_a_caller_that_does_not_stream_is_claimed_firmly_by_the_llm_freeform_entry_and_its_act_records_it(
        h, monkeypatch, source):
    """Constructed: the freeform route is made to return an answer with its counts. For a caller that does not
    stream the claim is firm and its act is given the start alone. Nothing of the entry is written before the route
    is asked, inside its own span, with the turn's text and no keyword. The act's own writes follow the route's
    return, in the step's order: the two counts on the route's span, the stage's matched note with the answer, then
    the turn's record under the entry's name, whatever the answer's own source, with the answer itself and the
    turn's clock. The answer is the turn's."""
    router = h.router
    written, claims, after, handed, returned, seen, notes, records, marks = [], [], [], [], [], [], [], [], []
    answer = RouteResult(text="a stand-in answer", source=source, handled=True, used_llm=source == LLM_FREEFORM,
                         tokens_prompt=7, tokens_completion=3)
    monkeypatch.setattr(router, "_lock_dispatch", True)
    _said_before(h)
    calls, models = len(h.calls), h.model_calls["n"]
    _the_walk_at(h, monkeypatch, "_claim_llm_freeform", written, claims, after)
    _the_llm_freeform_spied(h, monkeypatch, written, handed, returned, seen, answer=answer, records=records,
                            marks=marks)
    _path_notes(monkeypatch, notes)
    result = router.route(NO_RULES_REQUEST, decide_only=False)
    (claim, again, nothing_written, stood), = claims
    (word, since, turn, noted_with, fields), = seen
    assert nothing_written and claim == Claim(LLM_FREEFORM, "firm", answerer="model",
                                              act=("llm_freeform_answer", since)), claim
    assert _timeless(again) == _timeless(claim) and (word, fields) == ("matched", {}), seen
    (entered, given, keywords), = handed
    (left, _answer), = returned
    assert (given, keywords) == (turn.user_input, {}), handed
    assert [mark for mark in marks if mark[1] == "router.llm_freeform"] == [
        ("span", "router.llm_freeform", "llm", entered)], marks
    assert [w for w in written[stood:entered] if w[:2] != LADDER_ENTRY] == [], written[stood:entered]
    ending = [w[:2] for w in written[left:] if w[:2] != LADDER_ENTRY]
    assert ending[:4] == [
        ("span", ("prompt_tok_count", 7)), ("span", ("completion_tok_count", 3)),
        ("path_stage", (LLM_FREEFORM, "matched")), ("record", (LLM_FREEFORM,))], ending
    assert records == [(answer, turn.t0)] and records[0][0] is answer, records
    assert result is answer and noted_with is answer and after == [], (result, after)
    assert h.calls[calls:] == [] and h.model_calls["n"] == models, "the act dispatched or generated itself"
    word, fields = _the_llm_freeform_note(notes)
    assert (word, fields[0][0], fields[1:]) == ("matched", "dur_ms", [("source", source), ("linkage", None)]), fields


@pytest.mark.parametrize("decide_only", [True, False], ids=["a caller that streams", "a caller that does not"])
def test_the_freeform_routes_own_pointer_is_recorded_once_under_the_llm_freeform_entry(h, monkeypatch, decide_only):
    """The route itself, no stand-in: a question it answers with its pointer to the system's documentation. For a
    caller that streams the route records the turn, inside the act's ask and under the pointer's own name, the
    stage is noted matched and not streamed, and the act records nothing more. For a caller that does not, the act
    records it after the stage's note, under the entry's name. One record either way, and no model call."""
    router = h.router
    written, claims, after, handed, returned, seen = [], [], [], [], [], []
    monkeypatch.setattr(router, "_lock_dispatch", True)
    _said_before(h)
    models = h.model_calls["n"]
    _the_walk_at(h, monkeypatch, "_claim_llm_freeform", written, claims, after)
    _the_llm_freeform_spied(h, monkeypatch, written, handed, returned, seen)
    result = router.route(A_QUESTION_THE_DOCUMENTATION_IS_POINTED_AT, decide_only=decide_only)
    (_claim, _again, nothing_written, stood), = claims
    (word, _since, _turn, noted_with, fields), = seen
    (entered, _given, _keywords), = handed
    (left, answer), = returned
    assert nothing_written and result is answer and noted_with is answer, result
    assert (result.source, result.handled, result.used_llm) == (THE_ROUTES_OWN_POINTER, True, False), result
    assert (word, fields) == ("matched", {"streamed": False} if decide_only else {}), seen
    recorded = [(at, w[1]) for at, w in enumerate(written) if w[0] == "record" and at >= stood]
    assert len(recorded) == 1 and h.model_calls["n"] == models, recorded
    (at, named), = recorded
    assert (named, entered <= at < left) == (
        ((THE_ROUTES_OWN_POINTER,), True) if decide_only else ((LLM_FREEFORM,), False)), (recorded, entered, left)


@pytest.mark.parametrize("decide_only", [True, False], ids=["a caller that streams", "a caller that does not"])
def test_the_llm_freeform_acts_hand_on_the_text_as_the_turn_holds_it(h, monkeypatch, decide_only):
    """The freeform route is given the text as the turn holds it below the opening readings: not the lowered text,
    and not the text as it was typed."""
    router = h.router
    written, claims, after, handed, returned, seen = [], [], [], [], [], []
    answer = RouteResult(text="a stand-in answer", source=LLM_FREEFORM, handled=True)
    monkeypatch.setattr(router, "_lock_dispatch", True)
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_llm_freeform", written, claims, after)
    _the_llm_freeform_spied(h, monkeypatch, written, handed, returned, seen, answer=answer)
    router.route(A_REQUEST_WITH_AN_OPENING_IN_CAPITALS, decide_only=decide_only)
    (_word, _since, turn, _noted_with, _fields), = seen
    assert [text for _at, text, _keywords in handed] == [turn.user_input], handed
    assert turn.user_input not in (turn.lower_input, turn.original_input), "the wording does not tell the three apart"


@pytest.mark.parametrize("decide_only, kind, inputs", [
    (True, "llm_freeform_decision", (0.4375, "diagnostic")), (False, "llm_freeform_answer", ())],
    ids=["a caller that streams", "a caller that does not"])
def test_the_llm_freeform_claim_asks_nothing_and_holds_the_score_and_the_query_type_as_the_router_gave_them(
        h, monkeypatch, decide_only, kind, inputs):
    """The claim alone, asked outside the walk: firm and the model's on either caller, with no tool, no gate, no
    note and nothing to commit. The freeform route is not asked while the entry claims. The decision's act is given
    the semantic score and the query type the router held when it claimed, the answering act the start alone."""
    router = h.router
    asked = []
    _said_before(h)
    monkeypatch.setattr(router, "_last_semantic_score", 0.4375, raising=False)
    monkeypatch.setattr(router, "_current_query_type", "diagnostic", raising=False)
    monkeypatch.setattr(router, "_try_llm_freeform", lambda *given, **keywords: asked.append((given, keywords)))
    turn = router_mod._LadderTurn(NO_RULES_REQUEST, decide_only=decide_only, review_callback=None)
    digest, before = _digest(router), time.monotonic()
    claim = router._claim_llm_freeform(turn)
    assert _digest(router) == digest and asked == [], "the entry wrote, or asked the route, while it claimed"
    assert before <= claim.act[1] <= time.monotonic(), claim.act
    assert claim == Claim(LLM_FREEFORM, "firm", answerer="model", act=(kind, claim.act[1]) + inputs), claim


@pytest.mark.parametrize("decide_only", [True, False], ids=["a caller that streams", "a caller that does not"])
def test_where_the_freeform_route_raises_the_llm_freeform_act_raises_and_no_note_of_the_stage_is_written(
        h, monkeypatch, decide_only):
    """The claim asks nothing that can fail. Where the freeform route raises under the act, the exception reaches
    the caller of the route as it is, with no note of the stage and no record under the entry's name. For a caller
    that streams the route's decision stands written, since the act writes it before it asks the route, as the
    step it replaced did; for a caller that does not, nothing of the entry is written at all."""
    router = h.router
    written, claims, after, handed, returned, seen, notes = [], [], [], [], [], [], []
    monkeypatch.setattr(router, "_lock_dispatch", True)
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_llm_freeform", written, claims, after)
    _the_llm_freeform_spied(h, monkeypatch, written, handed, returned, seen,
                            answer=RuntimeError("the freeform route cannot say"))
    _path_notes(monkeypatch, notes)
    with pytest.raises(RuntimeError, match="the freeform route cannot say"):
        router.route(NO_RULES_REQUEST, decide_only=decide_only)
    (_claim, _again, nothing_written, stood), = claims
    assert nothing_written and len(handed) == 1 and returned == [] and seen == [], (handed, returned, seen)
    decided = [w for w in written[stood:] if w[:2] == ("emit", ("route", "decided"))]
    assert [w[2]["source"] for w in decided] == ([LLM_FREEFORM] if decide_only else []), decided
    assert [w for w in written[stood:] if w == ("record", (LLM_FREEFORM,))] == [], written[stood:]
    assert [note for note in notes if note[0] == LLM_FREEFORM] == [], notes


def test_the_llm_freeform_entry_stands_where_its_step_stood_and_the_old_step_is_gone():
    steps = router_mod.LADDER_STEPS
    assert steps[-3:] == ("_claim_subject_reading", "_claim_act_card", "_claim_llm_freeform") \
        and steps.count("_claim_llm_freeform") == 1
    assert not hasattr(ConversationRouter, "_ladder_llm_freeform")
    assert [router_mod.LADDER_ACTS.count(kind) for kind in (
        "llm_freeform_decision", "llm_freeform_answer")] == [1, 1]
    assert router_mod.LADDER_ACTS[-3:-1] == ("llm_freeform_decision", "llm_freeform_answer")


# --------------------------------------------------------------------------------------- the account_place entry

THE_ACCOUNT_ELSEWHERE = "what is my home directory and my shell on that server"
THE_CODES_OWN_WORDS = ("You asked: “what is my home directory and my shell on that server”. I only "
                       "act on and read this machine, so nothing was done on that server. To read "
                       "it there, ask that machine itself.")
THE_SHARED_REPLY_ITSELF = object()                           # no stand-in: the shared reply itself answers
ACCOUNT_PLACE_TURNS = [                  # the request as the turn holds it; the place the claim names (None: no claim)
    (THE_ACCOUNT_ELSEWHERE, "on that server"),
    ("what's my shell, my home directory and my uid on github", "on github"),
    ("What Is My Home Directory And My Shell On That Server", "on that server"),
    ("what groups am i in and am i an admin on aws", "on aws"),
    ("what is my home directory and my shell in paris", None),           # a place no account is at
    ("what is my home directory and my shell at home", None),            # the whole request asks the facts
    ("what is my home directory on that server", None),                  # one fact: the keyword route's own
    ("what is my home directory and my shell", None),                    # no other place
    (NO_RULES_REQUEST, None),
]
ACCOUNT_PLACE_ANSWERED = [asked for asked in ACCOUNT_PLACE_TURNS if asked[1]]


def _the_account_place_spied(h, monkeypatch, written: list, handed: list, returned: list, seen: list,
                             recorded: list, beyond: list, *, answer=THE_SHARED_REPLY_ITSELF) -> None:
    """The account_place entry's act under spies. Each call of the shared reply for another place
    (_another_place_read), onto `handed`: (how many writes stood, what it was given); what it returned, onto
    `returned`: (how many writes stood, the reply, the clock). `answer` stands in for the FIRST call of the turn,
    the entry's own: None answers nothing, an exception is raised; every later call is the reply's own. Each note
    written through _stage, onto `seen`: (stage, word, since, the result, the fields, the clock). Each turn
    recorded, onto `recorded` and onto `written`. And each step of the reply's dispatching branch (this machine's
    read chosen, a tool run for an intent, the disk probe, a template's synthesis), onto `beyond`."""
    router = h.router
    real_reply, real_stage, real_record = router._another_place_read, router._stage, router._record

    def reply(*given):
        handed.append((len(written), given))
        first = len(handed) == 1
        if first and isinstance(answer, Exception):
            raise answer
        got = None if first and answer is None else real_reply(*given)
        returned.append((len(written), got, time.monotonic()))
        return got

    def stage(name, word, since=None, result=None, **fields):
        seen.append((name, word, since, result, dict(fields), time.monotonic()))
        return real_stage(name, word, since, result, **fields)

    def record(result, t0, source):
        recorded.append((len(written), result, t0, source))
        written.append(("record", (source,), None))
        return real_record(result, t0, source)

    monkeypatch.setattr(router, "_another_place_read", reply)
    monkeypatch.setattr(router, "_stage", stage)
    monkeypatch.setattr(router, "_record", record)
    for name in ("_this_machines_read", "_execute_tool_for_intent", "_da_disk_usage", "_template_synthesis"):
        real = getattr(router, name)

        def stepped(*given, _real=real, _name=name, **more):
            beyond.append(_name)
            return _real(*given, **more)

        monkeypatch.setattr(router, name, stepped)


def _the_account_place_act_seen(h, monkeypatch, acts: list) -> None:
    """The turn the account_place entry's act is given, onto `acts`."""
    real_act = h.router._act_account_place_read
    monkeypatch.setattr(h.router, "_act_account_place_read",
                        lambda turn, claim: acts.append(turn) or real_act(turn, claim))


@pytest.mark.parametrize("text, place", ACCOUNT_PLACE_TURNS, ids=[asked[0] for asked in ACCOUNT_PLACE_TURNS])
def test_the_account_place_entry_claims_from_three_readings_of_the_text_the_turn_holds_and_writes_nothing(
        h, monkeypatch, text, place):
    """The claim alone, asked outside the walk. A request about two or more of the account's facts that closes on a
    machine, a service or a site is claimed conditionally for the code, under the keyword stage's name, with the
    place as its act's one input and no tool, no gate and no note. Any other request is not claimed and the
    decision path is owed nothing for it. The readings are taken from the text the turn holds, never from the text
    as it was typed (here a text the entry would read the other way), and the shared reply is not asked while the
    entry claims."""
    router = h.router
    asked = []
    _said_before(h)
    monkeypatch.setattr(router, "_another_place_read", lambda *given: asked.append(given))
    turn = _a_turn(text)
    turn.original_input = NO_RULES_REQUEST if place else THE_ACCOUNT_ELSEWHERE
    digest = _digest(router)
    claim, again = router._claim_account_place(turn), router._claim_account_place(turn)
    assert _digest(router) == digest and asked == [], "the entry wrote, or asked the shared reply, while it claimed"
    assert claim == again == (Claim("keyword", "conditional", answerer="code", act=("account_place_read", place))
                              if place else Claim(None)), claim


@pytest.mark.parametrize("text, place", ACCOUNT_PLACE_ANSWERED, ids=[asked[0] for asked in ACCOUNT_PLACE_ANSWERED])
def test_a_request_the_account_place_entry_claims_is_answered_in_code_and_noted_as_the_keyword_stage(
        h, monkeypatch, text, place):
    """A claimed request under the walk. The walk writes nothing for the claim; the act asks the shared reply once,
    with the turn's text, for the command tool's table and as the keyword stage's, and writes nothing before it.
    The reply answers in the code's own words and none of its dispatching branch is taken. Then, in this order,
    the act names the keyword stage the winner with the place, notes the stage matched with the place and the
    reply, timed from where the note is written, and records the turn with the turn's own clock. The reply is the
    turn's answer; nothing is dispatched or generated and no entry below is reached."""
    router = h.router
    written, claims, after, handed, returned, seen, recorded, beyond = [], [], [], [], [], [], [], []
    notes, acts = [], []
    _said_before(h)
    calls, models = len(h.calls), h.model_calls["n"]
    _the_walk_at(h, monkeypatch, "_claim_account_place", written, claims, after)
    _the_account_place_spied(h, monkeypatch, written, handed, returned, seen, recorded, beyond)
    _the_account_place_act_seen(h, monkeypatch, acts)
    _path_notes(monkeypatch, notes)
    result = router.route(text, decide_only=True)
    (claim, again, nothing_written, stood), = claims
    assert nothing_written and claim == again == Claim(
        "keyword", "conditional", answerer="code", act=("account_place_read", place)), claim
    (turn,) = acts
    (entered, given), = handed
    (left, answer, answered_at), = returned
    assert given == (turn.user_input, "run_command", "keyword") and turn.user_input == text, handed
    assert [w for w in written[stood:entered] if w[:2] != LADDER_ENTRY] == [], written[stood:entered]
    assert [w[:2] for w in written[left:] if w[0] in ("trail", "path_stage", "record")][:3] == [
        ("trail", ("keyword", "won")), ("path_stage", ("keyword", "matched")), ("record", ("keyword",))], written[left:]
    assert [w[2] for w in written[left:] if w[:2] == ("trail", ("keyword", "won"))][:1] == [{"place": place}]
    (_name, word, since, noted_with, fields, noted_at), = [note for note in seen if note[0] == "keyword"]
    assert (word, fields) == ("matched", {"place": place}) and answered_at <= since <= noted_at, seen
    (_at, recorded_result, t0, source), = recorded
    assert (t0, source) == (turn.t0, "keyword"), recorded
    assert result is answer and noted_with is answer and recorded_result is answer, "not the shared reply's answer"
    assert (held_place(result.text, text) is not None, result.source, result.handled,
            result.tool_calls) == (True, "keyword", True, []), result
    assert after == [] and beyond == [] and h.calls[calls:] == [] and h.model_calls["n"] == models, (after, beyond)
    (_stage, outcome, noted), = [note for note in notes if note[0] == "keyword"]
    assert (outcome, [field[0] for field in noted], noted[0], noted[2]) == (
        "matched", ["place", "dur_ms", "source", "linkage"], ("place", place), ("source", "keyword")), noted
    assert (noted[3][1]["kind"], noted[3][1]["renderer"]) == ("code", "another_place"), noted


THE_HOSTNAME_ELSEWHERE = "what's my hostname on that server?"    # the text without the place names no account fact


def test_a_request_whose_remainder_names_no_fact_of_the_account_is_not_claimed_and_no_step_is_taken_for_it(
        h, monkeypatch):
    """A request that closes on another place and asks nothing of the user's own account, under the walk. The entry
    does not claim it, so its act is never entered and no step of the shared reply's dispatching branch (this
    machine's read chosen, a tool run for an intent, the disk probe, a template's synthesis) is taken on the entry's
    behalf: a claim that dropped its third reading would hand the request to the act, and the act to that branch.
    What the entries below do with the request is theirs."""
    router = h.router
    written, claims, after, handed, returned, seen, recorded, beyond = [], [], [], [], [], [], [], []
    acts, taken = [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_account_place", written, claims, after)
    _the_account_place_spied(h, monkeypatch, written, handed, returned, seen, recorded, beyond)
    real_act = router._act_account_place_read

    def act(turn, claim):
        acts.append(turn)
        stood = len(beyond)
        try:
            return real_act(turn, claim)
        finally:
            taken.extend(beyond[stood:])

    monkeypatch.setattr(router, "_act_account_place_read", act)
    router.route(THE_HOSTNAME_ELSEWHERE, decide_only=True)
    assert taken == [], taken
    assert acts == [], "the act was entered for a request the entry does not claim"
    (claim, again, nothing_written, _stood), = claims
    assert nothing_written and claim == again == Claim(None), claim


def test_where_the_shared_reply_answers_nothing_the_account_place_act_writes_nothing_and_the_ladder_resumes(
        h, monkeypatch):
    """The claim is conditional: where the shared reply answers nothing the act names no winner, notes no stage and
    records no turn, and the walk goes on to the entry below with nothing written since the claim."""
    router = h.router
    written, claims, after, handed, returned, seen, recorded, beyond = [], [], [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_account_place", written, claims, after)
    _the_account_place_spied(h, monkeypatch, written, handed, returned, seen, recorded, beyond, answer=None)
    router.route(THE_ACCOUNT_ELSEWHERE, decide_only=True)
    claim, _again, nothing_written, stood = claims[0]
    assert nothing_written and (claim.outcome, claim.act[0]) == ("conditional", "account_place_read"), claim
    resumed, _notes, _turn = after[0]
    assert handed[0][1] == (THE_ACCOUNT_ELSEWHERE, "run_command", "keyword") and returned[0][1] is None, handed
    assert [w for w in written[stood:resumed] if w[:2] != LADDER_ENTRY] == [], written[stood:resumed]
    assert [note for note in seen if note[0] == "keyword" and "place" in note[4]] == [], "the entry's own note"


def test_where_the_shared_reply_raises_the_account_place_act_raises_and_nothing_of_the_stage_is_written(
        h, monkeypatch):
    """The claim asks nothing that writes. Where the shared reply raises under the act, the exception reaches the
    caller of the route as it is: no winner is named, no note of the keyword stage is written, no turn is recorded
    and no entry below is reached, as with the step this entry replaced."""
    router = h.router
    written, claims, after, handed, returned, seen, recorded, beyond, notes = [], [], [], [], [], [], [], [], []
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_account_place", written, claims, after)
    _the_account_place_spied(h, monkeypatch, written, handed, returned, seen, recorded, beyond,
                             answer=RuntimeError("the shared reply cannot say"))
    _path_notes(monkeypatch, notes)
    with pytest.raises(RuntimeError, match="the shared reply cannot say"):
        router.route(THE_ACCOUNT_ELSEWHERE, decide_only=True)
    (_claim, _again, nothing_written, stood), = claims
    assert nothing_written and len(handed) == 1 and returned == [] and after == [], (handed, returned, after)
    assert [w for w in written[stood:] if w[0] in ("trail", "record") and w[1][0] == "keyword"] == [], written[stood:]
    assert [note for note in notes if note[0] == "keyword"] == [] and recorded == [], (notes, recorded)


def test_the_account_place_act_hands_on_the_text_as_the_turn_holds_it(h, monkeypatch):
    """A polite opening and a question mark are taken off above the entry: the act's one question is given the text
    the turn holds, not the text as it was typed, and the request is answered as the plain wording is."""
    router = h.router
    written, claims, after, handed, returned, seen, recorded, beyond, acts = [], [], [], [], [], [], [], [], []
    typed = "please, " + THE_ACCOUNT_ELSEWHERE + "?"
    _said_before(h)
    _the_walk_at(h, monkeypatch, "_claim_account_place", written, claims, after)
    _the_account_place_spied(h, monkeypatch, written, handed, returned, seen, recorded, beyond)
    _the_account_place_act_seen(h, monkeypatch, acts)
    result = router.route(typed, decide_only=True)
    (turn,) = acts
    assert turn.user_input == THE_ACCOUNT_ELSEWHERE and turn.original_input != turn.user_input, vars(turn)
    assert [given for _stood, given in handed] == [(THE_ACCOUNT_ELSEWHERE, "run_command", "keyword")], handed
    assert (result.text, result.source, result.handled) == (THE_CODES_OWN_WORDS, "keyword", True), result


def test_the_account_place_entry_stands_where_its_step_stood_and_the_old_step_is_gone():
    steps = router_mod.LADDER_STEPS
    at = steps.index("_claim_account_place")
    assert steps[at - 1:at + 2] == (
        "_claim_bare_affirmative_guard", "_claim_account_place", "_ladder_decomposition")
    assert steps.count("_claim_account_place") == 1 and not hasattr(ConversationRouter, "_ladder_account_place")
    assert router_mod.LADDER_ACTS.count("account_place_read") == 1
    assert router_mod.LADDER_ACTS[-1] == "account_place_read"
    assert [name for name in steps if name.startswith("_ladder_")] == [
        "_ladder_opening", "_ladder_opening_readings", "_ladder_search_word", "_ladder_decomposition"]


def test_the_read_only_gates_record_is_held_while_a_question_is_asked_as_a_reading(h, monkeypatch):
    """A read-only command whose binary is not installed owes a decision record. Asked as a reading, the gate
    writes nothing on the glass trace: the record comes back with the answer, in the shape of a claim's note, and
    asked outside a reading it is written at once."""
    router = h.router
    _said_before(h)
    written: list = []
    monkeypatch.setattr(router_mod.shutil, "which", lambda name: None)
    monkeypatch.setattr(router_mod.glass, "emit", lambda *args, **fields: written.append((args, fields)))
    answer, records, notes = router._asked_as_a_reading(router._posture_firewall)
    assert (answer, written, notes) == (None, [], ())
    assert [(writer, args) for writer, args, _fields in records] == [("emit", ("decision", "readonly_state_gate"))]
    assert dict(dict(records[0][2])["detail"])["verdict"] == "suppressed_missing_binary"
    assert router._posture_firewall() is None
    assert [(args, fields["detail"]["verdict"]) for args, fields in written] == [
        (("decision", "readonly_state_gate"), "suppressed_missing_binary")]


def test_the_selectors_gate_record_is_returned_held_inside_the_router_and_written_at_once_by_its_outer_name(
        h, monkeypatch):
    """The command selector asks the read-only gate for each command of its table and RETURNS the records the gate
    owes: it writes nothing. Asked by the router as a reading (_command_asked), a command whose binary is not
    installed writes nothing on the glass trace and its record comes back held; asked by its outer name, as a
    caller outside the router asks it, the record is written at once."""
    router = h.router
    _said_before(h)
    written: list = []
    monkeypatch.setattr(router_mod.shutil, "which", lambda name: None)
    monkeypatch.setattr(router_mod.glass, "emit", lambda *args, **fields: written.append((args, fields)))
    command, owed = ConversationRouter._command_selected("what printers are set up")
    assert (command, written) == (None, [])
    assert [(event, detail["verdict"]) for event, detail in owed] == [
        ("readonly_state_gate", "suppressed_missing_binary")]
    answer, records, notes = router._asked_as_a_reading(router._command_asked, "what printers are set up")
    assert (answer, written, notes) == (None, [], ())
    assert [(writer, args) for writer, args, _fields in records] == [("emit", ("decision", "readonly_state_gate"))]
    assert dict(dict(records[0][2])["detail"])["verdict"] == "suppressed_missing_binary"
    assert ConversationRouter._natural_language_to_command("what printers are set up") is None
    assert [(args, fields["detail"]["verdict"]) for args, fields in written] == [
        (("decision", "readonly_state_gate"), "suppressed_missing_binary")]


def test_a_question_of_the_package_index_builds_its_reader_without_making_a_directory(h, monkeypatch, tmp_path):
    """The three questions that read the package index or its rollback cache build the package manager's
    repository as a reader: the constructor's making of the cache directories, with the mode it sets, is not run."""
    import pkm.repo
    from intergen.package_questions import PackageRecord, RecordUnreadable
    made: list = []
    monkeypatch.setattr(pkm.repo.RepoManager, "_ensure_cache_dirs", lambda self: made.append("made") or True)
    monkeypatch.setattr(pkm.repo.RepoManager, "_load_repos", lambda self: {})
    monkeypatch.setattr(pkm.repo, "REPO_ROLLBACK_DIR", tmp_path / "no-rollback-cache")
    record = PackageRecord()
    asked = 0
    for ask in (lambda: record.index_entry("a-name"), lambda: record.rollback_copies("a-name"),
                lambda: ConversationRouter._package_in_index(h.router, "a-name")):
        try:
            ask()
        except RecordUnreadable:
            pass
        asked += 1
    assert (asked, made) == (3, [])
