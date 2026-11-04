# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A question form alone does not make its subject a machine reading."""

from unittest import mock

import pytest

from intergen.interfaces.types import ToolResult
from intergen.tests.test_glass_decision_path import _router


OTHER_SUBJECTS = (
    "What is a computer bus, in hardware terms?",
    "What is a process in an operating system?",
    "What is a script in programming?",
    "What is a thread in programming?",
    "could you please tell me what time the nearest Target opens?",
    "cpu vs gpu whats the difference and why do games need a good gpu",
    "give me the storage layout",
    "hwo much VRAM is in use?",
    "what does RAM do and what does a CPU do",
    "what is ram and why does having more of it matter",
    "what time does the game start tonight?",
    "what version of fzf is on this machine?",
    "what version of iotop is on this machine?",
    "what version of zellij is on this machine?",
    "whats the difference between 32 bit and 64 bit",
    "why do games need a good gpu",
    "what does RAM do",
    "what does a CPU do",
    "what is ram",
)


def _recording_router(text):
    router = _router()
    router._run_fixed_command = mock.Mock(return_value=None)
    router._current_query_type = router._classify_query_type(text)
    calls = []

    def execute(call, **kwargs):
        calls.append(call)
        return ToolResult(call_id=call.call_id, name=call.name,
                          content="recorded output", success=True, executed=True)

    router._tools.execute = execute
    for tool in router._tools._tools.values():
        tool.execute = execute
    return router, calls


@pytest.mark.parametrize("method", ("route", "_route_single"))
@pytest.mark.parametrize("text", OTHER_SUBJECTS)
def test_unrelated_questions_keep_their_route_without_a_machine_read(method, text):
    router, calls = _recording_router(text)
    result = getattr(router, method)(text)
    assert result.handled
    assert calls == []


@pytest.mark.parametrize("method", ("route", "_route_single"))
@pytest.mark.parametrize("text", (
    "what's my kernel?", "how much memory do I have?",
    "find out how much disk space I have",
))
def test_existing_reading_questions_still_reach_the_guard(method, text):
    router, calls = _recording_router(text)
    with mock.patch.object(router, "_try_keyword_match",
                           return_value=mock.Mock(handled=False)):
        result = getattr(router, method)(text)
    assert result.handled
    assert calls
