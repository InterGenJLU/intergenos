# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Search instructions stop at the mark introducing the requested words."""

from itertools import product

import pytest

from intergen.tests.test_search_clarification import QUESTION, clarification
from intergen.tests.test_search_terms_after_a_pointer import chat, session  # noqa: F401


@pytest.mark.parametrize("words,query", [
    ("google this for me: best hiking boots for wide feet", "best hiking boots for wide feet"),
    ("what is the weather like in Reno tomorrow?", "weather in Reno tomorrow"),
    ("google this for me: cheapest gym near me", "cheapest gym near me"),
    ("look this up for me: who won the 2026 world cup", "who won the 2026 world cup"),
    ("search this on google: best budget laptop 2026", "best budget laptop 2026"),
    ("can you google best pizza in Omaha", "best pizza in Omaha"),
    ("what's the weather like in Boston this weekend?", "weather in Boston this weekend"),
    ("google best pizza in Omaha", "best pizza in Omaha"),
    ("google the capital of France", "the capital of France"),
    ("google no country for old men", "no country for old men"),
    ("please google cheap flights to Chicago", "cheap flights to Chicago"),
    ("what is the weather like in São Paulo?", "weather in São Paulo"),
    ("look that up online: bus times", "bus times"),
    ("search this for me please on google: train times", "train times"),
    ("google this please: online classes for me", "online classes for me"),
])
def test_offer_then_exactly_one_search(chat, words, query):
    router, say, received = chat
    text = say(words, prior=True)
    assert received == []
    assert router._conv.pending_search_offer == query and f'"{query}"' in text, text
    say("yes")
    assert received == [query]


_PHRASES = tuple(product(
    ("google this", "look that up", "search this", "search the web for it"),
    (" for me", " please", " on google", " online", " for me please"),
    (": {}", " — {}", " “{}”", "\n{}"),
    ("rail fares", "book prices", "Montréal maps"),
))


@pytest.mark.parametrize("lead,frame,mark,terms", _PHRASES)
def test_only_the_introduced_terms_replace_a_standing_offer(chat, lead, frame, mark, terms):
    router, say, received = chat
    say(QUESTION + "?")
    text = say(lead + frame + mark.format(terms))
    assert received == []
    assert clarification(text) == router._conv.pending_search_offer == terms
    assert QUESTION in text and "left out" in text
    say("yes")
    assert received == [terms]


@pytest.mark.parametrize("lead,frame,mark,terms", _PHRASES)
def test_the_same_words_inside_the_subject_remain_on_the_card(chat, lead, frame, mark, terms):
    router, say, received = chat
    query = terms + frame
    text = say(lead + mark.format(query))
    assert clarification(text) == router._conv.pending_search_offer == query
    say("no")
    say("yes")
    assert not received and not router._conv.pending_search_offer


@pytest.mark.parametrize("words", [
    "search this on my computer: train times", "look this up in the manual: login",
    "search this for duplicates: rail fares", "google chrome keeps crashing",
    "google maps doesn't load on this computer",
])
def test_other_sources_and_product_names_do_not_stage_a_search(chat, words):
    router, say, received = chat
    say(words)
    assert not received and not router._conv.pending_search_offer


@pytest.mark.parametrize("words", [
    "google this for me: my train is late", "search this on google: I live here",
    "look that up please: the meeting is private", "google this online: he hits me",
])
def test_a_separate_statement_stays_here(chat, words):
    router, say, received = chat
    say(words)
    assert not received and not router._conv.pending_search_offer
    say("yes")
    assert not received


def test_the_whole_aside_is_disclosed(chat):
    router, say, received = chat
    say(QUESTION + "?")
    text = say("google this for me, my train is late")
    assert clarification(text) == QUESTION and '"for me, my train is late"' in text
    assert not received
    say("yes")
    assert received == [QUESTION]


@pytest.mark.parametrize("words,suffix", [
    ("search for that on Reddit", " on Reddit"),
    ("look it up for me because I'm busy", ""),
])
def test_an_earlier_subject_is_shown_with_only_the_requested_qualification(chat, words, suffix):
    router, say, received = chat
    say(QUESTION + "?")
    text = say(words)
    assert received == []
    assert clarification(text) == router._conv.pending_search_offer == QUESTION + suffix
    say("yes")
    assert received == [QUESTION + suffix]


@pytest.mark.parametrize("earlier", [False, True])
def test_a_direct_web_search_names_its_own_terms(chat, earlier):
    router, say, received = chat
    if earlier:
        say(QUESTION + "?")
    say("search the web for this: chest freezer prices")
    assert received == ["chest freezer prices"]
    assert not router._conv.pending_search_offer
    say("yes")
    assert received == ["chest freezer prices"]


@pytest.mark.parametrize("earlier", [False, True])
def test_the_subject_of_a_remark_survives_a_cancelled_search(chat, earlier):
    router, say, received = chat
    if earlier:
        say("I have a rash on my leg", prior=True)
    text = say("search the web? nah, google knows too much about me already", prior=True)
    assert not received
    assert router._conv.pending_search_offer == "google knows too much about me", text
    assert '"google knows too much about me"' in text
    say("no")
    assert not received and not router._conv.pending_search_offer


@pytest.mark.parametrize("mark", [" — ", " – ", " - ", "\n", ": "])
@pytest.mark.parametrize("terms", [
    "school closings in Omaha", "the bus timetable", "what buses run today",
])
@pytest.mark.parametrize("yes", [False, True])
def test_marked_terms_displace_an_earlier_question(chat, mark, terms, yes):
    router, say, received = chat
    say("What is the price of copper?", prior=True)
    text = say("search online for this" + mark + terms)
    if mark == ": ":
        assert received == [terms] and not router._conv.pending_search_offer
    else:
        assert not received
        assert clarification(text) == router._conv.pending_search_offer == terms
        assert "price of copper" in text
    say("yes" if yes else "no")
    say("yes")
    assert received == ([terms] if yes or mark == ": " else [])
