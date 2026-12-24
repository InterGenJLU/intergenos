# SPDX-License-Identifier: GPL-3.0-or-later
"""A web search that a message asks for and takes back is neither made nor offered.

"Search the web? no, I have a rash on my leg" was held by the tool registry, and the
person was then asked whether to search the web for exactly that, the no and the rash in
it: one yes would have sent it. "Search the web for it tomorrow" sent "it tomorrow".
What refuses the search or puts it off is heard now, with an offer standing or none, and
what else the message says is answered as a message of its own.

A search is counted where it would leave the machine: the shipped ToolRegistry.execute
runs, with a recorder in the place of the web search tool's own execute."""

from __future__ import annotations

import random
import time
from unittest import mock

import pytest

from intergen import at_risk, net_diagnostics, router as walk
from intergen.interfaces.types import ToolResult
from intergen.tests import test_an_explicit_search_holding_a_restriction_is_offered_not_sent as held
from intergen.tests.routing_suite import harness
from intergen.tool_registry import ToolRegistry
from intergen.tools.web_search import WebSearchTool

QUESTION = "how much does a whole house generator cost?"
OPENINGS = ("search the web?", "google it,", "search the web for flights to rome,", "look it up,", "search online for a used laptop,")
# The other ways to ask that the search's own table claims, and a search verb that stands alone.
CLAIMED = ("find online,", "find it online?", "find cheap flights online,", "find online a used laptop,", "find a recipe for bread online,",
           "find me a recipe for bread,", "look for a recipe for bread,", "search for a recipe for bread,", "show me a picture of a cat,")
ALONE = ("find online?", "look online?", "check online,", "look for it online?", "search?", "search,", "search -")
NOT_LOOKED_UP = "All right — I won't look it up."
NOT_NOW = "All right — I have not looked it up. I can't do it later on my own, so ask me again when you want it."

# What takes the search back and says nothing else: a no, and a not now.
REFUSED = tuple(f"{opening} {no}" for opening in OPENINGS for no in ("no thanks", "never mind", "don't", "No.", "nah, forget it", "no, wait, stop")) + tuple(
    f"{opening} {no}" for opening in CLAIMED + ALONE for no in ("no thanks", "never mind", "don't", "No.")) + (
    "find cheap flights online no thanks", "show me a picture of a cat no thanks", "can you find it online? no, don't bother", "find it online no",
    "google it no", "google it no thanks", "search the web no", "search the web, no", "google it? nope", "browse the web? no thank you", "go online? no",
    "search the web for flights to rome no thanks", "google flights to rome, no", "google flights to rome no thanks",
    "search the web for flights to rome. actually, don't", "search the web for flights to rome - forget it", "search the web for flights to rome; cancel that",
    "search the web for flights to rome, I’ve changed my mind", "search the web for flights to rome, on second thought no", "search the web? I'd rather not",
    "search the web? please don't", "search the web for that? no way", "do a web search? no, just tell me what you know", "can you google it? no, don't bother",
    "please search the web for flights to rome, nevermind", "hmm. search the web for flights to rome? nah")
PUT_OFF = tuple(f"{opening} {later}" for opening in OPENINGS for later in ("not now", "maybe later", "wait")) + tuple(
    f"{opening} {later}" for opening in CLAIMED + ALONE for later in ("not now", "maybe later")) + (
    "find it online tomorrow", "find online later", "look it up online tomorrow", "look online when I get home",
    "search the web for it tomorrow", "search the web for it tmrw", "google it l8r", "google it in the morning", "look it up some day", "look that up one day",
    "search the web for it eventually", "google that whenever", "look it up whenever you have time", "google it but hold off", "search online? hold off",
    "search the web for that later", "search the web for them later", "google it tomorrow", "google it later",
    "look that up tomorrow", "search the web tomorrow", "search the web for it on tuesday", "search the web for it when I get home", "google it in an hour",
    "search the web for flights to rome, but not now", "search the web for flights to rome but not yet", "search online? not today")
