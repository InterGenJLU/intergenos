# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The router's turn lock is released around the model's call, and one model
request at a time leaves this process.

WHAT THE CODE PROMISES (F-D). The desktop bus served a whole turn on its
dispatch thread, so every other call waited behind a model turn. A turn now
runs on a thread of its own, and the router routes one turn at a time under a
lock it holds for every rung but the model's own call (serving_turn,
_model_phase): while one turn waits on the model, another is routed and
answered. One generation at a time leaves the process (the client's model
slot), whichever surface asks, and a slot not freed within the request
timeout sends nothing and says so.

WHAT IS PINNED HERE.
  * A second thread's turn waits while the first is routing and is served the
    moment the first enters its model phase; the first has the lock back when
    its model phase ends, raised or not; the holder re-enters without waiting;
    a thread holding nothing runs a model phase as it is; a router built
    without __init__ holds nothing.
  * Two streams opened at once on a loopback model double reach it one after
    the other: the second request is received only after the first stream is
    closed; a slot held past the request timeout gets no request sent and a
    recorded transport failure.

WHAT IS NOT PROVED HERE. The daemon and the bus: test_queue_fault_injection.py
runs the real daemon on a private bus with a 200-second model turn and measures
the direct answers against their budgets.
"""
from __future__ import annotations

import threading
import time
import unittest

import pytest

from intergen.interfaces.types import Message, MessageRole
from intergen.llm import LLMRouter
from intergen.router import ConversationRouter
from intergen.tests.fake_model_server import FakeModelServer

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

_WAIT = 10.0
_ASK = [Message(role=MessageRole.USER,
                content="Describe a quiet river in one sentence.")]


def _locked_router() -> ConversationRouter:
    r = ConversationRouter.__new__(ConversationRouter)
    r._turn_lock = threading.Lock()
    r._turn_lock_owner = None
    return r


def _run(name, target) -> threading.Thread:
    t = threading.Thread(target=target, name=name)
    t.start()
    return t


class TheTurnLock(unittest.TestCase):

    def test_a_second_turn_is_served_while_the_first_waits_on_the_model(self):
        r = _locked_router()
        a_in_model = threading.Event()
        a_release = threading.Event()
        b_done = threading.Event()
        order: list[str] = []

        def turn_a():
            with r.serving_turn():
                order.append("a:routing")
                with r._model_phase():
                    order.append("a:model")
                    a_in_model.set()
                    a_release.wait(_WAIT)
                order.append("a:back")

        def turn_b():
            a_in_model.wait(_WAIT)
            with r.serving_turn():
                order.append("b:served")
            b_done.set()

        ta, tb = _run("turn-a", turn_a), _run("turn-b", turn_b)
        try:
            self.assertTrue(b_done.wait(_WAIT),
                            "turn B was not served while turn A waited on the model")
        finally:
            a_release.set()
            ta.join(_WAIT)
            tb.join(_WAIT)
        self.assertEqual(order, ["a:routing", "a:model", "b:served", "a:back"])
        self.assertIsNone(r._turn_lock_owner)

    def test_a_turn_waits_while_another_is_routing(self):
        r = _locked_router()
        a_routing = threading.Event()
        a_release = threading.Event()
        served_at: list[float] = []

        def turn_a():
            with r.serving_turn():
                a_routing.set()
                a_release.wait(_WAIT)

        def turn_b():
            a_routing.wait(_WAIT)
            with r.serving_turn():
                served_at.append(time.monotonic())

        ta, tb = _run("turn-a", turn_a), _run("turn-b", turn_b)
        try:
            self.assertTrue(a_routing.wait(_WAIT))
            tb.join(0.3)
            self.assertTrue(tb.is_alive(), "turn B was served beside turn A's routing")
            released_at = time.monotonic()
        finally:
            a_release.set()
            ta.join(_WAIT)
            tb.join(_WAIT)
        self.assertFalse(tb.is_alive())
        self.assertGreaterEqual(served_at[0], released_at)

    def test_the_holder_re_enters_without_waiting_and_keeps_the_lock(self):
        r = _locked_router()
        me = threading.get_ident()
        with r.serving_turn():
            with r.serving_turn():
                self.assertEqual(r._turn_lock_owner, me)
            self.assertEqual(r._turn_lock_owner, me)
        self.assertIsNone(r._turn_lock_owner)
        self.assertTrue(r._turn_lock.acquire(blocking=False))
        r._turn_lock.release()

    def test_the_lock_comes_back_when_the_model_phase_raises(self):
        r = _locked_router()
        with r.serving_turn():
            with self.assertRaises(RuntimeError):
                with r._model_phase():
                    self.assertIsNone(r._turn_lock_owner)
                    raise RuntimeError("the model failed")
            self.assertEqual(r._turn_lock_owner, threading.get_ident())
        self.assertIsNone(r._turn_lock_owner)

    def test_a_thread_holding_nothing_runs_a_model_phase_as_it_is(self):
        r = _locked_router()
        with r._model_phase():
            self.assertIsNone(r._turn_lock_owner)
            self.assertTrue(r._turn_lock.acquire(blocking=False))
            r._turn_lock.release()

    def test_a_router_built_without_init_holds_nothing(self):
        r = ConversationRouter.__new__(ConversationRouter)
        with r.serving_turn(), r._model_phase():
            pass


class TheModelSlot(unittest.TestCase):

    def test_two_streams_reach_the_model_one_after_the_other(self):
        with FakeModelServer([{"latency_ms": 300}, {}]) as server:
            llm = LLMRouter({"endpoint": server.endpoint, "request_timeout": 30})
            first = llm.stream(_ASK)
            self.assertTrue(next(first))          # the open stream holds the slot
            second_tokens: list[str] = []
            started = threading.Event()

            def read_second():
                started.set()
                second_tokens.extend(llm.stream(_ASK))

            t = _run("second", read_second)
            try:
                self.assertTrue(started.wait(_WAIT))
                t.join(0.5)
                self.assertTrue(t.is_alive(), "the second stream did not wait for the slot")
                self.assertEqual(len(server.snapshot()["requests"]), 1,
                                 "the second request reached the model beside the first")
                closed_at = time.monotonic()
            finally:
                first.close()
                t.join(_WAIT)
            self.assertFalse(t.is_alive())
            requests = server.snapshot()["requests"]
            self.assertEqual(len(requests), 2)
            self.assertGreaterEqual(requests[1]["received_at"], closed_at)
            self.assertTrue(second_tokens)

    def test_a_slot_held_past_the_timeout_sends_nothing_and_says_so(self):
        with FakeModelServer() as server:
            llm = LLMRouter({"endpoint": server.endpoint, "request_timeout": 1})
            first = llm.stream(_ASK)
            self.assertTrue(next(first))
            try:
                started = time.monotonic()
                second = list(llm.stream(_ASK))
                waited = time.monotonic() - started
            finally:
                first.close()
            self.assertEqual(second, [])
            self.assertGreaterEqual(waited, 1.0)
            self.assertEqual(len(server.snapshot()["requests"]), 1)
            self.assertIsNotNone(llm.transport_error,
                                 "the request that got no slot was not recorded")


if __name__ == "__main__":
    unittest.main()
