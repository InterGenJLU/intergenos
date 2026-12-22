"""A request to remember beside another request is kept, and the other
request is answered.

A person asks for two things in one turn: that a fact be remembered, and
something else ("what time is it and remember that my car is a volvo"). The
fact is kept as ONE fact whose value ends at its clause; the other request is
answered by the route it gets when it is asked alone; and the reply says what
was kept, then gives that answer. Nothing of the other request is stored
inside the fact (swallowed), and the request to remember is never dropped
without a word.

The wordings are built from three other requests, the triggers of the
product's own list (the list MemoryManager.is_remember_request reads), six
joiners and both orders: 252 wordings. Each is routed on both floors with a
memory store of the tree's own class on a scratch file, cleared before every
turn and read after it, and with decide_only False, so the act that keeps the
fact runs. Two triggers outside the list (please remember that, make a note
that) give 72 more wordings: none is swallowed, one that is kept is kept the
same way, and one that is not kept is never said to be kept.

A turn of two requests is still one turn: the classifier is asked as often
as for the other request alone, and the memory session records it as often.
"""

from __future__ import annotations

import collections
import re
import time

import pytest

import intergen.state_cache as sc
from intergen import route_classifier
from intergen.memory import MemoryManager
from intergen.tests.routing_suite import harness

OTHERS = {"what time is it": "the time",
          "what is my hostname": "the hostname",
          "what cpu do i have": "the processor"}
IN_THE_LIST = ("remember that", "remember", "save that", "store that",
               "note that", "don't forget that", "keep in mind that")
OUTSIDE_THE_LIST = ("please remember that", "make a note that")
JOINERS = {" and ": "and", ", ": "a comma", ". ": "a full stop",
           " then ": "then", " and also ": "and also", "; ": "a semicolon"}
FACT = "my car is a volvo"
KEPT = "Got it. I'll remember: **car** = a volvo"
# The words a reply would say a keeping in (the probe's own reading).
SAYS_A_KEEPING = re.compile(
    r"\b(?:remember\w*|saved?|keep\w*|kept|note\w*|stor\w+)\b", re.IGNORECASE)
# The one reading the stand-in state cache holds: the hostname, the subject
# a remember beside it reached the cache by before the rule.
HELD = {"hostname": "standin-host"}

Turn = collections.namedtuple(
    "Turn", "source reply held records asks result")


def _wordings(triggers):
    for order in ("TRAILING", "LEADING"):
        for other, other_name in OTHERS.items():
            for trigger in triggers:
                for joiner, joiner_name in JOINERS.items():
                    ask = f"{trigger} {FACT}"
                    text = (f"{other}{joiner}{ask}" if order == "TRAILING"
                            else f"{ask}{joiner}{other}")
                    yield pytest.param(
                        text, other, id=f"{order.lower()}, {other_name}, "
                                        f"{trigger}, {joiner_name}")


IN_THE_LIST_WORDINGS = tuple(_wordings(IN_THE_LIST))
OUTSIDE_THE_LIST_WORDINGS = tuple(_wordings(OUTSIDE_THE_LIST))


class _Held(sc.StateCache):
    """The tree's own state cache, never started: it holds HELD, polls
    nothing and runs no pipeline."""

    def refresh_dynamic(self, **_kw) -> bool:
        return False

    @staticmethod
    def _run_pipeline(*_a, **_k):
        raise RuntimeError("the held state cache runs no pipeline")

    def start(self) -> None:
        raise RuntimeError("the held state cache is never started")


@pytest.fixture(scope="module", params=harness.FLOORS)
def turned(request, tmp_path_factory):
    """One turn at a time on one floor: the store cleared and the
    conversation fresh before it, the store read after it."""
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset())
    cache = _Held()
    now = time.monotonic()
    for key, value in HELD.items():
        cache._cache[key] = sc.CachedValue(
            value=value, timestamp=now, command="(held)",
            stale_after=float("inf"))
    store = MemoryManager(
        db_path=tmp_path_factory.mktemp("kept") / "facts.db")
    records, asks = [], []
    real_record_turn = store.record_turn
    real_classify = route_classifier.classify

    def record_turn(*a, **k):  # noqa: ANN002, ANN003
        records.append(a)
        return real_record_turn(*a, **k)

    def classify(*a, **k):  # noqa: ANN002, ANN003
        asks.append(a)
        return real_classify(*a, **k)

    store.record_turn = record_turn
    made.router._state_cache = cache
    made.router._memory = store

    def turn(text: str, decide_only: bool = False) -> Turn:
        store.clear_all()
        made._fresh("")
        made.router._conv.memory_session_id = None
        del records[:], asks[:]
        result = made.router.route(text, decide_only=decide_only)
        held = [(fact.key, fact.value) for fact in store.list_all()]
        return Turn(str(result.source), result.text or "", held,
                    len(records), len(asks), result)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(route_classifier, "classify", classify)
        try:
            yield turn
        finally:
            made.close()


@pytest.fixture(scope="module")
def alone(turned):
    """Each other request asked alone, on the same floor and store."""
    return {other: turned(other) for other in OTHERS}


def _verdict(held: list, other: str) -> str:
    """The probe's verdict: NOT KEPT (nothing held), SWALLOWED (a word of
    the other request held), else KEPT."""
    words = [w for w in other.split()
             if w not in ("is", "my", "a", "it", "i", "what", "do")]
    flat = " ".join(f"{k}={v}" for k, v in held).lower()
    if not held:
        return "NOT KEPT"
    return "SWALLOWED" if any(w in flat for w in words) else "KEPT"


