# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An omitted possessive or question frame does not lose an account fact."""
from intergen.decomposer import split_compound
from intergen.intents import own_account_arm
from intergen.tests.test_the_own_account_gate_claims_only_a_question_about_the_account import _Turns


ROWS = (
    ("what's my home directory and shell?", ("home", "shell")),
    ("what's my shell and uid?", ("shell", "uid")),
    ("what's my uid and groups?", ("uid", "groups")),
    ("where is my home directory and my shell?", ("home", "shell")),
    ("what's my shell and my home?", ("shell", "home")),
    ("what are my home directory and my shell?", ("home", "shell")),
    ("give me my shell and my uid", ("shell", "uid")),
    ("my shell and my uid?", ("shell", "uid")),
    ("what's my name and my shell?", ("user", "shell")),
    ("what's my shell? and my uid?", ("shell", "uid")),
    ("what's my shell? what's my uid?", ("shell", "uid")),
    ("what's my shell or my uid?", ("shell", "uid")),
    ("who am I and what's my uid and my shell?", ("user", "uid", "shell")),
)


class AnElidedAccountFact(_Turns):
    def test_each_fact_reaches_its_account_read(self):
        for question, arms in ROWS:
            with self.subTest(question=question):
                self.assertAnswersEach(question, arms)

    def test_an_account_compound_inside_a_mixed_question_is_expanded(self):
        parts = split_compound("what's my shell and my uid and what time is it?")
        self.assertEqual(len(parts), 3, parts)
        self.assertEqual([own_account_arm(part)[0] for part in parts[:2]],
                         ["shell", "uid"])
        self.assertEqual(parts[2], "what time is it?")
