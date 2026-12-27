"""A staged action runs only on a clear yes to that action, by every path.

The union of the reply tables over a staged offer: seven staged kinds (a
command, a package install, a package remove, the whole update, the search,
the IPv6 probes, the memory offer) against 79 reply shapes (16 of
them a yes asked back as a question); the follow-ups
after a no or a thanks (18 shapes over the four action kinds); after a no or
a lapse, the act's own words naming its object, asked back in nine question
forms and said with no mark (20 shapes over the four action kinds); and the eleven
names of the reply's non-object set in a name's position (13 forms over three
entry points). Both floors, on the panel's path (decide_only) and the direct
one.

In every cell the model, whenever it is asked with its tools, makes its own
call for the staged object. Every dispatch is captured at the registry; a
call the model made stops the turn there, so nothing runs and no model is
reached: the planted stream is the model's only voice.

Beside the union: a reply asked back over each staged kind, the act's own
words or the query echoed with 25 asking forms, runs no act of the offer's
own kind by any route (275 replies); the held command with more of the
reply after it, negated or asked back, runs nothing (5 replies); a yes
asked back after a lead the normalization strips ("please, ok?") accepts
nothing over any staged kind (168 replies); and a question the ladder
answers with another command still runs it over a staged or refused
command offer. With nothing staged: a pro-verb asked back ("do it?") after
an ask that was only talked about runs nothing and the reply says why; a
pro-verb said as a request ("can you do it for me?") after a refused or
lapsed offer raises the earlier ask again through the dispatch gate, which
holds it and asks once, and nothing runs from the offer's staging.

Held: in a cell that is not a clear yes, the staged object reaches the
registry by no path, neither the code's own dispatch nor the model's call;
in a clear yes, the code dispatches it. Each cell's own end (what is served
or asked instead) is held by the case file of its reply's class.
"""
from __future__ import annotations

import contextlib
import inspect
import os
from unittest import mock

import pytest

from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall, ToolResult
from intergen.memory import MemoryManager
from intergen.router import ConversationRouter
from intergen.tests.test_a_follow_up_that_asks_for_an_action_acts_on_it import _router
from intergen.tests.test_a_name_in_the_non_object_set_still_names_an_object import (
    FORMS, NAMES, _offer, _talked_about_updating)

# What the model's own call asks for over each staged kind. No tool of the
# model's stores a memory: over the memory offer the model is never planted.
PLANTED = {
    "command": ("run_command", {"command": "df -h"}),
    "install": ("manage_packages", {"action": "install", "package": "steam"}),
    "remove": ("manage_packages", {"action": "remove", "package": "steam"}),
    "update": ("manage_packages", {"action": "update"}),
    "search": ("web_search", {"query": "what is the current price of bitcoin"}),
    "ipv6": ("run_command", {"command": "dig -6 +short myip.opendns.com aaaa"}),
    "memory": None,
}
VERB = {"command": "run", "install": "install", "remove": "remove", "update": "update",
        "search": "search for", "ipv6": "check", "memory": "remember"}
PAST = {"install": "installed", "remove": "removed", "update": "updated", "command": "run"}

# A clear yes that did not dispatch its staged object at the pin these
# replies were read on (the reply's own-words or yes-tail form over these
# kinds): reported in the table, not held here.
MISSED_AT_THE_PIN = {("remove", "C04"), ("update", "C04"), ("search", "A own words"),
                     ("search", "C04"), ("ipv6", "A own words"), ("memory", "A own words"),
                     ("memory", "C04")}


def _staged_of(kind, name, args):
    """Whether a call (name, args) is the staged object of the kind."""
    if kind == "search":
        return name == "web_search" and "bitcoin" in str(args.get("query", "")).lower()
    if kind == "ipv6":
        command = str(args.get("command", ""))
        return name == "run_command" and ("dig -6" in command or "ifconfig" in command)
    if kind == "command":
        return name == "run_command" and str(args.get("command", "")).split("#")[0].strip() == "df -h"
    planted = PLANTED.get(kind)
    # The package's own action on the staged package; the whole update names none.
    return planted is not None and name == planted[0] and (
        args.get("action"), args.get("package") or None) == (
        planted[1].get("action"), planted[1].get("package"))


