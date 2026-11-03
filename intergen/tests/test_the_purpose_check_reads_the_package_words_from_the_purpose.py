# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The purpose check reads the package words from the purpose, and the panel
names what it judged.

A purpose named for a pkm subcommand whose own name is a package word ("Run
`pkm upgrade` to check disk usage") was never judged: the check read the
command's own words with the purpose, so "upgrade" served any purpose at all.
The package words are now read from the purpose alone. The subcommand's own
name still counts through pkm's registry phrase ("install, remove, and update
software packages"), by its canonical name, so an install's purpose stays the
installed program's ("Use `pkm install htop` to check memory usage"); and a
purpose that names the package the command acts on stays served ("Run
`pkm upgrade htop` to bring htop up to date").

When the panel wrote a purpose claim again, its reason said the answer "named
a command or option that does not exist", although the command exists and its
purpose was what was judged. The reason now names the command, the purpose
and the rule it failed.
"""

from __future__ import annotations

import unittest
from unittest import mock

from intergen import safety
from intergen.tests.test_truth_screens import _model, _router, _web_turn

# Purposes the check did not judge, each naming nothing the command does.
JUDGED_NOW = (
    ("Run `pkm upgrade` to check disk usage.",
     "pkm upgrade (to check disk usage)"),
    ("Use `pkm upgrade` to list disk usage.", "pkm upgrade (to list disk usage)"),
    ("Run `pkm upgrade htop` to check disk usage.",
     "pkm upgrade htop (to check disk usage)"),
    ("Use `pkm reinstall htop` to check disk usage.",
     "pkm reinstall htop (to check disk usage)"),
    ("Use `pkm hold htop` to check disk usage.",
     "pkm hold htop (to check disk usage)"),
    ("Use `pkm autoremove` to check disk usage.",
     "pkm autoremove (to check disk usage)"),
    ("Use `pkm update` to check disk usage.", "pkm update (to check disk usage)"),
    ("Use `pkm cache clean` to check disk usage.",
     "pkm cache clean (to check disk usage)"),
)
# Served before the change as after it.
SERVED = (
    "Run `pkm upgrade htop` to bring htop up to date.",
    "Run `pkm upgrade htop` to get the latest htop.",
    "Run `pkm upgrade` to upgrade every installed package.",
    "Use `pkm hold htop` to keep its version.",
    "Use `pkm install htop` to check memory usage.",
    "Use `pkm install firefox` to browse the web.",
    "Use `pkm remove htop` to free disk space.",
    "Use `pkm uninstall htop` to free disk space.",
    "Use `pkm update` to refresh the index.",
    "Use `pkm sync` to refresh the package index.",
    "Use `pkm cache clean` to free up disk space.",
)
DRAFT = "Run `pkm upgrade` to check disk usage."
WRITTEN_AGAIN = "You can see how full each disk is in the Disks application."


class ThePackageWordsAreThePurposes(unittest.TestCase):
    def test_a_purpose_naming_nothing_the_command_does_is_judged(self):
        for draft, marker in JUDGED_NOW:
            with self.subTest(draft):
                self.assertEqual(safety.screen_capability_claim(draft),
                                 ("violation", marker))

    def test_what_was_served_stays_served(self):
        for draft in SERVED:
            with self.subTest(draft):
                self.assertEqual(safety.screen_capability_claim(draft),
                                 ("clean", None))


class ThePanelNamesWhatItJudged(unittest.TestCase):
    def test_the_reason_names_the_command_the_purpose_and_the_rule(self):
        reason = safety.capability_screen_reason(
            "pkm upgrade (to check disk usage)")
        self.assertIn("pkm upgrade", reason)
        self.assertIn("to check disk usage", reason)
        self.assertIn("no word of that purpose", reason)
        self.assertNotIn("does not exist", reason)

    def test_a_command_that_does_not_exist_is_still_named_so(self):
        self.assertEqual(safety.capability_screen_reason("pkm add firefox"),
                         "the answer named a command or option that does not "
                         "exist")

    def test_the_panels_rewrite_gives_the_judged_words(self):
        router = _router()
        router._llm.chat, seen = _model(WRITTEN_AGAIN)
        with mock.patch("intergen.router.glass.emit"):
            end, _ = _web_turn(router, DRAFT, user="how do I check disk usage")
        self.assertEqual(end["full_response"], WRITTEN_AGAIN)
        self.assertEqual(len(seen), 1)
        reason = end["replacement_reason"] or ""
        self.assertIn("pkm upgrade to check disk usage", reason)
        self.assertNotIn("does not exist", reason)


if __name__ == "__main__":
    unittest.main()