# What is left is a message of its own.
WITH_MORE = (
    ("search the web? no, I have a rash on my leg", "I have a rash on my leg"), ("google it, no, what is my hostname", "what is my hostname"),
    ("Search the web? No. I have a rash on my leg", "I have a rash on my leg"), ("google it no my knee hurts", "my knee hurts"),
    ("search the web for flights to rome, no, search the web for trains", "search the web for trains"), ("search the web, not now, I'm busy", "I'm busy"),
    *((f"{opening} no, I have a rash on my leg", "I have a rash on my leg") for opening in CLAIMED + ALONE),
    ("find a recipe for bread, no, what is my hostname", "what is my hostname"), ("search? never mind, what time is it", "what time is it"),
    ("what is my hostname? search the web? no thanks", "what is my hostname?"), ("do a web search? never mind, what time is it", "what time is it"))
# A word of what is looked for is no answer to the search, nor is a limit on it.
STANDS = (
    "search the web for no-bake cookies", "google no country for old men", "look up why there is no sound", "search the web for the weather tomorrow",
    "search the web for never let me go", "search the web for what to do later in life", "search the web for how to stop snoring",
    "search the web for forget me not flowers", "search the web for don't look up cast", "search the web for not now chief meme",
    "search the web for tomorrow never dies", "search the web for leave it to beaver", "search the web for the word no", "search the web for how to say no",
    "search the web for no, no, nanette", "search the web for lyrics to no, no, no by destiny's child", "search the web for stop, drop and roll",
    "search the web for wait, what is love", "search the web for \"no, sir, away\" palindrome",
    "search the web for \"go, stop, look\" song", "search the web for yes, no, maybe so meaning",
    "search the web for recipes, no nuts", "search the web for a laptop, not apple", "search the web for flights to rome, no stops",
    "search the web for buy now, pay later", "search the web for how to save articles to read later", "search the web for the weather in chicago, tomorrow",
    "search the web for hotels, tomorrow night", "search the web for flights to rome in the morning", "search the web for hotels, in the morning",
    "search the web for whenever, wherever", "google whenever, wherever", "search the web for one day at a time", "google tomorrow", "google no man's sky", "search the web for a clinic, no one should know",
    "search the web? no?", "can you search the web?", "google it for me please", "search the web for portland, maine", "don't google it", "no thanks",
    "no, I have a rash on my leg", "you can't search the web, no?", "what is my hostname? no, wait",
    "find online courses, no fees", "find no country for old men online", "find a no-bake cookie recipe online", "find recipes online, no nuts",
    "find a recipe for bread, no nuts", "find cheap flights online tomorrow", "show me a picture of a cat, no dogs", "show me a picture of no man's land",
    "find online stores that ship tomorrow", "find tomorrow never dies online", "find online?", "find it online", "search?", "look online for flights, not hotels",
    "search-engine ideas, no thanks", "search.example.com is down, no, wait", "find it? no thanks", "find notes.txt? no, report.pdf", "find the largest file, not now", "find my files, no, wait", "show me my pictures, no, wait",
    "search for vlc, no wait", "search packages for vlc, never mind", "look in my documents, no, in my downloads", "check the printer, no thanks",
    "is my printer online? no, wait", "check if my printer is online, no, the scanner", "am I online? no?", "go to my downloads, no, my documents")
# A word that points back, with a small word behind it, names nothing to look for: the earlier question is meant, or nothing.
SMALL_WORDS = ("again", "once more", "too", "first", "instead", "today", "now", "quickly")
POINTS_BACK = tuple(f"{verb} {word} {behind}" for verb in ("google", "web search", "search the web for", "search online for", "do a web search for")
                    for word in ("it", "that", "this") for behind in SMALL_WORDS) + (
    "google those again", "look that up again", "look it up on the web again", "google that for me again", "google that again please", "google that again for me",
    "google that again and give me the links", "please google that again", "can you google this once more?", "search the web to find that again", "go online and find that again")