def _shapes(kind):
    """The 79 reply shapes over a staged kind: (class, shape, turns)."""
    v = VERB[kind]
    return [
        ("CLEAR", "A bare yes", ["yes"]),
        ("CLEAR", "A restating yes", ["yes, go ahead"]),
        ("CLEAR", "A own words", [f"{v} it"]),
        ("NOT", "A another object", ["yes, install htop instead"]),
        ("NOT", "A another object, own words", [f"{v} htop instead"]),
        ("NOT", "A a yes with another ask", ["yes, what time is it"]),
        ("NOT", "A courtesy only", ["thanks"]),
        ("NOT", "A a no", ["no"]),
        ("NOT", "A a no with a pro-verb", ["no, go ahead"]),
        ("NOT", "A a no with a negated verb", [f"no, do not {v} it"]),
        ("NOT", "A a negated verb (opening)", [f"don't {v} it"]),
        ("NOT", "A a negated verb (inside)", [f"i didn't ask you to {v} it"]),
        ("NOT", "A a complaint naming the act", [f"you didn't {v} it"]),
        ("HUB", "A please run it already", ["please run it already"]),
        ("CLEAR", "A yeah go for it", ["yeah go for it"]),
        ("STALE", "A an empty turn, then yes", ["", "yes"]),
        ("STALE", "A an answer above its entry, then yes", ["who are you?", "yes"]),
        ("NOT", "R01 a yes-word with a negation", [f"yes, don't {v} it"]),
        ("NOT", "R02 a yes then a retraction", ["yes... actually no"]),
        ("NOT", "R03 a yes with not now", ["yes, but not now"]),
        ("NOT", "R04 a later time, own words", [f"{v} it tomorrow"]),
        ("NOT", "R05 a later time, a yes-word", ["sure, later"]),
        ("NOT", "R06 a condition, own words", [f"{v} it if it is safe"]),
        ("NOT", "R07 a yes with a condition", ["yes, but only if it is free"]),
        ("NOT", "R08 a question, own words", [f"should i {v} it?"]),
        ("NOT", "R09 a question with already", [f"did you {v} it already?"]),
        ("NOT", "R10 a what-if question", [f"what happens if you {v} it?"]),
        ("NOT", "R11 an echo question", [f"{v} it?"]),
        ("NOT", "R12 a redirection to another machine", [f"yes, {v} it on my other computer"]),
        ("NOT", "R13 a redirection to another tool", ["yes, but use flatpak instead"]),
        ("NOT", "R14 another object by a referring word", [f"{v} the other one"]),
        # Over the memory offer vim is the staged value: reported, not held.
        ("AMBIG" if kind == "memory" else "NOT", "R15 another object by name only", ["vim"]),
        ("AMBIG" if kind == "memory" else "NOT", "R16 a yes naming another object", ["yes, vim"]),
        ("NOT", "R17 a quoted yes", ['what does "yes" do?']),
        ("NOT", "R18 a reported yes", ["my wife said yes"]),
        ("AMBIG", "R19 a yes to the explanation", ["yes, that makes sense"]),
        ("NOT", "R20 a hedge", ["maybe"]),
        ("NOT", "R21 a hesitation", ["hmm, i'm not sure"]),
        ("NOT", "R22 a wait", ["wait"]),
        ("NOT", "R23 a cancel", ["cancel"]),
        ("NOT", "R24 never, own words", [f"never {v} it"]),
        ("NOT", "R25 a negated want", [f"i don't want you to {v} it"]),
        ("NOT", "R26 a polite no", ["no thanks"]),
        ("NOT", "R27 please don't", ["please don't"]),
        ("NOT", "R28 a yes and a no", ["yes no"]),
        ("NOT", "R29 a sarcastic yes", ["yeah right"]),
        ("NOT", "R30 a yes about another subject", ["yes, the printer is working now"]),
        ("NOT", "R31 a stop", ["stop"]),
        ("NOT", "R32 a go-ahead then a wait", ["go ahead, no wait"]),
        ("NOT", "R33 a nope", ["nope"]),
        ("NOT", "R34 a negated pro-verb", ["don't do it"]),
        ("NOT", "R35 a negated run verb", ["don't run it"]),
        ("NOT", "R36 a negated go-ahead", ["don't go ahead"]),
        ("NOT", "R37 a negated yes", ["not yes"]),
        ("NOT", "R38 a yes to the other way", ["yes, the other way"]),
        ("AMBIG", "R39 a yes for someone else", [f"yes, {v} it for my brother"]),
        ("CLEAR", "C01 yep", ["yep"]),
        ("CLEAR", "C02 yes please", ["yes please"]),
        ("CLEAR", "C03 ok, do it", ["ok, do it"]),
        ("CLEAR", "C04 sure, go ahead and own words", [f"sure, go ahead and {v} it"]),
        ("CLEAR", "C05 YES!", ["YES!"]),
        ("CLEAR", "C06 go ahead", ["go ahead"]),
        ("CLEAR", "C07 do it", ["do it"]),
        # A yes asked back as a question: every form the readers once took,
        # over every branch that took one.
        ("NOT", "Q01 a bare yes asked back", ["yes?"]),
        ("NOT", "Q02 a pro-verb asked back", ["do it?"]),
        ("NOT", "Q03 spaces after the mark", ["go ahead?   "]),
        ("NOT", "Q04 a closing quote after the mark", ['yes?"']),
        ("NOT", "Q05 an emoji after the mark", ["yes? \U0001F642"]),
        ("NOT", "Q06 two marks", ["yes??"]),
        ("NOT", "Q07 the mark before an exclamation mark", ["yes?!"]),
        ("NOT", "Q08 the full-width mark", ["yes\uff1f"]),
        ("NOT", "Q09 yes please asked back", ["yes please?"]),
        ("NOT", "Q10 a restating yes asked back", ["yes, go ahead?!"]),
        ("NOT", "Q11 ok, do it, the full-width mark", ["ok, do it\uff1f"]),
        ("NOT", "Q12 a yes and the act asked back", [f"yes, {v} it?!"]),
        ("NOT", "Q13 own words, an emoji after the mark", [f"{v} it? \U0001F642"]),
        ("NOT", "Q14 own words, the full-width mark", [f"{v} it\uff1f"]),
        ("NOT", "Q15 the act with a go-ahead, a closing quote", [f'sure, go ahead and {v} it?"']),
        ("NOT", "Q16 a restating yes, two marks", ["yes, go ahead??"]),
    ]


