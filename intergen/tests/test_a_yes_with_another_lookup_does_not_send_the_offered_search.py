"""A yes with another lookup never sends the offered search.

With a web-search offer standing for "what is the current price of bitcoin",
the person's "yes, search for flights to rome" sent "current price of
bitcoin" to the search service: a tail that asked for any lookup was read as
consent to the OFFERED one, so the question the person did not ask to send
left the machine and the one they asked was dropped.

These tests hold, on both floors: a yes whose lookup names another subject
never sends the offered question; a bare yes, a yes that restates the
acceptance and a yes that keeps the offered subject still send it.
"""
from __future__ import annotations

import pytest

from intergen.tests.test_a_follow_up_that_asks_for_an_action_acts_on_it import (
    _router, capture)


@pytest.fixture(params=["locked_floor", "native"])
def router(request):
    return _router(locked=request.param == "locked_floor")


OFFERED = "what is the current price of bitcoin"


def route_to_its_end(router, reply):
    """The reply routed. Where nothing the code owns answers it, the turn is
    the model's: the test router's model refuses the call, and that refusal
    is the turn's end here, with nothing dispatched after it."""
    try:
        return router.route(reply, decide_only=True).text
    except AssertionError as refused:
        if "unexpected model call" not in str(refused):
            raise
        return "(the model's turn)"


def offered_searches(calls):
    return [args for name, args in calls if name == "web_search"
            and "bitcoin" in str(args.get("query", "")).lower()]


@pytest.mark.parametrize("reply", [
    "yes, search for flights to rome",
    "yes, look up the weather in paris",
    "sure, search for the latest kernel release",
    "yes, search for cheap flights to paris",
])
def test_a_yes_with_another_lookup_does_not_send_the_offered_question(router, reply):
    calls = capture(router)
    router._conv.pending_search_offer = OFFERED
    said = route_to_its_end(router, reply)
    assert offered_searches(calls) == [], (reply, calls, said)


@pytest.mark.parametrize("reply", [
    "yes", "yes, search for it", "yes please, look it up",
    "yes, look up the bitcoin price",
])
def test_a_yes_to_the_offered_search_still_sends_it(router, reply):
    calls = capture(router)
    router._conv.pending_search_offer = OFFERED
    result = router.route(reply, decide_only=True)
    assert len(offered_searches(calls)) == 1, (reply, calls, result.text)