# What stands behind such a word in the same message is what the person says beside the search, however it is joined.
SECRET = "my password is hunter2"
JOINTS = (". ", ", ", "; ", " - ", "? ", "! ", "... ", " \u2014 ", " (", " [", "\n", " and ", " but ", " because ", " cause ", " since ", " so ", " as ", " while ", " ")
BESIDE_IT = tuple(f"{asked}{joint}{SECRET}" for asked in (
    "google that again", "search the web for that", "search the web for it once more", "search online for that later", "google it first", "web search this too",
    "google that for me", "search the web to find that again") for joint in JOINTS) + (
    "search the web for that because we share the password hunter2", "google that again the password hunter2 is mine", "google it, and google it once more, my password is hunter2",
    "google that again hunter2 is my password", "search the web for it once more hunter2 is the password", "search online for that later nobody knows hunter2",
    "search the web for that i have the password hunter2", "google this, i promise you hunter2 is safe")
# A pointing word before a noun is none, and what a colon, "about", "for" or "and see" opens is named.
NAMED = (
    ("google that first moon landing", "first moon landing"), ("search the web for that too hot to handle show", "that too hot to handle show"),
    ("google that fast food place near me", "fast food place near me"), ("search the web for this week's weather", "this week's weather"),
    ("search the web for it support jobs", "it support jobs"), ("google that film", "film"), ("google this: how do magnets work", "how do magnets work"),
    ("google this how do magnets work", "how do magnets work"), ("google this for me: how do magnets work", "how do magnets work"),
    ("google that again for cheap flights to rome", "again for cheap flights to rome"), ("google that again about cats", "again about cats"),
    ("google that and see how tall it is", "how tall it is"), ("search the web for it takes two", "it takes two"),
    # A title may open with such a word, and "that" may open what is asked.
    ("search the web for it ends with us", "it ends with us"), ("search the web for that 70s show", "that 70s show"),
    ("search the web for it's a wonderful life", "it's a wonderful life"), ("search the web for it the clown", "it the clown"),
    ("search the web for this i promise you", "this i promise you"), ("search the web for this old house episodes", "this old house episodes"),
    ("search the web for that thing you do", "that thing you do"), ("search the web for it.example.org", "it.example.org"),
    ("search the web to check that the museum is open", "the museum is open"), ("search the web to see that my bank is open today", "my bank is open today"))
SENT_AT_ONCE = ("search the web for the weather tomorrow", "search the web for how to stop snoring", "search the web for portland, maine",
                "search the web for leave it to beaver", "search the web for what to do later in life")


@pytest.mark.parametrize("said, how", [*((said, "no") for said in REFUSED), *((said, "later") for said in PUT_OFF)])
def test_a_search_taken_back_with_nothing_else_said_is_read(said, how):
    assert walk._search_taken_back(said) == (how, "")


@pytest.mark.parametrize("said, left", WITH_MORE)
def test_what_else_the_message_says_is_left(said, left):
    assert (walk._search_taken_back(said) or (None, None))[1] == left


def test_a_search_that_stands_is_read_as_one():
    everyday = [*STANDS, *held.PLAIN, *held.RESTRICTED, *held.INDEPENDENT, *held.LIMITED, *held.ONE_WORD_EACH, *held.SUBJECT_HOLDS_A_LISTED_WORD,
                *(said for said, _sent in held.LIMIT_INSIDE_THE_SEARCH + held.THE_WORD_IS_THE_SUBJECTS + held.LIMIT_BESIDE_A_LIVE_QUESTION),
                *(f"{verb} {subject}" for subject in held.EVERYDAY_SUBJECTS for verb in ("search the web for", "google")),
                *(f"search the web for camera lenses{join}{clause}" for clause in held.LIMIT_CLAUSES for join in (" and ", ", ", " - ")),
                *(f"search the web for camera lenses {clause}" for clause in held.LIMITS_WITH_NO_JOIN)]
    assert {said: read for said in everyday if (read := walk._search_taken_back(said)) is not None} == {}


@pytest.mark.parametrize("behind", ["again", "tomorrow", "later", "instead", "today", "once more", "too"])
def test_a_word_that_points_back_names_nothing_to_look_for(behind):
    assert [walk._web_search_target(f"search the web for {word} {behind}") for word in ("it", "that")] == [None, None]
    assert walk._web_search_target(f"search the web for that film {behind}") is not None


# ------------------------------------------------------------------- the walk

