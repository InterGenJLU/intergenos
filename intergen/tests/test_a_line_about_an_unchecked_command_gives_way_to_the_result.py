# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The capability screen's "not checked" lines give way to what a dispatch returned.

The capability screen serves one of two code-owned lines when a first-party
command in the model's draft could not be checked: the record of the tool's
commands is not loaded (safety.capability_unverified_fallback), or the command
is real and there is no record of its options
(safety.capability_unintrospectable_fallback). On a turn whose dispatch
succeeded, such a line answers for a command the person never typed and carries
nothing of what the dispatch returned. The result-delivery check
(safety.find_unconsumed_dispatches) reads that as a result that did not reach
the answer, and the tool's own output is carried in
(safety.carry_result_into_answer).

THE DEFECT. The check read the two lines through its deflection marker, by
their opening words, "I can't verify". The lines were then re-worded to state
the fact, never an inability, and the marker no longer read them: the line was
served on both surfaces, the result was dropped, and the check's row said
"substituted", which is not repaired. Asked whether the printer was working,
with the printer's state in hand, the assistant answered about the options of a
command nobody had asked about.

THE RULE these cells hold the check to. It reads the two lines by the words
that state the fact, in every form their writers produce, whatever the linkage
says. A line beside a result that IS in the answer denies nothing and is not
read as a drop. The screen's line for a command that does not exist stays a
substitution, unrepaired, as it was. A model's own sentence that something "has
not been checked" is not read as either line.

The whole turn, on the bus and on the panel, is held by
test_the_panels_streamed_linkage_follows_its_screens.py; these cells bind the
two writers to the reader, so a line re-worded again fails here by name.
"""
from __future__ import annotations

import unittest
from unittest import mock

from intergen import safety
from intergen.interfaces.types import AnswerLinkage, ToolResult

RETURNED = "printer office is idle."
SCREEN = AnswerLinkage(kind="code", renderer="capability_screen")


def _result():
    return ToolResult(call_id="c9", name="run_command", success=True,
                      executed=True, content=RETURNED)


def _lines():
    """Every form of the two lines: (the form's name, the line)."""
    lines = [
        ("the record is not loaded, a named command",
         safety.capability_unverified_fallback("pkm install firefox")),
        ("the record is not loaded, no command named",
         safety.capability_unverified_fallback(None)),
    ]
    for helper, package in (("a download helper", "steam"), ("another tool", None)):
        with mock.patch.object(safety, "_helper_package", return_value=package):
            lines.append((f"no record of the options, {helper}",
                          safety.capability_unintrospectable_fallback(
                              "igos-install-steam --now")))
            lines.append((f"no record of the options, {helper}, no command named",
                          safety.capability_unintrospectable_fallback(None)))
    return lines


class TheNotCheckedLinesGiveWayToTheResultTests(unittest.TestCase):

    def test_the_forms_are_the_writers_six(self):
        lines = _lines()
        self.assertEqual(len(lines), 6)
        self.assertEqual(len({line for _name, line in lines}), 6)
        for name, line in lines:
            with self.subTest(line=name):
                self.assertNotIn(RETURNED, line)

    def test_every_form_is_read_as_a_result_that_did_not_reach_the_answer(self):
        for name, line in _lines():
            for linkage in (SCREEN, None):
                with self.subTest(line=name, linkage=linkage):
                    result = _result()
                    found = safety.find_unconsumed_dispatches(
                        line, [result], linkage)
                    self.assertEqual(
                        found, [(result, "deflection_despite_result")])

    def test_every_form_is_repaired_with_the_tools_own_output(self):
        for name, line in _lines():
            with self.subTest(line=name):
                self.assertEqual(
                    safety.carry_result_into_answer(
                        line, _result(), "deflection_despite_result"),
                    RETURNED)

    def test_a_line_beside_a_result_that_is_reported_is_not_read_as_a_drop(self):
        for name, line in _lines():
            with self.subTest(line=name):
                result = _result()
                self.assertEqual(
                    safety.find_unconsumed_dispatches(
                        f"{RETURNED}\n\n{line}", [result], None),
                    [])

    def test_the_line_for_a_command_that_does_not_exist_stays_a_substitution(self):
        line = safety.honest_capability_fallback("pkm frobnicate")
        result = _result()
        self.assertEqual(
            safety.find_unconsumed_dispatches(line, [result], SCREEN),
            [(result, "substituted")])
        self.assertIsNone(
            safety.carry_result_into_answer(line, result, "substituted"))

    def test_a_models_own_sentence_is_not_read_as_either_line(self):
        result = _result()
        wrote_it = AnswerLinkage(kind="dispatch", tool="run_command",
                                 call_id="c9", renderer="llm_synth")
        for text in (
                "The filesystem has not been checked since it was last mounted.",
                "Those options have not been checked by anyone, as far as I know.",
                "It has not been checked: nobody ran fsck after the last crash."):
            with self.subTest(text=text):
                self.assertEqual(
                    safety.find_unconsumed_dispatches(text, [result], wrote_it),
                    [])


if __name__ == "__main__":
    unittest.main()
