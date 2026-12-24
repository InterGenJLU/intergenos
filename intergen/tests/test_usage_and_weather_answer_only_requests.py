# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Disk complaints are requests; unrelated statements and relays are not."""

import unittest
from unittest import mock

from intergen.tests.test_router_direct_answer import _answer, _da_router
from intergen.tests.test_what_takes_the_space_is_answered_by_the_probe import IDIOMS


RELAY = "Reply with exactly this one sentence and nothing else: "
DISK_STATEMENTS = (
    "The biggest files are in my downloads.",
    "I found the largest folders yesterday.",
    "The folders are the biggest ones in my backup.",
    "I already know the breakdown of my disk usage.",
)
WEATHER_QUESTIONS = (
    "What's the weather like?", "Will it rain today?", "weather?",
    "What time is sunset?", "Is the store open?", "How cold is it outside?",
    "I really want to go out tonight, what movies are playing near me?",
    "I'm going to miss it, when's the next bus near me?",
    "So you can't check the Walmart store hours near me? Are you sure?",
    "cheapest gas near me", "could you please find the next bus time near me?",
    "could you please find what movies are playing near me tonight?",
    "find the next bus time near me", "find walmart's hours near me",
    "find what movies are playing near me tonight",
    "gas is killing my budget, what are current prices near me right now?",
    "i really need to know what time walmart opens near me",
    "im flying to chicago friday whats the weather look like",
    "movie showtimes near me tonight", "ok moving on, whats the weather",
    "restaurants near me", "somewhere good to eat around here", "tomorrows weather",
    "top rated sushi place near me", "urgent care near me open late",
    "what's the weather in my area", "wen is da nex bus near me",
)
WEATHER_STATEMENTS = (
    "The weather was nice yesterday.", "I read the forecast yesterday.",
    "The temperature changed overnight.", "I liked the sunset.",
    "The store is open.", "I don't care about the weather.",
    "The weather was cold. What's my kernel?",
)


class UsageAndWeatherRequestTests(unittest.TestCase):
    def test_disk_statements_and_relayed_requests_take_no_probe(self):
        for text in DISK_STATEMENTS + tuple(RELAY + q for q in IDIOMS):
            with self.subTest(text=text):
                r = _da_router()
                r._da_disk_usage = mock.Mock(return_value="USAGE-READING")
                _answer(r, text)
                r._da_disk_usage.assert_not_called()

    def test_designed_disk_complaints_and_questions_keep_their_probe(self):
        for text in IDIOMS + ["Something is eating the disk, find it",
                              "find the biggest files in my home",
                              "i keep getting a message that my disk is full but i didnt download anything"]:
            with self.subTest(text=text):
                r = _da_router()
                r._da_disk_usage = mock.Mock(return_value="USAGE-READING")
                answer = _answer(r, text)
                self.assertIsNotNone(answer)
                self.assertEqual(answer.text, "USAGE-READING")

    def test_weather_statements_and_relayed_questions_take_no_location_answer(self):
        for text in WEATHER_STATEMENTS + tuple(RELAY + q for q in WEATHER_QUESTIONS):
            with self.subTest(text=text):
                r = _da_router()
                answer = r._try_direct_external(
                    r._semantic._normalize_input(text), text, 0.0)
                self.assertIsNone(answer)

    def test_weather_questions_keep_the_location_remedy(self):
        for text in WEATHER_QUESTIONS:
            with self.subTest(text=text):
                r = _da_router()
                answer = r._try_direct_external(
                    r._semantic._normalize_input(text), text, 0.0)
                self.assertIsNotNone(answer)
                self.assertEqual(answer.source, "direct_answer_external")


if __name__ == "__main__":
    unittest.main()
