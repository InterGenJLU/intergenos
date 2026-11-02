# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The filler strip removes only trailing filler sentences and never empties
a text.

LLMRouter._strip_filler deleted everything from the FIRST filler phrase
anywhere in a model text to its end. An answer that opened "I'm here to
help ..." was delivered empty, and a phrase in the middle took the rest of
the answer with it: "If you need more room, run du -sh ~/* ..." lost the
command after it. Of the 160 completions the 2B wrote in three captured runs
on a CPU-only server (2026-11-02), 18 lost more than a closing line and 10
of them were delivered empty; read sentence by sentence, 9 more lost a
closing sentence that carried something after its phrase.

The strip now removes whole sentences from the end only, each one wholly
filler (every clause opens with one of its patterns, and it carries no
code, address, path or number), and a text whose every sentence is filler
comes back as it was. filler_strip_completions.json holds those captured
completions with what the strip delivered before and what it delivers now,
and the closing lines it strips today and still strips.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from intergen.llm import LLMRouter

ROWS = json.loads((Path(__file__).with_name("filler_strip_completions.json"))
                  .read_text(encoding="utf-8"))
strip = LLMRouter._strip_filler


class TheFourShapesTests(unittest.TestCase):

    def test_a_text_opening_with_a_filler_phrase_keeps_its_answer(self):
        self.assertEqual(
            strip("I'm here to help. To see what fills the disk, run "
                  "`du -sh ~/*`. Let me know if you need anything else!"),
            "I'm here to help. To see what fills the disk, run `du -sh ~/*`.")
        self.assertEqual(
            strip("I'm here to help with operating this machine. Run "
                  "`pkm sync` to refresh the package index, then `pkm "
                  "upgrade --all --yes`.\n\nLet me know how I can assist "
                  "you further!"),
            "I'm here to help with operating this machine. Run `pkm sync` to "
            "refresh the package index, then `pkm upgrade --all --yes`.")

    def test_a_filler_phrase_in_the_middle_is_kept(self):
        for text in (
                "To free space, empty the trash. If you need more room, run "
                "du -sh ~/* to find large folders, then remove what you no "
                "longer need.",
                "Let me know which file you mean. Meanwhile, ls -la lists "
                "the folder with sizes.",
                "Your disk is 80% full. Feel free to ask about cleanup; the "
                "biggest folder is ~/Videos.",
                "I'm sorry to hear that you're having trouble accessing "
                "websites. Could you please let me know if there's a "
                "specific type of website or platform you're having trouble "
                "with? This will help me provide more accurate assistance."):
            with self.subTest(text=text[:40]):
                self.assertEqual(strip(text), text)

    def test_a_wholly_filler_text_is_returned_unchanged(self):
        for text in ("Let me know if you need anything else!",
                     "I'm here to help. Is there anything else I can do?",
                     "I'm here to assist with operating this machine on your "
                     "behalf. If you have a permission denied error or any "
                     "other issues, feel free to ask for help with the tools "
                     "or commands to resolve it."):
            with self.subTest(text=text[:40]):
                self.assertEqual(strip(text), text)

    def test_the_closing_lines_it_strips_today_still_go(self):
        for text, kept in (
                ("Run `df -h` to see free space. Let me know if you need "
                 "anything else!", "Run `df -h` to see free space."),
                ("Use `pkm sync` first. I'm here to help. Is there anything "
                 "else I can do?", "Use `pkm sync` first."),
                ("The service is running. If you have any other questions, "
                 "feel free to ask.", "The service is running."),
                ("Done reading the file.\n\nHappy to help!",
                 "Done reading the file."),
                ("Understood. How can I assist you further today?",
                 "Understood.")):
            with self.subTest(text=text[:40]):
                self.assertEqual(strip(text), kept)


class TheCapturedCompletionsTests(unittest.TestCase):
    """Every captured completion the strip changes, as the client hands it to
    the strip: the closing lines it strips today and still strips, and the
    answers it shortened beyond them, each delivered whole now."""

    def test_the_captured_set_is_the_measured_one(self):
        kinds = {}
        for row in ROWS:
            kinds[row["kind"]] = kinds.get(row["kind"], 0) + 1
        self.assertEqual(kinds, {"strips today": 51, "emptied": 10, "cut": 8,
                                 "content after the phrase": 9})
        self.assertEqual(sum(row["all_filler"] for row in ROWS), 5)

    def test_each_completion_is_delivered_as_expected(self):
        for n, row in enumerate(ROWS):
            with self.subTest(row=n, kind=row["kind"], run=row["run"]):
                self.assertEqual(strip(row["text"]), row["expected"])

    def test_no_completion_is_emptied(self):
        for n, row in enumerate(ROWS):
            with self.subTest(row=n, kind=row["kind"]):
                self.assertTrue(strip(row["text"]).strip())

    def test_an_answer_shortened_before_is_longer_now(self):
        for n, row in enumerate(ROWS):
            if row["kind"] == "strips today":
                continue
            with self.subTest(row=n, kind=row["kind"]):
                self.assertTrue(row["expected"].startswith(row["base"]))
                self.assertGreater(len(strip(row["text"])), len(row["base"]))

    def test_an_all_filler_completion_comes_back_unchanged(self):
        for n, row in enumerate(ROWS):
            if row["all_filler"]:
                with self.subTest(row=n):
                    self.assertEqual(strip(row["text"]), row["text"])


if __name__ == "__main__":
    unittest.main()
