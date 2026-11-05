# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Ambiguous clock-shaped phrases do not select a zone filename."""
import pytest
from intergen import intents
from intergen.tests.test_a_declined_foreign_object_is_answered_by_the_code import _Elsewhere


@pytest.mark.parametrize('question', ('easter date?', 'christmas date?', 'wake time?',
    'pacific time?', 'eastern time?', 'central time?', 'zulu time?',
    'reunion date?', 'resolute date?', 'center date?', 'troll date?'))
def test_a_missing_or_ambiguous_place_goes_to_the_model(question):
    case = _Elsewhere()
    result = case._asked_once(question)
    assert not case.dispatched, (case.dispatched, result.text)
    assert case.asked
    assert intents.another_place_named(question) is None


# The zone each question names: the grader reads that zone, never any zone.
NAMED = {'Tokyo time?': 'Asia/Tokyo', 'Paris date?': 'Europe/Paris', 'Japan time?': 'Asia/Tokyo',
         'Christmas Island time?': 'Indian/Christmas', 'Pacific/Easter date?': 'Pacific/Easter',
         'UTC time?': 'UTC'}


@pytest.mark.parametrize('question', tuple(NAMED))
def test_a_named_place_keeps_its_zone(question):
    case = _Elsewhere()
    result = case._asked_once(question)
    assert case.dispatched, result.text
    assert not case.asked
    assert case.dispatched[0][1]['command'].split()[1] == 'TZ=' + NAMED[question], case.dispatched
