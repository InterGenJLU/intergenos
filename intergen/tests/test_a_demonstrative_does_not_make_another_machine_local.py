# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A demonstrative preserves the adjective naming a different machine."""
import pytest
from intergen import intents
from intergen.tests.test_a_declined_foreign_object_is_answered_by_the_code import _Elsewhere

OTHER = ('other', 'remote', 'second', 'different', 'neighbouring', 'next',
         'spare', 'backup', 'work')


@pytest.mark.parametrize('adjective', OTHER)
@pytest.mark.parametrize('machine', ('machine', 'laptop', 'server', 'computers'))
def test_the_arm_and_place_reader_agree_on_another_machine(adjective, machine):
    question = f"am I an admin on this {adjective} {machine}?"
    assert intents.own_account_arm(question) is None
    assert intents.another_place_named(question) == f"on this {adjective} {machine}"


@pytest.mark.parametrize('adjective', ('very', 'same', 'current', 'local', 'own'))
def test_this_machine_adjectives_retain_the_account_read(adjective):
    question = f"am I an admin on this {adjective} laptop?"
    assert intents.own_account_arm(question) is not None
    assert intents.another_place_named(question) is None


class RoutePlace(_Elsewhere):
    def test_the_other_account_is_not_read_and_the_other_action_is_not_dispatched(self):
        for question in ("am I an admin on this other laptop?",
                         "what's my uid on these other computers?",
                         "install nginx on this remote server"):
            with self.subTest(question=question):
                result = self._asked_once(question)
                self.assertEqual(self.dispatched, [])
                self.assertNotIn('Yes', result.text)
