"""The panel delivers the system map's plain line.

On the locked floor a question in the using family whose subject the map
holds no reading of ("what's using my bandwidth") is claimed for the map's
plain line, said by code: what the map reads, and that it holds no reading of
the turn's subject (_names_no_reading_in_a_using_frame). On the panel every
turn is routed with decide_only, and the decision carries that line as its
text. The message handler streamed every system_map decision, whatever it
carried, and the streamer, given no grounding with the decision, built the
freeform prompt: the model answered with no reading, where the route says
the line. A system_map decision that carries the code's text is delivered as
the fast path delivers, and only a decision with no text is streamed.

ITS CONTROL: a question the map's readings answer is streamed with them; on
the native floor the model with tools keeps the question it cannot ground.
"""

from __future__ import annotations

import asyncio
import pathlib
import time
from unittest import mock

import pytest

import intergen.state_cache as sc
from intergen.llm import LLMResponse
from intergen.session_manager import SessionManager
from intergen.tests.routing_suite import harness
from intergen.web_server import ConnectionContext, WebServer

PLAIN = "I have no reading of that"
ANSWER = "An answer from the model."
# The readings of C1's own test (test_the_system_map_claims_a_using_frame_by_
# the_subject_its_data_holds.py): the load, the memory, the top processes.
HELD = {
    "load_average": "0.42 0.36 0.31 2/1234 56789",
    "memory_usage": "Mem:            31Gi       8.0Gi       1.0Gi",
    "top_processes": " 3.1  1.2 standin-a\n 1.0  0.4 standin-b",
    "recent_errors": "stand-in: a recorded error line",
    "service_list": "dbus.service loaded active running D-Bus",
}
# Subjects the map holds no reading of, in the using frame (C1's NOT_HELD),
# that the route answers with the plain line on the locked floor.
NOT_HELD = (
    "what's using my bandwidth",
    "what's using my vram",
    "what's using the fan",
)
HELD_ASK = "what's using my processor"


class _Held(sc.StateCache):
    """The tree's own state cache, never started: it holds HELD and runs no
    pipeline, so an unexpected read of the machine fails the case."""

    def refresh_dynamic(self, **_kw) -> bool:
        return False

    @staticmethod
    def _run_pipeline(*_a, **_k):
        raise RuntimeError("the held state cache runs no pipeline")

    def start(self) -> None:
        raise RuntimeError("the held state cache is never started")


def _held_cache() -> _Held:
    cache = _Held()
    now = time.monotonic()
    for key, value in HELD.items():
        cache._cache[key] = sc.CachedValue(value=value, timestamp=now,
                                           command="(held)",
                                           stale_after=float("inf"))
    return cache


class _WS:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_json(self, payload: dict) -> None:
        self.sent.append(payload)


def _made(floor: str) -> "harness.Harness":
    harness.assert_private_environment()
    return harness.Harness(harness.OWN_TREE, floor, frozenset())


@pytest.fixture(scope="module")
def locked():
    made = _made("locked")
    try:
        yield made
    finally:
        made.close()


@pytest.fixture(scope="module")
def native():
    made = _made("native")
    try:
        yield made
    finally:
        made.close()


@pytest.fixture(scope="module", params=harness.FLOORS)
def either(request):
    made = _made(request.param)
    try:
        yield made
    finally:
        made.close()


def _asker(made, monkeypatch, tmp_path):
    """One message through the panel's real handler
    (WebServer._handle_client_message) on a conversation of the server's own,
    the router holding _Held as its state cache and the model answering
    ANSWER. The asker returns (what was delivered, the model's calls)."""
    router = made.router
    made._fresh("")
    monkeypatch.setattr(router, "_state_cache", _held_cache())
    calls: list = []

    def chat(messages, **_kw):  # noqa: ANN001
        calls.append(("chat", [getattr(m, "content", "") for m in messages]))
        return LLMResponse(text=ANSWER, model="stub")

    def stream(messages, **_kw):  # noqa: ANN001
        calls.append(("stream", [getattr(m, "content", "") for m in messages]))
        yield ANSWER

    monkeypatch.setattr(router._llm, "chat", mock.Mock(side_effect=chat))
    for name in ("stream", "stream_with_tools"):
        monkeypatch.setattr(router._llm, name, mock.Mock(side_effect=stream))
    server = WebServer(router=router, llm=router._llm, tools=None,
                       governance=None)
    server._sessions = SessionManager(
        sessions_dir=pathlib.Path(tmp_path) / "transcripts")

    def ask(text: str):
        ctx = ConnectionContext(client_id="c1", source_interface="web",
                                ws=_WS(),
                                conversation=router.new_conversation())
        asyncio.run(server._handle_client_message(
            ctx, {"type": "message", "content": text}))
        delivered = [m.get("content") or "" for m in ctx.ws.sent
                     if m.get("type") == "response"]
        delivered += [m.get("full_response") or "" for m in ctx.ws.sent
                      if m.get("type") == "stream_end"]
        return delivered, calls

    return ask


@pytest.mark.parametrize("text", NOT_HELD)
def test_the_locked_panel_says_the_maps_plain_line(
        locked, monkeypatch, tmp_path, text):
    """Locked floor: the decision carries the map's plain line, and the panel
    delivers it, with no model asked, as the route says it."""
    delivered, calls = _asker(locked, monkeypatch, tmp_path)(text)
    assert len(delivered) == 1 and PLAIN in delivered[0], delivered
    assert calls == [], calls


def test_a_question_the_maps_readings_answer_is_streamed_with_them(
        either, monkeypatch, tmp_path):
    """CONTROL: the map holds the reading, so the model is handed it, as the
    streamed system map answers on both floors."""
    delivered, calls = _asker(either, monkeypatch, tmp_path)(HELD_ASK)
    assert delivered == [ANSWER], delivered
    assert any("standin-a" in part for kind, parts in calls
               if kind == "stream" for part in parts), calls


@pytest.mark.parametrize("text", NOT_HELD[:1])
def test_on_the_native_floor_the_model_with_tools_keeps_the_question(
        native, monkeypatch, tmp_path, text):
    """CONTROL: on the native floor no plain line is said: the model with
    tools is asked the question the map cannot ground."""
    delivered, calls = _asker(native, monkeypatch, tmp_path)(text)
    assert delivered == [ANSWER], delivered
    assert [kind for kind, _parts in calls] == ["stream"], calls
