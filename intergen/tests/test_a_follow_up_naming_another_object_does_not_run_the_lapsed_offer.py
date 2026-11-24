"""A follow-up that names another object never runs the earlier one.

After "how do I install steam?" and a no to its offer, the person's "install
that package, htop" installed steam: the follow-up path resolved "that
package" from the conversation and never read the name the reply gave.

These tests hold, on both floors: a follow-up whose reply names another
object never dispatches the earlier object, over a declined offer and over
one the same reply let lapse ("install this instead: htop"); "install that
package" with no other name still resolves to the one the conversation
named.
"""
from __future__ import annotations

import pytest

from intergen.tests.test_a_follow_up_that_asks_for_an_action_acts_on_it import (
    _router, capture)
from intergen.tests.test_a_pro_verb_naming_another_object_does_not_re_enter_the_previous_ask import (
    declined_steam)
from intergen.tests.test_a_reply_naming_another_object_does_not_accept_the_action_offer import (
    OFFERS)


@pytest.fixture(params=["locked_floor", "native"])
def router(request):
    return _router(locked=request.param == "locked_floor")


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


# (the staged kind, the reply): the offer's reader lets each lapse, and the
# follow-up path then resolved its referring word ("this", "that", "one") to
# the lapsed offer and dispatched the STAGED action, at the base.
OVER_A_LAPSED_OFFER = [
    ("install", "install this instead: htop"),
    ("install", "install that other one called htop"),
    ("install", "install these too: htop gimp"),
    ("install", "install that one, htop"),
    ("install", "try the app gimp"),
    ("install", "do the command ls"),
    ("install", "try the program htop"),
    ("command", "try the program htop"),
    ("command", "run this instead: ls -la"),
    ("command", "do the service restart for nginx"),
    ("command", "try the command uname"),
]


@pytest.mark.parametrize("kind,reply", OVER_A_LAPSED_OFFER)
def test_a_reply_naming_another_object_does_not_run_the_lapsed_offer(
        router, kind, reply):
    calls = capture(router)
    staged = OFFERS[kind](router)
    said = route_to_its_end(router, reply)
    assert staged not in calls, (kind, reply, calls, said)


@pytest.mark.parametrize("reply", [
    "install that package, htop", "install that package: htop",
])
def test_a_follow_up_naming_another_object_does_not_run_the_earlier_one(router, reply):
    calls = capture(router)
    earlier = declined_steam(router)
    calls.clear()
    said = route_to_its_end(router, reply)
    assert earlier not in calls, (reply, calls, said)


def test_a_follow_up_naming_nothing_else_still_resolves(router):
    calls = capture(router)
    earlier = declined_steam(router)
    calls.clear()
    result = router.route("install that package", decide_only=True)
    assert calls == [earlier], (calls, result.text)
