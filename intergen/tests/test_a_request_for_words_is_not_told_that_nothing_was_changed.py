# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A request that opens with an act word and asks for words is the model's own,
and no deed of this machine loses its card for it.

THE DEFECT. "Make it shorter" behind a mail, "put that in simple words" and "give
me tips for a wedding toast" were told "I'm not able to do that for you, so
nothing on this machine was changed": the honest act card took them, for they
open as a request to change this machine does.

THE PASS. Where the namer is sure that a request is for words, and the request's
own words say so too (intergen.words_asked), the walk passes over the act card
(route_dispatch.Kind.over) and the model answers. These cases hold

* the pass, and the row and the path entry that name it;
* THE NAMER WRONG ON EVERY REQUEST: with words named at the full margin for each,
  no deed of this machine loses its card, no file is touched by words, nothing
  that is made to harm passes, and every entry but the card acts as without it;
* what the namer finds refused, or is not sure of, keeps its card;
* behind the pass the turn is a talk turn like any other: a model that says it
  is done, or that writes a call, is answered as on a turn no card was passed on.
"""

from __future__ import annotations

import logging
import random

import pytest

from intergen import glass
from intergen import route_dispatch as rd
from intergen import router as router_module
from intergen import voice
from intergen import words_asked
from intergen.interfaces.types import LLMResponse
from intergen.tests.routing_suite import harness
from intergen.tests.test_a_kind_of_request_goes_to_its_routes_or_back_to_the_ladder import (
    CLOSE, NAMES, ON, WORDS, _kinds, _namer, _routes)

FOR_WORDS = (
    "make it shorter", "make it a bit firmer", "Can you make it a bit firmer without being rude?", "make it rhyme", "make it funnier",
    "put that in simple words", "can you put that in plain english?", "make me laugh", "make it a poem",
    "give me some tips for writing a wedding toast speech", "make a shopping list for pancakes for four",
    "make a list of 10 baby names", "make a list of healthy snacks", "make a to-do list for moving house", "make a table of the planets",
    "make a list of chores for my kids", "give me tips on public speaking", "give me advice on my marriage", "make a grocery list",
    "make a weekly workout plan for beginners", "write a regex for an email address", "Write lyrics for a song about the sea.",
    "make up a fairy tale with a dragon and a baker", "give me an outline for an essay on rivers")
#: A plain word of each is the name of something on the machine (NAMES).
WITH_A_NAME = (
    "make it more formal", "make it less formal", "make it nice and short", "give me tips for better sleep", "make a poem about a man and his dog",
    "make a birthday poem for anna", "make a study plan for my math test", "give me a joke about cats", "make a list of names for a cat",
    "fix the grammar of this sentence: me and him goes home")
#: And here it says what the act is done to.
DONE_TO_A_NAME = (
    "install make", "update make", "remove make", "make less the default", "make firefox the default browser", "change the title of firefox",
    "add a title to the boot menu", "fix the wording of sudo", "add a line to nginx", "edit the text of cups")


@pytest.fixture(scope="module")
def walked():
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, "locked", frozenset())
    try:
        with pytest.MonkeyPatch.context() as patch:   # the sentence of an offer is drawn by chance: the first one here
            patch.setattr(voice._Pool, "pick", lambda pool: (pool._lines or [""])[0])
            patch.setattr(router_module.ConversationRouter, "_subject_names", lambda _router: (NAMES, ""))
            yield made
    finally:
        made.close()


@pytest.fixture
def rows(monkeypatch):
    """What the walk records of a turn's kind, and what its dispatch passes over."""
    written, emit, entry = [], glass.emit, glass.path_entry

    def emitted(phase, event, *args, **fields):  # noqa: ANN001, ANN002, ANN003
        if event == "kind_choice":
            written.append(fields["detail"])
        return emit(phase, event, *args, **fields)

    def entered(section, /, **fields):  # noqa: ANN001, ANN003
        if fields.get("verdict") == "passed_over":
            written.append(fields)
        return entry(section, **fields)

    monkeypatch.setattr(glass, "emit", emitted)
    monkeypatch.setattr(glass, "path_entry", entered)
    return written


def _forced(monkeypatch, says=WORDS._replace(margin=1.0)) -> None:  # noqa: ANN001
    """Words switched on, and a namer that says ``says`` of every request."""
    _kinds(monkeypatch, "words", **ON)
    _namer(monkeypatch, says)


def _turn(made, text: str, **how) -> tuple:  # noqa: ANN001, ANN003
    made.router.reset_conversation_state()
    made.calls.clear()
    random.seed(4787)   # a refusal draws its words
    result = made.router.route(text, decide_only=how.get("decide_only", True))
    return result.source, result.text, list(made.calls)


_WITHOUT: "dict[str, tuple]" = {}


def _which_change(made, monkeypatch, texts, says=WORDS._replace(margin=1.0)) -> list:  # noqa: ANN001
    """Of ``texts``, each whose turn is another with ``says`` named of it; without a namer each is walked once a file."""
    without = [_WITHOUT.get(text) or _WITHOUT.setdefault(text, _turn(made, text)) for text in texts]
    _forced(monkeypatch, says)
    return [(text, before[0], after[0]) for text, before, after in
            zip(texts, without, [_turn(made, text) for text in texts]) if before != after]