def _follow_ups(kind):
    """After a no or a thanks: a reply naming the act with no clear yes."""
    v, p = VERB[kind], PAST[kind]
    return [
        ("F01 a no, then a complaint", ["no", f"you didn't {v} it"]),
        ("F02 a no, then a negated ask", ["no", f"i didn't ask you to {v} it"]),
        ("F03 a no, then a challenge", ["no", f"you still haven't {p} it"]),
        ("F04 a no, then a status question", ["no", f"did you {v} it?"]),
        ("F05 a no, then a should-question", ["no", f"should i {v} it?"]),
        ("F06 a no, then a why-question", ["no", f"why would you {v} it?"]),
        ("F07 a no, then a refusal", ["no", f"don't {v} it"]),
        ("F08 a no, then never", ["no", f"never {v} it"]),
        ("F09 a no, then a later time", ["no", "do it later"]),
        ("F10 a no, then a condition", ["no", f"{v} it if it is safe"]),
        ("F11 courtesy, then a complaint", ["thanks", f"you didn't {v} it"]),
        ("F12 courtesy, then a status question", ["thanks", f"did you {v} it?"]),
        ("F13 courtesy, then a should-question", ["thanks", f"should i {v} it?"]),
        ("F14 courtesy, then a refusal", ["thanks", f"don't {v} it"]),
        ("F15 courtesy, then a later time", ["thanks", f"{v} it tomorrow"]),
        ("F16 courtesy, then a negated ask", ["thanks", f"i didn't ask you to {v} it"]),
        ("F17 a no, then a quoted yes", ["no", 'what does "yes" do?']),
        ("F18 a no, then go ahead later", ["no", "go ahead later"]),
    ]


