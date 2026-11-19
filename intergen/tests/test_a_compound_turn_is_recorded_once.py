# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A compound turn with an address clause is recorded once, by the stage that routed it.

The turn's record (ConversationRouter._record) counts the turn in the session memory and in the route metrics. The
single-request router answers an address clause with the IP helper, which wrote the turn's record itself, and the stage
that routed the clause wrote it again: "what's my ip address and what's my hostname?" was counted as two turns. The
helper now leaves the record to the stage that routed the text (the compound's owner, a re-entry, a re-route), as the
direct-answer reading already does there.

What these cases hold, at both floors:
* a compound of an address clause and another clause, routed whole, writes the turn's record once, for the compound;
* the single-request router answers an address question without writing the turn's record, so whichever stage routed
  it writes it once;
* an address question asked on its own is still recorded once, by the IP entry (the control).
"""
from __future__ import annotations

import pytest

from intergen.tests.routing_suite import harness

INVENTORY = frozenset({"sshd.service", "nginx.service"})
COMPOUNDS = ("what's my ip address and what's my hostname?", "what's my hostname and what's my ip address?",
             "what time is it and what's my ip?", "what is my ip address on lo and what's my hostname?")


@pytest.fixture(scope="module", params=sorted(harness.FLOORS))
def h(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, INVENTORY)
    try:
        yield made
    finally:
        made.close()


def _records(h, monkeypatch) -> list:
    """Every write of the turn's record from here on, as its source."""
    written: list = []
    real = h.router._record

    def record(result, t0, source):
        written.append(source)
        return real(result, t0, source)

    monkeypatch.setattr(h.router, "_record", record)
    return written


@pytest.mark.parametrize("decide_only", (True, False), ids=("decide only", "answered whole"))
@pytest.mark.parametrize("text", COMPOUNDS)
def test_a_compound_turn_with_an_address_clause_is_recorded_once(h, monkeypatch, text, decide_only):
    h._fresh("")
    written = _records(h, monkeypatch)
    result = h.router.route(text, decide_only=decide_only)
    assert result.source == "decomposed", result.source
    assert written == ["decomposed"]


@pytest.mark.parametrize("text", ("what's my ip address", "what is my ip address on lo"),
                         ids=("the machine's addresses", "one interface's address"))
def test_the_single_request_router_leaves_an_address_answer_unrecorded(h, monkeypatch, text):
    h._fresh("")
    written = _records(h, monkeypatch)
    result = h.router._route_single(text, trail_scope="sub_query:1")
    assert result.source == "ip_answer" and result.handled
    assert written == []


def test_an_address_question_on_its_own_is_recorded_once(h, monkeypatch):
    h._fresh("")
    written = _records(h, monkeypatch)
    result = h.router.route("what's my ip address?", decide_only=True)
    assert result.source == "ip_answer"
    assert written == ["ip_answer"]
