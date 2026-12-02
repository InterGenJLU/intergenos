# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A command the model invented for a question, refused by the shell-free
executor, is feedback for one tool-less answer whatever word opens the
question; an explicit run or execute, or a command the person wrote, keeps
the code-owned refusal."""
from unittest import mock

import pytest
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall, ToolResult
from intergen.tests.test_truth_screens import _model_answers_it, _router

COMMAND = "printf 1.77245 | cat"
ANSWER = "(the model's own answer)"
REFUSAL = "The executor uses no shell; use one plain command at a time."
QUESTIONS = ("can I run sudo without a password?", "could I become root?",
             "should I use sudo here?", "will this need root?", "am I allowed to use sudo?",
             "did the backup finish?", "was nginx restarted?", "has nginx been restarted?",
             "have I got root?", "would sudo work?", "tell me whether I have root without a password",
             "whether I have root?", "so what is the square root of pi?",
             "hey, do I have root without a password?", "please, what is the square root of pi?",
             "i wonder if I have root",
             "I'd like to know the square root of pi", "root without a password?",
             "do I have root without a password?")


def _route(question):
    router = _router()
    call = ToolCall(name="run_command", arguments={"command": COMMAND}, call_id="c0",
                    source_of_request=Provenance.USER_IMPLIED)
    denied = ToolResult(call_id="c0", name="run_command", success=False, executed=False,
                        content=REFUSAL, refusal=REFUSAL, outcome="shell_refused", blocked=False)
    router._llm.stream_with_tools = mock.Mock(return_value=iter([call, call]))
    router._tools.execute = mock.Mock(side_effect=[denied, denied])
    router._llm._last_finish_reason = "stop"
    router._llm._synthesis_attempt = mock.Mock(return_value=ANSWER)
    with _model_answers_it():
        return router.route(question)


@pytest.mark.parametrize('question', QUESTIONS)
def test_every_question_form_is_answered_after_the_refusal(question):
    result = _route(question)
    assert result.text == ANSWER, result.text


@pytest.mark.parametrize('request_', ("Run the calculation", "execute the calculation",
                                      "I keep wishing I had a nicer process viewer than top",
                                      "What happens when you run printf 1.77245 | cat?"))
def test_an_explicit_run_keeps_the_refusal(request_):
    result = _route(request_)
    assert result.text != ANSWER, result.text


# Claimed by the account arms before the model: answered from the account
# database, never by an invented command.
@pytest.mark.parametrize('question', ("can I use sudo?", "and do I have root?",
                                      "quick question: do I have root?"))
def test_an_account_question_is_answered_by_its_arm(question):
    from intergen.tests.test_a_declined_foreign_object_is_answered_by_the_code import _Elsewhere
    case = _Elsewhere()
    result = case._asked_once(question)
    assert "Nothing was run" not in result.text and "I only act on and read this machine" not in result.text, result.text
    assert any(d[1].get("command", "").startswith("id ") for d in case.dispatched), case.dispatched
