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
screenshot, a refused call) keep what they had. The registry's execute is stood
in on every route, so nothing a case does is run.

An application opened was one of those controls until 2026-12-23, when the 9B
told a program it had just started as one already running: its tool's own
sentence is delivered since. A failed call has a line of its own
(test_a_failed_act_is_told_from_its_own_result.py).
"""
from __future__ import annotations

import asyncio
from unittest import mock

import pytest

from intergen import tool_registry
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import (LLMResponse, Message, MessageRole,
                                       RouteResult, ToolCall, ToolResult)
from intergen.tests.routing_suite import harness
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


def _reply(text: str = RECORDED) -> LLMResponse:
    return LLMResponse(text=text, model="local", local=True,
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

    def __init__(self, call, reply_text: str = RECORDED):
        self._call, self._reply_text, self.syntheses = call, reply_text, 0

    def build_system_messages(self, query_type="general", with_tools=True):
        return [Message(role=MessageRole.SYSTEM, content="system prompt")]

    def stream_with_tools(self, messages, tools=None, image_data=None,
                          max_tokens=None):
        yield self._call

    def chat(self, messages, max_tokens=None, **_kwargs):
        return _reply(self._reply_text)

    def continue_after_tool_call(self, *_a, **_k):
        self.syntheses += 1
        return _reply(self._reply_text)


class _RecordingWS:
    def __init__(self):
        self.sent: list[dict] = []
        self.closed = False

    async def send_json(self, payload):
        self.sent.append(payload)


def _browser(call: ToolCall, content: str, *, llm=None, **result) -> tuple[str, _OneCall]:
    """(what the browser's stream path tells the person, the model stand-in)."""
    router = _router()
    _stood_in(router, content, **result)
    llm = llm or _OneCall(call)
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


# What the 2B said in the model's place of a service that had been enabled, in
# three runs of one request (recorded 2026-12-23).
OF_AN_ENABLE = (
    "The command to enable Bluetooth on this machine is not currently supported.",
    "The command to enable Bluetooth is blocked.",
    "I'm sorry, but the command `pkm` does not include a subcommand for enabling Bluetooth.")


@pytest.mark.parametrize("asked,tool,line", [
    ("Enable bluetooth on this machine.", "manage_services", "systemctl enable bluetooth"),
    ("restart bluetooth on this computer", "manage_services", "systemctl restart bluetooth"),
    ("install htop on this computer", "manage_packages", "pkm install --yes htop"),
    ("update the time package", "manage_packages", "pkm upgrade"),
    ("write the word date to ~/notes.txt", "write_file", None),
], ids=["an enable, this machine", "a restart, this computer", "an install, this computer",
        "a package named time", "a word that is a reading's"])
@pytest.mark.parametrize("said", OF_AN_ENABLE, ids=["not supported", "blocked", "another program"])
def test_a_place_or_a_time_in_the_request_hands_no_success_to_the_model(home, asked, tool, line, said):
    router = _router(locked=True)
    path = str(home / "notes.txt")
    calls = _stood_in(router, _result_text("created", path) if tool == "write_file" else "(no output)")
    for speaks in (router._llm.chat, router._llm.continue_after_tool_call):
        speaks.return_value = LLMResponse(text=said, model="local", local=True, quality_passed=True)
    router._read_service_unit = harness.inventory_service_reader(frozenset({"bluetooth.service"}))
    result = router.route(asked, review_callback=lambda *_a: "allow_once")
    assert [c.name for c in calls] == [tool], calls
    if line is None:
        assert result.text == f"Wrote 4 characters to {path}, a new file.", result.text
    else:
        assert line in result.text, result.text
        assert result.text.endswith(" finished successfully, with no output."), result.text
    assert router._llm.chat.call_count == 0


# What the 9B said of a Firefox the tool had just launched (2026-12-23).
OF_A_LAUNCH = "Firefox is already running."


@pytest.mark.parametrize("asked", ["open firefox", "can you search the web and open firefox?"],
                         ids=["alone", "beside another request"])
@pytest.mark.parametrize("sentence,told", [
    ("Launched Firefox", "Launched Firefox."),
    ("Firefox was already running; the new start handed over to it.",
     "Firefox was already running; the new start handed over to it."),
], ids=["a launch", "a hand-over"])
def test_an_application_opened_is_told_in_its_tools_sentence(home, asked, sentence, told):
    router = _router(locked=True)
    calls = _stood_in(router, sentence)
    router._llm.chat.return_value = LLMResponse(text=OF_A_LAUNCH, model="local", local=True,
                                                quality_passed=True)
    result = router.route(asked, review_callback=lambda *_a: "allow_once")
    assert "open_application" in [c.name for c in calls], calls
    # The other request's part is the search's, answered by the stand-in here.
    assert result.text.rpartition("**2.** ")[2] == told, result.text


def test_the_browser_stream_tells_a_launch_in_its_tools_sentence(home):
    told, llm = _browser(_call("open_application", name="firefox"), "Launched Firefox")
    assert (told, llm.syntheses) == ("Launched Firefox.", 0)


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


def test_an_applications_name_is_shown_through_the_display_sanitizer():
    told = _line()(_call("open_application", name="firefox"), "Launched Fire\u202efox")
    assert told == "Launched Fire〈U+202E〉fox.", told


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
            else f"{line} finished successfully. It printed:\n\n```\n{printed}\n```")
    assert _line()(call, content) == want


@pytest.mark.parametrize("name,arguments,content", [
    ("run_command", {"command": "hostname"}, "testhost"),
    ("manage_services", {"action": "status", "service": "bluetooth"}, "active"),
    ("take_screenshot", {}, "[Image captured via grim: 245KB PNG]"),
    ("open_application", {"list_apps": True}, "Installed applications:\n\n  Firefox"),
    ("read_file", {"path": "/home/user/a.txt"}, "hello"),
    ("mcp_notes", {"text": "hello"}, "saved"),
    ("run_command", {"command": "python3 -c 'print(1); print(2)'"}, "1\n2"),
], ids=["a read command", "a status read", "a screenshot", "a list of applications",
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
    described = "The screenshot was captured as a 245KB PNG image."
    told, llm = _browser(call, "[Image captured via grim: 245KB PNG]",
                         llm=_OneCall(call, reply_text=described))
    assert llm.syntheses == 1
    assert told == described, told


def test_a_screenshot_does_not_found_an_invented_file_write(home):
    call = _call("take_screenshot")
    told, llm = _browser(call, "[Image captured via grim: 245KB PNG]")
    assert llm.syntheses == 1
    assert told != RECORDED, told
    assert "added to the file" not in told, told
