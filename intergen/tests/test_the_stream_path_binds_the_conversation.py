# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The panel's stream grounds a package call inside the connection's conversation.

THE DEFECT. The daemon serves every frontend from one router and detaches the
router's own conversation, so a router call that reads or writes conversation
state refuses (ConversationUnbound) unless the turn has bound the conversation
it belongs to. The panel makes every router call after route() through
WebServer._bound, except one: when the model built a package call without its
package, the stream grounded it (ConversationRouter.ground_package_call) by
calling the router directly, on the event loop's thread, where no binding is
held. The grounding reads the person's words with the keyword route's own
extraction, and that extraction writes a turn note, which is kept on the
conversation being served. On the detached router the write refused, the
exception left the turn, and the person was told "Something went wrong on my
end with that one. Could you try again?" in place of the question that names
what is missing, or the card of the package they named.

THE RULE. The grounding is one more router call after route(), and it is made
inside the connection's binding, as every other one is. The cells drive the
stream on a DETACHED router, as the daemon runs it, and the harness binds
nothing for itself: the stream's own code binds, or nothing does. The guard is
never relaxed: after the turn the router is still detached, and a read that
names no conversation still refuses.
"""

from __future__ import annotations

import asyncio
from unittest import mock

import pytest

from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import (Message, MessageRole, RouteResult,
                                       ToolCall, ToolResult)
from intergen.intents import register_all_intents
from intergen.router import ConversationRouter, ConversationUnbound
from intergen.semantic import SemanticMatcher
from intergen.tool_registry import VALIDATION_REFUSED, ToolRegistry
from intergen.web_server import ConnectionContext, WebServer

FAILED = "Something went wrong on my end"


class _Model:
    """Streams the one call the model built; the synthesis hops say nothing
    a cell reads."""
    _endpoint = "http://127.0.0.1:8080/v1/chat/completions"
    _SYNTHESIS_RULES = ""

    def __init__(self, call):
        self.call = call
        self._last_semantic_flags = []

    def build_system_messages(self, query_type="general", with_tools=True):
        return [Message(role=MessageRole.SYSTEM, content="system prompt")]

    def stream_with_tools(self, messages, tools=None, image_data=None,
                          max_tokens=None):
        yield self.call

    def chat(self, messages, max_tokens=None, **_kwargs):
        return type("Reply", (), {"text": "(model text)"})()

    def continue_after_tool_call(self, messages, tool_call, tool_result,
                                 **_kwargs):
        return type("Reply", (), {"text": "(model synthesis)"})()


class _WS:
    def __init__(self):
        self.sent: list[dict] = []

    async def send_json(self, payload):
        self.sent.append(payload)


@pytest.fixture(autouse=True)
def _no_wiki_index(monkeypatch):
    """The router builds its wiki index at construction; it is not asked here."""
    monkeypatch.setattr("intergen.wiki_retrieval.WikiRetrieval",
                        lambda *_args, **_kwargs: None)


@pytest.fixture()
def detached():
    """The router as the daemon serves it: built whole, then detached. The
    registry checks each call with its tool's own validation, records it and
    runs none."""
    matcher = SemanticMatcher(embedder=None)
    register_all_intents(matcher)
    registry = ToolRegistry()
    registry.discover_tools()
    router = ConversationRouter(tool_registry=registry,
                                semantic_matcher=matcher, llm=None,
                                lock_dispatch=True)
    router.detach_conversation()
    calls: list = []

    def record(call, **_kwargs):
        error = registry.get_tool(call.name).validate_arguments(call.arguments)
        if error:
            return ToolResult(call_id=call.call_id, name=call.name,
                              content=f"{VALIDATION_REFUSED}{error}",
                              success=False, executed=False,
                              outcome="invalid_arguments")
        calls.append((call.name, dict(call.arguments)))
        return ToolResult(call_id=call.call_id, name=call.name,
                          content="not run: the test records the call",
                          success=False, executed=False)
    registry.execute = mock.Mock(side_effect=record)
    return router, registry, calls


def _stream(stage, text, arguments):
    """One turn of the panel's stream on the detached router. Nothing here
    binds a conversation: the turn is handed to the stream as the panel hands
    it, after route()."""
    router, registry, calls = stage
    model = _Model(ToolCall(name="manage_packages", arguments=dict(arguments),
                            call_id="c1",
                            source_of_request=Provenance.USER_DIRECT))
    router._llm = model
    server = WebServer(router=router, llm=model, tools=registry,
                       governance=None)
    ctx = ConnectionContext(client_id="c1", source_interface="web", ws=_WS(),
                            conversation=router.new_conversation())
    assert router._conversation_or_none() is None, (
        "the harness must hold no conversation for the stream")
    asyncio.run(server._stream_llm_response(
        ctx, "t1", text, RouteResult(text="", source="llm_tools",
                                     handled=False)))
    said = "".join(m.get("token", "") for m in ctx.ws.sent
                   if m.get("type") == "stream_token")
    return said, calls, ctx


def test_an_install_without_its_package_asks_which_one(detached):
    router = detached[0]
    said, calls, ctx = _stream(detached,
                               "My packages are a mess, sort them out",
                               {"action": "install"})
    assert said.startswith("Which package would you like me to install?"), said
    assert calls == []
    assert not any(FAILED in str(m) for m in ctx.ws.sent), ctx.ws.sent
    # The stream bound the turn; it did not hand the router a conversation.
    assert router._conversation_or_none() is None
    with pytest.raises(ConversationUnbound):
        router._conv


@pytest.mark.parametrize("text, built, grounded", [
    ("Would you install tmux for me?", {"action": "install"},
     {"action": "install", "package": "tmux"}),
    ("Could you uninstall htop from here?", {"action": "remove"},
     {"action": "remove", "package": "htop"}),
])
def test_a_package_call_without_its_package_takes_the_one_named(
        detached, text, built, grounded):
    said, calls, ctx = _stream(detached, text, built)
    assert calls == [("manage_packages", grounded)]
    assert not any(FAILED in str(m) for m in ctx.ws.sent), ctx.ws.sent
