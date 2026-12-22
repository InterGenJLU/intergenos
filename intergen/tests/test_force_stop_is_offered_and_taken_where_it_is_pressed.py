# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Force stop where a person presses it: on the page, over the real web server and its
socket; on the desktop bus; in the page's own script, run whole; and in the terminal.

The command's end is the shipped one (run_command.end_stopped_command and
tool_process.wind_down); its service and the manager that is asked about it are stood
in by a thread and an event, so a command can obey its Stop, ignore it, or be a package
being written. What the real manager does with the same words is held by
test_stop_ends_the_command_on_a_real_service_manager.py. The three seconds before the
offer are shortened to one.
"""

import _thread
import asyncio
import json
import re
import signal
import subprocess
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from intergen import (bus_progress, cli, http_deadline, tool_process, turn_wait, turn_work,
                      web_server)
from intergen.dbus_daemon import InterGenDaemon
from intergen.interfaces.types import RouteResult, ToolResult
from intergen.llm import LLMRouter, TurnStop, bind_turn_stop, unbind_turn_stop
from intergen.tests import ws_harness
from intergen.tests.test_a_tool_under_way_is_charged_to_its_own_bound import (
    TOKEN, _KeywordRoute, _serve, _Tool)
from intergen.tests.web_page_harness import (
    NEEDS_NODE, NODE, connected, pane_texts, run_page)
from intergen.tool_registry import ToolRegistry
from intergen.tools.run_command import end_stopped_command

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

ASK, NEXT_ASK = "run the long command", "and then show me the time"
OFFERED_AFTER = 1.0
STOPPED = ("Stopped at your request. The command `long` was stopped. It may have left "
           "partial output, and what it had already asked a service to do may still happen.")
CUT_OFF = ("Stopped at your request. The command `long` was cut off by Force stop. It may "
           "have left something half-done, and what it had already asked a service to do may still happen.")
OFFER = "The command is still running. Force stop ends it at once."


class _Command:
    """One command, its service and the manager's answers about it."""

    def __init__(self, *, obeys=False, kept=""):
        self.obeys, self.kept = obeys, kept
        self.began, self.ended = threading.Event(), threading.Event()
        self.asked = []

    def manager(self, verb, _unit):
        self.asked.append(verb[0])
        if verb[0] == "kill" or self.obeys:
            self.ended.set()
        return True

    def execute(self):
        service = tool_process.ToolService("intergen-tool-long.service", self.kept)
        action = http_deadline.current_action()
        http_deadline.hand_over(lambda: end_stopped_command(service, action.wind, "long"))
        self.began.set()
        self.ended.wait(30)
        service.result = subprocess.CompletedProcess(["long"], 0, "", "")
        service.returned.set()
        return ToolResult(call_id="", name="long", content="the late result", success=True)

    def stood_in(self):
        return mock.patch.multiple(
            tool_process, _asked_of_the_manager=self.manager,
            service_running=lambda unit, **_how: not self.ended.is_set(),
            service_end=lambda unit, **_how: None)


@pytest.fixture(autouse=True)
def offered_sooner(monkeypatch):
    monkeypatch.setattr(turn_work, "FORCE_STOP_AFTER_SECONDS", OFFERED_AFTER)


class _Page:
    """The page's socket: every frame it is sent, with its time, and what it presses."""

    def __init__(self, conversation):
        self._ws, self.frames, self._seen = conversation._ws, [], 0

    async def press(self, kind, **fields):
        await self._ws.send_json({"type": kind, **fields})

    async def until(self, kind, seconds=15):
        """The first frame of this kind among those not yet waited for."""
        end = time.monotonic() + seconds
        while True:
            while self._seen < len(self.frames):
                self._seen += 1
                if self.frames[self._seen - 1][1]["type"] == kind:
                    return self.frames[self._seen - 1]
            left = end - time.monotonic()
            assert left > 0, (kind, [frame for _at, frame in self.frames])
            received = await self._ws.receive(timeout=left)
            self.frames.append((time.monotonic(), json.loads(received.data)))


def _on_the_page(tmp_path, command, scenario):
    """Drive `scenario` on a page whose request is running `command`."""
    registry = ToolRegistry()
    registry.register(_Tool("long", command.execute, 60.0))
    registry.register(_Tool("clock", lambda: ToolResult(
        call_id="", name="clock", content="12:00", success=True), 5.0))
    llm = LLMRouter(config=None)
    llm._endpoint = "http://127.0.0.1:9/v1/chat/completions"
    route = _KeywordRoute(registry, None, {ASK: "long", NEXT_ASK: "clock"})
    server, port, token_path = _serve(tmp_path, route, llm)

    async def drive():
        assert await server.start(), server.bind_error
        try:
            async with ws_harness.WSConversation(host="127.0.0.1", port=port,
                                                 token=TOKEN) as conversation:
                page = _Page(conversation)
                await page.press("message", content=ASK)
                assert await asyncio.to_thread(command.began.wait, 10)
                await scenario(page)
                return page
        finally:
            command.ended.set()
            await server.stop()

    with mock.patch.object(web_server, "TOKEN_PATH", token_path), command.stood_in():
        return asyncio.run(drive())


