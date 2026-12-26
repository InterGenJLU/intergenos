# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Exercise the memory stage ahead of the capture and local image reader."""
from unittest.mock import patch

import pytest

from intergen.memory import MemoryManager
from intergen.tests import test_the_question_about_a_new_screenshot as screen
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("question", [
    "Take a picture of my desktop and tell me which app is in front.",
    "Screenshot my desktop and tell me how many tabs are open.",
    "Capture my screen and tell me which option is highlighted.",
])
def test_memory_leaves_the_request_to_the_capture(tmp_path, question, locked):
    router = router_without_a_model(locked=locked)
    router._memory = MemoryManager(tmp_path / "memory.db")
    with patch.object(screen, "router_without_a_model", return_value=router):
        reply, calls, attempts = screen.exchange(question, locked)
    assert reply.source != "memory"
    assert calls == [("take_screenshot", {"source": "screenshot"})]
    assert len(attempts) == 1
    assert attempts[0]["messages"][-1]["content"][0]["image_url"]["url"] == screen.PICTURE
    assert screen.ANSWER in reply.text
    assert router._conv.pending_memory_offer is None
    assert router._memory.count == 0


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("fact", [
    "my desktop is dark blue",
    "Well, my desktop is dark blue",
    "my backup drive is /dev/sdb1",
])
def test_a_statement_still_gets_an_offer_and_is_not_silently_stored(tmp_path, fact, locked):
    router = router_without_a_model(locked=locked)
    router._memory = MemoryManager(tmp_path / "memory.db")
    the_model_drafts(router, "No offer", locked=locked)
    with this_machine(router, route=True):
        reply = router.route(fact)
    assert reply.source == "memory"
    assert "Want me to remember" in reply.text
    assert router._conv.pending_memory_offer
    assert router._memory.count == 0


@pytest.mark.parametrize("request_text", [
    "My display and tell me which mode is active.",
    "Check my display and tell me which mode is active.",
    "Read my settings and show me how many devices are paired.",
    "Inspect my files and tell me which one is largest.",
    "Check my disk and tell me whether it is failing.",
])
def test_the_subject_cannot_extend_across_a_request(request_text):
    assert MemoryManager.classify_declarative(request_text) == (None, None, None)


def test_a_longer_description_still_gets_no_offer():
    assert MemoryManager.classify_declarative("my backup drive is on the shelf") == (None, None, None)
