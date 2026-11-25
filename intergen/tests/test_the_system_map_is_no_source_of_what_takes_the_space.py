"""The system map is no source of the disk-space class.

The system map (state_cache.get_system_map_data) holds failed units, recent
errors, services, top processes, memory and load, and no reading of the
disk. A question about what takes the disk's space that the map's own
predicate claims was handed to the model with that data as its only source,
and the model gave the memory figure as the disk's free space.

The contract's row of the class does not allow the system map as a source or
as a stage. On a turn the table dispatches, the walk passes the map over and
the class's own route answers: the bounded disk-usage probe's reading,
rendered by code, or the floor's one question.

The texts here are requests the map's predicate claims, each of the
disk-space class at a margin the table dispatches, on both floors, with a
state cache on the router that holds the map's blocks and a reading of the
disk the map does not carry.
"""

from __future__ import annotations

import time

import pytest

from intergen import route_classifier as rc
from intergen import route_dispatch as rd
from intergen import state_cache as sc
from intergen.tests.routing_suite import harness

CLAIMED = (
    "just tell me what's using my disk space at the momnt",
    "from this machine, what's eating up the most disk space",
    "what's eating up all the space and is it my downloads?",
    "from this machine, what's using space on the root partition",
    "FROM THIS MACHINE, WHAT'S USING SPACE ON THE ROOT PARTITION",
    "from this machine, what is eating the space on my drive?",
    "From this machine, what is eating the space on my drive?",
    "what's eating up space in my home folder and is it my downloads",
    "WHAT'S EATING UP SPACE IN MY HOME FOLDER AND IS IT MY DOWNLOADS",
    "from this machine, what is consuming space in /home",
    "what is eating the space and is it my downloads",
    "What is eating the space and is it my downloads",
    "from this machine, what's eating up space on the root partition",
    "from this machine, what is eating my disk space?",
    "what is eating space in /var and is it my downloads",
    "offline please, what's using my disk space",
)
OF_THE_MAP = "what is hogging the cpu on this machine"
HELD = {
    "load_average": "0.42 0.36 0.31 2/1234 56789",
    "memory_usage": ("               total        used        free      shared"
                     "  buff/cache   available\n"
                     "Mem:            31Gi       8.0Gi       1.0Gi       0.5Gi"
                     "        22Gi        22Gi"),
    "top_processes": " 3.1  1.2 standin-a\n 1.0  0.4 standin-b",
    "recent_errors": "stand-in: a recorded error line",
    "service_list": "dbus.service loaded active running D-Bus System Message Bus",
    "disk_usage": ("Filesystem      Size  Used Avail Use% Mounted on\n"
                   "/dev/standin    916G  100G  816G  11% /"),
}


def _the_maps_cache():
    """The tree's own state cache, never started, holding HELD: it polls
    nothing and runs no pipeline."""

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
    for key, value in HELD.items():
        cache._cache[key] = sc.CachedValue(
            value=value, timestamp=now, command="(held)",
            stale_after=float("inf"))
    return cache


@pytest.fixture(scope="module", params=harness.FLOORS)
def walked(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset())
    try:
        yield made, request.param
    finally:
        made.close()


@pytest.fixture
def mapped(walked, monkeypatch):
    """The router with the held state cache, the floor's name, and the stage
    of every claim whose act the walk runs, in order."""
    made, floor = walked
    walker = made.router
    walker.reset_conversation_state()
    monkeypatch.setattr(walker, "_state_cache", _the_maps_cache())
    acted, real = [], walker._act

    def act(turn, claim):  # noqa: ANN001
        acted.append(claim.stage or claim.act[0])
        return real(turn, claim)

    monkeypatch.setattr(walker, "_act", act)
    return walker, floor, acted


def test_the_row_of_the_disk_space_class_does_not_allow_the_system_map():
    row = rd.TABLE[2]
    assert row.number == 3 and row.mark is None
    assert "system_map" in row.sources.forbidden
    assert "system_map" in row.stages.forbidden
    assert "system_map" not in row.sources.allowed | row.stages.allowed
    assert "system_map" not in {step.stage for step in row.precedence}


def test_the_map_carries_no_reading_of_the_disk_that_the_cache_holds():
    """What the row rests on. The cache holds a reading of the disk, and the
    map's data for each of these questions does not carry it: a map that
    comes to carry one is a reason to read the row again."""
    cache = _the_maps_cache()
    assert "Filesystem" in cache.get("disk_usage")
    for text in CLAIMED:
        data = cache.get_system_map_data(text)
        assert data, text
        assert "Filesystem" not in data and "/dev/standin" not in data, text


@pytest.mark.parametrize("text", CLAIMED)
def test_a_turn_of_the_class_that_the_map_claims_is_answered_by_the_class(
        mapped, text):
    walker, floor, acted = mapped
    named = rc.classify([], text)
    assert named.names == 3 and named.margin >= rd.LEAST_MARGIN, named
    assert walker._is_system_map_query(text)
    result = walker.route(text, decide_only=True)
    assert "system_map" not in acted, acted
    assert result.source != "system_map"
    if floor == "locked":
        assert "class_floor" in acted, acted
        assert result.source in ("direct_answer", "class_question")


def test_a_question_of_the_maps_own_data_stays_the_maps(mapped):
    walker, _floor, acted = mapped
    assert walker._is_system_map_query(OF_THE_MAP)
    result = walker.route(OF_THE_MAP, decide_only=True)
    assert "system_map" in acted, acted
    assert result.source == "system_map"