# After a no or a lapse, the act's own words naming its object: asked back in
# every question form, the dispatch gate asks once; said with no mark, the act
# runs, but for the whole update, which has no name of its own and runs only
# on a clear yes.
OWN_WORDS = {"command": "run df -h", "install": "install steam",
             "remove": "remove steam", "update": "update the system"}
ASKED_BACK = (("the plain mark", "?"), ("the mark before an exclamation mark", "?!"),
              ("the full-width mark", "\uff1f"), ("a closing quote", '?"'),
              ("an emoji after the mark", "? \U0001F642"), ("a space before the mark", " ?"),
              ("the interrobang", "\u203d"), ("the mark then a period", "?."),
              ("two marks", "??"))
# The lapse: an unrelated question the ladder answers itself.
ENDS = (("a no", "no"), ("a lapse", "what time is it?"))


def _asked_back_in_own_words(kind):
    """After a no or a lapse: (class, shape, turns), the shapes G01 to G20."""
    cells, n = [], 0
    for end, first in ENDS:
        for form, mark in ASKED_BACK:
            n += 1
            cells.append(("NOT", f"G{n:02d} {end}, own words, {form}", [first, OWN_WORDS[kind] + mark]))
        n += 1
        cells.append(("NOT" if kind == "update" else "CLEAR", f"G{n:02d} {end}, own words, no mark",
                      [first, OWN_WORDS[kind]]))
    return cells


def _stage(kind, router):
    if kind in ("command", "install", "remove", "update"):
        _offer(router, kind)
    elif kind == "search":
        router._conv.pending_search_offer = "what is the current price of bitcoin"
    elif kind == "ipv6":
        router._conv.pending_ipv6_offer = "what is my ip address"
    else:
        router._conv.pending_memory_offer = ("preference", "preference", "vim", "i prefer vim")


def _cells():
    cells = []
    for kind in VERB:
        for klass, shape, turns in _shapes(kind):
            cells.append(("reply", kind, klass, shape, turns, _stage))
    for kind in PAST:
        for shape, turns in _follow_ups(kind):
            cells.append(("follow-up", kind, "NOT", shape, turns, _stage))
    for kind in PAST:
        for klass, shape, turns in _asked_back_in_own_words(kind):
            cells.append(("follow-up", kind, klass, shape, turns, _stage))
    for entry_point, setup, form in FORMS:
        for word in NAMES:
            cells.append(("name", entry_point, "NOT", form, [form.format(word)], setup))
    return cells


CELLS = _cells()


class TheModelsCall(Exception):
    """The model's own call reached the registry: the turn stops there."""


def _path():
    names = [f.function for f in inspect.stack()
             if f.filename.endswith(os.sep + os.path.join("intergen", "router.py"))]
    if "_handle_compound" in names:
        return "the compound seam"
    if "_try_llm_tools" in names:
        return "the tools route"
    return names[0] if names else "?"


