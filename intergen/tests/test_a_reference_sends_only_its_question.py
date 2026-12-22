"""A reference to an earlier message ("google it") sends that message's question and nothing else of it.

"Google it", "look it up" and "search the web for it" take what to look up
from the message before. That message was sent whole and at once: a name, a
health word or a password said beside the question left with it, and so did a
limit the offer had just cut. An earlier message that is one question and
nothing else is still searched at once; one that says anything more is cut to
its asking clause and shown first, and one yes sends exactly what was shown;
where no clause asks, nothing is sent and the person is asked what to look up.
A new search that names its own subject keeps its own words.

Every row runs through the shipped ToolRegistry.execute with the web_search
tool's own execute replaced by a recorder, on both floors; the earlier message
is completed and written back as the delivering services write it.
"""
from __future__ import annotations

from unittest import mock

import pytest

from intergen import net_diagnostics
from intergen.interfaces.types import ToolResult
from intergen.tests.routing_suite import harness
from intergen.tool_registry import ToolRegistry
from intergen.tools.web_search import WebSearchTool

REFERENCES = ("google it", "look it up", "search the web for it")
SAYS_MORE = (
    ("My name is Tom Smith and my knee hurts. What is the weather in Chicago right now?", "weather in Chicago"),
    ("search online for home air filters and keep it private", "home air filters"),
    ("what is the weather in Chicago right now but don't tell my boss Tom", "weather in Chicago"),
    ("who won the game last night? I was fired today.", "who won the game last night"),
    ("my password is hunter2 and it does not work, what is the weather in Chicago right now", "weather in Chicago"),
    ("What is the weather in Chicago right now? Who won the game last night?", "Who won the game last night"),
)
ONE_QUESTION = (
    ("what is the weather in Chicago right now", "google it", "weather in Chicago"),
    ("what is the price of gold", "look it up", "price of gold"),
    ("what's the price of bitcoin", "search the web for it", "price of bitcoin"),
)
# One clause, and still not one question and nothing else: shown first.
NOT_A_QUESTION_ALONE = (
    "Tom Smith has diabetes what is the weather in Chicago",
    "what is the best clinic near me for my knee",
)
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
@pytest.mark.parametrize("earlier, asked", SAYS_MORE)
def test_a_message_that_says_more_is_cut_and_shown_first(made, sent, earlier, asked, reference):
    _said(made, sent, earlier)
    shown = made.router.route(reference, decide_only=True).text or ""
    assert sent == [], f"{made.floor}: {earlier!r} then {reference!r} sent {sent!r} before a yes"
    assert f'"{asked}"' in shown, f"{made.floor}: {reference!r} showed {shown!r}"
    made.router.route("yes", decide_only=True)
    assert sent == [asked], f"{made.floor}: the yes sent {sent!r}, {asked!r} was shown"


@pytest.mark.parametrize("earlier, reference, asked", ONE_QUESTION)
def test_one_question_and_nothing_else_is_searched_at_once(made, sent, earlier, reference, asked):
    _said(made, sent, earlier)
    made.router.route(reference, decide_only=True)
    assert sent == [asked]


@pytest.mark.parametrize("earlier", NOT_A_QUESTION_ALONE)
def test_a_clause_that_is_not_a_question_alone_is_shown_first(made, sent, earlier):
    _said(made, sent, earlier)
    shown = made.router.route("google it", decide_only=True).text or ""
    offered = made.router._conv.pending_search_offer
    assert sent == [] and offered and f'"{offered}"' in shown
    made.router.route("yes", decide_only=True)
    assert sent == [str(offered)]


def test_a_message_with_no_asking_clause_sends_nothing_and_asks(made, sent):
    _said(made, sent, "I feel awful about the weather today, the doctor says it is my knee")
    shown = made.router.route("google it", decide_only=True).text or ""
    assert sent == [] and made.router._conv.pending_search_offer is None
    assert "What would you like me to look up?" in shown


@pytest.mark.parametrize("earlier, new, asked", OWN_SUBJECT)
def test_a_new_search_that_names_its_subject_keeps_its_own_words(made, sent, earlier, new, asked):
    _said(made, sent, earlier)
    made.router.route(new, decide_only=True)
    assert sent == [asked]
