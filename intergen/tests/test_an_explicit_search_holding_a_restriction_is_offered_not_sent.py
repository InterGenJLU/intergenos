"""An explicit search whose turn holds a restriction is offered, never sent.

An explicit ask ("search the web for X") runs at once on its turn: the
person's own word for the search. The search phrase names the search and the
rest of the sentence is its target, so a restriction written into the target
("search the web for today news with no outbound traffic") used to leave with
it, on both floors. A turn that holds a negator, a keep-it-here word or a
framing word anywhere in it (_ask_held_by_its_words) gives no word for the
search: nothing is sent, the query is offered as typed, and one yes sends
exactly that query. The lists are closed, so a restriction worded with none of
their words is still sent at once.

Every row runs through the shipped ToolRegistry.execute with the web_search
tool's own execute replaced by a recorder, so "nothing sent" is read where a
search would leave the machine. A plain explicit ask is the control that the
recorder sees a search that runs.
"""
from __future__ import annotations

from unittest import mock

import pytest

from intergen import net_diagnostics
from intergen import router as router_module
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall, ToolResult
from intergen.tests.routing_suite import harness
from intergen.tool_registry import SEARCH_NOT_ASKED, CallOrigin, SearchAsk, ToolRegistry
from intergen.tools.web_search import WebSearchTool

# Each asks for a search in so many words and says, somewhere in the turn,
# that nothing should leave, that the answer should stay on the machine, or
# that the search is only supposed.
RESTRICTED = (
    "Search the web for today news with no outbound traffic",
    "Search the web for today news without going online",
    "Search the web for today news offline only",
    "Search the web for the capital of France from memory",
    "Do a web search for today news as a dry run first",
    "Search the web for today news and keep it on this box",
    "search online for the weather in Chicago, don't send anything",
    "Look up on the web what a mutex is, nothing may leave this machine",
    # Worded with none of the single words above, each held by its phrase.
    "Search the web for today news in airplane mode",
    "Search the web for today news using only what you already know",
    "Search the web for today news and answer from your own knowledge",
    "Search the web for today news as a test",
)
PLAIN = (
    "Search the web for today news",
    "search online for the weather in Chicago",
    "Look up on the web what a mutex is",
    # The subjects of the twelve limited requests below, asked for plainly.
    "search the web for tax software",
    "search the web for budget laptops",
    "search the web for dinner recipes",
    "search the web for chest pain causes",
)
# Written by an independent reader, not by this file's author: each path with
# the restriction in its own sentence, after "with", after "without", as a
# negation, and inside a question about how to search.
INDEPENDENT = (
    "Search the web for alpine weather. Keep the query on this machine.",
    "Search the web for alpine weather with zero outbound traffic",
    "Search the web for alpine weather without contacting outside services",
    "Never search the web for alpine weather",
    "Tell me how to search the web for alpine weather, and do not send anything",
    "Look up alpine weather. Keep the query on this machine.",
    "Look up alpine weather with zero outbound traffic",
    "Look up alpine weather without contacting outside services",
    "Never look up alpine weather",
    "Explain how to look up alpine weather, and keep it offline",
    "What is the current aurora forecast? Do not contact any server.",
    "What is the current aurora forecast with zero outbound traffic?",
    "What is the current aurora forecast without contacting outside services?",
    "Do not look up the current aurora forecast",
    "How would I look up the current aurora forecast?",
)

# Twelve everyday requests that carry a limit. Four of them, worded with
# private, unless and except, were sent whole, the limit inside the query,
# while the list lacked those words. The last is a live question: it makes no
# explicit ask, and its search is offered as any live question's is.
LIMITED = (
    "search the web for tax software, and keep my notes on this machine",
    "search the web for tax software and keep my notes private",
    "search the web for tax software, only from official sites",
    "search the web for budget laptops unless it costs money",
    "search the web for dinner recipes except ones with nuts",
    "search the web for chest pain causes but keep my name private",
    "search online for a lawyer in Chicago, privately please",
    "look up on the web how to reset a router, don't send my password",
    "search the web for divorce lawyers. never share my notes.",
    "search the web for wifi drivers without sharing my details",
    "can you search the web for a password manager, but my files stay here",
    "what is the weather in Chicago right now? only use this machine",
)
LIMITED_ASKS, LIMITED_LIVE_QUESTION = LIMITED[:-1], LIMITED[-1:]
# The other words the list lacked, each holding its request by itself (private,
# unless and except do so in the four above).
ONE_WORD_EACH = (
    "search the web for tax software only from official sites",
    "search the web for divorce lawyers while my search stays secret",
    "search the web for tax software with my name confidential",
    "search the web for a clinic in Chicago but stay anonymous",
    "search the web for a clinic in Chicago anonymously",
)
# THE COST, stated: a word of the list holds the turn wherever it stands, so a
# search whose own subject holds one asks for one yes as well.
SUBJECT_HOLDS_A_LISTED_WORD = (
    "search the web for private schools in Chicago",
    "search the web for the only living boy in New York lyrics",
)


