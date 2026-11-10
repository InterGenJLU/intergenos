# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""All of this machine is still this machine.

THE DEFECT. The place readers decide whether the place a sentence closes on is
this machine or another one (intents.another_place_named and, for an action,
ConversationRouter._action_place). A machine word after "my", "the" or "our"
names this machine, alone or behind one of the local adjectives ("my own
laptop", "the local system"). Any other adjective named another machine, and
"whole" and "entire" were among them: "remove htop from the whole system" was
read as an act on another place and answered "I only read this machine, and no
reading here answers this." in place of the removal's card, while "remove htop
from the system" reached it. Every action tool declined the same way ("restart
cups on the whole system", "open firefox on the whole system"), and a question
closing on the phrase was scoped away from this machine as well.

THE RULE these cells hold the readers to. The whole of ONE machine is that
machine: "whole" and "entire" are read like the local adjectives before a word
that names a single machine (intents._THIS_MACHINE_WORDS) and after "this" or
"these". A network or a home holds other machines as well, so all of it is not
this machine, and those two stay as they were. An adjective of another machine
("other", "remote") and a place that names one ("that server", "another
machine") still name another place.

The act itself, through the route to its card, is held by
test_a_package_act_the_destructive_barrier_fires_on_is_the_barriers.py and
test_the_barrier_is_asked_before_any_stage_dispatches_a_package_act.py.
"""
from __future__ import annotations

import unittest

from intergen import intents
from intergen.tests.test_truth_screens import _router

WHOLE = ("whole", "entire")
ONE_MACHINE = intents._THIS_MACHINE_WORDS
HOLDS_OTHER_MACHINES = ("network", "home")
# A tool's table-built act and its own words for it.
ACTS = (
    ("manage_packages", "remove htop"),
    ("manage_services", "restart cups"),
    ("open_application", "open firefox"),
    ("run_command", "run uname -r"),
    ("take_screenshot", "take a screenshot"),
    ("write_file", "write hello to /tmp/example.txt"),
)


class AllOfThisMachineIsThisMachineTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.router = _router()

    def test_the_words_that_name_one_machine_are_the_nine(self):
        self.assertEqual(len(ONE_MACHINE), 9)
        self.assertFalse(set(HOLDS_OTHER_MACHINES) & set(ONE_MACHINE))
        self.assertTrue(set(HOLDS_OTHER_MACHINES) <= set(intents._MACHINES))

    def test_the_whole_of_one_machine_is_no_other_place(self):
        for adjective in WHOLE:
            for machine in ONE_MACHINE:
                if machine in intents._LOCAL_CONTEXT_WORDS:
                    continue  # "desktop" is also a folder; its own reader keeps it
                for determiner in ("my", "the", "our", "this"):
                    for preposition in ("from", "on"):
                        text = (f"remove htop {preposition} {determiner} "
                                f"{adjective} {machine}")
                        with self.subTest(text=text):
                            self.assertIsNone(intents.another_place_named(text))
                            self.assertIsNone(
                                self.router._action_place("manage_packages", text))

    def test_every_action_tool_keeps_the_act_here(self):
        for tool, act in ACTS:
            for closing in ("from the whole system", "on the whole system",
                            "on my entire computer", "on this whole machine"):
                with self.subTest(tool=tool, closing=closing):
                    self.assertIsNone(
                        self.router._action_place(tool, f"{act} {closing}"))

    def test_a_question_closing_on_the_whole_machine_is_asked_of_this_one(self):
        for text in ("what's my kernel on the whole system?",
                     "how much disk space is used on my entire computer?"):
            with self.subTest(text=text):
                self.assertIsNone(intents.another_place_named(text))

    def test_all_of_a_network_or_a_home_is_not_this_machine(self):
        for adjective in WHOLE:
            for place in HOLDS_OTHER_MACHINES:
                for determiner in ("my", "the", "our"):
                    text = f"remove htop from {determiner} {adjective} {place}"
                    with self.subTest(text=text):
                        self.assertIsNotNone(intents.another_place_named(text))
                        self.assertIsNotNone(
                            self.router._action_place("manage_packages", text))

    def test_another_machine_is_still_another_place(self):
        for tool, act in ACTS:
            for closing in ("on that server", "on another machine", "at home",
                            "on the other system", "on the remote machine",
                            "on this other machine", "on my whole other computer"):
                with self.subTest(tool=tool, closing=closing):
                    self.assertIsNotNone(
                        self.router._action_place(tool, f"{act} {closing}"))


if __name__ == "__main__":
    unittest.main()