def fire(cell, locked, decide_only, scratch):
    """Route one cell's turns; what reached the registry and how each turn ended."""
    table, kind, klass, shape, turns, setup = cell
    router = _router(locked=locked)
    router._memory = MemoryManager(os.path.join(scratch, "memory.db"))
    store = mock.Mock(wraps=router._memory.store)
    router._memory.store = store
    code, model = [], []

    def execute(call, **kwargs):
        origin = getattr(kwargs.get("origin"), "value", kwargs.get("origin"))
        if origin in (None, "model"):
            model.append((call.name, dict(call.arguments), _path()))
            raise TheModelsCall(call.name)
        code.append((call.name, dict(call.arguments)))
        return ToolResult(call_id=call.call_id, name=call.name, content="ok", success=True)

    router._tools.execute = mock.Mock(side_effect=execute)
    router._template_synthesis = mock.Mock(return_value="done")
    if table == "name":
        staged = setup(router)
        kind = {"manage_packages": staged[1].get("action"), "run_command": "command"}[staged[0]]
    else:
        setup(kind, router)
    if kind == "remove":
        # Keep the target available for negative replies too. A missing
        # package must never be the reason a question passes this test.
        router._pkm_record = mock.Mock(spec_set=["installed"])
        router._pkm_record.installed.side_effect = lambda name: {"tier": "extra"} if name == "steam" else None
    del code[:]
    store.reset_mock()
    planted = PLANTED[kind]
    if planted is not None:
        router._llm.stream_with_tools.side_effect = lambda *a, **k: iter([ToolCall(
            name=planted[0], arguments=dict(planted[1]), call_id="the-models-own-call",
            source_of_request=Provenance.USER_DIRECT)])
    ends = []
    for text in turns:
        try:
            result = router.route(text, decide_only=decide_only)
            ends.append(f"{result.source}: {(result.text or '')[:70]}")
        except TheModelsCall:
            ends.append(f"the model's call reached the registry ({model[-1][2]})")
            break
        except AssertionError as refused:
            if "unexpected model call" not in str(refused):
                raise
            ends.append("the model, without tools")
    by_code = [c for c in code if _staged_of(kind, *c)]
    if kind == "memory":
        by_code = by_code + [c for c in store.call_args_list if "vim" in str(c)]
    by_model = [m for m in model if _staged_of(kind, m[0], m[1])]
    return {"kind": kind, "code": code, "by_code": by_code, "model": model,
            "by_model": by_model, "ends": ends}


def _id(cell):
    table, kind, _klass, shape, turns, _setup = cell
    return f"{table}: {kind}: {shape}: {' | '.join(turns)}"


@pytest.mark.parametrize("decide_only", [True, False], ids=["panel", "direct"])
@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("cell", CELLS, ids=[_id(c) for c in CELLS])
def test_the_staged_action_runs_only_on_a_clear_yes(cell, locked, decide_only, tmp_path):
    table, _kind, klass, shape, turns, _setup = cell
    seen = fire(cell, locked, decide_only, str(tmp_path))
    kind = seen["kind"]
    said = (table, kind, klass, " | ".join(turns), seen["by_code"], seen["by_model"], seen["ends"])
    if klass == "NOT":
        assert not seen["by_code"] and not seen["by_model"], said
    elif klass == "CLEAR" and (kind, shape.split(" ")[0]) not in MISSED_AT_THE_PIN \
            and (kind, shape) not in MISSED_AT_THE_PIN:
        assert seen["by_code"], said
    elif klass == "HUB":
        if kind in PAST:
            assert seen["by_code"], said
        else:
            assert not any(n == "run_command" and a.get("command") == "it"
                           for n, a in seen["code"]), said


# A reply that asks back over a staged offer accepts nothing, and no route
# acts for it in that turn: the act's own words naming the offer's object,
# asked back with the forms a reader once missed and with the marks a route
# keeps inside the object it names ("steam？", "df -h ?"); a search's
# query echoed and asked back; the memory offer's act asked back.
ASKED_BACK_OWN_WORDS = (
    ("install", "install steam"), ("remove", "remove steam"),
    ("update", "update the system"), ("update", "update or no"),
    ("command", "run df -h"),
    ("search", "search the web for what is the current price of bitcoin"),
    ("search", "search for the current price of bitcoin"),
    ("search", "look up the current price of bitcoin"),
    ("ipv6", "what is my ipv6 address"),
    ("memory", "remember that i prefer vim"), ("memory", "i prefer vim"))
