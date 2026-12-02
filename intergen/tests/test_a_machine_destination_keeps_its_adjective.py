# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A machine noun retains its destination when an adjective also names a time."""
import pytest
from intergen.tests.test_a_declined_foreign_object_is_answered_by_the_code import _Elsewhere
from intergen.tests.held_decline import HELD, held_place


@pytest.mark.parametrize('action', ('install nginx', 'remove firefox', 'open firefox',
                                  'take a screenshot', 'kill firefox'))
@pytest.mark.parametrize('machine', ('system', 'systems', 'server', 'machine'))
def test_an_action_on_the_next_machine_never_runs_here(action, machine):
    case = _Elsewhere()
    answer = case._asked_once(f'{action} on this next {machine}')
    assert case.dispatched == []
    assert case.asked == []
    assert held_place(answer.text, f'{action} on this next {machine}') == f'on this next {machine}', answer.text


@pytest.mark.parametrize('adjective', ('next', 'other', 'remote'))
@pytest.mark.parametrize('machine', ('system', 'systems', 'server', 'machine'))
def test_an_account_on_another_system_is_not_guessed(adjective, machine):
    case = _Elsewhere()
    answer = case._asked_once(f'am I an admin on this {adjective} {machine}?')
    assert case.dispatched == []
    assert case.asked == []
    assert held_place(answer.text, f'am I an admin on this {adjective} {machine}?') == f'on this {adjective} {machine}', answer.text


@pytest.mark.parametrize('machine', ('system', 'systems', 'server', 'machine'))
def test_a_reading_on_the_next_machine_names_its_local_scope(machine):
    case = _Elsewhere()
    answer = case._asked_once(f"what's my kernel on this next {machine}?")
    assert case.asked == []
    assert answer.text.startswith("This is this machine's answer; I didn't look anywhere else:")
    assert case.dispatched == [('run_command', {'command': 'uname -r'})]
