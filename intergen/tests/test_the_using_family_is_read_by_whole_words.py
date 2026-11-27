"""The using family is read by whole words, and a question of the machine's
lag or slowness is the system map's.

The system map's predicate and the plain line's claim read the using family's
four verbs (using, consuming, hogging, eating) and its state words as letters,
so a word that only holds one claimed the turn: "causing" and "confusing" hold
"using", "overheating" holds "eating". On the locked floor a question that the
map's readings answer ("what's causing my system to lag") was then told by
code that the map holds no reading of it, and a turn that asks nothing of the
machine ("why is my system confusing me") was given the same line.

THE RULE. The family's verbs and its state words are whole words, in the
predicate and in the plain line's claim alike. A question of the machine's lag
or slowness (a word of slowness beside a word that names the machine, both
whole words) is the map's: its readings, the load and the top processes,
answer it.
"""

from __future__ import annotations

import time

import pytest

from intergen import router as router_module
from intergen import state_cache as sc
from intergen.router import ConversationRouter
from intergen.tests.routing_suite import harness

PLAIN = router_module._MAP_HOLDS_NO_READING

LAG_OR_SLOWNESS = (
    "what's causing my system to lag",
    "what is causing my computer to be so slow",
    "why is my machine so sluggish",
    "my pc is lagging",
)
LETTERS_ONLY = (
    "why is my system confusing me",
    "is the system overheating right now",
)
THE_FAMILY_BY_WHOLE_WORDS = (
    "what is eating my computer",
    "what's hogging my machine",
    "what is consuming the cpu",
    "whats using my memory",
)
THE_LETTERS_ALONE = (
    "what is causing my computer to restart",
    "this system is confusing",
    "is my machine overheating",
    "the cpu is beating the benchmark",
)
HELD_BLOCKS = {
    "load_average": "0.42 0.36 0.31 2/1234 56789",
    "memory_usage": "Mem:            31Gi       8.0Gi       1.0Gi",
    "top_processes": " 3.1  1.2 standin-a\n 1.0  0.4 standin-b",
    "recent_errors": "stand-in: a recorded error line",
    "service_list": "dbus.service loaded active running D-Bus",
}


@pytest.fixture(scope="module")
def claims():
    """The predicate asked of a text, on a router made without its
    constructor: the predicate reads the class's own sets and nothing else."""
    return ConversationRouter.__new__(ConversationRouter)._is_system_map_query


@pytest.fixture(scope="module")
def family():
    return ConversationRouter.__new__(ConversationRouter)._holds_the_using_family


@pytest.mark.parametrize("text", THE_FAMILY_BY_WHOLE_WORDS)
def test_the_family_by_whole_words_is_the_family(text, family):
    assert family(text.lower()) is True


@pytest.mark.parametrize("text", THE_LETTERS_ALONE + LETTERS_ONLY)
def test_the_letters_alone_are_not_the_family(text, family):
    assert family(text.lower()) is False


@pytest.mark.parametrize("text", LAG_OR_SLOWNESS)
def test_a_question_of_the_machines_lag_or_slowness_is_the_maps(text, claims):
    assert claims(text) is True


@pytest.mark.parametrize("text", LETTERS_ONLY)
def test_a_turn_that_only_holds_the_letters_is_not_the_maps(text, claims):
    assert claims(text) is False


def _held_cache():
    """The tree's own state cache, never started, holding HELD_BLOCKS: it
    polls nothing and runs no pipeline."""

    class Held(sc.StateCache):
        def refresh_dynamic(self, **_kw) -> bool:
            return False

        @staticmethod
        def _run_pipeline(*_a, **_k):
            raise RuntimeError("the held state cache runs no pipeline")

        def start(self) -> None:
            raise RuntimeError("the held state cache is never started")

    cache = Held()
    now = time.monotonic()
    for key, value in HELD_BLOCKS.items():
        cache._cache[key] = sc.CachedValue(
            value=value, timestamp=now, command="(held)",
            stale_after=float("inf"))
    return cache


@pytest.fixture(scope="module", params=harness.FLOORS)
def walked(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset())
    made.router._state_cache = _held_cache()
    try:
        yield made, request.param
    finally:
        made.close()


def _answered(made, text):
    made._fresh("")
    return made.router.route(text, decide_only=True)


@pytest.mark.parametrize("text", LAG_OR_SLOWNESS)
def test_the_map_answers_a_question_of_lag_or_slowness_from_its_data(
        walked, text):
    made, _floor = walked
    row, _ms = made.whole(text)
    assert row["source"] == "system_map", row["source"]
    assert _answered(made, text).text != PLAIN


@pytest.mark.parametrize("text", LETTERS_ONLY)
def test_the_letters_alone_are_given_no_plain_line(walked, text):
    made, _floor = walked
    row, _ms = made.whole(text)
    assert row["source"] != "system_map", row["source"]
    assert _answered(made, text).text != PLAIN
