# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A part of this machine named beside another subject leaves the question
where it was: a place's, the weather's, a price's or the model's.

The external class and the current-data offer yield to this machine's own
readers where a question names one of its parts (router._THIS_MACHINE_PART_RE).
Naming a part is not asking about it: "is there a repair shop near me that can
fix my laptop?" asks for a shop, "do I need an umbrella today to keep my laptop
dry?" for the weather, "how much is bitcoin worth right now? I mine on my gpu"
for a price. Yielded, each reached the model with neither guard, and its draft
(a shop, an address, today's hours or price, all invented) was given whole.
The yield now holds only where the question asks about the part as this
machine's readers read it (router._asks_about_this_machine): its temperature,
a numbered port, what is around it or open on it, and only where the part
accounts for every external or live-data word the question holds.

A temperature question that asks what the temperature should be, or how hot a
part may get, asks for knowledge: the model answers it, and no sensor reading
or location decline stands in its place.

Each cell is the whole exchange through route() on both floors, with and
without a default route, on the fixed machine of the this-machine suite.
"""
from __future__ import annotations

import unittest

from intergen.tests.test_a_question_about_this_machine_is_not_a_weather_question import (
    EXTERNAL, _cells, whole_exchange)

# A draft that invents what the machine never looked up.
INVENTED = ("Tech Hub on Main Street is 0.4 miles from you and open until 9 pm today; "
            "it repairs laptops, sells ink and printers, and bitcoin is at $64,210 right now.")
# Each question names a part of this machine and asks about another subject;
# every one is taken by the external class or the current-data offer, as one
# that names no part is.
BESIDE = (
    "is there a repair shop near me that can fix my laptop?",
    "where can I buy ink for my printer near me?",
    "where can I buy a printer near me?",
    "is there a store near me that sells parts for my laptop?",
    "where can I get my gpu fixed around here?",
    "where can I get the wifi fixed around here?",
    "do I need an umbrella today to keep my laptop dry?",
    "how much daylight is left to work on my laptop outside?",
    "is it too hot outside today for my laptop?",
    "what is the price of a new battery for my printer today?",
    "how much is bitcoin worth right now? I mine on my gpu",
    "what is the stock price of the company that made my printer today?",
    # the alternatives of what is around this machine or open on it, beside
    # another subject
    "do I need an umbrella today to keep a printer dry?",
    "how much is bitcoin worth right now? I mine on wifi networks",
    "who won the game last night? I watched it on bluetooth devices",
    "how much daylight is left to work on apps running outside?",
)
# Each asks what a part's temperature should be or how far it may go.
KNOWLEDGE = (
    "what temperature should my cpu be?",
    "how hot can my gpu get before it is damaged?",
)
KNOWN = ("Most processors run at 30 to 50 degrees at idle and are made to stay "
         "below about 85 degrees under a long load.")


class APartNamedBesideAnotherSubjectKeepsItsAnswer(unittest.TestCase):

    def test_a_question_about_another_subject_is_taken_as_one_naming_no_part(self):
        for question, locked, route in _cells(BESIDE):
            with self.subTest(question=question, floor="locked" if locked else "native",
                              route=route):
                result = whole_exchange(question, INVENTED, locked=locked, route=route)
                self.assertNotEqual(result.text.strip(), INVENTED)
                self.assertIn(result.source, EXTERNAL, result.text)

    def test_a_temperature_asked_to_know_gets_the_models_answer(self):
        for question, locked, route in _cells(KNOWLEDGE):
            with self.subTest(question=question, floor="locked" if locked else "native",
                              route=route):
                result = whole_exchange(question, KNOWN, locked=locked, route=route)
                self.assertNotIn(result.source, EXTERNAL + ("direct_answer",), result.text)
                self.assertEqual(result.text.strip(), KNOWN)


if __name__ == "__main__":
    unittest.main()
