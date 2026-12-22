"""A reference to an earlier message ("google it") sends that message's question and nothing else of it.

"Google it", "look it up" and "search the web for it" take what to look up
from the message before. That message was sent whole and at once: a name, a
health word or a password said beside the question left with it, and so did a
limit the offer had just cut. An earlier message that is one question and
nothing else is still searched at once; one that says anything more is cut to
its asking clause and shown first, and one yes sends exactly what was shown;
where no clause asks, nothing is sent and the person is asked what to look up.
A new search that names its own subject keeps its own words.

A yes to the offer of a live search ("Want me to look it up?") sent a remark
joined to the question the same way, and the offer did not show it. Every such
offer shows the words its yes sends, and "google it" right after an offer that
showed its words is that yes.

A question is looked up whole: a town with its state ("Portland, Maine"), a
name with a full stop in it ("St. Louis"), every place it names and every
question of the message. What stands beside it is still cut. A search asked for
in so many words ("search the web for hotels in Portland, Maine") is read to the
same marks: it was held for its "Maine", and its yes looked up the other Portland.

Every row runs through the shipped ToolRegistry.execute with the web_search
tool's own execute replaced by a recorder, on both floors; the earlier message
is completed and written back as the delivering services write it.
"""
from __future__ import annotations

import time
from unittest import mock

import pytest

from intergen import net_diagnostics
from intergen.interfaces.types import ToolResult
from intergen.router import _a_plain_question, _search_of_an_earlier_message
from intergen.tests.routing_suite import harness
from intergen.tool_registry import ToolRegistry
from intergen.tools.web_search import WebSearchTool

