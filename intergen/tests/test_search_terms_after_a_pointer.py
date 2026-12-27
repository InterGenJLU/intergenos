# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A reference may introduce terms, refer back, or ask about something local."""

from itertools import product

import pytest

from intergen.tests.test_search_clarification import QUESTION, clarification, search_service
from intergen.tests.routing_suite import harness


@pytest.fixture(scope="module", params=sorted(harness.FLOORS))
def session(request):
    with search_service(request.param) as opened:
        yield opened


@pytest.fixture
def chat(session):
    router, say, received = session
    router.reset_conversation_state()
    router._tools._cache.clear()
    received.clear()
    return router, say, received


@pytest.mark.parametrize("earlier", [False, True])
@pytest.mark.parametrize("request_text,terms", [
    ("search the web for this: chest freezer prices", "chest freezer prices"),
    ("google this: best budget laptop 2026", "best budget laptop 2026"),
    ("search for this - cheap flights to rome", "cheap flights to rome"),
    ('search for this "exact phrase here"', "exact phrase here"),
    ("search for this:\nE: Unable to locate package foo", "E: Unable to locate package foo"),
    ("look this up: how tall is the eiffel tower", "how tall is the eiffel tower"),
    ("google it: weather radar", "weather radar"),
    ("search the web for those who wish me dead", "those who wish me dead"),
    ("search the web for it for dummies", "it for dummies"),
])
def test_new_terms_replace_the_old_subject_only_after_confirmation(chat, earlier, request_text, terms):
    router, say, received = chat
    if earlier:
        say(QUESTION + "?")
    text = say(request_text)
    assert received == []
    assert clarification(text) == router._conv.pending_search_offer == terms
    if earlier:
        assert QUESTION in text and "left out" in text
    say("yes")
    say("yes")
    assert received == [terms]


@pytest.mark.parametrize("prefix,mark,query", tuple(product(
    ("google this", "look this up", "search the web for it", "search online for those"),
    (": {}", " — {}", ", {}", " ({})", " ‘{}’", "\n{}"),
    ("rail fares", "AT&T prices", "Montréal maps", "error E17", "book prices",
     "chess lessons", "red shoes", "C++ books", "school hours", "weekend events"),
)))
def test_introduced_terms_wait_and_a_no_clears_them(chat, prefix, mark, query):
    router, say, received = chat
    say(QUESTION + "?")
    assert clarification(say(prefix + mark.format(query))) == query
    say("no")
    say("yes")
    assert not received and not router._conv.pending_search_offer


@pytest.mark.parametrize("action", [
    "look it up in the manual", "look that up in the wiki", "look it up in the docs",
    "look that up in the man page", "search it for viruses", "search them for duplicates",
    "search it on my disk", "search this conversation for the price",
])
def test_a_local_request_cannot_accept_or_replace_an_offer(chat, action):
    router, say, received = chat
    say(QUESTION + "?")
    text = say(action)
    assert not router._conv.pending_search_offer
    assert "search the web" not in text and "like me to look up" not in text
    say("yes")
    assert not received


def test_bare_lookup_needs_a_subject(chat):
    router, say, received = chat
    router._append_history("what does chmod do?", "It changes file permissions.")
    assert "like me to look up" not in say("look it up")
    assert not received and not router._conv.pending_search_offer


@pytest.mark.parametrize("suffix", [
    " — the appointment ran late", " (the rest is private)", "\nalso the appointment changed",
    ": he hits me", ' "the meeting is private"', ", my train is late", " because we moved",
])
def test_a_separate_statement_is_never_proposed_as_terms(chat, suffix):
    router, say, received = chat
    say(QUESTION + "?")
    assert clarification(say("google it" + suffix)) == QUESTION
    say("yes")
    assert received == [QUESTION]
