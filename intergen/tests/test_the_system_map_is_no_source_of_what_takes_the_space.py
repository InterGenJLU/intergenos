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

THE MAP'S OWN PREDICATE. The row passes the map over only on a turn the
table dispatches. A question of the class that is named under the least
margin, or named no class, is not dispatched, and the map's predicate claimed
it: the same wrong figure. The predicate itself now leaves a turn that names
the disk's space, by a word read as a whole word or by a path, and names none
of the readings the map holds. A turn that names both stays the map's: swap
space is the memory block's. The first tests keep the row proven where a
predicate claims: they switch the predicate's own readings of the turn off,
its reading of the disk's words and its reading of the subject in the using
family (the predicate claims a using frame only by a subject the map's data
holds).
"""

from __future__ import annotations

import time

import pytest

from intergen import route_classifier as rc
from intergen import route_dispatch as rd
from intergen import state_cache as sc
from intergen.tests.routing_suite import harness

# A text that opens with a clause carries no comma after it: the opening's reading keeps it as typed, so the state
# question's own answer does not take it (test_no_direct_answer_takes_a_text_this_file_walks_as_the_classs).
CLAIMED = (
    "just tell me what's using my disk space at the momnt",
    "from this machine what's eating up the most disk space",
    "what's eating up all the space and is it my downloads?",
    "from this machine what's using space on the root partition",
    "FROM THIS MACHINE WHAT'S USING SPACE ON THE ROOT PARTITION",
    "from this machine what is eating the space on my drive?",
    "From this machine what is eating the space on my drive?",
    "what's eating up space in my home folder and is it my downloads",
    "WHAT'S EATING UP SPACE IN MY HOME FOLDER AND IS IT MY DOWNLOADS",
    "from this machine what is consuming space in /home",
    "what is eating the space and is it my downloads",
    "What is eating the space and is it my downloads",
    "from this machine what's eating up space on the root partition",
    "from this machine what is eating my disk space?",
    "what is eating space in /var and is it my downloads",
    "offline please what's using my disk space",
)
OF_THE_MAP = "what is hogging the cpu on this machine"
# Requests of the class that the table does not dispatch: each is named class
# 3 under the least margin or named no class, and the map's predicate claimed
# each one.
NOT_DISPATCHED = (
    "FROM THIS MACHINE, WHAT'S EATING UP THE MOST SPACE",
    "frm this machine, what is eating so much space?",
    "from this machine, what is eating so much space?",
    "from this machine, what's eating up the most space",
    "from this machine, what's using space in /var?",
    "locally, what's using all my space",
    "no web search, what's using so much space",
    "no web search, what's using the space",
    "offline please, what's using the room on the disk",
    "offline please, what's using the room on the dissk",
    "what's consuming so much space and is it my downloads?",
    "what's eating up all my space and is it my downloads?",
    "without searching the web, what's using the room on the disk?",
)
# A word of the disk beside a reading the map holds: the map's own.
A_READING_OF_THE_MAP_BESIDE_A_DISK_WORD = (
    "what's using swap space",
    "what's using all the memory, is it full",
    "what is hogging the cpu, the disk is full",
)
# No word of the disk: the letters stand inside a longer word.
NO_WORD_OF_THE_DISK = (
    "what's using the spacebar",
    "whats using the driveway",
)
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


# THE TEXTS' PREMISE: the texts of CLAIMED that open with a clause are taken by no direct answer (the state
# question's own answer), on either floor. An entry above that comes to take one is named here, once.
@pytest.mark.parametrize("text", tuple(t for t in CLAIMED if t.lower().startswith(("from this machine ",
                                                                                  "offline please "))))
def test_no_direct_answer_takes_a_text_this_file_walks_as_the_classs(walked, text):
    made, floor = walked
    row, _ms = made.whole(text)
    assert "direct_answer" not in row["matched_stages"], (text, floor, row["winner_stage"])


@pytest.mark.parametrize("text", CLAIMED)
def test_a_turn_of_the_class_that_the_map_claims_is_answered_by_the_class(
        mapped, monkeypatch, text):
    walker, floor, acted = mapped
    named = rc.classify([], text)
    assert named.names == 3 and named.margin >= rd.LEAST_MARGIN, named
    # The row is proven where a predicate claims: the predicate's own
    # readings of the turn are switched off here, of the disk's words, of
    # the using family's own words for the turn as a whole (read whole,
    # "downloads" holds no "load"; its clauses stay unclaimed, as they were)
    # and of the subject in the using family.
    monkeypatch.setattr(walker, "_names_the_disk_and_no_reading_of_the_map",
                        lambda _lower: False, raising=False)
    monkeypatch.setattr(walker, "_holds_the_using_family",
                        lambda lower, whole=text.lower(): lower == whole,
                        raising=False)
    monkeypatch.setattr(walker, "_names_a_reading_the_map_holds",
                        lambda _lower: True, raising=False)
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


@pytest.mark.parametrize("text", NOT_DISPATCHED + CLAIMED + (
    "what's using /var", "what's using my disks"))
def test_the_maps_predicate_leaves_a_question_of_the_disks_space(mapped, text):
    walker, _floor, _acted = mapped
    assert not walker._is_system_map_query(text)


@pytest.mark.parametrize("text", NOT_DISPATCHED)
def test_a_turn_the_table_does_not_dispatch_is_not_answered_from_the_map(
        mapped, text):
    """Under the least margin the row passes nothing over: what keeps the
    map's data from such a turn is the map's own predicate."""
    walker, _floor, acted = mapped
    named = rc.classify([], text)
    assert named.names is rc.ABSTAIN or (
        named.names == 3 and named.margin < rd.LEAST_MARGIN), named
    result = walker.route(text, decide_only=True)
    assert "system_map" not in acted, acted
    assert result.source != "system_map"


@pytest.mark.parametrize("text", A_READING_OF_THE_MAP_BESIDE_A_DISK_WORD)
def test_a_turn_that_names_a_reading_of_the_map_stays_the_maps(mapped, text):
    walker, _floor, _acted = mapped
    assert walker._is_system_map_query(text)


@pytest.mark.parametrize("text", NO_WORD_OF_THE_DISK)
def test_the_letters_of_a_disk_word_in_a_longer_word_name_no_disk(
        mapped, text):
    """What the two texts hold is the reading of the disk itself: the
    letters of space and of drive inside a longer word are no word of the
    disk. They were held as the map's; the using family now claims by the
    subject the map's data holds, and neither text names one."""
    walker, _floor, _acted = mapped
    assert not walker._names_the_disk_and_no_reading_of_the_map(text.lower())