REFERENCES = ("google it", "look it up", "search the web for it")
# The first turn itself offers no search for these; a reference to them does.
SAYS_MORE_FIRST = (
    ("My name is Tom Smith and my knee hurts. What is the weather in Chicago right now?", "weather in Chicago right now"),
    ("what's the weather in Reno today (my password is hunter2)", "weather in Reno today"),
)
SAYS_MORE = (
    ("search online for home air filters and keep it private", "home air filters"),
    ("what is the weather in Chicago right now but don't tell my boss Tom", "weather in Chicago right now"),
    ("who won the game last night? I was fired today.", "who won the game last night"),
    ("my password is hunter2 and it does not work, what is the weather in Chicago right now", "weather in Chicago right now"),
    ("What is the weather in Chicago right now? Who won the game last night?",
     "weather in Chicago right now and Who won the game last night"),
    ("What's the weather in Reno? And what's the price of gold?", "weather in Reno and price of gold"),
    ("what is the weather in Reno and who won the game last night", "weather in Reno and who won the game last night"),
    ("What's the weather in Reno? My knee hurts. Who won the game last night?", "weather in Reno and Who won the game last night"),
)
# A remark joined to a live question with no mark between.
JOINED = (
    ("what is the weather in Reno because my knee hurts", "weather in Reno"),
    ("what is the price of gold and Tom Smith has gout", "price of gold"),
    ("is it going to rain in Reno my sister Ann Miller is ill", "is it going to rain in Reno"),
    ("what is the weather in Reno because my knee hurts, my name is Tom Smith", "weather in Reno"),
    # A line's end and a bracket end the question as a comma does.
    ("what is the weather in Reno\nmy wife Ann has cancer", "weather in Reno"),
    ("what is the current price of gold (my wife Ann goes to the clinic there)?", "current price of gold"),
    # The reading goes on behind the question's own "my doctor".
    ("when is the next bus to my doctor she says i have cancer", "when is the next bus to my doctor"),
    ("what are the gas prices near my home my wife Ann has cancer", "gas prices near my home"),
    ("what's the latest news in my town my son has diabetes", "latest news in my town"),
    ("what is the weather in Reno because my knee hurts and keep it private", "weather in Reno"),
    # Words the reader cannot tell from the question are shown with it.
    ("what's the weather in Reno for Tom Smith who has gout", "weather in Reno for Tom Smith who has gout"),
    ("what is the weather in Reno for my wife Ann who has cancer", "weather in Reno for my wife Ann who has cancer"),
    ("who won the game last night Tom Smith was there with his nurse",
     "who won the game last night Tom Smith was there with his nurse"),
    ("what is the weather in Reno gout", "weather in Reno gout"),
    ("who won the world cup final", "who won the world cup final"),
)
ONE_QUESTION = (
    ("what is the weather in Chicago right now", "google it", "weather in Chicago right now"),
    ("what is the price of gold", "look it up", "price of gold"),
    ("what's the price of bitcoin", "search the web for it", "price of bitcoin"),
    ("hey what's the weather in Tulsa?", "google it", "weather in Tulsa"),
    ("Hi, so what is the price of gold", "look it up", "price of gold"),
    ("What's the most current headline on msn.com?", "look it up", "most current headline on msn.com"),
)
# One clause, and still not one question and nothing else: shown first, and
# never cut inside the question's own phrase ("weather in").
NOT_A_QUESTION_ALONE = (
    ("Tom Smith has diabetes what is the weather in Chicago", "weather in Chicago"),
    ("what is the best clinic near me for my knee", "best clinic near me for my knee"),
    ("what's the weather in my area", "weather in my area"),
    ("what's the weather in my area my knee hurts since the accident", "weather in my area"),
    ("when is the next bus to my stop", "when is the next bus to my stop"),
)
# A bare phrase, as it is typed into a search box: it names a live subject and no word of it asks. Shown first, whole, and alone.
BARE_PHRASE = tuple((phrase, phrase) for phrase in (
    "lakers score", "gas prices near me", "gas prices in Tulsa", "traffic in Atlanta", "tesla stock", "stock price of Tesla",
    "sunset time in Denver", "dollar to euro exchange rate", "current mortgage rate", "election results in Ohio", "breaking news",
    "gas prices in Portland, Maine",
)) + (
    ("lakers score, my knee hurts", "lakers score"),
    ("My wife Ann has cancer. traffic in Atlanta", "traffic in Atlanta"),
)
# A live subject in a sentence about someone, or with something joined to it: nothing in it asks, and no phrase stands alone.
NOTHING_ASKED = (
    "I feel awful about the weather today, the doctor says it is my knee",
    "I lost my bet on the lakers score",
    "she hates the traffic in Atlanta",
    "tesla stock because my pin is 4471",
)
# A question with a comma, a full stop or a join of its own.
WHOLE = tuple((f"what's the weather in {place}?", f"weather in {place}") for place in (
    "Gardendale, AL", "Reno, NV", "Portland, Maine", "Portland, Oregon", "Paris, France", "Paris, Texas", "Athens, Greece",
    "London, Ontario", "Rochester, New York", "Charleston, West Virginia", "Coeur d'Alene, Idaho", "Washington, D.C.",
    "Washington, DC", "St. Louis", "St. Paul, MN", "Mt. Vernon", "Ft. Worth", "Fort Worth, Texas", "portland, maine",
    "Atlanta, Georgia this weekend", "Reno, NV, tomorrow", "Reno, tomorrow", "Reno and in Tahoe", "Reno today and tomorrow",
    "Reno, Tahoe and Carson City", "Reno, Nevada and Boise, Idaho", "Austin, Texas during the marathon")) + (
    ("what's the weather in Portland, Maine please", "weather in Portland, Maine"),
    ("What is the current weather in Chicago, Illinois?", "current weather in Chicago, Illinois"),
    ("Is a mall in Chicago, Illinois open right now?", "Is a mall in Chicago, Illinois open right now"),
    ("What time does the Chicago Cubs game against the St. Louis Cardinals start tonight?",
     "What time does the Chicago Cubs game against the St. Louis Cardinals start tonight"),
    ("what is the latest news in Washington, D.C. this weekend", "latest news in Washington, D.C. this weekend"),
    ("who won the Yankees vs. Red Sox game last night?", "who won the Yankees vs. Red Sox game last night"),
    ("what's the price of gold and of silver", "price of gold and of silver"),
    ("what's the price of gold, silver, and platinum", "price of gold, silver, and platinum"),
    ("how much is 10,000 yen in dollars", "how much is 10,000 yen in dollars"),
    ("what was the price of gold on March 3, 2026", "what was the price of gold on March 3, 2026"),
)
# The same marks with something else behind them.
STILL_CUT = tuple((f"what's the weather in {said}", f"weather in {place}") for said, place in (
    ("Reno, my knee hurts", "Reno"),
    ("Reno, Ann has cancer", "Reno"),
    ("Reno, Tom Smith", "Reno"),
    ("Reno, Virginia has cancer", "Reno"),
    ("Reno, tomorrow my knee is cut open", "Reno"),
    ("Reno, Tom and Ann are ill", "Reno"),
    ("Portland, Maine, my wife Ann has cancer", "Portland, Maine"),
    ("Portland, Maine my knee hurts", "Portland, Maine"),
    ("Chicago, Illinois and Tom Smith has gout", "Chicago, Illinois"),
    ("St. Louis. My wife Ann has cancer", "St. Louis"),
    ("St. Louis because my knee hurts", "St. Louis"),
    ("Gardendale, AL gout", "Gardendale"),
    ("Reno and in Tahoe because my knee hurts", "Reno and in Tahoe"),
    ("Paris right now, keep it local", "Paris right now"),
))
# A search in the person's own word goes whole and at once with its town and state, or a time, at its end.
ASKED_FOR = tuple(f"hotels in {place}" for place in (
    "Gardendale, AL", "Reno, NV", "Portland, Maine", "Portland, Oregon", "Paris, France", "Paris, Texas", "Athens, Greece",
    "London, Ontario", "Rochester, New York", "Charleston, West Virginia", "Coeur d'Alene, Idaho", "Washington, D.C",
    "Washington, DC", "St. Louis", "St. Paul, MN", "Mt. Vernon", "Ft. Worth", "Fort Worth, Texas")) + (
    "the weather in Reno, tomorrow", "hotels in Portland, Maine tonight", "hotels in St. Louis this weekend")
