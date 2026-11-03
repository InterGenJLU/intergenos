# SPDX-License-Identifier: GPL-3.0-or-later
"""Model timing includes opening the request, where prompt evaluation can run."""
from __future__ import annotations

import io
import json
import urllib.error
from unittest import mock

import pytest

from intergen.interfaces.types import Message, MessageRole, ToolSchema
from intergen.llm import LLMRouter


class Clock:
    def __init__(self):
        self.now = 0.0

    def advance(self, seconds):
        self.now += seconds


class Reply:
    def __init__(self, clock, generation_seconds):
        self.clock = clock
        self.generation_seconds = generation_seconds
        self.closed = False

    def __iter__(self):
        yield b'data: {"choices":[{"delta":{"content":"The service is active."}}]}\n'
        self.clock.advance(self.generation_seconds)
        yield b'data: {"choices":[{"delta":{},"finish_reason":"stop"}],"timings":{"prompt_n":1347,"predicted_n":768}}\n'
        yield b'data: [DONE]\n'

    def close(self):
        self.closed = True


@pytest.mark.parametrize('path', ['text', 'tools', 'tools_after_overflow', 'synthesis'])
def test_request_metrics_include_the_prompt_wait(path):
    # Prompt and generation legs are played on a virtual clock at the model
    # boundary; no real model, daemon, or tool is invoked.
    prompt_seconds = 55.09914
    generation_seconds = 128.63876
    clock = Clock()
    reply = Reply(clock, generation_seconds)
    llm = LLMRouter()
    llm._tool_calling = True
    messages = [Message(role=MessageRole.USER, content='Is the service active?')]
    tools = [ToolSchema(name='check_status', description='Read service status',
                        parameters={'type': 'object', 'properties': {}})]
    events = []
    openings = []

    def open_request(request, **kwargs):
        openings.append(json.loads(request.data))
        if path == 'tools_after_overflow' and len(openings) == 1:
            clock.advance(3.0)
            raise urllib.error.HTTPError(
                request.full_url, 400, 'context too large', {},
                io.BytesIO(b'{"error":{"type":"exceed_context_size_error"}}'))
        clock.advance(prompt_seconds)
        return reply

    def emit(phase, event, **kwargs):
        events.append((phase, event, kwargs))

    with mock.patch('intergen.llm.time.monotonic', side_effect=lambda: clock.now), \
            mock.patch('intergen.llm.urllib.request.urlopen', side_effect=open_request), \
            mock.patch('intergen.llm.glass.emit', side_effect=emit), \
            mock.patch('intergen.llm.glass.model_request', side_effect=['first', 'second']):
        if path == 'text':
            assert ''.join(llm.stream(messages)) == 'The service is active.'
        elif path.startswith('tools'):
            assert ''.join(llm.stream_with_tools(messages, tools=tools)) == 'The service is active.'
        else:
            assert llm._synthesis_attempt({'messages': [], 'max_tokens': 768}) == 'The service is active.'

    assert reply.closed
    assert len(openings) == (2 if path == 'tools_after_overflow' else 1)
    completions = [x[2] for x in events if x[:2] == ('model', 'complete')]
    assert len(completions) == 1
    assert completions[0]['dur_ms'] == pytest.approx(
        (prompt_seconds + generation_seconds) * 1000)
    if path != 'synthesis':
        first_tokens = [x[2] for x in events if x[:2] == ('model', 'first_token')]
        assert len(first_tokens) == 1
        assert first_tokens[0]['dur_ms'] == pytest.approx(prompt_seconds * 1000)
