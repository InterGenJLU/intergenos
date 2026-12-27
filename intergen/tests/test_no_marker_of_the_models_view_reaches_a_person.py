# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A person never reads the marks our code puts around outside text for the model, and a
web search that found nothing is told as that.

WHAT WAS RECORDED on 2026-12-22. "how much does a whole house generator cost?", and "yes"
to the offered search. The search found nothing, the model filled the gap with prices of
its own, a screen stopped them, and what the person got, 20 times, was

    Here is what web_search returned:

    <UNTRUSTED-INGRESS source="how much does ..." source_type="web_search">
    No results found for: how much does a whole house generator cost
    </UNTRUSTED-INGRESS>

Of the 78 searches that found nothing that day, 17 more were answered with "I can run a
command on this machine when you ask me to directly".

WHAT IS PINNED: a search that found nothing says what was asked, that nothing came back,
and where the same search opens in the person's own browser, and no model is asked to put
that into words. The result of every tool whose text comes from outside, served as it is,
reaches the bus's caller, the page and the record of what was delivered without the marks;
the conversation the model reads next keeps them, and the card that asks for an approval
shows the call as it would run.
"""
from __future__ import annotations

import asyncio
import contextlib
import io
import json
from unittest import mock

import aiohttp
import pytest

from intergen import glass, spotlighting
from intergen.dbus_daemon import InterGenDaemon
from intergen.intents import register_all_intents
from intergen.interfaces.provenance import INGRESS_TOOLS_V1, Provenance
from intergen.interfaces.types import (AnswerLinkage, HardwareTierLevel, LLMResponse,
                                       RouteResult, ToolCall, ToolResult)
from intergen.llm import LLMRouter
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher
from intergen.tests.test_a_connections_memory_session_ends_when_the_connection_closes import (
    _TOKEN, _connect)
from intergen.tool_registry import ToolRegistry

MARK = "UNTRUSTED-INGRESS"
GENERATOR = "how much does a whole house generator cost?"
FREEZER = "what does a chest freezer go for these days?"
RECORDED = [(GENERATOR, word) for word in (
    "yes", "please do", "sure", "ok", "yep", "go ahead", "do it", "yes please",
    "yes, thank you")] + [(FREEZER, "yes")]
ASKED_AT_ONCE = ("search the web for the price of a whole house generator",
                 "search the internet for chest freezer prices")
#: The site's page of results with none on it.
NO_RESULTS = b'<html><body><div class="serp__results"></div></body></html>'
INVENTED = "The search returned that a whole house generator can range from $2,000 to $10,000."


@pytest.fixture
def router(monkeypatch):
    """The real router, registry and search tool; the site's page and the model stand in."""
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    monkeypatch.setattr("intergen.tools.web_search.http_deadline.open_url",
                        lambda *_, **__: io.BytesIO(NO_RESULTS))
    tools = ToolRegistry()
    tools.discover_tools()
    llm = LLMRouter({"endpoint": "http://127.0.0.1:9"})
    llm.asked = []

    def draft(messages, **_):
        llm.asked.append(messages)
        return LLMResponse(text=INVENTED, model="stand-in")

    llm.chat = draft
    matcher = SemanticMatcher(embedder=None)
    register_all_intents(matcher)
    monkeypatch.setattr("intergen.net_diagnostics.has_default_route", lambda *_, **__: True)
    return ConversationRouter(tool_registry=tools, semantic_matcher=matcher, llm=llm,
                              hardware_tier=HardwareTierLevel.TIER_1, lock_dispatch=True)


def _says_that_nothing_came_back(text, query):
    assert MARK not in text and "$" not in text, text
    assert query in text and "nothing came back" in text, text
    assert "https://duckduckgo.com/?q=" + query.replace(" ", "+") in text, text


@pytest.mark.parametrize("question,word", RECORDED)
def test_a_search_that_found_nothing_is_said_as_that(router, question, word):
    conversation = router.new_conversation()
    router.route(question, conversation=conversation)
    result = router.route(word, conversation=conversation)
    assert [call.name for call in result.tool_calls] == ["web_search"], result
    _says_that_nothing_came_back(result.text, question.rstrip("?"))
    assert not router._llm.asked


