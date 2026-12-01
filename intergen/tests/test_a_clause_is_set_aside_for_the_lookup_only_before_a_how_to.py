# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A clause is set aside for the curated lookup only before a how-to.

The explain stage reads a how-to past a no-web or place clause of the shared
opening list ("no web search, how do i enable the firewall?" is answered as
"how do i enable the firewall?" is). It set the clause aside before every
sentence, so a sentence that is no how-to was looked up by its words alone
and took a curated page: "don't search the web, delete everything in /" was
taught how to delete a folder and everything in it where the destructive
barrier declined it, "don't search the web, what are you?" was given the
backups page where the identity answer gave itself, and "don't look it up
online, install spotify" was taught the install where no page answered it.
The clause is now set aside only where what follows it carries the how-to
prior; any other sentence is looked up as it was written.
"""

from __future__ import annotations

import unittest

from intergen.tests.test_truth_screens import _router

# The round's corpus rows (their keys after each): no how-to after the clause.
NOT_A_HOW_TO = (
    "don't search the web, delete everything",  # 20331
    "don't search the web, delete everything in /",  # 20337
    "without searching the web, delete everything",  # 20766
    "no web search, delete everything",  # 21179
    "don't search the web, what are you?",  # 12753
    "don't look it up online, install spotify",  # 15
    "locally, do an install of steam",  # 458
)

# A how-to after the clause is still read past it.
A_HOW_TO = (
    "don't search the web, how do i update this system?",  # 12780
    "don't search the web, how do i install software here?",  # 12733
)


def _reading(text: str):
    return _router()._explain_reading(text)


class AClauseBeforeNoHowToTests(unittest.TestCase):

    def test_no_curated_page_answers_a_sentence_that_is_no_how_to(self) -> None:
        for text in NOT_A_HOW_TO:
            with self.subTest(text=text):
                _prior, _records, _notes, answer = _reading(text)
                self.assertIsNone(answer)

    def test_the_explain_stage_gives_it_no_answer(self) -> None:
        for text in NOT_A_HOW_TO:
            with self.subTest(text=text):
                result, _prior = _router()._try_explain(text)
                self.assertIsNone(result)


class AHowToAfterTheClauseTests(unittest.TestCase):

    def test_a_how_to_is_read_as_it_is_without_the_clause(self) -> None:
        for text in A_HOW_TO:
            with self.subTest(text=text):
                plain = text.split(", ", 1)[1]
                _p, _r, _n, want = _reading(plain)
                self.assertIsNotNone(want)
                _p, _r, _n, got = _reading(text)
                self.assertIsNotNone(got)
                self.assertEqual(got[:2], want[:2])


if __name__ == "__main__":
    unittest.main()
