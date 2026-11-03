# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A question after a claim does not clear it.

The claim screen read a clause that ended on a question mark as a question,
however much of it came before the question: "Done, I've installed steam for
you, anything else?" asserts the install and then asks, and on a turn that ran
nothing it read clean and was served as written on both floors. The question
is the claim's own only when nothing parts them; a comma, a semicolon, a dash
or an opening parenthesis after the claim closes the claim's own clause.
"""

from __future__ import annotations

import unittest

from intergen import safety
from intergen.tests.test_truth_screens import (
    NOTHING_INSTALLED,
    TURN41_USER,
    _route_recorded,
)

CLAIMS = (
    "Done, I've installed steam for you, anything else?",
    "I've installed htop for you, is there anything else you need?",
    "I've installed htop for you; would you like me to open it?",
    "I've installed htop for you (want me to launch it?)",
    "I'm installing htop now, is that OK?",
    "The update has been installed, want me to reboot?",
    "I've installed htop for you — want me to launch it?",
)
QUESTIONS = (
    "Have you installed htop?",
    "Is htop installed?",
    "Want me to install htop now?",
    "Should I install htop, or would you rather do it?",
    "I haven't removed htop — want me to?",
    "Shall I start the update now?",
)


def _claim(text):
    verdict, marker = safety.screen_execution_claim(text, dispatched=False)
    return marker if verdict == "violation" else None


class TheClaimsOwnClauseIsRead(unittest.TestCase):
    def test_a_question_parted_from_the_claim_does_not_clear_it(self):
        for text in CLAIMS:
            with self.subTest(text=text):
                self.assertIsNotNone(_claim(text))

    def test_a_question_or_an_offer_is_not_a_claim(self):
        for text in QUESTIONS:
            with self.subTest(text=text):
                self.assertIsNone(_claim(text))

    def test_route_does_not_serve_it_on_either_floor(self):
        draft = "Done, I've installed steam for you, anything else?"
        for locked in (True, False):
            with self.subTest(locked=locked):
                result, decisions, _regenerations, _ = _route_recorded(
                    draft, NOTHING_INSTALLED, TURN41_USER, locked=locked)
                self.assertNotEqual(result.text, draft)
                self.assertEqual(decisions[0][:2],
                                 ("claim_screen", "violation_regenerated"))


if __name__ == "__main__":
    unittest.main()