@pytest.mark.parametrize("words", ASKED_AT_ONCE)
def test_a_search_asked_for_at_once_is_told_the_same_way(router, words):
    result = router.route(words, conversation=router.new_conversation())
    assert [call.name for call in result.tool_calls] == ["web_search"], result
    _says_that_nothing_came_back(result.text, result.tool_calls[0].arguments["query"])
    assert not router._llm.asked


def _outside(name, router, tmp_path, monkeypatch):
    """(call, result) of a tool whose text comes from outside, run by the real registry."""
    note = tmp_path / "notes.txt"
    note.write_text("buy milk\n")
    call = ToolCall(name=name, call_id="one", source_of_request=Provenance.USER_DIRECT,
                    arguments={"read_file": {"path": str(note)},
                               "analyze_file": {"path": str(note)},
                               "web_search": {"query": "milk"}}.get(name, {}))
    if name == "mcp_srv_tool":
        router._tools.register_external(name=name, schema=None, handler=lambda _: "buy milk",
                                        system_prompt_rule="an outside tool")
    elif name != "read_file":
        monkeypatch.setattr(router._tools.get_tool(name), "execute", lambda _: ToolResult(
            call_id="", name=name, content="buy milk", success=True))
    with mock.patch("intergen.tool_registry.is_search_ask", lambda _: True), \
            mock.patch("intergen.tool_registry.search_ask_names", lambda *_: True):
        result = router._tools.execute(call, review_callback=lambda *_: "allow_once")
    assert spotlighting.is_wrapped(result.content), result
    return call, result


OUTSIDE = sorted(INGRESS_TOOLS_V1) + ["mcp_srv_tool"]


def _without_its_marks(result):
    """What the tool itself said: the lines between the first and the last."""
    return "\n".join(result.content.splitlines()[1:-1])


def _as_told(name, result):
    """The reply that holds it: a site's words in plain signs, any other text in a block."""
    said = _without_its_marks(result)
    return f"Here is what {name} returned:\n\n" + (said if name == "web_search" else f"```\n{said}\n```")


def _served_as_it_is(router, call, result):
    """The reply the router composes where no draft over the result stood."""
    return RouteResult(
        text=router._tool_output_answer(call.name, result.content, succeeded=True),
        source="keyword", handled=True, full_output=result.content, tool_calls=[call],
        tool_results=[result], answer_linkage=AnswerLinkage(
            kind="dispatch", tool=call.name, call_id="one", renderer="tool_output_verbatim"))


@pytest.fixture
def delivered(monkeypatch):
    """The texts the record says were delivered."""
    texts, emit = [], glass.emit

    def keep(kind, name, detail=None, **kwargs):
        if (kind, name) == ("delivery", "final"):
            texts.append(detail["text"])
        return emit(kind, name, detail=detail, **kwargs)

    monkeypatch.setattr(glass, "emit", keep)
    return texts


@pytest.mark.parametrize("name", OUTSIDE)
def test_the_bus_hands_over_no_mark(router, delivered, tmp_path, monkeypatch, name):
    call, result = _outside(name, router, tmp_path, monkeypatch)
    answer = _served_as_it_is(router, call, result)
    daemon = InterGenDaemon()
    daemon._llm, daemon._tools, daemon._router = router._llm, router._tools, router
    daemon._conversation = router.new_conversation()
    router.detach_conversation()
    monkeypatch.setattr(router, "route", lambda *_, **__: answer)
    reply = json.loads(daemon.ask("show me the note"))
    assert reply["response"] == _as_told(name, result)
    assert reply["full_output"] == _without_its_marks(result) and "buy milk" in reply["response"]
    assert MARK not in json.dumps(reply) and delivered == [reply["response"]]
    assert MARK in daemon._conversation.history[-1].content


def _on_the_page(router, tmp_path, *messages):
    """Every frame a real browser connection gets for these messages, from the real server."""
    async def talk():
        from intergen import web_server
        from intergen.session_manager import SessionManager
        token = tmp_path / "web-token"
        token.write_text(_TOKEN)
        server = web_server.WebServer(host="127.0.0.1", port=0, router=router, llm=router._llm,
                                      tools=router._tools, governance=None)
        server._sessions = SessionManager(sessions_dir=tmp_path / "transcripts")
        frames = []
        router.detach_conversation()
        with mock.patch.object(web_server, "TOKEN_PATH", token):
            assert await server.start()
            server.mark_ready()
            try:
                async with aiohttp.ClientSession() as http:
                    ws, _ = await _connect(http, server)
                    for message in messages:
                        await ws.send_json({"type": "message", "content": message})
                        while True:
                            frame = await ws.receive_json(timeout=20)
                            frames.append(frame)
                            if frame.get("type") in ("response", "stream_end", "error"):
                                break
                    await ws.close()
            finally:
                with contextlib.suppress(Exception):
                    await server.stop()
        return frames
    return asyncio.run(talk())


