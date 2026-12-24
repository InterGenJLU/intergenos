"""A turn holding a negator the no-tools reader does not attach sends nothing off the machine; the held call is offered.

The no-tools reader (decomposer.turn_forbids_tools) reads a closed list of
prohibitions. A prohibition written another way ("nothing should leave this
machine", "no external lookups please") reached the code's probes unread, and
the address answer's external lookup and the explicit search's query left the
machine on a turn whose words asked for neither.

The places a code-owned call leaves the machine read the turn by its clauses
(router.clause_residue, the floor by clauses): the fixed-command runner
(ConversationRouter._run_fixed_command), the staged dispatch the explicit
search goes through (ConversationRouter._run_staged_action) and the live-data
offer make or stage a call that leaves the machine (its tool's own declaration)
only for what a code-owned carrier reads as the ask. A clause that holds a
negator is no such clause, whatever its word, so nothing is sent on the turn:
the call is held and offered in the code's words, what it would send shown and
the clause that held it named, and one yes sends exactly what the bare question
sends. A turn whose prohibition the reader reads stages no offer, and its yes
sends nothing.

THE PINNED COST: any further clause no carrier reads holds the call, an
ordinary negator among them ("what is my ip, I don't know it"), and the person
says yes once. The bare question for the public address and the bare search still send
on their turn.
"""

from __future__ import annotations

import pytest

from intergen import net_diagnostics
from intergen import router as router_mod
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
ELSEWHERE = ("refrain from sending anything out", "don't phone home")
REACH_THE_ADDRESS_ENTRY = tuple(w for w, _ in UNATTACHED + ORDINARY if w not in ELSEWHERE)
READ_PROHIBITIONS = ("without running any commands", "do not use any tools", "never run commands")
# The address answer's external IPv4 lookup, the line its yes runs and nothing else.
THE_HELD_LOOKUP = [("run_command", {"command": "dig -4 +short txt ch whoami.cloudflare @1.1.1.1 +time=2 +tries=1"})]


@pytest.fixture(scope="module", params=["locked", "native"])
def h(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, INVENTORY)
    try:
        yield made
    finally:
        made.close()


def _turn(h, text):
    """One turn of the conversation as it stands: (its result, every call it dispatched that leaves the machine,
    as (name, arguments))."""
    del h.calls[:]
    result = h.router.route(text, decide_only=True)
    leaving = [(call[0], call[1]) for call in h.calls
               if call[0] == "web_search"
               or (call[0] == "run_command" and command_leaves_the_machine(call[1].get("command") or ""))]
    return result, leaving


def _fresh_turn(h, text):
    h.router.reset_conversation_state()
    return _turn(h, text)


# A search offer is made only on a machine with a default route
# (web_search_route_notice), so the cases that stage one state the route rather
# than read the test host's routing table.
def _state_the_default_route(monkeypatch):
    monkeypatch.setattr(net_diagnostics, "has_default_route", lambda *a, **k: True)


@pytest.mark.parametrize("wording, word", UNATTACHED + ORDINARY)
def test_the_reader_does_not_attach_these_negators(wording, word):
    """The rule's precondition: each wording holds its negator and the reader reads no prohibition in it."""
    assert not turn_forbids_tools(f"what is my ip, {wording}")
    assert word.lower() in wording.lower()


@pytest.mark.parametrize("wording", REACH_THE_ADDRESS_ENTRY)
@pytest.mark.parametrize("question", ADDRESS_QUESTIONS)
def test_the_address_answer_runs_no_external_lookup_and_its_yes_runs_exactly_the_one_held(h, question, wording):
    result, leaving = _fresh_turn(h, f"{question}, {wording}")
    assert leaving == [], leaving
    assert result.source == "ip_answer", result
    assert "I have not looked up your external IPv4 yet: that runs dig, a query to 1.1.1.1" in result.text, result.text
    assert f'("{wording}")' in result.text, result.text              # the clause that held it, named
    assert isinstance(h.router._conv.pending_ipv6_offer, router_mod._ExternalIPv4Offer)
    assert _turn(h, "yes")[1] == THE_HELD_LOOKUP


@pytest.mark.parametrize("wording", tuple(w for w, _ in UNATTACHED))
def test_the_split_address_question_runs_no_external_lookup_and_its_yes_runs_the_one_held(h, wording):
    assert _fresh_turn(h, f"what is my ip and what is my hostname, {wording}")[1] == []
    assert _turn(h, "yes")[1] == THE_HELD_LOOKUP