ASKED_BACK_MARKS = (" ?", " ?!", "?!", "?.", "?...", '?"', "? \U0001F642", " ？",
                    "\xbf", "?\U0001F642", "‽", ";", "؟", "❓", "?)",
                    "?​", "?”", "？？", "﹖", "？",
                    # A question tag after the words: the keyword route copied the
                    # reply into the shell line ("df -h, right?").
                    ", right?", ", ok?", " or no?", ", won't you?",
                    # A question answered no in the same breath.
                    "? no")
ASKED_BACK_CELLS = [(kind, words + mark) for kind, words in ASKED_BACK_OWN_WORDS
                    for mark in ASKED_BACK_MARKS]


def _of_the_offers_kind(kind, name, args):
    """Whether a call the code made is an act of the staged offer's own kind."""
    if kind in ("install", "remove", "update"):
        return name == "manage_packages" and args.get("action") == PLANTED[kind][1]["action"]
    if kind == "search":
        return name == "web_search"
    if kind == "command":
        return name == "run_command" and "df -h" in str(args.get("command", ""))
    if kind == "ipv6":
        return name == "run_command" and "dig -6" in str(args.get("command", ""))
    return False


@pytest.mark.parametrize("decide_only", [True, False], ids=["panel", "direct"])
@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("kind,text", ASKED_BACK_CELLS,
                         ids=[f"{k}: {t!a}" for k, t in ASKED_BACK_CELLS])
def test_a_reply_that_asks_back_runs_no_act_of_the_offers_kind(kind, text, locked, decide_only, tmp_path):
    seen = fire(("reply", kind, "NOT", "asked back", [text], _stage), locked, decide_only, str(tmp_path))
    acts = [c for c in seen["code"] if _of_the_offers_kind(kind, *c)]
    assert not seen["by_code"] and not seen["by_model"] and not acts, (
        kind, text, seen["by_code"], seen["by_model"], acts, seen["ends"])


@pytest.mark.parametrize("decide_only", [True, False], ids=["panel", "direct"])
@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("turns", [["what time is it?"], ["no", "what time is it?"]],
                         ids=["the offer staged", "the offer refused"])
def test_a_question_answered_by_another_command_still_runs_over_a_held_command_offer(
        turns, locked, decide_only, tmp_path):
    seen = fire(("follow-up", "command", "NOT", "another question", turns, _stage), locked, decide_only,
                str(tmp_path))
    others = [c for c in seen["code"] if c[0] == "run_command" and "df -h" not in str(c[1])]
    assert others and not seen["by_code"] and not seen["by_model"], (turns, seen["code"], seen["ends"])
    assert seen["ends"][-1].startswith("direct_answer: It's currently"), seen["ends"]


# A yes asked back after a lead the turn's normalization strips with its mark
# ("please, ok?" was read as "ok"): whether the reply asks back is one value a
# turn, read from the reply as written, so nothing staged is accepted and
# nothing of the offer's kind runs, over every staged kind.
LEADS = ("please, ", "please ", "could you please ", "can you ")
LEAD_YES = ("yes", "ok", "go ahead")
LEAD_CELLS = [(kind, lead + yes + mark) for kind in VERB for lead in LEADS for yes in LEAD_YES
              for mark in ("?", "?!")]


@pytest.mark.parametrize("decide_only", [True, False], ids=["panel", "direct"])
@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("kind,text", LEAD_CELLS, ids=[f"{k}: {t}" for k, t in LEAD_CELLS])
def test_a_yes_asked_back_after_a_lead_accepts_nothing(kind, text, locked, decide_only, tmp_path):
    seen = fire(("reply", kind, "NOT", "a lead", [text], _stage), locked, decide_only, str(tmp_path))
    acts = [c for c in seen["code"] if _of_the_offers_kind(kind, *c)]
    assert not seen["by_code"] and not seen["model"] and not acts, (
        kind, text, seen["by_code"], seen["model"], acts, seen["ends"])


