# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A re-entry of the ladder takes the code-owned routes only, and never asks the model.

A follow-up ("do it", the reply to the one question the follow-up path asked, "open it", a command the person typed)
is resolved to a text the person did not send in those words, and the ladder is entered again with it
(ConversationRouter._act_on_resolved). Where no code-owned route took that text, the re-entry used to go on to the
model's routes: the model was handed the resolved text, its answer was written into the conversation, and the caller
then discarded it, so the person waited for a generation they never saw and the conversation's record held an
exchange that was never shown.

What these cases hold:
* three conversations that reach the model's routes through a re-entry ("do it" after "enable dark mode"; "zzzqqq"
  in reply to what "open it" and "restart it" could not tell): the model is never handed the resolved text, on the
  panel's path (decide only) and on the path that answers whole, and the conversation gains no exchange for it;
* the single-request router told to take the code-owned routes only reaches neither model route for a text each
  model branch would take (a question about what the assistant does, an uncovered how-to, a text no route takes),
  answers it unhandled and writes nothing; told nothing, the same texts reach the model routes (the control).

The model stands in with a different answer at each call: the conversation's writer drops a repeat of the exchange at
its tail, so one constant answer would hide the second write.
"""
from __future__ import annotations

import pytest

from intergen.interfaces.types import RouteResult
from intergen.tests.routing_suite import harness

INVENTORY = frozenset({"sshd.service", "nginx.service"})


@pytest.fixture(scope="module")
def h():
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, "locked", INVENTORY)
    try:
        yield made
    finally:
        made.close()


def _model_handed(h, monkeypatch) -> list:
    """Every model call from here on, as the last user message it was handed; each call answers a different text."""
    handed: list = []

    def _last_user(messages) -> str:
        for message in reversed(list(messages or [])):
            if getattr(getattr(message, "role", None), "value", "") == "user":
                return message.content
        return ""

    def chat(messages, **_kw):
        handed.append(_last_user(messages))
        return harness_llm_response(f"answer {len(handed)}")

    def stream(messages, **_kw):
        handed.append(_last_user(messages))
        yield f"answer {len(handed)}"

    llm = h.router._llm
    monkeypatch.setattr(llm, "chat", chat)
    monkeypatch.setattr(llm, "stream", stream)
    monkeypatch.setattr(llm, "stream_with_tools", stream)
    return handed


def harness_llm_response(text: str):
    from intergen.interfaces.types import LLMResponse
    return LLMResponse(text=text, model="stand-in")


def _conversation(h, *earlier: str) -> None:
    """A fresh conversation, each earlier turn routed whole and written back as the delivering service writes it."""
    h.router.reset_conversation_state()
    for text in earlier:
        h._write_back(text, h.router.route(text, decide_only=False))
    del h.calls[:]


PROBES = (
    pytest.param(("enable dark mode",), "do it", "enable dark mode", id="do it after an ask no code route takes"),
    pytest.param(("what is new today", "open it"), "zzzqqq", "open zzzqqq",
                 id="a reply naming an application to the follow-up's question"),
    pytest.param(("what is new today", "restart it"), "zzzqqq", "restart zzzqqq",
                 id="a reply naming a service to the follow-up's question"),
)
PATHS = pytest.mark.parametrize("decide_only", (True, False), ids=("decide only", "answered whole"))


@PATHS
@pytest.mark.parametrize("earlier, text, resolved", PROBES)
def test_a_resolved_ask_no_code_route_takes_is_never_handed_to_the_model(h, monkeypatch, earlier, text, resolved,
                                                                         decide_only):
    # A manager that does not answer: a service it does not know is told by the keyword stage, which takes that text.
    monkeypatch.setattr(h.router, "_read_service_unit", lambda *_a, **_k: ("unreadable", "", "no answer"), raising=False)
    _conversation(h, *earlier)
    handed = _model_handed(h, monkeypatch)
    before = list(h.router._conv.transcript)
    result = h.router.route(text, decide_only=decide_only)
    assert resolved not in handed, f"the model was handed the resolved ask: {handed}"
    after = list(h.router._conv.transcript)
    assert after[:len(before)] == before
    gained = after[len(before):]
    assert all(said != resolved for said, _answer in gained), f"the conversation gained an unseen exchange: {gained}"
    if decide_only:
        # The panel's turn writes its own exchange when it has streamed it: the route itself writes nothing.
        assert gained == [] and handed == []
    else:
        assert result.handled


BRANCHES = (
    pytest.param("what can you do for me?", id="what the assistant does"),
    pytest.param("how do i frobnicate a zorblax", id="an uncovered how-to"),
    pytest.param("zzzqqq", id="a text no route takes"),
)


@pytest.mark.parametrize("text", BRANCHES)
@pytest.mark.parametrize("code_owned_only", (True, False), ids=("the code-owned routes only", "the control"))
def test_the_single_request_router_told_so_takes_no_model_route_and_writes_nothing(h, monkeypatch, text,
                                                                                code_owned_only):
    _conversation(h)
    reached: list = []

    def model_route(name):
        def route(user_input, *_a, **_kw):
            reached.append((name, user_input))
            return RouteResult(text="a model's answer", source=name, handled=name == "llm_freeform")
        return route

    monkeypatch.setattr(h.router, "_try_llm_tools", model_route("llm_tools"))
    monkeypatch.setattr(h.router, "_try_llm_freeform", model_route("llm_freeform"))
    before = list(h.router._conv.transcript)
    if code_owned_only:
        result = h.router._route_single(text, trail_scope="follow_up", code_owned_only=True)
    else:
        result = h.router._route_single(text, trail_scope="follow_up")
    if code_owned_only:
        assert reached == []
        assert not result.handled and result.text == ""
        assert list(h.router._conv.transcript) == before
    else:
        assert reached and reached[-1] == ("llm_freeform", text)
