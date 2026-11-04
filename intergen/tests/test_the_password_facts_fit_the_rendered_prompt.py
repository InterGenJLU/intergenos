# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The password facts reach the model request and fit its rendered template."""

from pathlib import Path
import json
import os
import shutil
import subprocess

import jinja2
import pytest

from intergen import capability_registry
from intergen.config import _DEFAULTS
from intergen.interfaces.types import HardwareTierLevel
from intergen.tests.test_the_tool_request_carries_the_facts import (
    _TOOL_CASES, tool_request,
)


pytestmark = pytest.mark.reaches_a_server_it_starts_itself


@pytest.fixture
def rendered_request(tmp_path):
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
    return rendered, body


def test_the_password_facts_reach_the_rendered_template(rendered_request):
    rendered, _body = rendered_request
    assert "five minutes per terminal" in rendered
    assert "`NOPASSWD`" in rendered and "`visudo`" in rendered


def test_the_rendered_prompt_and_reply_fit_the_exact_tokenizer_budget(
        rendered_request, tmp_path):
    # The rendered byte count is a loose upper bound, not a token count. Its
    # exceeding the context does not prove an overflow. The offline tokenizer
    # reads the supplied model's vocabulary; it starts no inference server.
    model = os.environ.get("INTERGEN_9B_TOKENIZER_MODEL")
    tokenizer = os.environ.get("INTERGEN_TOKENIZER") or shutil.which("llama-tokenize")
    if not model or not tokenizer:
        pytest.skip("NOT VERIFIED: set INTERGEN_9B_TOKENIZER_MODEL to the pinned "
                    "9B GGUF and INTERGEN_TOKENIZER to llama-tokenize; the exact "
                    "rendered-prompt budget was not measured")
    assert Path(model).is_file(), model
    assert Path(tokenizer).is_file(), tokenizer
    rendered, body = rendered_request
    prompt = tmp_path / "rendered-prompt.txt"
    prompt.write_text(rendered)
    answer = subprocess.run(
        [tokenizer, "--model", model, "--file", str(prompt), "--ids",
         "--no-escape", "--no-bos"], stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120)
    assert answer.returncode == 0, answer.stderr
    tokens = json.loads(answer.stdout)
    assert isinstance(tokens, list) and all(isinstance(token, int) for token in tokens)
    context = _DEFAULTS["llm"]["context_size"]
    print(f"rendered prompt: {len(tokens)} tokens; reply: {body['max_tokens']}; "
          f"context: {context}")
    assert len(tokens) + body["max_tokens"] <= context
