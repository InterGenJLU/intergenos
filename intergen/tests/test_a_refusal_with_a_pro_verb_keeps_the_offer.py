"""A refusal followed by a pro-verb keeps the offer and asks once.

Over a staged install, "no, go ahead" was read as a decline with a tail: the
offer was cleared and recorded as declined, and the tail "go ahead" reached
the pro-verb entry, which resolved the earlier ask and installed the package
the same turn had just recorded as refused.

These tests hold, on both floors: a refusal whose tail is only a pro-verb
runs nothing, keeps the offer staged and asks the person once, yes or no; a
bare yes after that runs it; a bare no and a no with another ask still
clear the offer and run nothing.
"""
from __future__ import annotations

import pytest

from intergen.tests.test_a_follow_up_that_asks_for_an_action_acts_on_it import (
    _router, capture)
from intergen.tests.test_a_reply_naming_another_object_does_not_accept_the_action_offer import (
    offer_install_steam)


@pytest.fixture(params=["locked_floor", "native"])
def router(request):
    return _router(locked=request.param == "locked_floor")


REFUSAL_AND_PRO_VERB = ["no, go ahead", "no, do it", "no, just do it",
                        "no, run it", "no, install it"]


@pytest.mark.parametrize("reply", REFUSAL_AND_PRO_VERB)
def test_a_refusal_with_a_pro_verb_runs_nothing_and_asks(router, reply):
    calls = capture(router)
    offer_install_steam(router)
    result = router.route(reply, decide_only=True)
    assert calls == [], (reply, calls, result.text)
    assert router._conv.pending_action_offer is not None, (reply, result.text)
    assert "yes or no" in result.text.lower(), (reply, result.text)


@pytest.mark.parametrize("reply", REFUSAL_AND_PRO_VERB)
def test_a_yes_after_the_question_runs_the_offer(router, reply):
    calls = capture(router)
    staged = offer_install_steam(router)
    router.route(reply, decide_only=True)
    calls.clear()
    result = router.route("yes", decide_only=True)
    assert calls == [staged], (reply, calls, result.text)


@pytest.mark.parametrize("reply", ["no", "no, what time is it"])
def test_a_no_still_clears_the_offer_and_runs_nothing_staged(router, reply):
    calls = capture(router)
    staged = offer_install_steam(router)
    result = router.route(reply, decide_only=True)
    assert staged not in calls, (reply, calls, result.text)
    assert router._conv.pending_action_offer is None, (reply, result.text)
