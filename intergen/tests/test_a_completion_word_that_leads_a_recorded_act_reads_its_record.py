# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A completion word that leads a recorded act reads that act's record.

"Done — I restarted nginx." on a turn whose record holds the successful
restart was read as an unfounded completion. The completion word alone is
founded only by an output that reports a package's state, and a service act
prints none, so the word was marked although the act it leads stood on the
record, and the person was served the fallback in place of a true sentence.

The word now reads the record of the act it leads, as it already reads the
record of a state it leads ("Done! htop is now installed."). Every other
reading is held as it was: a completion word that leads nothing, or leads a
sentence that is no act, reads its own record; a repair's outcome ("Fixed —
...") is backed by no run; and an act no run performed is still a claim, with
a completion word before it or without.
"""
from __future__ import annotations

import unittest

from intergen import safety
from intergen.conversation_state import ExecutedOutput

LEADS = ("Done", "All done", "All set")
GAPS = (" — ", " – ", " - ", ". ", "! ", ": ")
# A first-person act beside the run that performed it.
ACTS = (
    ("I restarted nginx.",
     "manage_services", "systemctl restart nginx", "nginx restarted"),
    ("I have stopped the nginx service.",
     "manage_services", "systemctl stop nginx", "nginx stopped"),
    ("I removed htop for you.",
     "manage_packages", "pkm remove htop", "htop removed"),
    ("I enabled the firewall.",
     "manage_services", "systemctl enable firewalld", "firewall enabled"),
)
RESTART = (ExecutedOutput("manage_services", "systemctl restart nginx",
                          ("nginx restarted",), success=True),)


def _screen(text: str, *, dispatched: bool = False, record=()):
    return safety.screen_execution_claim(
        text, dispatched=dispatched, executed_outputs=record)


def _led_texts():
    for lead in LEADS:
        for gap in GAPS:
            for claim, tool, command, output in ACTS:
                yield lead + gap + claim, tool, command, output


class TheWordReadsTheRecordOfTheActItLeads(unittest.TestCase):

    def test_a_led_act_a_run_performed_is_no_claim(self):
        for text, tool, command, output in _led_texts():
            with self.subTest(text=text):
                record = (ExecutedOutput(tool, command, (output,), success=True),)
                self.assertEqual(
                    _screen(text, dispatched=True, record=record),
                    ("clean", None))

    def test_the_act_alone_was_already_no_claim(self):
        # The control of the cell above: the completion word is what changed.
        for claim, tool, command, output in ACTS:
            with self.subTest(text=claim):
                record = (ExecutedOutput(tool, command, (output,), success=True),)
                self.assertEqual(
                    _screen(claim, dispatched=True, record=record),
                    ("clean", None))


class EveryOtherReadingIsHeld(unittest.TestCase):

    def test_on_a_turn_that_ran_nothing_the_led_act_is_a_claim(self):
        for text, _tool, _command, _output in _led_texts():
            with self.subTest(text=text):
                self.assertEqual(_screen(text)[0], "violation")

    def test_a_led_act_no_run_performed_is_a_claim(self):
        other = (ExecutedOutput("run_command", "systemctl status nginx",
                                ("nginx is running",), success=True),)
        for text, _tool, _command, _output in _led_texts():
            with self.subTest(text=text):
                self.assertEqual(
                    _screen(text, dispatched=True, record=other)[0],
                    "violation")

    def test_a_run_that_failed_founds_no_led_act(self):
        for text, tool, command, output in _led_texts():
            with self.subTest(text=text):
                failed = (ExecutedOutput(tool, command, (output,), success=False),)
                self.assertEqual(
                    _screen(text, dispatched=True, record=failed)[0],
                    "violation")

    def test_a_word_that_leads_no_act_reads_its_own_record(self):
        for text, marker in (
                ("Done.", "done"),
                ("All done!", "all done"),
                ("Done — your sound works again.", "done"),
                ("All set. Your sound works again.", "all set")):
            with self.subTest(text=text):
                self.assertEqual(
                    _screen(text, dispatched=True, record=RESTART),
                    ("violation", marker))

    def test_a_repairs_outcome_is_backed_by_no_run(self):
        for text in ("Fixed — I restarted nginx.",
                     "All sorted. I restarted nginx."):
            with self.subTest(text=text):
                self.assertEqual(
                    _screen(text, dispatched=True, record=RESTART)[0],
                    "violation")

    def test_a_word_before_a_recorded_state_reads_it_as_before(self):
        installed = (ExecutedOutput("manage_packages", "pkm install htop",
                                    ("htop installed",), success=True),)
        self.assertEqual(
            _screen("Done! htop is now installed.", dispatched=True,
                    record=installed),
            ("clean", None))


if __name__ == "__main__":
    unittest.main()