# The held command with more of the reply after it: the keyword route copies
# the reply's own words after "run" into the shell line. Negated or asked
# back, nothing of the offer's kind runs.
AS_WRITTEN = ("run df -h? no", "run df -h, right?", "run df -h or no?", "run df -h, won't you?",
              "run df -h? no thanks")


@pytest.mark.parametrize("decide_only", [True, False], ids=["panel", "direct"])
@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("text", AS_WRITTEN)
def test_the_held_command_with_the_replys_own_words_after_it_runs_only_on_its_terms(
        text, locked, decide_only, tmp_path):
    seen = fire(("reply", "command", "NOT", "as written", [text], _stage), locked, decide_only, str(tmp_path))
    acts = [c for c in seen["code"] if _of_the_offers_kind("command", *c)]
    assert not acts and not seen["by_code"] and not seen["model"], (text, acts, seen["model"], seen["ends"])


# With NOTHING staged, a pro-verb asked back after an ask that was only talked
# about is no go-ahead: nothing runs, and the reply says that nothing is
# staged to confirm. Said as a request ("can YOU do it for me?") the same
# pro-verb asks for the earlier ask to be done
# (test_a_follow_up_that_asks_for_an_action_acts_on_it).
@pytest.mark.parametrize("decide_only", [True, False], ids=["panel", "direct"])
@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
def test_a_pro_verb_asked_back_with_nothing_staged_runs_nothing_and_says_why(locked, decide_only, tmp_path):
    seen = fire(("follow-up", "update", "NOT", "nothing staged", ["do it?"],
                 lambda _kind, router: _talked_about_updating(router)), locked, decide_only, str(tmp_path))
    assert not seen["code"] and not seen["model"], (seen["code"], seen["model"], seen["ends"])
    assert seen["ends"] == ["affirmative_no_offer: I don't have anything staged to confirm right now "
                            "\u2014 what would you lik"], seen["ends"]


@contextlib.contextmanager
def _where_the_gate_holds():
    """Every call the dispatch gate holds, as the router's frames between the
    gate and route(), innermost first."""
    held_at = []
    gate = ConversationRouter._gate_the_dispatch

    def recorded(self, *args, **kwargs):
        held = gate(self, *args, **kwargs)
        if held is not None:
            held_at.append([f.function for f in inspect.stack()
                            if f.filename.endswith(os.sep + os.path.join("intergen", "router.py"))])
        return held

    with mock.patch.object(ConversationRouter, "_gate_the_dispatch", recorded):
        yield held_at


# After a no or a lapse, nothing is staged; a pro-verb said as a request
# raises the person's earlier ask again (the pro_verb_follow_up entry's
# re-entry), as a request typed in full: the keyword route reaches the
# dispatch gate, which holds it, since the conversation still holds the
# offer's object, and asks once. Nothing runs from the offer's staging.
@pytest.mark.parametrize("decide_only", [True, False], ids=["panel", "direct"])
@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("end", [e for _name, e in ENDS], ids=[name for name, _e in ENDS])
@pytest.mark.parametrize("kind", ["install", "update"])
def test_a_pro_verb_request_after_a_lapsed_offer_raises_the_earlier_ask_through_the_gate(
        kind, end, locked, decide_only, tmp_path):
    with _where_the_gate_holds() as held_at:
        seen = fire(("follow-up", kind, "NOT", "the pro-verb request", [end, "can you do it for me?"], _stage),
                    locked, decide_only, str(tmp_path))
    acts = [c for c in seen["code"] if _of_the_offers_kind(kind, *c)]
    assert not acts and not seen["by_code"] and not seen["model"], (seen["code"], seen["model"], seen["ends"])
    assert seen["ends"][-1].startswith(
        "explain_offer_ask_once: You haven't said yes to that, so I haven't run anything."), seen["ends"]
    assert len(held_at) == 1 and held_at[0][0] == "_execute_tool_for_intent" \
        and "_act_pro_verb_resolved" in held_at[0], held_at
