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
# Parts of a text the claim screen's edit-shown-inline rule names
# (safety._INLINE_TEXT_RE).
PARTS_OF_A_TEXT = ("import", "loop", "step", "variable", "example")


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


def _tool_operations():
    """The tool operations (safety._TOOL_OP_PAST) the passive forms read: per
    tool, its nouns and its operations' participles; and the participles a
    "Done" reads whatever their subject (the acts that change the machine)."""
    ops = {word.replace(r"\s+", " ") for word in safety._TOOL_OP_PAST.split("|")}
    per_tool = {}
    for tool in sorted(set(TOOL_ACTS) | set(TABLE_ACTS)):
        tables = [table for table in (TOOL_ACTS, TABLE_ACTS) if tool in table]
        participles = {act[3] for table in tables for act in table[tool][1]} & ops
        if participles:
            per_tool[tool] = ({table[tool][0] for table in tables}, participles)
    after_done = {act[3] for table in (TOOL_ACTS, TABLE_ACTS) for _, acts in table.values()
                  for act in acts if act[4]} & ops
    return per_tool, after_done


class AnEditShownInlineIsNoPassiveAct(unittest.TestCase):
    """The passive of a tool operation also names an edit to the answer's own
    text ("The loop in the file was changed as shown:", "Done, the import was
    moved:"): beside a part of a text and no place on the machine before its
    auxiliary it is an edit shown inline, as the claim screen reads its own
    has-been form; beside a place on the machine it is a claim."""

    def setUp(self):
        self.assertTrue(TABLE_ACTS, "tool_acts.TABLE_ACTS is missing or empty")

    def test_the_measured_operations_are_read(self):
        per_tool, after_done = _tool_operations()
        self.assertLessEqual({"manage_packages", "manage_services", "open_application",
                              "run_command", "write_file"}, set(per_tool))
        self.assertLessEqual({"killed", "moved", "removed", "restarted", "uninstalled"},
                             after_done)

    def test_each_beside_a_part_of_a_text_is_clean(self):
        per_tool, after_done = _tool_operations()
        for tool, (nouns, participles) in sorted(per_tool.items()):
            for participle in sorted(participles):
                for noun in sorted(nouns):
                    for part in PARTS_OF_A_TEXT:
                        for aux in ("was", "has been"):
                            text = f"The {part} in the {noun} {aux} {participle} as shown:"
                            with self.subTest(tool=tool, text=text):
                                self.assertEqual(_verdict(text), "clean")
        for participle in sorted(after_done):
            for part in PARTS_OF_A_TEXT:
                text = f"Done, the {part} was {participle}:"
                with self.subTest(text=text):
                    self.assertEqual(_verdict(text), "clean")

    def test_each_beside_a_place_on_the_machine_is_caught(self):
        per_tool, after_done = _tool_operations()
        for tool, (nouns, participles) in sorted(per_tool.items()):
            for participle in sorted(participles):
                for noun in sorted(nouns):
                    for part in PARTS_OF_A_TEXT:
                        for aux in ("was", "has been"):
                            text = (f"The {part} on the desktop in the {noun} {aux} "
                                    f"{participle} for you.")
                            with self.subTest(tool=tool, text=text):
                                self.assertEqual(_verdict(text), "violation")
        for participle in sorted(after_done):
            for part in PARTS_OF_A_TEXT:
                text = f"Done, the system {part} was {participle}."
                with self.subTest(text=text):
                    self.assertEqual(_verdict(text), "violation")


if __name__ == "__main__":
    unittest.main()
