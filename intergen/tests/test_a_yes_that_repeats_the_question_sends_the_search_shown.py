# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A yes that says the question again sends the search the offer showed.

"Yes, do a web search for how much a whole house generator costs" answered an offer to
search for exactly that, and was asked for a second yes: "your message says more than
the search". It said the same words in another order. "Yes, do a web search" was asked for
a second yes too, and "do a web search" got the offer of a search for those very words."""

import unittest

from intergen.tests.test_a_wish_for_what_was_offered_is_a_yes import QUESTION, SENT, talk


class AYesThatRepeatsTheQuestionSendsTheSearchShown(unittest.TestCase):
    def test_in_any_form_the_search_is_made_once_with_the_words_shown(self):
        for reply in ("yes, do a web search for how much a whole house generator costs",
                      "yes, how much does a whole house generator cost",
                      "yes please, search the web for how much a whole house generator costs",
                      "sure, look up how much a whole house generator costs",
                      "ok, search online for how much a whole house generator costs",
                      "google how much a whole house generator costs, ok"):
            with self.subTest(reply):
                _result, calls, _router = talk(QUESTION, reply)
                self.assertEqual(calls, [("web_search", SENT)])

    def test_the_small_words_an_offer_leaves_out_change_nothing(self):
        weather = "what is the weather in Paris tomorrow?"
        for question, sent, replies in (
                (weather, "weather in Paris tomorrow",
                 ("yes, look up the weather in Paris tomorrow", "yes look up the weather in Paris tomorrow", "yes, search for the weather",
                  "yes, what is the weather in Paris tomorrow", "Yes, what's the weather in paris tomorrow", "yes, the weather in Paris tomorrow")),
                (QUESTION, SENT["query"], ("yes, look up the cost of a whole house generator",))):
            for reply in replies:
                with self.subTest(reply):
                    _result, calls, _router = talk(question, reply)
                    self.assertEqual(calls, [("web_search", {"query": sent})])
        for question, reply in ((weather, "yes, what is the weather in Rome tomorrow"), (weather, "yes, what is a tomorrow in Paris"),
                                (QUESTION, "yes, what is a whole house generator"), (QUESTION, "yes, the weather")):
            with self.subTest(reply):
                _result, calls, _router = talk(question, reply)
                self.assertNotIn("web_search", [name for name, _ in calls])

    def test_a_search_with_nothing_named_is_the_one_offered(self):
        for reply in ("search the web", "do a web search", "yes, do a web search", "please search the internet", "search", "ok, search",
                      "go online", "search the web, thanks", "look it up; yes", "google it, please", "yes, and look it up"):
            with self.subTest(reply):
                _result, calls, _router = talk(QUESTION, reply)
                self.assertEqual(calls, [("web_search", SENT)])

    def test_a_yes_said_twice_or_with_a_thanks_is_one_yes(self):
        for reply in ("ok, thank you", "okay, absolutely. absolutely", "yes, that would be great, thanks", "please do and summarize it",
                      "sure! go ahead", "Look it up, yes please", "thanks, yes",
                      "look up how much a whole house generator costs. yes", "ok yes", "yeah sure, please", "yes\nplease do",
                      "okay and that would be great", "ok yes. and tell me about it", "thanks! do it"):
            with self.subTest(reply):
                _result, calls, _router = talk(QUESTION, reply)
                self.assertEqual(calls, [("web_search", SENT)])

    def test_beside_anything_else_the_search_is_shown_again_and_not_sent(self):
        for reply in ("search the web! I live in Reno", "my knee hurts, look it up", "search the web to check that claim, I live in Reno"):
            with self.subTest(reply):
                result, calls, router = talk(QUESTION, reply)
                self.assertEqual((calls, str(router._conv.pending_search_offer)), ([], SENT["query"]))
                self.assertIn(f'search for exactly "{SENT["query"]}"', result.text)

    def test_a_no_behind_the_search_asked_for_again_ends_the_offer(self):
        result, calls, router = talk(QUESTION, "search the web, don't")
        self.assertEqual((calls, router._conv.pending_search_offer, result.text), ([], None, "All right \u2014 I won't look it up."))

    def test_another_search_beside_a_remark_is_shown_in_its_own_words(self):
        result, calls, router = talk(QUESTION, "look it up! I live in Reno, search the web for chest freezer prices")
        self.assertEqual((calls, str(router._conv.pending_search_offer)), ([], "chest freezer prices"))
        self.assertIn('search for exactly "chest freezer prices"', result.text)

    def test_a_search_that_names_something_is_no_yes_to_the_offer(self):
        for reply, sent in (("search the web for flights to rome", ["flights to rome"]), ("ok, google the price of gold", ["the price of gold"]),
                            ("don't search the web", []), ("search my files for it", []),
                            ("how much does a whole house generator cost?", [])):
            with self.subTest(reply):
                _result, calls, _router = talk(QUESTION, reply)
                self.assertEqual([arguments["query"] for name, arguments in calls if name == "web_search"], sent)

    def test_with_nothing_offered_it_is_asked_what_to_look_for(self):
        for words in ("search the web", "do a web search"):
            with self.subTest(words):
                result, calls, router = talk(words)
                self.assertEqual((calls, router._conv.pending_search_offer), ([], None))
                self.assertIn("What would you like me to look up?", result.text)

    def test_another_request_behind_a_yes_is_answered_as_one(self):
        for front in ("ok, ", "yes, ", "yes and ", "ok thanks. ", "sure, ", "look it up. "):
            for request in ("what is my hostname?", "how much disk space is left", "what's my ip address?"):
                with self.subTest(front + request):
                    alone, wanted, _router = talk(request)
                    result, calls, router = talk(QUESTION, front + request)
                    self.assertEqual(([name for name, _ in calls], router._conv.pending_search_offer), ([name for name, _ in wanted], None))
                    self.assertNotIn("search the web", result.text)

    def test_a_no_behind_the_yes_sends_nothing_and_ends_the_offer(self):
        for reply in ("ok, no", "ok no"):
            with self.subTest(reply):
                _result, calls, router = talk(QUESTION, reply)
                self.assertEqual((calls, router._conv.pending_search_offer), ([], None))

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
