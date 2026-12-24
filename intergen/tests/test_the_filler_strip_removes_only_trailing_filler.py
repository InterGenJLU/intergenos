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

The strip now removes whole sentences from the end only, each one a courtesy
and nothing else (every clause opens as one, and every word behind the
opening stands on a closed list), and a text whose every sentence is one
comes back as it was. What the list does not know stays: the last sentence
can be the warning, worn as a courtesy, and a warning nobody thought of was
lost while the strip asked for what carries something instead.
filler_strip_completions.json holds those captured completions with what the
strip delivered before and what it delivers now, the closing lines it
stripped and still strips, and the ones that stay since the list is closed.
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


#: An answer in plain words, and a closing sentence that says what is lost by it, or what to do first.
WARNINGS_WORN_AS_COURTESIES = (
    ("Reset the phone from its own settings menu.", "If you have photos on it, let me know first."),
    ("Hold the button at the back until the light blinks.", "If you need the old settings, let me know before you do."),
    ("Put the new disk into the second bay.", "Let me know before you pull the old one out."),
    ("Open the backup tool and pick the folder.", "Feel free to skip this if you have only one disk."),
    ("Sign out and in again.", "If you have unsaved work, let me know."),
    ("Close the lid and wait.", "I'm here if the screen stays black."),
    ("Empty the trash in Files.", "If you need it, let me know."),
    ("Take the old account away in Settings.", "If you have anything in there, let me know."),
    ("Take the old account away in Settings.", "If you need your information, let me know."),
    ("Setze das Telefon in den Einstellungen zurück.", "Let me know if you need die Fotos."),
)
#: The same, behind a command that takes nothing away itself.
BEHIND_A_COMMAND = ("Look at the stick with `lsblk -f`.", "If you have files on it, let me know first.")


class ALastSentenceThatSaysSomethingStays(unittest.TestCase):

    def test_a_warning_worn_as_a_courtesy_stays(self):
        for answer, closing in (*WARNINGS_WORN_AS_COURTESIES, BEHIND_A_COMMAND):
            with self.subTest(closing=closing):
                self.assertEqual(strip(f"{answer} {closing}"), f"{answer} {closing}")
                self.assertEqual(strip(f"{answer} {closing} Let me know if you need anything else!"), f"{answer} {closing}")

    def test_a_plain_courtesy_goes_behind_any_command(self):
        for answer in ("Format it with `sudo mkfs.ext4 /dev/sdb1`.", "Send it with `git push --force origin main`.", "Look with `ls`."):
            for closing in ("Let me know if you need anything else!", "If you have any other questions or need help with something "
                            "else, feel free to ask!", "Is there anything else I can do for you?", "I'm here to help."):
                with self.subTest(answer=answer, closing=closing):
                    self.assertEqual(strip(f"{answer} {closing}"), answer)

    def test_a_greeting_keeps_its_question(self):
        self.assertEqual(strip("Hello! How can I help you?"), "Hello! How can I help you?")

    def test_the_list_names_no_thing_and_points_at_none(self):
        for word in ("it", "this", "that", "these", "those", "them", "the", "your", "my", "there", "here", "on", "in", "from", "first",
                     "before", "not", "no", "only", "until", "unless", "still", "files", "file", "data", "disk", "copy", "backup"):
            with self.subTest(word=word):
                self.assertEqual(strip(f"Do that. Let me know if you need {word}."), f"Do that. Let me know if you need {word}.")


class TheCapturedCompletionsTests(unittest.TestCase):
    """Every captured completion the strip changes, as the client hands it to
    the strip: the closing lines it stripped and still strips, the ones that
    stay since the list is closed, and the answers it shortened beyond them,
    each delivered whole now."""

    def test_the_captured_set_is_the_measured_one(self):
        kinds = {}
        for row in ROWS:
            kinds[row["kind"]] = kinds.get(row["kind"], 0) + 1
        self.assertEqual(kinds, {"strips today": 37, "stays on a closed list": 14,
                                 "emptied": 10, "cut": 8,
                                 "content after the phrase": 9})
        self.assertEqual(sum(row["all_filler"] for row in ROWS), 3)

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
