# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A keyword or fallback reading belongs to the sentence asking for it."""

from __future__ import annotations

import unittest
from unittest import mock

from intergen.intents import register_all_intents
from intergen.interfaces.types import ToolCall, ToolResult
from intergen.provenance import Provenance
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher
from intergen.tests.test_a_reading_answers_only_a_question import (
    ACTIONS, CACHE_SUBJECTS, QUESTIONS, RELAY, STATEMENTS)


class ReadingStagesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matcher = SemanticMatcher(embedder=None)
        register_all_intents(cls.matcher)

    def router(self):
        r = ConversationRouter.__new__(ConversationRouter)
        r._semantic = self.matcher
        r._tools = mock.Mock()
        r._installed_application_named = lambda name: None
        r._append_history = mock.Mock()
        r._trail_note = mock.Mock()
        r._template_synthesis = mock.Mock(return_value="a recorded reading")
        r.dispatched = []

        def execute(tool, text, *, barrier_read=False, answer_a_removal=False):
            arguments = r._extract_arguments(tool, text)
            if arguments is None:
                return None, None
            call = ToolCall(name=tool, arguments=arguments,
                            call_id="reading", source_of_request=Provenance.USER_DIRECT)
            result = ToolResult(call_id=call.call_id, name=call.name,
                                content="recorded-host", success=True, executed=True)
            r.dispatched.append(call)
            return call, result

        r._execute_tool_for_intent = mock.Mock(side_effect=execute)
        return r

    def test_keyword_does_not_claim_a_reading_from_a_statement_or_relay(self):
        for form in STATEMENTS + ACTIONS + QUESTIONS:
            text = form.format(n="hostname")
            variants = [RELAY + text]
            if form not in QUESTIONS:
                variants.append(text)
            for turn in variants:
                with self.subTest(turn=turn):
                    r = self.router()
                    normalized = self.matcher._normalize_input(turn)
                    self.assertNotEqual(r._keyword_claim(normalized).intent_id,
                                        "system_info")

    def test_guard_never_dispatches_a_statement_action_or_relay(self):
        for words, _reading in CACHE_SUBJECTS.values():
            for form in STATEMENTS + ACTIONS + QUESTIONS:
                text = form.format(n=words)
                variants = [RELAY + text]
                if form not in QUESTIONS:
                    variants.append(text)
                for turn in variants:
                    with self.subTest(turn=turn):
                        r = self.router()
                        normalized = self.matcher._normalize_input(turn)
                        answer = r._try_deterministic_fallback(normalized)
                        self.assertFalse(answer.handled)
                        self.assertEqual(r.dispatched, [])

    def test_guard_keeps_questions_requests_and_terse_asks(self):
        for words, _reading in CACHE_SUBJECTS.values():
            for form in QUESTIONS:
                turn = form.format(n=words)
                with self.subTest(turn=turn):
                    r = self.router()
                    answer = r._try_deterministic_fallback(
                        self.matcher._normalize_input(turn))
                    self.assertEqual(r._execute_tool_for_intent.call_count, 1)
                    self.assertEqual(answer.handled, bool(r.dispatched))

    def test_keyword_selects_from_the_question_and_keeps_the_original_turn(self):
        r = self.router()
        turn = "I changed the hostname. What's my kernel?"
        answer = r._try_keyword_match(turn)
        self.assertTrue(answer.handled)
        r._execute_tool_for_intent.assert_called_once_with(
            "run_command", "What's my kernel?", barrier_read=False, answer_a_removal=True)
        r._template_synthesis.assert_called_once_with(
            "What's my kernel?", "recorded-host", "run_command",
            succeeded=True, call=r.dispatched[0])
        self.assertEqual(r._append_history.call_args.args[0], turn)

    def test_guard_selects_from_the_question_and_keeps_the_original_turn(self):
        r = self.router()
        turn = "I changed the hostname. What's my kernel?"
        answer = r._try_deterministic_fallback(turn)
        self.assertTrue(answer.handled)
        r._execute_tool_for_intent.assert_called_once_with(
            "run_command", "What's my kernel?")
        self.assertEqual(r._append_history.call_args.args[0], turn)

    def test_explicit_command_stays_an_action_request(self):
        r = self.router()
        answer = r._try_keyword_match("run uname -r")
        self.assertTrue(answer.handled)
        r._execute_tool_for_intent.assert_called_once_with(
            "run_command", "run uname -r", barrier_read=False, answer_a_removal=True)

    def test_bare_inventory_subjects_keep_their_keyword_claim(self):
        for text in ("system health", "lspci", "df -h", "free -h", "uname -a"):
            with self.subTest(text=text):
                self.assertEqual(self.router()._keyword_claim(text).intent_id, "system_info")

    def test_conjugated_show_request_keeps_its_reading(self):
        r = self.router()
        answer = r._try_keyword_match("just shows the kernel version")
        self.assertTrue(answer.handled)
        self.assertEqual(r.dispatched[0].arguments, {"command": "uname -r"})
        for text in ("it shows the kernel version", "shows the kernel version broke",
                     RELAY + "just shows the kernel version"):
            with self.subTest(text=text):
                self.assertFalse(self.router()._try_keyword_match(text).handled)

    def test_find_out_requests_keep_the_reading_and_howtos_do_not_take_one(self):
        for text in ("find out how much disk space I have",
                     "find out what's eating all my memory",
                     "I changed the hostname. Find out what kernel I have."):
            with self.subTest(text=text):
                r = self.router()
                self.assertTrue(r._try_deterministic_fallback(text).handled)
                self.assertEqual(len(r.dispatched), 1)
        for text in ("find out how to update the kernel",
                     "find out how do I check memory",
                     RELAY + "find out how much disk space I have"):
            with self.subTest(text=text):
                r = self.router()
                self.assertFalse(r._try_deterministic_fallback(text).handled)
                self.assertEqual(r.dispatched, [])


if __name__ == "__main__":
    unittest.main()
