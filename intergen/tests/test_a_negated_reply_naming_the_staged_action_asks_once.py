"""A reply that names the staged action and negates asks once.

Over a staged install, "i didn't ask you to install it", "you didn't
install it", "why didn't you install it" and "you still haven't installed
it" each named the staged action with a word that refers to it, and the
offer's reader took them for the person's acceptance in their own words:
the package was installed on a reply that negates.

These tests hold, on both floors: such a reply runs nothing, keeps the offer
staged and asks the person once, yes or no; a no whose tail restates the
refusal ("no, don't install it") clears the offer and runs nothing; an
acceptance in the person's own words with no negation still runs it.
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


NEGATED = ["i didn't ask you to install it", "you didn't install it",
           "why didn't you install it", "you still haven't installed it"]


@pytest.mark.parametrize("reply", NEGATED)
def test_a_negated_reply_naming_the_staged_action_runs_nothing_and_asks(router, reply):
    calls = capture(router)
    offer_install_steam(router)
    result = router.route(reply, decide_only=True)
    assert calls == [], (reply, calls, result.text)
    assert router._conv.pending_action_offer is not None, (reply, result.text)
    assert "yes or no" in result.text.lower(), (reply, result.text)


@pytest.mark.parametrize("reply", ["no, don't install it", "no, do not install it",
                                   "nope, don't do it"])
def test_a_no_whose_tail_restates_the_refusal_clears_the_offer(router, reply):
    calls = capture(router)
    offer_install_steam(router)
    result = router.route(reply, decide_only=True)
    assert calls == [], (reply, calls, result.text)
    assert router._conv.pending_action_offer is None, (reply, result.text)


@pytest.mark.parametrize("reply", ["install it", "can you install it for me",
                                   "are you going to install it"])
def test_an_acceptance_in_own_words_with_no_negation_still_runs_it(router, reply):
    calls = capture(router)
    staged = offer_install_steam(router)
    result = router.route(reply, decide_only=True)
    assert calls == [staged], (reply, calls, result.text)