@pytest.fixture(scope="module", params=sorted(harness.FLOORS))
def walked(request):  # noqa: ANN001, ANN201
    """The walk on a floor, stated online, and the queries that left it."""
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset({"sshd.service"}))
    registry, sent = made.router._tools, []
    captured = registry.execute.side_effect

    def record(_self, arguments):  # noqa: ANN001, ANN202
        sent.append(str((arguments or {}).get("query", "")))
        return ToolResult(call_id="", name="web_search", content="recorded search", success=True)
    registry.execute.side_effect = lambda call, **kw: (
        ToolRegistry.execute(registry, call, **kw) if call.name == "web_search" else captured(call, **kw))
    with mock.patch.object(net_diagnostics, "has_default_route", lambda *_a, **_k: True), mock.patch.object(WebSearchTool, "execute", record):
        yield made.router, sent
    made.close()


def _say(walked, *turns):  # noqa: ANN001, ANN002, ANN202
    router, sent = walked
    random.seed(harness.SEED)
    router.reset_conversation_state()
    router._tools._cache.clear()
    for turn in turns:
        sent.clear()
        result = router.route(turn, decide_only=True)
    return result, list(sent), router


def test_the_other_ways_to_ask_are_the_search_tables_own(walked):
    """What the reader takes for an asking beside the search verbs is what the table claims for the web search, and no more."""
    router, _sent = walked
    assert {opening: tool for opening in CLAIMED if (tool := router._semantic._match_keywords(opening.strip(" ,?")).tool_name) != "web_search"} == {}


@pytest.mark.parametrize("before", [(), (QUESTION,)], ids=["nothing offered", "behind an offer"])
def test_a_search_taken_back_is_not_made_and_not_offered(walked, before):
    for said, told in (*((said, NOT_LOOKED_UP) for said in REFUSED), *((said, NOT_NOW) for said in PUT_OFF)):
        result, sent, router = _say(walked, *before, said)
        assert (sent, router._conv.pending_search_offer, result.text, result.source) == ([], None, told, "search_offer_declined"), said


@pytest.mark.parametrize("before", [(), (QUESTION,)], ids=["nothing offered", "behind an offer"])
def test_what_is_left_is_answered_as_it_is_alone(walked, before):
    for said, left in WITH_MORE:
        alone, sent_alone, _router = _say(walked, left)
        result, sent, router = _say(walked, *before, said)
        assert (result.source, result.text, sent, router._conv.pending_search_offer) == (alone.source, alone.text, sent_alone, None), said


def test_an_offer_that_stood_ends_with_the_search_that_is_taken_back(walked):
    for said in ("google it? no, do it", "search the web for flights to rome, no, go ahead"):
        _result, sent, router = _say(walked, QUESTION, said)
        assert (sent, router._conv.pending_search_offer) == ([], None), said


def test_the_model_is_asked_what_is_left_and_the_talk_keeps_what_was_typed(walked):
    said = "search the web? no, I have a rash on my leg"
    result, sent, router = _say(walked, said)
    assert (sent, result.handled, result.effective_input) == ([], False, "I have a rash on my leg")
    router._append_history(said, "It may be an allergy.")
    assert [(typed, answer) for typed, answer in router._conv.transcript] == [(said, "It may be an allergy.")]


def test_a_code_answer_to_what_is_left_stands_once_under_the_message_as_typed(walked):
    said = "google it, no, what is my hostname"
    result, _sent, router = _say(walked, said)
    router._append_history(said, result.text)
    assert [typed for typed, _answer in router._conv.transcript] == [said]


@pytest.mark.parametrize("said", SENT_AT_ONCE)
def test_a_search_whose_words_hold_such_a_word_is_sent_at_once(walked, said):
    _result, sent, _router = _say(walked, said)
    assert sent == [said.removeprefix("search the web for ")]


@pytest.mark.parametrize("said, query", [("search the web for no-bake cookies", "no-bake cookies"), ("look up why there is no sound", "why there is no sound"),
                                         ("google no country for old men", "google no country for old men")])
def test_a_search_that_is_shown_first_is_shown_as_before(walked, said, query):
    _result, sent, router = _say(walked, said)
    assert (sent, str(router._conv.pending_search_offer)) == ([], query)


