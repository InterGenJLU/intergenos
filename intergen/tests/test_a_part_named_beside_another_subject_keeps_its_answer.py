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

The subject reader's gate before both external entries
(ConversationRouter._this_machine_named, THIS_MACHINES_PARTS) reads the part
the same way: in the asked sentences only, and never in a question for a
place, a purchase, a repair or a price, in a question or a modal or intent
form ("could I order a printer nearby?", "I want to buy a printer near me");
a text with no asked sentence names a part only where it asks about the part
("I need to buy a printer near me" names none). A word of the weather in a
question that names a part leaves it this machine's, as at the trial base. It read the
whole input, so a part the subject reader files under this machine (a
resource, its storage, a device, its security, a package, a running service)
declined both entries for "where can I buy a printer near me?" and "how much
is bitcoin worth right now? I mine on my gpu", and the invented shop or price
was given whole. A question about the part itself ("is my gpu working right
now?") is still no external entry's.

A remark beside a question about this machine ("is there a printer near me?
it just came back from repair.") asks nothing of the machine: the act card
read the whole turn and told the person it could not do that; it reads the
asked sentences and the requests beside them now, and a request to act beside
such a question ("restart the printing service") still gets the card.

Each cell is the whole exchange through route() on both floors, with and
without a default route, on the fixed machine of the this-machine suite.
"""
from __future__ import annotations

import unittest

from intergen.interfaces.types import HardwareTierLevel
from intergen.tests.test_a_question_about_this_machine_is_not_a_weather_question import (
    EXTERNAL, _cells, whole_exchange)
from intergen.tests.test_a_stopped_reply_fits_its_request import _Machine
from intergen.tests.test_truth_screens import _router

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
    "what is the price of a new battery for my printer today?",
    "how much is bitcoin worth right now? I mine on my gpu",
    "what is the stock price of the company that made my printer today?",
    # the alternatives of what is around this machine or open on it, beside
    # another subject
    "how much is bitcoin worth right now? I mine on wifi networks",
    "who won the game last night? I watched it on bluetooth devices",
)
# Each asks what a part's temperature should be or how far it may go.
KNOWLEDGE = (
    "what temperature should my cpu be?",
    "how hot can my gpu get before it is damaged?",
)
KNOWN = ("Most processors run at 30 to 50 degrees at idle and are made to stay "
         "below about 85 degrees under a long load.")
# Each question this machine's readers answer, with the model's draft (an
# invented reading).
QUESTIONS = (
    ("is port 8080 still open?", "Port 8080 is open and nginx is listening on it."),
    ("is port 22 open right now?", "Port 22 is open and sshd is listening on it."),
    ("what is the cpu temperature right now?", "Your CPU is at 45°C."),
    ("how hot is my gpu right now?", "Your GPU is at 52°C."),
    ("what is the temperature of my disk?", "Your disk is at 38°C."),
    ("how hot is this machine right now?", "This machine is at 47°C."),
    ("which wifi networks are around here?",
     "There are three wifi networks around you: HomeNet, Guest and Office."),
    ("what bluetooth devices are near me?",
     "Two bluetooth devices are near you: a keyboard and headphones."),
    ("is there a printer near me?", "There is an HP LaserJet printer on your network near you."),
    ("which apps are open right now?", "You have Firefox and the Terminal open right now."),
    ("what devices are on my network right now?",
     "Three devices are on your network: a phone, a TV and a laptop."),
)
# A sentence that holds a word of a business or of the weather for its own
# reason: it says what the person did, plans or sees, and asks for no place,
# purchase, repair, price or forecast.
CLAUSES = {
    "where": "Where would I look for that myself?",
    "buy": "I plan to buy a second monitor", "buying": "I am buying a new case for it",
    "purchase": "it was my first purchase this year", "order": "I want to order a new router",
    "rent": "I rent this flat", "sell": "I want to sell my old keyboard",
    "selling": "I am selling the old one", "sold": "the old one sold quickly",
    "shop": "I run my shop's books on it", "store": "I keep it in the store room",
    "repair": "it just came back from repair", "fixing": "I am fixing the network",
    "mend": "I mended the cable", "service": "after I restarted the service",
    "servicing": "it is due for servicing", "deal": "it was a good deal",
    "price": "the price of power is high here", "cost": "it costs me a lot of power",
    "cheap": "it is a cheap machine", "recycle": "I want to recycle the old drives",
    "weather": "the weather is warm", "forecast": "the forecast says a heat wave",
    "outside": "I am working outside", "outdoors": "I use it outdoors",
    "rain": "it is raining here", "snow": "it is snowing here",
    "umbrella": "I keep it under an umbrella", "sun": "it sits in the sun",
    "sunny": "the room is sunny", "sunset": "I work after sunset",
    "sunrise": "I start before sunrise", "sunlight": "it is in direct sunlight",
    "sunshine": "the sunshine hits the desk", "daylight": "I work in daylight",
    "dark": "the room is dark", "cloudy": "it is cloudy today", "humid": "the room is humid",
    "chilly": "the room is chilly", "freezing": "the room is freezing",
    "windy": "it is windy here", "hot out": "it is hot out",
}
# The sentences that took each question's answer away, after it and before it:
# a place's decline or the current-data offer in place of this machine's
# reader.
WHERE = (("where",), ("where",))
TAKEN = {
    "is port 8080 still open?": WHERE, "is port 22 open right now?": WHERE,
    "what is the cpu temperature right now?": WHERE, "how hot is my gpu right now?": WHERE,
    "what is the temperature of my disk?": WHERE, "how hot is this machine right now?": WHERE,
    "which wifi networks are around here?": (tuple(CLAUSES), ("where",)),
    "what bluetooth devices are near me?": (tuple(CLAUSES), ("where",)),
    "is there a printer near me?": (tuple(CLAUSES), ("where",)),
    "which apps are open right now?": (tuple(CLAUSES), ("where",)),
    "what devices are on my network right now?": (
        ("price", "weather", "forecast", "rain", "snow", "umbrella", "sunset", "sunrise",
         "daylight", "cloudy"), ()),
}
# Such a word inside the question's own sentence, beside the question it
# reads as.
WITHIN = (
    ("is port 8080 still open after I restarted the service?", "is port 8080 still open?"),
    ("where can I see my cpu temperature?", "what is the cpu temperature right now?"),
)
# In the question's own sentence: a question for a place, a purchase, a repair
# or a price, or the weather beside a temperature, is that business's or the
# weather's; such a word that says what the person did or why is not.
OWN_SENTENCE_ASKS = (
    "where can I buy a printer near me?", "where can I get a printer near me?",
    "where can I find a printer near me?", "can I buy a printer near me?",
    "should I rent a printer near me?", "I want to buy a printer near me",
    "is there a shop near me that sells a printer?",
    "is there a store nearby with any printer for sale?",
    "how much does a printer cost near me?", "what is the price of a printer near me?",
    "where can I rent a printer near me?", "where can I get a printer repaired around here?",
    "where can I recycle any printer near me?", "where can I buy bluetooth devices near me?",
)
# A question about the weather that names a part of this machine in its own
# sentence is this machine's question, as at the trial base: a word of the
# weather decides only where no part is named.
WEATHER_WITH_A_PART = (
    "is it too hot outside today for my laptop?",
    "how hot will my laptop get in the sun today?",
    "do I need an umbrella today to keep a printer dry?",
    "how much daylight is left to work on apps running outside?",
)
# A part word of each kind the subject reader's gate holds (THIS_MACHINES_PARTS),
# beside a question about another subject: a question for a place, a purchase or
# a price that names it as the thing asked for, and a question about a store or
# the weather with the part in a sentence beside it.
PARTS_BESIDE = ("gpu", "disk", "printer", "wifi", "firewall", "firefox", "a service")
FORMS_BESIDE = (
    "where can I buy a {} near me?",
    "how much does a {} cost near me?",
    "is the computer store open right now? I need a new {}",
    "what is the weather like today? my {} is by the window",
)
# A live price beside each such part that the current-data offer's own
# fail-outs do not read as a question about this machine (a storage or
# security word after "my" is one there: _SYSTEM_SCOPE_RE).
LIVE_PRICE_BESIDE = ("gpu", "printer", "wifi", "firefox", "a service")
# A live price beside each part those fail-outs read (_SYSTEM_SCOPE_RE,
# _MACHINE_STATE_RE): they read the asked sentences only, as the gate does.
LIVE_PRICE_BESIDE_A_SYSTEM_WORD = ("cpu", "memory", "disk", "ssd", "firewall")
# A remark beside a question about this machine says why the person asks and
# asks nothing of the machine: the act card leaves the question to the answer
# it gets alone. A request to act beside such a question is still the card's.
REMARKS_BESIDE = (
    ("is there a printer near me?", "it just came back from repair."),
    ("is there a printer near me?", "I start before sunrise."),
    ("which wifi networks are around here?", "I am fixing the network."),
    ("which wifi networks are around here?", "I run my shop's books on it."),
    ("what bluetooth devices are near me?", "I run my shop's books on it."),
    ("which apps are open right now?", "it just came back from repair."),
    ("which apps are open right now?", "I start before sunrise."),
)
REQUESTS_BESIDE = (
    "is there a printer near me? restart the printing service.",
    "is there a printer near me? please restart the printing service.",
    "which wifi networks are around here? restart the network.",
)
ACT_DRAFT = "I restarted it for you."
OWN_SENTENCE_BARE = (
    "is port 8080 still open after I restarted the service?",
    "where can I see my cpu temperature?",
    "which wifi networks are around here since I fixed the router?",
    "is port 22 open after the repair?", "which apps are open now that I bought more memory?",
    "how hot is my gpu after the price drop?", "is port 443 open for my shop's website?",
    "where would I look to see if port 22 is open?",
    "is port 22 still open since the service restarted?",
    "which apps are running while I order lunch?", "is there a printer near me that I can use?",
    "what bluetooth devices are near me in this dark room?",
)


# A temperature asked of a part is this machine's whatever word of the weather
# stands beside it as a condition: its own reading answers, never the location
# decline.
WEATHER_BESIDE_A_TEMPERATURE = (
    "why is my laptop fan so loud when it's hot out?",
    "why does my cpu get so hot in this weather?",
    "is my disk temperature ok when it's freezing?",
    "is my laptop temperature ok in direct sunlight?",
    "why does my processor get so hot after sunset?",
)
# A request for a place to buy or for a live price worded without a question,
# and a purchase in a modal or an intent form: the part named in it is the thing
# asked for, never this machine, at both readers.
NOT_THIS_MACHINES = (
    "tell me where I can buy a printer near me",
    "find me a shop near me that sells printers",
    "I need to buy a printer near me",
    "show me where to buy a new gpu nearby",
    "tell me the bitcoin price right now, I mine on my gpu",
    "give me the current bitcoin price. I mine on my gpu.",
    "bitcoin price right now, I mine on my gpu",
    "can I get a printer near me?",
    "could I order a printer nearby?",
    "should I order a printer around here?",
    "I want to order a printer near me",
    "I want to get a printer close by",
    "is it possible to rent a printer around here?",
    "is it possible to buy a printer near me?",
    "who sells a printer near me?",
    "who rents a printer nearby?",
    "is there anywhere to buy a printer close by?",
    "can I sell a printer near me?",
)
# Of those, each whose words the external class or the current-data offer
# takes where no part is named: it takes them with the part named as well.
NOT_THIS_MACHINES_TAKEN = (
    "tell me where I can buy a printer near me",
    "find me a shop near me that sells printers",
    "tell me the bitcoin price right now, I mine on my gpu",
    "bitcoin price right now, I mine on my gpu",
    "can I get a printer near me?",
    "who sells a printer near me?",
    "is it possible to rent a printer around here?",
)
# A request worded without a question, by a part word of each kind of
# THIS_MACHINES_PARTS: a place to buy, a cost, a store's hours, a live price or
# the weather.
REQUEST_FORMS = (
    "tell me where I can buy a {} near me", "find me a shop near me for a new {}",
    "I need to buy a {} near me", "show me where to buy a new {} nearby",
    "tell me how much a {} costs near me",
    "tell me if the computer store near me is open right now, I need a new {}",
    "tell me the bitcoin price right now, I mine on my {}",
    "give me the current bitcoin price. I mine on my {}.",
    "bitcoin price right now, I mine on my {}", "tell me the weather today, my {} is by the window")
REQUEST_PARTS = ("gpu", "cpu", "memory", "disk", "ssd", "printer", "keyboard", "webcam", "wifi",
                 "router", "firewall", "antivirus", "firefox", "service")
# A nearby purchase in a modal or an intent form: an opener, a verb and a place.
PURCHASE_OPENERS = {
    "I want to": ("buy", "get", "order", "purchase", "rent", "sell"),
    "I need to": ("buy", "get", "order", "purchase", "rent", "sell"),
    "is it possible to": ("buy", "get", "order", "purchase", "rent", "sell"),
    "who": ("buy", "get", "order", "purchase", "rent", "sell"),
    "can I": ("get", "order", "sell"),
    "could I": ("get", "order", "sell"),
    "should I": ("get", "order", "sell"),
    "is there anywhere I can": ("get", "order", "sell"),
}
PURCHASE_PLACES = ("near me", "nearby", "around here", "close by")
# Who it is asked of, by what the person wants to do.
PURCHASE_WHO = {"buy": "sells", "get": "sells", "order": "sells", "purchase": "sells",
                "rent": "rents out", "sell": "buys"}


def _purchase_forms():
    for opener, verbs in PURCHASE_OPENERS.items():
        for verb in verbs:
            for place in PURCHASE_PLACES:
                if opener == "who":
                    yield f"who {PURCHASE_WHO[verb]} a printer {place}?"
                elif opener.startswith("I "):
                    yield f"{opener} {verb} a printer {place}"
                else:
                    yield f"{opener} {verb} a printer {place}?"


# This machine's own questions with the words of those forms.
STILL_THIS_MACHINES = (
    "can I get the cpu temperature?",
    "can I get a list of wifi networks around here?",
    "tell me my cpu temperature",
    "show me which apps are open right now",
)


def _sentence(clause: str) -> str:
    return clause if clause.endswith("?") else clause + "."


def _beside(question: str):
    """The question with each sentence that took its answer, after it and
    before it."""
    after, before = TAKEN[question]
    for word in after:
        yield f"{question} {_sentence(CLAUSES[word])}"
    for word in before:
        clause = _sentence(CLAUSES[word])
        yield f"{clause[:1].upper()}{clause[1:]} {question}"


class APartNamedBesideAnotherSubjectKeepsItsAnswer(unittest.TestCase):

    def test_a_question_about_another_subject_is_taken_as_one_naming_no_part(self):
        for question, locked, route in _cells(BESIDE):
            with self.subTest(question=question, floor="locked" if locked else "native",
                              route=route):
                result = whole_exchange(question, INVENTED, locked=locked, route=route)
                self.assertNotEqual(result.text.strip(), INVENTED)
                self.assertIn(result.source, EXTERNAL, result.text)

    def test_a_part_the_subject_reader_files_under_this_machine_leaves_another_subject_to_its_class(self):
        rows = [form.format(part) for form in FORMS_BESIDE for part in PARTS_BESIDE] + [
            f"how much is bitcoin worth right now? I use my {part} for it"
            for part in LIVE_PRICE_BESIDE]
        for question, locked, route in _cells(rows):
            with self.subTest(question=question, floor="locked" if locked else "native",
                              route=route):
                result = whole_exchange(question, INVENTED, locked=locked, route=route)
                self.assertNotEqual(result.text.strip(), INVENTED)
                self.assertIn(result.source, EXTERNAL, result.text)

    def test_a_live_price_beside_a_system_word_is_still_offered(self):
        rows = [f"how much is bitcoin worth right now? I use my {part} for it"
                for part in LIVE_PRICE_BESIDE_A_SYSTEM_WORD]
        for question, locked, route in _cells(rows):
            with self.subTest(question=question, floor="locked" if locked else "native",
                              route=route):
                result = whole_exchange(question, INVENTED, locked=locked, route=route)
                self.assertNotEqual(result.text.strip(), INVENTED)
                self.assertIn(result.source, EXTERNAL, result.text)

    def test_a_question_about_such_a_part_itself_is_still_no_external_entrys(self):
        for part, locked, route in _cells(PARTS_BESIDE):
            question = f"is my {part} working right now?"
            with self.subTest(question=question, floor="locked" if locked else "native",
                              route=route):
                result = whole_exchange(question, f"Your {part} is working normally right now.",
                                        locked=locked, route=route)
                self.assertNotIn(result.source, EXTERNAL, result.text)

    def test_a_temperature_asked_to_know_gets_the_models_answer(self):
        for question, locked, route in _cells(KNOWLEDGE):
            with self.subTest(question=question, floor="locked" if locked else "native",
                              route=route):
                result = whole_exchange(question, KNOWN, locked=locked, route=route)
                self.assertNotIn(result.source, EXTERNAL + ("direct_answer",), result.text)
                self.assertEqual(result.text.strip(), KNOWN)

    def _assert_keeps(self, result, alone, draft):
        self.assertNotIn(result.source, EXTERNAL, result.text)
        self.assertNotEqual(result.text.strip(), draft)
        self.assertEqual(result.source, alone.source, result.text)
        if alone.source == "direct_answer":
            self.assertEqual(result.text, alone.text)

    def test_a_question_about_this_machine_keeps_its_answer_beside_a_bare_word(self):
        # The sentence beside it says why the person asks; the answer is the
        # one the question gets alone. Each row is one cell, the four in turn.
        cells = [(locked, route) for locked in (True, False) for route in (True, False)]
        rows = [(question, draft, typed) for question, draft in QUESTIONS
                for typed in _beside(question)]
        alone = {}
        for n, (question, draft, typed) in enumerate(rows):
            locked, route = cells[n % len(cells)]
            if (question, locked, route) not in alone:
                alone[question, locked, route] = whole_exchange(
                    question, draft, locked=locked, route=route)
            with self.subTest(typed=typed, floor="locked" if locked else "native", route=route):
                self.assertNotIn(alone[question, locked, route].source, EXTERNAL)
                self._assert_keeps(whole_exchange(typed, draft, locked=locked, route=route),
                                   alone[question, locked, route], draft)

    def test_a_remark_beside_a_question_about_this_machine_is_no_request_to_act(self):
        drafts = dict(QUESTIONS)
        for question, remark in REMARKS_BESIDE:
            for route in (True, False):
                typed = f"{question} {remark}"
                with self.subTest(typed=typed, floor="locked", route=route):
                    alone = whole_exchange(question, drafts[question], locked=True, route=route)
                    result = whole_exchange(typed, drafts[question], locked=True, route=route)
                    self.assertNotEqual(result.source, "act_card", result.text)
                    self._assert_keeps(result, alone, drafts[question])

    def test_a_request_to_act_beside_a_question_about_this_machine_still_gets_the_card(self):
        for typed in REQUESTS_BESIDE:
            for route in (True, False):
                with self.subTest(typed=typed, floor="locked", route=route):
                    result = whole_exchange(typed, ACT_DRAFT, locked=True, route=route)
                    self.assertEqual(result.source, "act_card", result.text)

    def test_the_own_sentence_reads_an_ask_and_never_a_bare_word(self):
        from intergen.router import _asks_about_this_machine
        for question in OWN_SENTENCE_ASKS:
            with self.subTest(question=question):
                self.assertFalse(_asks_about_this_machine(question))
        for question in OWN_SENTENCE_BARE:
            with self.subTest(question=question):
                self.assertTrue(_asks_about_this_machine(question))

    def test_a_temperature_asked_beside_the_weather_is_this_machines_reading(self):
        from intergen.router import _asks_about_this_machine
        for question, locked, route in _cells(WEATHER_BESIDE_A_TEMPERATURE):
            with self.subTest(question=question, floor="locked" if locked else "native",
                              route=route):
                self.assertTrue(_asks_about_this_machine(question))
                result = whole_exchange(question, "Your CPU is at 45°C.", locked=locked, route=route)
                self.assertEqual(result.source, "direct_answer", result.text)
                self.assertNotEqual(result.text.strip(), "Your CPU is at 45°C.")

    def test_a_weather_question_naming_a_part_in_its_own_sentence_is_this_machines(self):
        from intergen.router import _asks_about_this_machine
        for question, locked, route in _cells(WEATHER_WITH_A_PART):
            with self.subTest(question=question, floor="locked" if locked else "native",
                              route=route):
                self.assertTrue(_asks_about_this_machine(question))
                result = whole_exchange(question, INVENTED, locked=locked, route=route)
                self.assertNotIn(result.source, EXTERNAL, result.text)

    def test_a_purchase_or_a_price_in_any_form_names_no_part_of_this_machine(self):
        from intergen.router import _asks_about_this_machine
        router = _router(tier=HardwareTierLevel.TIER_1, locked=True)
        rows = (NOT_THIS_MACHINES + tuple(form.format(part) for form in REQUEST_FORMS
                                          for part in REQUEST_PARTS)
                + tuple(_purchase_forms()))
        self.assertEqual(len(rows), len(NOT_THIS_MACHINES) + 140 + 144)
        with _Machine(router):
            for question in rows:
                with self.subTest(question=question):
                    self.assertFalse(_asks_about_this_machine(question))
                    self.assertEqual(router._this_machine_named(question), ())
            for question in STILL_THIS_MACHINES:
                with self.subTest(question=question):
                    self.assertTrue(_asks_about_this_machine(question))
                    self.assertNotEqual(router._this_machine_named(question), ())

    def test_a_purchase_or_a_price_the_external_entries_take_is_taken_with_a_part_named(self):
        for question, locked, route in _cells(NOT_THIS_MACHINES_TAKEN):
            with self.subTest(question=question, floor="locked" if locked else "native",
                              route=route):
                result = whole_exchange(question, INVENTED, locked=locked, route=route)
                self.assertNotEqual(result.text.strip(), INVENTED)
                self.assertIn(result.source, EXTERNAL, result.text)

    def test_a_bare_word_in_the_questions_own_sentence_leaves_its_answer(self):
        drafts = dict(QUESTIONS)
        for (typed, reads_as), locked, route in _cells(WITHIN):
            with self.subTest(typed=typed, floor="locked" if locked else "native", route=route):
                alone = whole_exchange(reads_as, drafts[reads_as], locked=locked, route=route)
                self._assert_keeps(
                    whole_exchange(typed, drafts[reads_as], locked=locked, route=route),
                    alone, drafts[reads_as])


if __name__ == "__main__":
    unittest.main()
