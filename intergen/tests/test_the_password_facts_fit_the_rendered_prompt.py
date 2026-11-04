# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The password facts reach the model request and fit its rendered template."""

from pathlib import Path

import jinja2
import pytest

from intergen import capability_registry
from intergen.config import _DEFAULTS
from intergen.interfaces.types import HardwareTierLevel
from intergen.tests.test_the_tool_request_carries_the_facts import (
    _TOOL_CASES, tool_request,
)


@pytest.mark.reaches_a_server_it_starts_itself
def test_the_password_facts_fit_the_served_template_with_room_for_the_reply(tmp_path):
    # Capture the real request at a loopback endpoint owned by this case. The
    # model's text is a stand-in; the router, serializer and template are real.
    case = _TOOL_CASES["tools_system_category_guard"]
    _raw, body = tool_request(case, HardwareTierLevel.TIER_2, tmp_path)
    guard = capability_registry.build_system_capability_guard()
    assert "`NOPASSWD`" in guard
    assert guard in body["messages"][1]["content"]
    installed_template = Path(_DEFAULTS["llama_server"]["chat_template_file"])
    template_path = Path(__file__).resolve().parents[1] / "data" / installed_template.name
    environment = jinja2.Environment()

    def refuse(message):
        raise AssertionError(message)

    environment.globals["raise_exception"] = refuse
    rendered = environment.from_string(template_path.read_text()).render(
        messages=body["messages"], tools=body["tools"],
        add_generation_prompt=True, enable_thinking=False)
    assert guard in rendered
    assert rendered.count("<|im_start|>system\n") == 1
    # A UTF-8 byte bounds a byte-level tokenizer's minimum unit. Include the
    # template itself and the requested output tokens rather than estimating
    # either from a character/token ratio.
    upper_bound = len(rendered.encode("utf-8")) + body["max_tokens"]
    assert upper_bound <= _DEFAULTS["llm"]["context_size"], (
        len(rendered.encode("utf-8")), body["max_tokens"],
        _DEFAULTS["llm"]["context_size"])
