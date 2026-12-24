# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A rejected model-selected command is a result, not the question's answer."""
from unittest import mock
import pytest
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall, ToolResult
from intergen.tests.test_truth_screens import _router, _model_answers_it

QUESTION = "What is the square root of pi?"
COMMAND = "printf 1.77245 | cat"
ANSWER = "The square root of pi is approximately 1.77245."
REFUSAL = "The executor uses no shell; use one plain command at a time."


def route(question=QUESTION, *, answer=ANSWER, blocked=False):
    router = _router()
    call = ToolCall(name="run_command", arguments={"command": COMMAND},
                    call_id="calculation", source_of_request=Provenance.USER_IMPLIED)
    denied = ToolResult(call_id=call.call_id, name=call.name, success=False,
                        executed=False, content=REFUSAL, refusal=REFUSAL,
                        outcome="shell_refused", blocked=blocked)
    router._llm.stream_with_tools = mock.Mock(return_value=iter([call, call]))
    router._tools.execute = mock.Mock(return_value=denied)
    router._llm._last_finish_reason = "stop"
    router._llm._synthesis_attempt = mock.Mock(return_value=answer)
    with _model_answers_it():
        result = router.route(question)
    return router, result


@pytest.mark.parametrize("question", [QUESTION, "How large is the square root of pi?",
                                      "Run the calculation"])
def test_the_request_is_answered_without_a_tool_after_one_more_try(question):
    router, result = route(question)
    assert result.text == ANSWER
    assert result.tool_results == []
    assert router._tools.execute.call_count == 2
    assert router._llm.stream_with_tools.call_count == 2
    assert router._llm._synthesis_attempt.call_count == 1
    payload = router._llm._synthesis_attempt.call_args.args[0]
    assert "tools" not in payload
    assert payload["max_tokens"] == 400
    tool, = [m for m in payload["messages"] if m["role"] == "tool"]
    assert tool["content"] == REFUSAL
    assert tool["tool_call_id"] == "calculation"
    assert "original question" in payload["messages"][-1]["content"]
    assert "without tools" in payload["messages"][-1]["content"]


def test_transport_failure_never_serves_the_executor_refusal_as_the_answer():
    router, result = route(answer=None)
    assert REFUSAL not in result.text
    assert result.text == router._llm._EMPTY_RESPONSE_FALLBACK
    assert router._llm._synthesis_attempt.call_count == 1
    assert router._tools.execute.call_count == 2


@pytest.mark.parametrize("question,blocked", [
    (f"What happens when you run {COMMAND}?", False),
    (QUESTION, True),
])
def test_the_persons_own_command_or_a_hard_block_keeps_its_code_reply(question, blocked):
    router, result = route(question, blocked=blocked)
    router._llm._synthesis_attempt.assert_not_called()
    assert result.answer_linkage.kind == "code"
    assert router._tools.execute.call_count == 1
