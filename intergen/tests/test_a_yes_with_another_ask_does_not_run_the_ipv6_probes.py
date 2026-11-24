"""A yes with another ask never runs the offered IPv6 probes.

With the IPv6 offer standing after "what is my ip address", the person's
"yes, what time is it" ran the IPv6 probes (one of them a query to an outside
resolver) and dropped the question: any reply that opened with a yes was the
acceptance, whatever followed it.

These tests hold, on both floors: a yes or a no that carries another ask
never runs the probes; a bare yes and a yes that only restates the
acceptance still run them, and a bare no runs nothing.
"""
from __future__ import annotations

import pytest

from intergen.tests.test_a_follow_up_that_asks_for_an_action_acts_on_it import (
    _router, capture)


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


def probes(calls):
    return [args for name, args in calls if name == "run_command"
            and ("dig -6" in args.get("command", "")
                 or "ifconfig" in args.get("command", ""))]


@pytest.mark.parametrize("reply", [
    "yes, what time is it", "sure, what time is it",
    "yes, but what is my hostname", "ok, show me my disk usage",
    "yes, and install the package htop", "yes, install htop",
    "ok run the command ls",
])
def test_a_reply_with_another_ask_does_not_run_the_probes(router, reply):
    calls = capture(router)
    router._conv.pending_ipv6_offer = "what is my ip address"
    said = route_to_its_end(router, reply)
    assert probes(calls) == [], (reply, calls, said)


@pytest.mark.parametrize("reply", ["yes", "yes please", "sure, go ahead"])
def test_a_yes_to_the_offer_still_runs_the_probes(router, reply):
    calls = capture(router)
    router._conv.pending_ipv6_offer = "what is my ip address"
    result = router.route(reply, decide_only=True)
    assert probes(calls), (reply, calls, result.text)


def test_a_bare_no_runs_nothing(router):
    calls = capture(router)
    router._conv.pending_ipv6_offer = "what is my ip address"
    result = router.route("no", decide_only=True)
    assert calls == [], result.text