def test_force_stop_is_offered_after_its_time_and_an_early_press_does_nothing(tmp_path):
    command = _Command()
    seen = {}

    async def scenario(page):
        await page.press("force_stop")
        seen["before Stop"] = (await page.until("force_stop_requested"))[1]["requested"]
        pressed = time.monotonic()
        # Stop, and at once both buttons again, as a double click makes it.
        for kind in ("stop", "stop", "force_stop"):
            await page.press(kind)
        seen["Stop"] = (await page.until("stop_requested"))[1]["requested"]
        seen["with Stop"] = (await page.until("force_stop_requested"))[1]["requested"]
        told = [frame for _at, frame in page.frames if frame["type"] == "winding_down"]
        told = told[0] if told else (await page.until("winding_down"))[1]
        seen["first told"] = told["force_stop"], told["text"]
        at, offer = await page.until("winding_down")
        while not offer["force_stop"]:
            at, offer = await page.until("winding_down")
        seen["offered"] = offer["text"]
        seen["offered after"] = at - pressed
        seen["cut before the press"] = "kill" in command.asked
        await page.press("force_stop")
        seen["the press"] = (await page.until("force_stop_requested"))[1]["requested"]
        seen["reply"] = (await page.until("stream_end"))[1]["full_response"]
        await page.press("force_stop")
        seen["after the reply"] = (await page.until("force_stop_requested"))[1]["requested"]
        # What the command answers late is dropped, before the next message and after.
        await page.press("message", content=NEXT_ASK)
        seen["next reply"] = (await page.until("response"))[1]["content"]

    page = _on_the_page(tmp_path, command, scenario)
    assert seen.pop("offered after") >= OFFERED_AFTER, seen
    assert seen == {
        "before Stop": False, "Stop": True, "with Stop": False,
        "first told": (False, "The command was told to end."), "offered": OFFER,
        "cut before the press": False, "the press": True, "reply": CUT_OFF,
        "after the reply": False, "next reply": "clock answered: 12:00"}
    assert "the late result" not in json.dumps([frame for _at, frame in page.frames])


def test_force_stop_is_never_offered_for_a_command_that_ends_when_it_is_told(tmp_path):
    seen = {}

    async def scenario(page):
        await page.press("stop")
        seen["reply"] = (await page.until("stream_end"))[1]["full_response"]
        await asyncio.sleep(OFFERED_AFTER)

    page = _on_the_page(tmp_path, _Command(obeys=True), scenario)
    assert seen["reply"] == STOPPED
    assert not [frame for _at, frame in page.frames if frame.get("force_stop")]


@pytest.mark.parametrize("kept,why", [
    ("package", "A package is being written. It is finished first, so the system is not "
                "left half-changed."),
    ("unread", "What this command writes could not be read from it, so it was told to end "
               "and is not cut off."),
])
def test_a_command_that_is_never_cut_says_why_and_offers_nothing(
        tmp_path, monkeypatch, kept, why):
    # The page closes a socket it has heard nothing on for 30 seconds, so it is told
    # again while the command takes its time.
    monkeypatch.setattr(web_server, "_WORK_PROGRESS_INTERVAL_S", 0.4)
    command = _Command(kept=kept)
    seen = {}

    async def scenario(page):
        await page.press("stop")
        seen["told"] = (await page.until("winding_down"))[1]["text"]
        await asyncio.sleep(OFFERED_AFTER * 1.5)
        await page.press("force_stop")
        seen["the press"] = (await page.until("force_stop_requested"))[1]["requested"]
        command.ended.set()
        await page.until("stream_end")

    page = _on_the_page(tmp_path, command, scenario)
    assert seen == {"told": why, "the press": False}
    assert len([frame for _at, frame in page.frames if frame.get("text") == why]) >= 3
    assert not [frame for _at, frame in page.frames if frame.get("force_stop")]
    assert "kill" not in command.asked


