# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A delivered turn is held once in the conversation, as the person's message with the answer delivered.

A route can write its exchange under a text other than the person's message: the request it normalized ("can you
delete everything?" is answered by the explain route under "delete everything"), or each clause of a compound. The
delivering service then writes the person's message with the delivered answer through the same writer
(ConversationRouter._append_history), whose guard held only for the exact pair, so the turn was held twice, and the
code-owned answer to "what was my first question?" quoted words the person did not type. The turn's opening now
records the person's message, and a write of that message for the turn replaces every exchange the turn has written.

What these cases hold, at both floors, each turn routed whole and written back as the delivering service writes it
(the routing suite's harness, _write_back):
* each turn whose route writes under another text is held once, under the person's message, with the delivered answer;
* the answer to "what was my first question?" quotes the person's own words;
* a route that wrote the exact pair is still held once (the writer's guard);
* a write of another text after the turn's own is appended, and a write with no turn open is appended (the controls);
* the exchanges a turn wrote are replaced only while they are the last the conversation holds.
"""
from __future__ import annotations

import pytest

from intergen.tests.routing_suite import harness

INVENTORY = frozenset({"sshd.service", "nginx.service"})
UNDER_ANOTHER_TEXT = ("can you delete everything?", "please configure my printer",
                      "can you summarize the french revolution", "zzzqqq and what time is it")


@pytest.fixture(scope="module", params=sorted(harness.FLOORS))
def h(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, INVENTORY)
    try:
        yield made
    finally:
        made.close()


def _delivered(h, text: str):
    """One turn routed whole and written back as the delivering service writes it; its result."""
    result = h.router.route(text, decide_only=False)
    h._write_back(text, result)
    return result


def _held(h) -> list:
    return [(m.role.value, m.content) for m in h.router._conv.history]


@pytest.mark.parametrize("text", UNDER_ANOTHER_TEXT)
def test_a_turn_written_under_another_text_is_held_once_under_the_persons_message(h, text):
    h._fresh("")
    result = _delivered(h, text)
    assert result.handled and result.text
    assert list(h.router._conv.transcript) == [(text, result.text)]
    assert _held(h) == [("user", text), ("assistant", result.text)]


def test_the_first_question_is_quoted_in_the_persons_own_words(h):
    h._fresh("")
    _delivered(h, "can you delete everything?")
    answer = h.router.route("what was my first question?", decide_only=False)
    assert "can you delete everything?" in answer.text, answer.text
    assert '"delete everything"' not in answer.text


def test_a_route_that_wrote_the_exact_pair_is_still_held_once(h):
    h._fresh("")
    result = h.router.route("what's my ip address?", decide_only=False)
    h._write_back("what's my ip address?", result)
    h._write_back("what's my ip address?", result)
    assert [said for said, _answer in h.router._conv.transcript] == ["what's my ip address?"]


def test_a_write_of_another_text_after_the_turns_own_is_appended(h):
    h._fresh("")
    result = _delivered(h, "can you delete everything?")
    h.router._append_history("an earlier note", "Noted.")
    assert list(h.router._conv.transcript) == [("can you delete everything?", result.text),
                                               ("an earlier note", "Noted.")]


def test_a_write_with_no_turn_open_is_appended(h):
    h._fresh("")
    h.router._append_history("a first note", "Noted.")
    h.router._append_history("a first note", "Noted again.")
    assert [answer for _said, answer in h.router._conv.transcript] == ["Noted.", "Noted again."]


def test_a_turns_exchanges_are_replaced_only_while_they_are_the_last_held(h, monkeypatch):
    h._fresh("")
    h.router.route("can you delete everything?", decide_only=False)
    # Something else holds the tail: the turn's own exchange is no longer the last one, and nothing is replaced.
    h.router._conv.history.append(type(h.router._conv.history[-1])(role=h.router._conv.history[-2].role,
                                                                   content="a stand-in message"))
    h.router._conv.history.append(type(h.router._conv.history[-1])(role=h.router._conv.history[-2].role,
                                                                   content="a stand-in message"))
    before = list(h.router._conv.transcript)
    h.router._append_history("can you delete everything?", "the delivered answer")
    assert list(h.router._conv.transcript) == before + [("can you delete everything?", "the delivered answer")]
