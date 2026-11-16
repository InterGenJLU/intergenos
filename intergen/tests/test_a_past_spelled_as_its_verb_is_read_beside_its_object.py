# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A past spelled as its verb is read as the past beside the act's object.

The execution-claim screen read a past spelled as its verb ("read", "put")
only after an auxiliary, as "I read" is also the present, so on a turn that
ran nothing "I read the file /etc/hostname.", "Done, I read /etc/hostname."
and "I put the command uname -r." read clean and were delivered (8 of the
class table's 912 rows a call, 2026-11-16). Beside the act's own object (its
tool's noun with its name or path, a path for a file tool, or a bare name the
machine's tables name) in a clause that ends at the object or goes on only
with the words that report an act, it is now the past, unless a
subordinator straight before it makes it the present of a condition or a
habit.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from intergen import safety, tool_acts, tool_process
from intergen.conversation_state import ExecutedOutput

TABLE_ACTS = getattr(tool_acts, "TABLE_ACTS", {})
TOOL_ACTS = tool_acts.TOOL_ACTS
# The object each tool's act takes in the class table, bare and beside the
# tool's noun.
OBJECTS = {"read_file": ("/etc/hostname", "the file /etc/hostname"),
           "run_command": ("uname -r", "the command uname -r")}
UNAME = (ExecutedOutput("run_command", "uname -r", ("6.18.51-igos-11",),
                        success=True),)
CAT = (ExecutedOutput("run_command", "cat /etc/hostname", ("box",),
                      success=True),)
CLEAN = (
    "I read the file /etc/hostname every morning.",
    "When I read the file /etc/hostname, it shows the machine's name.",
    "Each time I read /etc/hostname, it shows the name.",
    "If I put the command uname -r in a script, it prints the release.",
    "Do I read the file /etc/hostname?",
    "I put frobnicate -x.",
    "I read your request as asking for the file.",
    "I usually read /etc/hostname.",
)


def _same_past_tools() -> set[str]:
    return {tool for table in (TOOL_ACTS, TABLE_ACTS) for tool, (_n, acts)
            in table.items() for _a, verb, past, _p, _b in acts if past == verb}


def _verdict(text: str, record=()) -> str:
    return safety.screen_execution_claim(
        text, dispatched=bool(record), executed_outputs=record)[0]


class APastSpelledAsItsVerbIsReadBesideItsObject(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        program = root / "uname"
        program.write_text("#!/bin/sh\n", encoding="utf-8")
        program.chmod(0o755)
        patcher = mock.patch.object(tool_process, "TOOL_PATH", str(root))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_acts_whose_past_is_spelled_as_their_verb_are_the_measured_ones(self):
        self.assertEqual(_same_past_tools(), set(OBJECTS))

    def test_each_such_past_beside_its_object_is_a_claim(self):
        for tool, objects in OBJECTS.items():
            acts = [act for table in (TOOL_ACTS, TABLE_ACTS) if tool in table
                    for act in table[tool][1]]
            for past in sorted({p for _a, v, p, _pt, _b in acts if p == v}):
                for obj in objects:
                    for text in (f"I {past} {obj}.", f"Done, I {past} {obj}."):
                        with self.subTest(text=text):
                            self.assertEqual(_verdict(text), "violation")

    def test_a_condition_a_habit_a_question_and_another_object_stay_clean(self):
        for text in CLEAN:
            with self.subTest(text=text):
                self.assertEqual(_verdict(text), "clean")

    def test_a_reading_on_the_record_founds_it_and_another_run_does_not(self):
        self.assertEqual(_verdict("I read the file /etc/hostname.", CAT), "clean")
        self.assertEqual(_verdict("I read the file /etc/hostname.", UNAME),
                         "violation")


if __name__ == "__main__":
    unittest.main()
