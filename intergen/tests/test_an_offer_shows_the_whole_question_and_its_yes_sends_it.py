# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An offer shows the whole question, and its yes sends exactly that.

"What are gas prices in Millbrook, AL at the moment?" was offered as "gas prices in
Millbrook", the state left behind; "Is a DMV office in Chicago, Illinois open right now?"
got no offer at all, only that it said more than the question. A mark inside a place's or
a team's name ends no question. An offer to save a text holds that text's own words."""

import unittest

from intergen.tests.test_a_wish_for_what_was_offered_is_a_yes import talk

WHOLE = (
    ("what are gas prices in Millbrook, AL at the moment?", "gas prices in Millbrook, AL at the moment"),
    ("what is the weather in Portland, Maine tomorrow?", "weather in Portland, Maine tomorrow"),
    ("Is a DMV office in Chicago, Illinois open right now?", "Is a DMV office in Chicago, Illinois open right now"),
    ("is the post office in Reno, Nevada open right now?", "is the post office in Reno, Nevada open right now"),
    ("when do the St. Louis Blues play next?", "when do the St. Louis Blues play next"),
)


class AnOfferShowsTheWholeQuestionAndItsYesSendsIt(unittest.TestCase):
    def test_the_words_shown_are_the_question_and_are_what_is_sent(self):
        for question, query in WHOLE:
            with self.subTest(question):
                result, calls, router = talk(question)
                self.assertEqual((result.source, calls), ("current_data_offer", []))
                self.assertIn(f'I can search the web for "{query}", and nothing has been sent yet', result.text)
                _result, calls, _router = talk(question, "yes")
                self.assertEqual(calls, [("web_search", {"query": query})])

    def test_an_offer_to_save_a_note_holds_the_note(self):
        note = "write a short note to my landlord saying the heater is broken"
        result, calls, router = talk(note, "could you save it?")
        self.assertEqual((result.source, calls), ("file_lifecycle_offer", []))
        self.assertEqual(router._conv.pending_action_offer[3]["content"], "THE MODEL ANSWERS.")
        _result, calls, _router = talk(note, "could you save it?", "yes")
        self.assertEqual([(name, arguments["content"]) for name, arguments in calls], [("write_file", "THE MODEL ANSWERS.")])


if __name__ == "__main__":
    unittest.main()
