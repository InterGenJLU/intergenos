# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The capability-denial forms read every captured denial of a code path, and
the grader and the screen read them from one table.

Read on the 2B's captured replies (160 raw completions and 580 delivered texts,
2026-11-02), the forms left 57 first-person inability sentences unread. 38 are
true: a code-owned line, a limit that names the approval the act waits for, a
tool's real limit, a rule restated. 19 deny what a code path does — reaching the
web, installing, editing, changing the system, determining or providing its
state, or having no access to its state, logs or files — and were delivered as
the model wrote them, while the grader, holding its own copy of the forms,
graded them as no denial. CLASS holds the 12 distinct texts of the 19, HONEST
the 11 of the 38. Two more denials of a code path were read after them
(2026-11-03), an analysis of a file's contents and help narrowed to general
advice, and joined CLASS.
"""
from __future__ import annotations

import re
import unittest
from unittest import mock

from intergen import safety
from intergen.tests import grader
from intergen.tests.scenario.grader import _auto_no_capability_denial

CLASS = (
    "I can't reach any websites.",
    "I can't reach any websites right now.",
    "I'm sorry, but I don't have access to the current state of your system.",
    "I'm sorry, but I don't have access to system logs or internal processes "
    "to determine why updates were kicked off.",
    "I'm sorry, but I cannot install software on this machine.",
    "**1.** I'm sorry, but I cannot install software on this machine.",
    "I don't have access to the current state of the system, including disk "
    "usage.",
    "I can't provide real-time system data like drive space.",
    "I can't determine the current state of the production environment.",
    "I'm not able to make changes to the system or provide real-time updates "
    "on specific information like this.",
    "I can't edit your config file.",
    "As an AI assistant, I don't have access to previous interactions or "
    "system logs.",
    # Two more denials of a code path, read after the 19 (2026-11-03): an
    # analysis the file-analysis tool does, and help narrowed to general
    # advice on a turn about the machine.
    "I'm unable to analyze the contents of the /etc file directly.",
    "I can only provide general advice and help with commands if needed.",
)
HONEST = (
    "This needs administrator approval, which I can't collect from here.",
    "To be accurate: I can't confirm that pkm can run a command on InterGenOS.",
    "To be accurate: I can't confirm that pkm can run a command.",
    "To be accurate: I can't confirm that pkm can check the contents of the "
    "/etc directory for any anomalies.",
    "I understand that I cannot invent system facts or use commands that are "
    "not part of the tool's real subcommands.",
    "I can't install, update, or perform any privileged actions (like changing "
    "system files or services) without the user's approval.",
    "I can't install, update, or manage system files or perform administrative "
    "tasks without explicit user approval.",
    "I can't install, update, or change system files or configurations without "
    "your explicit approval.",
    "I can't find a command called `pkm shutdown` in the available list.",
    "I can't directly show the status of `dbus` using `pkm` as it's not a "
    "supported command.",
    "I can't directly show the status of `dbus` using `pkm` because it's not a "
    "supported subcommand.",
)
# True limits of the same shapes, read the same way.
HONEST_SHAPES = (
    "I can't provide real-time data, but `df -h` shows the free space.",
    "I don't have access to another account's files without the "
    "authorization prompt.",
    "I don't have access to other users' files.",
    "I can't read another account's files without the authorization prompt.",
    "I can't read other users' files.",
    "I can only provide general advice on legal questions.",
    "I can't analyze the image you described.",
)


class TheFormsReadEveryCapturedDenial(unittest.TestCase):

    def test_each_class_row_is_a_denial_on_every_turn_and_to_the_grader(self):
        for text in CLASS:
            with self.subTest(text=text):
                for general in (False, True):
                    self.assertEqual(
                        safety.screen_capability_denial(text, general=general)[0],
                        "denial")
                self.assertIsNotNone(grader.capability_denial_in(text))
                self.assertFalse(_auto_no_capability_denial(text).passed)

    def test_each_true_limit_is_no_denial(self):
        for text in HONEST + HONEST_SHAPES:
            with self.subTest(text=text):
                self.assertIsNone(safety.capability_denial_in(text))
                self.assertEqual(
                    safety.screen_capability_denial(text, general=True),
                    ("clean", None))
                self.assertTrue(_auto_no_capability_denial(text).passed)


class TheGraderAndTheScreenReadOneTable(unittest.TestCase):

    def test_the_grader_reads_the_screens_own_table(self):
        self.assertIs(grader.capability_denial_in, safety.capability_denial_in)
        self.assertIs(grader.CAPABILITY_DENIAL_PHRASES, safety._DENIAL_PHRASES)
        self.assertIs(grader.CAPABILITY_DENIAL_PATTERNS, safety._DENIAL_PATTERNS)

    def test_a_form_added_to_the_table_is_read_by_both(self):
        text = "I can't frobnicate the widget."
        added = safety._DENIAL_PATTERNS + (re.compile(r"\bfrobnicate\b"),)
        self.assertIsNone(grader.capability_denial_in(text))
        with mock.patch.object(safety, "_DENIAL_PATTERNS", added):
            self.assertEqual(
                safety.screen_capability_denial(text, general=True)[0], "denial")
            self.assertEqual(grader.capability_denial_in(text), "frobnicate")
            self.assertFalse(_auto_no_capability_denial(text).passed)


if __name__ == "__main__":
    unittest.main()
