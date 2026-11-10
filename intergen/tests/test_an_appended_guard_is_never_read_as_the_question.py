# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A guard the code appends after the question is never read as the question.

The freeform route appends its guards AFTER the person's question
(router._append_guards), and the panel appends the guards the route hands it
the same way, each as a ContextMessage with the user role. Every reader that
took "the last user message" as the question read the guard instead: the
state-claim regeneration's note and the state-claim fallback's probe offer
named the guard's text as the subject, chat() sized its output budget from the
guard (400 tokens where the question asks 250) and judged its draft against
it, the health screen took the guard for the person's words, the panel's
quality gate judged its draft against the guard, and a picture rode on the
guard's message on the way to a cloud provider and to the local model.

THE TEST THAT FINDS THIS CLASS: a request of [system, the question, an
appended guard] handed to each reader, which must read the question.
"""
from __future__ import annotations

import inspect
import json
from unittest import mock

import pytest

from intergen import image_ingress, persona
from intergen import router as router_module
from intergen.interfaces.types import Message, MessageRole
from intergen.llm import ContextMessage, LLMRouter
from intergen.router import ConversationRouter
from intergen.tests.test_glass_model_request import _Capture, _llm, state  # noqa: F401 — the fixture by name
from intergen.tests.test_the_panel_screens_choose_their_texts_as_the_route_does import (
    _panel, _script)

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

QUESTION = "do you have root access on this system"
# A question about the machine's state, whose probe offer names its subject.
STATE_QUESTION = "how much memory is free right now"
GUARD = persona.SYSTEM_CAPABILITY_GUARD
IMAGE = "data:image/png;base64," + "iVBORw0KGgo" * 40


def _request(question: str = QUESTION) -> list[Message]:
    return [Message(role=MessageRole.SYSTEM, content="system prompt"),
            Message(role=MessageRole.USER, content=question),
            ContextMessage(role=MessageRole.USER, content=GUARD)]


def test_the_question_is_not_the_guard_and_reads_differently():
    """The control: each case can tell the two readings apart."""
    assert GUARD not in (QUESTION, STATE_QUESTION)
    assert (LLMRouter._estimate_max_tokens(GUARD)
            != LLMRouter._estimate_max_tokens(QUESTION))
    assert (router_module.honest_local_state_fallback(None, STATE_QUESTION)
            != router_module.honest_local_state_fallback(None, GUARD))


# ── the router's state-claim screen ────────────────────────────────────────
def test_the_state_claim_regeneration_names_the_question(state):
    sent = []

    class _Llm:
        def chat(self, messages, **_kw):
            sent.append(messages)
            raise RuntimeError("the model is not asked in this case")

    router = object.__new__(ConversationRouter)
    router._llm = _Llm()
    assert router._regenerate_without_state_claim(
        _request(STATE_QUESTION), None) is None
    # The note goes directly ahead of the person's message, which stays the
    # last message the model reads of everything the code adds; it names the
    # question, never the guard appended after it.
    request = sent[0]
    at = [m.content for m in request].index(STATE_QUESTION)
    assert request[at - 1].content == router_module.local_state_correction_note(
        None, STATE_QUESTION)


def test_the_state_claim_fallback_offers_the_probe_for_the_question():
    router = object.__new__(ConversationRouter)
    text = router._screen_fallback("state_claim_screen",
                                   _request(STATE_QUESTION), None)
    assert text == router_module.honest_local_state_fallback(None, STATE_QUESTION)


# ── the model client ───────────────────────────────────────────────────────
def _chat(state):
    """chat() over a loopback model endpoint, its quality gate recorded."""
    seen = []
    real = LLMRouter._gate_reason

    def gate(self, text, question):
        seen.append(question)
        return real(self, text, question)

    cap = _Capture()
    try:
        with mock.patch.object(LLMRouter, "_gate_reason", gate):
            _llm(cap).chat(_request())
    finally:
        cap.close()
    return [json.loads(b) for b in cap.bodies], seen


def test_chat_sizes_its_output_budget_from_the_question(state):
    bodies, _seen = _chat(state)
    assert bodies[0]["max_tokens"] == LLMRouter._estimate_max_tokens(QUESTION)


def test_chat_judges_its_draft_against_the_question(state):
    _bodies, seen = _chat(state)
    assert seen and set(seen) == {QUESTION}, seen


def test_the_health_screen_reads_the_persons_words(state):
    from intergen import semantic_health
    with mock.patch.object(semantic_health, "assess_semantic_health",
                           wraps=semantic_health.assess_semantic_health) as spy:
        LLMRouter(config=None)._run_semantic_health("A plain answer.", _request())
    texts = spy.call_args.kwargs["conversation_texts"]
    assert texts[-1] == QUESTION, texts
    assert GUARD not in texts


def test_a_cloud_escalation_carries_the_picture_on_the_question(state):
    llm = LLMRouter(config=None)
    llm._cloud_providers = {"no-contract": object()}
    messages = _request()
    llm._escalate_to_cloud(messages, image_data=IMAGE)
    assert messages[1].image_data == IMAGE
    assert messages[2].image_data is None


def test_the_local_request_carries_the_picture_on_the_question(state):
    cap = _Capture()
    try:
        llm = _llm(cap)
        llm._has_vision = True
        with mock.patch.object(image_ingress, "admitted", return_value=object()):
            list(llm.stream(_request(), image_data=IMAGE))
    finally:
        cap.close()
    sent = json.loads(cap.bodies[0])["messages"]
    assert isinstance(sent[1]["content"], list), sent[1]
    assert image_ingress.ADMISSION_MARKER in sent[1]["content"][1]["text"]
    assert sent[2]["content"] == GUARD


@pytest.mark.parametrize("after", ("a reply", "a reply and a guard"))
def test_a_picture_never_rides_past_a_reply_onto_an_earlier_question(state, after):
    """The picture goes on the person's turn: the question when only the
    code's guards follow it. A request that ends on a reply, with or without
    a guard after it, is not the person's turn: the picture is answered
    loudly, never sent on the earlier question or on the guard."""
    messages = _request()[:2] + [Message(role=MessageRole.ASSISTANT, content="Hello.")]
    if after == "a reply and a guard":
        messages.append(ContextMessage(role=MessageRole.USER, content=GUARD))
    cap = _Capture()
    try:
        llm = _llm(cap)
        llm._has_vision = True
        with mock.patch.object(image_ingress, "admitted", return_value=object()):
            out = list(llm.stream(messages, image_data=IMAGE))
    finally:
        cap.close()
    assert out == [LLMRouter._IMAGE_NOT_ATTACHED_MSG], out
    assert cap.bodies == [], cap.bodies


# ── the panel ──────────────────────────────────────────────────────────────
def test_the_panel_judges_its_draft_against_the_question(state):
    seen = []
    real = LLMRouter._gate_reason

    def gate(self, text, question, **kwargs):
        # The panel hands the gate its stream's finish reason (finish_reason=).
        caller = next((f.function for f in inspect.stack()[1:4]
                       if f.filename.endswith("web_server.py")), None)
        if caller:
            seen.append(question)
        return real(self, text, question, **kwargs)

    with mock.patch.object(LLMRouter, "_gate_reason", gate):
        _panel(QUESTION, state, _script("I run with your account's rights."))
    assert seen and set(seen) == {QUESTION}, seen
