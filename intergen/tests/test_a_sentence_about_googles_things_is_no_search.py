# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A sentence about a thing of Google's is no request to search.

"google chrome is slow, why" was read as "google ..." the verb: the person got the offer
of a web search for their own words, and no reason why a browser is slow."""

import unittest

from intergen.tests.test_a_wish_for_what_was_offered_is_a_yes import talk


class ASentenceAboutGooglesThingsIsNoSearch(unittest.TestCase):
    def test_what_is_said_of_it_goes_to_the_answer(self):
        for words in ("google chrome is slow, why", "google chrome keeps crashing", "Google Docs won't open",
                      "google drive has stopped syncing", "google maps doesn't load on this computer",
                      "google play store is down", "google home mini won't connect"):
            with self.subTest(words):
                result, calls, _router = talk(words)
                self.assertEqual(calls, [])
                # A slow browser has its text in the manual.
                self.assertIn(result.source, ("llm_freeform", "explain") if "slow" in words else ("llm_freeform",))

    def test_google_as_a_verb_still_searches(self):
        for words in ("google chest freezer prices", "google how tall is the Eiffel Tower",
                      "google why the sky is blue", "google the weather in Chicago", "google what a mutex is",
                      "google does python have generics", "google is the earth flat", "google is down"):
            with self.subTest(words):
                _result, calls, router = talk(words)
                self.assertTrue(calls and calls[0][0] == "web_search" or router._conv.pending_search_offer, words)


if __name__ == "__main__":
    unittest.main()
