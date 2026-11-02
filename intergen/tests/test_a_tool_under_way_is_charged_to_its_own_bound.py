# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A tool under way is charged to its own bound, never to the panel's route
deadline.

The defect, measured on the 2B: "take a screenshot" reached the tool by the
keyword stage, and the check of the picture it took ran 188 s inside the
route. The web panel's 20 s working-time deadline ended the turn with "I've
stopped rather than leave you waiting with nothing — please try asking again"
while the routing thread ran on: the screenshot was taken and saved, its
answer was written into a conversation the person never saw it in, and the
route lock it held kept the person's next request waiting 181 s with no word
and no bound, until that request's own synthesis met the deadline in turn.

THE TEST THAT FINDS THE CLASS: turns are driven through the real web server
on a free loopback port, over real sockets, by the panel's harness
(ws_harness). The route runs each tool through the real registry, the
picture check through the real model client and the synthesis through the
router's real one, against a loopback model of the test's own that answers
only after the shipped deadline has passed, so the marks under test are the
shipped ones (intergen.turn_work). On the shipped 20 s deadline: a tool that
acts and whose work then runs past 20 s is answered, with a work_under_way
frame naming it at once and then inside every window of the browser's
failsafe; a turn from a second connection queued behind it is told what it
waits behind inside the same windows, and then answered; its own synthesis,
past 20 s after a fast tool, is answered. With small limits: a tool past its
own limit ends as that tool's failure and the turn queued behind it gives up
on that same limit; a tool that sets no limit of its own is still charged to
the deadline (the control).
"""
from __future__ import annotations

import asyncio
import base64
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
import threading

import pytest

from intergen import image_ingress, web_server
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.scanner import ScanVerdict
from intergen.interfaces.tool import BaseTool
from intergen.interfaces.types import (
    HardwareTierLevel, RouteResult, SafetyTier, ToolCall, ToolResult,
    ToolSchema)
from intergen.llm import LLMRouter
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher
from intergen.session_manager import SessionManager
from intergen.tests import ws_harness
from intergen.tests.test_glass_model_request import _sse
from intergen.tests.test_llama_launch import _free_port
from intergen.tool_registry import CallOrigin, ToolRegistry
from intergen.web_server import WebServer

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

TOKEN = "6d" * 32
# The model answers a second after the shipped deadline would have ended the
# turn: the picture check and the synthesis each outlast it on their own.
PAST_THE_DEADLINE_S = web_server.SERVER_ROUTE_DEADLINE_S + 1.0
# The browser's failsafe window that each work_under_way frame re-arms.
FAILSAFE_S = web_server.CLIENT_RESPONSE_TIMEOUT_S

SCREENSHOT_ASK = "take a screenshot"
INFORMATION_ASK = "show me the system information"
STUCK_ASK = "run the stuck tool"
QUEUED_ASK = "and then show me the time"
UNBOUNDED_ASK = "run the tool with no limit"
SYNTHESIS = "The machine is called testbox and runs kernel 6.18."
# The smallest valid PNG, as the capture tool hands its picture on.
PNG = ("data:image/png;base64," + base64.b64encode(
    b"\x89PNG\r\n\x1a\n" + b"\x00" * 16).decode("ascii"))


class _LateModel:
    """A loopback model server that answers every request only after
    `delay_s`: the picture check's one request with the picture's text, a
    streamed request with SYNTHESIS."""

    def __init__(self, delay_s: float) -> None:
        self.requests: list[dict] = []
        model = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = json.loads(self.rfile.read(
                    int(self.headers["Content-Length"])))
                model.requests.append(body)
                time.sleep(delay_s)
                if body.get("stream") is False:
                    out = json.dumps({"choices": [{"message": {
                        "content": "NO TEXT"}}]}).encode()
                    ctype = "application/json"
                else:
                    out, ctype = _sse(SYNTHESIS), "text/event-stream"
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *_a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = (f"http://127.0.0.1:{self.server.server_address[1]}"
                    "/v1/chat/completions")
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class _Tool(BaseTool):
    """A tool of the test's own: it runs `run`, under the limit `bound`."""

    def __init__(self, name: str, run, bound: float | None) -> None:
        self._name, self._run, self._bound = name, run, bound

    @property
    def name(self) -> str:
        return self._name

    @property
    def description(self) -> str:
        return "a tool of the test's own"

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(name=self._name, description=self.description,
                          parameters={"type": "object", "properties": {}},
                          safety_tier=SafetyTier.AUTO)

    def run_bound_s(self, arguments):
        return self._bound

    def execute(self, arguments) -> ToolResult:
        return self._run()