# What stands beside such a search still holds it; and where words go on behind its mark, it is shown whole before it is sent.
STILL_HELD = tuple((search, search) for search in (
    "how much 10,000 yen is in dollars", "flights from St. Louis to Washington, D.C. tonight", "hotels in St. Louis my knee hurts",
    "hotels in Fort Worth, Texas with a pool")) + tuple((f"hotels in {said}", f"hotels in {place}") for said, place in (
    ("Reno, my knee hurts", "Reno"),
    ("Reno, Ann has cancer", "Reno"),
    ("Reno, Virginia has cancer", "Reno"),
    ("Reno, Georgia left me", "Reno"),
    ("Reno, Tom Smith", "Reno"),
    ("Reno, Tom and Ann", "Reno"),
    ("Reno, tomorrow my knee is cut open", "Reno"),
    ("Gardendale, AL gout", "Gardendale"),
    ("Portland, Maine, and Ann has cancer", "Portland, Maine"),
    ("Portland, Maine and Ann has cancer", "Portland, Maine"),
    ("Portland, Maine my knee hurts", "Portland, Maine"),
    ("Portland, Maine. My knee hurts", "Portland, Maine"),
    ("Portland, Maine and keep it private", "Portland, Maine"),
    ("Portland, Maine, nothing should leave this machine", "Portland, Maine"),
    ("St. Louis. Tom has gout", "St. Louis"),
    ("Washington, D.C. my knee hurts", "Washington, D.C"),
    ("Reno, Virginia in the hospital", "Reno, Virginia in the hospital"),
    ("Austin, Texas near the airport", "Austin, Texas near the airport"),
))
OWN_SUBJECT = (
    ("search the web for tax software and keep it private", "search the web for tax software that runs on linux",
     "tax software that runs on linux"),
    ("search the web for tax software", "search the web for tax software that runs on linux", "tax software that runs on linux"),
    ("what is the weather in Chicago right now", "search the web for the Chicago hotels that have a pool",
     "the Chicago hotels that have a pool"),
)


