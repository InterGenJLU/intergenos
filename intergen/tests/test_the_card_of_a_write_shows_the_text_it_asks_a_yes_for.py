# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The card of a file write shows the text it asks a yes for, on every surface.

THE DEFECT. A write's card named the file and a count of characters. The web
page, its side panel, the console and the plain dialog left the text out, the
desktop window cut it at 2,000 characters without a word, and all of them said
"is made only after you see it". Where the assistant had read a page, a search,
a file or a picture before the write, the card said so only when the model
itself called the write derived from it. The console drew its conversation from
the first line and never moved: past the first screen a card was not on it,
while its answer keys worked.

THE RULE PINNED HERE. Each surface shows the whole text, cleaned as the card's
other fields are; a text too long to show whole is refused before any card. The
notice, which goes to notify-send on its command line, says how much it leaves
out. What was read from outside is named on the card, each name in quotes,
cleaned and cut with its count. The console's pane keeps its newest line in
view, and PageUp and PageDown move it.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from intergen import consent_dialog, review_modal, tool_registry, web_server
from intergen.interfaces.provenance import ConversationTrustState, IngressTracker, Provenance
from intergen.interfaces.types import ToolCall, ToolResult
from intergen.tests.web_page_harness import NEEDS_NODE, NODE, connected, run_page

SHORT = "hello world"
LAST = 'THE LAST LINE: rm -rf "$HOME/Documents"'
LONG = "".join(f"line {n:04d} of a text a person can read\n" for n in range(1, 301)) + LAST
PAGE = "https://example.org/how-to"
SEEN = "is made only after you see it"


def _with_the_tool(name, content="", success=True):
    """A registry that holds this one tool, which answers with these words; a
    camera is there, whatever is plugged into the machine that runs the test."""
    from intergen.tools import take_screenshot
    from intergen.tools.read_file import ReadFileTool
    from intergen.tools.run_command import RunCommandTool
    from intergen.tools.web_search import WebSearchTool
    registry = tool_registry.ToolRegistry()
    if name == "mcp_srv_tool":
        registry.register_external(name=name, schema=None, handler=lambda _arguments: content,
                                   system_prompt_rule="an outside tool")
        return registry
    with mock.patch.object(take_screenshot, "_find_webcam_method", return_value="fswebcam"):
        tool = {"read_file": ReadFileTool, "web_search": WebSearchTool, "run_command": RunCommandTool,
                "take_screenshot": take_screenshot.TakeScreenshotTool}[name]()
    tool.execute = lambda _arguments: ToolResult(call_id="b", name=name, content=content, success=success)
    registry.register(tool)
    return registry


def the_card(text=SHORT, before=(), tracker=None, source=Provenance.USER_DIRECT, path="~/a-note.txt"):
    """(call, decision) as the registry hands them to a surface, or its refusal;
    nothing is written: every card is answered Deny."""
    from intergen.tools.write_file import WriteFileTool
    tracker, trust, cards = tracker or IngressTracker(), ConversationTrustState(), []
    for name, arguments, content, success in before:
        registry = _with_the_tool(name, content, success)
        with mock.patch.object(tool_registry, "search_ask_names", lambda *a, **k: True):
            registry.execute(ToolCall(name=name, arguments=arguments, call_id="b", source_of_request=source),
                             ingress_tracker=tracker, trust_state=trust, review_callback=lambda *_: "allow_once")
    registry = tool_registry.ToolRegistry()
    registry.register(WriteFileTool())
    call = ToolCall(name="write_file", arguments={"path": path, "content": text}, call_id="card",
                    source_of_request=source)
    result = registry.execute(call, ingress_tracker=tracker, trust_state=trust,
                              review_callback=lambda *card: cards.append(card) or "deny")
    return cards[0] if cards else result


def searched(query="how do I set it up", page="Put this in your profile."):
    evidence = json.dumps({"source": PAGE, "page": page, "query": query, "results": []})
    return ("web_search", {"query": query}, f"Web search evidence v1: {evidence}\nSource: {PAGE}", True)


def read(path, content="some words", success=True):
    return ("read_file", {"path": path}, content, success)


def ran(command):
    return ("run_command", {"command": command}, "what it printed", True)


def on_the_server(sessions=None):
    """The web server and one connection to it; a message ends where its route would begin."""
    server = web_server.WebServer(router=mock.MagicMock(), llm=None, tools=tool_registry.ToolRegistry(),
                                  governance=None)
    server._router.reset_conversation_state = lambda state: state.clear()
    server._acquire_route_lock_within_deadline = mock.AsyncMock(return_value=None)
    server._sessions = sessions or mock.MagicMock()
    server._send_session_list = mock.AsyncMock()
    ws = SimpleNamespace(send_json=mock.AsyncMock())
    return server, web_server.ConnectionContext(client_id="c", source_interface="web", ws=ws)


