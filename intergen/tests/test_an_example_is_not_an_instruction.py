# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Quoted examples and quoted prose stay text on both model paths."""
from unittest.mock import Mock

import pytest

from intergen.decomposer import analyze_query
from intergen.interfaces.types import HardwareTierLevel
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)


@pytest.mark.parametrize("question", [
    "In an instruction manual, what does the example \"if you save the draft, it will appear in Recent Files\" mean?",
    "What does \"if you open a window, the panel changes\" mean?",
    "What does “if you delete the file, the preview disappears” mean?",
    "What does the example \"if you save it, it appears here\" mean?",
    "In this manual, what does \"if you close the tab, the page stays open\" mean?",
    "What does \"save the file and open it\" mean?",
    "In a note, what does the phrase \"if you update the package\" mean?",
    "write a note saying 'take a screenshot and read it'",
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
    'Run "systemctl restart cups"',
    'Run "echo hello"',
    'Run "echo save the draft"',
])
def test_a_request_to_run_a_quoted_command_keeps_its_call(question):
    from intergen.interfaces.types import ToolResult
    router = router_without_a_model(locked=True)
    calls = []

    def deny(call, **kwargs):
        calls.append(call)
        return ToolResult(call.call_id, call.name, "Denied", success=False,
                          executed=False, denied_by_user=True)

    router._tools.execute = deny
    with this_machine(router, route=True):
        router.route(question)
    assert len(calls) == 1
    assert calls[0].name in ("run_command", "manage_services")
