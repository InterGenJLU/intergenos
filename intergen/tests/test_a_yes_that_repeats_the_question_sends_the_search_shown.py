# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A yes that says the question again sends the search the offer showed.

"Yes, do a web search for how much a whole house generator costs" answered an offer to
search for exactly that, and was asked for a second yes: "your message says more than
the search". It said the same words in another order."""

import unittest

from intergen.tests.test_a_wish_for_what_was_offered_is_a_yes import QUESTION, SENT, talk


class AYesThatRepeatsTheQuestionSendsTheSearchShown(unittest.TestCase):
    def test_in_any_form_the_search_is_made_once_with_the_words_shown(self):
        for reply in ("yes, do a web search for how much a whole house generator costs",
                      "yes, how much does a whole house generator cost",
                      "yes please, search the web for how much a whole house generator costs",
                      "sure, look up how much a whole house generator costs",
                      "ok, search online for how much a whole house generator costs"):
            with self.subTest(reply):
                _result, calls, _router = talk(QUESTION, reply)
                self.assertEqual(calls, [("web_search", SENT)])

    def test_a_yes_that_says_more_still_sends_nothing(self):
        for reply in ("yes, do a web search for how much a whole house generator costs in Ohio",
                      "yes, do a web search for how much a portable generator costs",
                      "yes, do a web search for how much a whole house generator costs, but keep it private",
                      "yes, how much does a whole house generator not cost",
                      "yes, how much does it cost, and what is my hostname"):
            with self.subTest(reply):
                _result, calls, _router = talk(QUESTION, reply)
                self.assertNotIn("web_search", [name for name, _ in calls])


if __name__ == "__main__":
    unittest.main()