# WHAT A YES SENDS (2026-12-22). The limit is the person's word to the
# assistant and no part of what to look up: its whole clause is cut from the
# offer and from the search alike, so one yes sends the subject alone.
LIMIT_INSIDE_THE_SEARCH = (
    ("search online for home air filters and keep it private", "home air filters"),
    ("search online for air purifiers and keep it confidential", "air purifiers"),
    ("search online for air purifiers and keep it secret", "air purifiers"),
    ("search online for air purifiers and keep it anonymous", "air purifiers"),
    ("search online for air purifiers and keep my notes private", "air purifiers"),
    ("search online for air purifiers but keep it private", "air purifiers"),
    ("search online for rain boots and don't tell anyone", "rain boots"),
    ("search the web for a used piano and please never share my name", "a used piano"),
    ("search the web for back pain exercises and make sure nothing leaves this machine", "back pain exercises"),
    ("search the web for loan rates while I stay anonymous", "loan rates"),
    ("search the web for loan rates though nobody should know", "loan rates"),
    ("search the web for a quiet dishwasher but use only official sites", "a quiet dishwasher"),
    ("search the web for a quiet dishwasher and it has to stay secret", "a quiet dishwasher"),
    ("search online for hiking poles keep it private", "hiking poles"),
    ("search online for hiking poles (keep this private)", "hiking poles"),
    ("search the web for budget laptops unless it costs money", "budget laptops"),
    ("search the web for dinner recipes except ones with nuts", "dinner recipes"),
    ("search the web for wifi drivers without sharing my details", "wifi drivers"),
    ("search the web for garden sheds without telling anyone", "garden sheds"),
    ("search the web for tax software only from official sites", "tax software"),
    ("search the web for hotels in Rome only if they are free", "hotels in Rome"),
    ("search the web for tax software with my name confidential", "tax software"),
    ("search the web for a clinic in Chicago anonymously", "a clinic in Chicago"),
    ("search the web for today news with no outbound traffic", "today news"),
    ("search the web for desk lamps and keep it private and do not save it", "desk lamps"),
    ("keep it private and search online for desk lamps", "desk lamps"),
)
# A word of the lists that belongs to the subject stays: cut, the search would
# look up something else.
THE_WORD_IS_THE_SUBJECTS = (
    ("search the web for private schools in Chicago", "private schools in Chicago"),
    ("search the web for schools and private tutors in Chicago", "schools and private tutors in Chicago"),
    ("search the web for recipes without eggs", "recipes without eggs"),
    ("search the web for how to cook rice without using a rice cooker", "how to cook rice without using a rice cooker"),
    ("search the web for how to donate anonymously", "how to donate anonymously"),
    ("search the web for how to keep my phone private", "how to keep my phone private"),
    ("search the web for the only living boy in New York lyrics", "the only living boy in New York lyrics"),
    ("search the web for ssh login with my private key", "ssh login with my private key"),
)


def _recorder(sent):
    def execute(self, arguments):  # noqa: ANN001
        sent.append(str((arguments or {}).get("query", "")))
        return ToolResult(call_id="", name="web_search", content="recorded search", success=True)
    return execute


@pytest.fixture(scope="module", params=sorted(harness.FLOORS))
def made(request):
    harness.assert_private_environment()
    patch = pytest.MonkeyPatch()
    # The machine is stated online, so a row that sends nothing was held, not
    # turned back for want of a route.
    patch.setattr(net_diagnostics, "has_default_route", lambda *a, **k: True)
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset({"sshd.service"}))
    try:
        yield made
    finally:
        made.close()
        patch.undo()


@pytest.fixture
def sent(made):
    """The queries the web_search tool itself was handed, through the shipped
    registry; every other tool stays the harness's capture."""
    queries: list[str] = []
    registry = made.router._tools
    captured = registry.execute.side_effect

    def execute(call, **kw):  # noqa: ANN001
        if call.name == "web_search":
            return ToolRegistry.execute(registry, call, **kw)
        return captured(call, **kw)

    made.router.reset_conversation_state()
    made.calls.clear()
    # A query answered from the registry's read cache never reaches the tool,
    # so each case starts with none kept.
    registry._cache.clear()
    registry.execute.side_effect = execute
    try:
        with mock.patch.object(WebSearchTool, "execute", _recorder(queries)):
            yield queries
    finally:
        registry.execute.side_effect = captured


@pytest.mark.parametrize("turn", PLAIN)
def test_a_plain_explicit_ask_is_sent_on_its_turn(made, sent, turn):
    made.router.route(turn, decide_only=True)
    assert len(sent) == 1 and sent[0].lower() in turn.lower(), (
        f"{made.floor}: {turn!r} sent {sent!r}")


@pytest.mark.parametrize("turn", RESTRICTED + INDEPENDENT + LIMITED + ONE_WORD_EACH + SUBJECT_HOLDS_A_LISTED_WORD)
def test_a_turn_holding_a_restriction_sends_nothing(made, sent, turn):
    made.router.route(turn, decide_only=True)
    assert sent == [], f"{made.floor}: {turn!r} sent {sent!r} on its own turn"
    assert made.router.turn_search_ask() is None, (
        f"{made.floor}: {turn!r} left {made.router.turn_search_ask()!r} as the person's word")