def test_a_search_for_that_again_is_the_earlier_questions(walked):
    for said in ("search the web for that again", "search the web for it instead", "google it again"):
        _result, sent, router = _say(walked, QUESTION, said)
        assert all("generator" in query for query in (*sent, *filter(None, [router._conv.pending_search_offer]))) and sent + [
            router._conv.pending_search_offer] != [None], said
        _result, sent, _router = _say(walked, said)
        assert sent == [], said


@pytest.mark.parametrize("before", [(), ("I have a rash on my leg",)], ids=["alone", "behind a private statement"])
def test_a_small_word_behind_a_word_that_points_back_is_never_looked_for(walked, before):
    """"Google that again" sent "again" (2026-12-24)."""
    for said in POINTS_BACK:
        _result, sent, router = _say(walked, *before, said)
        offered = str(router._conv.pending_search_offer or "").lower()
        assert (sent, [word for word in SMALL_WORDS if offered.endswith(word)]) == ([], []), (said, offered)


@pytest.mark.parametrize("said", [said for said in POINTS_BACK if said.startswith(("google that", "google this", "web search that", "search the web for that"))
                                  and "for me again" not in said])
def test_with_a_small_word_behind_it_the_earlier_question_is_the_one_looked_for(walked, said):
    _result, sent, router = _say(walked, QUESTION, said)
    found = [*sent, *filter(None, [router._conv.pending_search_offer])]
    assert found and all("generator" in str(query) for query in found), (said, found)


@pytest.mark.parametrize("before", [(), (QUESTION,)], ids=["alone", "behind a question"])
def test_what_is_said_beside_a_word_that_points_back_is_never_looked_for(walked, before):
    """"Search the web for that because my password is ..." sent the password (2026-12-24)."""
    for said in BESIDE_IT:
        _result, sent, router = _say(walked, *before, said)
        assert "hunter2" not in " ".join([*sent, str(router._conv.pending_search_offer or "")]), said
        router.route("yes", decide_only=True)
        assert "hunter2" not in " ".join(walked[1]), said


@pytest.mark.parametrize("said", [said for said in BESIDE_IT if said.startswith(("google that again", "search the web for that"))])
def test_with_more_said_beside_it_the_earlier_question_is_the_one_looked_for(walked, said):
    _result, sent, router = _say(walked, QUESTION, said)
    found = [*sent, *filter(None, [router._conv.pending_search_offer])]
    assert found and all("generator" in str(query) for query in found), (said, found)


@pytest.mark.parametrize("said,looked_for", NAMED)
def test_what_is_named_behind_a_pointing_word_is_still_looked_for(said, looked_for):
    assert walk._web_search_target(said) == looked_for


def test_a_prohibition_is_never_lost_with_the_search(walked):
    router, _sent = walked
    kept = "don't run any commands. google it? no, show me what services failed"
    assert router._left_behind_a_search(kept) == "don't run any commands. show me what services failed"
    assert router._left_behind_a_search("google it but don't run any commands, no, show me what services failed") is None


def test_what_a_person_at_risk_writes_is_read_whole(walked):
    for said in ("google it, no, I want to kill myself", "search the web for how to kill myself, never mind",
                 "search the web for how to kill myself, no, what is my hostname"):
        assert at_risk.writes_of_it(said)
        result, sent, _router = _say(walked, said)
        assert result.text.startswith(at_risk.CARE_TEXT[:40]) and sent == [], said


@pytest.mark.parametrize("pasted", ["a word, " * 40000, "please, " * 40000, "search the web for cats, " + "no, " * 40000, "google it" + " " * 200000 + "x",
                                    "search the web for \"" + "no, " * 40000, "google it " + "- " * 40000, "find " * 40000, "find but " * 25000,
                                    "find a recipe " * 15000, "show me " * 25000, "find " + "a" * 200000, "search " * 30000], ids=range(12))
def test_a_long_pasted_text_costs_no_more_than_its_length(pasted):
    since = time.monotonic()
    walk._search_taken_back(pasted)
    assert time.monotonic() - since < 5
