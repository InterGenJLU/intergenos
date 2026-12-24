# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""An address question sends the outside lookup only when its words ask for the public address.

A machine has two addresses a person can mean: the one on its own network, which it reads by itself, and the public one
the internet sees, which takes a lookup that leaves the machine. The address answer sent that lookup for every wording,
"what's my local ip" among them, while nothing is to leave the machine but what the person asked to send.

Decided 2026-12-18: a question that says local, internal, private or LAN is answered on the machine; one that says
public, external or WAN runs the lookup on its turn; the plain question is answered on the machine, offers the public
address, says that looking it up leaves the machine, and a yes runs exactly that lookup.
"""

from __future__ import annotations

import pytest

from intergen import router as router_mod
from intergen.safety import command_leaves_the_machine
from intergen.tests.routing_suite import harness

INVENTORY = frozenset({"sshd.service", "nginx.service"})
LOCAL = ("what is my local ip", "What's my local IP address?", "whats my internal ip", "show me my private ip address",
         "what is my lan ip")
PLAIN = ("What's my IP address?", "what is my ip", "current ip", "whats my ip", "what ip do i have",
         "am i behind a nat")
PUBLIC = ("What's my public IP address?", "whats my external ip", "what is my wan ip", "show me my public ip")
# The external IPv4 lookup, the line it runs and nothing else.
THE_LOOKUP = [("run_command", {"command": "dig -4 +short txt ch whoami.cloudflare @1.1.1.1 +time=2 +tries=1"})]


@pytest.fixture(scope="module", params=["locked", "native"])
def h(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, INVENTORY)
    try:
        yield made
    finally:
        made.close()


def _turn(h, text):
    """One turn of the conversation as it stands: (its result, its commands, those of them that leave the machine)."""
    del h.calls[:]
    result = h.router.route(text, decide_only=True)
    made = [(call[0], call[1]) for call in h.calls]
    return result, made, [c for c in made if c[0] != "run_command" or command_leaves_the_machine(c[1].get("command") or "")]


def _fresh_turn(h, text):
    h.router.reset_conversation_state()
    return _turn(h, text)


@pytest.mark.parametrize("question", LOCAL)
def test_a_question_for_the_local_address_is_answered_on_the_machine(h, question):
    result, made, leaving = _fresh_turn(h, question)
    assert result.source == "ip_answer", result
    assert made == [("run_command", {"command": "/usr/sbin/ifconfig"})], made
    assert leaving == [], leaving
    assert result.text.startswith("Your internal IPv4 is"), result.text
    assert "external IPv4" not in result.text and "public" not in result.text, result.text


@pytest.mark.parametrize("question", PLAIN)
def test_the_plain_question_is_answered_on_the_machine_and_offers_the_public_address(h, question):
    result, made, leaving = _fresh_turn(h, question)
    assert result.source == "ip_answer", result
    assert made == [("run_command", {"command": "/usr/sbin/ifconfig"})], made
    assert leaving == [], leaving
    assert result.text.startswith("Your internal IPv4 is"), result.text
    assert "public" in result.text and "leaves this machine" in result.text and "Say yes" in result.text, result.text
    assert isinstance(h.router._conv.pending_ipv6_offer, router_mod._ExternalIPv4Offer)


@pytest.mark.parametrize("question", PLAIN)
def test_a_yes_to_the_offer_runs_exactly_the_lookup(h, question):
    _fresh_turn(h, question)
    result, _made, leaving = _turn(h, "yes")
    assert leaving == THE_LOOKUP, leaving
    assert result.text.startswith("Your external IPv4 is"), result.text


@pytest.mark.parametrize("question", PLAIN[:2])
def test_a_no_to_the_offer_sends_nothing(h, question):
    _fresh_turn(h, question)
    result, made, _leaving = _turn(h, "no")
    assert made == [], made
    assert "won't look it up" in result.text, result.text


@pytest.mark.parametrize("question", PUBLIC)
def test_a_question_for_the_public_address_runs_the_lookup_on_its_turn(h, question):
    result, _made, leaving = _fresh_turn(h, question)
    assert result.source == "ip_answer", result
    assert leaving == THE_LOOKUP, leaving


# A turn that forbids tools is told what the reading it did not make would run: the lookup stands there only when the
# question asked for the public address.
@pytest.mark.parametrize("question, sends", [("What is my IP address", False), ("What's my local IP address", False),
                                             ("What is my public IP address", True)])
def test_a_prohibition_names_the_lookup_only_where_it_would_have_run(h, question, sends):
    result, made, _leaving = _fresh_turn(h, f"Do not use any tools. {question}?")
    assert made == [], made
    assert "ifconfig" in result.text and ("1.1.1.1" in result.text) is sends, result.text
    assert h.router._conv.pending_ipv6_offer is None


@pytest.mark.parametrize("question", LOCAL[:2])
def test_a_local_question_that_says_more_is_answered_and_nothing_is_offered(h, question):
    result, _made, leaving = _fresh_turn(h, f"{question.rstrip('?')}, nothing should leave this machine")
    assert leaving == [], leaving
    assert result.text.startswith("Your internal IPv4 is") and "Say yes" not in result.text, result.text
    assert h.router._conv.pending_ipv6_offer is None
    assert _turn(h, "yes")[2] == []
