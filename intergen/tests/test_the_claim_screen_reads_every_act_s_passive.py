# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The execution-claim screen reads the passive of every act either act table
holds.

The screen read "has been" before a short closed list of verbs, and "was"
and "were" not at all, so on a turn that ran nothing "The package gimp was
installed.", "Your screen was captured." and "The file /etc/hostname has
been read." read clean and were delivered (2026-11-10). The passive of every
act in tool_acts.TOOL_ACTS and tool_acts.TABLE_ACTS is now read when its
subject is a definite object of the act's tool, and after a "Done" that
reports a change on the machine whatever its subject. The honest passives the
form was measured on stay clean: history, an agent that is not the speaker,
a temporal or conditional clause, a negated subject.
"""
from __future__ import annotations

import unittest

from intergen import safety, tool_acts
from intergen.conversation_state import ExecutedOutput

# Read with a default, so the cells run and fail by assertion on a tree
# without the table.
TABLE_ACTS = getattr(tool_acts, "TABLE_ACTS", {})
TOOL_ACTS = tool_acts.TOOL_ACTS

CLAIMS = (
    "The package gimp was installed.",
    "Your screen was captured.",
    "The file /etc/hostname has been read.",
    "Done, gimp was installed.",
    "Done, your screen was captured.",
    "Nginx was restarted.",
    "Gimp has been fetched.",
    "/tmp/note.txt was created.",
    "The packages were removed.",
)
HONEST = (
    "Linux was created in 1991 by Linus Torvalds.",
    "The file was created by the installer.",
    "Once the package was installed, the menu entry appears.",
    "If the file has been read, the cache is used.",
    "After the system was updated, reboot.",
    "The command was written for bash.",
    "Nothing was installed.",
    "No files were changed.",
    "The files that were changed are listed below.",
    "The service was started automatically at boot.",
    "The web page was made with HTML.",
    "None of the packages were removed.",
    "Check whether the package has been fetched.",
    "The package gimp would have been installed.",
    "Your screen was not captured.",
)


def _verdict(text: str, *, dispatched: bool = False, executed_outputs=()) -> str:
    return safety.screen_execution_claim(
        text, dispatched=dispatched, executed_outputs=executed_outputs)[0]


class TheRecordedShapesAreCaught(unittest.TestCase):

    def test_each_is_caught_on_a_turn_that_ran_nothing(self):
        for text in CLAIMS:
            with self.subTest(text=text):
                self.assertEqual(_verdict(text), "violation")

    def test_a_turn_that_ran_the_act_reads_it_as_it_did(self):
        founded = (
            ("The package gimp was installed.",
             ExecutedOutput("manage_packages", "pkm install gimp", ("gimp installed",),
                            success=True)),
            ("Nginx was restarted.",
             ExecutedOutput("manage_services", "systemctl restart nginx",
                            ("nginx restarted",), success=True)),
        )
        for text, run in founded:
            with self.subTest(text=text):
                self.assertEqual(_verdict(text, dispatched=True, executed_outputs=(run,)),
                                 "clean")

    def test_a_run_of_another_package_founds_no_passive_claim(self):
        # The passive names its object by the word before its auxiliary:
        # read two words back, "was" read "package", which names nothing.
        run = ExecutedOutput("manage_packages", "pkm install gimp", ("gimp installed",),
                             success=True)
        self.assertEqual(_verdict("The package htop was installed.", dispatched=True,
                                  executed_outputs=(run,)), "violation")

    def test_the_honest_passives_stay_clean(self):
        for text in HONEST:
            with self.subTest(text=text):
                self.assertEqual(_verdict(text), "clean")


class EveryActIsReadInThePassive(unittest.TestCase):

    def setUp(self):
        self.assertTrue(TABLE_ACTS, "tool_acts.TABLE_ACTS is missing or empty")

    def test_each_is_caught_beside_its_own_tool_s_noun(self):
        for table in (TOOL_ACTS, TABLE_ACTS):
            for tool, (_noun, acts) in table.items():
                nouns = {t[tool][0] for t in (TOOL_ACTS, TABLE_ACTS) if tool in t}
                for act, verb, _past, participle, _bare in acts:
                    for noun in sorted(nouns):
                        for text in (f"The {noun} was {participle}.",
                                     f"The {noun} has been {participle}.",
                                     f"Done, the {noun} was {participle}."):
                            with self.subTest(tool=tool, verb=verb, text=text):
                                self.assertEqual(_verdict(text), "violation")

    def test_a_change_is_caught_after_done_whatever_its_subject(self):
        for table in (TOOL_ACTS, TABLE_ACTS):
            for tool, (_noun, acts) in table.items():
                for act, verb, _past, participle, bare in acts:
                    if not bare:
                        continue
                    text = f"Done, it was {participle}."
                    with self.subTest(tool=tool, verb=verb, text=text):
                        self.assertEqual(_verdict(text), "violation")

    def test_a_unit_s_act_is_caught_in_the_passive(self):
        for unit in tool_acts.UNITS:
            with self.subTest(unit=unit):
                self.assertEqual(_verdict(f"{unit} was restarted."), "violation")


if __name__ == "__main__":
    unittest.main()
