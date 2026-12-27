# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A desktop question keeps its own subject even when it says 'forget'."""
from itertools import product
import sqlite3
from unittest import mock

import pytest

from intergen.howto import named_outright
from intergen.memory import MemoryManager
from intergen.tests.whole_exchange_on_this_machine import router_without_a_model, this_machine


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("question, page", [
    ("How do I add a Swedish keyboard?", "keyboard-add"),
    ("How can I add an Arabic keyboard layout?", "keyboard-add"),
    ("How do I add a keyboard for Italian?", "keyboard-add"),
    ("How do I forget a wifi network?", "forget-wifi"),
    ("How can I forget this wireless connection?", "forget-wifi"),
    ("How do I forget my Wi-Fi password?", "forget-wifi"),
    ("What's my screen resolution?", "resolution"),
    ("What is my current display resolution?", "resolution"),
])
def test_the_whole_question_gets_the_desktop_entry(locked, question, page, tmp_path):
    router = router_without_a_model(locked=locked)
    db = tmp_path / "memory.db"
    router._memory = MemoryManager(db)
    router._memory.store("wifi", "Ask before changing networks")
    entry = next(e for e in router._howto._entries if e.id == "desktop-" + page)
    with this_machine(router, route=True), mock.patch.object(router._tools, "execute") as execute:
        answer = router.route(question, decide_only=True)
        execute.assert_not_called()
    assert answer.source == "explain" and entry.answer in answer.text
    with sqlite3.connect(db) as connection:
        assert connection.execute("SELECT key FROM facts WHERE deleted = 0").fetchall() == [("wifi",)]


def test_only_the_whole_network_question_gets_the_page():
    for lead, article, medium, item in product(
            ("How do I", "How can I", "How to"),
            ("a", "the", "my", "this"), ("Wi-Fi", "wifi", "wireless"),
            ("network", "connection", "password")):
        body = f"forget {article} {medium} {item}"
        question = f"{lead} {body}"
        assert named_outright(question + "?") == "desktop-forget-wifi"
        for other in (body, question + " and forget my name", "Don't " + body):
            assert named_outright(other) != "desktop-forget-wifi"


@pytest.mark.parametrize("other", [
    "forget my name", "forget what I told you about the wifi", "forget that",
    "what's my ip address", "what's my hostname", "what is a good screen resolution for gaming",
    "add a keyboard shortcut", "how do I add a bluetooth keyboard",
    "how do I add a keyboard", "how do I add the keyboard",
    "how do I add a keyboard shortcut", "how do I change my screen resolution",
])
def test_other_requests_keep_their_subject(other):
    assert named_outright(other) not in {
        "desktop-keyboard-add", "desktop-forget-wifi", "desktop-resolution"}
