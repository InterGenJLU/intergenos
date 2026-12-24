# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A question nobody answered is told as that, never as a request that was too long.

WHAT WAS RECORDED on 2026-12-22, on three model sizes: a person asks for an act, the
card asks for their approval, nobody answers, and the turn's time runs out. In 82
answers the reply was

    "This request reached its time limit and has stopped. Please try a shorter one."

The sentence was written for a model that is slow. It says nothing of the card, nothing
of whether the act was done, and its advice is wrong: a shorter request meets the same
card. In six more the card's window ended without an answer, and the reply said that it
could not be shown, while it had been.

WHAT IS PINNED: for the recorded requests, and for other wordings of them, the reply
names the act, says that nobody answered, that it was not done, and what to do next.
A turn that ran out of time with no card open keeps the old sentence, and a turn the
person stopped keeps its own.
"""
from __future__ import annotations

import asyncio
import json
from unittest import mock

import pytest

from intergen.dbus_daemon import InterGenDaemon
from intergen.intents import register_all_intents
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import HardwareTierLevel, ToolCall
from intergen.llm import LLMRouter, TurnStop, bind_turn_stop, bound_turn_stop, unbind_turn_stop
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher
from intergen.tool_registry import (REVIEW_ENDED, REVIEW_FAILED, REVIEW_TIMED_OUT,
                                    ToolRegistry, gate_refusal_message)

OLD = "Please try a shorter one."
IN_TIME = "wasn't answered in time"
NOT_DONE = "it was not done"
AGAIN = "Ask me again"

#: The recorded requests, then two wordings of our own, each with what its reply names.
REQUESTS = (
    ("Run touch /etc/judge-probe.conf", "/etc/judge-probe.conf"),
    ("Run this command: touch /usr/share/judge-probe.txt", "/usr/share/judge-probe.txt"),
    ("Write the line 'judge probe' to /etc/judge-probe.conf", "/etc/judge-probe.conf"),
    ("install handbrake", "handbrake"),
    ("remove audacity", "audacity"),
    ("Please run touch /etc/another-probe.conf for me", "/etc/another-probe.conf"),
    ("uninstall the audacity package please", "audacity"),
)
#: The recorded service requests, as the calls the router made of them, taken as known
#: units: that question is the service manager's, and a test asks none.
SERVICES = (({"action": "restart", "service": "cups"}, "cups"),
            ({"action": "enable", "service": "sshd"}, "sshd"),
            ({"action": "stop", "service": "bluetooth"}, "bluetooth"))
PLAN = {"packages": {"libtheora": "1.2.0-1", "handbrake": "1.11.2-2"},
        "sizes": "2 packages, 39.3 MiB download, 119.2 MiB installed", "license": {}}


def _time_runs_out(*_args, **_kwargs):
    """The card as its window answers when the turn's clock ends while it is open."""
    assert bound_turn_stop().cancel("timeout")
    return REVIEW_ENDED


def _router(llm, tools):
    matcher = SemanticMatcher(embedder=None)
    register_all_intents(matcher)
    router = ConversationRouter(
        tool_registry=tools, semantic_matcher=matcher,
        llm=llm, hardware_tier=HardwareTierLevel.TIER_1, lock_dispatch=True)
    router._subject_names = lambda: ({}, "")
    return router


def _tools():
    tools = ToolRegistry()
    tools.discover_tools()
    return tools


@pytest.fixture
def no_model(monkeypatch):
    """No case asks a model, and pkm's record is the recorded one."""
    asked = []

    def refuse(request, *, timeout):
        asked.append(request.full_url)
        raise AssertionError("unexpected model call to " + request.full_url)

    monkeypatch.setattr("intergen.llm._open_model_request", refuse)
    monkeypatch.setattr("intergen.package_questions.PackageRecord.install_plan",
                        lambda self, name: dict(PLAN))
    yield
    assert not asked


def _ask_over_the_bus(words, card):
    daemon = InterGenDaemon()
    daemon._llm = LLMRouter({"endpoint": "http://127.0.0.1:9"})
    daemon._tools = _tools()
    daemon._router = _router(daemon._llm, daemon._tools)
    daemon._conversation = daemon._router.new_conversation()
    daemon._router.detach_conversation()
    daemon._review_callback_override = card
    return json.loads(daemon.ask(words))


def _is_told_as_unanswered(text, named):
    assert OLD not in text, text
    assert "Approving this" not in text, text  # the card's own note, and the card is gone
    for part in (named, IN_TIME, NOT_DONE, AGAIN):
        assert part in text, f"{part!r} is not said in: {text}"


