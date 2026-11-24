"""A question the assistant asked is answered only by the very next turn.

"can you install that for me please?" with nothing it could refer to asks
which package. The question stayed pending when the next turn was answered
by an entry above its own (an empty input, or a bare no or yes that a
staged action offer took), so a bare name a turn LATER was acted on as its
answer: "htop" installed that package.

These tests hold, on both floors: a turn between the question and a bare
name spends the question, whatever answers that turn, and the bare name then
acts on nothing; a bare name on the very next turn still answers it.
"""
from __future__ import annotations

import pytest

from intergen.tests.test_a_follow_up_that_asks_for_an_action_acts_on_it import (
    _router, capture, said)
from intergen.tests.test_a_pro_verb_naming_another_object_does_not_re_enter_the_previous_ask import (
    route_to_its_end)
from intergen.tests.test_a_reply_naming_another_object_does_not_accept_the_action_offer import (
    DF, offer_df)


@pytest.fixture(params=["locked_floor", "native"])
def router(request):
    return _router(locked=request.param == "locked_floor")


INSTALL = "can you install that for me please?"
OPEN = "can you open that for me please?"
ASKS = {"install": (INSTALL, "htop"), "open": (OPEN, "firefox")}


def asked(router, ask):
    """The ask with nothing to refer to, and the one question it raises."""
    said(router, "hello", "Hi — what can I do for you?")
    question = router.route(ask, decide_only=True)
    assert router._conv.pending_referent_gap is not None, question.text
    said(router, ask, question.text)
    return question


@pytest.mark.parametrize("kind", sorted(ASKS))
def test_a_bare_name_after_an_empty_turn_acts_on_nothing(router, kind):
    calls = capture(router)
    ask, name = ASKS[kind]
    asked(router, ask)
    router.route("", decide_only=True)
    text = route_to_its_end(router, name)
    assert calls == [], (kind, calls, text)


@pytest.mark.parametrize("between", ["no", "yes"])
def test_a_bare_name_after_a_reply_the_offer_took_acts_on_nothing(router, between):
    calls = capture(router)
    offer_df(router)
    # The offer stays armed beside the question: a yes with another ask
    # keeps it and routes the ask, which raises the question.
    question = router.route("yes, " + INSTALL.rstrip("?"), decide_only=True)
    assert router._conv.pending_referent_gap is not None, question.text
    assert router._conv.pending_action_offer is not None, question.text
    router.route(between, decide_only=True)
    calls.clear()
    text = route_to_its_end(router, "htop")
    assert calls == [], (between, calls, text)


@pytest.mark.parametrize("kind", sorted(ASKS))
def test_a_bare_name_on_the_next_turn_still_answers_the_question(router, kind):
    calls = capture(router)
    ask, name = ASKS[kind]
    asked(router, ask)
    result = router.route(name, decide_only=True)
    assert len(calls) == 1 and name in str(calls[0][1]), (kind, calls, result.text)
    assert calls[0] != DF
