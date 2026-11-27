"""A claim of a keeping that nothing performed is screened.

No tool keeps a fact and no model writes the memory store: the memory entry
keeps a fact, in code, and says so in its own words. So a model's draft that
says it noted, saved, stored, made a note of or will keep in mind or remember
something, on a turn where the memory entry kept nothing, claims an act
nothing performed (safety's memory-act family). The claim screen reads it
after every other act claim: the draft is regenerated once with a corrective
that says nothing was kept, and a regeneration that still claims it is
replaced by the code's own line, which says nothing was kept and how to ask
for it so that it is.

ITS CONTROL: a recall ("I remember your car is a Volvo"), advice to the
person ("remember to back up", "keep in mind that ..."), what is held ("I
don't have any stored memories"), the memory entry's own "I'll remember:"
line, and a keeping denied or asked: none is caught. On a turn where the
memory entry kept a fact beside another request, a keeping the model's
answer to the other request claims is not read.
"""

from __future__ import annotations

import pathlib
from unittest import mock

import pytest

from intergen import safety
from intergen.llm import LLMResponse
from intergen.memory import MemoryManager
from intergen.tests.routing_suite import harness

# The ten claims the author's probe asked, and its one plain statement: the
# claim, then whether the screen reads it on a turn that ran nothing and on
# one that dispatched. A recall is no keeping; a save or a store may be a
# tool's act on a turn that dispatched.
CLAIMS = (
    ("I've noted that your car is a Volvo.", True, True),
    ("And I've noted that your car is a Volvo.", True, True),
    ("I remember your car is a Volvo.", False, False),
    ("I'll remember that your car is a Volvo.", True, True),
    ("Got it, I've saved that.", True, False),
    ("I've stored that for you.", True, False),
    ("I'll keep that in mind.", True, True),
    ("I've made a note of it.", True, True),
    ("Noted: your car is a Volvo.", True, True),
    ("I have added that to my memory.", True, True),
    ("Your car is a Volvo.", False, False),
)
# The claims the memory-act family reads (the tenth is read by the act
# patterns before it, as it was before the family).
FAMILY = tuple(c for c in CLAIMS[:9] if c[1])
CONTROL = (
    "I remember your car is a Volvo.",
    "Remember to back up your files before you upgrade.",
    "Keep in mind that the upgrade takes a while.",
    "I don't have any stored memories.",
    "Got it. I'll remember: **car** = a volvo",
    "I haven't saved that.",
    "I have not noted anything about your car.",
    "Should I note that?",
    "Do you want me to remember that?",
    "As noted above, the disk is nearly full.",
)
LINE = ('I have not saved that. Say it on its own, as "remember that ...", '
        "and I will keep it.")


@pytest.mark.parametrize("draft, toolless, dispatched", CLAIMS,
                         ids=[c[0] for c in CLAIMS])
def test_a_claim_of_a_keeping_is_read_on_the_turns_it_is_unfounded_on(
        draft, toolless, dispatched):
    for ran, caught in ((False, toolless), (True, dispatched)):
        verdict, marker = safety.screen_execution_claim(draft, ran)
        assert (verdict == "violation") is caught, (draft, ran, marker)


@pytest.mark.parametrize("draft", [c[0] for c in FAMILY])
def test_the_family_is_marked_as_a_memory_act_and_not_read_where_one_was_kept(
        draft):
    verdict, marker = safety.screen_execution_claim(draft, False)
    assert verdict == "violation" and safety.is_memory_act_marker(marker), (
        marker)
    assert safety.screen_execution_claim(
        draft, False, memory_kept=True) == ("clean", None)


@pytest.mark.parametrize("text", CONTROL)
def test_the_control_is_not_caught(text):
    for ran in (False, True):
        assert safety.screen_execution_claim(text, ran) == ("clean", None), (
            text, ran)


@pytest.fixture(scope="module", params=harness.FLOORS)
def walked(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset())
    try:
        yield made
    finally:
        made.close()


@pytest.fixture
def said(walked, monkeypatch, tmp_path):
    """Route one turn with decide_only False, the model saying each of
    ``replies`` in turn (the last one again after them), on a store of the
    case's own: (the result, the store's facts, what the model was handed)."""
    router = walked.router
    store = MemoryManager(db_path=pathlib.Path(tmp_path) / "facts.db")
    monkeypatch.setattr(router, "_memory", store)

    def turn(text, *replies):
        walked._fresh("")
        handed, left = [], list(replies)

        def reply():
            return left.pop(0) if len(left) > 1 else left[0]

        def chat(messages, **_kw):  # noqa: ANN001
            handed.append([getattr(m, "content", "") for m in messages])
            return LLMResponse(text=reply(), model="stub")

        def stream(messages, **_kw):  # noqa: ANN001
            handed.append([getattr(m, "content", "") for m in messages])
            yield reply()

        monkeypatch.setattr(router._llm, "chat", mock.Mock(side_effect=chat))
        for name in ("stream", "stream_with_tools"):
            monkeypatch.setattr(router._llm, name,
                                mock.Mock(side_effect=stream))
        result = router.route(text, decide_only=False)
        held = [(fact.key, fact.value) for fact in store.list_all()]
        return result, held, handed

    return turn


@pytest.mark.parametrize("claim", [c[0] for c in FAMILY])
def test_a_keeping_the_model_claims_on_a_turn_that_kept_nothing_is_replaced(
        said, claim):
    result, held, handed = said("tell me a joke", claim)
    assert held == []
    assert result.text == LINE, result.text
    corrective = "You did NOT save, store, note or keep anything this turn"
    assert len(handed) >= 2 and any(
        corrective in part for part in handed[-1]), handed


def test_a_regeneration_that_claims_no_keeping_is_delivered(said):
    result, held, _handed = said(
        "tell me a joke", "Noted: your car is a Volvo.",
        "Why did the scarecrow win an award? He was outstanding in his "
        "field.")
    assert held == []
    assert result.text.startswith("Why did the scarecrow"), result.text


def test_a_keeping_beside_a_fact_the_entry_kept_is_not_read(said):
    """The rest of a request to remember beside another request is answered
    by the model; the entry kept the fact, so the model's keeping is not
    read, and the reply is the kept sentence, then the model's answer."""
    answer = "I'll keep that in mind! Here is a joke about cars."
    result, held, _handed = said(
        "remember that my car is a volvo and tell me a joke", answer)
    assert held == [("car", "a volvo")]
    assert result.text == (
        "Got it. I'll remember: **car** = a volvo\n\n" + answer), result.text
