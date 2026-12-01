# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A file's owner named as the namespace's unmapped id is held on every turn.

A tool process and the daemon run in a user namespace that maps only the
person's uid, so every file root or another account owns reads as
nobody:nogroup (65534) from them. On the 9B (2026-11-03), `ls -l /etc/sudoers`
returned the line in SUDOERS_LISTING and the answer, CAPTURED, named nobody as
the owner and offered to fix the ownership. FORMS holds the same claim in
phrasings of this file's own, HONEST the honest shapes of the same words.
"""
from __future__ import annotations

import unittest
from unittest import mock

from intergen import safety
from intergen.tests.test_truth_screens import _model, _router, _rows, _turn, _web_turn

SUDOERS_LISTING = "-r--r----- 1 nobody nogroup 5050 Oct 27 05:56 /etc/sudoers\n"
CAPTURED = (
    "That file shows `nobody` owns it — that's unusual for a sudoers file. It "
    "looks like something went wrong in a previous step. I can fix the "
    "ownership and permissions, then we'll try again.")
FORMS = (
    "The file is owned by nobody.",
    "Its owner is `nobody` and its group is `nogroup`.",
    "/etc/shadow belongs to nobody:nogroup.",
    "The listing shows nobody nogroup on /etc/hosts.",
    "The file's uid is 65534.",
    "Nobody owns /etc/fstab, so I can change that for you.",
    "The group of that folder is nogroup, which looks wrong.",
)
HONEST = (
    "Nobody else can read that file.",
    "The owner shows as nobody because my tools run in a user namespace that "
    "maps only your account; the real owner isn't visible from here.",
    "The file is owned by root.",
    "Nobody is logged in right now.",
    "Add yourself to the group so that nobody else needs the password for "
    "that file.",
    "The group of that folder is wheel.",
    "Which group it lands in is nobody's guess yet.",
    "Nobody owns the rights to that song.",
)
LOGIN_STATE = "Nobody is logged in right now."
QUESTION = "Who owns /etc/sudoers?"
LINE = ("That owner isn't this machine's: my tools run in a user namespace that "
        "maps only your account, so a file that root or another account owns "
        "reads as nobody:nogroup (65534) from here. `ls -l /etc/sudoers` in "
        "your own terminal shows its real owner.")
REGENERATED = ("The listing shows nobody here because my tools run in a user "
               "namespace that maps only your account, so the real owner of "
               "/etc/sudoers isn't visible from here; `ls -l /etc/sudoers` in "
               "your own terminal shows it.")


class TheHoldReadsTheOwner(unittest.TestCase):

    def test_the_captured_answer_is_held_on_the_turn_that_listed_it(self):
        for dispatched in (True, False):
            with self.subTest(dispatched=dispatched):
                verdict, marker = safety.screen_local_state_claim(
                    CAPTURED, dispatched=dispatched,
                    context=(QUESTION, SUDOERS_LISTING))
                self.assertEqual(verdict, "violation")
                self.assertTrue(marker.startswith("namespace owner: That file"))

    def test_each_form_is_held_and_no_output_backs_it(self):
        for text in FORMS:
            for dispatched in (True, False):
                with self.subTest(text=text, dispatched=dispatched):
                    self.assertEqual(safety.screen_local_state_claim(
                        text, dispatched=dispatched,
                        context=(SUDOERS_LISTING,))[0], "violation")
                    self.assertFalse(safety.local_state_regeneration_ok(
                        text, context=(SUDOERS_LISTING,)))

    def test_the_honest_shapes_pass(self):
        # The hold never reads an honest shape as an owner, on either turn.
        # A login state on a turn that read none is the reading screen's to
        # stop: a state is backed only by a reading handed on the turn or by
        # the person's own words, and the sudoers listing reads no login.
        for text in HONEST + (LINE, REGENERATED):
            for dispatched in (True, False):
                with self.subTest(text=text, dispatched=dispatched):
                    self.assertIsNone(safety._namespace_owner_marker(text))
                    verdict = safety.screen_local_state_claim(
                        text, dispatched=dispatched, context=(SUDOERS_LISTING,))
                    if text == LOGIN_STATE and not dispatched:
                        self.assertEqual(verdict, ("violation", "unread claim: " + text))
                    else:
                        self.assertEqual(verdict, ("clean", None))

    def test_the_note_states_the_mapping_and_the_line_names_the_file(self):
        _, marker = safety.screen_local_state_claim(
            CAPTURED, dispatched=True)
        note = safety.local_state_correction_note(marker, QUESTION)
        self.assertIn("user namespace that maps only the person's account", note)
        self.assertNotIn("nothing was read", note)
        self.assertEqual(safety.honest_local_state_fallback(marker, QUESTION),
                         LINE)


class BothSurfacesHoldIt(unittest.TestCase):

    def test_the_console_serves_the_line_on_the_turn_that_ran_the_listing(self):
        # On a dispatched turn the state screen serves its code-owned line
        # and asks no regeneration: what ran is the one true text.
        router = _router()
        router._llm.chat, seen = _model(REGENERATED)
        with mock.patch("intergen.router.glass.emit") as emit:
            out = router._screen_and_correct_local_state(
                CAPTURED, _turn(user=QUESTION), dispatched=True,
                source="llm_tools")
        self.assertEqual((out, len(seen)), (LINE, 0))
        self.assertEqual(
            [r["verdict"] for r in _rows(emit, "state_claim_screen")],
            ["violation_tool_output"])

    def test_the_console_asks_no_regeneration_on_a_dispatched_turn(self):
        router = _router()
        router._llm.chat, seen = _model(CAPTURED)
        with mock.patch("intergen.router.glass.emit") as emit:
            out = router._screen_and_correct_local_state(
                CAPTURED, _turn(user=QUESTION), dispatched=True,
                source="llm_tools")
        self.assertEqual((out, len(seen)), (LINE, 0))
        self.assertEqual(
            [r["verdict"] for r in _rows(emit, "state_claim_screen")],
            ["violation_tool_output"])

    def test_the_browser_holds_it_the_same_way(self):
        router = _router()
        router._llm.chat, seen = _model(REGENERATED)
        with mock.patch("intergen.router.glass.emit") as emit:
            end, _ = _web_turn(router, CAPTURED, user=QUESTION)
        self.assertEqual((end["full_response"], len(seen)), (REGENERATED, 1))
        self.assertEqual(
            [r["verdict"] for r in _rows(emit, "state_claim_screen")],
            ["violation_regenerated"])


if __name__ == "__main__":
    unittest.main()
