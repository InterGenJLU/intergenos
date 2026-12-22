# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The installed engine itself, with a real model, asks for the key the manager gives it.

test_the_engine_asks_for_a_key.py asks these questions of a stand-in that answers as the shipped
engine is read to answer. This asks the shipped engine: the embedding instance as the daemon
starts it, on the processor, so no card is touched. It runs where an engine and the embedding
model are installed and is skipped, saying so, where they are not.
"""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from intergen import engine_key
from intergen.llama_manager import LlamaManager
from intergen.serving_device import ENGINE_SERVER_PATHS
from intergen.tests.standin_engine import free_port, key_of

MODEL = Path("/var/lib/intergen/models/llm/nomic-embed-text-v1.5.Q8_0.gguf")

pytestmark = [
    pytest.mark.reaches_a_server_it_starts_itself,
    pytest.mark.skipif(not MODEL.exists() or not Path(ENGINE_SERVER_PATHS["vulkan"]).exists(),
                       reason="no installed engine with the embedding model on this machine"),
]


@pytest.fixture
def engine(tmp_path, monkeypatch):
    (tmp_path / "run").mkdir(mode=0o700)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    monkeypatch.setenv("no_proxy", "")
    manager = LlamaManager()
    yield manager
    manager.stop()


def _start(manager: LlamaManager) -> bool:
    return manager.start(str(MODEL), port=free_port(), context_size=2048, gpu_layers=0,
                         jinja=False, embedding=True)


def _ask(manager: LlamaManager, path: str, **headers) -> tuple[int, dict]:
    body = {"input": ["what is a kernel?"], "content": "what is a kernel?",
            "messages": [{"role": "user", "content": "what is a kernel?"}], "max_tokens": 1}
    request = urllib.request.Request(
        f"http://127.0.0.1:{manager._config.port}{path}",
        data=None if path == "/props" else json.dumps(body).encode(),
        headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(request, timeout=60) as reply:
            return reply.status, json.loads(reply.read())
    except urllib.error.HTTPError as error:
        with error:
            return error.code, json.loads(error.read())


def test_the_shipped_engine_works_for_the_key_alone(engine, caplog):
    caplog.set_level(logging.DEBUG)
    assert _start(engine), engine.last_error
    mine = engine.headers_for(engine.get_endpoint())
    for path in ("/v1/embeddings", "/v1/chat/completions", "/completion", "/tokenize", "/props",
                 "/slots", "/metrics"):
        for stranger in ({}, {"Authorization": "Bearer " + "f" * 64}, {"X-Api-Key": "f" * 64},
                         {"Origin": "https://a-page.example"}):
            assert _ask(engine, path, **stranger)[0] == 401, (path, stranger)
    status, answer = _ask(engine, "/v1/embeddings", **mine)
    assert status == 200 and len(answer["data"][0]["embedding"]) == 768
    assert len(engine.embed(["is the assistant answering?"])[0]) == 768

    key, command = key_of(engine), Path("/proc", str(engine.pid), "cmdline").read_bytes()
    assert engine.restart(), engine.last_error
    assert _ask(engine, "/tokenize", **mine)[0] == 401
    assert _ask(engine, "/tokenize", **engine.headers_for(engine.get_endpoint()))[0] == 200
    engine.stop()
    assert b"--api-key-file" in command and key.encode() not in command
    assert "llama-server startup banner" in caplog.text
    assert key not in caplog.text and "api_keys:" not in caplog.text


def test_the_shipped_engine_with_no_key_in_its_file_is_stopped(engine, monkeypatch):
    """The engine reads a key file that holds no key as no key at all, and serves everybody."""
    write = engine_key.write_key_file
    monkeypatch.setattr(engine_key, "write_key_file", lambda port, key: write(port, ""))
    assert not _start(engine) and not engine.is_running()
    assert engine.last_failure.name == "KEY_NOT_HONORED"
    assert "it answered 200" in engine.last_error