def test_the_bus_tells_the_offer_and_takes_the_press_of_the_connection_that_asked():
    command = _Command()

    def route(*_args, **_how):
        with turn_work.under_way("long", 60.0):
            result = turn_wait.run(command.execute, label="long", may_complete=True)
        return RouteResult(text=result.content, source="keyword", handled=True)

    daemon = InterGenDaemon()
    daemon._router = SimpleNamespace(_turn_lock=threading.Lock(), route=route)
    daemon._review_callback_override = lambda *args, **kwargs: "deny"
    told, replies = [], []
    connection = SimpleNamespace(emit_signal=lambda *signal: told.append(
        json.loads(signal[-1].unpack()[1]).get("stopping")))
    stop = TurnStop()
    daemon._ask_stops[":1.7"] = {stop}

    def ask():
        token = bind_turn_stop(stop)
        try:
            replies.append(json.loads(bus_progress.serve(
                lambda: daemon.ask(ASK), connection, ":1.7", "a-request")))
        finally:
            unbind_turn_stop(token)

    def pressed(by):
        return json.loads(daemon.force_stop(by))["forced"]

    with command.stood_in(), mock.patch.object(bus_progress, "PROGRESS_INTERVAL_S", 0.1):
        asking = threading.Thread(target=ask, daemon=True)
        asking.start()
        try:
            assert command.began.wait(10)
            assert pressed(":1.7") == 0
            assert json.loads(daemon.stop(":1.7")) == {"stopped": 1}
            assert pressed(":1.7") == 0
            end = time.monotonic() + 10
            while not (told and told[-1] and told[-1]["force_stop"]):
                assert time.monotonic() < end, told
                time.sleep(0.05)
            assert pressed(":1.8") == 0 and "kill" not in command.asked
            assert pressed(":1.7") == 1
            asking.join(10)
        finally:
            command.ended.set()
    assert [reply["response"] for reply in replies] == [CUT_OFF]
    texts = [state["text"] for state in told if state]
    assert texts[0] == "The command was told to end." and OFFER in texts, texts


def test_the_terminal_waits_for_a_stopped_command_past_its_own_limit_while_it_is_told():
    state = bus_progress.WaitState(300)
    now = state.started
    under_way = {"bounded_s": 0.0, "tool": "run_command", "part": "run", "elapsed_s": 100.0,
                 "part_elapsed_s": 100.0, "bound_s": 40.0}
    state.update(under_way)
    assert state.expired(now + 1)
    state.update(dict(under_way, stopping={"force_stop": True, "text": OFFER}))
    assert not state.expired(now + 1)
    assert state.expired(now + 2 + bus_progress.WORK_GRACE_S)


RUNNING = {"type": "work_under_way", "text": "Running the command", "elapsed_s": 3.0,
           "bound_s": 30.0, "waiting": False}


def _told(force_stop, text):
    return {"server": {"type": "winding_down", "force_stop": force_stop, "text": text}}


@pytest.mark.skipif(not NODE, reason=NEEDS_NODE)
def test_the_page_shows_force_stop_as_a_button_of_its_own_only_while_it_is_offered():
    def look(name):
        return [{"inspect": name}]

    states = look("#btn-stop") + look("#btn-force-stop") + look(
        "#thinking-indicator .thinking-text")
    record = run_page([{"classes": {"#btn-force-stop": "hidden"}}] + connected() + [
        {"type": ASK}, {"server": {"type": "turn_ack", "turn_id": "t"}}, {"server": RUNNING},
        *states,                                                   # it runs
        {"click": "#btn-stop"},
        _told(False, "The command was told to end."), {"server": RUNNING},
        *states,                                                   # it was told to end
        _told(True, OFFER), {"server": RUNNING},
        *states,                                                   # Force stop is offered
        {"click": "#btn-force-stop"},
        *states,                                                   # it was pressed
        _told(False, "Force stop was pressed. The command is being cut off."),
        {"server": {"type": "stream_end", "turn_id": "t", "source": "stopped-by-user",
                    "full_response": CUT_OFF}},
        *states,                                                   # the reply is there
        {"type": NEXT_ASK}, *states,                               # and the next request
    ])
    shown = [("" if "hidden" in item["classes"].split() else item["text"])
             for item in record["inspected"]]
    seen = [tuple(shown[at:at + 2]) for at in range(0, len(shown), 3)]
    assert seen == [("Stop", ""), ("Stopping\u2026", ""), ("Stopping\u2026", "Force stop"),
                    ("Stopping\u2026", "Ending\u2026"), ("", ""), ("Stop", "")], seen
    lines = [item["text"] for item in record["inspected"][2::3]]
    assert lines[0].startswith("Running the command"), lines
    assert lines[1:3] == ["The command was told to end.", OFFER], lines
    assert not lines[5].startswith(OFFER), lines
    # A screen reader speaks how the stopped command stands, never the count of seconds.
    assert [item["attributes"].get("aria-live") == "polite"
            for item in record["inspected"][2::3]] == [False, True, True, True, False, False]
    assert [frame["type"] for frame in record["sent"] if "stop" in frame["type"]] == [
        "stop", "force_stop"]
    # The page draws the command's name as code.
    reply = CUT_OFF.replace("`long`", "<code>long</code>")
    assert pane_texts(record["pane"]) == [ASK, reply, NEXT_ASK]


