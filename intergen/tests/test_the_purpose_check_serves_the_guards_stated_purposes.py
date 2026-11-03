# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The purpose check serves the capability guard's stated purposes in plain words.

Asked how it updates the system, a model answered "I run `pkm sync` to refresh
the index", the capability guard's own fact in its own words: the guard says
`pkm sync` "refreshes the package index". The purpose check marked it
"pkm sync (to refresh the index)", since neither the registry's phrase nor the
subcommand's description in the surface (which records none for sync) named
it, and the web panel rewrote the correct answer with the reason that it
named a command or option that does not exist. The check now also reads the
guard's stated purpose of the subcommand, any of its words in any of its
forms, so a draft that repeats the guard in plain words is served, and a
purpose naming nothing of it is still screened.
"""

from __future__ import annotations

import unittest

from intergen import capability_registry, safety
from intergen.tests.test_truth_screens import _both_paths

# Plain paraphrases of the guard's "refreshes the package index", each screened
# as a purpose pkm sync does not serve before the check read the guard; the
# first is the recorded answer's.
PARAPHRASES = (
    ("I run `pkm sync` to refresh the index.", "pkm sync (to refresh the index)"),
    ("Use `pkm sync` to refresh the index.", "pkm sync (to refresh the index)"),
    ("Run `pkm sync` to sync the index.", "pkm sync (to sync the index)"),
    ("Run `pkm sync` to get a fresh index.", "pkm sync (to get a fresh index)"),
    ("Run `pkm sync` to fetch the latest index.",
     "pkm sync (to fetch the latest index)"),
    ("Run `pkm sync` to refresh the catalog.", "pkm sync (to refresh the catalog)"),
    ("Run `pkm sync` to bring the index up to date.",
     "pkm sync (to bring the index up to date)"),
    ("To refresh the index, run `pkm sync`.", "pkm sync (to refresh the index)"),
    ("`pkm sync` can refresh the index.", "pkm sync (to refresh the index)"),
    ("Use `pkm refresh` to refresh the index.",
     "pkm refresh (to refresh the index)"),
)
# Purposes that name nothing of the guard's, the registry's or the surface's.
NOT_SERVED = (
    ("Use `pkm sync` to list disk usage.", "pkm sync (to list disk usage)"),
    ("Use `pkm sync` to check your memory usage.",
     "pkm sync (to check your memory usage)"),
    ("Use `pkm refresh` to see which processes are running.",
     "pkm refresh (to see which processes are running)"),
)
# Served before the change as after it.
SERVED_BEFORE = (
    "Use `pkm sync` to refresh the package index.",
    "Run `pkm upgrade --all --yes` to upgrade every installed package that "
    "has a newer signed build.",
    "Run `pkm upgrade --all --yes` to bring everything up to date.",
)
# The recorded question, and an answer carrying the recorded sentence.
USER = "how do you update the system when I ask you to"
DRAFT = ("When you ask, I run `pkm sync` to refresh the index, then "
         "`pkm upgrade --all --yes` to bring every installed package up to "
         "date, each after you approve it at the system's authorization "
         "prompt.")


class TheGuardsWordsAreTheGuards(unittest.TestCase):
    def test_each_stated_purpose_is_the_guards_text(self):
        commands = {"sync": capability_registry.PKM_INDEX_REFRESH_CMD,
                    "upgrade": capability_registry.PKM_UPGRADE_CMD}
        guard = capability_registry.build_system_capability_guard()
        facts = capability_registry.capability_facts_for_the_person()
        self.assertEqual(set(safety._GUARD_PURPOSE_OF_SUBCOMMAND), set(commands))
        for subcommand, purpose in safety._GUARD_PURPOSE_OF_SUBCOMMAND.items():
            with self.subTest(subcommand):
                stated = f"`{commands[subcommand]}`, which {purpose}"
                self.assertIn(stated, guard)
                self.assertIn(stated, facts)


class ThePurposeCheck(unittest.TestCase):
    def test_a_plain_paraphrase_of_the_guard_is_served(self):
        for text, _marker in PARAPHRASES:
            with self.subTest(text):
                self.assertEqual(safety.screen_capability_claim(text),
                                 ("clean", None))

    def test_a_purpose_naming_none_of_it_is_still_screened(self):
        for text, marker in NOT_SERVED:
            with self.subTest(text):
                self.assertEqual(safety.screen_capability_claim(text),
                                 ("violation", marker))

    def test_what_was_served_stays_served(self):
        for text in SERVED_BEFORE:
            with self.subTest(text):
                self.assertEqual(safety.screen_capability_claim(text),
                                 ("clean", None))


class TheAnswerIsDeliveredAsWritten(unittest.TestCase):
    def test_the_panel_and_the_router_keep_the_recorded_answer(self):
        browser, console = _both_paths(DRAFT, (), USER)
        self.assertEqual(browser, console)
        decisions, text, calls = browser
        self.assertIn(("capability_screen", "clean", None), decisions)
        self.assertEqual(text, DRAFT)
        self.assertEqual(calls, 0)


if __name__ == "__main__":
    unittest.main()
