"""The 400 HTTPError that stream_with_tools catches is closed by its handler.

The HTTPError urllib raises for a 400 holds the open HTTP response. The
context-overflow handler read its body and retried, but nothing closed it,
so the response stayed open until a garbage collection finalized it — and a
finalizer that runs after the response's file has been closed reports an
unraisable exception from inside the collection. The handler now closes the
error on every path: after the retry, and when something in the handler
raises.

Both cases run against a loopback endpoint that answers the first request
with a real 400 overflow body, so the error carries a real response.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import intergen.glass as glass
from intergen.interfaces.types import Message, MessageRole
from intergen.llm import LLMRouter
from intergen.tool_registry import ToolRegistry

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

_OVERFLOW = json.dumps({"error": {"type": "exceed_context_size_error"}}).encode()


def _sse(text: str) -> bytes:
    chunks = [
        {"choices": [{"delta": {"content": text}, "finish_reason": None}]},
        {"choices": [{"delta": {}, "finish_reason": "stop"}]},
    ]
    return b"".join(b"data: " + json.dumps(c).encode() + b"\n\n"
                    for c in chunks) + b"data: [DONE]\n\n"


class _Endpoint:
    """A loopback model endpoint answering from a script, the last entry
    repeated: (status, content type, body) per request."""

    def __init__(self, script):
        self.script = list(script)
        self.requests = 0
        endpoint = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                self.rfile.read(int(self.headers["Content-Length"]))
                n = endpoint.requests
                endpoint.requests += 1
                status, ctype, out = endpoint.script[min(n, len(endpoint.script) - 1)]
                self.send_response(status)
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

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.delenv("INTERGEN_GLASS", raising=False)
    glass._glass = None
    yield tmp_path
    glass._glass = None


@pytest.fixture
def caught(monkeypatch):
    """Every error the overflow handler is given, kept for the assertions."""
    errors = []
    original = LLMRouter._handle_context_overflow

    def keep(self, error_response, payload):
        errors.append(error_response)
        return original(self, error_response, payload)

    monkeypatch.setattr(LLMRouter, "_handle_context_overflow", keep)
    return errors


def _history():
    return ([Message(role=MessageRole.SYSTEM, content="You are a test."),
             Message(role=MessageRole.USER, content="hello there")]
            + [Message(role=MessageRole.USER, content=f"m{i}") for i in range(4)])


def _tools():
    schemas = ToolRegistry()
    schemas.discover_tools()
    return schemas.get_tool_schemas()


def _llm(endpoint):
    llm = LLMRouter(config=None)
    llm._endpoint = endpoint.url
    return llm


def _assert_closed(errors):
    assert len(errors) == 1, errors
    error = errors[0]
    assert error.code == 400
    assert error.fp.closed, "the 400 response was left open after its handler"


def test_the_retry_path_closes_the_400_response(state, caught):
    endpoint = _Endpoint([(400, "application/json", _OVERFLOW),
                          (200, "text/event-stream", _sse("after the trim"))])
    try:
        list(_llm(endpoint).stream_with_tools(_history(), tools=_tools()))
    finally:
        endpoint.close()
    assert endpoint.requests == 2   # the overflow, then the retry
    _assert_closed(caught)


def test_a_raise_inside_the_handler_still_closes_the_400_response(state, caught,
                                                                    monkeypatch):
    endpoint = _Endpoint([(400, "application/json", _OVERFLOW)])
    calls = []
    original = glass.model_request

    def record_then_fail_the_retry(*args, **kwargs):
        calls.append(kwargs.get("retry_reason"))
        if kwargs.get("retry_reason") == "context_overflow":
            raise RuntimeError("the retry's record failed")
        return original(*args, **kwargs)

    monkeypatch.setattr(glass, "model_request", record_then_fail_the_retry)
    try:
        with pytest.raises(RuntimeError, match="the retry's record failed"):
            list(_llm(endpoint).stream_with_tools(_history(), tools=_tools()))
    finally:
        endpoint.close()
    assert calls == [None, "context_overflow"]
    assert endpoint.requests == 1   # the retry was never sent
    _assert_closed(caught)
