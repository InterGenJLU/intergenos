# SPDX-License-Identifier: GPL-3.0-or-later
"""A local retry is admitted only when its observed rate fits the response window."""
from __future__ import annotations

import contextlib
import json
from unittest import mock

import pytest

from intergen.dbus_daemon import InterGenDaemon
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import EscalationMode, LLMResponse, Message, MessageRole, ToolCall
from intergen.llm import LLMRouter
from intergen.router import ConversationRouter, RouteResult


class Clock:
    now = 0.0

    def advance(self, seconds):
        self.now += seconds


class ModelReply:
    def __init__(self, clock, seconds, count, *, finish='length'):
        self.clock, self.seconds, self.count = clock, seconds, count
        self.finish = finish
        self.closed = False

    def __iter__(self):
        self.clock.advance(self.seconds)
        text = 'The service is active, and' if self.finish == 'length' else 'The service is active.'
        yield ('data: ' + json.dumps({'choices': [{'delta': {'content': text}}]}) + '\n').encode()
        yield ('data: ' + json.dumps({'choices': [{'delta': {}, 'finish_reason': self.finish}],
                                     'timings': {'prompt_n': 1347, 'predicted_n': self.count}}) + '\n').encode()
        yield b'data: [DONE]\n'

    def close(self):
        self.closed = True


def exercise(path, *, first_seconds, count=768, routing_seconds=0):
    clock = Clock()
    llm = LLMRouter()
    llm.set_escalation_mode(EscalationMode.NEVER)
    messages = [Message(role=MessageRole.USER, content='Describe the service configuration.')]
    openings, replies, events = [], [], []

    # The model is faked at the one boundary every request passes, the
    # interruptible open (a bound turn stop takes its own connection past
    # urlopen), never at urlopen alone.
    def open_request(request, **kwargs):
        openings.append(json.loads(request.data))
        reply = ModelReply(clock, first_seconds if len(openings) == 1 else 1.0,
                           count if len(openings) == 1 else 8,
                           finish='length' if len(openings) == 1 else 'stop')
        replies.append(reply)
        return reply

    with mock.patch('intergen.llm.time.monotonic', side_effect=lambda: clock.now), \
            mock.patch('intergen.llm._open_model_request', side_effect=open_request), \
            mock.patch('intergen.llm.glass.model_request', return_value='call'), \
            mock.patch('intergen.llm.glass.emit', side_effect=lambda phase, event, **kw: events.append((phase, event, kw))):
        if path == 'chat':
            answer = llm.chat(messages, max_tokens=768)
        elif path == 'agentic':
            answer = llm.continue_after_tool_call(
                messages, ToolCall(name='read_status', arguments={},
                                   source_of_request=Provenance.USER_DIRECT),
                'configuration: active', max_tokens=768)
        else:
            router = object.__new__(ConversationRouter)
            router._llm = llm
            daemon = InterGenDaemon()
            daemon._router = mock.Mock()
            daemon._router.serving_turn = contextlib.nullcontext

            def route(*args, **kwargs):
                clock.advance(routing_seconds)
                text = router._synthesize_tool_result(
                    'Is the service active?', 'read_status', 'configuration: active',
                    raw_output='configuration: active', success=True)
                return RouteResult(text=text, source='keyword', handled=True)

            daemon._router.route.side_effect = route
            answer = json.loads(daemon.ask('Is the service active?'))['response']

    assert all(r.closed for r in replies)
    return answer, openings, events, clock.now


@pytest.mark.parametrize('path', ['chat', 'agentic'])
def test_a_slow_completed_attempt_does_not_start_an_unaffordable_retry(path):
    answer, openings, events, elapsed = exercise(path, first_seconds=183.7379)
    assert len(openings) == 1
    assert elapsed < 300
    if path == 'chat':
        assert answer.quality_passed is False
    else:
        assert answer is None
    plans = [x[2]['detail'] for x in events if x[:2] == ('model', 'retry_budget')]
    assert len(plans) == 1
    assert plans[0]['verdict'] == 'skip'
    assert plans[0]['estimated_retry_seconds'] > plans[0]['remaining_seconds']


def test_routing_time_is_charged_before_a_synthesis_retry():
    answer, openings, events, elapsed = exercise(
        'bus', first_seconds=100.0, routing_seconds=80.0)
    assert len(openings) == 1
    assert elapsed == 180.0
    assert answer == 'Here is what read_status returned:\n\n```\nconfiguration: active\n```'


@pytest.mark.parametrize('path', ['chat', 'agentic'])
def test_a_retry_that_fits_the_observed_rate_can_complete(path):
    answer, openings, events, elapsed = exercise(path, first_seconds=10.0)
    assert len(openings) == 2
    assert openings[1]['max_tokens'] == 1536
    assert answer.text == 'The service is active.'


@pytest.mark.parametrize('path', ['chat', 'agentic'])
def test_missing_completion_counts_do_not_certify_a_retry_rate(path):
    answer, openings, events, elapsed = exercise(path, first_seconds=10.0, count=0)
    assert len(openings) == 1
    plans = [x[2]['detail'] for x in events if x[:2] == ('model', 'retry_budget')]
    assert plans[0]['reason'] == 'unmeasured_completion_rate'


def test_skipping_a_local_retry_preserves_the_authorized_cloud_fallback():
    # This is a routing control with a stand-in authorization result and
    # provider; no consent surface or outbound request is invoked.
    cloud_reply = LLMResponse(text='The service is active.', model='test', local=False)
    with mock.patch.object(LLMRouter, '_an_unprompted_send_is_authorised', return_value=True), \
            mock.patch.object(LLMRouter, '_escalate_to_cloud', return_value=cloud_reply) as cloud:
        answer, openings, events, elapsed = exercise('chat', first_seconds=183.7379)
    assert len(openings) == 1
    assert answer is cloud_reply
    cloud.assert_called_once()