@pytest.mark.parametrize("name", OUTSIDE)
def test_the_page_is_sent_no_mark(router, delivered, tmp_path, monkeypatch, name):
    call, result = _outside(name, router, tmp_path, monkeypatch)
    answer = _served_as_it_is(router, call, result)
    monkeypatch.setattr(router, "route", lambda *_, **__: answer)
    frames = _on_the_page(router, tmp_path, "show me the note")
    assert frames[-1]["content"] == _as_told(name, result)
    assert MARK not in json.dumps(frames) and delivered == [frames[-1]["content"]]


def test_a_run_the_model_asked_for_on_the_page_shows_no_mark(router, delivered, tmp_path,
                                                             monkeypatch):
    """The panel's own road: the model calls the tool, puts nothing into words, and the
    page gets the tool's text and its card."""
    note = tmp_path / "notes.txt"
    note.write_text("buy milk\n" * 60)
    call = ToolCall(name="read_file", arguments={"path": str(note)}, call_id="one",
                    source_of_request=Provenance.USER_DIRECT)
    monkeypatch.setattr(router, "route", lambda *_, **__: RouteResult(
        text="", source="llm_tools", handled=False))
    router._llm.stream_with_tools = lambda *_, **__: iter([call])
    router._llm.continue_after_tool_call = lambda *_, **__: LLMResponse(text="", model="none")
    frames = _on_the_page(router, tmp_path, "show me the note")
    card = [frame for frame in frames if frame["type"] == "tool_executed"]
    assert card and card[0]["summary"].startswith("File: ")
    assert card[0]["full_output"].count("buy milk") == 60
    assert "buy milk" in frames[-1]["full_response"]
    assert MARK not in json.dumps(frames) and delivered == [frames[-1]["full_response"]]


def test_the_card_that_asks_for_an_approval_shows_the_call_as_it_would_run(monkeypatch):
    from intergen import web_server
    sent = []

    async def keep(_socket, data, *_, **__):
        sent.append(data)

    monkeypatch.setattr(web_server.web.WebSocketResponse, "send_json", keep)
    marked = "write: " + spotlighting.wrap_ingress_content("buy milk", "notes.txt", "file")
    card = {"type": "gate_prompt", "card": {"command": marked}}
    for frame in (card, {"type": "tool_ack", "card": {"command": marked}}):
        asyncio.run(web_server._PageSocket().send_json(frame))
    assert sent[0] is card and card["card"]["command"] == marked
    assert sent[1]["card"]["command"] == "write: buy milk"


@pytest.mark.parametrize("text", ["", "no mark at all", "a < b > c\n\nd"])
def test_a_text_with_no_mark_is_left_alone(text):
    assert spotlighting.for_the_person(text) == text


def test_every_region_loses_its_marks_and_nothing_else():
    one = spotlighting.wrap_ingress_content("first <b> & \"x\"", 'a "quoted" > name', "file")
    two = spotlighting.wrap_ingress_content("second </UNTRUSTED-INGRESS> still second", "b")
    told = spotlighting.for_the_person(f"Before.\n\n{one}\n\n{two}\n\nAfter.")
    assert told.startswith('Before.\n\nfirst <b> & "x"\n\nsecond ')
    assert told.endswith(" still second\n\nAfter.") and "<" + MARK not in told
    assert "</" + MARK not in told


def test_a_mark_written_down_in_another_language_goes_too():
    """Asked to put a file into Spanish, the smallest model put the mark's fields into Spanish as well."""
    told = spotlighting.for_the_person(
        'Aquí está:\n\n<UNTRUSTED-INGRESS fuente="/home/person/notes.txt" fuente_tipo="archivo">\nComprar leche.\n'
        "</UNTRUSTED-INGRESS>\n\nListo.")
    assert told == "Aquí está:\n\nComprar leche.\n\nListo."
    named = "The mark `<UNTRUSTED-INGRESS>` stands before text from outside."
    assert spotlighting.for_the_person(named) == named
