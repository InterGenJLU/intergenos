# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Nothing a person said or showed is sent before the assistant's own engine has shown its lock.

The engine's address is a port of this machine. While no engine of the assistant's own serves
there, another program can hold that port, and a web proxy the environment names is sent what is
meant for it, because only a start that got that far takes the address off the proxy. A question,
a picture or a file's text sent then went to whichever of the two was there, and its reply was
given to the person as the assistant's answer.

THE TEST THAT FINDS THIS CLASS: one listener stands in for the other program and one for the
proxy. Every part of the assistant that asks an engine is driven in every state in which its own
engine is not serving, and neither listener, nor an engine that has not shown its lock yet, may
have received any of it.
"""
from __future__ import annotations

import contextlib
import os
import signal

import pytest

from intergen.engine_key import EngineNotReady
from intergen.interfaces.types import Message, MessageRole, StartFailure
from intergen.llama_manager import LlamaManager
from intergen.llm import LLMRouter
from intergen.tests.standin_engine import Listener, bench  # noqa: F401
from intergen.tools import analyze_file

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

WORDS = "the blue heron at the mill"
NOT_READY = "my model isn't ready"

# ── who sends ─────────────────────────────────────────────────────────────────


def _llm(port: int, engine) -> LLMRouter:
    """The chat client as the daemon builds it; `engine` is None when the daemon has none."""
    llm = LLMRouter({"endpoint": f"http://127.0.0.1:{port}/v1/chat/completions",
                     "has_vision": True})
    llm.set_serving_engine(engine)
    return llm


def _question() -> list[Message]:
    return [Message(role=MessageRole.SYSTEM, content="You are a test."),
            Message(role=MessageRole.USER, content=WORDS)]


def _a_picture(port, engine, home):
    with contextlib.suppress(Exception):        # it raises, so the gate refuses the picture
        _llm(port, engine).transcribe_image(f"data:image/png;base64,{WORDS}")


def _a_file(port, engine, home):
    from intergen.dbus_daemon import InterGenDaemon
    from intergen.tool_registry import ToolRegistry
    daemon = InterGenDaemon.__new__(InterGenDaemon)
    daemon._tools, daemon._llama = ToolRegistry(), engine
    daemon._tools.discover_tools()
    daemon._hand_the_file_tool_its_engine()
    path = home / "notes.txt"
    path.write_text(WORDS)
    result = daemon._tools.get_tool("analyze_file").execute({"path": str(path)})
    # The person still has the file itself, and is told that nobody read it.
    assert WORDS in result.content and "unavailable" in result.content


def _the_content_check(port, engine, home):
    from intergen.interfaces.scanner import ScanContext, ScanDirection
    from intergen.scanner.local_qwen import LocalQwenScanner
    verdict = LocalQwenScanner(str(home / "model.gguf"), port=port, manager=engine).scan(
        WORDS, ScanContext(surface="web_search", direction=next(iter(ScanDirection))))
    assert verdict.categories, "a check that read nothing must not pass the text"


_OPEN = {
    "a question": lambda port, engine, home: _llm(port, engine).chat(_question()),
    "a turn with tools": lambda port, engine, home: list(
        _llm(port, engine).stream_with_tools(_question(), tools=[])),
    "a tool's synthesis": lambda port, engine, home: _llm(port, engine)._synthesis_attempt(
        {"messages": [{"role": "user", "content": WORDS}], "stream": True}),
    "a picture": _a_picture,
    "a file": _a_file,
}
_CLOSED = {
    "an embedding": lambda port, engine, home: engine.embed([WORDS]),
    "the content check": _the_content_check,
}

# ── when ──────────────────────────────────────────────────────────────────────


def _no_engine(bench, monkeypatch, act):
    """No model on this machine yet, or an engine the daemon will not start again."""
    act(None)


def _the_port_is_taken(bench, monkeypatch, act):
    engine = bench.start()
    assert not engine.served and engine.last_failure is StartFailure.PORT_IN_USE
    act(engine)


def _it_has_not_shown_its_lock(bench, monkeypatch, act):
    """A slow start: the engine answers its health page and nobody has tried its lock."""
    waited = LlamaManager._wait_for_healthy

    def then_act(manager, port):
        healthy = waited(manager, port)
        act(manager)
        return healthy
    monkeypatch.setattr(LlamaManager, "_wait_for_healthy", then_act)
    assert bench.start().served


def _it_was_stopped(bench, monkeypatch, act):
    engine = bench.start()
    engine.stop()
    with contextlib.closing(Listener(port=bench.port)) as other:
        act(engine)
    assert other.heard == []


def _it_died(bench, monkeypatch, act):
    """Killed a moment ago, and another program has its port before the watchdog looks."""
    engine = bench.start()
    os.kill(engine.pid, signal.SIGKILL)
    engine._process.wait()
    with contextlib.closing(Listener(port=bench.port)) as other:
        act(engine)
    assert other.heard == []


_WHEN = {
    "no engine, a web proxy named": (_no_engine, True),
    "no engine, another program on its port": (_no_engine, False),
    "its port is taken, a web proxy named": (_the_port_is_taken, True),
    "its port is taken": (_the_port_is_taken, False),
    "it has not shown its lock": (_it_has_not_shown_its_lock, None),
    "it was stopped": (_it_was_stopped, None),
    "it died": (_it_died, None),
}
_CASES = [(who, when) for who in _OPEN for when in _WHEN] + [
    (who, when) for who in _CLOSED for when in _WHEN if _WHEN[when][0] is not _no_engine]


@pytest.mark.parametrize("who, when", _CASES)
def test_nothing_is_sent_while_the_assistants_own_engine_is_not_serving(
        bench, monkeypatch, tmp_path, who, when):
    state, proxied = _WHEN[when]
    monkeypatch.setattr(analyze_file, "LLM_ENDPOINT",
                        f"http://127.0.0.1:{bench.port}/v1/chat/completions", raising=False)
    proxy = Listener()
    other = Listener(port=bench.port) if proxied is not None else None
    if proxied:
        monkeypatch.setenv("http_proxy", proxy.url)
    try:
        state(bench, monkeypatch,
              lambda engine: {**_OPEN, **_CLOSED}[who](bench.port, engine, tmp_path))
    finally:
        proxy.close()
        if other is not None:
            other.close()
    assert proxy.heard == [] and (other is None or other.heard == [])
    assert WORDS not in str(bench.received())


def test_a_manager_that_never_came_to_a_launch_lets_nothing_be_sent():
    """It has no port of its own yet, so one the person configured is no other address."""
    with pytest.raises(EngineNotReady):
        LlamaManager().headers_for("http://127.0.0.1:9310/v1/chat/completions")


# ── what the person is told ───────────────────────────────────────────────────

@pytest.mark.parametrize("when", _WHEN)
def test_the_person_is_told_that_the_model_is_not_ready(bench, monkeypatch, when):
    """The same true sentence in every one of these states: never that the key was refused,
    never "rephrase", and never the other program's words."""
    state, proxied = _WHEN[when]
    other = Listener(port=bench.port) if proxied is not None else None
    told = []

    def ask(engine):
        llm = _llm(bench.port, engine)
        told.append((llm.chat(_question()), llm.down_reply()))
    try:
        state(bench, monkeypatch, ask)
    finally:
        if other is not None:
            other.close()
    [(reply, on_the_panel)] = told
    assert NOT_READY in reply.text and reply.code_owned == "engine_not_ready"
    assert on_the_panel == (reply.text, "engine_not_ready")


def test_the_same_client_answers_once_the_engine_has_shown_its_lock(bench):
    engine = bench.start()
    llm = _llm(bench.port, engine)
    engine.stop()
    assert NOT_READY in llm.chat(_question()).text
    bench.start(engine)
    assert "core of the system" in llm.chat(_question()).text
    assert llm.transport_error is None


def test_the_health_page_says_that_the_engine_is_not_ready(bench):
    from intergen.health import HealthAggregator
    engine = bench.start()
    engine.stop()
    layer = HealthAggregator(llama_manager=engine)._check_model_server()
    [reachable] = [check for check in layer.checks if check.name == "API reachable"]
    assert reachable.status == "red" and "not ready" in reachable.summary