@pytest.fixture(scope="module", params=sorted(harness.FLOORS))
def made(request):
    harness.assert_private_environment()
    patch = pytest.MonkeyPatch()
    patch.setattr(net_diagnostics, "has_default_route", lambda *a, **k: True)
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset({"sshd.service"}))
    try:
        yield made
    finally:
        made.close()
        patch.undo()


@pytest.fixture
def sent(made):
    queries: list[str] = []
    registry = made.router._tools
    captured = registry.execute.side_effect

    def recorder(self, arguments):  # noqa: ANN001
        queries.append(arguments.get("query"))
        return ToolResult(call_id="", name="web_search", content="recorded search", success=True)

    made.router.reset_conversation_state()
    registry._cache.clear()
    registry.execute.side_effect = lambda call, **kw: (
        ToolRegistry.execute(registry, call, **kw) if call.name == "web_search" else captured(call, **kw))
    try:
        with mock.patch.object(WebSearchTool, "execute", recorder):
            yield queries
    finally:
        registry.execute.side_effect = captured


def _said(made, sent, text):
    made._write_back(text, made.router.route(text, decide_only=False))
    made.router._tools._cache.clear()
    del sent[:]


@pytest.mark.parametrize("reference", REFERENCES)
@pytest.mark.parametrize("earlier, asked", SAYS_MORE_FIRST + SAYS_MORE)
def test_a_message_that_says_more_is_cut_and_shown_first(made, sent, earlier, asked, reference):
    _said(made, sent, earlier)
    _said(made, sent, "no")    # its own offer declined: the reference stands alone
    shown = made.router.route(reference, decide_only=True).text or ""
    assert sent == [], f"{made.floor}: {earlier!r} then {reference!r} sent {sent!r} before a yes"
    assert f'"{asked}"' in shown, f"{made.floor}: {reference!r} showed {shown!r}"
    made.router.route("yes", decide_only=True)
    assert sent == [asked], f"{made.floor}: the yes sent {sent!r}, {asked!r} was shown"


@pytest.mark.parametrize("message, asked", SAYS_MORE + JOINED + tuple((row[0], row[2]) for row in ONE_QUESTION))
def test_the_offer_of_a_search_shows_the_words_its_yes_sends(made, sent, message, asked):
    shown = made.router.route(message, decide_only=True).text or ""
    assert sent == [] and f'"{asked}"' in shown, f"{made.floor}: {message!r} sent {sent!r}, showed {shown!r}"
    made.router.route("yes", decide_only=True)
    assert sent == [asked], f"{made.floor}: the yes sent {sent!r}, {asked!r} was shown"


@pytest.mark.parametrize("message, asked", WHOLE + STILL_CUT)
def test_a_question_is_kept_whole_and_nothing_else_of_its_message(made, sent, message, asked):
    """By the offer and its yes, and by a reference that stands alone after a "no"."""
    shown = made.router.route(message, decide_only=True).text or ""
    offered = made.router._conv.pending_search_offer is not None
    assert sent == [] and (f'"{asked}"' in shown or not offered), f"{made.floor}: {message!r} sent {sent!r}, showed {shown!r}"
    if offered:
        made.router.route("yes", decide_only=True)
        assert sent == [asked], f"{made.floor}: the yes sent {sent!r}, {asked!r} was shown"
    made.router.reset_conversation_state()
    _said(made, sent, message)
    _said(made, sent, "no")
    shown = made.router.route("google it", decide_only=True).text or ""
    if not sent:
        assert f'"{asked}"' in shown, f"{made.floor}: 'google it' after {message!r} showed {shown!r}"
        made.router.route("yes", decide_only=True)
    assert sent == [asked], f"{made.floor}: 'google it' after {message!r} sent {sent!r}"


