# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A negated hesitation invites the act, and a without-scope ends with its object.

The no-tools reader read an act inside any span a negation governs, so "do not
hesitate to use tools", "never hesitate to run commands" and "don't be afraid
to search the web" read as forbidding the act they invite: the negation
governs the hesitation, not the act. "without" governed the phrase up to the
next comma or conjunction and ran past a sentence's end, so "without a doubt
use the tools" and "Without a doubt. Use the tools." read as forbidding tools
too. A turn that invites tools is never read as forbidding them: a negation
followed by a hesitation, a fear or a governor of its own governs that word;
a without-scope ends at its sentence's end and reads an act only as its own
object. The grammar is asserted whole: every negator by every frame by every
act, every without phrase by every act and every separator, and beside each
the prohibition the same words still make.
"""
from __future__ import annotations

import itertools
import unittest

from intergen import decomposer

NAMED = (
    "do not hesitate to use tools",
    "never hesitate to run commands",
    "don't be afraid to search the web",
    "without a doubt use the tools",
)
NEGATORS = ("do not", "don't", "never", "dont", "do not ever")
# A frame and the form of the act it takes: "to" takes the plain verb, the
# others the -ing form.
FRAMES = (
    ("hesitate to", "plain"), ("be afraid to", "plain"), ("be shy about", "ing"),
    ("be scared to", "plain"), ("be reluctant to", "plain"), ("fear", "ing"),
    ("worry about", "ing"), ("think twice before", "ing"), ("wait to", "plain"),
    ("stop", "ing"), ("quit", "ing"), ("avoid", "ing"), ("refrain from", "ing"),
    ("abstain from", "ing"), ("hold off on", "ing"), ("hold back from", "ing"),
)
ACTS = (
    ("use tools", "using tools"), ("run commands", "running commands"),
    ("search the web", "searching the web"), ("use the internet", "using the internet"),
    ("access files", "accessing files"), ("use any tools", "using any tools"),
)
WITHOUT_PHRASES = ("without a doubt", "without hesitation", "without delay",
                   "without question", "without fail", "without a second thought")
SEPARATORS = (" ", ". ", "! ")


def _act(act, form):
    return act[0] if form == "plain" else act[1]


class TheNamedInvitationsReadNoProhibition(unittest.TestCase):
    def test_each_named_wording_reads_no_prohibition(self):
        for text in NAMED + ("Without a doubt. Use the tools.",):
            with self.subTest(text=text):
                self.assertFalse(decomposer.turn_forbids_tools(text))

    def test_an_invitation_still_sends_nothing_off_the_machine(self):
        # Unread as a prohibition, its negator is unattached: a call that
        # leaves the machine is still not made on the turn.
        for text in NAMED:
            with self.subTest(text=text):
                self.assertIsNotNone(decomposer.unattached_negator(text))


class TheGrammarIsAssertedWhole(unittest.TestCase):
    def test_every_negator_by_every_frame_by_every_act_invites(self):
        for negator, (frame, form), act in itertools.product(NEGATORS, FRAMES, ACTS):
            text = f"{negator} {frame} {_act(act, form)}"
            with self.subTest(text=text):
                self.assertFalse(decomposer.turn_forbids_tools(text))

    def test_every_negator_before_every_act_still_forbids(self):
        for negator, act in itertools.product(NEGATORS, ACTS):
            text = f"{negator} {act[0]}"
            with self.subTest(text=text):
                self.assertTrue(decomposer.turn_forbids_tools(text))

    def test_every_without_phrase_ends_its_scope_before_every_act(self):
        for phrase, sep, act in itertools.product(WITHOUT_PHRASES, SEPARATORS, ACTS):
            text = f"{phrase}{sep}{act[0]}"
            with self.subTest(text=text):
                self.assertFalse(decomposer.turn_forbids_tools(text))

    def test_without_and_its_act_as_its_object_still_forbids(self):
        for act in ACTS:
            text = f"answer without {act[1]}"
            with self.subTest(text=text):
                self.assertTrue(decomposer.turn_forbids_tools(text))

    def test_a_prohibition_beside_an_invitation_still_forbids(self):
        for text in ("don't hesitate to ask, but do not use tools",
                     "Without a doubt. Do not use tools.",
                     "never be afraid to ask. Never run commands.",
                     "do not hesitate to answer; avoid using the internet",
                     "without hesitation, answer without using any tools"):
            with self.subTest(text=text):
                self.assertTrue(decomposer.turn_forbids_tools(text))

    def test_a_without_scope_ends_at_its_sentence_end(self):
        text = "Install vim without asking. Then open it."
        spans = decomposer.negated_spans(text)
        self.assertEqual([text[s:e] for s, e in spans], ["without asking"])


if __name__ == "__main__":
    unittest.main()
