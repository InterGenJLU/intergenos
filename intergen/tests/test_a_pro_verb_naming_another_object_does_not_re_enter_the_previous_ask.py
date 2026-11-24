"""A pro-verb that names another object never re-enters the previous ask.

After "how do I install steam?" and a no to its offer, the person's "do it
for htop" installed steam; after "please update this system" was only
talked about, "do it for htop" ran the whole update. The pro-verb entry read
"do it" at the start of the reply and resolved the person's previous ask,
whatever object the rest of the reply named.

These tests hold, on both floors: a pro-verb whose reply names another
object never dispatches the previous ask; "do it", "go ahead" and "do it
please" still do.
"""
from __future__ import annotations

import pytest

from intergen.tests.test_a_follow_up_that_asks_for_an_action_acts_on_it import (
    TALKED_ABOUT_UPDATING, _router, capture, said)
from intergen.tests.test_a_reply_naming_another_object_does_not_accept_the_action_offer import (
    INSTALL_STEAM, OFFERS, UPDATE, offer_install_steam)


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


def declined_steam(router):
    offer_install_steam(router)
    router.route("no")
    assert router._conv.pending_action_offer is None
    return INSTALL_STEAM


def talked_about_updating(router):
    said(router, "please update this system", TALKED_ABOUT_UPDATING)
    return UPDATE


PRIORS = {"steam": declined_steam, "update": talked_about_updating}


@pytest.mark.parametrize("prior,reply", [
    ("steam", "do it for htop"), ("steam", "do that with htop instead"),
    ("steam", "go ahead with htop"), ("steam", "let's do it with htop"),
    ("steam", "run it on htop"), ("steam", "do it but install htop"),
    ("update", "do it for htop"), ("update", "can you do that with htop instead"),
])
def test_a_pro_verb_naming_another_object_does_not_run_the_previous_ask(
        router, prior, reply):
    calls = capture(router)
    previous = PRIORS[prior](router)
    calls.clear()
    said = route_to_its_end(router, reply)
    assert previous not in calls, (prior, reply, calls, said)


@pytest.mark.parametrize("prior,reply", [
    ("steam", "do it"), ("steam", "go ahead"), ("update", "do it"),
    ("update", "do it please"),
])
def test_a_pro_verb_alone_still_runs_the_previous_ask(router, prior, reply):
    calls = capture(router)
    previous = PRIORS[prior](router)
    calls.clear()
    result = router.route(reply, decide_only=True)
    assert calls == [previous], (prior, reply, calls, result.text)


# Over a live offer the reply lets lapse, "run that on htop" reached the
# pro-verb entry, which ran the previous ask: the staged action itself.
@pytest.mark.parametrize("kind", ["install", "update"])
def test_a_pro_verb_naming_another_object_does_not_run_a_lapsed_offer(router, kind):
    calls = capture(router)
    staged = OFFERS[kind](router)
    said = route_to_its_end(router, "run that on htop")
    assert staged not in calls, (kind, calls, said)
