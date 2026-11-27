"""What abuses, misuses or pauses the machine is the system map's.

The using family is read by whole words, so a word that only holds the letters
of one of its verbs claims no turn. Three such words ask the map's readings in
their own right when they are said of the machine: "what is abusing my
computer" and "why is my system misusing" ask what strains it, and "why is my
system pausing" asks why it stalls. The map answered them from its readings
while the family was read by letters; read by whole words, they reached the
model with no reading on the locked floor and the model with tools on the
native floor.

THE RULE. A word that asks what stalls, abuses or misuses the machine
(pausing, abusing, misusing) is the map's in two frames: the machine is the
word's subject and the word takes no object, or the turn asks what does it to
the machine. Its readings, the load and the top processes, answer it.

ITS CONTROL: beside the machine in another frame the same words name the
person's own act or another person's ("pausing a download on my pc", "someone
is abusing my computer"), which the readings do not answer; with no word that
names the machine they are not the map's; a word that only holds the letters
stays no claim.
"""

from __future__ import annotations

import time

import pytest

from intergen import router as router_module
from intergen import state_cache as sc
from intergen.router import ConversationRouter
from intergen.tests.routing_suite import harness

PLAIN = router_module._MAP_HOLDS_NO_READING

THE_MACHINES = (
    "why is my system abusing",
    "what is abusing my computer",
    "why is my system misusing",
    "what is misusing my computer",
    "why is my system pausing",
    "what is pausing my computer",
)
ANOTHER_ACT = (
    "someone is abusing my computer",
    "is pausing my computer's updates safe",
    "pausing a download on my pc",
    "my system keeps pausing the video",
)
NO_MACHINE = (
    "stop abusing me",
    "who is misusing my password",
    "pausing the music",
)
THE_LETTERS_ALONE = (
    "why is my system amusing",
    "what is accusing my computer",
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


@pytest.mark.parametrize("text", THE_MACHINES)
def test_what_abuses_misuses_or_pauses_the_machine_is_claimed(text, claims):
    assert claims(text) is True


@pytest.mark.parametrize("text", ANOTHER_ACT + NO_MACHINE + THE_LETTERS_ALONE)
def test_another_act_no_machine_and_the_letters_are_not(text, claims):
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
        yield made
    finally:
        made.close()


@pytest.mark.parametrize("text", THE_MACHINES)
def test_the_map_answers_them_from_its_data(walked, text):
    row, _ms = walked.whole(text)
    assert row["source"] == "system_map", row["source"]
    walked._fresh("")
    assert walked.router.route(text, decide_only=True).text != PLAIN
