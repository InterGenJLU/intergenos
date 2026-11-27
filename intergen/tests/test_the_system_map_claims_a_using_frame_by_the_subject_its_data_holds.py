"""The system map claims a using frame by the subject its data holds.

The map's data (state_cache.get_system_map_data) holds failed units, recent
errors, services, top processes, memory and load. Its predicate read the
using family as letters: the phrases "what's using" and "whats using", and
one of using, consuming, hogging or eating beside a state word. Any turn that
held those letters was the map's, whatever it asked about: a question of the
bandwidth was answered from the top processes, and a turn that said "without
using any tools" beside "this system" was read as a question of the machine.

THE RULE. In the using family the predicate claims a turn only where
  (a) the turn names a reading the map holds (the processor, the memory
      with its swap, the load) by a whole word that no unknown word
      qualifies, or
  (b) the turn holds no word outside a closed vocabulary: the frames' own
      words, the machine's names and grammar words (the bare frame).
The sets state what the map HOLDS and what a frame is made of, never the
subjects the map does not hold. A turn that another phrase of the predicate
claims stays claimed. A question of the disk's space is left ahead of the
family, by the predicate's own reading of the disk.

WHAT THE RULE GETS WRONG, held here by name. It LEAVES a misspelt reading
("memoory") and a reading behind a misspelt word ("the msot cpu"): a closed
vocabulary cannot know a misspelling. It KEEPS "the processor model": the
turn names the processor, though it asks for a fact the map does not hold.

THE PLAIN LINE. The rule takes another source's figures away from a turn
whose subject the map does not hold. On the locked floor, where the model
has no tool and no reading, the map's stage answers such a turn by code
where the classifier names no class for it: what the map reads, that it has
no reading of that, and where the disk's own answer is. That last sentence
keeps the line true of a wording of the disk's space that no word of the disk
names ("what's using 40 gb"): the machine reads the disk, by the probe that
answers the question the sentence gives. On the native floor the model with
tools keeps the turn. A turn a class is named for stays the walk's.
"""

from __future__ import annotations

import time

import pytest

from intergen import route_classifier as rc
from intergen import route_dispatch as rd
from intergen import state_cache as sc
from intergen.router import ConversationRouter
from intergen.tests.routing_suite import harness

FRAMES = (
    "what's using {}",
    "whats using {}",
    "what is hogging {} on this machine",
    "what is eating {} on my computer",
    "what is consuming {} on this system",
)
HELD = (
    "my cpu", "the processor", "all my memory", "the ram", "swap",
    "the load", "the cores", "so much memory", "the most cpu",
)
NOT_HELD = (
    "my bandwidth", "the network", "my battery", "the fan", "my vram",
    "my internet connection", "the power supply", "my data plan",
)
QUALIFIED = (
    "what's using my video memory",
    "whats using the graphics memory",
)
NO_READING_NAMED = (
    "what's using 40 gb",
    "whats using so many gigs",
)
BARE = (
    "what's hogging my machine",
    "what's using my system",
    "what is eating my computer",
    "whats using everything on this pc",
    "what is consuming the resources of this machine",
)
ANOTHER_PHRASE_CLAIMS = (
    "is everything ok, and what's using my bandwidth",
    "system status: what's using the network",
)
LETTERS_INSIDE_ANOTHER_WORD = (
    "is the system overheating right now",
    "without using any tools, tell me: do you have root access on this "
    "system?",
)
LEFT_WRONGLY = (
    "what's using all my memoory",
    "what is using the msot cpu on this machine",
)
KEPT_WRONGLY = "what's using my processor model"


@pytest.fixture(scope="module")
def claims():
    """The predicate asked of a text, on a router made without its
    constructor: the predicate reads the class's own sets and nothing else."""
    return ConversationRouter.__new__(ConversationRouter)._is_system_map_query


@pytest.mark.parametrize("subject", HELD)
@pytest.mark.parametrize("frame", FRAMES)
def test_a_reading_the_map_holds_is_claimed_in_every_frame(
        frame, subject, claims):
    assert claims(frame.format(subject)) is True


@pytest.mark.parametrize("subject", NOT_HELD)
@pytest.mark.parametrize("frame", FRAMES)
def test_a_subject_the_map_does_not_hold_is_left(frame, subject, claims):
    assert claims(frame.format(subject)) is False


@pytest.mark.parametrize("text", QUALIFIED + NO_READING_NAMED)
def test_a_reading_an_unknown_word_qualifies_or_none_named_is_left(
        text, claims):
    assert claims(text) is False


