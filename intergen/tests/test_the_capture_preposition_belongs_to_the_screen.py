# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Read the source inside a request to look at a display by capturing it."""
import pytest

from intergen.intents import asks_to_read_capture
from intergen.tests import test_the_question_about_a_new_screenshot as screen


@pytest.mark.parametrize("surface", ["my screen", "my desktop"])
@pytest.mark.parametrize("locked", [True, False])
def test_look_at_the_local_display(surface, locked):
    text = f"Look at {surface} by capturing it and describe the title."
    reply, calls, attempts = screen.exchange(text, locked)
    assert calls == [("take_screenshot", {"source": "screenshot"})]
    assert len(attempts) == 1
    assert screen.ANSWER in reply.text


@pytest.mark.parametrize("surface", [
    "my other desktop", "the remote desktop", "the virtual machine window",
    "the server screen", "my phone display", "the screen on the other machine",
])
def test_looking_at_another_display_never_uses_this_one(surface):
    text = f"Look at {surface} by capturing it and describe the title."
    assert not asks_to_read_capture(text)
    _, calls, attempts = screen.exchange(text, True)
    assert not calls and not attempts