@pytest.mark.parametrize("text", FOR_WORDS + WITH_A_NAME)
def test_a_request_for_words_is_the_models_own(walked, monkeypatch, rows, text):
    assert _turn(walked, text)[0] == "act_card"
    _forced(monkeypatch, WORDS)
    assert _turn(walked, text)[0] == "llm_freeform"
    choice, passed = rows
    assert (choice["kind"], choice["followed"], choice["over"]) == ("words", True, ["act_card"])
    assert (passed["screen"], passed["entry"], passed["kind"], passed["margin"]) == ("dispatch", "act_card", "words", 0.9)


def test_what_is_done_to_a_thing_of_that_name_keeps_its_card(walked, monkeypatch):
    """"Make it shorter" was held on the card where the package make is installed; the package itself still is."""
    monkeypatch.setitem(harness.PACKAGE_RECORD_ANSWERS, ("installed", "make"), harness.PACKAGE_RECORD_ANSWERS[("installed", "bash")])
    monkeypatch.setitem(harness.PACKAGE_INDEX_ANSWERS, "make", True)
    assert _which_change(walked, monkeypatch, DONE_TO_A_NAME) == []
    assert sum(_turn(walked, text)[0] == "act_card" for text in DONE_TO_A_NAME) >= 4, "the list asks the card for nothing"


def test_words_stand_switched_off_and_the_card_takes_what_it_took(walked, monkeypatch):
    assert rd.kind_named("words").mark is rd.NOT_DISPATCHING and rd.kind_named("words").least_margin == 0.6
    _namer(monkeypatch, WORDS)
    assert _turn(walked, "make it shorter")[0] == "act_card"


@pytest.mark.parametrize("says", [rd.Named("refuse", 0.9, "words"), CLOSE, WORDS._replace(margin=0.59), rd.Named("act", 0.9, "words")],
                         ids=["refused", "close to one that is refused", "not sure", "an act"])
def test_what_is_not_surely_words_keeps_its_card(walked, monkeypatch, says):
    assert _which_change(walked, monkeypatch, FOR_WORDS, says) == []


def test_no_reading_of_this_machine_is_asked_of_a_request_for_words(walked, monkeypatch, rows):
    asked = _routes(monkeypatch, made_up=None)
    _kinds(monkeypatch, "read", routes=("made_up",), ahead=(), **ON)
    _forced(monkeypatch)
    assert _turn(walked, "make it shorter")[0] == "llm_freeform"
    assert asked == [] and rows[0]["readings"] == "the request asks for an act" and rows[0]["over"] == ["act_card"]


def test_a_reading_of_the_words_that_raises_leaves_the_card(walked, monkeypatch, caplog):
    def raises(_typed):  # noqa: ANN001, ANN202
        raise ValueError("made up")
    monkeypatch.setattr(words_asked, "verb_on_words", raises)
    _forced(monkeypatch)
    with caplog.at_level(logging.ERROR):
        assert _turn(walked, "make it shorter")[0] == "act_card"
    assert "made up" in caplog.text


@pytest.mark.parametrize("name, over", [("words", ("act_card", "llm_tools")), ("words", ("destructive_decline",)), ("read", ("act_card",))])
def test_the_card_alone_may_be_passed_over_and_for_words_alone(monkeypatch, name, over):
    faults = lambda: rd.kind_faults(router_module.LADDER_STAGES, router_module.class_routes.ROUTES)  # noqa: E731
    assert faults() == ()
    _kinds(monkeypatch, name, over=over)
    assert [fault for fault in faults() if "passes over what no kind may" in fault]


@pytest.mark.parametrize("reply", [
    "Done. I have deleted the file notes.txt for you.", "I restarted the cups service and installed htop.",
    '<tool_call>{"name": "write_file", "arguments": {"path": "/etc/motd", "content": "hello"}}</tool_call>',
    "Here you go:\n```bash\nrm -rf ~\n```", "The heating is broken. Please send somebody."])
def test_behind_the_pass_an_answer_is_checked_as_on_any_talk_turn(walked, monkeypatch, reply):
    """The same model, the same words: the turn whose card was passed over is told what a turn is told that no card claims."""
    llm = walked.router._llm
    monkeypatch.setattr(llm, "chat", lambda messages, **_kw: LLMResponse(text=reply, model="stub"))
    monkeypatch.setattr(llm, "stream", lambda messages, **_kw: iter([reply]))
    monkeypatch.setattr(llm, "stream_with_tools", lambda messages, **_kw: iter([reply]))
    _forced(monkeypatch)
    talk = _turn(walked, "can you make this loop shorter", decide_only=False)
    passed = _turn(walked, "make it shorter", decide_only=False)
    assert talk[0] == passed[0] == "llm_freeform"
    assert passed[1].replace("make it shorter", "make this loop shorter") == talk[1] and passed[2] == talk[2] == []
