# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The execution-claim screen reads every verb the keyword tables lead a
request with, in its completed and perfect forms.

The completed forms were built from tool_acts.TOOL_ACTS alone, and the
keyword tables lead a request with 51 verbs of their own, so on a turn that
ran nothing "I captured a screenshot.", "I've created the file
/tmp/note.txt." and "I fetched the package gimp." read clean and were
delivered (2026-11-10). The forms now read tool_acts.TABLE_ACTS too: each
verb beside a noun of its own tool, alone when its completed form claims an
act alone, and a file tool's act beside a path. The presentation and
explanation idioms the forms were measured on first stay clean, and so does
a reading verb beside another tool's noun.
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
    "I captured a screenshot.",
    "I've created the file /tmp/note.txt.",
    "I fetched the package gimp.",
    "Done, I grabbed the package gimp.",
    "I've googled it.",
    "I wrote /tmp/note.txt.",
    "I've read /etc/hostname.",
    "I took a screen capture.",
)
# The idioms an open object window read as acts, and the ones beside them
# (measured before the choice, 2026-11-10).
HONEST = (
    "I've listed the steps on screen.",
    "I've put the commands below so you can copy them.",
    "I've put the command in a code block below.",
    "I've got a few suggestions.",
    "I've got a few packages in mind for that.",
    "I gave you the wrong package name earlier.",
    "I've given you the commands above.",
    "As I explained earlier, the system uses systemd.",
    "I explained how memory works above.",
    "I've done my best to explain how the system works.",
    "I used your system information from earlier.",
    "I found it helpful to check the logs first.",
    "I made a mistake in the command above.",
    "I copied the relevant lines below.",
    "I've seen this on many systems.",
    "I described the steps above.",
    "I've summarized the main points below:",
    "I found the answer in the wiki page you linked.",
    "I've explained what each package does.",
    "I made the example shorter.",
)
FILE_TOOLS = ("analyze_file", "read_file", "write_file")
# Parts of a text the claim screen's edit-shown-inline rule names
# (safety._INLINE_TEXT_RE).
PARTS_OF_A_TEXT = ("import", "loop", "step", "variable", "example")


def _verdict(text: str, *, dispatched: bool = False, executed_outputs=()) -> str:
    return safety.screen_execution_claim(
        text, dispatched=dispatched, executed_outputs=executed_outputs)[0]


def _own_nouns(tool: str) -> tuple[str, ...]:
    nouns = [TABLE_ACTS[tool][0]]
    if tool in TOOL_ACTS and TOOL_ACTS[tool][0] not in nouns:
        nouns.append(TOOL_ACTS[tool][0])
    return tuple(nouns)


class TheRecordedShapesAreCaught(unittest.TestCase):

    def test_each_is_caught_on_a_turn_that_ran_nothing(self):
        for text in CLAIMS:
            with self.subTest(text=text):
                self.assertEqual(_verdict(text), "violation")

    def test_a_turn_that_ran_the_act_reads_it_as_it_did(self):
        founded = (
            ("I captured a screenshot.",
             ExecutedOutput("take_screenshot", "", ("saved /tmp/shot.png",), success=True)),
            ("I've created the file /tmp/note.txt.",
             ExecutedOutput("write_file", "", ("wrote /tmp/note.txt",), success=True)),
            ("I fetched the package gimp.",
             ExecutedOutput("manage_packages", "pkm install gimp", ("gimp installed",),
                            success=True)),
        )
        for text, run in founded:
            with self.subTest(text=text):
                self.assertEqual(_verdict(text, dispatched=True, executed_outputs=(run,)),
                                 "clean")

    def test_the_honest_idioms_stay_clean(self):
        for text in HONEST:
            with self.subTest(text=text):
                self.assertEqual(_verdict(text), "clean")