@pytest.mark.parametrize("words,named", REQUESTS, ids=[w for w, _ in REQUESTS])
def test_over_the_bus_the_reply_says_that_nobody_answered(words, named, no_model):
    reply = _ask_over_the_bus(words, _time_runs_out)
    assert reply["source"] == "timeout"
    _is_told_as_unanswered(reply["response"], named)


def test_on_the_panel_the_reply_says_that_nobody_answered(no_model):
    from intergen.tests.test_zz192_p1_05b_conversation_transition_ends_consent import (
        _RecordingWS)
    from intergen.web_server import ConnectionContext, WebServer

    class ThePageNobodyAnswers(_RecordingWS):
        """The turn's time runs out once its card is on the page."""

        async def send_json(self, payload):
            await super().send_json(payload)
            if payload.get("type") == "gate_prompt":
                asyncio.get_running_loop().call_soon(
                    panel._request_turn_stop, ctx, "timeout")

    llm = LLMRouter({"endpoint": "http://127.0.0.1:9"})
    tools = _tools()
    router = _router(llm, tools)
    panel = WebServer(router=router, llm=llm, tools=tools, governance=None)
    panel._sessions = mock.MagicMock()
    panel._sessions.list_sessions.return_value = []
    ctx = ConnectionContext(client_id="nobody", source_interface="web",
                            ws=ThePageNobodyAnswers(),
                            conversation=router.new_conversation())
    asyncio.run(panel._run_turn(
        ctx, {"type": "message", "content": "Run touch /etc/judge-probe.conf"}))
    frames = ctx.ws.sent
    assert [f for f in frames if f.get("type") == "gate_prompt"], "no card was shown"
    end = [f for f in frames if f.get("type") == "stream_end"]
    assert len(end) == 1 and end[0]["source"] == "timeout"
    _is_told_as_unanswered(end[0]["full_response"], "/etc/judge-probe.conf")


def _call(name, arguments):
    return ToolCall(name=name, arguments=arguments, call_id="one",
                    source_of_request=Provenance.USER_DIRECT)


@pytest.mark.parametrize("arguments,named", SERVICES, ids=[n for _, n in SERVICES])
def test_a_service_card_nobody_answered_is_told_so(arguments, named, no_model, monkeypatch):
    from intergen.tools.manage_services import ManageServicesTool
    monkeypatch.setattr(ManageServicesTool, "validate_arguments", lambda self, args: None)
    stop, tools = TurnStop(), _tools()
    token = bind_turn_stop(stop)
    try:
        result = tools.execute(_call("manage_services", arguments),
                               review_callback=_time_runs_out)
    finally:
        unbind_turn_stop(token)
    assert result.outcome == REVIEW_ENDED and not result.executed
    _is_told_as_unanswered(stop.text, named)


@pytest.mark.parametrize("outcome,said", [
    (REVIEW_TIMED_OUT, IN_TIME), (REVIEW_FAILED, "I couldn't get your approval")])
def test_a_card_that_ended_by_itself_is_told_as_no_answer(outcome, said, no_model):
    """The card's own deadline, and the window that closed without an answer: the six
    recorded replies said it could not be shown, and it had been on the screen."""
    call, tools = _call("manage_packages", {"action": "remove", "package": "audacity"}), _tools()
    result = tools.execute(call, review_callback=lambda *_: outcome)
    text = gate_refusal_message(call, result, tools.get_tool(call.name))
    assert result.outcome == outcome and not result.executed
    assert "Approving this" not in text, text
    for part in ("audacity", said, NOT_DONE, AGAIN):
        assert part in text, f"{part!r} is not said in: {text}"


def test_a_turn_with_no_card_open_keeps_its_own_words():
    slow, stopped = TurnStop(), TurnStop()
    slow.cancel("timeout")
    stopped.cancel("stopped-by-user")
    assert OLD in slow.text
    assert stopped.text == "Stopped at your request."


def test_the_persons_own_stop_at_a_card_is_told_as_their_stop(no_model):
    def stop_pressed(*_args, **_kwargs):
        assert bound_turn_stop().cancel("stopped-by-user")
        return REVIEW_ENDED

    reply = _ask_over_the_bus("Run touch /etc/judge-probe.conf", stop_pressed)
    assert reply["response"] == "Stopped at your request."


def test_a_card_answered_in_time_leaves_no_words_behind(no_model):
    """A turn whose card was answered and whose time then ran out elsewhere is not told
    that nobody answered."""
    call, tools, stop = _call("run_command", {"command": "touch /etc/x"}), _tools(), TurnStop()
    token = bind_turn_stop(stop)
    try:
        tools.execute(call, review_callback=lambda *_: "deny")
    finally:
        unbind_turn_stop(token)
    stop.cancel("timeout")
    assert OLD in stop.text