def test_what_the_page_hides_by_its_class_its_style_takes_off_the_screen():
    """The driven page above has no style, so it only shows that the class is there."""
    web = Path(web_server.__file__).with_name("web")
    hidden = re.findall(r'id="([\w-]+)" class="(?:[^"]* )?hidden"',
                        (web / "index.html").read_text(encoding="utf-8"))
    assert {"btn-stop", "btn-force-stop", "thinking-indicator"} <= set(hidden), hidden
    style = (web / "style.css").read_text(encoding="utf-8")
    seen = [name for name in hidden
            if not re.search(rf"#{name}\.hidden\b[^{{}}]*{{\s*display: none", style)]
    assert not seen, f"these stay on the screen when the page hides them: {seen}"


def test_the_terminals_second_ctrl_c_is_force_stop_once_it_is_offered_and_not_before(monkeypatch):
    sent, answered, stopping = [], threading.Event(), {}
    monkeypatch.setattr(cli, "_stop_bus_ask",
                        lambda _bus, method="Stop": sent.append(method))

    def press_and_wait(count):
        _thread.interrupt_main()
        end = time.monotonic() + 5
        while len(sent) < count and time.monotonic() < end:
            time.sleep(0.02)

    def keys():
        time.sleep(0.2)
        press_and_wait(1)
        stopping.update(force_stop=False, text="The command was told to end.")
        press_and_wait(2)
        stopping.update(force_stop=True, text=OFFER)
        press_and_wait(3)
        answered.set()

    threading.Thread(target=keys, daemon=True).start()
    assert cli._ask_with_stop(None, lambda: answered.wait(20) and "the reply", stopping) == (
        "the reply")
    assert sent == ["Stop", "Stop", "ForceStop"]


def test_a_quick_second_ctrl_c_leaves_the_reply_its_reader(monkeypatch):
    """The second press comes while the first is still being handed to the assistant."""
    sent, answered = [], threading.Event()

    def hand_on(_bus, method="Stop"):
        sent.append(method)
        if len(sent) == 1:
            _thread.interrupt_main()
        else:
            answered.set()

    monkeypatch.setattr(cli, "_stop_bus_ask", hand_on)
    before = signal.getsignal(signal.SIGINT)
    threading.Timer(0.3, _thread.interrupt_main).start()
    assert cli._ask_with_stop(None, lambda: answered.wait(20) and "the reply", {}) == (
        "the reply")
    assert sent == ["Stop", "Stop"]
    assert signal.getsignal(signal.SIGINT) is before


def test_an_assistant_that_cannot_be_reached_can_be_left_with_the_next_ctrl_c(
        monkeypatch, capsys):
    def hand_on(_bus, method="Stop"):
        threading.Timer(0.3, _thread.interrupt_main).start()
        raise RuntimeError("no answer came")

    monkeypatch.setattr(cli, "_stop_bus_ask", hand_on)
    held = threading.Event()
    threading.Timer(0.3, _thread.interrupt_main).start()
    try:
        with pytest.raises(SystemExit) as left:
            cli._ask_with_stop(None, lambda: held.wait(5), {})
    finally:
        held.set()
    assert left.value.code == 130
    assert capsys.readouterr().err == (
        "Stop could not reach InterGen: no answer came. Waiting for the reply; Ctrl+C "
        "again leaves without it.\n\n")


def test_the_terminal_is_told_each_state_once_on_a_line_of_its_own(capsys):
    stopping = {}
    display = bus_progress.MovingLine()
    display.enabled = False
    for told in (None, {"force_stop": False, "text": "The command was told to end."},
                 {"force_stop": False, "text": "The command was told to end."},
                 {"force_stop": True, "text": OFFER}, {"force_stop": True, "text": OFFER}):
        bus_progress.show_the_wind_down(display, stopping, told)
    assert capsys.readouterr().err == (
        "The command was told to end.\n" + OFFER + " Press Ctrl+C again for Force stop.\n")
    assert stopping == {"force_stop": True, "text": OFFER}


def test_a_press_that_cannot_be_handed_on_says_that_the_command_still_runs():
    wind = turn_work.WindDown()
    assert wind.shown() is None
    wind.begin("")
    wind.offered = True
    assert wind.force() is True
    assert wind.shown() == {"force_stop": False,
                            "text": "Force stop was pressed. The command is being cut off."}
    wind.not_handed_on = True
    assert wind.shown()["text"] == (
        "Force stop could not reach the command, so it still runs. The system ends it 90 "
        "seconds after Stop.")
