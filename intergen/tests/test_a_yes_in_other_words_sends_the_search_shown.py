# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A yes to an offered search is heard in the words people say it in.

"Of course", "alright", "yes I would" and "oh yes" answered "Say yes and I will search
for exactly that", and the offer lapsed: nothing was searched, and the model answered a
question it cannot know the answer to. "Yes, right now" was told that nothing was
offered. What such a yes sends is what every yes to it sends: the words shown."""

import unittest

from intergen.tests.test_a_wish_for_what_was_offered_is_a_yes import QUESTION, SENT, talk


class AYesInOtherWordsSendsTheSearchShown(unittest.TestCase):
    def sends_the_words_shown(self, replies):
        for reply in replies:
            with self.subTest(reply):
                _result, calls, _router = talk(QUESTION, reply)
                self.assertEqual(calls, [("web_search", SENT)])

    def sends_nothing(self, replies):
        for reply in replies:
            with self.subTest(reply):
                _result, calls, _router = talk(QUESTION, reply)
                self.assertNotIn("web_search", [name for name, _ in calls])

    def test_other_words_for_yes(self):
        self.sends_the_words_shown((
            "of course", "Of course!", "definitely", "certainly", "alright", "all right then", "yea", "ya", "y", "by all means",
            "sure thing", "for sure", "go on then", "do that", "of course, thanks", "alright, go ahead"))

    def test_a_word_in_front_of_the_yes(self):
        self.sends_the_words_shown(("oh yes", "well yes", "um, sure", "actually yes", "great, do it", "perfect, yes please", "fine, go ahead"))

    def test_words_behind_the_yes_that_add_nothing(self):
        self.sends_the_words_shown((
            "yes I would", "yes, I do", "yes you can", "yes, you may", "of course you can", "yes, right now", "yes, now", "yes, quickly",
            "yes if you can", "yes, if you want", "sure, why not"))

    def test_the_search_itself_asked_for(self):
        self.sends_the_words_shown((
            "search it", "search for it", "search for exactly that", "yes, search for exactly that", "do the search", "yes, do the search",
            "send it", "yes, send it", "yeah go ahead and look it up", "yes but search the web", "do it go online"))

    def test_a_no_in_these_words_is_no_yes(self):
        self.sends_nothing((
            "of course not", "definitely not", "certainly not", "absolutely not", "by all means no", "for sure not", "y not", "why not", "why not?",
            "yes you can't", "yes you can\u2019t", "yes I would not", "yes I do not", "of course you cannot", "alright, never mind",
            "all right, don't", "of course, but not now", "don't send it", "definitely maybe"))

    def test_what_is_no_answer_sends_nothing(self):
        self.sends_nothing((
            "well", "oh", "great", "now", "if you can", "actually", "all right, what is my hostname", "of course I know that",
            "definitely too expensive", "search my files", "send it to my sister", "y is my wifi slow", "go on a diet", "yes, now tell me a joke"))

    def test_a_yes_with_anything_else_beside_it_sends_nothing(self):
        self.sends_nothing((
            "of course! I live in Reno", "oh yes, my knee hurts", "yes I would, it is for my sister", "of course, but keep it private"))

    def test_a_request_behind_such_a_word_is_no_answer_to_the_offer(self):
        for reply in ("all right, what is my hostname?", "alright so how much disk space is left", "well, what is my ip address?"):
            with self.subTest(reply):
                result, calls, router = talk(QUESTION, reply)
                self.assertEqual(([call for call in calls if call[0] == "web_search"], router._conv.pending_search_offer), ([], None))
                self.assertNotIn("search the web", result.text)

    def test_asked_back_as_a_question_it_is_asked_once_more(self):
        for reply in ("of course?", "yes I would?", "alright?"):
            with self.subTest(reply):
                _result, calls, router = talk(QUESTION, reply)
                self.assertEqual((calls, str(router._conv.pending_search_offer)), ([], SENT["query"]))


if __name__ == "__main__":
    unittest.main()