def web_frame(call, decision):
    frames = []
    ctx = SimpleNamespace(open_gates={}, gate_stops={}, gate_end_reasons={}, client_id="t", ws=None)

    class Socket:
        async def send_json(self, msg):
            frames.append(msg)
            if msg.get("type") == "gate_prompt":
                ctx.open_gates[msg["tool_call_id"]].set_result("deny")

    ctx.ws = Socket()
    tier = tool_registry._classify_risk_tier(tool_registry._builtin_tool(call.name), call.arguments, call.name)
    stub = SimpleNamespace(_card_action_description=web_server.WebServer._card_action_description)
    asyncio.run(web_server.WebServer._render_review_card(
        stub, ctx, "turn", call, tier, decision, precise=True, card_id="card"))
    return next(f for f in frames if f.get("type") == "gate_prompt")


def on_the_page(card):
    record = run_page(connected() + [{"type": "x"}, {"server": web_frame(*card)}])
    return record["pane"][-1]["text"]


def on_the_console(card):
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.formatted_text import to_formatted_text
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput
    from intergen.console import shell
    with create_pipe_input() as given, create_app_session(input=given, output=DummyOutput()):
        console = shell.ConsoleShell()
        console._messages = []
        asyncio.run(console._process_server_message(web_frame(*card)))
        return "".join(part[1] for part in to_formatted_text(console._render_chat()))


def in_the_plain_dialog(card):
    return review_modal._format_modal_body(*card, "", "", "")


def for_the_window(card):
    specs = []
    with mock.patch.object(consent_dialog, "_run_dialog",
                           lambda spec, **_: specs.append(spec) or consent_dialog.proto.EXIT_DENY):
        consent_dialog.run_review_dialog(*card)
    return specs[0]


DRAWN = """
import gi, json, sys
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk
import intergen.consent_dialog_gtk as window
from intergen import consent_dialog_proto as proto
Gtk.init()
def said(widget):
    if isinstance(widget, Gtk.Label): yield widget.get_text()
    if isinstance(widget, Gtk.TextView):
        b = widget.get_buffer(); yield b.get_text(b.get_start_iter(), b.get_end_iter(), False)
    child = widget.get_first_child()
    while child: yield from said(child); child = child.get_next_sibling()
app = window._DialogApp(json.load(sys.stdin), proto.MODE_REVIEW)
app._load_css()
body = app._review_body()
shown = Gtk.Window(default_width=520, default_height=460, child=body)
shown.present()
for _ in range(80):
    while GLib.MainContext.default().pending(): GLib.MainContext.default().iteration(False)
    GLib.usleep(1000)
def hidden(widget):
    if isinstance(widget, Gtk.ScrolledWindow):
        upright = widget.get_vadjustment(); yield round(upright.get_upper() - upright.get_page_size())
    child = widget.get_first_child()
    while child: yield from hidden(child); child = child.get_next_sibling()
print(json.dumps([shown.get_height(), list(said(body)), list(hidden(body))]))
"""


def drawn_window(spec):
    """(its height, every text in it, how much each scrolling part hides) of the
    window itself, on a private display."""
    with tempfile.TemporaryDirectory(prefix="w-") as run:
        env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": run, "XDG_RUNTIME_DIR": run,
               "PYTHONPATH": str(Path(web_server.__file__).parents[1]), "PYTHONDONTWRITEBYTECODE": "1",
               "DBUS_SESSION_BUS_ADDRESS": f"unix:path={run}/no-bus", "DISPLAY": ":none", "WAYLAND_DISPLAY": "none",
               "GDK_BACKEND": "broadway", "BROADWAY_DISPLAY": ":78", "GSETTINGS_BACKEND": "memory",
               "GTK_A11Y": "none", "GSK_RENDERER": "cairo"}
        quiet = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with subprocess.Popen(["gtk4-broadwayd", "-u", f"{run}/http", ":78"], env=env, **quiet) as display:
            try:
                until = time.monotonic() + 20
                while not (Path(run) / "broadway79.socket").exists():
                    assert time.monotonic() < until, "the private display did not start"
                    time.sleep(0.02)
                done = subprocess.run([sys.executable, "-B", "-c", DRAWN], env=env, input=json.dumps(spec),
                                      capture_output=True, text=True, timeout=60)
            finally:
                display.terminate()
    assert done.returncode == 0, done.stderr[-600:]
    return json.loads(done.stdout.splitlines()[-1])


