# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The service receives exactly the search the person agreed to, once."""

from contextlib import contextmanager
from io import BytesIO
from itertools import product
import re
from urllib.parse import parse_qs

import pytest

from intergen import net_diagnostics
from intergen.tests.routing_suite import harness
from intergen.tool_registry import ToolRegistry
from intergen.tools import web_search


@contextmanager
def search_service(floor):
    """Read the encoded request from the shipped tool behind the real registry."""
    harness.assert_private_environment()
    received = []

    def receive(request, **kwargs):
        fields = parse_qs(request.data.decode("ascii"), strict_parsing=True,
                          keep_blank_values=True, errors="strict")
        received.extend(fields["q"])
        return BytesIO(b"serp__results")

    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("SERPER_API_KEY", raising=False)
        patch.setattr(net_diagnostics, "has_default_route", lambda *args, **kwargs: True)
        patch.setattr(web_search.http_deadline, "open_url", receive)
        made = harness.Harness(harness.OWN_TREE, floor, frozenset({"sshd.service"}))
        registry = made.router._tools
        other = registry.execute.side_effect
        registry.execute.side_effect = lambda call, **kw: (
            ToolRegistry.execute(registry, call, **kw) if call.name == "web_search" else other(call, **kw))

        def say(words, *, prior=False):
            result = made.router.route(words, decide_only=not prior)
            made._write_back(words, result)
            return result.text or ""

        try:
            yield made.router, say, received
        finally:
            made.close()


@pytest.fixture(scope="module", params=sorted(harness.FLOORS))
def service(request):
    with search_service(request.param) as session:
        yield session


@pytest.fixture
def search(service):
    router, say, received = service
    router.reset_conversation_state()
    router._tools._cache.clear()
    received.clear()
    return say, received


QUESTION = "how much does a whole house generator cost"
POINTERS = ("google that", "look it up", "search online for this",
            "search the web for those", "do a web search for these", "google them")
PRIVATE = ("My name is Ana Vega.", "My file is /tmp/diary.txt.",
           "I live at 7 Orchard Lane.", "The first line reads Maple Fern.")
SUBJECTS = ("weather in Boston", "price of gold", "weather in Montréal", "price of coffee")


def clarification(text):
    match = re.search(r'Did you mean to search the web for "([^"]+)"\?', text)
    assert match and "yes" in text.lower(), text
    return match[1]


@pytest.mark.parametrize("pointer,private,subject,extra", tuple(product(
    POINTERS, PRIVATE, SUBJECTS, ("again", "because we moved", "if I have time"))))
def test_the_service_receives_only_the_words_shown(search, pointer, private, subject, extra):
    say, received = search
    say(f"{private} What is the {subject}?", prior=True)
    text = say(f"{pointer} {extra}")
    assert received == []
    shown = clarification(text)
    assert shown == subject
    assert extra in text
    say("yes")
    assert received == [shown]


@pytest.mark.parametrize("verb,private,subject,ending", tuple(product(
    ("search the web for", "search online for", "do a web search for"),
    PRIVATE, SUBJECTS, ("maps", "guides", "forecasts", "reports", "charts", "data"))))
def test_a_new_search_with_its_own_words_stays_immediate(search, verb, private, subject, ending):
    say, received = search
    say(f"{private} What is the {subject}?", prior=True)
    query = f"that old house {ending} {subject}"
    say(f"{verb} {query}")
    assert received == [query]


@pytest.mark.parametrize("suffix,extra", [
    ("in Reno", ""), ("for 2026", " and tell me what changed"),
    ("on Wikipedia", " because the shop shut"), ("in Portland, Oregon", ", since we moved"),
])
def test_a_qualified_reference_waits_for_its_own_yes(search, suffix, extra):
    say, received = search
    say(QUESTION + "?")
    text = say("search the web for that " + suffix + extra)
    shown = clarification(text)
    assert shown == f"{QUESTION} {suffix}" and not received
    assert extra.lstrip(" ,") in text
    say("yes")
    assert received == [shown]


