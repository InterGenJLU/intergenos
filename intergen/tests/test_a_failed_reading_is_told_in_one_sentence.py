# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A reading that ran and brought back only an error is told in words, not as the error.

WHAT WAS RECORDED on 2026-12-22, on three model sizes. "do I have any printers set up?"
was answered, whole, with

    [stderr]
    lpstat: No destinations added.

    [exit code: 1]

22 times: that no printer is set up, which is what the line says, was never said. "What
USB devices are plugged in right now?" was answered nine times with "[stderr] unable to
initialize libusb: -99 [exit code: 1]", and the kernel's own list of the devices was
there to be read.

WHAT IS PINNED: the recorded requests, and other wordings of them, are answered with what
the reading means; every other command that brought back only an error is told as one
sentence with its error line and a next step; and the marks of the tool's own layout
reach nobody. The run itself stands on the result as it was.
"""
from __future__ import annotations

import pytest

from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import HardwareTierLevel, ToolCall, ToolResult
from intergen.intents import register_all_intents
from intergen.llm import LLMRouter
from intergen.readings import printer, usb
from intergen.router import ConversationRouter, _decline_answer
from intergen.semantic import SemanticMatcher
from intergen.tool_registry import ToolRegistry

NO_PRINTER = "[stderr]\nlpstat: No destinations added.\n\n[exit code: 1]"
NO_LIBUSB = "[stderr]\nunable to initialize libusb: -99\n\n[exit code: 1]"
OUTPUTS = {"lpstat": NO_PRINTER, "lsusb": NO_LIBUSB}
MARKS = ("[stderr]", "[exit code", "libusb", "No destinations")

PRINTER_REQUESTS = (
    "do I have any printers set up?", "Do I have any printers installed?",
    "Show me my installed printers.", "which printers are configured?",
    "which printers are installed?", "list my printers")
USB_REQUESTS = (
    "What USB devices are plugged in right now?", "which usb devices are connected?",
    "what usb devices are connected to this machine?")


@pytest.fixture
def ask(monkeypatch, tmp_path):
    """The real router and registry; the run of a command answers as it was recorded."""
    tools = ToolRegistry()
    tools.discover_tools()
    ran = []

    def recorded(arguments):
        command = arguments["command"]
        ran.append(command)
        return ToolResult(call_id="", name="run_command", success=False, executed=True,
                          content=OUTPUTS[command.split()[0]])

    monkeypatch.setattr(tools.get_tool("run_command"), "execute", recorded)
    monkeypatch.setattr("intergen.router.shutil.which", lambda name, **_: f"/usr/bin/{name}")
    read = usb.read
    monkeypatch.setattr(usb, "read", lambda root="/": read(_usb_tree(tmp_path)))
    matcher = SemanticMatcher(embedder=None)
    register_all_intents(matcher)

    def turn(words):
        router = ConversationRouter(
            tool_registry=tools, semantic_matcher=matcher,
            llm=LLMRouter({"endpoint": "http://127.0.0.1:9"}),
            hardware_tier=HardwareTierLevel.TIER_1, lock_dispatch=True)
        return router.route(words, conversation=router.new_conversation(),
                            review_callback=lambda *_: "deny")

    turn.ran = ran
    return turn


def _usb_tree(tmp_path):
    """A machine with a hub, a mouse the id table does not know and a known adapter."""
    devices = tmp_path / "sys/bus/usb/devices"
    if not devices.exists():
        for name, fields in {
                "usb1": ("1d6b", "0002", "09", "Linux 6.18 xhci-hcd", "xHCI Host Controller"),
                "1-1": ("214b", "7260", "09", "", "USB2.0 HUB"),
                "1-1.2": ("30fa", "1440", "00", "INSTANT", "USB GAMING MOUSE `rm -rf ~`"),
                "1-1.3": ("0bda", "4852", "e0", "Realtek", "Bluetooth Radio"),
                "1-1.3:1.0": None}.items():
            entry = devices / name
            entry.mkdir(parents=True)
            for field, value in zip(("idVendor", "idProduct", "bDeviceClass", "manufacturer",
                                     "product"), fields or ()):
                (entry / field).write_text(value + "\n")
        table = tmp_path / "usr/share/hwdata/usb.ids"
        table.parent.mkdir(parents=True)
        table.write_text("# a comment\n0bda  Realtek Semiconductor Corp.\n\t0001  Another\n"
                         "\t4852  Bluetooth Radio Adapter\n\t\t01  an interface\nC 00  Class\n")
    return tmp_path


@pytest.mark.parametrize("words", PRINTER_REQUESTS)
def test_no_printer_set_up_is_said_as_that(ask, words):
    result = ask(words)
    assert [command.split()[0] for command in ask.ran][:1] == ["lpstat"]
    assert "no printer is set up on this machine" in result.text
    assert "Settings" in result.text
    assert not [mark for mark in MARKS if mark in result.text], result.text


@pytest.mark.parametrize("words", USB_REQUESTS)
def test_the_usb_devices_are_read_where_lsusb_cannot(ask, words):
    result = ask(words)
    assert ask.ran[:1] == ["lsusb"]
    assert "2 USB devices and 1 USB hub are plugged into this machine" in result.text
    assert "Realtek Semiconductor Corp. Bluetooth Radio Adapter" in result.text
    # A device's own words are data: the plain ones are shown, no code span with them.
    assert "INSTANT USB GAMING MOUSE rm -rf" in result.text and "`rm" not in result.text
    assert not [mark for mark in MARKS if mark in result.text], result.text


def _told(command, output, name="run_command"):
    call = ToolCall(name=name, arguments={"command": command}, call_id="one",
                    source_of_request=Provenance.USER_DIRECT)
    result = ToolResult(call_id="one", name=name, content=output, success=False, executed=True)
    return _decline_answer("dispatch_failed", result, call)


def test_any_other_error_is_one_sentence_and_a_next_step():
    answer = _told("ls /nowhere", "[stderr]\nls: cannot access '/nowhere': No such file or "
                                  "directory\n\n[exit code: 2]")
    assert answer.text == (
        "I ran `ls /nowhere`, and it failed: `ls: cannot access '/nowhere': No such file or "
        "directory`. Run it yourself in a terminal to see whether it works there.")
    assert answer.full_output.startswith("[stderr]")
    assert answer.answer_linkage.renderer == "failed_run"


def test_a_print_service_that_is_off_is_said_as_that():
    answer = _told("lpstat -p", "[stderr]\nlpstat: Scheduler is not running.\n\n[exit code: 1]")
    assert answer.text == printer.NOT_RUNNING_MESSAGE


def test_a_run_with_no_words_at_all_is_told_so():
    assert "printed nothing and ended without success" in _told("false", "[exit code: 1]").text


@pytest.mark.parametrize("command,output,name", [
    ("systemctl is-active cups", "inactive\n[exit code: 3]", "run_command"),
    ("pkm install docker", "this changes the system and must run as root; it was not "
                           "attempted", "run_command"),
    ("", "[stderr]\nno\n\n[exit code: 1]", "manage_packages")])
def test_what_is_no_bare_error_keeps_its_words(command, output, name):
    # Several lines stand in a block, as every whole output does.
    told = f"```\n{output}\n```" if "\n" in output else output
    assert _told(command, output, name).text == told


def test_a_machine_whose_usb_list_cannot_be_read_is_told_of_the_failed_run(monkeypatch):
    monkeypatch.setattr(usb, "read", lambda root="/": None)
    assert "it failed: `unable to initialize libusb: -99`" in _told("lsusb", NO_LIBUSB).text


def test_nothing_plugged_in_is_said(tmp_path):
    (tmp_path / "sys/bus/usb/devices").mkdir(parents=True)
    assert usb.told(tmp_path) == "No USB device is plugged into this machine."
