# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Conversational lead-ins preserve the actual reading question."""
import pytest
from intergen import intents
from intergen.tests.test_a_declined_foreign_object_is_answered_by_the_code import _Elsewhere


@pytest.mark.parametrize('lead', ('on second thought', 'in that case,',
    'in the meantime,', 'at last', 'in short'))
@pytest.mark.parametrize('question', ('what time is it?', "what's my ip?",
    "what's my hostname?"))
def test_the_leading_phrase_is_not_the_readings_place(lead, question):
    text = lead + ' ' + question
    assert intents.another_place_named(text) is None
    case = _Elsewhere()
    result = case._asked_once(text)
    assert case.dispatched, result.text
    assert not case.asked
    assert "couldn't resolve" not in result.text