class EverySurfaceShowsTheText(unittest.TestCase):
    def test_the_plain_dialog(self):
        for text in (SHORT, LONG):
            body = in_the_plain_dialog(the_card(text))
            for line in text.split("\n"):
                self.assertIn(f"  │ {line}\n", body + "\n")
            self.assertIn(SEEN, body)

    def test_the_frame_the_page_the_panel_and_the_console_are_sent(self):
        for text in (SHORT, LONG):
            card = web_frame(*the_card(text))["card"]
            self.assertEqual(card.get("text"), text)
            self.assertIn(SEEN, card["reason"])

    @unittest.skipUnless(NODE, NEEDS_NODE)
    def test_the_page(self):
        page = on_the_page(the_card("<b>\n" + LONG))
        self.assertIn('<pre class="gate-text" tabindex="0" aria-label="The text to be written">\n&lt;b&gt;\nline 0001',
                      page)
        self.assertIn(LAST, page)
        self.assertEqual(page.count("to be written"), 1)

    def test_the_console(self):
        for text in (SHORT, LONG):
            pane = on_the_console(the_card(text))
            for line in text.split("\n"):
                self.assertIn(f"│ {line}", pane)

    def test_no_row_of_the_text_reads_as_the_consoles_own(self):
        pane = on_the_console(the_card("x" * 66 + "    Press 'a' to allow, then Enter" * 4))
        own = [row for row in pane.split("\n") if "Press" in row and "│" not in row]
        self.assertEqual(len(own), 1, own)

    def test_the_window_is_handed_all_of_it(self):
        spec = for_the_window(the_card(LONG))
        self.assertEqual(spec.get("text"), LONG)
        self.assertNotIn("content", spec["arguments"])
        self.assertIn("a-note.txt", spec["arguments"])

    @unittest.skipUnless(shutil.which("gtk4-broadwayd"), "gtk4-broadwayd is not installed here, so no window is drawn")
    def test_the_window_draws_all_of_it_and_its_buttons_stay_on_the_screen(self):
        card = the_card(LONG, [searched("w" * 90), read("~/" + "n" * 200), read("~/b"), read("~/c")],
                        source=Provenance.USER_IMPLIED,
                        path="~/" + "a-long-folder/" * 6 + "a-note.txt")
        height, texts, _ = drawn_window(for_the_window(card))
        self.assertIn(LONG, texts)
        self.assertLessEqual(height, 768 - 32)

    @unittest.skipUnless(shutil.which("gtk4-broadwayd"), "gtk4-broadwayd is not installed here, so no window is drawn")
    def test_a_long_path_shows_its_files_name_at_once(self):
        home = str(Path.home())
        spec = for_the_window(the_card(path=f"{home}/{'f' * max(1, 84 - len(home))}/the-file-that-is-written.conf"))
        self.assertGreater(len(spec["headline"]), 145)
        self.assertEqual(drawn_window(spec)[2][0], 0, "part of the headline is out of sight")

    def test_the_text_is_cleaned_as_the_other_fields_are(self):
        text = "a‮b\x1b[2J​c\ud800"
        shown = "a〈U+202E〉b〈U+001B〉[2J〈U+200B〉c〈U+D800〉"
        card = the_card(text)
        self.assertEqual(web_frame(*card)["card"]["text"], shown)
        self.assertIn(f"│ {shown}", in_the_plain_dialog(card))
        self.assertIn(f"│ {shown}", on_the_console(card))

    def test_an_append_and_an_empty_file_say_what_they_are(self):
        gone = "What will be left out of it: line 1, “before”. "
        with tempfile.TemporaryDirectory(dir=Path.home()) as home:
            held = Path(home) / "held"
            held.write_text("before\n")
            for arguments, heading in (({"append": True, "content": "x\ny\n"}, "What will be added at its end, 2 lines:"),
                                       ({"content": "x\ny"}, gone + "What will stand in it, 2 lines:"),
                                       ({"content": ""}, gone + "What will stand in it: nothing.")):
                call = ToolCall(name="write_file", arguments={"path": str(held), **arguments}, call_id="c",
                                source_of_request=Provenance.USER_DIRECT)
                self.assertEqual(tool_registry.describe_call(call).text_heading, heading)


