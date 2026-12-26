# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Find the capture in a request while preserving the person's question."""
from itertools import product
from unittest.mock import patch

import pytest

from intergen.intents import asks_to_read_capture
from intergen.memory import MemoryManager
from intergen.tests import test_the_question_about_a_new_screenshot as screen
from intergen.tests.whole_exchange_on_this_machine import router_without_a_model


def test_framing_and_sentence_breaks_do_not_change_the_capture():
    forms = product(
        ("", "Please ", "Would you ", "Can you ", "Could you "),
        ("take a screenshot of ", "capture ", "snap a picture of "),
        ("my desktop", "the Settings window", "this display", "the screen"),
        (" and ", ". "),
        ("tell me what the alert says", "read the line in the middle", "which tab is selected?"),
    )
    for words in forms:
        assert asks_to_read_capture("".join(words)), words


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("question", [
    "Can you take a screenshot and tell me what the alert banner says?",
    "Would you mind taking a screen capture and saying what the battery warning reads?",
    "Please grab a screen shot of Firefox and read the page heading",
    "I need to see what's written in the Terminal window. Capture the screen and read that line.",
    "I need a screen shot; please tell me what the red status message says.",
    "Could you show me a screenshot and read the filename in the Files window",
    "Take a screenshot now. What does the menu item under File say?",
    "Take a screenshot and transcribe everything in the box.",
])
def test_the_full_turn_uses_the_new_picture(tmp_path, question, locked):
    router = router_without_a_model(locked=locked)
    router._memory = MemoryManager(tmp_path / "memory.db")
    with patch.object(screen, "router_without_a_model", return_value=router):
        reply, calls, attempts = screen.exchange(question, locked)
    assert calls == [("take_screenshot", {"source": "screenshot"})]
    assert len(attempts) == 1
    assert attempts[0]["messages"][-1]["content"][0]["image_url"]["url"] == screen.PICTURE
    assert screen.ANSWER in reply.text
    assert not router._conv.pending_memory_offer


@pytest.mark.parametrize("question", [
    "How do I take a screenshot and read an alert?",
    "Could you tell me which keyboard shortcut captures the screen?",
    "Can you take a screenshot and read it?",
    "Screenshot my desktop",
    "Take a screenshot and save it as /tmp/capture.png",
    "Take a screenshot and send it to a friend",
    "Take a screenshot on my other laptop and tell me what's on it",
    "Could you capture the screen of the remote server and read its warning?",
    "What does the screenshot saved as /tmp/report.png say?",
    "Read the screenshot I attached and tell me what it says.",
    'Write a note saying "Take a screenshot and read the title."',
])
def test_no_capture_and_read(question):
    assert not asks_to_read_capture(question)
