# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A person who asks whether the assistant remembers what it is told gets the store's answer.

"do you have a memory" went to the model, and the model does not know that this program keeps facts: one size said yes
from the conversation, one spoke of its training data, and one said "I don't have a persistent memory across sessions;
each conversation with me starts fresh", on a machine whose store keeps what it is told until it is asked to forget.

The memory slot answers it now: that it keeps what it is asked to remember, where and until when, and what it holds at
that moment. The whole request is read. The computer's memory, a memory leak or stick, one named fact and a request to
remember are other questions, and each keeps the answer it had.
"""
from __future__ import annotations

import pytest

from intergen.memory import MemoryManager
from intergen.tests.test_a_request_to_forget_is_done_or_said_not_done import NOTHING, _asked, h  # noqa: F401

KEEPS = ("Yes. What you ask me to remember, I remember in every conversation until you ask me to forget it. "
         "It is stored on this machine.")
ASKED = ("do you have a memory", "Do you have a memory?", "hey, do you have a long term memory?", "can you remember things",
         "do you remember things I tell you?", "do you remember what I tell you", "will you remember what I tell you later",
         "do you keep what I tell you", "do you have any memory of me?", "is your memory persistent",
         "do you really remember everything I say between sessions?", "do you have long term memory?",
         "do you have a good memory?", "are you able to remember things?", "do you keep a memory of what I tell you?",
         "do you remember things from last week?", "do you remember what I tell you after a restart?",
         "do you keep what I tell you from one chat to the next?", "do you remember things between our conversations?",
         "can you keep things after I close this window?", "do you remember what I tell you after I restart the computer?")
OTHER_QUESTIONS = ("how much memory do you have", "do you have a memory leak", "do you have a memory stick for me",
                   "do you remember my car", "do you have memory", "what is a memory", "do you remember to save files",
                   "remember what I tell you about my car", "can you remember that my dog is rex", "do you have enough memory",
                   "do you have good memory sticks", "are you able to remember my car")
# Whether what is said stays from somebody, and what else is recorded: a "yes" from the store answered these.
A_SECRET_OR_A_RECORDING = (
    "can you keep what I tell you from my boss?", "can you keep things from my kids?",
    "can you save anything I say from being read by others?", "do you store what I say from the microphone?",
    "can you keep what I tell you between us?", "can you keep what I tell you between you and me?",
    "do you keep what I say from before private?", "can you keep what I tell you after I am gone?")


@pytest.mark.parametrize("text", ASKED)
def test_the_reply_says_what_is_kept_and_until_when_and_lists_it(h, monkeypatch, tmp_path, text):  # noqa: F811
    removed, result, _store = _asked(h, monkeypatch, tmp_path, text)
    assert (removed, result.source, result.handled) == (NOTHING, "memory", True), (text, result.source, result.text)
    assert result.text.startswith(KEEPS + "\n\nI remember 2 things about you:"), result.text
    assert "- **car**: a blue honda" in result.text and "- **bike**: red" in result.text, result.text


def test_an_empty_store_is_said_to_be_empty(h, monkeypatch, tmp_path):  # noqa: F811
    _removed, result, _store = _asked(h, monkeypatch, tmp_path, ASKED[0], facts=())
    assert result.text == KEEPS + "\n\nI don't have any stored memories about you yet.", result.text


def test_without_a_store_no_keeping_is_promised(h, monkeypatch):  # noqa: F811
    h._fresh("")
    monkeypatch.setattr(h.router, "_memory", None)
    result = h.router.route(ASKED[0], decide_only=True)
    assert result.source != "memory" and "I keep" not in (result.text or ""), (result.source, result.text)


@pytest.mark.parametrize("text", OTHER_QUESTIONS + A_SECRET_OR_A_RECORDING)
def test_another_question_about_a_memory_is_not_read_as_this_one(text):
    assert not MemoryManager.asks_whether_it_keeps_a_memory(text), text
