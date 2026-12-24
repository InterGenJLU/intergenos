"""A typed hesitation over the address offer stays with that offer."""
from __future__ import annotations

import json

import pytest

from intergen.tests.test_a_follow_up_that_asks_for_an_action_acts_on_it import (
    _router, capture,
)
from intergen.router import _LadderTurn


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
def test_not_now_keeps_the_address_offer_for_the_next_yes(locked, monkeypatch):
    monkeypatch.setattr("intergen.net_diagnostics.has_default_route", lambda: True)
    router = _router(locked=locked)
    calls = capture(router)
    offered = router.route("what is my public IP address")
    assert router._conv.pending_ipv6_offer is not None, offered.text
    print("EXCHANGE " + json.dumps({"ask": "what is my public IP address",
                                    "offer": offered.text, "calls": list(calls)}))
    calls.clear()
    reply = router.route("yes, not now")
    print("EXCHANGE " + json.dumps({"reply": "yes, not now", "answer": reply.text,
                                    "calls": list(calls)}))
    assert calls == []
    assert router._conv.pending_ipv6_offer is not None
    assert "yes" in reply.text.lower() and "no" in reply.text.lower()
    accepted = router.route("yes")
    print("EXCHANGE " + json.dumps({"reply": "yes", "answer": accepted.text,
                                    "calls": list(calls)}))
    assert any(name == "run_command" and "dig -6" in args.get("command", "")
               for name, args in calls), (accepted.text, calls)
    assert router._conv.pending_ipv6_offer is None


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
def test_the_offer_reader_can_read_a_reply_before_later_turn_preparation(locked,
                                                                     monkeypatch):
    monkeypatch.setattr("intergen.net_diagnostics.has_default_route", lambda: True)
    router = _router(locked=locked)
    calls = capture(router)
    offered = router.route("what is my public IP address")
    assert router._conv.pending_ipv6_offer is not None, offered.text
    calls.clear()
    reply = "tell me about triangles"
    turn = _LadderTurn(reply, decide_only=True, review_callback=None)
    reading = router._claim_pending_ipv6_offer(turn)
    print("EXCHANGE " + json.dumps({"offer": offered.text, "reply": reply,
                                    "outcome": reading.outcome, "calls": list(calls)}))
    assert reading.outcome != "firm"
    assert ("conv:pending_ipv6_offer", None) in reading.declining
    assert calls == []
