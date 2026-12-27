# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A general question can mention the weather without asking for a forecast."""
import pytest

from intergen.tests.routing_suite import harness
from intergen.tests.test_a_re_entry_never_asks_the_model import _conversation, _model_handed


@pytest.fixture(scope="module", params=("locked", "native"))
def h(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset({"sshd.service"}))
    try:
        yield made
    finally:
        made.close()


@pytest.mark.parametrize("question", (
    "What temperature does water boil at?",
    "What's the difference between weather and climate?",
    "What is the average human body temperature?",
    "What is weather?",
    "What temperature does ice melt at?",
    "How hot does water need to be to boil?",
    "What is the record for the most rain in a day?",
    "What causes rain?",
    "How is temperature measured?",
    "What is the history of weather forecasting?",
    "How does rain affect the soil?",
    "How are weather and climate different?",
    "What is the freezing temperature of water?",
    "What is the definition of weather?",
    "Why does it snow?",
))
def test_general_question_reaches_the_model(h, monkeypatch, question):
    _conversation(h)
    handed = _model_handed(h, monkeypatch)
    result = h.router.route(question, decide_only=False)
    assert handed and not h.calls, (result.source, result.text)
    assert h.router._conv.pending_search_offer is None


@pytest.mark.parametrize("question", (
    "What's the weather?", "Will it rain tomorrow?", "Is it cold outside?",
    "pizza near me", "What time does the pharmacy open?", "What's the temperature in Celsius?",
    "What is the weather like today?", "How cold will it be tonight?",
))
def test_local_conditions_still_need_a_place(h, monkeypatch, question):
    _conversation(h)
    handed = _model_handed(h, monkeypatch)
    result = h.router.route(question, decide_only=False)
    assert result.source == "direct_answer_external" and "city or place" in result.text
    assert not handed and not h.calls and h.router._conv.pending_search_offer is None


@pytest.mark.parametrize("question", (
    "What is the weather in Paris?", "Will it rain in Paris tomorrow?",
    "What is the temperature in Paris right now?", "What is the chance of rain in Paris?",
))
def test_live_question_with_a_place_offers_only_that_search(h, monkeypatch, question):
    _conversation(h)
    handed = _model_handed(h, monkeypatch)
    result = h.router.route(question, decide_only=False)
    offer = h.router._conv.pending_search_offer
    assert result.source == "current_data_offer" and "Paris" in offer and offer in result.text
    assert not handed and not h.calls
    h._write_back(question, result)
    h.router.route("no", decide_only=False)
    assert not h.calls and h.router._conv.pending_search_offer is None
