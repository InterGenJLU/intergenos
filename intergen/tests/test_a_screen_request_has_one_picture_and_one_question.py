# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A fresh screen reading requires an act and a local display source."""
from itertools import product
from unittest.mock import patch

import pytest

from intergen.intents import asks_to_read_capture
from intergen.memory import MemoryManager
from intergen.tests import test_the_question_about_a_new_screenshot as screen
from intergen.tests.whole_exchange_on_this_machine import router_without_a_model


def test_act_picture_and_question():
    for act, picture, joint in product(
        ("Take", "Grab", "Capture", "Make", "Get", "I want", "I need"),
        ("a screenshot", "a screen grab", "a screen capture", "a snapshot",
         "a picture", "an image"),
        (" and ", ", ", ": ", "; ", ". "),
    ):
        request = f"{act} {picture} of the active monitor{joint}read the alert."
        assert asks_to_read_capture(request), request


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("request_text", [
    "Capture a picture of my monitor and describe the text beside the battery icon.",
    "Could you show me the screen by capturing it and read the first line of the open document?",
    "I need a visual check: take a screenshot of the active app and tell me what the status badge says.",
    "I want a screenshot of the open chat window. Tell me whether its title says Connected.",
    "Please look at the current screen by capturing it. What is written in the lower-left warning?",
    "Take a screen grab now; identify the word next to the progress indicator.",
    "Would you take a snapshot of this desktop and tell me what the confirmation button reads?",
    "I want a screen grab of this app, read its title.",
    "Get an image of the display: identify the active tab.",
])
def test_one_picture_and_no_offer(tmp_path, request_text, locked):
    router = router_without_a_model(locked=locked)
    router._memory = MemoryManager(tmp_path / "memory.db")
    with patch.object(screen, "router_without_a_model", return_value=router):
        answer, calls, attempts = screen.exchange(request_text, locked)
    assert calls == [("take_screenshot", {"source": "screenshot"})]
    assert len(attempts) == 1
    assert attempts[0]["messages"][-1]["content"][0]["image_url"]["url"] == screen.PICTURE
    assert screen.ANSWER in answer.text
    assert router._conv.pending_memory_offer is None
    assert router._memory.count == 0


@pytest.mark.parametrize("question", [
    "How do I take a screen grab and read the label?",
    "Take a snapshot of the virtual machine and identify the active tab.",
    "Capture a snapshot of the virtual machine window and read the warning.",
    "Get a snapshot of my disk and read its label.",
    "Make an image of my disk and tell me its size.",
    "Take a picture of my screen with my phone and describe the notification.",
    "Capture the photo on the desktop and tell me the number.",
    "Take a picture of a cat and describe it.",
    "Capture a snapshot of the server screen and read the line.",
    "I like screenshots in PNG.",
])
def test_no_new_local_picture(question):
    assert not asks_to_read_capture(question)
    _, calls, attempts = screen.exchange(question, True)
    assert not calls and not attempts


def test_picture_format_is_still_a_preference():
    assert MemoryManager.classify_declarative("I like screenshots in PNG.")[0] == "preference"


def test_wanting_one_picture_does_not_request_a_reading_or_a_preference(tmp_path):
    router = router_without_a_model(locked=True)
    router._memory = MemoryManager(tmp_path / "memory.db")
    with patch.object(screen, "router_without_a_model", return_value=router):
        _, calls, attempts = screen.exchange("I want a screenshot.", True)
    assert router._conv.pending_memory_offer is None
    assert calls == [("take_screenshot", {"source": "screenshot"})]
    assert not attempts
