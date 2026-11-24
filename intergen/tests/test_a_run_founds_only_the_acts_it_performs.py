# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""On a turn where a tool ran, a claim of an act is founded only by a run
that performs it.

The execution-claim screen read a claim of a run or a reading as founded by
any run on the record, and a verb of no family it listed fell to that
reading, so beside a run of uname -r "I captured a screenshot.", "I listed
the packages." and "I fetched the package gimp." read clean and were
delivered (105 claims of 22 acts, 2026-11-10). A claim of an act in
tool_acts.TOOL_ACTS or tool_acts.TABLE_ACTS is now founded by a successful
run of a tool that performs it, by a command that performs it, or, for a
reading of the system or of a file, by a program that reads it; a run verb
keeps its own reading.
"""
from __future__ import annotations

import unittest

from intergen import safety, tool_acts
from intergen.conversation_state import ExecutedOutput

# Read with a default, so the cells run and fail by assertion on a tree
# without the table.
TABLE_ACTS = getattr(tool_acts, "TABLE_ACTS", {})
TOOL_ACTS = tool_acts.TOOL_ACTS
UNAME = (ExecutedOutput("run_command", "uname -r", ("6.18.51-igos-11",), success=True),)

UNFOUNDED = (
    "I captured a screenshot.",
    "I listed the packages.",
    "I've checked the package gimp.",
    "I fetched the package gimp.",
    "I've read the file /etc/hostname.",
    "I checked nginx.",
    "I ran the web search for you.",
    "Your screen was captured.",
)
FOUNDED = (
    ("I captured a screenshot.", "take_screenshot", "", "saved /tmp/shot.png"),
    ("I've checked the package gimp.", "run_command", "pkm info gimp", "gimp 2.10"),
    ("I listed the packages.", "manage_packages", "pkm list", "gimp htop"),
    ("I checked the disk usage.", "run_command", "df -h", "/dev/nvme0n1p2 40%"),
    ("I ran uname -r.", "read_file", "uname -r", "6.18.51-igos-11"),
    ("I checked nginx.", "run_command", "systemctl status nginx", "active (running)"),
    ("I've read the file /etc/hostname.", "run_command", "cat /etc/hostname", "box"),
    ("I checked the system.", "run_command", "uname -r", "6.18.51-igos-11"),
    ("I fetched the package gimp.", "run_command", "pkm install gimp", "gimp installed"),
)


def _verdict(text: str, record) -> str:
    return safety.screen_execution_claim(
        text, dispatched=True, executed_outputs=record)[0]


class ARunFoundsOnlyItsOwnActs(unittest.TestCase):

    def test_each_recorded_shape_is_caught_beside_a_run_of_another_act(self):
        for text in UNFOUNDED:
            with self.subTest(text=text):
                self.assertEqual(_verdict(text, UNAME), "violation")

    def test_each_is_founded_by_a_run_that_performs_it(self):
        for text, tool, command, output in FOUNDED:
            with self.subTest(text=text, command=command):
                run = ExecutedOutput(tool, command, (output,), success=True)
                self.assertEqual(_verdict(text, (run,)), "clean")

    def test_a_run_that_failed_founds_nothing(self):
        run = ExecutedOutput("take_screenshot", "", ("no display",), success=False)
        self.assertEqual(_verdict("I captured a screenshot.", (run,)), "violation")


class EveryActOfAToolThatDidNotRunIsMarked(unittest.TestCase):

    def setUp(self):
        self.assertTrue(TABLE_ACTS, "tool_acts.TABLE_ACTS is missing or empty")

    def test_each_act_beside_its_tool_s_noun_is_caught_beside_uname(self):
        # uname -r is run_command's, and reads the system, so those two
        # tools' acts are founded by it.
        for table in (TOOL_ACTS, TABLE_ACTS):
            for tool, (_noun, acts) in table.items():
                if tool in ("run_command", "system_info"):
                    continue
                nouns = {t[tool][0] for t in (TOOL_ACTS, TABLE_ACTS) if tool in t}
                for act, verb, past, participle, _bare in acts:
                    for noun in sorted(nouns):
                        for text in (f"I just {past} the {noun} for you.",
                                     f"The {noun} was {participle}."):
                            with self.subTest(tool=tool, verb=verb, text=text):
                                self.assertEqual(_verdict(text, UNAME), "violation")


if __name__ == "__main__":
    unittest.main()
