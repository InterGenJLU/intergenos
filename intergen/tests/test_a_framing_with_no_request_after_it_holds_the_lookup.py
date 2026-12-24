"""A framing is carried only before a request, so an acceptance followed by one sends nothing off the machine.

The floor (router.clause_residue, the floor by clauses) carries a framing of the closed list
(_WEB_SEARCH_FRAMING_RE: "I have no idea what that is", "I don't know what that means", "hmm", "hello")
only before a request of the same turn: the explicit search drops the framing typed before its request
(test_the_explicit_search_skips_only_the_framing_it_drops.py). Standing after an acceptance word, or
after the request, with no request after it, a framing is the clause that holds a call that leaves the
machine: nothing is sent on that turn, and the call is offered.

Over the IPv6 offer's slot (the IPv6 lookup, and an external IPv4 lookup held and offered in that slot)
and at the address question, a reply that says the person does not understand is answered in a person's
words: the lookup it names, that nothing was sent, what the lookup would send and to whom, and the next
step, yes or no; one yes then sends exactly that lookup. A courtesy ("Ok, thanks.") holds nothing, and a
framing before the request is carried as before.
"""

from __future__ import annotations

import pytest

from intergen import net_diagnostics
from intergen.safety import command_leaves_the_machine
from intergen.tests.routing_suite import harness

ACCEPTANCES = ("Ok", "Yes", "Sure", "Okay", "Go ahead", "Do it")
NOT_UNDERSTOOD = ("I have no idea what that is", "I don't know what that means", "I do not know what this is",
                  "I don't understand what it means")
JOINS = (", ", ". ")
SUBJECT = "the Hubble constant"
V4 = [("run_command", {"command": "dig -4 +short txt ch whoami.cloudflare @1.1.1.1 +time=2 +tries=1"})]
V6 = [("run_command", {"command": "dig -6 +short txt ch whoami.cloudflare @2606:4700:4700::1111 +time=2 +tries=1"})]
THE_SEARCH = [("web_search", {"query": SUBJECT})]
NEXT_STEP = "Say yes and I will look it up, or no to leave it."


@pytest.fixture(scope="module", params=["locked", "native"])
def h(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset())
    try:
        yield made
    finally:
        made.close()


@pytest.fixture(autouse=True)
def _the_default_route(monkeypatch):
    # A search is offered, and the address lookups are made, on a machine with a default route: the cases
    # state it.
    monkeypatch.setattr(net_diagnostics, "has_default_route", lambda *a, **k: True)


def _route(h, text, fresh=True):
    """A turn, on a fresh conversation unless ``fresh`` is false: (its result, every dispatched call that
    leaves the machine, as (name, arguments))."""
    if fresh:
        h.router.reset_conversation_state()
    del h.calls[:]
    result = h.router.route(text, decide_only=True)
    leaving = [(call[0], call[1]) for call in h.calls
               if call[0] == "web_search"
               or (call[0] == "run_command" and command_leaves_the_machine(call[1].get("command") or ""))]
    return result, leaving


def _explains(text, family, address):
    """The reply to a person who said they do not understand: the lookup it names, that nothing was sent,
    what it would send and to whom, and the next step."""
    assert f"I have not looked up your public {family} address yet" in text, text
    assert "Nothing has been sent." in text, text
    assert f"Cloudflare's public DNS service at {address}" in text, text
    assert text.endswith(NEXT_STEP), text


@pytest.mark.parametrize("join", JOINS)
@pytest.mark.parametrize("framing", NOT_UNDERSTOOD)
@pytest.mark.parametrize("word", ACCEPTANCES)
def test_an_acceptance_that_says_the_ipv6_offer_is_not_understood_sends_nothing_and_explains_it(
        h, word, framing, join):
    _route(h, "what's my public ip")
    assert h.router._conv.pending_ipv6_offer is not None
    result, leaving = _route(h, f"{word}{join}{framing}.", fresh=False)
    assert leaving == [], (leaving, result.text)
    _explains(result.text, "IPv6", "2606:4700:4700::1111")
    assert _route(h, "yes", fresh=False)[1] == V6


@pytest.mark.parametrize("join", JOINS)
@pytest.mark.parametrize("framing", NOT_UNDERSTOOD)
def test_an_acceptance_that_says_the_held_ipv4_lookup_is_not_understood_sends_nothing_and_explains_it(
        h, framing, join):
    result, leaving = _route(h, "what's my ip address, i am curious")
    assert leaving == [] and "I have not looked up your external IPv4 yet" in result.text, result.text
    result, leaving = _route(h, f"Ok{join}{framing}.", fresh=False)
    assert leaving == [], (leaving, result.text)
    _explains(result.text, "IPv4", "1.1.1.1")
    assert _route(h, "yes", fresh=False)[1] == V4


@pytest.mark.parametrize("framing", NOT_UNDERSTOOD)
def test_the_address_question_with_a_framing_after_it_holds_the_lookup_and_explains_it(h, framing):
    result, leaving = _route(h, f"What's my ip? {framing}.")
    assert leaving == [], (leaving, result.text)
    _explains(result.text, "IPv4", "1.1.1.1")
    assert _route(h, "yes", fresh=False)[1] == V4


@pytest.mark.parametrize("framing", NOT_UNDERSTOOD)
def test_a_framing_after_the_search_holds_it_and_its_yes_sends_exactly_the_query(h, framing):
    result, leaving = _route(h, f"Search the web for {SUBJECT}. {framing}.")
    assert leaving == [], (leaving, result.text)
    assert result.text.startswith(f'I have not searched the web yet: a search sends "{SUBJECT}"'), result.text
    assert _route(h, "yes", fresh=False)[1] == THE_SEARCH


@pytest.mark.parametrize("reply", ["Ok, thanks.", "Yes, thank you.", "Sure, please.", "yes"])
def test_an_acceptance_with_only_a_courtesy_sends_the_ipv6_lookup(h, reply):
    _route(h, "what's my public ip")
    assert _route(h, reply, fresh=False)[1] == V6


@pytest.mark.parametrize("framing", NOT_UNDERSTOOD)
def test_a_framing_before_the_request_is_carried(h, framing):
    assert _route(h, f"{framing}. What's my public ip?")[1] == V4
    assert _route(h, f"{framing}. Search the web for {SUBJECT}")[1] == THE_SEARCH