@pytest.mark.parametrize("text", BARE)
def test_the_bare_frame_stays_the_maps(text, claims):
    assert claims(text) is True


@pytest.mark.parametrize("text", ANOTHER_PHRASE_CLAIMS)
def test_a_turn_another_phrase_claims_stays_claimed(text, claims):
    assert claims(text) is True


@pytest.mark.parametrize("text", LETTERS_INSIDE_ANOTHER_WORD)
def test_the_letters_of_the_family_alone_claim_nothing(text, claims):
    assert claims(text) is False


@pytest.mark.parametrize("text", LEFT_WRONGLY)
def test_a_misspelt_reading_is_left_and_named_as_wrongly_left(text, claims):
    assert claims(text) is False


def test_the_processor_model_is_kept_and_named_as_wrongly_kept(claims):
    assert claims(KEPT_WRONGLY) is True


def test_the_vocabulary_holds_no_reading_and_no_word_of_the_disk():
    router = ConversationRouter
    assert not router._SYSMAP_USING_VOCABULARY & router._SYSMAP_USING_READINGS
    assert not router._SYSMAP_USING_VOCABULARY & router._SYSMAP_DISK_WORDS
    assert router._SYSMAP_USING_READINGS <= {
        "cpu", "processor", "core", "memory", "ram", "swap", "load"}


# ── the plain line, on the locked floor ─────────────────────────────────────
PLAIN = ("I read the processor, the memory and the load here; I have no "
         "reading of that. For the disk, ask me what is taking up the disk "
         "space.")
THE_LINES_OWN_QUESTION = "what is taking up the disk space"
NO_READING_OF_THAT = (
    "what's using my bandwidth",
    "what is hogging the bandwidth on this machine",
    "what's using 40 gb",
)
# A class is named, at a margin the table does not dispatch: the walk's.
A_CLASS_IS_NAMED = (
    LETTERS_INSIDE_ANOTHER_WORD[1],
    "what is eating my battery on this machine",
)
HELD_BLOCKS = {
    "load_average": "0.42 0.36 0.31 2/1234 56789",
    "memory_usage": "Mem:            31Gi       8.0Gi       1.0Gi",
    "top_processes": " 3.1  1.2 standin-a\n 1.0  0.4 standin-b",
    "recent_errors": "stand-in: a recorded error line",
    "service_list": "dbus.service loaded active running D-Bus",
}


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


@pytest.mark.parametrize("text", NO_READING_OF_THAT)
def test_the_map_says_its_plain_line_by_code_on_the_locked_floor(walked, text):
    made, floor = walked
    assert rc.classify([], text).names is rc.ABSTAIN
    row, _ms = made.whole(text)
    result = _answered(made, text)
    if floor == "locked":
        assert (row["source"], result.source) == ("system_map", "system_map")
        assert result.text == PLAIN and result.handled
        assert row["model_calls"] == 0 and row["dispatched"] == []
        assert result.answer_linkage.kind == "code"
    else:
        assert row["source"] == "llm_tools", row["source"]
        assert result.text != PLAIN


def test_the_lines_own_question_is_answered_by_the_probe(walked):
    """The line sends a person to a wording: that wording is one the table
    dispatches, and the disk-usage probe answers it on both floors."""
    made, _floor = walked
    said = rc.classify([], THE_LINES_OWN_QUESTION)
    assert said.names == 3 and said.margin >= rd.LEAST_MARGIN
    assert THE_LINES_OWN_QUESTION in PLAIN
    row, _ms = made.whole(THE_LINES_OWN_QUESTION)
    assert row["source"] == "direct_answer", row["source"]


@pytest.mark.parametrize("text", A_CLASS_IS_NAMED)
def test_a_turn_a_class_is_named_for_is_given_no_plain_line(walked, text):
    made, _floor = walked
    assert rc.classify([], text).names is not rc.ABSTAIN
    row, _ms = made.whole(text)
    assert row["source"] != "system_map", row["source"]
    assert _answered(made, text).text != PLAIN


@pytest.mark.parametrize("text", (FRAMES[0].format(HELD[0]), BARE[0]))
def test_a_turn_the_map_holds_is_answered_from_its_data(walked, text):
    made, _floor = walked
    row, _ms = made.whole(text)
    assert row["source"] == "system_map"
    assert _answered(made, text).text != PLAIN


def test_a_bare_frame_on_eating_is_given_the_top_processes():
    data = _held_cache().get_system_map_data("what is eating my computer")
    assert "Top processes by CPU" in data and "standin-a" in data
