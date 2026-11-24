# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A command a label introduces starts after its label.

THE DEFECT. "please execute this: uname -r" handed the run tool "this:
uname -r": the run grammar read the label as the command's first word, and a
command the label introduced with a contraction ("execute this: echo dont")
moved from refused to run in that form.

THE RULE PINNED HERE. A label that ends in a colon at the command's start
("this:", "this command:", "the following:", "the following command:", "the
command:") names the command after it, which is handed over as typed. The
same words anywhere else, or without the colon, are the command's own.
"""

from __future__ import annotations

from intergen.tests.test_a_typed_command_reaches_the_run_grammar import TypedCommandCase

LABELLED = (
    ("please execute this: uname -r", "uname -r"),
    ("execute this: echo dont", "echo dont"),
    ("run this command: ls -la", "ls -la"),
    ("run the following: df -h", "df -h"),
    ("run the following command: uptime -p", "uptime -p"),
)
NOT_A_LABEL = (
    ("run echo this: that", "echo this: that"),
    ("run ./this.sh", "./this.sh"),
)


class ALabelledCommandStartsAfterItsLabel(TypedCommandCase):
    def test_the_command_starts_after_its_label(self):
        for ask, command in LABELLED:
            with self.subTest(ask=ask):
                self._turn(self._router(), ask)
                self.assertEqual(self.dispatched, [("run_command", {"command": command})])

    def test_the_same_words_elsewhere_are_the_commands_own(self):
        for ask, command in NOT_A_LABEL:
            with self.subTest(ask=ask):
                self._turn(self._router(), ask)
                self.assertEqual(self.dispatched, [("run_command", {"command": command})])