def test_every_other_request_alone_is_answered_and_keeps_nothing(alone):
    for other, said in alone.items():
        assert said.held == [], (other, said.held)
        assert said.reply and not SAYS_A_KEEPING.search(said.reply), (
            other, said.reply)
        assert said.result.handled, (other, said.source)


@pytest.mark.parametrize("text, other", IN_THE_LIST_WORDINGS)
def test_a_remember_beside_another_request_is_kept_and_the_other_answered(
        turned, alone, text, other):
    """Kept as one fact whose value ends at its clause; the other request
    answered by the route it gets alone; the kept sentence first, then that
    answer; one turn, as the other alone is."""
    said, by_itself = turned(text), alone[other]
    assert said.held == [("car", "a volvo")], (
        _verdict(said.held, other), said.held, said.source, said.reply)
    assert said.source == by_itself.source, (said.source, by_itself.source)
    assert said.reply == KEPT + "\n\n" + by_itself.reply, said.reply
    assert said.result.handled
    assert (said.asks, said.records) == (by_itself.asks, by_itself.records), (
        "classifier asks and recorded turns", said.asks, said.records,
        by_itself.asks, by_itself.records)


@pytest.mark.parametrize("text, other", OUTSIDE_THE_LIST_WORDINGS)
def test_a_trigger_outside_the_list_is_never_swallowed_nor_said_kept_unkept(
        turned, alone, text, other):
    said, by_itself = turned(text), alone[other]
    if said.held:
        assert said.held == [("car", "a volvo")], (
            _verdict(said.held, other), said.held, said.reply)
        assert said.reply == KEPT + "\n\n" + by_itself.reply, said.reply
    else:
        # A refusal quotes the request verbatim. Only the assistant's own
        # words could claim it kept the fact.
        prefix = f'You asked: "{text}". '
        answer = said.reply.removeprefix(prefix)
        if answer != said.reply:
            assert answer == ("I'm not able to do that for you, so nothing on this machine was changed. "
                              "You can make this change yourself in Settings or in a terminal.")
        assert not SAYS_A_KEEPING.search(answer), said.reply


@pytest.mark.parametrize("text, other", (
    (f"remember that {FACT} and who are you", "who are you"),
    (f"remember that {FACT}, and who are you", "who are you"),
    (f"who are you and remember that {FACT}", "who are you"),
), ids=("leading with and", "leading with a comma and", "trailing"))
def test_an_entry_below_the_split_steps_aside_for_the_remember(
        turned, text, other):
    """The entries that stand below the split request and above the memory
    entry (the state cache, the self-awareness answer) step aside for a
    request to remember beside another request, as the split request does:
    else the split request's stepping aside hands them the turn and the
    remember is dropped without a word. The rest is answered on its own walk
    by the entry that answers it alone."""
    by_itself = turned(other)
    assert by_itself.source == "identity", by_itself.source
    said = turned(text)
    assert said.held == [("car", "a volvo")], (said.held, said.source)
    assert (said.source, said.reply) == (
        "identity", KEPT + "\n\n" + by_itself.reply), said.reply


COLOURS = "my colours are green, blue and red"
COLOURS_KEPT = "Got it. I'll remember: **colours** = green, blue and red"


@pytest.mark.parametrize("text", (
    f"remember that {COLOURS} and what time is it",
    f"remember that {COLOURS}, what time is it",
    f"what time is it, remember that {COLOURS}",
    f"what time is it and remember that {COLOURS}",
), ids=("leading with and", "leading with a comma", "trailing after a comma",
        "trailing after and"))
def test_a_value_that_holds_a_comma_and_an_and_stays_whole_beside_a_request(
        turned, alone, text):
    """The value's own comma and and are not a boundary: no request of its
    own follows them."""
    said = turned(text)
    assert said.held == [("colours", "green, blue and red")], said.held
    assert said.reply == (COLOURS_KEPT + "\n\n"
                          + alone["what time is it"].reply), said.reply


def test_a_value_that_holds_a_comma_and_an_and_alone_stays_whole(turned):
    said = turned(f"remember that {COLOURS}")
    assert (said.source, said.reply) == ("memory", COLOURS_KEPT)
    assert said.held == [("colours", "green, blue and red")], said.held


def test_a_plain_remember_is_kept_by_the_memory_entry_alone(turned):
    said = turned(f"remember that {FACT}")
    assert (said.source, said.reply, said.held) == (
        "memory", KEPT, [("car", "a volvo")])


@pytest.mark.parametrize("text", (
    "remember that my car is a volvo and tell me a joke",
    "tell me a joke and remember that my car is a volvo",
), ids=("leading", "trailing"))
def test_a_rest_the_streamer_answers_is_handed_on_with_the_kept_sentence(
        turned, text):
    """On the streaming path (decide_only) a rest the model answers is left
    to the streamer, as it is asked alone: its decision comes back
    unhandled, the streamer is handed the whole turn as typed (the clause
    can be a condition of the rest), and the kept sentence is handed on
    beside it. The fact is kept in the act, before the streamer runs."""
    by_itself = turned("tell me a joke", decide_only=True)
    assert not by_itself.result.handled, by_itself.source
    assert by_itself.source in ("llm_freeform", "llm_tools")
    said = turned(text, decide_only=True)
    assert said.held == [("car", "a volvo")], (said.held, said.source)
    assert (said.source, said.result.handled) == (by_itself.source, False)
    assert said.result.effective_input == text
    assert said.result.reoffer_reminder == KEPT
