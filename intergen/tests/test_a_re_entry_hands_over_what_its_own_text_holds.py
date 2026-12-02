# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A follow-up's re-entry hands a tool what the re-entry's own text holds.

A follow-up that asks for an action ("run that for me", "can you install that
for me please?") re-enters the code-owned ladder with a text its reader drew
from the conversation: the command the assistant showed, the package either
side named, the person's previous ask, or this turn's own name for it. A tool
that takes what the person typed checks its operands against a text as typed,
and the turn's text never holds the re-entry's words, so every such re-entry
was refused ("I could not find it in what you typed") though it acted before.

The re-entry's operands are read from the re-entry's own text: the resolved
text when it is drawn word for word from the conversation, and, when this turn
gave the name, the name read again from the turn as typed. Layer 0 corrects
the routed text ("memroy" is read as "memory"), and no correction is handed
over: the tool gets the name the conversation or the person gave it. An
install leaves the machine: where no clause of the ask is read whole as the
call, the floor holds it and offers it, and the plain yes after it hands over
the same name.

The dispatch is captured at the registry, never run; the model is never called.
"""
from __future__ import annotations

import pytest

from intergen.tests.test_a_follow_up_that_asks_for_an_action_acts_on_it import (
    STEAM_HOWTO, _router, capture, said)


@pytest.fixture(params=["locked_floor", "native"])
def router(request):
    """Both floors: the locked one and the native one."""
    return _router(locked=request.param == "locked_floor")


INSTALL_MEMROY = [("manage_packages", {"action": "install", "package": "memroy"})]


def test_a_package_the_conversation_named_is_handed_over_as_named(router):
    calls = capture(router)
    said(router, "How do I install memroy on this machine?",
         "Use `pkm install memroy`.")
    result = router.route("can you install that for me please?")
    assert calls == INSTALL_MEMROY, result.text


def test_a_command_the_conversation_showed_is_handed_over_as_shown(router):
    calls = capture(router)
    said(router, "How can I install it?", "Use `pkm install memroy`.")
    result = router.route("run that for me")
    assert calls == INSTALL_MEMROY, result.text


def test_a_name_this_turn_gives_is_handed_over_as_typed(router):
    # The install leaves the machine, and no clause of this ask is read whole
    # as the call, so the floor holds it, offered with what a yes runs; the
    # plain yes after it hands over the name as typed.
    calls = capture(router)
    said(router, "How do I install steam on this machine?", STEAM_HOWTO)
    result = router.route("can you install that package memroy for me?")
    staged = router._conv.pending_action_offer
    assert calls == [] and staged is not None, result.text
    assert f"I have not run {staged[0]} yet: " in result.text, result.text
    assert result.text.endswith(" Say yes and I will run exactly that."), result.text
    result = router.route("yes")
    assert calls == INSTALL_MEMROY, result.text
    assert router._conv.pending_action_offer is None


def test_the_answer_to_the_one_question_is_handed_over_as_typed(router):
    calls = capture(router)
    said(router, "hello", "Hi — what can I do for you?")
    first = router.route("can you install that for me please?")
    assert calls == [], first.text
    said(router, "can you install that for me please?", first.text)
    result = router.route("memroy")
    assert calls == INSTALL_MEMROY, result.text


def test_the_re_entry_text_ends_with_its_re_entry(router):
    calls = capture(router)
    said(router, "How do I install steam on this machine?", STEAM_HOWTO)
    router.route("can you install that for me please?")
    result = router.route("install vlc")
    assert calls == [
        ("manage_packages", {"action": "install", "package": "steam"}),
        ("manage_packages", {"action": "install", "package": "vlc"}),
    ], result.text


@pytest.mark.parametrize("text", ["memroy", "can you install that package memroy for me?"])
def test_the_corrected_name_is_never_handed_over(router, text):
    calls = capture(router)
    said(router, "hello", "Hi — what can I do for you?")
    if text == "memroy":
        first = router.route("can you install that for me please?")
        said(router, "can you install that for me please?", first.text)
    router.route(text)
    assert all(call[1].get("package") != "memory" for call in calls), calls
