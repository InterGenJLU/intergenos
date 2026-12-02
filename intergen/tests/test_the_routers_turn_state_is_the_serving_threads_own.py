# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Overlapping requests retain their readings through routing and web delivery.

The router is real; the held model call is a stand-in and runs no model. The
browser case sends its request to an HTTP server started by the test, receives
its SSE reply and reads the shipped streamer's final frame. Every answer check
names the request it answers. The existing conversation-binding controls stay
in test_a_turns_earlier_result_stays_with_its_conversation.py.
"""
from __future__ import annotations

import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from intergen.interfaces.types import LLMResponse, RouteResult, ToolCall
from intergen.interfaces.provenance import Provenance
from intergen.tests.test_truth_screens import _router
from intergen.tests.test_both_surfaces_send_the_model_the_same_request import (
    Case, _router as _http_router, _Socket, _unclocked)
from intergen.tests.test_glass_model_request import _Capture, _sse
from intergen.web_server import ConnectionContext, WebServer

FIRST = "why does my laptop feel slow lately"
SECOND = "what year was Linux created?"
ANSWERS = {FIRST: "The first question calls for investigation.",
           SECOND: "Linux was created in 1991."}
WAIT = 10


def _review_first(*_args, **_kwargs):
    return "deny"


def _review_second(*_args, **_kwargs):
    return "allow_once"


READINGS = {
    "_current_query_type": ("diagnostic", "general"),
    "_last_semantic_score": (0.25, 0.75),
    "_review_callback": (_review_first, _review_second),
    "_route_trail": ([{"stage": "semantic", "outcome": "info"}],
                     [{"stage": "keyword", "outcome": "info"}]),
    "_reoffer_tail": ("first tail", "second tail"),
    "_reoffer_reminder": ("first reminder", "second reminder"),
    "_effective_input": ("first input", "second input"),
    "_last_synthesis_rejection": ("first rejection", "second rejection"),
}


@pytest.mark.parametrize("field", READINGS)
def test_a_held_request_reads_its_own_note_after_the_next_request(field):
    router = _router(locked=True)
    router._howto = None
    router._reference = None
    router._wiki_retrieval = None
    conversation = router.new_conversation()
    entered, release = threading.Event(), threading.Event()
    seen, results, errors = {}, {}, []
    first_value, second_value = READINGS[field]

    def chat(messages, **_kwargs):
        question = next(m.content for m in reversed(messages)
                        if m.role.value == "user")
        question = FIRST if FIRST in question else SECOND
        if field != "_review_callback":
            setattr(router, field, first_value if question == FIRST else second_value)
        if question == FIRST:
            entered.set()
            assert release.wait(WAIT), "the second request never released the first"
        reading = getattr(router, field, None)
        seen[question] = (reading(ToolCall(
            name="demo", arguments={}, source_of_request=Provenance.USER_DIRECT), None)
                          if field == "_review_callback" else reading)
        return LLMResponse(text=ANSWERS[question], model="test")

    router._llm.chat = chat

    def first():
        try:
            results[FIRST] = router.route(FIRST, conversation=conversation,
                                          review_callback=_review_first)
        except BaseException as error:
            errors.append(error)

    worker = threading.Thread(target=first)
    worker.start()
    try:
        assert entered.wait(WAIT), (FIRST, "did not reach its model call", errors)
        results[SECOND] = router.route(SECOND, conversation=conversation,
                                       review_callback=_review_second)
        assert worker.is_alive(), "the requests did not overlap"
    finally:
        release.set()
        worker.join(WAIT)
    assert not worker.is_alive()
    assert not errors, errors
    expected_first = "deny" if field == "_review_callback" else first_value
    expected_second = "allow_once" if field == "_review_callback" else second_value
    assert seen[FIRST] == expected_first, (FIRST, field, seen)
    assert seen[SECOND] == expected_second, (SECOND, field, seen)
    for question, result in results.items():
        assert ANSWERS[question] in result.text, (question, result.text)
        if field == "_current_query_type":
            assert result.query_type == (first_value if question == FIRST
                                         else second_value), (question, result)
        if field == "_last_semantic_score":
            assert result.route_confidence == (first_value if question == FIRST
                                               else second_value), (question, result)
        print("REQUEST_REPLY " + json.dumps({"request": question,
                                             "reply": result.text}))


@pytest.mark.reaches_a_server_it_starts_itself
def test_the_browser_sends_the_held_requests_prompt_and_delivers_its_reply(tmp_path):
    answer = ANSWERS[FIRST]
    capture = _Capture([(200, "text/event-stream", _sse(answer))])
    case = Case("held_diagnostic", FIRST, "llm_freeform", "", locked=True)
    try:
        router, registry, _cache, _assemblies = _http_router(case, tmp_path, capture)
        router.detach_conversation()
        conversation = router.new_conversation()
        first = router.route(FIRST, conversation=conversation, decide_only=True)
        assert first.source == "llm_freeform", (FIRST, first)
        with router.bind_conversation(conversation):
            expected_type = router._current_query_type
            expected_system = router._llm.build_system_messages(
                query_type=expected_type, with_tools=False)[0].content
        second = router.route(SECOND, conversation=conversation, decide_only=True)
        assert second.source == "llm_freeform", (SECOND, second)
        with router.bind_conversation(conversation):
            assert router._current_query_type != expected_type
        server = WebServer(router=router, llm=router._llm, tools=registry,
                           governance=None)
        ctx = ConnectionContext(client_id="held", source_interface="web",
                                ws=_Socket(), conversation=conversation)
        asyncio.run(server._stream_llm_response(ctx, "first", FIRST, first))
        requests = [json.loads(body) for body in capture.bodies]
        ends = [frame for frame in ctx.ws.sent if frame.get("type") == "stream_end"]
        print("BROWSER_BOUNDARY " + json.dumps({"request": FIRST,
                                               "http_requests": requests,
                                               "frames": ctx.ws.sent}))
        assert len(requests) == 1, (FIRST, requests, ends)
        actual_system = requests[0]["messages"][0]
        assert _unclocked([actual_system]) == _unclocked([
            {"role": "system", "content": expected_system}]), (FIRST, requests, ends)
        assert FIRST in requests[0]["messages"][-1]["content"], (FIRST, requests)
        assert len(ends) == 1, (FIRST, ends)
        assert ends[0]["full_response"] == answer, (FIRST, ends)
        assert ends[0]["confidence"] == first.route_confidence, (FIRST, ends)
        assert router._conversation_or_none() is None
    finally:
        capture.close()


def test_binding_a_result_on_a_reused_worker_restores_the_conversations_reading():
    router = _router(locked=True)
    conversation = router.new_conversation()
    first = RouteResult()
    first.query_type = "diagnostic"
    first.route_confidence = 0.25
    server = WebServer(router=router, llm=router._llm, tools=None, governance=None)
    ctx = ConnectionContext(client_id="bound", source_interface="web", ws=_Socket(),
                            conversation=conversation)

    def work():
        with router.bind_conversation(conversation):
            router._current_query_type = "general"
            router._last_semantic_score = 0.75
        def read():
            return router._current_query_type, router._last_semantic_score
        assert server._bound(ctx, read, turn=first) == ("diagnostic", 0.25)
        def fail():
            assert read() == ("diagnostic", 0.25)
            raise ValueError("the consumer failed")
        with pytest.raises(ValueError, match="the consumer failed"):
            server._bound(ctx, fail, turn=first)
        assert server._bound(ctx, read) == ("general", 0.75)

    with ThreadPoolExecutor(max_workers=1) as workers:
        workers.submit(work).result(timeout=WAIT)
        workers.submit(work).result(timeout=WAIT)


@pytest.mark.parametrize("raises", [False, True])
def test_a_read_only_question_preserves_the_requests_note_until_committed(raises):
    """The merged ladder reads notes speculatively, then commits them once."""
    router = _router(locked=True)
    router._howto = router._reference = router._wiki_retrieval = None
    checked = []

    def chat(messages, **_kwargs):
        router._last_semantic_score = 0.25

        def question():
            router._last_semantic_score = 0.75
            if raises:
                raise ValueError("the reading failed")
            return "read"

        if raises:
            with pytest.raises(ValueError, match="the reading failed"):
                router._asked_as_a_reading(question)
            assert router._last_semantic_score == 0.25
        else:
            answer, records, notes = router._asked_as_a_reading(question)
            assert answer == "read" and records == ()
            assert router._last_semantic_score == 0.25
            assert notes == (("_last_semantic_score", 0.75),)
            router._set_notes(notes)
            assert router._last_semantic_score == 0.75
        checked.append(True)
        return LLMResponse(text=ANSWERS[FIRST], model="test")

    router._llm.chat = chat
    result = router.route(FIRST)
    assert checked == [True]
    assert ANSWERS[FIRST] in result.text, (FIRST, result.text)
    assert result.route_confidence == (0.25 if raises else 0.75), (FIRST, result)
    print("REQUEST_REPLY " + json.dumps({"request": FIRST, "reply": result.text}))


@pytest.mark.parametrize("field", READINGS)
def test_the_ladder_observer_detects_a_change_to_each_request_reading(field):
    from intergen.tests.test_the_ladder_claims_then_acts import _digest
    router = _router(locked=True)
    router._howto = router._reference = router._wiki_retrieval = None
    checked = []

    def chat(messages, **_kwargs):
        before = _digest(router)
        setattr(router, field, READINGS[field][1])
        assert _digest(router) != before, (field, "the observer missed a write")
        checked.append(True)
        return LLMResponse(text=ANSWERS[FIRST], model="test")

    router._llm.chat = chat
    result = router.route(FIRST)
    assert checked == [True]
    assert ANSWERS[FIRST] in result.text, (FIRST, result.text)
    print("REQUEST_REPLY " + json.dumps({"request": FIRST, "reply": result.text}))
