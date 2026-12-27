# SPDX-License-Identifier: GPL-3.0-or-later
"""A person who did not follow the answer gets it again, in other words.

"Huh?" behind an answer on blackberries got the prompt on who the assistant is, as every
turn of two words did, and the answer was taken back: "I'm InterGen, not a gardening bot"
(ten of twelve such turns on two models, 2026-12-27)."""
from __future__ import annotations

import itertools

import pytest

from intergen.request_asked import TELL_IT_AGAIN, asks_to_be_told_again
from intergen.tests.test_requested_changes import machine  # noqa: F401

NOT_FOLLOWED = ("huh", "what", "what?", "wha?", "?", "??", "sorry?", "pardon", "pardon me?", "excuse me?", "eh?", "come again", "say that again",
                "say again?", "you lost me", "you've lost me", "I'm lost", "I am confused", "I'm not following", "that makes no sense",
                "this doesn't make any sense", "what do you mean", "what do you mean by that?", "in plain English please", "in simple words",
                "in English?", "wdym", "it went over my head") + tuple(
    " ".join(parts) for parts in itertools.chain(
        itertools.product(("I", "sorry, I", "ok but I"), ("don't", "do not", "didn't", "can't"), ("get", "understand", "follow", "really understand"),
                          ("it", "that", "a word")),
        itertools.product(("can you", "could you", "please"), ("explain", "say", "put"), ("that", "it"), ("differently", "more simply", "in simple words", "another way"))))
A_REQUEST = ("what is a wifi", "what time is it?", "what's up", "sorry", "sorry about that", "what now?", "I don't get any sound", "I don't understand french", "what else?",
             "say hello", "explain quantum physics", "explain this file", "can you explain the moon", "what?? my file is gone", "I'm lost in Paris", "huh, nice",
             "I can't follow the link", "put it in my calendar", "say it in French", "why?", "really?", "ok", "thanks", "in English, what is Schadenfreude")


@pytest.mark.parametrize("text", NOT_FOLLOWED)
def test_it_says_that_the_answer_was_not_understood(text):
    assert asks_to_be_told_again(text) and asks_to_be_told_again(text.upper()) and asks_to_be_told_again(f" {text} ")


@pytest.mark.parametrize("text", A_REQUEST)
def test_another_turn_does_not(text):
    assert not asks_to_be_told_again(text)


def _handed(machine, first: str, second: str) -> "tuple[str, str]":  # noqa: F811
    """What the model was handed for the second turn: its last message and the prompt's kind."""
    machine._fresh("")
    machine.router.route(first)
    seen = []
    llm, real = machine.router._llm, {}
    for name in ("chat", "chat_with_tools", "stream", "stream_with_tools"):
        if hasattr(llm, name):
            real[name] = getattr(llm, name)
            setattr(llm, name, lambda messages, *a, _call=real[name], **kw: seen.append(messages[-1].content) or _call(messages, *a, **kw))
    try:
        machine.router.route(second)
    finally:
        for name, call in real.items():
            setattr(llm, name, call)
    return (seen or [""])[0], machine.router._current_query_type


@pytest.mark.parametrize("text", ["huh?", "what?", "?", "sorry?", "you lost me", "I don't get it"])
def test_the_model_is_handed_what_the_word_means(machine, text):  # noqa: F811
    handed, kind = _handed(machine, "how do I care for blackberry briars?", text)
    assert TELL_IT_AGAIN in handed and kind == "general"


def test_with_no_answer_before_it_there_is_nothing_to_tell_again(machine):  # noqa: F811
    machine._fresh("")
    machine.router.route("huh?")
    assert TELL_IT_AGAIN not in str(getattr(machine.router, "_effective_input", None))


def test_another_short_turn_is_handed_as_typed(machine):  # noqa: F811
    handed, _ = _handed(machine, "how do I care for blackberry briars?", "why?")
    assert TELL_IT_AGAIN not in handed
