# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The weather of a place is the weather of that place, with its capital letter or without.

Asked 2026-12-24, "what's the weather in paris" was answered "I don't know your location ... Tell me a city or place":
the place counted only with a capital. Behind "in", in a question about the weather, every word is a place but for a
closed list: a time ("in the morning"), a unit or a form ("in celsius"), the person's own surroundings ("in my area").
"In Celsius" is no place either, and "and tomorrow?" behind the question asks about the same place.
"""
from __future__ import annotations

import pytest

from intergen.router import _weather_of_a_named_place
from intergen.tests.routing_suite import harness
from intergen.tests.test_a_re_entry_never_asks_the_model import _conversation, _model_handed

PLACES = (
    "what's the weather in paris", "What's the weather in Paris?", "weather in miami", "what's the weather like in new york",
    "what is the temperature in london right now", "will it rain in berlin tomorrow", "how hot is it in phoenix",
    "when is sunset in rome", "what's the weather in the netherlands", "what's the weather in the city of york",
    "what's the weather in são paulo", "weather in st. louis", "is it warm in madrid today", "is it cold in moscow", "Is it nice outside in Rome",
    "do i need an umbrella in london", "what's the weather in paris in the morning", "what's the temperature in celsius in oslo",
    "will it snow in winter park tonight", "what's the forecast for chicago", "what's the weather forecast for Chicago tomorrow",
)
NO_PLACES = (
    "what's the weather", "what's the weather in the morning", "will it rain in the afternoon", "what's the weather in two hours",
    "what's the weather in an hour", "what's the weather in 3 days", "what's the weather in about an hour",
    "what's the weather in the next few days", "what's the weather in July", "how cold does it get tonight in winter",
    "what's the temperature in celsius", "what's the temperature in Celsius", "what's the temperature in degrees fahrenheit",
    "what's the weather in detail", "what's the weather in plain english", "what's the weather in my area",
    "what's the weather in this area", "what's the weather in town", "what's the weather in here", "what's the weather in the city",
    "how cold is it in the garage", "what's the forecast for tomorrow", "what's the weather forecast for this weekend",
    "what's the forecast for the week",
)
LATER = (("and tomorrow?", "tomorrow"), ("what about tomorrow", "tomorrow"), ("how about this weekend?", "this weekend"),
         ("tomorrow morning?", "tomorrow morning"), ("and on friday", "on friday"))


@pytest.fixture(scope="module", params=("locked", "native"))
def h(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset({"sshd.service"}))
    try:
        yield made
    finally:
        made.close()


def _asked(h, monkeypatch, *turns):
    """The answer to the last turn, and what the model was handed for it."""
    _conversation(h, *turns[:-1])
    handed = _model_handed(h, monkeypatch)
    return h.router.route(turns[-1], decide_only=False), handed


def _offers(h, result, *held) -> None:
    offer = h.router._conv.pending_search_offer
    assert result.source == "current_data_offer" and "nothing has been sent yet" in result.text, result.text[:120]
    assert all(words in str(offer) for words in held) and str(offer) in result.text and not h.calls


@pytest.mark.parametrize("asked", PLACES)
def test_a_named_place_is_offered_a_search(h, monkeypatch, asked):
    result, handed = _asked(h, monkeypatch, asked)
    _offers(h, result, asked.rstrip("?").split()[-1])
    assert not handed and "says more than the question" not in result.text


@pytest.mark.parametrize("asked", NO_PLACES)
def test_what_names_no_place_is_asked_for_one(h, monkeypatch, asked):
    result, handed = _asked(h, monkeypatch, asked)
    assert result.source == "direct_answer_external" and "Tell me a city or place" in result.text and not handed
    assert h.router._conv.pending_search_offer is None


def test_what_is_usual_somewhere_is_the_models_to_say(h, monkeypatch):
    result, handed = _asked(h, monkeypatch, "what's the average temperature in phoenix in july")
    assert handed and h.router._conv.pending_search_offer is None


@pytest.mark.parametrize("asked, named", (
    ("what is the temperature in the /sys/class/thermal/thermal_zone0 directory?", False),
    ("what is the temperature in the alps", True), ("is it in stock", False), ("does the forecast look good in dark mode", True)))
def test_a_path_is_no_place_and_in_alone_says_nothing(asked, named):
    assert bool(_weather_of_a_named_place(asked)) is named


@pytest.mark.parametrize("later, when", LATER)
@pytest.mark.parametrize("asked, place", (("what's the weather in paris", "paris"), ("will it rain in Berlin today?", "Berlin"),
                                          ("weather in new york", "new york"), ("is it warm in St. Louis", "St Louis"),
                                          ("what was the weather in rome yesterday", "rome"),
                                          ("how hot was it in rome the day before yesterday", "rome")))
def test_another_time_keeps_the_place(h, monkeypatch, asked, place, later, when):
    result, handed = _asked(h, monkeypatch, asked, later)
    _offers(h, result, place, when)
    offer = h.router._conv.pending_search_offer
    assert not handed and not any(earlier in offer for earlier in ("today", "yesterday", "before"))
    assert h.router._conv.transcript[-1][0] == later


def test_and_once_more_behind_it_and_behind_the_search(h, monkeypatch):
    result, _handed = _asked(h, monkeypatch, "what's the weather in paris", "and tomorrow?", "and on friday?")
    _offers(h, result, "paris", "on friday")
    assert "tomorrow" not in h.router._conv.pending_search_offer
    result, _handed = _asked(h, monkeypatch, "what's the weather in paris", "yes", "and tomorrow?")
    _offers(h, result, "paris", "tomorrow")


@pytest.mark.parametrize("before", ("how much disk space do I have left?", "what's the weather", "tell me about paris",
                                    "write a poem about the weather in paris", "what's the average temperature in phoenix"))
def test_another_time_behind_anything_else_offers_nothing(h, monkeypatch, before):
    _asked(h, monkeypatch, before, "and tomorrow?")
    assert h.router._conv.pending_search_offer is None
