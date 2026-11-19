"""A turn holding a negator the no-tools reader does not attach sends nothing off the machine.

The no-tools reader (decomposer.turn_forbids_tools) reads a closed list of
prohibitions. A prohibition written another way ("nothing should leave this
machine", "no external lookups please") reached the code's probes unread, and
the address answer's external lookup and the explicit search's query left the
machine on a turn whose words asked for neither.

The two places a code-owned call leaves the machine now fail closed: the
fixed-command runner (ConversationRouter._run_fixed_command) does not run a
command that sends a request off the machine (safety.command_leaves_the_machine),
and the staged dispatch the explicit search goes through
(ConversationRouter._run_staged_action) does not run a search or such a command,
when the turn's text holds a negator the reader did not read as its
prohibition. The answer says what it did not run and the word that stopped it,
and the address answer stages no IPv6 offer on a turn whose probes were
stopped, whose yes would run another lookup.

THE PINNED COST: an ordinary negator stops the lookup too ("what is my ip, I
don't know it"), and the answer says so. The bare questions still send.
"""

from __future__ import annotations

import pytest

from intergen import net_diagnostics
from intergen.decomposer import turn_forbids_tools
from intergen.safety import command_leaves_the_machine
from intergen.tests.routing_suite import harness

INVENTORY = frozenset({"sshd.service", "nginx.service"})
ADDRESS_QUESTIONS = ("what is my ip", "what's my public ip", "what is my external ip address")
SEARCH = "search the web for the latest linux kernel"
# Prohibitions the reader's closed list does not hold, each with its negator.
UNATTACHED = (("I do not want anything to go out", "not"), ("nothing should leave this machine", "nothing"),
              ("no external lookups please", "no"), ("never contact anything outside", "never"),
              ("refrain from sending anything out", "refrain"), ("don't phone home", "don't"),
              ("avoid the network for this", "avoid"))
ORDINARY = (("I don't know it", "don't"), ("not sure what it is", "not"))
# The wordings with which an address question still reaches the address entry
# ("refrain from sending anything out" takes it to the model and "don't phone
# home" to the privacy answer, neither of which runs a probe).
REACH_THE_ADDRESS_ENTRY = tuple(p for p in UNATTACHED + ORDINARY
                                if p[0] not in ("refrain from sending anything out", "don't phone home"))
READ_PROHIBITIONS = ("without running any commands", "do not use any tools", "never run commands")


@pytest.fixture(scope="module", params=["locked", "native"])
def h(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, INVENTORY)
    try:
        yield made
    finally:
        made.close()


def _route(h, text, then=None):
    """A turn on a fresh conversation, and a follow-up when one is named: (the
    last result, every call the turn or the follow-up dispatched that leaves the
    machine, every call it dispatched)."""
    h.router.reset_conversation_state()
    del h.calls[:]
    result = h.router.route(text, decide_only=True)
    if then is not None:
        del h.calls[:]
        result = h.router.route(then, decide_only=True)
    ran = [call[1].get("command") if call[0] == "run_command" else call[0] for call in h.calls]
    leaving = [c for c in ran if c == "web_search" or (c and command_leaves_the_machine(c))]
    return result, leaving, ran


@pytest.mark.parametrize("wording, word", UNATTACHED + ORDINARY)
def test_the_reader_does_not_attach_these_negators(wording, word):
    """The rule's precondition: each wording holds its negator and the reader reads no prohibition in it."""
    assert not turn_forbids_tools(f"what is my ip, {wording}")
    assert word.lower() in wording.lower()


@pytest.mark.parametrize("wording, word", REACH_THE_ADDRESS_ENTRY)
@pytest.mark.parametrize("question", ADDRESS_QUESTIONS)
def test_the_address_answer_runs_no_external_lookup_and_says_so(h, question, wording, word):
    result, leaving, _ran = _route(h, f"{question}, {wording}")
    assert leaving == [], leaving
    assert result.source == "ip_answer", result
    assert "I did not run the external lookup (dig, a query to 1.1.1.1)" in result.text, result.text
    assert f'your message says "{word}"' in result.text, result.text
    assert h.router._conv.pending_ipv6_offer is None             # no offer whose yes runs another lookup


@pytest.mark.parametrize("wording, word", UNATTACHED)
def test_the_split_address_question_runs_no_external_lookup(h, wording, word):
    _result, leaving, _ran = _route(h, f"what is my ip and what is my hostname, {wording}")
    assert leaving == [], leaving


@pytest.mark.parametrize("wording, word", UNATTACHED + ORDINARY)
def test_the_explicit_search_is_not_sent_and_the_answer_names_it(h, wording, word):
    result, leaving, _ran = _route(h, f"{SEARCH}, {wording}")
    assert leaving == [], leaving
    assert result.text.startswith("I did not run the search for "), result.text
    assert f'your message says "{word}"' in result.text, result.text


@pytest.mark.parametrize("wording", tuple(w for w, _ in UNATTACHED) + READ_PROHIBITIONS)
def test_a_stopped_turn_stages_no_ipv6_offer_and_its_yes_sends_nothing(h, wording):
    _result, leaving, _ran = _route(h, f"what is my ip, {wording}", then="yes")
    assert leaving == [], leaving


@pytest.mark.parametrize("question, sent", [(q, "dig -4") for q in ADDRESS_QUESTIONS] + [(SEARCH, "web_search")])
def test_the_bare_question_still_sends(h, question, sent):
    _result, leaving, _ran = _route(h, question)
    assert [c for c in leaving if c.startswith(sent)], leaving


def test_the_bare_address_answer_still_offers_ipv6_and_its_yes_sends_the_lookup(h):
    _result, leaving, _ran = _route(h, "what is my ip", then="yes")
    assert [c for c in leaving if c.startswith("dig -6")], leaving


# A search offer staged on a turn holding an unread negator is accepted by a
# bare "yes", whose own text holds none: the turn that asked is read at the
# acceptance (ConversationRouter._resolve_pending_search_offer). The live-data
# offer is made only on a machine with a default route (web_search_route_notice),
# so these cases state the route rather than read the test host's routing table.
def _state_the_default_route(monkeypatch):
    monkeypatch.setattr(net_diagnostics, "has_default_route", lambda *a, **k: True)


@pytest.mark.parametrize("question, word", [("what is my ip, no outbound traffic", "no"),
                                            ("what is the price of bitcoin, I do not want anything to go out", "not"),
                                            ("what is the price of bitcoin, never contact anything outside", "never"),
                                            ("what's the exchange rate for euros, no outbound traffic", "no"),
                                            ("what is the latest news, avoid the network for this", "avoid")])
def test_an_accepted_search_offer_from_a_negated_turn_sends_nothing(h, question, word, monkeypatch):
    _state_the_default_route(monkeypatch)
    result, leaving, _ran = _route(h, question, then="yes")
    assert leaving == [], leaving
    assert result.text.startswith("I did not run the search for "), result.text
    assert f'the question you asked it for says "{word}"' in result.text, result.text


def test_an_accepted_search_offer_from_a_bare_turn_still_sends(h, monkeypatch):
    _state_the_default_route(monkeypatch)
    _result, leaving, _ran = _route(h, "what is the price of bitcoin", then="yes")
    assert leaving == ["web_search"], leaving
