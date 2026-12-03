"""An offer's complete reply is read once before its exact action runs.

These exchanges record the displayed offer, the replies and every registry
call. The registry's execution is captured; no package or lookup is run.
"""
from __future__ import annotations

import json

import pytest

from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall
from intergen.tests.test_a_follow_up_that_asks_for_an_action_acts_on_it import (
    _router, capture,
)
from intergen.tool_registry import CallOrigin


@pytest.fixture(params=[True, False], ids=["locked", "native"])
def exchange(request, monkeypatch):
    # The question here is the reading on a machine where a lookup is
    # available. Every dispatch is captured, including a mistaken one.
    monkeypatch.setattr("intergen.net_diagnostics.has_default_route", lambda: True)
    router = _router(locked=request.param)
    calls = capture(router)
    return router, calls


def offer(router, calls, *, search=False):
    if search:
        words = router._offer_a_held_search("what is the current price of bitcoin")
        assert router._conv.pending_search_offer is not None
        expected = ("web_search", {"query": "current price of bitcoin"})
    else:
        words = router._stage_action_offer_or_handoff(
            "sudo pkm install steam", "manage_packages", "how do I install steam?",
            {"action": "install", "package": "steam"})
        assert router._conv.pending_action_offer is not None
        expected = ("manage_packages", {"action": "install", "package": "steam"})
    assert words and calls == [], (words, calls)
    print("EXCHANGE " + json.dumps({"offer": words, "calls": list(calls)}))
    return expected


CASES = [
    ("clear-yes", [], "install it"),
    ("non-object-position", [], "install the package steam"),
    ("named-object", [], "install this instead: steam"),
    ("yes-tail", [], "sure, go ahead and install it"),
    ("negated-reply", ["you didn't install it"], "install it"),
    ("echo-question", ["install it?"], "install it"),
    ("lookup-reply", [], "yes, search for it"),
    ("held-model-call", [], "install it"),
    ("courtesy-with-acceptance", [], "please run it"),
]


@pytest.mark.parametrize("kind,prelude,reply", CASES, ids=[c[0] for c in CASES])
@pytest.mark.parametrize("decide_only", [True, False], ids=["panel", "direct"])
def test_the_complete_reply_runs_only_the_offered_act(exchange, kind, prelude, reply,
                                                     decide_only):
    router, calls = exchange
    expected = offer(router, calls, search=kind == "lookup-reply")
    for text in prelude:
        result = router.route(text, decide_only=decide_only)
        print("EXCHANGE " + json.dumps({"reply": text, "answer": result.text,
                                        "calls": list(calls)}))
        assert calls == [], (text, result.text, calls)
        assert router._conv.pending_action_offer is not None
    if kind == "held-model-call":
        call = ToolCall(name=expected[0], arguments=expected[1],
                        source_of_request=Provenance.USER_DIRECT)
        held = router._gate_the_dispatch(call, CallOrigin.MODEL)
        assert held is not None and calls == []
        print("EXCHANGE " + json.dumps({"model_call_held": held.text, "calls": []}))
    result = router.route(reply, decide_only=decide_only)
    print("EXCHANGE " + json.dumps({"reply": reply, "answer": result.text,
                                    "calls": list(calls)}))
    assert calls == [expected], (kind, reply, result.text, calls)
    assert router._conv.pending_action_offer is None
    assert router._conv.pending_search_offer is None


@pytest.mark.parametrize("reply", [
    "no", "thanks", "install it?", "you didn't install it",
    "yes, install htop instead", "yes, install it on my other computer",
])
def test_a_reply_without_acceptance_does_not_run_the_offered_act(exchange, reply):
    router, calls = exchange
    expected = offer(router, calls)
    result = router.route(reply, decide_only=True)
    print("EXCHANGE " + json.dumps({"reply": reply, "answer": result.text,
                                    "calls": list(calls)}))
    assert expected not in calls, (reply, result.text, calls)


def test_a_new_lookup_never_accepts_the_offered_lookup(exchange):
    router, calls = exchange
    expected = offer(router, calls, search=True)
    reply = "yes, search for flights to rome"
    try:
        result = router.route(reply, decide_only=True)
        answer = result.text
    except AssertionError as error:
        if str(error) != "unexpected model call":
            raise
        answer = "The model boundary was reached without dispatch."
    print("EXCHANGE " + json.dumps({"reply": reply, "answer": answer,
                                    "calls": list(calls)}))
    assert expected not in calls, (reply, answer, calls)
