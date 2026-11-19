"""A model-built package call that names no package takes the one the person named.

The model built manage_packages calls with an action and no package ("install"
for a request naming the package to install), the tool's validation refused
them, and the refusal was the answer: "Change the installed packages. That
isn't something the tool can do as asked, so nothing ran." — a capability
denial for an act the tool does. The call now takes the object the keyword
route reads from the person's words for the same action, so the person gets
that action's card; with no object to take, the turn asks the one question
that names what is missing, and runs nothing. Both model dispatch paths are
held: the router's own model stage and the panel's stream.

The registry checks each call with its tool's own validation, as the registry
does, then records it and runs none: no card is raised and no package changes.
"""

from __future__ import annotations

import asyncio
from unittest import mock

import pytest

from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import (Message, MessageRole, RouteResult,
                                       ToolCall, ToolResult)
from intergen.intents import register_all_intents
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher
from intergen.tool_registry import VALIDATION_REFUSED, ToolRegistry
from intergen.web_server import ConnectionContext, WebServer

REFUSAL = "That isn't something the tool can do as asked"


class _Model:
    """Streams the one call the model built; the synthesis hops say nothing
    a test reads."""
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
def stage():
    matcher = SemanticMatcher(embedder=None)
    register_all_intents(matcher)
    registry = ToolRegistry()
    registry.discover_tools()
    router = ConversationRouter(tool_registry=registry,
                                semantic_matcher=matcher, llm=None,
                                lock_dispatch=True)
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


def _call(arguments):
    return ToolCall(name="manage_packages", arguments=dict(arguments),
                    call_id="c1", source_of_request=Provenance.USER_DIRECT)


def _router_stage(stage_, text, arguments):
    router, _registry, calls = stage_
    router._lock_dispatch = False
    router._llm = _Model(_call(arguments))
    # route() sets the turn's text as typed at the turn's start, and the floor
    # at the model's dispatch reads the person's ask from it; the stage is
    # entered here directly, so the text is set as route() sets it.
    router._turn_typed_text = text
    return router._try_llm_tools(text), calls


def _panel_stream(stage_, text, arguments):
    router, registry, calls = stage_
    model = _Model(_call(arguments))
    router._llm = model
    server = WebServer(router=router, llm=model, tools=registry,
                       governance=None)
    ctx = ConnectionContext(client_id="c1", source_interface="web", ws=_WS(),
                            conversation=router.new_conversation())
    asyncio.run(server._stream_llm_response(
        ctx, "t1", text, RouteResult(text="", source="llm_tools",
                                     handled=False)))
    said = "".join(m.get("token", "") for m in ctx.ws.sent
                   if m.get("type") == "stream_token")
    return said, calls


GROUNDED = [
    ("Would you install tmux for me?", {"action": "install"},
     {"action": "install", "package": "tmux"}),
    ("Could you uninstall htop from here?", {"action": "remove"},
     {"action": "remove", "package": "htop"}),
    ("I need you to install the vlc package", {"action": "install"},
     {"action": "install", "package": "vlc"}),
    ("Search for a music player", {"action": "search"},
     {"action": "search", "query": "music player"}),
    # A command the person quoted gives its name without the quote marks.
    ("Please run `pkm install tmux` for me", {"action": "install"},
     {"action": "install", "package": "tmux"}),
]
ASKED = [
    ("My packages are a mess, sort them out", {"action": "install"}, "install"),
    ("Could you uninstall htop from here?", {"action": "install"}, "install"),
    ("Tell me about the thing I set up yesterday", {"action": "info"},
     "look up"),
]


@pytest.mark.parametrize("text, built, grounded", GROUNDED)
def test_the_router_stage_takes_the_package_the_person_named(
        stage, text, built, grounded):
    result, calls = _router_stage(stage, text, built)
    assert calls == [("manage_packages", grounded)]
    assert REFUSAL not in (result.text or "")


@pytest.mark.parametrize("text, built, grounded", GROUNDED)
def test_the_panel_stream_takes_the_package_the_person_named(
        stage, text, built, grounded):
    said, calls = _panel_stream(stage, text, built)
    assert calls == [("manage_packages", grounded)]
    assert REFUSAL not in said


@pytest.mark.parametrize("text, built, verb", ASKED)
def test_the_router_stage_asks_for_what_is_missing(stage, text, built, verb):
    result, calls = _router_stage(stage, text, built)
    assert calls == []
    assert result.handled and result.text.startswith(
        f"Which package would you like me to {verb}?"), result.text
    assert REFUSAL not in result.text


@pytest.mark.parametrize("text, built, verb", ASKED)
def test_the_panel_stream_asks_for_what_is_missing(stage, text, built, verb):
    said, calls = _panel_stream(stage, text, built)
    assert calls == []
    assert said.startswith(f"Which package would you like me to {verb}?"), said
    assert REFUSAL not in said


def test_a_call_that_names_its_package_is_left_as_it_is(stage):
    router, _registry, _calls = stage
    call = _call({"action": "install", "package": "obs-studio"})
    assert router.ground_package_call(call, "install tmux") is call


def test_a_call_to_another_tool_is_left_as_it_is(stage):
    router, _registry, _calls = stage
    call = ToolCall(name="run_command", arguments={}, call_id="c2",
                    source_of_request=Provenance.USER_DIRECT)
    assert router.ground_package_call(call, "install tmux") is call


def test_the_grounding_reads_the_keyword_routes_own_extraction(stage):
    router, _registry, _calls = stage
    with mock.patch.object(ConversationRouter, "_extract_arguments",
                           autospec=True,
                           return_value={"action": "install",
                                         "package": "nano"}) as extract:
        grounded = router.ground_package_call(_call({"action": "install"}),
                                              "whatever the person said")
    extract.assert_called_once_with(router, "manage_packages",
                                    "whatever the person said")
    assert grounded.arguments == {"action": "install", "package": "nano"}
    assert grounded.source_of_request is Provenance.USER_DIRECT


def _panel_delivered(stage_, text, arguments):
    """The panel's delivered answer for the turn (the stream_end frame's text,
    after every delivery screen), with the calls the registry recorded."""
    router, registry, calls = stage_
    model = _Model(_call(arguments))
    router._llm = model
    server = WebServer(router=router, llm=model, tools=registry,
                       governance=None)
    ctx = ConnectionContext(client_id="c1", source_interface="web", ws=_WS(),
                            conversation=router.new_conversation())
    asyncio.run(server._stream_llm_response(
        ctx, "t1", text, RouteResult(text="", source="llm_tools",
                                     handled=False)))
    ends = [m for m in ctx.ws.sent if m.get("type") == "stream_end"]
    assert len(ends) == 1, [m.get("type") for m in ctx.ws.sent]
    return ends[0]["full_response"], calls


@pytest.mark.parametrize("text, built, verb", ASKED)
def test_the_panel_delivers_the_question_the_router_asks(stage, text, built, verb):
    """The question is the router's own, in code-owned words, and the panel
    delivers it as the route does: alone, read by no screen. The panel's offer
    screen read "Which package would you like me to install?" as an offer the
    model made, and served its regeneration in its place."""
    delivered, calls = _panel_delivered(stage, text, built)
    assert calls == []
    assert delivered.startswith(f"Which package would you like me to {verb}?"), delivered
    assert REFUSAL not in delivered