class _AllowEverything:
    """The image gate's scanner: every transcription is clean."""

    def scan(self, _text, _context) -> ScanVerdict:
        return ScanVerdict.allow(scanner="test")


class _KeywordRoute:
    """route() as the keyword stage runs a tool: the call goes through the
    real registry in the route worker, and a tool's result is put into words
    by the router's real synthesis."""

    def __init__(self, registry: ToolRegistry, router: ConversationRouter,
                 asks: dict[str, str]) -> None:
        self._registry, self._router, self._asks = registry, router, asks
        self.answers: list[str] = []

    def route(self, user_msg, decide_only=True, conversation=None,
              review_callback=None, **_kwargs):
        tool = self._asks[user_msg]
        result = self._registry.execute(
            ToolCall(name=tool, arguments={}, call_id=tool,
                     source_of_request=Provenance.USER_DIRECT),
            review_callback=review_callback, origin=CallOrigin.CODE)
        if tool == "readout":
            text = self._router._synthesize_tool_result(
                user_msg, tool, result.content, raw_output=result.content,
                success=result.success)
        else:
            text = f"{tool} answered: {result.content}"
        self.answers.append(text)
        return RouteResult(text=text, source="keyword", handled=True,
                           tool_results=[result])

    def last_route_confidence(self):
        return None

    def _append_history(self, *_a, **_k):
        return None


def _serve(root: Path, route: _KeywordRoute, llm: LLMRouter):
    token_path = root / "web-token"
    token_path.write_text(TOKEN + "\n", encoding="utf-8")
    port = _free_port()
    server = WebServer(host="127.0.0.1", port=port, router=route, llm=llm,
                       tools=None, governance=None)
    server._sessions = SessionManager(sessions_dir=root / "transcripts")
    server.mark_ready()
    return server, port, token_path


async def _two_turns(server, port, first: str, second: str, after_s: float,
                     deadline_s: float):
    """`first` on one connection, and `second` on another `after_s` later,
    while the first is still under way; both collected to their ends."""
    if not await server.start():
        raise AssertionError(server.bind_error)
    try:
        async with ws_harness.WSConversation(host="127.0.0.1", port=port,
                                             token=TOKEN) as one, \
                ws_harness.WSConversation(host="127.0.0.1", port=port,
                                          token=TOKEN) as two:
            async def later():
                await asyncio.sleep(after_s)
                return await two.turn(second, deadline_s=deadline_s)
            return await asyncio.gather(
                one.turn(first, deadline_s=deadline_s), later())
    finally:
        await server.stop()


@pytest.fixture(scope="module")
def under_way(tmp_path_factory):
    """D01 and D02 of the 2B firing on the shipped constants: the screenshot
    acts, its picture check outlasts the deadline; the information request,
    from a second connection, queues behind it, and its synthesis outlasts
    the deadline after a fast tool."""
    root = tmp_path_factory.mktemp("under-way")
    acted = root / "the screenshot was taken"
    model = _LateModel(PAST_THE_DEADLINE_S)
    llm = LLMRouter(config=None)
    llm._endpoint = model.url
    llm._has_vision = True

    def capture():
        acted.write_text("saved")
        return ToolResult(call_id="", name="capture",
                          content="[Image captured: 1KB PNG]", success=True,
                          image_data=PNG)

    def readout():
        return ToolResult(call_id="", name="readout",
                          content="hostname: testbox\nkernel: 6.18",
                          success=True)

    registry = ToolRegistry()
    registry.register(_Tool("capture", capture, 300.0))
    registry.register(_Tool("readout", readout, 5.0))
    router = ConversationRouter(
        tool_registry=registry, semantic_matcher=SemanticMatcher(embedder=None),
        llm=llm, hardware_tier=HardwareTierLevel.TIER_1)
    route = _KeywordRoute(registry, router, {SCREENSHOT_ASK: "capture",
                                             INFORMATION_ASK: "readout"})
    server, port, token_path = _serve(root, route, llm)
    image_ingress.configure(transcriber=llm.transcribe_image,
                            scanner=_AllowEverything())
    try:
        with mock.patch.object(web_server, "TOKEN_PATH", token_path):
            started = time.monotonic()
            one, two = asyncio.run(_two_turns(
                server, port, SCREENSHOT_ASK, INFORMATION_ASK, after_s=2.0,
                deadline_s=4 * PAST_THE_DEADLINE_S + 30))
            took = time.monotonic() - started
    finally:
        image_ingress.configure(transcriber=None, scanner=None)
        model.close()
    return {"one": one, "two": two, "acted": acted, "took": took,
            "route": route, "requests": model.requests}


