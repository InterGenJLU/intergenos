# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An account record answers only a qualifier that preserves its fact."""
from intergen import intents
from intergen.tests.test_the_own_account_gate_claims_only_a_question_about_the_account import _Turns


CASES = (
    ('what groups am I in in a shell script?', False),
    ('what groups am I in without a password?', False),
    ('what groups am I in at home?', False),
    ('which groups do I belong to in a shell script?', False),
    ('which groups do I belong to without a password?', False),
    ('which groups do I belong to at home?', False),
    ('list my groups in a shell script?', False),
    ('list my groups without a password?', False),
    ('list my groups at home?', False),
    ('am I in any group in a shell script?', False),
    ('am I in any group without a password?', False),
    ('am I in any group at home?', False),
    ('am I in a group in a shell script?', False),
    ('am I in a group without a password?', False),
    ('am I in a group at home?', False),
    ('am I in some group in a shell script?', False),
    ('am I in some group without a password?', False),
    ('am I in some group at home?', False),
    ('am I in every group in a shell script?', False),
    ('am I in every group without a password?', False),
    ('am I in every group at home?', False),
    ('which group am I in in a shell script?', False),
    ('which group am I in without a password?', False),
    ('which group am I in at home?', False),
    ('am I in the wheel group in a shell script?', False),
    ('am I in the wheel group without a password?', False),
    ('am I in the wheel group at home?', False),
    ('am I in the sudo group in a shell script?', False),
    ('am I in the sudo group without a password?', False),
    ('am I in the sudo group at home?', False),
    ('am I an administrator in a shell script?', True),
    ('am I an administrator without a password?', True),
    ('am I an administrator at home?', False),
    ('do I have root in a shell script?', True),
    ('do I have root without a password?', True),
    ('do I have root at home?', False),
    ('do I have sudo rights in a shell script?', True),
    ('do I have sudo rights without a password?', True),
    ('do I have sudo rights at home?', False),
    ('can I use sudo in a shell script?', True),
    ('can I use sudo without a password?', True),
    ('can I use sudo at home?', False),
    ('am I in the sudoers in a shell script?', True),
    ('am I in the sudoers without a password?', True),
    ('am I in the sudoers at home?', False),
    ('what shell do I use in a shell script?', True),
    ('what shell do I use without a password?', False),
    ('what shell do I use at home?', False),
    ("what's my login shell in a shell script?", False),
    ("what's my login shell without a password?", False),
    ("what's my login shell at home?", False),
    ('where is my home directory in a shell script?', False),
    ('where is my home directory without a password?', False),
    ('where is my home directory at home?', False),
    ("what's my home folder in a shell script?", False),
    ("what's my home folder without a password?", False),
    ("what's my home folder at home?", False),
    ("what's my uid in a shell script?", False),
    ("what's my uid without a password?", False),
    ("what's my uid at home?", False),
    ('what user id am I in a shell script?', False),
    ('what user id am I without a password?', False),
    ('what user id am I at home?', False),
    ('what is my home directory and my shell in a shell script?', False),
    ('what is my home directory and my shell without a password?', False),
    ('what is my home directory and my shell at home?', False),
 )


class AccountQualifiers(_Turns):
    def test_the_account_rows_keep_their_meaning(self):
        for question, changed in CASES:
            with self.subTest(question=question):
                if changed:
                    self.assertIsNone(intents.own_account_arm(question))
                    self.assertNotClaimed(question)
                    continue
                result = self._cell(question)
                self.assertEqual(self.asked, [], result.text)
                self.assertTrue(self._reads(), result.text)
                self.assertNotEqual(result.source, "current_data_offer")
                if "at home" in question:
                    self.assertIn("On this machine, ", result.text)
                    self.assertIn("; I can only read this machine.", result.text)
                    self.assertNotIn("Yes.", result.text)
                    self.assertNotIn("No.", result.text)

    def test_the_scope_is_one_sentence_with_the_reading(self):
        result = self._cell("what's my login shell at home?")
        self.assertEqual(result.text, "On this machine, your login shell is "
                         + self.truth["shell"] + "; I can only read this machine.")