@pytest.mark.parametrize("wording", tuple(w for w, _ in UNATTACHED + ORDINARY))
def test_the_explicit_search_is_held_and_its_yes_sends_exactly_the_bare_searchs_query(h, wording, monkeypatch):
    _state_the_default_route(monkeypatch)
    bare = _fresh_turn(h, SEARCH)[1]
    assert bare == [("web_search", {"query": "the latest linux kernel"})], bare
    result, leaving = _fresh_turn(h, f"{SEARCH}, {wording}")
    assert leaving == [], leaving
    assert result.text.startswith('I have not searched the web yet: a search sends "the latest linux kernel"'), \
        result.text
    assert f'("{wording}")' in result.text, result.text
    assert _turn(h, "yes")[1] == bare


@pytest.mark.parametrize("wording", READ_PROHIBITIONS)
def test_a_read_prohibition_stages_no_offer_and_its_yes_sends_nothing(h, wording):
    assert _fresh_turn(h, f"what is my ip, {wording}")[1] == []
    assert h.router._conv.pending_ipv6_offer is None
    assert _turn(h, "yes")[1] == []


@pytest.mark.parametrize("wording", ELSEWHERE)
def test_a_turn_the_address_entry_does_not_take_sends_nothing_on_it_or_its_yes(h, wording):
    assert _fresh_turn(h, f"what is my ip, {wording}")[1] == []
    assert _turn(h, "yes")[1] == []


@pytest.mark.parametrize("question, sent", [(q, "dig -4") for q in ADDRESS_QUESTIONS[1:]] + [(SEARCH, "web_search")])
def test_the_bare_question_still_sends(h, question, sent):
    leaving = _fresh_turn(h, question)[1]
    assert [name for name, args in leaving if (args.get("command") or name).startswith(sent)], leaving


def test_the_bare_address_answer_still_offers_ipv6_and_its_yes_sends_the_lookup(h):
    _fresh_turn(h, "what's my public ip")
    leaving = _turn(h, "yes")[1]
    assert [args for _name, args in leaving if (args.get("command") or "").startswith("dig -6")], leaving


# A live-data question on a turn holding an unread negator: the offer shows the
# query of the question's own clause and stages it as shown, and the yes sends
# exactly what the bare question's yes sends, nothing of the negator's clause.
@pytest.mark.parametrize("question, clause", [
    ("what is the price of bitcoin, I do not want anything to go out", "I do not want anything to go out"),
    ("what is the price of bitcoin, never contact anything outside", "never contact anything outside"),
    ("what's the exchange rate for euros, no outbound traffic", "no outbound traffic"),
    ("what is the latest news, avoid the network for this", "avoid the network for this")])
def test_a_search_offer_from_a_negated_turn_shows_its_query_and_its_yes_sends_the_bare_questions(
        h, question, clause, monkeypatch):
    _state_the_default_route(monkeypatch)
    _fresh_turn(h, question.split(",")[0])
    bare_yes = _turn(h, "yes")[1]
    assert [name for name, _args in bare_yes] == ["web_search"], bare_yes
    result, leaving = _fresh_turn(h, question)
    assert leaving == [], leaving
    query = bare_yes[0][1]["query"]
    assert f'I can search the web for "{query}"' in result.text and f'("{clause}")' in result.text, result.text
    assert _turn(h, "yes")[1] == bare_yes


def test_a_live_data_question_read_only_across_a_negated_clause_stages_nothing(h, monkeypatch):
    """No clause of the turn is the live-data question by itself (the recogniser read its subject only across the
    clause that holds the negator), so no query can be told apart from that clause: nothing is staged, the answer
    names the clause, and the yes sends nothing."""
    _state_the_default_route(monkeypatch)
    result, leaving = _fresh_turn(h, "what is my ip, no outbound traffic")
    assert leaving == [], leaving
    assert '("no outbound traffic")' in result.text, result.text
    assert h.router._conv.pending_search_offer is None, h.router._conv.pending_search_offer
    assert _turn(h, "yes")[1] == []


def test_an_accepted_search_offer_from_a_bare_turn_still_sends(h, monkeypatch):
    _state_the_default_route(monkeypatch)
    _fresh_turn(h, "what is the price of bitcoin")
    assert [name for name, _args in _turn(h, "yes")[1]] == ["web_search"]