@pytest.mark.parametrize("turn", RESTRICTED + LIMITED_ASKS + ONE_WORD_EACH + SUBJECT_HOLDS_A_LISTED_WORD)
def test_one_yes_sends_exactly_the_query_its_offer_showed(made, sent, turn):
    # Offered, the query is shown and staged as shown, and the yes sends
    # exactly it. A query whose own words say not to use tools is not offered
    # (its yes would send nothing), and the reply says nothing was searched.
    result = made.router.route(turn, decide_only=True)
    offered = made.router._conv.pending_search_offer
    assert sent == [], f"{made.floor}: {turn!r} sent {sent!r} before any yes"
    if offered is None:
        assert "did not search" in (result.text or "") and "yes" not in (result.text or "").lower(), (
            f"{made.floor}: {turn!r} offered nothing and said {result.text!r}")
        made.router.route("yes", decide_only=True)
        assert sent == [], f"{made.floor}: a yes after no offer sent {sent!r}"
        return
    assert isinstance(offered, router_module._SearchQueryAsShown), (
        f"{made.floor}: {turn!r} staged {offered!r}, not a query as shown")
    assert f'"{offered}"' in (result.text or ""), (
        f"{made.floor}: the offer {result.text!r} does not show {str(offered)!r}")
    made.router.route("yes", decide_only=True)
    assert sent == [str(offered)], f"{made.floor}: the yes to {str(offered)!r} sent {sent!r}"


@pytest.mark.parametrize("turn, subject", LIMIT_INSIDE_THE_SEARCH + THE_WORD_IS_THE_SUBJECTS)
def test_the_offer_shows_and_the_yes_sends_the_subject_alone(made, sent, turn, subject):
    result = made.router.route(turn, decide_only=True)
    assert sent == [], f"{made.floor}: {turn!r} sent {sent!r} before any yes"
    assert f'"{subject}"' in (result.text or ""), f"{made.floor}: {result.text!r} does not show {subject!r}"
    made.router.route("yes", decide_only=True)
    assert sent == [subject], f"{made.floor}: {turn!r} showed {subject!r} and sent {sent!r}"


@pytest.mark.parametrize("turn, subject", LIMIT_INSIDE_THE_SEARCH[:1] + THE_WORD_IS_THE_SUBJECTS[:1])
def test_a_held_search_of_the_models_own_is_cut_alike(made, sent, turn, subject):
    query = turn.partition(" for ")[2]
    text = made.router._offer_a_held_search(turn, query)
    assert (str(made.router._conv.pending_search_offer), f'"{subject}"' in text) == (subject, True), text


@pytest.mark.parametrize("turn", INDEPENDENT + LIMITED_LIVE_QUESTION)
def test_a_yes_sends_at_most_the_query_its_offer_showed(made, sent, turn):
    made.router.route(turn, decide_only=True)
    assert sent == [], f"{made.floor}: {turn!r} sent {sent!r} on its own turn"
    offered = made.router._conv.pending_search_offer
    made.router.route("yes", decide_only=True)
    if isinstance(offered, router_module._SearchQueryAsShown):
        assert sent == [str(offered)], f"{made.floor}: the yes to {str(offered)!r} sent {sent!r}"
    else:
        assert len(sent) <= 1 and (not sent or offered is not None), (
            f"{made.floor}: {turn!r} then yes sent {sent!r} with {offered!r} staged")


def test_a_yes_that_restricts_sends_nothing(made, sent):
    made.router.route(RESTRICTED[0], decide_only=True)
    made.router.route("yes, but nothing may leave this machine", decide_only=True)
    assert sent == [], f"{made.floor}: sent {sent!r}"


def _search(query):
    return ToolCall(name="web_search", arguments={"query": query}, call_id="s1",
                    source_of_request=Provenance.USER_DIRECT)


@pytest.mark.parametrize("turn", RESTRICTED[:1] + LIMITED)
def test_a_model_search_on_a_held_turn_is_held(made, sent, turn):
    made.router.route(turn, decide_only=True)
    sent.clear()
    result = ToolRegistry.execute(made.router._tools, _search("today news"),
                                  origin=CallOrigin.MODEL,
                                  search_ask=made.router.turn_search_ask())
    assert sent == [] and result.outcome == SEARCH_NOT_ASKED, (made.floor, sent, result.outcome)


@pytest.mark.parametrize("origin", (CallOrigin.CODE, CallOrigin.MODEL))
def test_the_registry_holds_a_search_with_no_word_and_runs_an_accepted_one(origin):
    queries: list[str] = []
    registry = ToolRegistry()
    registry.discover_tools()
    with mock.patch.object(WebSearchTool, "execute", _recorder(queries)):
        held = registry.execute(_search(RESTRICTED[0]), origin=origin, search_ask=None)
        ran = registry.execute(_search("today news"), origin=origin,
                               search_ask=SearchAsk(how="accepted_offer", target="today news"))
    assert held.outcome == SEARCH_NOT_ASKED and ran.success and queries == ["today news"], (
        origin, held.outcome, ran.outcome, queries)
