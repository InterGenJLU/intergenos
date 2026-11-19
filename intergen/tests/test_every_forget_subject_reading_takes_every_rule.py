# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Every reading of a forget subject takes every rule of the named forget's reading.

THE DEFECT, read on the tree in intergen/memory.py. The forget parser reads a subject in three places: behind a named
forget's verb (forget, delete the fact, remove the memory, don't remember), behind the reset phrase's noun ("clear all
my facts about my car") and in front of the phrase ("about my car, clear all my facts"). The named reading declined a
subject joined to a second one, and the reset phrase's two readings did not: "clear all my facts about my car and my
bike" was the forget of ONE subject, "my car and my bike", answered "I don't have any memories about 'my car and my
bike'." while both facts stayed stored.

THE RULE. One reading of a subject, _named_subject, serves every place, so each rule holds wherever a subject is read:
the request's closing marks and courtesy end it; a subject that names nothing, or names a sentinel, is declined; a
subject that runs past a sentence's end, or joins a second subject, is declined naming each subject (and the request
behind the end); a clause in front of the forget, or the reset phrase beside it, is declined. Nothing is forgotten on a
joined or a cut subject.

One case a cell, readings by rules; each cell's verdict is in its case's name.
"""
from __future__ import annotations

import pytest

from intergen.memory import MemoryManager, _FORGET_DECLINED
from intergen.tests.routing_suite import harness

READINGS = (
    ("forget", "forget {}"),
    ("delete_the_fact", "delete the fact about {}"),
    ("remove_the_memory", "remove the memory about {}"),
    ("dont_remember", "don't remember {}"),
    ("reset_phrase_behind_its_noun", "clear all my facts about {}"),
    ("reset_phrase_in_front", "about {}, clear all my facts"),
)


def _declined(verdict) -> bool:
    return verdict is not None and verdict == _FORGET_DECLINED


VERDICTS = {
    "is_the_forget_of_the_whole_subject": lambda v: v == "my car" and not _declined(v),
    "is_declined": _declined,
    "is_declined_with_the_clause_behind_the_end": lambda v: (
        _declined(v) and getattr(v, "subjects", None) == ("my car",) and getattr(v, "beside", "") == "what's my ip"),
    "is_declined_naming_each_subject": lambda v: (
        _declined(v) and getattr(v, "subjects", None) == ("my car", "my bike") and getattr(v, "beside", "") == ""),
    "is_declined_as_more_than_the_reset": lambda v: _declined(v) and not getattr(v, "subjects", ()),
    "is_not_a_forget_by_the_imperative_guard": lambda v: v is None,
}


def _wording(reading: str, form: str, rule: str) -> str:
    in_front = reading == "reset_phrase_in_front"
    if rule == "closing_marks_and_courtesy":
        return form.format("my car") + ", please" if in_front else form.format("my car, please")
    if rule == "a_clause_in_front":
        return "tell me a joke, " + form.format("my car") if in_front else "tell me a joke and " + form.format("my car")
    if rule == "the_reset_phrase_beside":
        return form.format("my car") + " and clear all my memories" if in_front else form.format(
            "my car and clear all my memories")
    return form.format({"names_nothing": "it", "a_sentinel": "__ALL__", "a_sentences_end": "my car. what's my ip",
                        "a_second_subject": "my car and my bike"}[rule])


def _cells():
    for reading, form in READINGS:
        for rule, verdict in (("closing_marks_and_courtesy", "is_the_forget_of_the_whole_subject"),
                              ("names_nothing", "is_declined"),
                              ("a_sentinel", "is_declined"),
                              ("a_sentences_end", "is_declined_with_the_clause_behind_the_end"),
                              ("a_second_subject", "is_declined_naming_each_subject"),
                              ("a_clause_in_front", "is_not_a_forget_by_the_imperative_guard"
                               if reading == "dont_remember" else "is_declined"),
                              ("the_reset_phrase_beside", "is_declined_as_more_than_the_reset")):
            yield pytest.param(_wording(reading, form, rule), verdict, id=f"{reading}__{rule}__{verdict}")


CELLS = tuple(_cells())


@pytest.mark.parametrize("text, verdict", CELLS)
def test_the_cell(text, verdict):
    found = MemoryManager.is_forget_request(text)
    assert VERDICTS[verdict](found), (text, verdict, found, getattr(found, "subjects", None),
                                      getattr(found, "beside", None))


def test_every_reading_by_every_rule():
    assert len(CELLS) == 6 * 7


def test_each_verdict_check_sees_a_wrong_verdict():
    """The control: every verdict the cells assert refuses the verdict the defect gave."""
    assert not VERDICTS["is_declined_naming_each_subject"]("my car and my bike")
    assert not VERDICTS["is_declined_with_the_clause_behind_the_end"]("my car. what's my ip")
    assert not VERDICTS["is_the_forget_of_the_whole_subject"]("my car, please")
    assert not VERDICTS["is_declined"]("it")
    assert not VERDICTS["is_declined_as_more_than_the_reset"](MemoryManager.is_forget_request("forget my car and my bike"))
    assert not VERDICTS["is_not_a_forget_by_the_imperative_guard"](_FORGET_DECLINED)


# The reply, read through the router at both floors, with a store of the case's own: the reset phrase's subject joined
# to a second is declined naming both, and nothing is forgotten.
FACTS = (("car", "a red hatchback"), ("bike", "a blue racer"))
RESET_JOINED = ("clear all my facts about my car and my bike", "about my car and my bike, clear all my facts")
INVENTORY = frozenset({"sshd.service", "nginx.service"})


@pytest.fixture(scope="module", params=sorted(harness.FLOORS))
def h(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, INVENTORY)
    try:
        yield made
    finally:
        made.close()


@pytest.mark.parametrize("text", RESET_JOINED)
def test_the_reset_phrase_subject_joined_to_a_second_is_declined_naming_both_and_nothing_is_forgotten(
        h, monkeypatch, tmp_path, text):
    h._fresh("")
    store = MemoryManager(db_path=tmp_path / "facts.db")
    for key, value in FACTS:
        store.store(key, value)
    monkeypatch.setattr(h.router, "_memory", store)
    monkeypatch.setattr(h.router._conv, "memory_session_id", None)
    result = h.router.route(text, decide_only=True)
    assert result.source == "memory", (text, result.source, result.text)
    module = h.router_module
    split = module.analyze_query(module.read_request_frame(text).text, h.router._hardware_tier).needs_decomposition
    verdict = MemoryManager.is_forget_request(text)
    assert verdict == _FORGET_DECLINED, (text, verdict)
    assert result.text == store.format_forget_response(_FORGET_DECLINED if split else verdict), (text, split)
    assert split or ('"my car"' in result.text and '"my bike"' in result.text), result.text
    assert {fact.key for fact in store.list_all()} == {key for key, _value in FACTS}
