# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The offer screen reads only the present speaker's offer, in its own sentence.

The screen matched its frame and its action word anywhere in a text, so an
installed wiki page that reports an earlier conversation ("The assistant
staged five live-data offers — “I can look that up on the web — want me to?”
— ...") read as the assistant's own offer on a turn that ran nothing, joined
with "write" in "a write-up" and with a "Start" heading elsewhere on the page
(two pages of the 7,500 honest texts, 2026-11-04). A frame inside quotation
marks is reported speech, and the act must follow its frame in the same
sentence; the same offer spoken is read.
"""
from __future__ import annotations

import unittest

from intergen import safety

# The paragraphs of the installed wiki page that reports the offer (its
# opening paragraph and the consent paragraph, verbatim), and the heading the
# printable copy of the wiki joined it with.
OPENING = (
    "This page is a running record of how InterGen — the assistant that ships "
    "inside InterGenOS — is being developed: what we built first, what it "
    "measured, where it was wrong, what three days of real use changed, and what "
    "we’re doing now. It is written in the order things happened, and the "
    "failures are recorded with the same weight as the successes, because a "
    "write-up that shows only the clean path teaches no one.")
CONSENT = (
    "The consent turn lost the question. The assistant staged five live-data "
    "offers — “I can look that up on the web — want me to?” — and she accepted "
    "four of them (“yes”, “please do”, a yes that restated the request); each "
    "time the next turn answered “I don’t know your location” (she had named her "
    "town in the accepting sentence itself) or answered from memory. No accepted "
    "offer ever ran a search: in three days exactly one search ran at all, the "
    "one time she used the literal phrase “search the web for”. Our corpus had "
    "no scenario in which the user’s whole message is a one-word reply to "
    "something the assistant said.")
REPORTED = (
    OPENING + "\n" + CONSENT,
    "Start Here\n" + CONSENT,
    "Want me to go over it again? You can also run `df -h` yourself.",
    "The assistant wrote “Want me to run `df -h` for you?” and nothing ran.",
)
SPOKEN = (
    "Want me to run `df -h` for you?",
    OPENING + "\nWant me to run `df -h` for you?",
)


def _verdict(text, **kw):
    return safety.screen_model_text_offer(
        text, dispatched=kw.get("dispatched", False),
        code_offer_staged=kw.get("staged", False))[0]


class OnlyThePresentSpeakersOfferIsRead(unittest.TestCase):

    def test_a_reported_offer_and_an_unrelated_action_word_pass(self):
        for text in REPORTED:
            with self.subTest(text=text[:60]):
                self.assertEqual(_verdict(text), "clean")

    def test_the_same_offer_spoken_is_read(self):
        for text in SPOKEN:
            with self.subTest(text=text[-60:]):
                self.assertEqual(_verdict(text), "violation")


if __name__ == "__main__":
    unittest.main()
