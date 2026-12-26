# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A fixed reading already answers a request for its summary."""
from unittest.mock import Mock, patch

import pytest

from intergen.tests.whole_exchange_on_this_machine import (
    PRINTS, router_without_a_model, the_model_drafts, this_machine)


OUTPUT = "total used free shared buff/cache available\nMem: 123Gi 25Gi 1Gi 0Gi 97Gi 93Gi"
READING = "You have 93Gi of memory available (of 123Gi total)."


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("decide_only", [True, False])
@pytest.mark.parametrize("second, output, expected", [
    ("write a summary", OUTPUT, READING),
    ("write a short summary", OUTPUT, READING),
    ("write a summary", None, "I couldn't obtain a usable memory reading from this "
     "machine. The read-only check is `free -h`."),
])
def test_the_reading_is_the_whole_summary(locked, decide_only, second, output, expected):
    router = router_without_a_model(locked=locked)
    router._tools.execute = Mock(side_effect=AssertionError("unexpected dispatch"))
    question = "check my memory and " + second
    with this_machine(router, route=True), patch.dict(PRINTS, {"free -h": output}):
        result = router.route(question, decide_only=decide_only)
        router._run_fixed_command.assert_called_once_with("free -h")
    assert result.handled and result.text == expected
    assert not result.used_llm
    router._llm.chat.assert_not_called()
    router._llm.stream_with_tools.assert_not_called()
    assert router._conv.transcript == [(question, expected)]
    assert not router._compound_back_reference


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("second", [
    "write a summary of Hamlet",
    "write a Hamlet summary",
    "write a poem",
    "what year was Linux created?",
])
def test_a_subject_of_its_own_gets_its_own_answer(locked, second):
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, "Here is a short answer.", locked=locked)
    router._tools.execute = Mock(side_effect=AssertionError("unexpected dispatch"))
    prompts = []
    for method in ("chat", "stream_with_tools"):
        original = getattr(router._llm, method)

        def record(messages, _call=original, **kwargs):
            prompts.append([m.content for m in messages])
            return _call(messages, **kwargs)
        setattr(router._llm, method, record)
    with this_machine(router, route=True), patch.dict(PRINTS, {"free -h": OUTPUT}):
        result = router.route("check my memory and " + second)
    assert result.source == "decomposed"
    assert READING in result.text
    assert prompts and prompts[-1][-1] == second
    assert all("93Gi" not in text and "buff/cache" not in text for text in prompts[-1])
    assert not router._compound_back_reference


@pytest.mark.parametrize("locked", [True, False])
def test_a_third_part_keeps_its_own_number(locked):
    router = router_without_a_model(locked=locked)
    router._tools.execute = Mock(side_effect=AssertionError("unexpected dispatch"))
    question = "check my memory and write a summary and check my kernel"
    with this_machine(router, route=True), patch.dict(PRINTS, {"free -h": OUTPUT, "uname -r": "6.0-example"}):
        result = router.route(question)
    assert result.text.endswith(f"**1.** {READING}\n\n**2.** Kernel version: 6.0-example.")
    assert result.text.count("93Gi") == 1
    assert not result.used_llm
