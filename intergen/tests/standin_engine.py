# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A stand-in engine, started by the real manager as its own child.

It reads its key file and refuses as the shipped engine does (llama-server b8796: /health is
public, everything else here answers 401 without the key), answers each route the assistant uses,
and writes down every request it received, so a test reads there what a caller really sent.
STANDIN_ENGINE in the environment names a way for it to be wrong.
"""
from __future__ import annotations

import json
import os
import socket
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

import intergen.glass as glass
import intergen.llama_manager as llama_manager
from intergen.interfaces.types import Message, MessageRole
from intergen.llama_manager import LlamaManager
from intergen.llm import LLMRouter

_ENGINE = '''#!/usr/bin/python3
import json, os, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
argv, mode = sys.argv[1:], os.environ.get("STANDIN_ENGINE", "")
port, keys = int(argv[argv.index("--port") + 1]), []
if "--api-key-file" in argv:
    with open(argv[argv.index("--api-key-file") + 1]) as fh:
        keys = [line for line in fh.read().splitlines() if line]
if mode == "says its key":
    print("debug: the key is " + "".join(keys), file=sys.stderr, flush=True)
keys = {"asks nobody": [], "another key": ["0" * 64]}.get(mode, keys)
for key in keys:
    print("init: api_keys: ****" + key[-4:], file=sys.stderr, flush=True)

class Engine(BaseHTTPRequestHandler):
    def answer(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        with open(os.environ["STANDIN_LOG"], "a") as fh:
            fh.write(json.dumps([self.path, self.headers.get("Authorization"), body]) + "\\n")
        asked = json.loads(body) if body else {}
        sent = (self.headers.get("Authorization") or "").removeprefix("Bearer ")
        kind, status, said = "application/json", 200, {}
        if self.path == "/health":
            status, said = (503, {}) if mode == "loading" else (200, {"status": "ok"})
        elif keys and sent not in keys:
            status, said = 401, {"error": {"message": "Invalid API Key", "code": 401}}
        elif self.path == "/props":
            said = {"chat_template_caps": {"supports_tools": True}, "modalities": {"vision": True}}
        elif self.path == "/tokenize":
            said = {"tokens": list(range(len(asked["content"])))}
        elif self.path == "/detokenize":
            said = {"content": "shortened"}
        elif self.path == "/v1/embeddings":
            said = {"data": [{"embedding": [1.0], "index": i} for i in range(len(asked["input"]))]}
        elif asked.get("stream"):
            kind, said = "text/event-stream", [
                {"choices": [{"delta": {"content": "The kernel is the core of the system."}}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]}]
        else:
            said = {"choices": [{"message": {"content": '{"verdict": "allow"}'}}]}
        out = (json.dumps(said) if kind == "application/json" else "".join(
            "data: " + json.dumps(item) + "\\n\\n" for item in said) + "data: [DONE]\\n\\n").encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)
    do_GET = do_POST = answer
    def log_message(self, *a): pass

ThreadingHTTPServer(("127.0.0.1", port), Engine).serve_forever()
'''


def locked(request) -> int:
    """What an engine that asks for its key answers one request: for a test that stands in for
    LlamaManager._answer_to because its engine is a mock and the lock is not its subject."""
    return 200 if request.has_header("Authorization") else 401


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class Bench:
    """One port, one stand-in engine binary, and what the engines on it received."""

    def __init__(self, home: Path):
        self.engine, self.model = home / "llama-server", home / "model.gguf"
        self.log, self.port = home / "received.jsonl", free_port()
        self.engine.write_text(_ENGINE)
        self.engine.chmod(0o755)
        self.model.write_bytes(b"GGUF")
        self.managers: list[LlamaManager] = []

    def manager(self) -> LlamaManager:
        self.managers.append(LlamaManager())
        return self.managers[-1]

    def start(self, manager: LlamaManager | None = None, **how) -> LlamaManager:
        manager = manager or self.manager()
        manager.served = manager.start(str(self.model), port=self.port, gpu_layers=1,
                                       server_path=str(self.engine), **how)
        return manager

    def received(self) -> list[list]:
        """Every request the engines received but the public health read: path, the
        Authorization header, body."""
        lines = self.log.read_text().splitlines() if self.log.exists() else []
        return [row for row in map(json.loads, lines) if row[0] != "/health"]

    def ask(self, path: str = "/v1/chat/completions", **headers) -> int:
        """The status this engine answers one work request with."""
        body = {"messages": [{"role": "user", "content": "hi"}], "input": ["hi"], "content": "hi"}
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", **headers})
        try:
            with urllib.request.urlopen(request, timeout=10) as reply:
                return reply.status
        except urllib.error.HTTPError as error:
            with error:
                return error.code

    @property
    def key_file(self) -> Path:
        return Path(os.environ["XDG_RUNTIME_DIR"], "intergen", f"engine-key-{self.port}")


@pytest.fixture
def bench(tmp_path, monkeypatch):
    runtime = tmp_path / "run"
    runtime.mkdir(mode=0o700)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("STANDIN_LOG", str(tmp_path / "received.jsonl"))
    monkeypatch.setenv("no_proxy", "")          # restored after a start that adds to it
    # The opener urllib keeps was made with the proxies of its moment: each test gets the one
    # a program started in its environment would make.
    monkeypatch.setattr(urllib.request, "_opener", None)
    monkeypatch.delenv("INTERGEN_GLASS", raising=False)
    monkeypatch.setattr(llama_manager, "STARTUP_POLL_INTERVAL", 0.05)
    glass._glass = None
    made = Bench(tmp_path)
    yield made
    for manager in made.managers:
        manager.stop()
    glass._glass = None


def key_of(manager: LlamaManager) -> str:
    return manager.headers_for(manager.get_endpoint())["Authorization"].removeprefix("Bearer ")


def messages() -> list[Message]:
    return [Message(role=MessageRole.SYSTEM, content="You are a test."),
            Message(role=MessageRole.USER, content="what is a kernel?")]


def router(engine) -> LLMRouter:
    """The chat client as the daemon builds it for `engine`."""
    llm = LLMRouter({"endpoint": f"http://127.0.0.1:{engine._config.port}/v1/chat/completions",
                     "has_vision": True})
    llm.set_serving_engine(engine)
    return llm


class Listener:
    """A server that is not the engine: what reaches it, whole."""

    def __init__(self, status: int = 502, port: int = 0):
        self.heard: list[str] = []
        listener = self

        class Handler(BaseHTTPRequestHandler):
            def answer(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                listener.heard.append(f"{self.requestline}\n{self.headers}{body.decode()}")
                self.send_response(status)
                self.send_header("Content-Length", "0")
                self.end_headers()
            do_GET = do_POST = answer

            def log_message(self, *_a):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
