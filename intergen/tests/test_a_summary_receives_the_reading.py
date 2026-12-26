# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A fixed reading already answers a request for its summary."""
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from intergen.interfaces.types import ToolResult
from intergen.tests.test_router_dispatch_provenance import DF_OUTPUT, LSCPU_OUTPUT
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


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("wording", ["a summary", "a short summary", "a brief summary",
                                    "a one line summary", "a one-line summary"])
@pytest.mark.parametrize("first, command, output, expected", [
    ("Check my disk space and ", "df -h", DF_OUTPUT, "Disk: 50 GB used of 100 GB"),
    ("What is my CPU? Then ", "lscpu", LSCPU_OUTPUT, "CPU: Example X1"),
    ("What is my hostname and ", "hostname", "maple", "Your hostname is maple."),
])
def test_a_template_answers_the_summary_once(locked, wording, first, command, output, expected):
    router = router_without_a_model(locked=locked)

    def read(call, **kwargs):
        assert call.name == "run_command" and call.arguments["command"] == command
        return ToolResult(call_id=call.call_id, name=call.name, content=output, executed=True)

    router._tools.execute = Mock(side_effect=read)
    usage = SimpleNamespace(total=100 * 10**9, used=50 * 10**9, free=50 * 10**9)
    question = first + "write " + wording + "."
    with this_machine(router, route=True), patch("shutil.disk_usage", return_value=usage):
        result = router.route(question)
    assert result.text.startswith(expected) and result.text.count(expected) == 1
    assert result.text == router._conv.transcript[-1][1]
    router._tools.execute.assert_called_once()
    assert result.answer_linkage.call_id == result.tool_calls[0].call_id
    assert result.answer_linkage.renderer == "template"
    assert not result.used_llm
    router._llm.chat.assert_not_called()
    router._llm.stream_with_tools.assert_not_called()