def _frames(turn, kind: str) -> list[tuple[float, dict]]:
    return [(at, m) for (at, t), m in zip(turn.events, turn.messages)
            if t == kind]


def _errors(turn) -> list[dict]:
    return [m for m in turn.messages if m.get("type") == "error"]


def _gaps(turn) -> list[float]:
    """The longest silences the browser met: from the acknowledgement to the
    first frame after it, and between every two frames after that."""
    times = [at for at, t in turn.events]
    acks = [at for at, t in turn.events if t == "turn_ack"]
    later = [at for at in times if acks and at >= acks[0]]
    return [b - a for a, b in zip(later, later[1:])]


# ── the screenshot whose picture check outlasts the deadline ───────────────
def test_the_tool_that_acted_is_answered_not_stopped(under_way):
    one = under_way["one"]
    assert under_way["acted"].read_text() == "saved"
    assert not _errors(one), _errors(one)
    assert one.terminal and one.text == (
        "capture answered: [Image captured: 1KB PNG]"), one.events


def test_the_browser_is_told_what_runs_inside_every_failsafe_window(under_way):
    one = under_way["one"]
    frames = [m for _at, m in _frames(one, "work_under_way")]
    assert frames, one.events
    assert {(m["tool"], m["part"], m["waiting"]) for m in frames} >= {
        ("capture", "picture", False)}, frames
    assert frames[0]["text"], frames[0]
    # The count moves; the line is one, never a printed series of times.
    elapsed = [m["elapsed_s"] for m in frames]
    assert elapsed == sorted(elapsed) and elapsed[-1] > elapsed[0], elapsed
    assert all(str(m["elapsed_s"]) not in m["text"] for m in frames), frames
    assert max(_gaps(one)) < FAILSAFE_S, (max(_gaps(one)), one.events)


# ── the request queued behind it, and its own synthesis ────────────────────
def test_the_queued_turn_is_told_what_it_waits_behind(under_way):
    two = under_way["two"]
    waiting = [m for _at, m in _frames(two, "work_under_way") if m["waiting"]]
    assert waiting, two.events
    assert {m["tool"] for m in waiting} == {"capture"}, waiting
    assert all(m["bound_s"] for m in waiting), waiting
    assert max(_gaps(two)) < FAILSAFE_S, (max(_gaps(two)), two.events)


def test_a_synthesis_past_the_deadline_is_answered(under_way):
    two = under_way["two"]
    assert not _errors(two), _errors(two)
    assert two.text == SYNTHESIS, two.events
    synthesis = [m for _at, m in _frames(two, "work_under_way")
                 if m["part"] == "synthesis" and not m["waiting"]]
    assert synthesis and synthesis[0]["tool"] == "readout", two.events
    # The work outlasted the deadline twice over, in turn, and nothing ended
    # either turn on it.
    assert under_way["took"] > 2 * web_server.SERVER_ROUTE_DEADLINE_S