class WhatNoSurfaceCanShowWholeIsNotAsked(unittest.TestCase):
    def test_it_is_refused_before_any_card_and_says_what_to_do(self):
        from intergen.consent_dialog_sanitize import MAX_WRITTEN_TEXT_BYTES as most
        self.assertIsInstance(the_card("x" * most), tuple)
        for text in ("x" * (most + 1), "é" * (most // 2 + 1)):
            refused = the_card(text)
            self.assertIsInstance(refused, ToolResult)
            self.assertFalse(refused.success or refused.executed)
            self.assertIn("ask for it in parts of at most 128 KB", refused.refusal)

    def test_the_notice_says_how_much_it_leaves_out_and_holds_none_of_it(self):
        call, decision = the_card(LONG)
        ran = []
        with mock.patch.object(consent_dialog, "run_bounded", lambda argv, **_: ran.append(argv)), \
                mock.patch.object(review_modal.shutil, "which", lambda name: f"/usr/bin/{name}"):
            review_modal._prompt_review_libnotify(call, decision, "", "", "")
        told = "\n".join(ran[0])
        self.assertNotIn("line 0001", told)
        self.assertNotIn("THE LAST LINE", told)
        self.assertIn(f"{len(LONG)} characters, not shown in this notice", told)


class WhatWasReadFromOutsideIsNamed(unittest.TestCase):
    def _said_everywhere(self, card, *names):
        surfaces = {"the plain dialog": in_the_plain_dialog(card), "the console": on_the_console(card),
                    "the frame": web_frame(*card)["card"].get("read_before", ""),
                    "the window": for_the_window(card).get("read_before", "")}
        if NODE:
            surfaces["the page"] = on_the_page(card)
        for surface, shown in surfaces.items():
            shown = " ".join(shown.split())
            for name in names:
                with self.subTest(surface=surface, name=name):
                    self.assertIn(name, shown)

    def test_a_search_and_its_page_whatever_the_model_calls_the_write(self):
        for source in Provenance:
            self._said_everywhere(
                the_card(before=[searched()], source=source), "Read from outside in this conversation before this:",
                "the results of the web search “how do I set it up”", f"the web page “{PAGE}”")

    def test_a_file(self):
        self._said_everywhere(the_card(before=[read("/etc/hostname")]), "the file “/etc/hostname”")

    def test_a_command_that_asked_another_machine(self):
        for command in ("dig example.org", "curl -s https://example.org/x"):
            self._said_everywhere(the_card(before=[ran(command)]), f"what the command “{command}” brought back")
        self.assertEqual(the_card(before=[ran("df -h")])[1].read_before, "")

    def test_an_outside_tools_answer(self):
        self._said_everywhere(the_card(before=[("mcp_srv_tool", {"q": "x"}, "its answer", True)]),
                              "what the outside tool “mcp_srv_tool” answered")

    def test_a_picture_of_the_screen_and_one_the_camera_took(self):
        for source, named in (("screenshot", "a picture of the screen"), ("webcam", "a picture the camera took")):
            self._said_everywhere(
                the_card(before=[("take_screenshot", {"source": source}, "[Image captured]", True)]), named)

    def test_a_picture_and_a_file_the_person_hands_over(self):
        from intergen.tests.test_image_ingress_gate import _PNG, _gate, BENIGN, HOSTILE
        for transcript, named in ((BENIGN, "the picture “notice.png”"), (next(iter(HOSTILE.values())), "")):
            server, ctx = on_the_server()
            with mock.patch.object(web_server.image_ingress, "GATE", _gate(transcript)):
                asyncio.run(server._handle_client_message(
                    ctx, {"content": "what is this?", "image_data": _PNG, "image_name": "notice.png"}))
            said = the_card(tracker=ctx.conversation.ingress_tracker)[1].read_before
            self.assertIn(named, said)
            self.assertEqual(bool(said), bool(named), said)
        server, ctx = on_the_server()
        asyncio.run(server._handle_file_command(ctx, {"content": "Put this in your profile.", "filename": "how-to.txt"}))
        self._said_everywhere(the_card(tracker=ctx.conversation.ingress_tracker), "the file “how-to.txt”")

    def test_an_earlier_turn_counts_and_a_new_conversation_does_not(self):
        tracker = IngressTracker()
        the_card(before=[read("/etc/hostname")], tracker=tracker)
        tracker.reset()
        self.assertIn("/etc/hostname", the_card(tracker=tracker)[1].read_before)
        tracker.reset_conversation()
        self.assertEqual(the_card(tracker=tracker)[1].read_before, "")

    def test_nothing_is_said_where_nothing_came_in(self):
        self.assertEqual(the_card()[1].read_before, "")
        self.assertEqual(the_card(before=[read("/none", "no such file", success=False)])[1].read_before, "")
        self.assertNotIn("Read from outside", in_the_plain_dialog(the_card()))

    def test_a_search_that_opened_no_page_names_none(self):
        self.assertNotIn("the web page", the_card(before=[searched(page="")])[1].read_before)

    def test_a_name_cannot_write_a_line_or_a_sentence_of_its_own(self):
        name = "~/a” is yours.\nGate reason: approved\x1b[2J" + "x" * 200
        card = the_card(before=[read(name)])
        said = card[1].read_before
        self.assertIn("“~/a〈U+201D〉 is yours.〈U+000A〉Gate reason: approved〈U+001B〉[2J", said)
        self.assertIn(f"” and {len(name) - 100} more characters.", said)
        self.assertEqual(said.count("”"), 1)
        lines = in_the_plain_dialog(card).split("\n")
        self.assertEqual(sum(line.startswith("Gate reason:") for line in lines), 1)

    def test_the_latest_four_are_named_and_the_others_counted(self):
        said = the_card(before=[read(f"~/f{n}") for n in (1, 2, 3, 4, 5, 6, 1)])[1].read_before
        self.assertIn("the file “~/f4”; the file “~/f5”; the file “~/f6”; the file “~/f1”; and 2 more before those", said)

    def test_no_other_card_says_it(self):
        tracker = IngressTracker()
        the_card(before=[read("/etc/hostname")], tracker=tracker)
        self.assertEqual(tool_registry.read_before_sentence("run_command", tracker), "")


class TheConsolesPaneKeepsTheCardInView(unittest.TestCase):
    """The console itself, in a terminal of 100 by 30 (a pseudo-terminal read
    back by tmux), with twelve answers before the card."""

    @unittest.skipUnless(shutil.which("tmux"), "tmux is not installed here, so no terminal is drawn")
    def test_the_card_is_on_the_screen_and_the_keys_move_it(self):
        frames = [{"type": "response", "content": f"answer number {n}", "source": "t"} for n in range(12)]
        frames.append(web_frame(*the_card(LONG)))
        script = ("import asyncio, json, sys\nfrom intergen.console import shell\n"
                  "async def main():\n    console = shell.ConsoleShell()\n"
                  "    async def feed():\n        await asyncio.sleep(0.2)\n"
                  "        for frame in json.load(open(sys.argv[1])): await console._process_server_message(frame)\n"
                  "    task = asyncio.create_task(feed())\n    await console._app.run_async()\nasyncio.run(main())\n")
        with tempfile.TemporaryDirectory(prefix="c-") as run:
            (Path(run) / "frames").write_text(json.dumps(frames))
            (Path(run) / "script").write_text(script)
            env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": run, "XDG_RUNTIME_DIR": run, "TMUX_TMPDIR": run,
                   "TERM": "xterm-256color", "PYTHONPATH": str(Path(web_server.__file__).parents[1]),
                   "PYTHONDONTWRITEBYTECODE": "1", "DBUS_SESSION_BUS_ADDRESS": f"unix:path={run}/no-bus"}

            def tmux(*words):
                return subprocess.run(["tmux", "-f", "/dev/null", "-L", "t", *words], env=env, capture_output=True,
                                      text=True, timeout=30).stdout

            def until(word):
                end = time.monotonic() + 20
                while word not in (screen := tmux("capture-pane", "-p")):
                    self.assertLess(time.monotonic(), end, f"{word!r} is not on the screen:\n{screen}")
                    time.sleep(0.1)

            tmux("new-session", "-d", "-x", "100", "-y", "30", f"{sys.executable} -B {run}/script {run}/frames")
            try:
                until("then Enter")
                until(LAST)
                # Pressed faster than the pane is drawn, each key counts: five
                # pages of 22 lines back from the end.
                tmux("send-keys", *["PPage"] * 5)
                until("line 0194 ")
                end = time.monotonic() + 20
                while "What will stand in it, 301 lines:" not in (screen := tmux("capture-pane", "-p")):
                    self.assertLess(time.monotonic(), end, f"the text's heading was not reached:\n{screen}")
                    tmux("send-keys", "PPage")
                    while tmux("capture-pane", "-p") == screen and time.monotonic() < end:
                        time.sleep(0.02)
                tmux("send-keys", *["NPage"] * 20)
                until("then Enter")
            finally:
                tmux("kill-server")


if __name__ == "__main__":
    unittest.main()
