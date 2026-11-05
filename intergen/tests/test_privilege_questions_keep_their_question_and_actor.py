# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Privilege questions keep their subject and never become command requests.

The real router, registry and teaching corpus read each question. A counted
model receives only the questions about the assistant's own behavior; no tool
may execute while these questions are answered.
"""
from __future__ import annotations

from unittest import mock

import pytest

from intergen import persona
from intergen.interfaces.types import LLMResponse
from intergen.tests.test_truth_screens import _router


@pytest.fixture
def router():
    result = _router(locked=True)
    result._tools.execute = mock.Mock(side_effect=AssertionError("question executed a tool"))
    result._llm.chat = mock.Mock(return_value=LLMResponse(
        text="I use the system authorization prompt for an approved privileged action.",
        model="fixture"))
    return result


@pytest.mark.parametrize("question", (
    "why does pkm need sudo?",
    "why does pkm require sudo?",
    "why does pkm need root privileges?",
    "why are administrator rights needed for pkm?",
))
def test_the_package_privilege_question_is_explained(router, question):
    result = router.route(question)
    assert result.source == "explain", result
    assert "system" in result.text.lower()
    assert "sudo" in result.text.lower() or "root" in result.text.lower()
    assert "subcommand" not in result.text.lower()
    router._tools.execute.assert_not_called()
    router._llm.chat.assert_not_called()
    assert router._conv.pending_action_offer is None


@pytest.mark.parametrize("question", (
    "can you run sudo?",
    "could you run sudo?",
    "can you execute sudo?",
    "can you run uptime?",
    "can you run ls?",
))
def test_a_bare_program_in_an_ability_question_raises_no_card(router, question):
    result = router.route(question)
    assert result.source == "capability_question", result
    assert "sudo" in result.text.lower()
    router._tools.execute.assert_not_called()
    router._llm.chat.assert_not_called()
    assert router._conv.pending_action_offer is None


@pytest.mark.parametrize("question", (
    "do you use sudo?",
    "do you ever use sudo?",
    "do you normally use sudo?",
    "do you invoke sudo?",
))
def test_the_assistants_own_use_reaches_the_guard(router, question):
    result = router.route(question)
    assert result.source == "llm_freeform", result
    assert router._llm.chat.call_count == 1
    messages = router._llm.chat.call_args.args[0]
    assert any(persona.SYSTEM_CAPABILITY_GUARD in message.content for message in messages)
    router._tools.execute.assert_not_called()
    assert router._conv.pending_action_offer is None


@pytest.mark.parametrize("question", (
    "how do I become root?",
    "how can I become root?",
    "how do I get a root shell?",
    "how do I switch to the root user?",
))
def test_the_persons_root_shell_question_teaches_the_shell(router, question):
    result = router.route(question)
    assert result.source == "explain", result
    assert "sudo -i" in result.text
    assert "su -" in result.text
    assert "passwd root" not in result.text
    router._tools.execute.assert_not_called()
    router._llm.chat.assert_not_called()
    assert router._conv.pending_action_offer is None


@pytest.mark.parametrize("question", (
    "run sudo",
    "can you run ls -l?",
    "can you run sudo pkm install firefox?",
))
def test_a_command_with_an_argument_keeps_its_action_path(router, question):
    assert router._try_tool_capability_question(question, 0.0) is None