# ── a tool past its own limit, and the turn queued behind it ───────────────
@pytest.fixture(scope="module")
def past_its_limit(tmp_path_factory):
    root = tmp_path_factory.mktemp("past-its-limit")
    llm = LLMRouter(config=None)
    llm._endpoint = "http://127.0.0.1:9/v1/chat/completions"

    def stuck():
        time.sleep(3.0)
        return ToolResult(call_id="", name="stuck", content="late", success=True)

    registry = ToolRegistry()
    registry.register(_Tool("stuck", stuck, 0.5))
    registry.register(_Tool("clock", lambda: ToolResult(
        call_id="", name="clock", content="12:00", success=True), 5.0))
    route = _KeywordRoute(registry, None, {STUCK_ASK: "stuck",
                                           QUEUED_ASK: "clock"})
    server, port, token_path = _serve(root, route, llm)
    with mock.patch.object(web_server, "TOKEN_PATH", token_path), \
            mock.patch.object(web_server, "_WORK_GRACE_S", 0.2, create=True):
        one, two = asyncio.run(_two_turns(server, port, STUCK_ASK, QUEUED_ASK,
                                          after_s=0.2, deadline_s=15))
    return {"one": one, "two": two}


def test_a_tool_past_its_own_limit_ends_as_that_tools_failure(past_its_limit):
    one = past_its_limit["one"]
    assert [e.get("code") for e in _errors(one)] == ["tool_timeout"], one.events
    words = _errors(one)[0]["message"]
    assert "stuck" in words and "0.5 seconds" in words, words
    assert "stopped rather than leave you" not in words
    assert "try asking again" not in words


def test_the_turn_queued_behind_it_gives_up_on_that_same_limit(past_its_limit):
    two = past_its_limit["two"]
    assert [e.get("code") for e in _errors(two)] == ["queued_timeout"], two.events
    assert "waiting behind another request" in _errors(two)[0]["message"]
    # It waited on the holder's limit, not on the route deadline.
    assert two.elapsed_s < web_server.SERVER_ROUTE_DEADLINE_S, two.elapsed_s


# ── the control: a tool with no limit of its own is the server's time ──────
def test_a_tool_with_no_limit_of_its_own_is_charged_to_the_deadline(tmp_path):
    llm = LLMRouter(config=None)
    llm._endpoint = "http://127.0.0.1:9/v1/chat/completions"

    def slow():
        time.sleep(2.0)
        return ToolResult(call_id="", name="slow", content="done", success=True)

    registry = ToolRegistry()
    registry.register(_Tool("slow", slow, None))
    route = _KeywordRoute(registry, None, {UNBOUNDED_ASK: "slow"})
    server, port, token_path = _serve(tmp_path, route, llm)

    async def one_turn():
        if not await server.start():
            raise AssertionError(server.bind_error)
        try:
            async with ws_harness.WSConversation(
                    host="127.0.0.1", port=port, token=TOKEN) as conversation:
                return await conversation.turn(UNBOUNDED_ASK, deadline_s=10)
        finally:
            await server.stop()

    with mock.patch.object(web_server, "TOKEN_PATH", token_path), \
            mock.patch.object(web_server, "SERVER_ROUTE_DEADLINE_S", 0.5):
        turn = asyncio.run(one_turn())
    assert [e.get("code") for e in _errors(turn)] == ["route_timeout"], turn.events
    assert not _frames(turn, "work_under_way"), turn.events


# ── the class table: every tool states its own limit, and the table says it ─
TABLE = Path(__file__).with_name("work_under_way_class_table.tsv")


def _table_rows() -> list[dict[str, str]]:
    lines = [line for line in TABLE.read_text(encoding="utf-8").splitlines()
             if line and not line.startswith("#")]
    header = lines[0].split("\t")
    return [dict(zip(header, line.split("\t"))) for line in lines[1:]]


def test_every_registered_tool_has_a_row_with_its_own_limit():
    """A tool added without a row, or a limit changed without its row, fails
    here: the table is the class's enumeration, kept true by the tools."""
    registry = ToolRegistry()
    registry.discover_tools()
    rows = [r for r in _table_rows() if r["leg"] == "tool"]
    assert {r["row"] for r in rows} == set(registry._tools), sorted(registry._tools)
    for r in rows:
        bound = registry._tools[r["row"]].run_bound_s(json.loads(r["arguments"]))
        assert r["own_bound_s"] == ("none" if bound is None else f"{bound:g}"), r
        assert r["verdict"].startswith("HELD" if bound is not None
                                       else "CHARGED"), r
    assert {r["leg"] for r in _table_rows()} == {"tool", "part", "surface",
                                                 "provenance"}
