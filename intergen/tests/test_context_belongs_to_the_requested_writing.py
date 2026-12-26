# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The background and the request for text travel together."""
from unittest.mock import Mock

import pytest

from intergen.decomposer import analyze_query
from intergen.interfaces.types import HardwareTierLevel
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)


@pytest.mark.parametrize("question", [
    "um, i have two csv files, write a python script that joins them",
    "Uh, I have a log file, write a shell script that counts entries.",
    "Well, we have two spreadsheets, write a program that compares them.",
    "My data is in JSON, write a Python script to read it.",
    "Um, there are three columns, write a function that adds them.",
    "I've got a text file, write a script to count the words.",
    "My project needs tests, write a test plan for it.",
    "I have a table, write a query that counts its rows.",
])
@pytest.mark.parametrize("locked", [True, False])
def test_the_entire_request_reaches_the_model_without_tools(question, locked):
    assert not analyze_query(question, HardwareTierLevel.TIER_1, record=False).needs_decomposition
    r = router_without_a_model(locked=locked)
    the_model_drafts(r, "Here is the requested text with example inputs.", locked=locked)
    r._tools.execute = Mock(side_effect=AssertionError("the request needs no tool"))
    r._llm.chat = Mock(wraps=r._llm.chat)
    r._llm.stream_with_tools = Mock(side_effect=AssertionError("unexpected tools offered"))
    with this_machine(r, route=True):
        answer = r.route(question)
    assert answer.source == "llm_freeform"
    assert r._llm.chat.call_count == 1
    assert r._llm.chat.call_args.args[0][-1].content == question
    assert "requested text" in answer.text
    r._tools.execute.assert_not_called()


@pytest.mark.parametrize("question", [
    "What is my hostname, and write a poem about it",
    "Check my memory, write a summary",
    "Open Firefox, then write a short poem",
    "I have two lists, write a script that merges them and save it to ~/merge.py",
])
def test_independent_parts_keep_their_boundary(question):
    parts = analyze_query(question, HardwareTierLevel.TIER_1, record=False).sub_queries
    assert len(parts) == 2
