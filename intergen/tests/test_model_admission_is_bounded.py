# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An occupied model and one waiting turn leave the next caller an answer.

The real model client talks only to the loopback server owned by this test.
The semaphore observer acknowledges the waiting caller at its blocking
acquisition; it does not change acquisition or release. The excess turn goes
through the real router and must return before the first stream is released.
"""
from __future__ import annotations

import asyncio
import threading
import time

import pytest

from intergen.interfaces.types import HardwareTierLevel, Message, MessageRole
from intergen.llm import LLMRouter
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher
from intergen.session_manager import SessionManager
from intergen.tests.fake_model_server import FakeModelServer
from intergen.tool_registry import ToolRegistry
from intergen.web_server import ConnectionContext, WebServer

pytestmark = pytest.mark.reaches_a_server_it_starts_itself
ASK = 'Describe a quiet river in one sentence.'
MESSAGES = [Message(role=MessageRole.USER, content=ASK)]


class _ObservedSlot:
    def __init__(self, slot):
        self.slot = slot
        self.waiting = threading.Event()

    def acquire(self, *args, **kwargs):
        if kwargs.get('blocking', True):
            self.waiting.set()
        return self.slot.acquire(*args, **kwargs)

    def release(self):
        self.slot.release()


@pytest.mark.parametrize('surface', ['bus', 'panel'])
def test_an_excess_model_turn_gets_the_waiting_answer_without_waiting(surface, tmp_path):
    with FakeModelServer() as server:
        llm = LLMRouter({'endpoint': server.endpoint, 'request_timeout': 5})
        llm._model_slot = slot = _ObservedSlot(llm._model_slot)
        router = ConversationRouter(
            tool_registry=ToolRegistry(), semantic_matcher=SemanticMatcher(embedder=None),
            llm=llm, hardware_tier=HardwareTierLevel.TIER_1, lock_dispatch=True)
        active = llm.stream(MESSAGES)
        assert next(active)
        slot.waiting.clear()
        queued_tokens, errors, results = [], [], []
        done = threading.Event()

        def queued():
            try:
                queued_tokens.extend(llm.stream(MESSAGES))
            except Exception as exc:
                errors.append(exc)

        def excess():
            try:
                if surface == 'bus':
                    results.append(router.route(ASK, conversation=router.new_conversation()))
                else:
                    class Socket:
                        closed = False
                        sent = []

                        async def send_json(self, frame):
                            self.sent.append(frame)

                    panel = WebServer(router=router, llm=llm, tools=ToolRegistry(),
                                      governance=None)
                    panel._sessions = SessionManager(sessions_dir=tmp_path / 'sessions')
                    tab = ConnectionContext(
                        client_id='admission', source_interface='web', ws=Socket(),
                        conversation=router.new_conversation())
                    asyncio.run(panel._handle_client_message(
                        tab, {'type': 'message', 'content': ASK}))
                    assert len(tab.conversation.transcript) == 1
                    assert len(tab.session_history) == 2
                    assert all(isinstance(message, Message) for message in tab.session_history)
                    results.extend(frame for frame in tab.ws.sent
                                   if frame.get('type') == 'stream_end')
            except Exception as exc:
                errors.append(exc)
            finally:
                done.set()

        waiter = threading.Thread(target=queued)
        caller = threading.Thread(target=excess)
        waiter.start()
        try:
            assert slot.waiting.wait(5), 'the middle caller never reached the occupied slot'
            started = time.monotonic()
            caller.start()
            answered_before_release = done.wait(1)
            elapsed = time.monotonic() - started
            sent_before_release = len(server.snapshot()['requests'])
        finally:
            active.close()
            waiter.join(10)
            if caller.ident is not None:
                caller.join(10)
        assert not waiter.is_alive() and not caller.is_alive()
        assert not errors, errors
        assert answered_before_release, 'the excess caller waited behind the occupied model'
        assert elapsed < 1
        assert sent_before_release == 1
        assert queued_tokens
        assert len(results) == 1
        result = results[0]
        if surface == 'bus':
            assert result.source == 'model_busy'
            assert result.handled and result.text
            text = result.text
            assert result.answer_linkage.kind == 'code'
            assert result.answer_linkage.renderer == 'model_busy'
        else:
            assert result['source'] == 'model_busy'
            text = result['full_response']
        assert 'waiting' in text.lower() and 'seconds' in text.lower()
        assert len(server.snapshot()['requests']) == 2
        # Once both admitted streams finish, the next call must be admitted.
        assert list(llm.stream(MESSAGES))
        assert len(server.snapshot()['requests']) == 3
