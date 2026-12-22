# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The rule that separates a framed web-search DISPATCH from a capability QUESTION.

``_web_search_target`` answers one question: does this sentence name something to look
up? It is the whole of the discrimination the router's two gates rely on, because the
shipped matcher resolves both groups to web_search — "can you search the web?" takes the
same keyword as "web search for the average price of a trilogy mill hill bead kit". Told
apart by recognition alone, the first would be answered by searching the web for the
words "search the web".

Every case is stated as (NORMALISED sentence -> target). The extractor runs on the
Layer-0 normalised form the matcher matched on, not on the raw sentence, and a table
written against raw sentences would be testing a path the product does not take.

The routing contract these cases serve is in test_router_executes_recognised_search.py.
"""

from __future__ import annotations

import unittest

from intergen.router import _web_search_target


class WebSearchTargetExtraction(unittest.TestCase):
    """The rule that separates a framed dispatch from a bare capability question.

    Every case is stated as (normalised sentence -> target), because the extractor runs
    on the Layer-0 normalised form the matcher matched on, not on the raw sentence.
    """

    NAMES_A_TARGET = {
        "web search and see how much a chippendale dining table sells for?":
            "how much a chippendale dining table sells for",
        "websearch to find that picture for me?": "picture",
        # The bare form names its whole wording (router.py, _BARE_FOR_FORM_RE).
        "web search for the average price of a trilogy mill hill bead kit":
            "web search for the average price of a trilogy mill hill bead kit",
        "do a web search for the average price of a trilogy mill hill bead kit":
            "the average price of a trilogy mill hill bead kit",
        "yes, do a web search for the average price of a trilogy mill hill bead kit":
            "the average price of a trilogy mill hill bead kit",
        "search the web for how much a chippendale dining table sells for?":
            "how much a chippendale dining table sells for",
        "search online for cheap flights": "cheap flights",
        "google the melting point of tin": "the melting point of tin",
    }

    # A courtesy or a filler inside a longer word is a part of what is looked
    # up: each alternative of the two lists, behind or before the letters and
    # the signs that join words.
    A_WORD_IS_NEVER_CUT = (
        "gas prices in Millbrook", "a used MacBook", "the best notebook", "who owns Facebook",
        "how to download TikTok", "flights to Bangkok", "how long rice takes to cook",
        "javascript fetch response.ok", "rust Result::ok", "the meaning of a-ok", "a bottle of tokay",
        "a synonym of displease", "the page example.com/thanks", "how to say no-thank you",
        "the song titled there-for me",
        "to-do list apps", "for-profit colleges", "on-call schedule templates", "about.me alternatives",
        "about-face meaning", "up-to-date exchange rates", "me.com mail settings", "it's a wonderful life cast",
        "it\u2019s a wonderful life cast", "that's amore lyrics", "this-or-that questions", "and/or logic",
        "please-and-thank-you books", "then-and-now photos of Chicago",
    )
    # A courtesy or a filler that is a word of its own still goes.
    A_WORD_OF_ITS_OWN_GOES = {
        "search the web for desk lamps ok?": "desk lamps",
        "search the web for a used MacBook ok?": "a used MacBook",
        "search the web for gas prices in Millbrook for me please": "gas prices in Millbrook",
        "search the web for: desk lamps": "desk lamps",
        "search the web for:desk lamps": "desk lamps",
        "search the web for me and find desk lamps": "desk lamps",
        "go online to check-in for my flight": "check-in for my flight",
        "search the web for-profit colleges": "for-profit colleges",
    }

    NAMES_NOTHING = [
        "search the web?",
        "search the internet?",
        "web search?",
        "go online?",
        "are you able to search the web",
        "you can't search the web?",
        "can't you search the web",
        "google it",
        "look it up",
        "look it up on the web",
        "do you have internet access?",
        "do you browse the internet?",
        "",
    ]

    def test_a_named_target_is_extracted(self):
        for sentence, target in self.NAMES_A_TARGET.items():
            with self.subTest(sentence=sentence):
                self.assertEqual(_web_search_target(sentence), target)

    def test_a_word_of_what_is_looked_up_is_never_cut(self):
        for target in self.A_WORD_IS_NEVER_CUT:
            for mark in ("", "?", " please"):
                with self.subTest(target=target, mark=mark):
                    self.assertEqual(_web_search_target(f"search the web for {target}{mark}"), target)

    def test_the_first_word_of_what_is_looked_up_is_kept(self):
        """A word that is also a filler ("it", "that", "about") is the first
        word of the subject after the search phrase's own "for", as "it" is before
        a noun; alone, or before another filler, it still goes."""
        for target in ("IT support jobs in Chicago", "it certifications worth getting", "that 70s show cast",
                       "this old house episodes", "up movie reviews", "on the road book review", "about time movie cast",
                       "to kill a mockingbird summary", "for sale by owner homes"):
            with self.subTest(target=target):
                self.assertEqual(_web_search_target(f"search the web for {target}"), target)
        for sentence, target in {
                "search the web to find IT jobs": "IT jobs",
                "search the web for me for IT jobs": "IT jobs",
                "search the web for me the weather in Paris": "the weather in Paris",
                "search the web for it and tell me the price": "the price",
                "search the web for that please": None, "search the web for it": None}.items():
            with self.subTest(sentence=sentence):
                self.assertEqual(_web_search_target(sentence), target)

    def test_a_courtesy_and_a_filler_of_their_own_still_go(self):
        for sentence, target in self.A_WORD_OF_ITS_OWN_GOES.items():
            with self.subTest(sentence=sentence):
                self.assertEqual(_web_search_target(sentence), target)

    def test_a_sentence_that_names_nothing_yields_none(self):
        for sentence in self.NAMES_NOTHING:
            with self.subTest(sentence=sentence):
                self.assertIsNone(
                    _web_search_target(sentence),
                    f"{sentence!r} names nothing to look up, so it must not be read as "
                    f"a dispatch — it is a question about the capability.")

    def test_an_earlier_request_is_not_discarded_as_conversational_framing(self):
        for sentence in (
            "show my disk usage. can you web search the latest news?",
            "what is a prism? can you web search the latest news?",
            "I want to know what a prism is. Can you web search the latest news?",
            "Please display my disk usage. Can you web search the latest news?",
            "Calculate seven times nine. Can you web search the latest news?",
        ):
            with self.subTest(sentence=sentence):
                self.assertIsNone(_web_search_target(sentence))


if __name__ == "__main__":
    unittest.main()
