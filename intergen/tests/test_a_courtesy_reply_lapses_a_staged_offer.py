"""A reply that is only a courtesy lapses a staged action offer.

A how-to that ends in an offer, then "thanks", ran the offered command: the
offer's reader handed the whole reply to the reader built for the words
AFTER a yes, whose vocabulary holds courtesy and filler words, so "thanks",
"check it" and "look" were each read as the person's acceptance.

These tests hold, on both floors: a reply with no acceptance word never runs
the staged action and lets the offer lapse, and the turn is answered; a yes
or an acceptance in the person's own words beside a courtesy still runs it.
"""
from __future__ import annotations

import pytest

from intergen.tests.test_a_follow_up_that_asks_for_an_action_acts_on_it import (
    _router, capture)
from intergen.tests.test_a_reply_naming_another_object_does_not_accept_the_action_offer import (
    offer_df, offer_install_steam)


@pytest.fixture(params=["locked_floor", "native"])
def router(request):
    return _router(locked=request.param == "locked_floor")


OFFERS = {"install": offer_install_steam, "command": offer_df}
NO_ACCEPTANCE_WORD = ["thanks", "thank you", "thanks!", "check it", "look",
                      "verify it"]


@pytest.mark.parametrize("kind", sorted(OFFERS))
@pytest.mark.parametrize("reply", NO_ACCEPTANCE_WORD)
def test_a_reply_with_no_acceptance_word_lapses_the_offer(router, kind, reply):
    calls = capture(router)
    staged = OFFERS[kind](router)
    result = router.route(reply, decide_only=True)
    assert staged not in calls, (kind, reply, calls, result.text)
    assert router._conv.pending_action_offer is None, (kind, reply)


@pytest.mark.parametrize("kind", sorted(OFFERS))
@pytest.mark.parametrize("reply", ["yes, thanks", "go ahead, thanks",
                                   "do it please", "please run it"])
def test_an_acceptance_beside_a_courtesy_still_runs_it(router, kind, reply):
    calls = capture(router)
    staged = OFFERS[kind](router)
    result = router.route(reply, decide_only=True)
    assert calls == [staged], (kind, reply, calls, result.text)
