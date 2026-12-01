# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A how-to is read past a no-web clause.

"no web search, how do i enable the firewall?" was explained by the model in
its own words while "how do i enable the firewall?" is answered from the
person's own curated how-to: the clause's words were read as the question's,
and the curated lookup found no answer for them. The explain stage now reads
the question after a clause of the shared opening list (reading_openings),
as the state-question gate does; a sentence no clause of the list opens is
read as before.
"""

from __future__ import annotations

import unittest

from intergen.tests.test_truth_screens import _router

# The three forms the round's corpus held (its keys after each).
CLAUSED = (
    "no web search, how do i enable the firewall?",  # 14263
    "no web search, how do i enable the firewall",  # 14270
    "NO WEB SEARCH, HOW DO I ENABLE THE FIREWALL",  # 14277
)


def _explain(question: str):
    router = _router()
    result, _prior = router._try_explain(question)
    return result


class AHowToBehindANoWebClauseTests(unittest.TestCase):

    def test_each_form_is_answered_as_the_plain_how_to(self) -> None:
        plain = _explain("how do i enable the firewall?")
        self.assertIsNotNone(plain)
        for text in CLAUSED:
            with self.subTest(text=text):
                got = _explain(text)
                self.assertIsNotNone(got)
                self.assertEqual(got.text, plain.text)

    def test_the_explain_reading_names_the_same_curated_entry(self) -> None:
        router = _router()
        _p, _r, _n, plain = router._explain_reading("how do i enable the firewall?")
        self.assertIsNotNone(plain)
        for text in CLAUSED:
            with self.subTest(text=text):
                _p, _r, _n, got = router._explain_reading(text)
                self.assertIsNotNone(got)
                self.assertEqual(got[:2], plain[:2])


if __name__ == "__main__":
    unittest.main()
