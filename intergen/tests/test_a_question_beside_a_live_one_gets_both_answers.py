# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A question beside a question for live data gets both answers.

"What is a chest freezer and how much does one usually cost?" got neither: the entry for
live data took the message whole, found nothing to look up in "one", and named the first
question as words too many. Asked for the address and the weather, it offered the weather
and said nothing of the address; asked who wrote Hamlet and for the weather, the model was
left to tell a weather nobody had looked up. Each question now gets its own route, and the
live one its offer, with the thing it asks about written out."""

import unittest
from unittest import mock

from intergen.interfaces.types import MessageRole
from intergen.tests.test_a_wish_for_what_was_offered_is_a_yes import talk
from intergen.tests.whole_exchange_on_this_machine import with_default_route

PAIRS = (
    # the message, what the model is asked, the search shown
    ("what is a chest freezer and how much does one usually cost?",
     "what is a chest freezer", "how much does a chest freezer usually cost"),
    ("what's a heat pump, and what does it cost?", "what's a heat pump", "what does a heat pump cost"),
    ("what is a chest freezer? how much does one usually cost?",
     "what is a chest freezer", "how much does a chest freezer usually cost"),
    ("what are air fryers and how much do they cost?", "what are air fryers", "how much do air fryers cost"),
    ("what is an air fryer and how much do they cost?", "what is an air fryer", "how much does an air fryer cost"),
    ("tell me what a heat pump is and how much one costs", "tell me what a heat pump is", "how much does a heat pump cost"),
    ("what's an air fryer and where can I buy one near me?", "what's an air fryer", "where can I buy an air fryer near me"),
    ("explain what a heat pump is and what one usually costs", "explain what a heat pump is", "what does a heat pump usually cost"),
    ("what is bitcoin and how much is it worth right now?", "what is bitcoin", "how much is bitcoin worth right now"),
    ("what is the dow jones and how is it doing today?", "what is the dow jones", "how is the dow jones doing today"),
    ("what is a chest freezer, and how much does a chest freezer cost?",
     "what is a chest freezer", "how much does a chest freezer cost"),
    ("who wrote Hamlet and what is the weather in Paris right now?", "who wrote Hamlet", "weather in Paris right now"),
    ("what is the weather in Paris and who wrote Hamlet?", "who wrote Hamlet?", "weather in Paris"),
    ("what is a monsoon and is it raining right now?", "what is a monsoon", "is it raining right now"),
)


def asked_of_the_model(router):
    """The person's words in each prompt the model got, the last of each."""
    return [[m.content for m in call.args[0] if m.role is MessageRole.USER][-1] for call in router._llm.chat.call_args_list]


def then_yes(router):
    """The calls a yes to the last reply makes."""
    calls = []
    run = router._tools.execute.side_effect
    router._tools.execute.side_effect = lambda call, *a, **k: calls.append((call.name, dict(call.arguments))) or run(call)
    with mock.patch("intergen.router.web_search_route_notice", lambda *_a: None):
        router.route("yes", review_callback=lambda *_a, **_k: "allow_once")
    return calls