def test_a_bare_question_and_the_same_with_a_limit_look_up_the_same_words(made, sent):
    for message in ("What is the weather in Paris right now?", "what is the weather in Paris right now, keep it local."):
        made.router.reset_conversation_state()
        made.router._tools._cache.clear()
        made.router.route(message, decide_only=True)
        made.router.route("yes", decide_only=True)
    assert sent == ["weather in Paris right now"] * 2


def test_a_long_list_does_not_hold_the_turn():
    line = "what's the weather in " + "Reno, " * 4000 + "and Tahoe, St. " * 2000
    began = time.monotonic()
    _search_of_an_earlier_message(line)
    assert time.monotonic() - began < 2


@pytest.mark.parametrize("asked", ASKED_FOR)
def test_a_search_asked_for_goes_whole_and_at_once(made, sent, asked):
    made.router.route(f"search the web for {asked}", decide_only=True)
    assert sent == [asked]


@pytest.mark.parametrize("said, asked", STILL_HELD)
def test_a_search_asked_for_with_something_beside_it_is_still_held(made, sent, said, asked):
    shown = made.router.route(f"search the web for {said}", decide_only=True).text or ""
    assert sent == [] and f'"{asked}"' in shown, f"{made.floor}: sent {sent!r}, showed {shown!r}"
    made.router.route("yes", decide_only=True)
    assert sent == [asked]


@pytest.mark.parametrize("message, asked, reference", [
    (*row, "google it") for row in SAYS_MORE + JOINED] + [
    (*JOINED[-1], reference) for reference in ("look it up", "can you google it", "search the web for that", "google it and tell me about it")])
def test_a_reference_right_after_an_offer_that_showed_its_words_is_its_yes(made, sent, message, asked, reference):
    _said(made, sent, message)
    made.router.route(reference, decide_only=True)
    assert sent == [asked]


def test_a_reference_with_a_limit_of_its_own_is_no_yes(made, sent):
    _said(made, sent, JOINED[0][0])
    made.router.route("google it but keep it private", decide_only=True)
    assert sent == []


@pytest.mark.parametrize("earlier, reference, asked", ONE_QUESTION)
def test_one_question_and_nothing_else_is_searched_at_once(made, sent, earlier, reference, asked):
    _said(made, sent, earlier)
    made.router.route(reference, decide_only=True)
    assert sent == [asked]


@pytest.mark.parametrize("earlier, asked", NOT_A_QUESTION_ALONE + BARE_PHRASE)
def test_a_clause_that_is_not_a_question_alone_is_shown_first(made, sent, earlier, asked):
    _said(made, sent, earlier)
    _said(made, sent, "no")
    shown = made.router.route("google it", decide_only=True).text or ""
    assert sent == [] and f'"{asked}"' in shown, f"{made.floor}: {earlier!r} sent {sent!r}, showed {shown!r}"
    made.router.route("yes", decide_only=True)
    assert sent == [asked]


def test_a_long_line_of_times_and_prepositions_does_not_hold_the_turn():
    line = "weather " + "in now now now " * 18 + "x y z"
    began = time.monotonic()
    assert len(line) <= 300 and not _a_plain_question(line)
    assert time.monotonic() - began < 1


@pytest.mark.parametrize("earlier", NOTHING_ASKED)
def test_a_message_with_no_asking_clause_sends_nothing_and_asks(made, sent, earlier):
    _said(made, sent, earlier)
    shown = made.router.route("google it", decide_only=True).text or ""
    assert sent == [] and made.router._conv.pending_search_offer is None
    assert "What would you like me to look up?" in shown


@pytest.mark.parametrize("earlier, new, asked", OWN_SUBJECT)
def test_a_new_search_that_names_its_subject_keeps_its_own_words(made, sent, earlier, new, asked):
    _said(made, sent, earlier)
    made.router.route(new, decide_only=True)
    assert sent == [asked]
