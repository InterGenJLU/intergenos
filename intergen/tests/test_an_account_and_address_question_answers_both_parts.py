# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An address answer must not consume the account question beside it."""
from unittest import mock

from intergen.interfaces.types import AnswerLinkage, RouteResult
from intergen.decomposer import detect_compound, split_compound
from intergen.tests.test_the_own_account_gate_claims_only_a_question_about_the_account import (
    ENTRY_READ, ID_READ, REPLY, _Turns, _without_scope)


class AnAccountAndAddressQuestion(_Turns):
    def test_a_prohibition_is_not_two_requests(self):
        for question in ("do not read my shell and my uid",
                         "never read my IP address and my shell"):
            with self.subTest(question=question):
                self.assertFalse(detect_compound(question))
                self.assertEqual(split_compound(question), [question])

    def test_both_orders_reach_both_readers(self):
        rows = (
            ("what's my shell and my IP address?", "shell"),
            ("what's my uid and my IP address?", "uid"),
            ("where is my home directory and my IP address?", "home"),
            ("what are my groups and my IP address?", "groups"),
            ("who am I and my IP address?", "user"),
            ("am I an admin and my IP address?", "admin"),
            ("what's my IP address and my shell?", "shell"),
            ("what's my IP address and my uid?", "uid"),
            ("what's my IP address and my home directory?", "home"),
            ("what's my IP address and my groups?", "groups"),
        )
        answer = RouteResult(text="The address reader answered this clause.",
                             source="ip_answer", handled=True,
                             answer_linkage=AnswerLinkage(kind="code", renderer="ip_handler"))
        for question, arm in rows:
            with self.subTest(question=question), mock.patch.object(
                    self.router, "_answer_ip_query", return_value=answer) as address:
                result = self._cell(question)
                self.assertEqual(self._reads(), [ENTRY_READ if arm in ("shell", "home") else ID_READ])
                self.assertEqual(self.asked, [])
                address.assert_called_once()
                self.assertRegex(_without_scope(result.text), REPLY[arm])
                self.assertIn(answer.text, result.text)
