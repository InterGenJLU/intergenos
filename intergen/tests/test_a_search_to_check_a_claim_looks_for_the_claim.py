# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A search to check a claim looks for the claim.

"I read that the Eiffel Tower grows taller in summer", then "search the web to check
that claim and link the sources": the search offered was for "claim and link the
sources". It is the claim that is looked for, in the words of the message that made it;
the words are shown, and nothing leaves the machine before a yes to them."""

import unittest

from intergen.tests.test_a_wish_for_what_was_offered_is_a_yes import talk

SAID, CLAIM = "i read that the Eiffel Tower grows taller in summer", "the Eiffel Tower grows taller in summer"


class ASearchToCheckAClaimLooksForTheClaim(unittest.TestCase):
    ASKED = ("search the web to check that claim and link the sources", "search the web to check that claim",
             "do a web search to see if that is true", "google to verify this claim",
             "search online to confirm it and give me the links")

    def test_the_claim_is_shown_and_nothing_is_sent(self):
        for asked in self.ASKED:
            with self.subTest(asked):
                result, calls, _router = talk(SAID, asked)
                self.assertEqual(calls, [])
                self.assertIn(f'"{CLAIM}"', result.text)

    def test_its_yes_sends_the_claim_as_shown(self):
        for asked in self.ASKED:
            with self.subTest(asked):
                _result, calls, _router = talk(SAID, asked, "yes")
                self.assertEqual(calls, [("web_search", {"query": CLAIM})])

    def test_a_claim_in_other_words_loses_only_where_it_was_heard(self):
        for said, claim in (("My neighbour says that goldfish forget everything in three seconds.",
                             "goldfish forget everything in three seconds"),
                            ("bananas are berries", "bananas are berries")):
            with self.subTest(said):
                result, calls, _router = talk(said, "search the web to check that claim")
                self.assertEqual(calls, [])
                self.assertIn(f'"{claim}"', result.text)

    def test_a_question_before_it_is_looked_for_as_it_was_asked(self):
        result, calls, _router = talk("is the Eiffel Tower taller in summer?", "search the web to check that")
        self.assertEqual(calls, [])
        self.assertIn('"is the Eiffel Tower taller in summer"', result.text)

    def test_right_behind_an_offer_it_is_that_offers_yes(self):
        # a live question gets the offer in its own turn, beside other words too, and
        # those words are not in it
        for before in ("what is the weather in Reno?", "My knee hurts. What is the weather in Reno?"):
            offered, calls, _router = talk(before)
            self.assertEqual(calls, [])
            self.assertIn('"weather in Reno"', offered.text)
            for asked in ("search the web to check that", "yes, search the web to see if that is true"):
                with self.subTest(asked, before=before):
                    _result, calls, _router = talk(before, asked)
                    self.assertEqual(calls, [("web_search", {"query": "weather in Reno"})])

    def test_with_nothing_said_before_it_the_person_is_asked_what_to_look_up(self):
        for before in ((), ("hi",)):
            with self.subTest(before):
                result, calls, router = talk(*before, "search the web to check that claim")
                self.assertEqual((calls, router._conv.pending_search_offer), ([], None))
                self.assertIn("What would you like me to look up?", result.text)

    def test_a_search_with_its_own_subject_keeps_it(self):
        _result, calls, router = talk(SAID, "search the web for the height of the Eiffel Tower and link the sources")
        sent = [arguments["query"] for name, arguments in calls if name == "web_search"]
        self.assertIn("height of the Eiffel Tower", (sent or [str(router._conv.pending_search_offer)])[0])


if __name__ == "__main__":
    unittest.main()
