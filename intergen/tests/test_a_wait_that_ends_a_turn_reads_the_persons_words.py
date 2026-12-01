# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A wait that ends a person's turn is answered in the person's words.

The defect, read at ef2357e94: since lower waits were bounded (8ad2c4d89), a
model request still waiting when the turn's time limit passes ends the turn
with the wait's own text, and that text was the reply: "Model request did not
finish within this turn's time limit, so this turn stopped waiting. Any late
result will be discarded." The web panel's plain sentence for a turn that ran
out of time (web_server.py, route_timeout) was reached only when no wait was
in flight. A person who pressed stop during a wait read the same kind of text
("Model request did not finish before this turn was stopped") in place of the
stop's own words.

THE TEST THAT FINDS THE CLASS: a model of the test's own answers only after
the limit, reached through the real model client and the real lower wait, on
every surface that delivers such an ending: the web panel's route (an error
frame, route_timeout), its stream (the reply), a stopped turn whose ending was
recorded first, and the desktop bus. A turn that ran out of time reads exactly
the plain sentence, a turn the person stopped reads the stop's own words, and
the wait's own text goes to the log.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from intergen import turn_wait, turn_work, web_server
from intergen.dbus_daemon import InterGenDaemon
from intergen.interfaces.types import (
    HardwareTierLevel, Message, MessageRole, RouteResult)
from intergen.llm import LLMRouter, TurnStop, bind_turn_stop, unbind_turn_stop
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher
from intergen.session_manager import SessionManager
from intergen.tests import ws_harness
from intergen.tests.test_glass_model_request import _sse
from intergen.tests.test_llama_launch import _free_port
from intergen.tool_registry import ToolRegistry
from intergen.web_server import ConnectionContext, WebServer

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

TOKEN = "7e" * 32
# The sentence the web panel says when a turn runs out of time (R001.4's).
PLAIN = ("That one is taking me longer to work out than it should. "
         "I've stopped rather than leave you waiting with nothing — "
         "please try asking again.")
# The model answers well after every limit below; each leg waits for its
# abandoned request to finish, so the shared cap of waits starts empty.
LATE_S = 2.0
ASK = "what is the weather like on the moon"


def _stop_words(reason: str) -> str:
    """The stop's own words for `reason`, as the turn's stop states them."""
    stop = TurnStop()
    stop.cancel(reason)
    return stop.text


