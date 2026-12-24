# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A yes that puts another thing in the question's place gets a new offer.

Offered a search for the cost of a whole house generator, a person said "yes but for a
chest freezer instead". Nothing was searched, and the models told prices of a "chest
freezer generator" or how to run a dehumidifier in a freezer. The search the person now
wants is offered in its own words; nothing leaves the machine before a yes to those."""

import unittest

from intergen.tests.test_a_wish_for_what_was_offered_is_a_yes import QUESTION, talk

CHANGED = (
    (QUESTION, "yes but for a chest freezer instead", "how much does a chest freezer cost"),
    (QUESTION, "sure, but a portable generator instead", "how much does a portable generator cost"),
    (QUESTION, "yes, but for a whole house battery", "how much does a whole house battery cost"),
    ("what is the weather in Paris tomorrow?", "yes but for London instead", "weather in London tomorrow"),
    ("what are gas prices in Millbrook, AL at the moment?", "ok but in Montgomery", "gas prices in Montgomery at the moment"),
    ("what is the price of gold today?", "yes but of silver instead", "price of silver today"),
    # a place named in the yes, where the question names none and where it names another
    ("how much does a tesla cost now?", "yes, in Germany", "how much does a tesla cost now in Germany"),
    ("how much is a gallon of gas right now?", "yes, near reno please", "how much is a gallon of gas right now near reno"),
    ("what is the weather in Paris tomorrow?", "yes, in london", "weather in london tomorrow"),
)


class AYesWithAnotherThingInItsPlaceGetsANewOffer(unittest.TestCase):
    def test_the_new_search_is_shown_and_waits_for_a_yes_of_its_own(self):
        for question, reply, wanted in CHANGED:
            with self.subTest(reply, question=question):
                result, calls, router = talk(question, reply)
                self.assertEqual(calls, [])
                self.assertIn(f'"{wanted}"', result.text)
                self.assertEqual(str(router._conv.pending_search_offer), wanted)

    def test_its_own_yes_sends_exactly_the_words_shown(self):
        for question, reply, wanted in CHANGED:
            with self.subTest(reply, question=question):
                _result, calls, _router = talk(question, reply, "yes")
                self.assertEqual(calls, [("web_search", {"query": wanted})])

    def test_a_no_leaves_neither_search_standing(self):
        _result, calls, router = talk(QUESTION, "yes but for a chest freezer instead", "no")
        self.assertEqual((calls, router._conv.pending_search_offer), ([], None))

    def test_where_the_things_place_cannot_be_told_the_whole_question_is_asked_for(self):
        result, calls, router = talk("dow jones right now", "yes but for the nasdaq instead")
        self.assertEqual((calls, router._conv.pending_search_offer), ([], None))
        self.assertIn('"the nasdaq"', result.text)
        self.assertIn("I have not searched", result.text)

    def test_a_thing_is_not_put_where_the_place_stands(self):
        result, calls, router = talk("what are gas prices in Millbrook, AL at the moment?", "yes but for diesel instead")
        self.assertEqual((calls, router._conv.pending_search_offer), ([], None))
        self.assertIn('"diesel"', result.text)

    def test_a_yes_that_names_the_questions_own_place_changes_nothing(self):
        for reply in ("yes, in Paris", "yes in Paris"):
            with self.subTest(reply):
                _result, calls, _router = talk("what is the weather in Paris tomorrow?", reply)
                self.assertEqual(calls, [("web_search", {"query": "weather in Paris tomorrow"})])

    def test_an_in_that_names_no_place_builds_no_search(self):
        for reply in ("yes, in a minute", "yes, in that case", "yes, at once", "yes, for sure"):
            with self.subTest(reply):
                result, _calls, _router = talk("how much does a tesla cost now?", reply)
                self.assertNotEqual(result.source, "search_offer_changed")

    def test_a_request_behind_the_yes_is_no_thing_in_its_place(self):
        for reply in ("yes but tell me the time instead", "yes, but not now", "yes, what is my hostname"):
            with self.subTest(reply):
                result, calls, _router = talk(QUESTION, reply)
                self.assertNotEqual(result.source, "search_offer_changed")
                self.assertNotIn("web_search", [name for name, _ in calls])

    def test_a_plain_yes_is_as_before(self):
        for reply in ("yes", "yes, please search for it"):
            with self.subTest(reply):
                _result, calls, _router = talk(QUESTION, reply)
                self.assertEqual([name for name, _ in calls], ["web_search"])


if __name__ == "__main__":
    unittest.main()