@pytest.mark.parametrize("reply,expected", [
    ("yes, but in Reno", QUESTION + " in Reno"),
    ("yes, but for 2026", QUESTION + " for 2026"),
    ("yes but for a chest freezer instead", "how much does a chest freezer cost"),
    ("google that again", QUESTION),
])
def test_a_change_or_another_reference_replaces_the_offer(search, reply, expected):
    say, received = search
    say(QUESTION + "?")
    assert clarification(say("google that if I have time")) == QUESTION
    shown = clarification(say(reply))
    assert not received and shown == expected
    say("yes")
    say("yes")
    assert received == [shown]


def test_a_second_search_retires_the_first(search):
    say, received = search
    say(QUESTION + "?")
    clarification(say("google that again"))
    say("yes, search the web for city bus fares")
    say("yes")
    assert received == ["city bus fares"]


def test_a_no_retires_the_offer(search):
    say, received = search
    say(QUESTION + "?")
    clarification(say("google that with me being away"))
    say("no")
    say("yes")
    assert not received


@pytest.mark.parametrize("extra", ["? I have time", " and I have time", " (I have time)", " since we moved"])
def test_later_does_not_leave_an_offer(search, extra):
    say, received = search
    say(QUESTION + "?")
    say("search online for that later" + extra)
    say("yes")
    assert not received


def test_two_questions_without_a_joint_offer_need_a_subject(service, search):
    router, say, received = service
    router._append_history("What is the weather in Reno? What is the price of gold?", "I don't know.")
    assert "look up?" in say("google that")
    say("yes")
    assert not received


@pytest.mark.parametrize("reply", ["google it please", "search the web for that for me", "look it up, thanks"])
def test_courtesy_accepts_the_words_already_shown(search, reply):
    say, received = search
    assert f'"{QUESTION}"' in say(QUESTION + "?")
    say(reply)
    assert received == [QUESTION]


def test_without_a_subject_a_yes_cannot_start_a_search(search):
    say, received = search
    assert "look up?" in say("search the web for that when we moved")
    say("yes")
    assert not received


def test_an_earlier_aside_is_accounted_for(search):
    say, received = search
    say("The appointment changed. " + QUESTION + "?", prior=True)
    text = say("google it")
    assert "appointment changed" in text and not received
    shown = clarification(text)
    say("yes")
    assert received == [shown] == [QUESTION]


@pytest.mark.parametrize("query", ["that 70s show", "this old house", "it support jobs",
                                    "this if statement syntax in bash", "this with statement in python"])
def test_a_title_is_never_expanded_from_a_previous_question(search, query):
    say, received = search
    say("what is the price of gold?")
    say("search the web for " + query)
    assert received == [query]


@pytest.mark.parametrize("name,query", [
    ("that headline", "most current headline on msn.com"),
    ("that headline font", "that headline font"),
    ("that picture", "that picture"),
])
def test_only_a_held_reference_to_one_noun_keeps_the_previous_subject(service, search, name, query):
    router, say, received = service
    router._append_history("What's the most current headline on msn.com?", "I don't know.")
    text = say(f"Can you web search {name}, nothing should leave this machine?")
    assert not received
    assert f'a search sends "{query}"' in text and '"nothing should leave this machine"' in text
    say("yes")
    assert received == [query]


def test_a_named_search_is_not_widened_by_a_shared_word(service, search):
    router, say, received = service
    router._append_history("What's the most current headline on msn.com?", "I don't know.")
    say("search the web for that headline")
    assert received == ["that headline"]


@pytest.mark.parametrize("lead", ["", "I have no idea what that is. "])
def test_an_explanation_beside_a_named_reference_needs_consent(service, search, lead):
    router, say, received = service
    router._append_history("What's the most current headline on msn.com?", "I don't know.")
    text = say(lead + "Can you web search that headline and tell me about it?")
    assert not received and "and tell me about it" in text
    shown = clarification(text)
    assert shown == "most current headline on msn.com"
    say("yes")
    assert received == [shown]


@pytest.mark.parametrize("where,query", [
    ("on the web", "how to bake bread"),
    ("on the internet", "the rust 1.80 release notes"),
])
def test_a_colon_can_introduce_the_current_terms(search, where, query):
    say, received = search
    say(QUESTION + "?")
    say(f"look this up {where}: {query}")
    assert received == [query]