class _LateModel:
    """A loopback model server that answers every request after LATE_S."""

    def __init__(self) -> None:
        self.requests = 0
        model = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                self.rfile.read(int(self.headers["Content-Length"]))
                model.requests += 1
                time.sleep(LATE_S)
                out = _sse("too late to be read")
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Content-Length", str(len(out)))
                    self.end_headers()
                    self.wfile.write(out)
                except OSError:
                    pass  # the client closed its abandoned request

            def log_message(self, *_a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = (f"http://127.0.0.1:{self.server.server_address[1]}"
                    "/v1/chat/completions")
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def model():
    late = _LateModel()
    try:
        yield late
    finally:
        # Every abandoned request finishes before the next leg starts.
        end = time.monotonic() + LATE_S + 8
        while turn_wait.worker_counts()["active"] and time.monotonic() < end:
            time.sleep(0.05)
        late.close()
        assert turn_wait.worker_counts()["active"] == 0, turn_wait.worker_counts()


def _llm(model: _LateModel, budget_s: float = 300.0) -> LLMRouter:
    llm = LLMRouter(config=None)
    llm._endpoint = model.url
    llm._turn_budget_seconds = budget_s
    return llm


class _AskingRoute:
    """route() asks the model through the real client, as a turn routed to
    the model does; nothing else of a router is needed by these turns."""

    def __init__(self, llm: LLMRouter) -> None:
        self._llm = llm

    def route(self, user_msg, decide_only=True, conversation=None,
              review_callback=None, **_kwargs):
        reply = self._llm.chat([Message(role=MessageRole.USER, content=user_msg)])
        return RouteResult(text=reply.text, source="keyword", handled=True)

    def last_route_confidence(self):
        return None

    def _append_history(self, *_a, **_k):
        return None


class _StreamedRoute:
    """route() hands the turn to the stream; the rest is the real router's."""

    def __init__(self, router: ConversationRouter) -> None:
        self._router = router

    def route(self, user_msg, decide_only=True, conversation=None,
              review_callback=None, **_kwargs):
        return RouteResult(text="", source="llm_freeform", handled=False)

    def __getattr__(self, name):
        return getattr(self._router, name)


def _web_turn(tmp_path: Path, route, llm: LLMRouter, *, stop_after_s=None,
              deadline_s: float | None = None):
    """One turn through the real web server over a real socket; when
    `stop_after_s` is given the person presses stop that long after sending."""
    token_path = tmp_path / "web-token"
    token_path.write_text(TOKEN + "\n", encoding="utf-8")
    port = _free_port()
    server = WebServer(host="127.0.0.1", port=port, router=route, llm=llm,
                       tools=None, governance=None)
    server._sessions = SessionManager(sessions_dir=tmp_path / "transcripts")
    server.mark_ready()

    async def one_turn():
        if not await server.start():
            raise AssertionError(server.bind_error)
        try:
            async with ws_harness.WSConversation(
                    host="127.0.0.1", port=port, token=TOKEN) as conversation:
                async def press_stop():
                    await asyncio.sleep(stop_after_s)
                    await conversation._ws.send_json({"type": "stop"})
                pressing = (asyncio.ensure_future(press_stop())
                            if stop_after_s is not None else None)
                try:
                    return await conversation.turn(ASK, deadline_s=30)
                finally:
                    if pressing is not None:
                        await pressing
        finally:
            await server.stop()

    with contextlib.ExitStack() as patches:
        patches.enter_context(mock.patch.object(web_server, "TOKEN_PATH", token_path))
        if deadline_s is not None:
            patches.enter_context(mock.patch.object(
                web_server, "SERVER_ROUTE_DEADLINE_S", deadline_s))
        return asyncio.run(one_turn())


def _frames(turn, kind: str) -> list[dict]:
    return [m for m in turn.messages if m.get("type") == kind]


def _logged(caplog, operation: str) -> list[str]:
    return [r.getMessage() for r in caplog.records
            if r.levelno >= logging.INFO and operation in r.getMessage()]


# ── the web panel's route ──────────────────────────────────────────────────
def test_a_route_that_runs_out_of_time_reads_the_plain_sentence(
        tmp_path, model, caplog):
    caplog.set_level(logging.INFO)
    turn = _web_turn(tmp_path, _AskingRoute(_llm(model)), _llm(model),
                     deadline_s=0.5)
    errors = _frames(turn, "error")
    assert [e.get("code") for e in errors] == ["route_timeout"], turn.messages
    assert errors[0]["message"] == PLAIN, errors[0]
    assert model.requests == 1, model.requests
    # The wait's own account of what ended goes to the log, not to the person.
    assert _logged(caplog, "Model request"), [r.getMessage() for r in caplog.records]


def test_a_route_the_person_stops_reads_the_stops_own_words(
        tmp_path, model, caplog):
    caplog.set_level(logging.INFO)
    turn = _web_turn(tmp_path, _AskingRoute(_llm(model)), _llm(model),
                     stop_after_s=0.5)
    ends = _frames(turn, "stream_end")
    assert not _frames(turn, "error"), turn.messages
    assert ends and ends[0]["full_response"] == _stop_words("stopped-by-user"), ends
    assert _logged(caplog, "Model request"), [r.getMessage() for r in caplog.records]


# ── the web panel's stream ─────────────────────────────────────────────────
def test_a_stream_that_runs_out_of_time_reads_the_plain_sentence(tmp_path, model):
    llm = _llm(model, budget_s=0.5)
    router = ConversationRouter(
        tool_registry=ToolRegistry(), semantic_matcher=SemanticMatcher(embedder=None),
        llm=llm, hardware_tier=HardwareTierLevel.TIER_1)
    turn = _web_turn(tmp_path, _StreamedRoute(router), llm)
    ends = _frames(turn, "stream_end")
    assert not _frames(turn, "error"), turn.messages
    assert ends and ends[0]["full_response"] == PLAIN, ends


# ── a stopped turn whose wait ended first ──────────────────────────────────
def test_a_stopped_turn_after_an_expired_wait_reads_the_plain_sentence():
    frames: list[dict] = []

    class Socket:
        async def send_json(self, frame):
            frames.append(frame)

    stop = TurnStop()
    work = turn_work.TurnWork()
    work.configure_waits(stop, turn_work.TurnBudget(work, 0.2))
    wt, st = turn_work.bind(work), bind_turn_stop(stop)
    try:
        with pytest.raises(turn_wait.WaitEnded):
            turn_wait.run(time.sleep, LATE_S, label="Model request")
    finally:
        unbind_turn_stop(st)
        turn_work.unbind(wt)

    async def deliver():
        ctx = ConnectionContext(client_id="stopped", source_interface="web",
                                ws=Socket())
        ctx.turn_work = work
        server = WebServer()
        server._router = SimpleNamespace(_append_history=lambda *a, **k: None)

        async def nothing(*_a, **_k):
            return None
        with mock.patch.object(server, "_record_memory_turn", lambda *a, **k: None), \
                mock.patch.object(server, "_persist_and_list", nothing):
            await server._deliver_stopped_turn(ctx, {"content": ASK}, "stopped", stop)

    asyncio.run(deliver())
    ends = [f for f in frames if f.get("type") == "stream_end"]
    assert ends and ends[0]["full_response"] == PLAIN, frames
    end = time.monotonic() + LATE_S + 8
    while turn_wait.worker_counts()["active"] and time.monotonic() < end:
        time.sleep(0.05)


# ── the desktop bus ────────────────────────────────────────────────────────
def _bus(llm: LLMRouter) -> InterGenDaemon:
    daemon = InterGenDaemon()
    daemon._router = _AskingRoute(llm)
    daemon._llm = llm
    daemon._conversation = None
    daemon._review_callback_override = lambda *a, **k: "deny"
    return daemon


def test_a_bus_turn_that_runs_out_of_time_reads_the_plain_sentence(model, caplog):
    caplog.set_level(logging.INFO)
    llm = _llm(model, budget_s=0.5)
    reply = json.loads(_bus(llm).ask(ASK))
    assert reply["response"] == PLAIN, reply
    assert _logged(caplog, "Model request"), [r.getMessage() for r in caplog.records]


def test_a_bus_turn_the_person_stops_reads_the_stops_own_words(model):
    llm = _llm(model)
    stop = TurnStop()
    token = bind_turn_stop(stop)
    timer = threading.Timer(0.5, stop.cancel, args=("stopped-by-user",))
    timer.start()
    try:
        reply = json.loads(_bus(llm).ask(ASK))
    finally:
        timer.cancel()
        unbind_turn_stop(token)
    assert reply["response"] == _stop_words("stopped-by-user"), reply
