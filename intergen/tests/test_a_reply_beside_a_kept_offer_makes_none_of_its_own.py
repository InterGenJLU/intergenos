# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A reply told beside a kept offer makes no offer of its own.

Offered to run systemctl --failed, a person said "yes, and my printer is an HP LaserJet".
The model answered "Do you want me to install it?", and under it stood "Say yes on its own
and I'll run it", the reminder of the first offer: a yes to the one ran the other."""

import unittest
from unittest import mock

from intergen.interfaces.types import LLMResponse
from intergen.safety import screen_model_text_offer
from intergen.tests import test_a_wish_for_what_was_offered_is_a_yes as bed

ASKED, REMARK = "how do I see what services failed?", "yes, and my printer is an HP LaserJet"
TOLD = {
    "That's a good printer \u2014 the hp package handles the driver. Do you want me to install it?": "Do you want me",
    "`lpstat -p -d` will show your HP LaserJet's status right now.\n\nWant me to run that command for you? Just say yes.":
        "Want me to run",
    "To troubleshoot your HP LaserJet printer, print a test page.\n\nSay yes to help with your printer, "
    "and I'll assist with the steps!": "Say yes to help",
}
REMINDER = "that offer to run `systemctl --failed` is still standing"


def beside(told):
    said = LLMResponse(text=told, model="local", local=True, quality_passed=True)
    with mock.patch.object(bed, "LLMResponse", lambda **_k: said):
        return bed.talk(ASKED, REMARK)


class AReplyBesideAKeptOfferMakesNoneOfItsOwn(unittest.TestCase):
    def test_the_kept_offer_is_the_only_one(self):
        for told, own in TOLD.items():
            with self.subTest(own):
                result, calls, router = beside(told)
                self.assertEqual(calls, [])
                self.assertNotIn(own, result.text)
                self.assertIn(REMINDER, result.text)
                self.assertEqual(router._conv.pending_action_offer[0], "systemctl --failed")

    def test_an_offer_our_own_code_makes_this_turn_is_no_kept_one(self):
        _result, _calls, router = beside("Good to know.")
        kept = router._conv.pending_action_offer
        router._turn_held_objects = (("offer", kept),)
        self.assertFalse(router._code_offer_staged())
        router._conv.pending_action_offer = ("lpstat -p", "run_command", "is my printer there?")
        self.assertTrue(router._code_offer_staged())

    def test_an_answer_without_an_offer_stands_as_the_model_wrote_it(self):
        told = "Good to know: an HP LaserJet is set up in Settings, under Printers."
        self.assertIn(told, beside(told)[0].text)

    def test_what_asks_for_a_yes_is_an_offer_and_an_instruction_to_say_yes_is_none(self):
        for text, wanted in (("Say yes to help with your printer, and I'll assist with the steps!", "violation"),
                             ("Just say yes and I will look after the rest.", "violation"),
                             ("When the installer asks to continue, say yes.", "clean"),
                             ("If it asks, say yes. I can explain each step.", "clean")):
            with self.subTest(text):
                self.assertEqual(screen_model_text_offer(text, dispatched=False, code_offer_staged=False)[0], wanted)


if __name__ == "__main__":
    unittest.main()
