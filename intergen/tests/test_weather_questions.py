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


@pytest.mark.parametrize("request_text, path", (
    ("what is in /scratch/temp/notes.txt", "/scratch/temp/notes.txt"),
    ("summarize /scratch/temp/mounts.txt", "/scratch/temp/mounts.txt"),
    ('What is in "/scratch/weather data/report.txt"?', "/scratch/weather data/report.txt"),
    ("What is in /scratch/forecast/notes.txt?", "/scratch/forecast/notes.txt"),
))
def test_live_word_in_a_file_path_stays_with_the_file(h, request_text, path):
    _conversation(h)
    result = h.router.route(request_text, decide_only=False)
    assert result.source not in ("direct_answer_external", "current_data_offer"), result.text
    assert h.router._conv.pending_search_offer is None
    assert "web_search" not in str(h.calls)
    assert path in result.text or path in str(h.calls), (result.source, result.text, h.calls)


# With a subject, heat is a property of that subject. Keep a bare reading
# and a question about conditions in a place or at a time on their own route.
SUBJECTS = (
    "How hot is the sun?", "What temperature should my oven be for bread?",
    "How hot is lava?", "What temperature should a fridge be?",
    "How hot does a skillet get?", "How cold is liquid nitrogen?",
    "What is the surface temperature of Mars?", "How hot is a candle flame?",
    "What is the temperature of boiling oil?", "How warm should bath water be?",
    "What temperature should I bake potatoes at?", "How cold is dry ice?",
    "What is the temperature inside a volcano?", "How warm should a greenhouse be?",
    "What temperature should I use for tea?", "How hot is lightning?",
    "What temperature is best for coffee?", "How cold can a freezer get?",
    "What temperature does sugar caramelize at?", "What is the temperature of the moon?",
    "How hot is the Earth's core?", "How warm should the dough be?",
    "What temperature should I set my iron to?", "How hot can steam get?",
    "What is the temperature inside a star?", "How cold is outer space?",
    "What is the temperature of molten glass?", "How hot can a kiln get?",
    "What temperature should a fish tank be?", "How hot is a light bulb?",
)
CONDITIONS = (
    "How hot is it outside?", "What temperature will it be tomorrow?",
    "How hot is it in Rome?", "What is the temperature in Paris?",
    "How hot does it get here?", "How cold is it this weekend?",
    "What is the temperature right now?", "How hot is it today?",
    "What's the temperature in London?", "How warm will it be tonight?",
    "What temperature is it outside?", "How cold is it in Berlin?",
    "What is the temperature this morning?", "How warm is it in Lisbon?",
    "What temperature is it here?", "How hot will it get tomorrow?",
    "What's the temperature in Celsius?", "How cold is it in chicago?",
    "What temperature is it in Oslo?", "What is the temperature in Madrid?",
    "How hot is it in new york?", "How warm will it be on Friday?",
    "What temperature is it today?", "How hot is it in phoenix?",
    "What is the temperature outside?", "How cold is it tonight?",
    "What's the temperature?", "How hot will it be this afternoon?",
    "How cold is it in the garage?", "How hot is it?",
)


@pytest.mark.parametrize("subject, conditions", tuple(zip(SUBJECTS, CONDITIONS, strict=True)))
def test_heat_of_a_subject_and_local_conditions(h, monkeypatch, subject, conditions):
    _conversation(h)
    handed = _model_handed(h, monkeypatch)
    result = h.router.route(subject, decide_only=False)
    assert handed and not h.calls and not h.router._conv.pending_search_offer, (subject, result.source)
    _conversation(h)
    handed.clear()
    result = h.router.route(conditions, decide_only=False)
    assert not handed and not h.calls, (conditions, result.source)
    if result.source == "current_data_offer":
        offer = h.router._conv.pending_search_offer
        assert offer and offer in result.text
    else:
        assert result.source == "direct_answer_external" and "city or place" in result.text
