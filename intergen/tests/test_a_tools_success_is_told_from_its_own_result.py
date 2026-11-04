# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A call that changes something is told its success from its own result.

The defect, measured 2026-11-04 on the 2B through the lane daemon: asked to
write the word hello to a file, write_file created it ("Created <path>
(1 lines)") and the model, asked to say so, answered "The tool executed
successfully, and the command was added to the file ... with the content
"hello"": an act the tool did not do, and on a file already there the same
word would tell a replace as an append. Every route that tells a success
handed a state-changing one to the model: the template step declined every
tool but the shell (all 63 success shapes of write_file, manage_services,
manage_packages and run_command's held commands, read at the base), and the
router's model tool route and the browser's stream path asked the model with
no template at all.

THE TEST THAT FINDS THIS CLASS: the recorded text stands in for the model on
every route, and a state-changing call's success must be delivered in the
code's line from the tool's own result (tool_registry.success_line), never the
model's: the keyword stage, an accepted file offer, the router's model tool
route and the browser's stream path, for a created, a replaced and an unchanged
file; the line itself over the tools in the class; and the controls (a read, a
screenshot, a launch, a failed call, a refused call) keep what they had. The
registry's execute is stood in on every route, so nothing a case does is run.
"""
from __future__ import annotations

import asyncio
from unittest import mock

import pytest

from intergen import tool_registry
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import (LLMResponse, Message, MessageRole,
                                       RouteResult, ToolCall, ToolResult)
from intergen.tests.test_truth_screens import _router
from intergen.web_server import ConnectionContext, WebServer

# The 2B's recorded words for a bare-name write that created its file.
RECORDED = ("The tool executed successfully, and the command was added to the "
            "file `notes.txt` with the content \"hello\". The file now contains "
            "1 line.")
ASK = "write the word hello to the file ~/notes.txt"
# A request no keyword or curated route claims, so it reaches the tool route.
FREE = "I keep wishing I had a nicer process viewer than top"
SHAPES = ("created", "replaced", "unchanged")


def _result_text(shape: str, path: str) -> str:
    """write_file's own result for each shape (its execute())."""
    return {
        "created": f"Created {path} (1 lines)",
        "replaced": (f"Updated {path}:\n--- a{path}\n+++ b{path}\n"
                     f"@@ -1 +1 @@\n-old line\n+hello"),
        "unchanged": f"No changes needed — file already has this content: {path}",
    }[shape]


def _told(shape: str, path: str) -> str:
    return {
        "created": f"Wrote 5 characters to {path}, a new file.",
        "replaced": f"Wrote 5 characters to {path}, replacing what it held.",
        "unchanged": f"{path} already held exactly that, so nothing was changed.",
    }[shape]


def _reply() -> LLMResponse:
    return LLMResponse(text=RECORDED, model="local", local=True,
                       quality_passed=True)


@pytest.fixture(autouse=True)
def _no_wiki_index(monkeypatch):
    """The router builds its wiki index at construction; it is not asked."""
    monkeypatch.setattr("intergen.wiki_retrieval.WikiRetrieval",
                        lambda *_args, **_kwargs: None)


@pytest.fixture()
def home(tmp_path, monkeypatch):
    """A home of its own and a turn record of its own."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.delenv("INTERGEN_GLASS", raising=False)
    return home


def _stood_in(router, content: str, *, success=True, executed=True,
              refusal: str = "") -> list:
    """The registry's execute stood in: every call recorded and answered with
    the given result, none run; the model answers with the recorded words."""
    calls: list = []

    def execute(call, *_a, **_k):
        calls.append(call)
        return ToolResult(call_id=call.call_id, name=call.name, content=content,
                          success=success, executed=executed, refusal=refusal)
    router._tools.execute = mock.Mock(side_effect=execute)
    router._llm.chat = mock.Mock(return_value=_reply())
    router._llm.continue_after_tool_call = mock.Mock(return_value=_reply())
    return calls


def _write(path: str, content: str = "hello") -> ToolCall:
    return ToolCall(name="write_file", arguments={"path": path, "content": content},
                    source_of_request=Provenance.USER_DIRECT)


class _OneCall:
    """The browser's model stream: one tool call, then the recorded words for
    any synthesis asked of it (counted)."""
    _endpoint = "http://127.0.0.1:8080/v1/chat/completions"

    def __init__(self, call):
        self._call, self.syntheses = call, 0

    def build_system_messages(self, query_type="general", with_tools=True):
        return [Message(role=MessageRole.SYSTEM, content="system prompt")]

    def stream_with_tools(self, messages, tools=None, image_data=None,
                          max_tokens=None):
        yield self._call

    def chat(self, messages, max_tokens=None, **_kwargs):
        return _reply()

    def continue_after_tool_call(self, *_a, **_k):
        self.syntheses += 1
        return _reply()


class _RecordingWS:
    def __init__(self):
        self.sent: list[dict] = []
        self.closed = False

    async def send_json(self, payload):
        self.sent.append(payload)


def _browser(call: ToolCall, content: str, **result) -> tuple[str, _OneCall]:
    """(what the browser's stream path tells the person, the model stand-in)."""
    router = _router()
    _stood_in(router, content, **result)
    llm = _OneCall(call)
    server = WebServer(router=router, llm=llm, tools=router._tools)
    ctx = ConnectionContext(client_id="c1", source_interface="web",
                            ws=_RecordingWS(),
                            conversation=router.new_conversation())
    asyncio.run(server._stream_llm_response(
        ctx, "turn1", FREE, RouteResult(text="", source="llm_tools",
                                        handled=False)))
    ends = [m for m in ctx.ws.sent if m.get("type") == "stream_end"]
    told = (ends[-1].get("full_response") if ends else None)
    if told is None:
        told = "".join(m.get("token", "") for m in ctx.ws.sent
                       if m.get("type") == "stream_token")
    return told, llm


# ── the routes, each told the success of a write ────────────────────────────

@pytest.mark.parametrize("shape", SHAPES)
def test_the_keyword_stage_tells_a_write_from_its_result(home, shape):
    router = _router(locked=True)
    path = str(home / "notes.txt")
    calls = _stood_in(router, _result_text(shape, path))
    result = router.route(ASK)
    assert [c.name for c in calls] == ["write_file"], calls
    assert result.text == _told(shape, path), result.text


@pytest.mark.parametrize("shape", SHAPES)
def test_the_model_tool_route_tells_a_write_from_its_result(home, shape):
    router = _router()
    path = str(home / "notes.txt")
    calls = _stood_in(router, _result_text(shape, path))
    router._llm.stream_with_tools = mock.Mock(return_value=iter([_write(path)]))
    result = router.route(FREE, review_callback=lambda *_a: "allow_once")
    assert [c.name for c in calls] == ["write_file"], calls
    assert result.text == _told(shape, path), result.text
    assert router._llm.continue_after_tool_call.call_count == 0


@pytest.mark.parametrize("shape", SHAPES)
def test_the_browser_stream_tells_a_write_from_its_result(home, shape):
    path = str(home / "notes.txt")
    told, llm = _browser(_write(path), _result_text(shape, path))
    assert told == _told(shape, path), told
    assert llm.syntheses == 0


def test_an_accepted_file_offer_tells_its_create_from_its_result(home):
    router = _router(locked=True)
    path = str(home / "notes.txt")
    calls = _stood_in(router, f"Created {path} (0 lines)")
    offer = router.route("create a file called notes.txt in my home folder")
    assert calls == [], offer.text
    result = router.route("yes")
    assert [c.name for c in calls] == ["write_file"], (offer.text, calls)
    assert result.text == f"Created {path}, a new empty file.", result.text


# ── the line itself, over the tools in the class ─────────────────────────────

def _line():
    told = getattr(tool_registry, "success_line", None)
    assert told is not None, "tool_registry has no success line"
    return told


def _call(tool: str, /, **arguments) -> ToolCall:
    return ToolCall(name=tool, arguments=arguments,
                    source_of_request=Provenance.USER_DIRECT)


@pytest.mark.parametrize("content,arguments,told", [
    ("Created /home/user/a.txt (0 lines)", {"content": ""},
     "Created /home/user/a.txt, a new empty file."),
    ("Updated /home/user/a.txt:\n-old\n+", {"content": ""},
     "Emptied /home/user/a.txt: what it held was replaced with nothing."),
    ("Created /home/user/a (1).txt (1 lines)", {"content": "x"},
     "Wrote 1 character to /home/user/a (1).txt, a new file."),
    ("Wrote it somewhere", {"content": "x"}, "Wrote it somewhere"),
], ids=["an empty create", "an emptied file", "a path with a bracket",
        "a shape it does not know, in the tool's words"])
def test_a_writes_line_reads_its_own_result(content, arguments, told):
    call = _call("write_file", path="/home/user/a.txt", **arguments)
    assert _line()(call, content) == told


def test_the_untrusted_never_list_banner_stays_first():
    from intergen.tools.write_file import _UNTRUSTED_BANNER
    call = _call("write_file", path="/home/user/a.txt", content="hello")
    told = _line()(call, _UNTRUSTED_BANNER + "Created /home/user/a.txt (1 lines)")
    assert told == (_UNTRUSTED_BANNER
                    + "Wrote 5 characters to /home/user/a.txt, a new file.")


@pytest.mark.parametrize("name,arguments,content,printed", [
    ("manage_services", {"action": "restart", "service": "bluetooth"},
     "(no output)", None),
    ("manage_services", {"action": "enable", "service": "bluetooth"},
     "[stderr] Created symlink 'a' → 'b'.", "[stderr] Created symlink 'a' → 'b'."),
    ("manage_packages", {"action": "install", "package": "htop"},
     "htop 3.3.0 installed", "htop 3.3.0 installed"),
    ("run_command", {"command": "mkdir -p /home/user/projects"}, "(no output)",
     None),
], ids=["a restart", "an enable that printed", "an install", "a held command"])
def test_a_command_tools_line_is_its_card_line(name, arguments, content, printed):
    call = _call(name, **arguments)
    line = tool_registry.describe_call(call).command_line
    assert line, call
    want = (f"{line} finished successfully, with no output." if printed is None
            else f"{line} finished successfully. It printed:\n{printed}")
    assert _line()(call, content) == want


@pytest.mark.parametrize("name,arguments,content", [
    ("run_command", {"command": "hostname"}, "testhost"),
    ("manage_services", {"action": "status", "service": "bluetooth"}, "active"),
    ("take_screenshot", {}, "[Image captured via grim: 245KB PNG]"),
    ("open_application", {"name": "firefox"}, "Launched Firefox"),
    ("read_file", {"path": "/home/user/a.txt"}, "hello"),
    ("mcp_notes", {"text": "hello"}, "saved"),
    ("run_command", {"command": "python3 -c 'print(1); print(2)'"}, "1\n2"),
], ids=["a read command", "a status read", "a screenshot", "a launch",
        "a file read", "a handler outside the built-in tools",
        "a call its own tool refuses before any card"])
def test_a_call_that_changes_nothing_has_no_line(name, arguments, content):
    assert _line()(_call(name, **arguments), content) == ""


# ── the controls keep what they had ──────────────────────────────────────────

def test_a_read_keeps_its_answer(home):
    router = _router(locked=True)
    _stood_in(router, "testhost")
    result = router.route("what is my hostname")
    assert "testhost" in result.text, result.text
    assert "finished successfully" not in result.text, result.text
    assert router._llm.chat.call_count == 0


def test_a_failed_write_is_not_told_as_done(home):
    router = _router(locked=True)
    _stood_in(router, "Write failed: [Errno 13] Permission denied",
              success=False)
    result = router.route(ASK)
    assert "Wrote" not in result.text and "finished successfully" not in result.text


def test_a_refused_write_is_told_in_the_refusals_words(home):
    router = _router(locked=True)
    _stood_in(router, "Refused", success=False, executed=False,
              refusal="that path is on the never-list")
    result = router.route(ASK)
    assert "that path is on the never-list" in result.text, result.text
    assert "Wrote" not in result.text


def test_a_screenshot_is_still_described_by_the_model(home):
    call = _call("take_screenshot")
    told, llm = _browser(call, "[Image captured via grim: 245KB PNG]")
    assert llm.syntheses == 1
    assert told == RECORDED, told
