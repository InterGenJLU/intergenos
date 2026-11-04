# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Closing words keep an account question on its account database read."""
from intergen import intents
from intergen.tests.test_the_own_account_gate_claims_only_a_question_about_the_account import (
    _Turns)


ARMS = (("what groups am I in", "groups"), ("am I in the wheel group", "named_group"),
        ("do I have root", "admin"), ("what's my shell", "shell"),
        ("where is my home directory", "home"), ("what's my uid", "uid"),
        ("who am I", "user"))


class AccountClosings(_Turns):
    def test_local_machine_words(self):
        for question, arm in ARMS:
            for tail in ("on my own laptop", "on my local machine", "on the local machine",
                         "on my current computer", "on the present workstation",
                         "on my local server", "on the current host", "on my own device",
                         "on this very laptop", "in this local computer", "on this host",
                         "on these hosts", "on this memory server", "on this kernel server"):
                with self.subTest(question=question, tail=tail):
                    self.assertAnswers(f"{question} {tail}?", arm)
                    self.assertIsNone(intents.another_place_named(f"{question} {tail}?"))

    def test_current_account_question_has_no_web_offer(self):
        for question, arm in ARMS:
            for place in ("on that server", "on my other laptop", "in a docker container"):
                for close in (" right now?", ", right now?", " at this moment?", " at present?"):
                    with self.subTest(question=question, place=place, close=close):
                        result = self._cell(question + " " + place + close)
                        self.assertNotEqual(result.source, "current_data_offer")
                        self.assertEqual(self.dispatched, [])
                        self.assertEqual(self.asked, [])

    def test_comma_courtesy_without_question_mark(self):
        for question, arm in (("what's my shell, thanks", "shell"),
                              ("what groups am I in, please", "groups"),
                              ("who am I, thanks", "user")):
            with self.subTest(question=question):
                self.assertAnswers(question, arm)
        result = self._cell("what's my shell on that server, thanks")
        self.assertEqual(self.dispatched, [])
        self.assertEqual(self.asked, [])
        self.assertTrue(result.handled)

    def test_qualifiers_leave_the_account_fact_unchanged(self):
        for question, arm in ARMS:
            for tail in (("at home",) if arm == "admin" else
                         ("without a password", "in a shell script", "at home")):
                with self.subTest(question=question, tail=tail):
                    self.assertAnswers(f"{question} {tail}?", arm)

    def test_a_question_about_every_group_answers_no(self):
        result = self._cell("am I in every group?")
        self.assertTrue(result.text.startswith("No. The account database lists you in "), result.text)

    def test_an_unclaimed_account_context_reads_no_selector_word(self):
        for question, _arm in ARMS:
            for noun in ("hostname", "memory", "kernel", "ram", "uptime"):
                with self.subTest(question=question, noun=noun):
                    self._cell(f"{question} on this {noun}?")
                    self.assertEqual(self.dispatched, [])
                    self.assertTrue(self.asked)

    def test_a_compounds_place_governs_all_account_parts(self):
        for first in ("what's my shell", "what's my shell right now"):
            for second in ("what's my uid", "my uid"):
                for close in ("on that server", "on that server right now"):
                    question = f"{first} and {second} {close}?"
                    with self.subTest(question=question):
                        result = self._cell(question)
                        self.assertEqual(result.text,
                                         "I only read this machine, and no reading here answers this.")
                        self.assertEqual(self.dispatched, [])
                        self.assertEqual(self.asked, [])

    def test_a_time_word_inside_an_account_compound_has_no_web_offer(self):
        for question in ("what's my shell right now and my uid?",
                         "what's my shell right now and what's my uid?",
                         "what's my shell and my uid right now?"):
            with self.subTest(question=question):
                self.assertAnswersEach(question, ("shell", "uid"))
