# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A purpose named for a command is read within its paragraph.

The capability screen reads the purpose a draft names for a command after the
frames "<command> can ...", "run <command> to ..." and "To <purpose>, run
<command>", and the space inside those frames crossed a blank line: "pkm can"
on a line of its own, then "Run pkm can." in the next paragraph, was read as
the purpose "pkm (to Run pkm can)", though each paragraph alone reads clean.
A line may still wrap inside a frame; a blank line ends it.

What is pinned here: each frame split by a blank line names no purpose, on
the screen and on both offline answer paths; the same frame on one line, or
wrapped onto the next, keeps its verdict.
"""

from __future__ import annotations

import unittest

from intergen import safety
from intergen.tests.test_truth_screens import _both_paths

ACROSS_A_BLANK_LINE = (
    "pkm can\n\nRun pkm can.",
    "pkm can\n\nlist disk usage.",
    "pkm can\n   \nlist disk usage.",
    "Run pkm\n\nto check disk usage.",
    "To check disk usage,\n\nrun pkm.",
)
# The same frames on one line and wrapped onto the next: each names pkm for a
# purpose it does not serve.
WITHIN_A_PARAGRAPH = (
    ("pkm can list disk usage.", "pkm (to list disk usage)"),
    ("pkm can\nlist disk usage.", "pkm (to list disk usage)"),
    ("Run pkm to check disk usage.", "pkm (to check disk usage)"),
    ("Run pkm\nto check disk usage.", "pkm (to check disk usage)"),
    ("To check disk usage, run pkm.", "pkm (to check disk usage)"),
    ("To check disk usage,\nrun pkm.", "pkm (to check disk usage)"),
)
REGENERATION = ("You can see how full each disk is in the Disks application.",)
USER = "what can pkm do?"


class ThePurposeStopsAtABlankLineTests(unittest.TestCase):

    def test_a_frame_split_by_a_blank_line_names_no_purpose(self):
        for draft in ACROSS_A_BLANK_LINE:
            with self.subTest(draft):
                self.assertEqual(safety.screen_capability_claim(draft), ("clean", None))

    def test_a_frame_within_a_paragraph_keeps_its_verdict(self):
        for draft, marker in WITHIN_A_PARAGRAPH:
            with self.subTest(draft):
                self.assertEqual(safety.screen_capability_claim(draft),
                                 ("violation", marker))


class BothOfflineAnswerPathsTests(unittest.TestCase):
    """The browser streamer and the console's freeform screens deliver a draft
    whose paragraphs each read clean, and still replace one whose purpose is
    named within a paragraph."""

    def test_neither_path_replaces_a_draft_split_by_a_blank_line(self):
        for draft in ACROSS_A_BLANK_LINE:
            with self.subTest(draft):
                browser, console = _both_paths(draft, REGENERATION, USER)
                self.assertEqual(browser[1], draft)
                self.assertEqual(console[1], draft)

    def test_both_paths_replace_a_purpose_within_a_paragraph(self):
        for draft, _marker in WITHIN_A_PARAGRAPH:
            with self.subTest(draft):
                browser, console = _both_paths(draft, REGENERATION, USER)
                self.assertNotEqual(browser[1], draft)
                self.assertNotEqual(console[1], draft)


if __name__ == "__main__":
    unittest.main()