class AQuestionBesideALiveOneGetsBothAnswers(unittest.TestCase):
    def test_the_one_is_answered_and_the_search_for_the_other_is_offered(self):
        for message, first, query in PAIRS:
            with self.subTest(message):
                result, calls, router = talk(message)
                self.assertEqual((result.source, calls), ("decomposed", []))
                self.assertIn("THE MODEL ANSWERS.", result.text)
                self.assertIn(f'I can search the web for "{query}", and nothing has been sent yet', result.text)
                self.assertEqual(str(router._conv.pending_search_offer), query)
                prompts = asked_of_the_model(router)
                self.assertTrue(any(first in prompt for prompt in prompts))
                for prompt in prompts:      # no model is asked for the live one
                    self.assertNotRegex(prompt, r"cost|worth|weather")
                self.assertEqual(then_yes(router), [("web_search", {"query": query})])

    def test_a_reading_of_this_machine_beside_it_is_not_dropped(self):
        for asked, command in (("how much memory do I have", "free -h"), ("what is my hostname", "hostname"), ("what time is it", "date")):
            with self.subTest(asked):
                result, calls, router = talk(f"{asked} and what is the weather in Reno?")
                self.assertEqual((result.source, calls), ("decomposed", [("run_command", {"command": command})]))
                self.assertEqual(str(router._conv.pending_search_offer), "weather in Reno")

    def test_a_question_about_this_machine_no_route_reads_is_not_left_to_the_model(self):
        result, _calls, router = talk("is my disk full and what's the weather in Reno?")
        self.assertEqual((asked_of_the_model(router), result.source == "decomposed"), ([], False))

    def test_a_reply_holds_one_offer_and_its_yes_answers_that_one(self):
        for message, calls, search, act in (
                ("install htop and tell me the weather in Reno", [], "weather in Reno", "manage_packages"),
                ("what is the weather in Reno and what is my ip?", ["run_command"], "weather in Reno", "run_command"),
                ("what is the weather in Reno and can you install htop?", [], "weather in Reno", "manage_packages"),
                ("do a web search for the weather in Paris and what is the news in London?", [], "news in London", "web_search")):
            with self.subTest(message):
                result, made, router = talk(message)
                self.assertEqual((result.source, [name for name, _ in made]), ("decomposed", calls))
                self.assertEqual(result.text.lower().count("say yes"), 1)
                self.assertIn(f'I have not searched for "{search}": one thing at a time', result.text)
                self.assertNotEqual(str(router._conv.pending_search_offer), search)
                self.assertEqual([name for name, _ in then_yes(router)][:1], [act])

    def test_beside_an_offer_kept_from_before_the_search_is_told_not_offered(self):
        for reply in ("yes, and what is the weather in Reno?", "yes, and who wrote Hamlet and what is the weather in Reno?"):
            with self.subTest(reply):
                result, calls, router = talk("how do I see what services failed?", reply)
                self.assertEqual((calls, router._conv.pending_search_offer), ([], None))
                self.assertIn('I have not searched for "weather in Reno": one thing at a time', result.text)
                self.assertIn("that offer to run `systemctl --failed` is still standing", result.text)
                self.assertEqual(then_yes(router), [("run_command", {"command": "systemctl --failed"})])

    def test_two_questions_of_which_none_is_live_are_the_models_to_hold_whole(self):
        result, _calls, router = talk("who wrote Hamlet and what color is grass?")
        self.assertEqual((result.source, len(asked_of_the_model(router))), ("llm_freeform", 1))

    def test_the_parts_are_told_in_the_order_they_were_asked(self):
        result, _calls, _router = talk("what is the weather in Paris and who wrote Hamlet?")
        self.assertRegex(result.text, r"(?s)\*\*1\.\*\* That's live data.*\*\*2\.\*\* THE MODEL ANSWERS\.")

    def test_an_offer_in_a_reply_that_is_not_shown_waits_for_no_yes(self):
        for message in ("do a web search for the weather in Paris and how do I fold a fitted sheet?",
                        "install htop and how do I fold a fitted sheet?"):
            with self.subTest(message):
                _result, _calls, router = talk("what's your name?")
                result = router.route(message, decide_only=True)
                self.assertFalse(result.handled)
                self.assertEqual(router._standing_offers(), (None,) * 4)
                self.assertIsNone(router._compound_offers_before)

    @with_default_route()
    def test_a_search_the_model_wants_in_a_later_part_makes_no_second_offer(self):
        _result, _calls, router = talk("what's your name?")
        router._compound_offers_before = router._standing_offers()
        first = router._offer_a_held_search("what is the capital of Peru?", "capital of Peru")
        self.assertIn("Say yes and I will search for exactly that", first)
        second = router._offer_a_held_search("who is the mayor of Lima?", "mayor of Lima")
        self.assertEqual(str(router._conv.pending_search_offer), "capital of Peru")
        self.assertIn('"mayor of Lima" too', second)
        self.assertNotIn("Say yes", second)

    def test_what_runs_on_this_machine_is_no_live_question(self):
        result, _calls, router = talk("who wrote Hamlet and are there other sessions open right now?")
        self.assertNotIn("search the web", result.text)
        self.assertIsNone(router._conv.pending_search_offer)

    def test_two_live_questions_beside_another_make_one_offer(self):
        result, _calls, router = talk("who wrote Hamlet, what is the price of silver today and what is the weather in Reno?")
        self.assertEqual(result.text.lower().count("say yes"), 1)
        self.assertIn(f'I can search the web for "{router._conv.pending_search_offer}"', result.text)

    def test_live_questions_alone_and_a_remark_are_as_before(self):
        for message, query in (("what is the weather in Paris and what is the weather in Reno?", None),
                               ("my knee hurts, what is the weather in Reno?", "weather in Reno"),
                               # a request, and a question about this machine no route of a part reads
                               ("look up today's weather and write me a note about what to wear", "today's weather"),
                               ("is my wifi on and what's the weather in Reno?", "weather in Reno"),
                               ("what is swap and what is the weather in Reno?", "weather in Reno"),
                               ("how much battery do I have and what is the weather in Reno?", "weather in Reno"),
                               ("when is the next f1 race and where", "when is the next f1 race"),
                               # a word that asks alone, a prohibition, and a question the splitter leaves beside it
                               ("what is a heat pump, why, and how much does one cost?", None),
                               ("what is bitcoin and how much is it worth right now? Do not search for it.",
                                "bitcoin and how much is it worth right now"),
                               ("what is the weather in Reno? should I wear a coat?", "weather in Reno"),
                               ("what is the price of gold today? Do not contact any server.", "price of gold today"),
                               ("tell me the weather in Reno and install htop", "weather in Reno")):
            with self.subTest(message):
                result, calls, router = talk(message)
                self.assertEqual((calls, result.source), ([], "current_data_offer"))
                if query:
                    self.assertEqual(str(router._conv.pending_search_offer), query)


if __name__ == "__main__":
    unittest.main()
