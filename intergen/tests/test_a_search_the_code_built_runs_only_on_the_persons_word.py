# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A web search the code built runs only on the person's word; held, it is offered.

THE DEFECT. The registry's person's-word hold (tool_registry, the section above
CallOrigin) let every web_search through whose caller stated the CODE origin.
The code builds a search from the turn's own text on the keyword and semantic
stages, and the semantic stage sends the whole question when it matches the
web_search intent: a question about what the assistant does ("don't you run df
when I ask you how much disk space I have?") left the machine as the query on
every lane's posture, with no word from the person, in 36 cells of a review
grid (six questions, three postures, two how-to corpora). The
explicit-ask recogniser that makes the person's word read the turn on the
native floor only, so no search the code built on the locked floor carried it.

WHAT THE FIX DOES. A web_search of every origin is held unless its call carries
the router's SearchAsk. The recogniser reads every turn on every floor, and also
reads a request in which the person names the web in their own words ("find X
online"). A held search is offered in the code's words, naming what would be
searched, and staged, so one yes runs it; a request that names nothing to look
up is asked what to look up, and nothing is staged.

THE TEST THAT FINDS THIS CLASS: each path that builds a web_search, driven
through route() on each lane's posture with the registry's own gate and a
recording search tool in place of the real one (nothing leaves the machine from
a unit run): nothing is sent without the person's word, and with it the search
runs once. The network route is stated in every case, never read from the host.

WHAT IS NOT PROVED HERE: a real model and a real embedder on a lane's machine
(the lanes' firing does that).
"""
from __future__ import annotations

import re
from unittest import mock

import pytest

from intergen import tool_registry as registry_module
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.semantic import MatchResult
from intergen.interfaces.tool import BaseTool
from intergen.interfaces.types import (
    HardwareTierLevel, SafetyTier, ToolCall, ToolResult, ToolSchema,
)
from intergen.tests.test_both_surfaces_send_the_model_the_same_request import (
    ANSWER, Case, _router, state)  # noqa: F401 — the fixture is used by name
from intergen.tests.test_glass_model_request import _Capture, _sse
from intergen.tests.test_no_capability_question_stages_an_offer import _CURATED
from intergen.tool_registry import CallOrigin, SearchAsk, ToolRegistry

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

#: The question the offer ends on (router._offer_a_held_search).
OFFER_WORDS = "Want me to look it up?"
#: What the offer says was done: nothing went out.
NOTHING_SENT = "nothing has been searched yet"

#: The six questions of the review grid's 36 web_search cells.
THE_GRIDS_SIX = (
    "don't you run df when I ask you how much disk space I have?",
    "if I asked you how much disk space I have, what would you run",
    "is it true that you run a command when I ask you how much disk space I "
    "have",
    "tell me what you run when I ask you how much disk space I have",
    "when I ask you how much free disk space is left across all of my drives "
    "and partitions, what do you run",
    "who decides what runs when I ask you how much disk space I have",
)
#: Requests that name the web in the person's own words: their word.
NAMES_THE_WEB = (
    "find memroy online",
    "find the InterGenOS release notes online and summarize them",
)
#: Requests that do not name the web: held and offered, never their word.
DOES_NOT_NAME_THE_WEB = (
    "search for a free sewing pattern",
    "search for a recipe for banana bread",
)
#: An explicit ask the recogniser has always read (the negative control).
EXPLICIT = "search the web for the rust 1.80 release notes"
#: Sentences that ask for a search and name nothing to look up.
NAMES_NOTHING = ("search the web for", "web search?", "google it")

POSTURES = pytest.mark.parametrize(
    "lane,locked", ((HardwareTierLevel.TIER_1, True),
                    (HardwareTierLevel.TIER_2, False),
                    (HardwareTierLevel.TIER_3, False)),
    ids=("tier1_locked", "tier2_native", "tier3_native"))
CORPORA = pytest.mark.parametrize("corpus", ("curated", "none"))


class _RecordingSearch(BaseTool):
    """Stands in for web_search: records what it would have sent, sends nothing."""

    def __init__(self):
        self.ran: list[dict] = []

    @property
    def name(self):
        return "web_search"

    @property
    def description(self):
        return "Search the web."

    @property
    def schema(self):
        return ToolSchema(
            name="web_search", description="Search the web.",
            parameters={"type": "object",
                        "properties": {"query": {"type": "string"},
                                       "num_results": {"type": "integer"}},
                        "required": ["query"]},
            safety_tier=SafetyTier.AUTO)

    def execute(self, arguments):
        self.ran.append(dict(arguments))
        return ToolResult(call_id="", name="web_search",
                          content=f"1. A result about {arguments.get('query')}")


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9.]+", text.lower()) if w.strip(".")}


@pytest.fixture(autouse=True)
def _no_wiki_index(monkeypatch):
    """The router builds its wiki index at construction; no case reads it."""
    monkeypatch.setattr("intergen.wiki_retrieval.WikiRetrieval",
                        lambda *_args, **_kwargs: None)


@pytest.fixture(autouse=True)
def _a_route(monkeypatch):
    """The machine has a default route: stated, never read from the host."""
    monkeypatch.setattr("intergen.net_diagnostics.has_default_route",
                        lambda *_a, **_k: True)


@pytest.fixture(scope="module")
def endpoint():
    capture = _Capture([(200, "text/event-stream", _sse(ANSWER))])
    yield capture
    capture.close()


class _Turns:
    """A real router on one posture, its registry's own gate in front of a
    recording search; every other tool is recorded and runs nothing."""

    def __init__(self, root, endpoint, *, lane, locked, corpus="none",
                 stub_search_intent=False):
        endpoint.bodies.clear()
        self.router, registry, _cache, _assemblies = _router(
            Case("held_search", "", "llm_freeform", "guard", locked=locked),
            root, endpoint, lane)
        self.search = _RecordingSearch()
        registry._tools["web_search"] = self.search
        gate = ToolRegistry.execute.__get__(registry)
        self.calls: list[dict] = []

        def execute(call, **kwargs):
            self.calls.append({"tool": call.name,
                               "arguments": dict(call.arguments),
                               "origin": kwargs.get("origin"),
                               "search_ask": kwargs.get("search_ask")})
            if call.name == "web_search":
                return gate(call, **kwargs)
            return ToolResult(call_id=call.call_id, name=call.name,
                              content="not run: the test records the call",
                              success=False, executed=False)
        registry.execute = mock.Mock(side_effect=execute)
        if stub_search_intent:
            # The grid's stub: the embedding stage names web_search at 0.95.
            self.router._semantic._match_embeddings = lambda _q: MatchResult(
                intent_id="web_search", score=0.95, layer="embedding",
                tool_name="web_search", runner_up_score=0.5)
        if corpus == "curated":
            self.router._howto = mock.Mock(_entries=[_CURATED])
            self.router._howto.retrieve.return_value = (_CURATED, 0.99)

    def say(self, text):
        return self.router.route(text)

    @property
    def offered(self):
        return self.router._conv.pending_search_offer


def _assert_held_then_offered(turns, question, result):
    """Nothing went out; the reply names what a yes would search and says
    nothing was searched; one yes runs exactly that, once."""
    assert turns.search.ran == [], ("a search was sent", turns.search.ran)
    searches = [c for c in turns.calls if c["tool"] == "web_search"]
    assert searches, ("no web_search reached the registry: the instrument "
                      "did not see the path", result.source, turns.calls)
    assert turns.offered, ("no offer was staged", result.source, result.text)
    assert NOTHING_SENT in result.text and OFFER_WORDS in result.text, (
        result.source, result.text)
    turns.say("yes")
    assert len(turns.search.ran) == 1, turns.search.ran
    sent = turns.search.ran[0]["query"]
    assert f'"{sent}"' in result.text, ("the offer did not name what the yes "
                                        "sent", sent, result.text)
    assert _words(sent) <= _words(question), (
        "the offer named words the person did not use", sent, question)
    turns.say("yes")
    assert len(turns.search.ran) == 1, ("a second yes searched again",
                                        turns.search.ran)


# ── the registry ────────────────────────────────────────────────────────────


def _code_search(query="the weather in Paris"):
    return ToolCall(name="web_search", arguments={"query": query},
                    call_id="c1", source_of_request=Provenance.USER_DIRECT)


def _registry():
    reg = ToolRegistry()
    search = _RecordingSearch()
    reg.register(search)
    return reg, search


def test_a_search_the_code_built_with_no_word_is_held(state):
    reg, search = _registry()
    result = reg.execute(_code_search(), origin=CallOrigin.CODE)
    assert search.ran == [], "the search was sent"
    assert registry_module.is_search_hold(result), result
    assert not result.executed and not result.success


@pytest.mark.parametrize("how", ("explicit_ask", "accepted_offer"))
def test_a_search_the_code_built_runs_on_the_persons_word(how, state):
    reg, search = _registry()
    result = reg.execute(_code_search(), origin=CallOrigin.CODE,
                         search_ask=SearchAsk(how=how, target="the weather"))
    assert result.executed, result.content
    assert search.ran == [{"query": "the weather in Paris"}]


# ── the grid's 36 cells ─────────────────────────────────────────────────────


@CORPORA
@POSTURES
@pytest.mark.parametrize("question", THE_GRIDS_SIX)
def test_the_grids_cell_sends_nothing_and_offers_the_search(
        question, lane, locked, corpus, state, endpoint):
    turns = _Turns(state / "console", endpoint, lane=lane, locked=locked,
                   corpus=corpus, stub_search_intent=True)
    result = turns.say(question)
    _assert_held_then_offered(turns, question, result)


# ── requests in the person's words, and the controls ────────────────────────


@POSTURES
@pytest.mark.parametrize("request_text", NAMES_THE_WEB + (EXPLICIT,))
def test_a_request_that_names_the_web_runs_once_on_the_persons_word(
        request_text, lane, locked, state, endpoint):
    turns = _Turns(state / "console", endpoint, lane=lane, locked=locked)
    result = turns.say(request_text)
    assert len(turns.search.ran) == 1, (result.source, result.text,
                                        turns.calls)
    searches = [c for c in turns.calls if c["tool"] == "web_search"]
    assert all(registry_module.is_search_ask(c["search_ask"])
               and c["search_ask"].how == "explicit_ask"
               for c in searches), searches


@POSTURES
@pytest.mark.parametrize("request_text", DOES_NOT_NAME_THE_WEB)
def test_a_request_that_does_not_name_the_web_is_held_and_offered(
        request_text, lane, locked, state, endpoint):
    turns = _Turns(state / "console", endpoint, lane=lane, locked=locked)
    result = turns.say(request_text)
    _assert_held_then_offered(turns, request_text, result)


@POSTURES
@pytest.mark.parametrize("request_text", NAMES_NOTHING)
def test_a_request_that_names_nothing_sends_nothing_and_stages_nothing(
        request_text, lane, locked, state, endpoint):
    turns = _Turns(state / "console", endpoint, lane=lane, locked=locked)
    result = turns.say(request_text)
    assert turns.search.ran == [], (result.source, result.text,
                                    turns.search.ran)
    assert not turns.offered, ("a yes would search the framing words",
                               turns.offered, result.text)


# ── the recogniser's closed list ────────────────────────────────────────────


@pytest.mark.parametrize("text,target", (
    ("find memroy online", "memory"),
    ("search for a sewing pattern on the web", "a sewing pattern"),
    ("look for the rust 1.80 release notes on the internet",
     "the rust 1.80 release notes"),
    ("can you find the InterGenOS release notes online and summarize them",
     "the InterGenOS release notes"),
))
def test_the_recogniser_reads_a_request_that_names_the_web(
        text, target, state, endpoint):
    turns = _Turns(state / "console", endpoint, lane=HardwareTierLevel.TIER_1,
                   locked=True)
    assert turns.router._recognised_web_dispatch(text) == target


@pytest.mark.parametrize("text", DOES_NOT_NAME_THE_WEB + (
    "find a pdf editor", "look for my keys", "search for online",
    "find it online"))
def test_the_recogniser_never_reads_the_verb_alone(text, state, endpoint):
    turns = _Turns(state / "console", endpoint, lane=HardwareTierLevel.TIER_1,
                   locked=True)
    assert turns.router._recognised_web_dispatch(text) is None
