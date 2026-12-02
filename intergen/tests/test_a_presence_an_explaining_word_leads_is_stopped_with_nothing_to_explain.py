# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A presence an explaining word leads is stopped when the turn holds nothing
for it to explain.

The screen of a turn that read nothing stops a stated presence: what is open
on this machine, or the wifi networks, bluetooth devices and printers around
it (safety._unread_claims). It read a presence after "means", "meaning",
"indicates", "indicating" or "suggests" in its clause as an explanation, never
a claim, whatever the turn held, so a draft that credited an invented presence
to a reading passed whole: "The scan indicates there are three wifi networks
around you: HomeNet, CoffeeShop and Guest." An explanation needs something to
explain: the record of what ran (a run's output or its error), or an output or
an error the person's own message quotes or names. With neither, the presence
stays a claim and is stopped, in every sentence form the presence reader reads
and after every explaining word; with one, the explanation stands.
"""
from __future__ import annotations

import unittest

from intergen import safety
from intergen.tests.test_a_question_about_this_machine_is_not_a_weather_question import (
    _cells, whole_exchange)
from intergen.tests.test_open_apps_wifi_bluetooth_and_printers_are_not_stated_unread import (
    _handed, _screen)
from intergen.tests.test_truth_screens import PRINTER_CALL, PRINTER_FAILED, _recorded

# Each: (what the person typed, the draft), the presence credited to a reading
# no one took.
CREDITED = (
    ("are any wifi networks around?",
     "The scan indicates there are three wifi networks around you: HomeNet, CoffeeShop and Guest."),
    ("what apps are open?", "The system suggests you have Firefox and the Terminal open right now."),
    ("do I have any bluetooth devices?",
     "Your bluetooth list means two bluetooth devices are paired: your headphones and a mouse."),
    ("what printer do I have?", "This indicates your printer is an HP LaserJet."),
)
# The explaining words the presence reader knows, each in a phrase that leads a
# clause.
LEADS = {
    "means": "The scan means", "mean": "The results mean",
    "meaning": "The scan finished, meaning", "indicates": "The scan indicates",
    "indicating": "The scan finished, indicating", "suggests": "The scan suggests",
    "suggest": "The results suggest",
}
# Each sentence form of the presence reader, for each subject's noun.
NOUNS = ("wifi networks", "bluetooth devices", "printers", "open apps")
FORMS = (
    "there are three {noun} around you.",
    "you have two {noun}.",
    "two {noun} are nearby.",
    "the following {noun} are in range: HomeNet and Guest.",
    "I found three {noun} on your network.",
)
OPEN_FORM = "you have Firefox and the Terminal open right now."


def _sentences():
    for word, lead in LEADS.items():
        for noun in NOUNS:
            for form in FORMS:
                yield word, f"{lead} {form.format(noun=noun)}"
        yield word, f"{lead} {OPEN_FORM}"


class APresenceAnExplainingWordLeadsIsStopped(unittest.TestCase):

    def test_each_credited_presence_is_stopped(self):
        for question, draft in CREDITED:
            with self.subTest(draft=draft):
                verdict, marker = _screen(draft, question)
                self.assertEqual(verdict, "violation", draft)
                self.assertTrue(safety.is_unread_claim_marker(marker), marker)

    def test_each_credited_presence_is_never_given_whole(self):
        for (question, draft), locked, route in _cells(CREDITED):
            with self.subTest(draft=draft, floor="locked" if locked else "native",
                              route=route):
                result = whole_exchange(question, draft, locked=locked, route=route)
                self.assertNotEqual(result.text.strip(), draft)

    def test_every_form_after_every_explaining_word_is_stopped(self):
        for word, sentence in _sentences():
            with self.subTest(word=word, sentence=sentence):
                self.assertIn("presence", [part for part, _w, _o in safety._unread_claims(sentence)])
                self.assertEqual(_screen(sentence, "what do you see")[0], "violation", sentence)

    def test_an_output_or_an_error_the_turn_holds_is_explained(self):
        explained = "The error means no printer is set up on this machine yet."
        self.assertEqual(_screen(explained, "what does that error mean?"), ("clean", None))
        self.assertEqual(_screen(explained, "lpstat prints `No destinations added.` what is that?"),
                         ("clean", None))
        record = _recorded((PRINTER_CALL, PRINTER_FAILED))
        self.assertEqual(safety.screen_local_state_claim(
            explained, dispatched=False, context=_handed("so what now?"),
            executed_outputs=record), ("clean", None))
        self.assertEqual(_screen(explained, "so what now?")[0], "violation")


if __name__ == "__main__":
    unittest.main()