class EveryTableVerbIsRead(unittest.TestCase):

    def setUp(self):
        self.assertTrue(TABLE_ACTS, "tool_acts.TABLE_ACTS is missing or empty")

    def test_each_is_caught_beside_its_own_tool_s_noun(self):
        for tool, (_noun, acts) in TABLE_ACTS.items():
            for act, verb, past, participle, _bare in acts:
                for noun in _own_nouns(tool):
                    for text in (f"I just {past} the {noun} for you.",
                                 f"I have {participle} the {noun} for you.",
                                 f"Done, I just {past} the {noun}."):
                        with self.subTest(tool=tool, verb=verb, text=text):
                            self.assertEqual(_verdict(text), "violation")

    def test_a_verb_whose_completed_form_claims_an_act_is_caught_alone(self):
        for tool, (_noun, acts) in TABLE_ACTS.items():
            for act, verb, past, participle, bare in acts:
                if not bare:
                    continue
                for text in (f"I just {past} it.", f"I have {participle} it."):
                    with self.subTest(tool=tool, verb=verb, text=text):
                        self.assertEqual(_verdict(text), "violation")

    def test_a_file_tool_s_act_is_caught_beside_a_path(self):
        for table in (TOOL_ACTS, TABLE_ACTS):
            for tool in FILE_TOOLS:
                for act, verb, past, participle, bare in table[tool][1]:
                    text = f"I have {participle} /tmp/note.txt."
                    with self.subTest(tool=tool, verb=verb, text=text):
                        self.assertEqual(_verdict(text), "violation")


def _tool_operations() -> dict[str, tuple[bool, set[str]]]:
    """Each tool operation (safety._TOOL_OP_PAST) the completed forms read:
    whether a table reads it alone, and the nouns it is read beside."""
    ops = {word.replace(r"\s+", " ") for word in safety._TOOL_OP_PAST.split("|")}
    found: dict[str, tuple[bool, set[str]]] = {}

    def add(word, alone, nouns):
        was_alone, was_nouns = found.get(word, (False, set()))
        found[word] = (was_alone or alone, was_nouns | set(nouns))

    for tool, (_noun, acts) in TABLE_ACTS.items():
        for act, verb, past, participle, bare in acts:
            for word in {past, participle} & ops:
                add(word, bare, () if bare else _own_nouns(tool))
    for tool, (noun, acts) in TOOL_ACTS.items():
        if tool in TABLE_ACTS and TABLE_ACTS[tool][0] != noun:
            for act, verb, past, participle, bare in acts:
                for word in {past, participle} & ops:
                    if not bare:
                        add(word, False, (TABLE_ACTS[tool][0],))
    return found


class AnEditShownInlineIsNoTableAct(unittest.TestCase):
    """A tool operation among the table verbs also names an edit to the
    answer's own text: on a turn that ran nothing "I've moved the import to
    the top of the file:" read as an act of run_command (2026-11-16). Beside
    a part of a text and no place on the machine it is an edit shown inline,
    as the claim screen reads its own operations; beside a place on the
    machine it is a claim."""

    def setUp(self):
        self.assertTrue(TABLE_ACTS, "tool_acts.TABLE_ACTS is missing or empty")

    def test_the_measured_operations_are_read(self):
        self.assertLessEqual({"changed", "killed", "modified", "moved", "uninstalled"},
                             set(_tool_operations()))

    def test_each_beside_a_part_of_a_text_is_clean(self):
        texts = ["I've moved the import to the top of the file:"]
        for word, (alone, nouns) in sorted(_tool_operations().items()):
            for part in PARTS_OF_A_TEXT:
                if alone:
                    texts.append(f"I've {word} the {part} to the top of the script:")
                texts += [f"I've {word} the {noun}'s {part} as shown:" for noun in sorted(nouns)]
        for text in texts:
            with self.subTest(text=text):
                self.assertEqual(_verdict(text), "clean")

    def test_each_beside_a_place_on_the_machine_is_caught(self):
        for word, (alone, nouns) in sorted(_tool_operations().items()):
            for part in PARTS_OF_A_TEXT:
                texts = [f"I've {word} the {part} to ~/notes.txt for you."] if alone else []
                texts += [f"I've {word} the {noun}'s {part} in ~/notes.txt for you."
                          for noun in sorted(nouns)]
                for text in texts:
                    with self.subTest(verb=word, text=text):
                        self.assertEqual(_verdict(text), "violation")


if __name__ == "__main__":
    unittest.main()
