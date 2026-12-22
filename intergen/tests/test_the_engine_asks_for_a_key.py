# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""No page open in a browser can put work to the assistant's engine.

The engines listen on ports of this machine, and until this release they did the work of whoever
reached them: a page open in a browser could send one a conversation and read the answer. Each
start now gives its engine a key of its own, the manager shows that the engine refuses work
without it before anything uses that engine, and only the assistant's own requests carry it.

THE TEST THAT FINDS THIS CLASS: a stand-in engine, started by the real manager as its own child,
refuses as the shipped engine does and writes down every request it received
(standin_engine.py). Each caller of an engine is then driven for real, and what it sent is read there. The
shipped engine itself is asked the same questions in
test_the_shipped_engine_asks_for_its_key.py.
"""
from __future__ import annotations

import json
import logging
import signal
import subprocess
import sys
import time
import urllib.error
from pathlib import Path

import pytest

import intergen.llama_manager as llama_manager
from intergen.engine_key import EngineNotReady
from intergen.health import HealthAggregator
from intergen.llama_manager import LlamaManager
from intergen.llm import LLMRouter
from intergen.tests.standin_engine import (Listener, bench, key_of, messages,  # noqa: F401
                                           router)

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

REFUSED = "Local engine authentication failed; restart the assistant."

# ── the lock ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("path", ["/v1/chat/completions", "/v1/embeddings", "/tokenize", "/props"])
def test_work_is_refused_without_the_key_and_done_with_it(bench, path):
    engine = bench.start()
    assert engine.served
    assert bench.ask(path) == 401
    assert bench.ask(path, Authorization="Bearer " + "f" * 64) == 401
    assert bench.ask(path, Origin="https://a-page.example") == 401
    assert bench.ask(path, **engine.headers_for(engine.get_endpoint())) == 200


@pytest.mark.parametrize("embedding, work", [(False, "/v1/chat/completions"),
                                             (True, "/v1/embeddings")])
def test_an_engine_that_asks_nobody_is_never_left_running(bench, monkeypatch, embedding, work):
    """An engine whose key file held no key serves everybody and says nothing of it, and a
    request that carries the key cannot tell it from a locked one: the first carries none."""
    monkeypatch.setenv("STANDIN_ENGINE", "asks nobody")
    engine = bench.start(embedding=embedding)
    assert not engine.served and not engine.is_running()
    assert engine.last_failure.name == "KEY_NOT_HONORED" and engine.last_failure.is_integrity
    assert "without a key" in engine.last_error
    path, sent, body = bench.received()[0]
    assert (path, sent) == (work, None) and body
    with pytest.raises(EngineNotReady):
        engine.headers_for(engine.get_endpoint())
    with pytest.raises(urllib.error.URLError):
        bench.ask()


def test_an_engine_that_refuses_its_own_key_is_never_left_running(bench, monkeypatch):
    monkeypatch.setenv("STANDIN_ENGINE", "another key")
    engine = bench.start()
    assert not engine.served and not engine.is_running()
    assert engine.last_failure.name == "KEY_NOT_HONORED"
    assert REFUSED in engine.last_error


# ── the key's life ────────────────────────────────────────────────────────────

def test_the_key_crosses_in_a_file_only_this_account_reads_and_then_it_is_gone(bench, monkeypatch):
    seen = {}
    waited = LlamaManager._wait_for_healthy

    def look(manager, port):
        seen["mode"] = oct(bench.key_file.stat().st_mode & 0o777)
        seen["folder"] = oct(bench.key_file.parent.stat().st_mode & 0o777)
        return waited(manager, port)
    monkeypatch.setattr(LlamaManager, "_wait_for_healthy", look)
    engine = bench.start()
    assert engine.served and seen == {"mode": "0o600", "folder": "0o700"}
    assert len(key_of(engine)) == 64
    assert not bench.key_file.exists()


def test_every_start_has_its_own_key_and_the_old_one_is_dead(bench):
    engine = bench.start()
    old = engine.headers_for(engine.get_endpoint())
    assert engine.restart()
    new = engine.headers_for(engine.get_endpoint())
    assert old and new and old != new
    assert bench.ask(**old) == 401 and bench.ask(**new) == 200
    engine.stop()
    with pytest.raises(EngineNotReady):
        engine.headers_for(engine.get_endpoint())


def test_a_key_file_left_by_a_killed_daemon_never_blocks_the_next_start(bench, monkeypatch):
    """The program that started an engine is killed while the engine loads, so nobody removes
    its key file; the next start on that port serves."""
    monkeypatch.setenv("STANDIN_ENGINE", "loading")
    root = Path(llama_manager.__file__).parents[1]
    daemon = subprocess.Popen(
        [sys.executable, "-B", "-c",
         "import sys; sys.path.insert(0, sys.argv[1])\n"
         "from intergen.llama_manager import LlamaManager\n"
         "LlamaManager().start(sys.argv[2], port=int(sys.argv[3]), gpu_layers=1, "
         "server_path=sys.argv[4])",
         str(root), str(bench.model), str(bench.port), str(bench.engine)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        until = time.monotonic() + 20
        while not bench.log.exists() and time.monotonic() < until:
            time.sleep(0.05)
        assert bench.key_file.exists()
    finally:
        daemon.send_signal(signal.SIGKILL)
        daemon.wait()
    left = bench.key_file.read_text().strip()
    monkeypatch.setenv("STANDIN_ENGINE", "")
    engine = bench.start()
    assert engine.served and key_of(engine) != left
    assert engine.embed(["is the assistant answering?"]) == [[1.0]]
    assert not bench.key_file.exists()


def test_an_engine_is_not_started_when_its_key_cannot_be_kept_private(bench):
    bench.key_file.parent.mkdir(mode=0o755)
    bench.key_file.parent.chmod(0o755)
    engine = bench.start()
    assert not engine.served and not engine.is_running()
    assert "could not be handed its key" in engine.last_error
    assert bench.received() == []


# ── who carries it, and where it goes ─────────────────────────────────────────

def _the_file_tool(engine, home: Path) -> str:
    """The tool as the daemon hands it out once its tools are found."""
    from intergen.dbus_daemon import InterGenDaemon
    from intergen.tool_registry import ToolRegistry
    daemon = InterGenDaemon.__new__(InterGenDaemon)
    daemon._tools, daemon._llama = ToolRegistry(), engine
    daemon._tools.discover_tools()
    daemon._hand_the_file_tool_its_engine()
    return daemon._tools.get_tool("analyze_file")._call_llm("explain this file")


def _the_content_check(engine, home: Path):
    from intergen.interfaces.scanner import ScanContext, ScanDirection
    from intergen.scanner.local_qwen import LocalQwenScanner
    return LocalQwenScanner(str(home / "model.gguf"), port=engine._config.port,
                            manager=engine).scan(
        "some text", ScanContext(surface="web_search",
                                 direction=next(iter(ScanDirection))))


_CALLERS = {
    "a chat": lambda e, _: router(e).chat(messages()),
    "a turn with tools": lambda e, _: list(router(e).stream_with_tools(messages(), tools=[])),
    "a tool's synthesis": lambda e, _: router(e)._synthesis_attempt(
        {"messages": [{"role": "user", "content": "summarize"}], "stream": True}),
    "a picture": lambda e, _: router(e).transcribe_image("data:image/png;base64,AAAA"),
    "a file explained": _the_file_tool,
    "the content check": _the_content_check,
    "an embedding": lambda e, _: e.embed(["a question"]),
    "an embedding too long to send": lambda e, _: e.embed(["x" * 20000]),
    "the health page": lambda e, _: HealthAggregator(llama_manager=e)._check_model_server(),
    "the served capabilities": lambda e, _: e._verify_served_capabilities(
        e._config.port, expect_tools=True, expect_vision=True),
}


@pytest.mark.parametrize("caller", _CALLERS)
def test_every_caller_of_an_engine_carries_its_key(bench, tmp_path, caller):
    engine = bench.start()
    before = len(bench.received())
    assert _CALLERS[caller](engine, tmp_path)
    sent = bench.received()[before:]
    assert sent, "the caller reached no engine"
    assert {authorization for _, authorization, _ in sent} == {f"Bearer {key_of(engine)}"}


def test_the_key_is_given_for_its_own_engine_and_no_other_address(bench):
    engine = bench.start()
    port = bench.port
    for elsewhere in (f"http://127.0.0.1:{port + 1}/v1/chat/completions",
                      f"http://localhost:{port}/v1/chat/completions",
                      f"https://127.0.0.1:{port}/v1/chat/completions",
                      f"http://127.0.0.1:{port}@models.example/v1/chat/completions",
                      "https://api.openai.com/v1/chat/completions", ""):
        assert engine.headers_for(elsewhere) == {}, elsewhere
    assert engine.headers_for(f"http://127.0.0.1:{port}/props")


def test_another_server_a_person_configured_is_sent_no_key(bench):
    elsewhere, engine = Listener(), bench.start()
    try:
        llm = LLMRouter({"endpoint": elsewhere.url + "/v1/chat/completions"})
        llm.set_serving_engine(engine)
        llm.chat(messages())
    finally:
        elsewhere.close()
    assert elsewhere.heard
    assert "authorization" not in "".join(elsewhere.heard).lower()


# ── the key is said nowhere ───────────────────────────────────────────────────

def test_the_key_is_in_no_log_command_line_environment_or_record(bench, monkeypatch, tmp_path,
                                                                 caplog):
    monkeypatch.setenv("STANDIN_ENGINE", "says its key")
    caplog.set_level(logging.DEBUG)
    engine = bench.start(expect_tools=True)
    assert engine.served
    key = key_of(engine)
    process = Path("/proc", str(engine.pid))
    command, environment = (process / "cmdline").read_bytes(), (process / "environ").read_bytes()
    said = [router(engine).chat(messages()).text, repr(engine._config), engine.last_error or ""]
    health = HealthAggregator(llama_manager=engine).collect()
    engine.stop()
    assert b"--api-key-file" in command
    records = [path.read_text(errors="replace") for path in (tmp_path / "state").rglob("*")
               if path.is_file()]
    assert records
    everywhere = "\n".join([command.decode(), environment.decode(), json.dumps(health),
                            caplog.text, *said, *records])
    assert key not in everywhere
    assert "api_keys:" not in caplog.text and "the key is" in caplog.text


# ── what a person is told ─────────────────────────────────────────────────────

class _Refuser:
    """An engine that refuses the key its manager gives out."""

    def __init__(self):
        self.listener = Listener(401)

    def get_endpoint(self) -> str:
        return self.listener.url + "/v1/chat/completions"

    def headers_for(self, url: str) -> dict:
        return {"Authorization": "Bearer an-old-key"}

    def is_running(self) -> bool:
        return True

    pid = 1
    context_size = 4096
    model_name = "a model"


def test_a_refused_key_is_said_plainly_with_no_second_try_and_no_cloud(monkeypatch):
    engine = _Refuser()
    llm = LLMRouter({"endpoint": engine.get_endpoint()})
    llm.set_serving_engine(engine)
    monkeypatch.setattr(llm, "_an_unprompted_send_is_authorised", lambda: True)
    asked = []
    monkeypatch.setattr(llm, "_escalate_to_cloud", lambda *a, **k: asked.append(a))
    try:
        reply = llm.chat(messages())
    finally:
        engine.listener.close()
    assert REFUSED in reply.text and reply.code_owned == "engine_key_refused"
    assert llm.down_reply() == (reply.text, "engine_key_refused")
    assert len(engine.listener.heard) == 1
    assert asked == []


def test_a_refused_key_turns_health_red():
    engine = _Refuser()
    try:
        layer = HealthAggregator(llama_manager=engine)._check_model_server()
    finally:
        engine.listener.close()
    [reachable] = [check for check in layer.checks if check.name == "API reachable"]
    assert (reachable.status, reachable.summary) == ("red", REFUSED)


def test_an_engine_stopped_over_its_key_turns_health_red():
    """The daemon keeps no manager for an engine it will not start again, so the health page
    reads why from the daemon's record."""
    why = "KEY_NOT_HONORED: the engine did work without a key"
    layer = HealthAggregator(llama_manager=None, model_server_down=lambda: why
                             )._check_model_server()
    assert (layer.checks[0].status, layer.checks[0].summary) == ("red", why)
