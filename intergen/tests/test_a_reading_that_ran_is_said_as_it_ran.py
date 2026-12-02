# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A reading of this machine that ran is said as it ran: an empty answer as an
empty answer, a failed read as a failed read; never as a reading this machine
cannot take yet.

When the state screen stops a draft that states what nothing read, the person
gets each subject they asked about with the reading this machine takes for it
(ConversationRouter._stopped_reading, safety._STOPPED_SUBJECTS). A command row
read through _run_fixed_command, which gave None for a command that ran and
exited non-zero, and every None was said as "I can't read them on this machine
yet; that reading is being worked on." Asked "is my printer connected?" on a
machine with no printer added, the person was told that, although lpstat -p -d
ran and answered: it exits 1 there, printing "no system default destination"
and "lpstat: No destinations added." (measured on two machines). The same
sentence stood for every row whose read ran and failed: a command that exited
non-zero, a scheduler that is not running, a reader whose files could not be
read.

Now a command that ran and failed comes back on its own list
(_run_fixed_command's `failures`). The printers' empty answer is said as one:
no printer is set up on this machine, the printers lpstat -e sees on the
network named, and where Settings adds one. Any other failed run is said as a
failed read with its error line; a reader that could not take its reading as a
failed read; each with its next step. A run that never ran, and a probe that
declined, stay as they were.
"""
from __future__ import annotations

import json
import types
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from intergen import net_diagnostics
from intergen import router as router_module
from intergen import safety
from intergen.interfaces.types import HardwareTierLevel, ToolResult
from intergen.tests.test_truth_screens import _model, _model_answers_it, _router, _turn

UNREAD = "on this machine yet; that reading is being worked on"
# What lpstat prints on a machine with no printer added (measured on two
# machines, 2026-12-02), and lpstat -e there: a printer on the network that is
# not added. With the scheduler down (its socket missing), lpstat -p -d prints
# the default line and "lpstat: Scheduler is not running." and exits 1.
NO_DESTINATIONS = ("no system default destination\n", "lpstat: No destinations added.\n", 1)
SEEN = ("EPSON_ET_4800_Series\n", "", 0)
SCHEDULER_DOWN = ("no system default destination\n", "lpstat: Scheduler is not running.\n", 1)
NONE_SEEN = ("", "", 0)
PRINTER = ("printer HP_LaserJet is idle.  enabled since Tue 01 Dec 2026 08:02:11 CST\n"
           "system default destination: HP_LaserJet\n", "", 0)
NO_PRINTER_HERE = ("`lpstat -p -d` shows that no printer is set up on this machine.")
ADD = "In Settings, the Printers page adds a printer."
# The reader's instance: a draft that invents a printer.
INVENTED = "Your printer is an HP LaserJet and it is connected and ready."


def _ran(stdout: str, stderr: str = "", code: int = 0) -> ToolResult:
    """run_command's result for a run that ended with `code`: its stdout, its
    stderr after [stderr], and [exit code: N] (tools/run_command.py)."""
    parts = [stdout] if stdout else []
    if stderr:
        parts.append(f"[stderr]\n{stderr}")
    if code:
        parts.append(f"[exit code: {code}]")
    return ToolResult(call_id="", name="run_command",
                      content="\n".join(parts) if parts else "(no output)",
                      success=code == 0, executed=True)


class _Registry:
    """The registry's execute() on this machine fixed: each command answers as
    `answers` holds it; any other is not started. Records each command."""

    def __init__(self, answers: dict):
        self.answers, self.ran = answers, []

    def execute(self, call, **_kw):
        command = call.arguments.get("command", "")
        self.ran.append(command)
        if command not in self.answers:
            return ToolResult(call_id="", name="run_command", content="This command was not run",
                              success=False, executed=False, outcome="not_started",
                              refusal="not on this machine")
        answer = self.answers[command]
        return answer if isinstance(answer, ToolResult) else _ran(*answer)


def _stopped(question: str, answers: dict, *patches) -> "tuple[str, list[str]]":
    """The stopped reply for `question` on a router whose registry answers
    `answers`, every program on the PATH, with `patches` applied."""
    router = _router(tier=HardwareTierLevel.TIER_1, locked=True)
    registry = _Registry(answers)
    router._tools.execute = registry.execute
    router._da_disk_usage = types.MethodType(
        router_module.ConversationRouter._da_disk_usage, router)
    with mock.patch("intergen.router.shutil.which", side_effect=lambda n: f"/usr/bin/{n}"), \
            mock.patch("intergen.router.glass.emit"):
        for p in patches:
            p.start()
        try:
            draft = "It is fine."
            reply = router._stopped_reply(_turn(user=question), "unread_claim: " + draft, draft)
        finally:
            for p in reversed(patches):
                p.stop()
    return reply, registry.ran


def _exchange(question: str, draft: str, answers: dict, *, locked: bool, route: bool):
    """One whole turn through route(), the console entry: the locked floor's
    model drafts `draft` (every regeneration the same), the native floor's
    streams it and calls no tool; the registry answers `answers`."""
    tier = HardwareTierLevel.TIER_1 if locked else HardwareTierLevel.TIER_2
    router = _router(tier=tier, locked=locked)
    router._llm.chat, _seen = _model(*([draft] * 6))
    if not locked:
        router._llm.stream_with_tools = lambda messages, **_: iter([draft])
    registry = _Registry(answers)
    router._tools.execute = registry.execute
    with _model_answers_it(), \
            mock.patch("intergen.router.shutil.which", side_effect=lambda n: f"/usr/bin/{n}"), \
            mock.patch.object(net_diagnostics, "has_default_route", return_value=route), \
            mock.patch("intergen.router.glass.emit"):
        return router.route(question), registry.ran


class ThePrintersEmptyAnswerIsSaidAsOne(unittest.TestCase):

    def test_the_readers_instance_on_both_floors(self):
        # "is my printer connected?" on a machine with no printer added, the
        # draft inventing one: stopped, and the person is told what lpstat said.
        for locked in (True, False):
            for route in (True, False):
                with self.subTest(floor="locked" if locked else "native", route=route):
                    result, ran = _exchange(
                        "is my printer connected?", INVENTED,
                        {"lpstat -p -d": NO_DESTINATIONS, "lpstat -e": SEEN},
                        locked=locked, route=route)
                    self.assertEqual(result.text, (
                        f"You asked about the printers. {NO_PRINTER_HERE} This machine can see "
                        f"`EPSON_ET_4800_Series` on the network. {ADD}"))
                    self.assertEqual(ran, ["lpstat -p -d", "lpstat -e"])
                    self.assertNotIn(UNREAD, result.text)

    def test_no_printer_seen_on_the_network(self):
        reply, ran = _stopped("is my printer connected?",
                              {"lpstat -p -d": NO_DESTINATIONS, "lpstat -e": NONE_SEEN})
        self.assertEqual(reply, f"You asked about the printers. {NO_PRINTER_HERE} {ADD}")
        self.assertEqual(ran, ["lpstat -p -d", "lpstat -e"])

    def test_the_network_listing_that_does_not_run_is_left_out(self):
        reply, _ran_ = _stopped("is my printer connected?", {"lpstat -p -d": NO_DESTINATIONS})
        self.assertEqual(reply, f"You asked about the printers. {NO_PRINTER_HERE} {ADD}")

    def test_the_names_seen_are_listed_in_their_own_spans(self):
        many = "".join(f"P{i}\n" for i in range(10)) + "bad name\n"
        reply, _ran_ = _stopped("which printers do I have?",
                                {"lpstat -p -d": NO_DESTINATIONS, "lpstat -e": (many, "", 0)})
        shown = ", ".join(f"`P{i}`" for i in range(8))
        self.assertEqual(reply, (f"You asked about the printers. {NO_PRINTER_HERE} This machine "
                                 f"can see {shown} and 3 other printers on the network. {ADD}"))

    def test_a_printer_that_is_set_up_is_shown_as_before(self):
        reply, ran = _stopped("is my printer connected?", {"lpstat -p -d": PRINTER})
        self.assertEqual(reply, ("You asked about the printers. This is what this machine shows "
                                 "right now (`lpstat -p -d`):\n\n```\n" + PRINTER[0].rstrip()
                                 + "\n```"))
        self.assertEqual(ran, ["lpstat -p -d"])


class AFailedReadIsSaidAsOne(unittest.TestCase):

    def test_the_scheduler_not_running(self):
        reply, ran = _stopped("is my printer connected?",
                              {"lpstat -p -d": SCHEDULER_DOWN, "lpstat -e": NONE_SEEN})
        self.assertEqual(reply, (
            "You asked about the printers. I ran `lpstat -p -d` to read them on this machine, "
            "and it failed: `lpstat: Scheduler is not running.` In a terminal, this command "
            "shows them: `lpstat -p -d`"))
        self.assertEqual(ran, ["lpstat -p -d"])

    def test_each_command_row_that_fails(self):
        # Each row read by a command, its run failing in the program's own words.
        cells = (
            ("how much swap is in use?", "free -h", "free: Unable to create meminfo structure",
             "how much swap is in use", "it", "free -h"),
            ("what is the load right now?", "uptime",
             "uptime: Cannot get system uptime: No such file or directory",
             "the load average", "it", "uptime"),
            ("when did this machine last reboot?", "uptime -s",
             "uptime: Cannot get system uptime: No such file or directory",
             "the last reboot", "it", "uptime -s"),
            ("how big is my disk?", "df -h /", "df: /: No such file or directory",
             "the size and free space of the root partition", "it", "df -h /"),
            ("which release is this?", "cat /etc/os-release",
             "cat: /etc/os-release: No such file or directory",
             "which InterGenOS release this is", "it", "cat /etc/os-release"),
        )
        for question, command, error, ack, it, terminal in cells:
            with self.subTest(command=command):
                reply, ran = _stopped(question, {command: ("", error + "\n", 1)})
                self.assertEqual(reply, (
                    f"You asked about {ack}. I ran `{command}` to read {it} on this machine, "
                    f"and it failed: `{error}` In a terminal, this command shows {it}: "
                    f"`{terminal}`"))
                self.assertEqual(ran, [command])

    def test_a_failure_with_no_error_line_names_its_exit(self):
        reply, _ran_ = _stopped("how much swap is in use?", {"free -h": ("", "", 3)})
        self.assertEqual(reply, (
            "You asked about how much swap is in use. I ran `free -h` to read it on this "
            "machine, and it failed: `[exit code: 3]` In a terminal, this command shows it: "
            "`free -h`"))

    def test_a_failed_read_among_several_subjects_is_named(self):
        reply, _ran_ = _stopped("how much swap is in use and is my printer connected?",
                                {"free -h": ("Swap: 0B 0B 0B\n", "", 0),
                                 "lpstat -p -d": SCHEDULER_DOWN})
        self.assertEqual(reply.split("\n\n")[-1], (
            "The printers: I ran `lpstat -p -d` to read them on this machine, and it failed: "
            "`lpstat: Scheduler is not running.` In a terminal, this command shows them: "
            "`lpstat -p -d`"))

    def test_each_reader_that_cannot_take_its_reading(self):
        with TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "efi").mkdir()
            hwmon, thermal = tmp / "hwmon", tmp / "thermal"
            (hwmon / "hwmon0").mkdir(parents=True)
            thermal.mkdir()
            (hwmon / "hwmon0" / "name").write_text("coretemp\n")
            (hwmon / "hwmon0" / "temp1_input").write_text("not-a-number\n")
            (tmp / "advisory.json").mkdir()
            (tmp / "malformed.json").write_text("{not json")
            cells = (
                ("is secure boot on?", "Secure Boot", "it", "`mokutil --sb-state`",
                 "I tried to read it on this machine, and the reading failed.",
                 (mock.patch.object(router_module, "_EFI_DIR", tmp / "efi"),
                  mock.patch.object(router_module, "_read_efi_flag",
                                    side_effect=FileNotFoundError),
                  mock.patch.object(router_module, "_efi_variables_visible",
                                    return_value=False))),
                ("what is the temperature?", "the temperature", "it", "`sensors`",
                 router_module._TEMPERATURE_NOT_READ,
                 (mock.patch.object(router_module, "_HWMON_DIR", hwmon),
                  mock.patch.object(router_module, "_THERMAL_DIR", thermal))),
                ("which ports are open?", "which ports are open", "them", "`ss -tln`",
                 "I tried to read them on this machine, and the reading failed.",
                 (mock.patch.object(router_module, "_PROC_NET", tmp / "no-proc-net"),)),
                ("are there any updates?", "pending updates", "them",
                 "`pkm upgrade --all --dry-run`",
                 "I tried to read them on this machine, and the reading failed.",
                 (mock.patch.object(router_module, "_PKM_ADVISORY", tmp / "advisory.json"),)),
                ("are there any updates?", "pending updates", "them",
                 "`pkm upgrade --all --dry-run`",
                 "I tried to read them on this machine, and the reading failed.",
                 (mock.patch.object(router_module, "_PKM_ADVISORY", tmp / "malformed.json"),)),
            )
            for question, ack, it, terminal, said, patches in cells:
                with self.subTest(question=question, said=said):
                    reply, ran = _stopped(question, {}, *patches)
                    self.assertEqual(reply, (f"You asked about {ack}. {said} In a terminal, "
                                             f"this command shows {it}: {terminal}"))
                    self.assertEqual(ran, [])

    def test_the_space_probe_that_raises(self):
        reply, _ran_ = _stopped("what is using the space on my disk?",
                                {"df -h /": ("Filesystem Size\n/dev/x 1G\n", "", 0)},
                                mock.patch("intergen.disk_usage.answer",
                                           side_effect=OSError(5, "Input/output error")))
        self.assertIn("What is using the space on the root partition: I tried to read it on "
                      "this machine, and the reading failed. In a terminal, this command shows "
                      "it: `sudo du -xh -d1 /`", reply)
        self.assertNotIn(UNREAD, reply)


class WhatNeverRanStaysUnread(unittest.TestCase):

    def test_a_command_that_was_not_started(self):
        reply, ran = _stopped("is my printer connected?", {})
        self.assertEqual(reply, (
            "You asked about the printers. I can't read them on this machine yet; that reading "
            "is being worked on. In a terminal, this command shows them: `lpstat -p -d`"))
        self.assertEqual(ran, ["lpstat -p -d"])

    def test_a_probe_that_declines_another_place(self):
        reply, _ran_ = _stopped("what is using the space on my other laptop?",
                                {"df -h /": ("Filesystem Size\n/dev/x 1G\n", "", 0)})
        self.assertNotIn("the reading failed", reply)

    def test_the_empty_answers_the_readers_already_say(self):
        with TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "net").mkdir()
            for name in ("tcp", "tcp6", "udp", "udp6"):
                (tmp / "net" / name).write_text("  sl  local_address\n")
            (tmp / "adv.json").write_text(json.dumps(
                {"count": 0, "packages": [], "checked_at": 1764662400}))
            cells = (
                ("which ports are open?",
                 "Nothing on this machine is listening for network connections right now.",
                 mock.patch.object(router_module, "_PROC_NET", tmp / "net")),
                ("are there any updates?", "No updates were pending at the last update check",
                 mock.patch.object(router_module, "_PKM_ADVISORY", tmp / "adv.json")),
                ("is secure boot on?", "Secure Boot doesn't apply here",
                 mock.patch.object(router_module, "_EFI_DIR", tmp / "no-efi")),
            )
            for question, said, patch in cells:
                with self.subTest(question=question):
                    reply, _ran_ = _stopped(question, {}, patch)
                    self.assertIn(said, reply)
                    self.assertNotIn("failed", reply)


class TheFixedCommandKeepsWhatRanAndFailed(unittest.TestCase):

    def _router(self, result):
        router = _router(tier=HardwareTierLevel.TIER_1, locked=True)
        router._tools.execute = lambda call, **_kw: result
        return router

    def test_a_run_that_failed_is_on_the_list_and_returns_none(self):
        failures: "list[str]" = []
        router = self._router(_ran(*NO_DESTINATIONS))
        self.assertIsNone(router._run_fixed_command("lpstat -p -d", failures=failures))
        self.assertEqual(failures, [_ran(*NO_DESTINATIONS).content])

    def test_a_run_that_succeeded_is_not(self):
        failures: "list[str]" = []
        router = self._router(_ran(*PRINTER))
        self.assertEqual(router._run_fixed_command("lpstat -p -d", failures=failures),
                         _ran(*PRINTER).content)
        self.assertEqual(failures, [])

    def test_a_run_that_never_ran_is_not(self):
        for result in (
                ToolResult(call_id="", name="run_command", content="not run", success=False,
                           executed=False, outcome="not_started", refusal="refused"),
                ToolResult(call_id="", name="run_command", content="blocked", success=False,
                           blocked=True)):
            with self.subTest(result=result.content):
                failures: "list[str]" = []
                self.assertIsNone(self._router(result)._run_fixed_command(
                    "lpstat -p -d", failures=failures))
                self.assertEqual(failures, [])

    def test_keep_failed_still_returns_the_output(self):
        failures: "list[str]" = []
        router = self._router(_ran(*NO_DESTINATIONS))
        self.assertEqual(router._run_fixed_command("lpstat -p -d", keep_failed=True,
                                                   failures=failures),
                         _ran(*NO_DESTINATIONS).content)
        self.assertEqual(failures, [_ran(*NO_DESTINATIONS).content])

    def test_the_network_listing_is_read_only_on_the_auto_tier(self):
        self.assertEqual(safety.classify_command("lpstat -e"), router_module.SafetyTier.AUTO)


class TheWordsAreInTheOneTable(unittest.TestCase):

    def test_every_new_sentence_is_a_row_of_the_table(self):
        words = safety.STOPPED_REPLY_WORDS
        for key in ("read_failed", "run_failed", "no_printer", "printers_seen",
                    "printers_other", "printers_others", "add_printer"):
            with self.subTest(key=key):
                self.assertIn(key, words)
        self.assertEqual([p for p in safety._REBUFF_PHRASES
                          if any(p in w.lower() for w in words.values())], [])


if __name__ == "__main__":
    unittest.main()
