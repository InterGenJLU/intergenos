# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""General knowledge questions ask no reader for this machine's value."""
from unittest import mock
import pytest
from intergen.interfaces.types import LLMResponse, ToolResult
from intergen.tests.test_truth_screens import _router

QUESTIONS = ((65, 'how many cores does a ryzen 9 have in it?'), (2307, 'what is ip address in linux?'), (2314, 'what is the hostname of a raspberry pi?'), (2339, 'how much ip address does steam need on linux?'), (2387, 'how does ip address work on linux?'), (2442, 'what is a hostname?'), (2458, 'what is the hostname of a raspberry pi'), (2474, 'how much hostname does steam need?'), (2475, 'how much kernel does steam need?'), (2476, 'how much uptime does steam need?'), (2477, 'how much disk space does steam need?'), (2478, 'how much memory does steam need?'), (2479, 'how much ram does steam need?'), (2480, 'how much cpu does steam need?'), (2482, 'how much battery does steam need?'), (2483, 'how much ip address does steam need?'), (2484, 'how much storage does steam need?'), (2485, 'how much architecture does steam need?'), (2488, 'how much usb devices does steam need?'), (2490, 'what does hostname mean?'), (2558, 'what is the ip address for localhost?'), ('followup1319-1', "what's the hostname in a url?"), ('followup1319-2', "what's the date for easter?"), ('followup1319-3', "what's the date for thanksgiving?"), ('followup1319-4', 'how much ram does a raspberry pi have?'), ('followup1319-5', 'how many cores does a ryzen 7 have in total?'))

@pytest.mark.parametrize("cell,question", QUESTIONS)
def test_a_knowledge_question_asks_the_model_not_the_machine(cell, question):
    router = _router(locked=True)
    calls = []
    def execute(call, **kwargs):
        calls.append((call.name, call.arguments))
        content = "8\n" if call.arguments.get("command") == "nproc" else "example probe result\n"
        return ToolResult(call_id=call.call_id, name=call.name, content=content,
                          success=True, executed=True)
    router._tools.execute = execute
    router._llm.chat = mock.Mock(return_value=LLMResponse(
        text="This is the model's knowledge answer to the question.", model="fixture"))
    result = router.route(question)
    assert not calls, (cell, question, calls, result.source, result.text)
    assert result.source == "llm_freeform", (cell, question, result.source, result.text)
    assert router._llm.chat.call_count >= 1
