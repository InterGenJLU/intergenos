"""The dispatch gate stands before every dispatch the router and the panel make.

One gate (ConversationRouter._gate_the_dispatch) is called before the
registry at five sites: the staged run (_run_staged_action), the fixed
command (_run_fixed_command), the keyword route (_execute_tool_for_intent),
the model's own call on the tools route (_execute_the_models_call), and the
model's own call on the panel's stream (web_server _process_llm_stream, where
a regeneration's handed-back call is dispatched as the stream's own calls
are). At each one, a call for an object the conversation holds (here the
staged steam install, or the staged IPv6 offer) with no clear yes in the
turn is held: nothing reaches the registry and the person is asked once. A
call for an object the conversation does not hold goes on, and the staged
run goes on when the turn's clear yes accepted it.

A sixth caller of the registry, the panel's own button or typed command
(web_server _run_user_invoked_tool), stays outside the gate: it dispatches
only the call the person built in that act.
"""
from __future__ import annotations

import asyncio
import inspect
from unittest import mock

import pytest

from intergen import web_server
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import RouteResult, ToolCall
from intergen.router import HeldByTheDispatchGate
from intergen.tests.test_a_follow_up_that_asks_for_an_action_acts_on_it import _router, capture
from intergen.tests.test_a_name_in_the_non_object_set_still_names_an_object import _offer
from intergen.tests.test_no_tool_ack_without_a_tool_call import (
    _detached_router, _FakeLLM, _server_and_ctx)

STEAM = {"action": "install", "package": "steam"}
INSTALL_STEAM = ("manage_packages", STEAM)


def _staged_steam(locked=True):
    router = _router(locked=locked)
    calls = capture(router)
    _offer(router, "install")
    calls.clear()
    return router, calls


def _the_models_call(arguments=STEAM, name="manage_packages"):
    return ToolCall(name=name, arguments=dict(arguments), call_id="the-models-own-call",
                    source_of_request=Provenance.USER_DIRECT)


def _asks_once(held):
    text = held.value.result.text
    assert held.value.result.source == "explain_offer_ask_once", text
    assert "haven't run anything" in text and "yes or no" in text, text


def test_the_staged_run_is_held_without_the_turns_clear_yes():
    router, calls = _staged_steam()
    command = router._conv.pending_action_offer[0]
    with pytest.raises(HeldByTheDispatchGate) as held:
        router._run_staged_action(command, "manage_packages", dict(STEAM))
    _asks_once(held)
    assert calls == []
    assert router._conv.pending_action_offer is not None


def test_the_staged_run_goes_on_with_the_turns_clear_yes():
    router, calls = _staged_steam()
    command = router._conv.pending_action_offer[0]
    router._turn_accepted = ("action", command)
    router._run_staged_action(command, "manage_packages", dict(STEAM))
    assert calls == [INSTALL_STEAM]


def test_the_fixed_command_is_held_for_a_staged_ipv6_offer():
    router = _router(locked=True)
    calls = capture(router)
    router._stage_single_offer(ipv6="what is my ip address")
    with pytest.raises(HeldByTheDispatchGate) as held:
        router._run_fixed_command("dig -6 +short myip.opendns.com aaaa")
    _asks_once(held)
    assert calls == []


def _typed(router, text):
    """The turn's text as typed, set as the turn's opening sets it: the
    keyword route's typed check reads its operand against this text, and a
    call made outside a routed turn would read the staged offer's turn."""
    router._turn_typed_text = text
    return text


def test_the_keyword_route_is_held_for_the_staged_object_without_a_yes():
    router, calls = _staged_steam()
    with pytest.raises(HeldByTheDispatchGate) as held:
        router._execute_tool_for_intent("manage_packages", _typed(router, "install steam?"))
    _asks_once(held)
    assert calls == []


def test_the_keyword_route_goes_on_for_an_object_the_conversation_does_not_hold():
    router, calls = _staged_steam()
    router._execute_tool_for_intent("manage_packages", _typed(router, "install htop"))
    assert calls == [("manage_packages", {"action": "install", "package": "htop"})]


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
def test_the_models_own_call_is_held_on_the_tools_route(locked):
    router, calls = _staged_steam(locked)
    with pytest.raises(HeldByTheDispatchGate) as held:
        router._execute_the_models_call(_the_models_call())
    _asks_once(held)
    assert calls == []


def test_the_models_own_call_is_asked_once_on_the_turn_and_not_run():
    """The tools route on the native floor: the model, asked with its tools,
    calls the staged install; the turn's answer is the one question."""
    router, calls = _staged_steam(locked=False)
    router._llm.stream_with_tools.side_effect = lambda *a, **k: iter([_the_models_call()])
    result = router.route("sure, later", decide_only=False)
    assert calls == []
    assert result.source == "explain_offer_ask_once", result.text
    assert "steam" in result.text


class _Registry:
    def __init__(self):
        self.calls = []

    def execute(self, call, **_kwargs):
        self.calls.append((call.name, dict(call.arguments)))
        raise AssertionError("the registry was reached")

    def __getattr__(self, name):
        return mock.MagicMock(name=name)


def test_the_models_own_call_on_the_panels_stream_is_asked_once_and_not_run():
    llm = _FakeLLM([_the_models_call()])
    router = _detached_router(llm)
    server, ctx = _server_and_ctx(llm, router)
    registry = _Registry()
    server._tools = registry
    ctx.conversation.pending_action_offer = (
        "/usr/bin/pkm install --yes steam", "manage_packages",
        "how do I install steam?", dict(STEAM))
    asyncio.run(server._stream_llm_response(
        ctx, "turn1", "what is the weather like",
        RouteResult(text="", source="llm_tools", handled=False)))
    assert registry.calls == []
    said = "".join(m.get("token", "") for m in ctx.ws.of_type("stream_token"))
    assert "haven't run anything" in said and "steam" in said, ctx.ws.sent


def test_the_persons_own_button_stays_outside_the_gate():
    """By read: the panel's user-invoked tool builds its call from the
    person's own act and dispatches it with the origin CODE; the gate is
    not called there, and no object from the model, the router or the
    conversation reaches it."""
    source = inspect.getsource(web_server.WebServer._run_user_invoked_tool)
    assert "gate_the_models_call" not in source and "_gate_the_dispatch" not in source
    assert "CallOrigin.CODE" in source
