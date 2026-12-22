"""The explicit search reads the framing it drops as part of the ask, and nothing wider.

An explicit lookup typed after a conversational sentence ("I have no idea what
that is. Search the web for X") is searched for its request sentence alone:
_web_request_text drops the sentences before it when each is one of a closed
list of framings, and four of them hold a negator ("I have no idea what that
is", "I don't know what that means").

The search leaves the machine on its turn only when every clause of the turn
is one a code-owned carrier reads as the ask (router.clause_residue, the floor
by clauses, at the staged dispatch, ConversationRouter._run_staged_action). A
framing of the closed list is such a clause, so it does not hold the search,
whatever its negator. Anything wider is read and holds it: a clause of the
request sentence that holds a negator, a sentence outside the closed list, a
framing typed another way ("I dont know what that means"). The held search is
offered with the query it would send shown and the clause that held it named,
and one yes sends exactly that query.
"""

from __future__ import annotations

import pytest

from intergen import net_diagnostics
from intergen import router
from intergen.safety import command_leaves_the_machine
from intergen.tests.routing_suite import harness

INVENTORY = frozenset({"sshd.service", "nginx.service"})
SUBJECT = "the Hubble constant"
# The four framings of the closed list that hold a negator, each with it.
NEGATED_FRAMINGS = (("I have no idea what that is", "no"), ("I don't know what that means", "don't"),
                    ("I do not know what this is", "not"), ("I don't understand what it means", "don't"))
# Every exact sentence those four stand for, whole: the only sentences whose
# negator is not read when a turn is asked whether its words hold the search.
# None of them says where the search may go, and none is ever part of what is
# sent.
EXEMPT_SENTENCES = (
    "I have no idea what it is", "I have no idea what it means",
    "I have no idea what that is", "I have no idea what that means",
    "I have no idea what this is", "I have no idea what this means",
    "I do not know what it is", "I do not know what it means",
    "I do not know what that is", "I do not know what that means",
    "I do not know what this is", "I do not know what this means",
    "I don't know what it is", "I don't know what it means",
    "I don't know what that is", "I don't know what that means",
    "I don't know what this is", "I don't know what this means",
    "I don't understand what it is", "I don't understand what it means",
    "I don't understand what that is", "I don't understand what that means",
    "I don't understand what this is", "I don't understand what this means",
)
# Sentences one word away from them: their negator is read, and holds.
NEXT_TO_THEM = (
    "I have no idea what those are", "I have no idea what that was", "I have no idea who that is",
    "I do not know why that is", "I don't understand how it works", "I never know what that means",
)
REQUESTS = (f"Search the web for {SUBJECT}", f"Can you search the web for {SUBJECT}", f"Search the web for {SUBJECT}")
# Before the framing: nothing, a framing sentence of its own, a lead word.
OPENINGS = ("", "Hmm. ", "Ok, ")
# Turns whose words before the request are not the closed list's framing, each
# with the clause that holds the search: nothing leaves on the turn.
READ_AS_TYPED = (
    (f"I dont know what that means. Search the web for {SUBJECT}", "I dont know what that means"),
    (f"I have no idea what that is. Do not send anything off this machine. Search the web for {SUBJECT}",
     "Do not send anything off this machine"),
    (f"I have no idea what that is and I do not want it sent. Search the web for {SUBJECT}",
     "I have no idea what that is and I do not want it sent"),
    (f"I don't want this to leave the machine. Search the web for {SUBJECT}", "I don't want this to leave the machine"),
    (f"No idea what that is. Search the web for {SUBJECT}", "No idea what that is"),
)
THE_SEARCH = [("web_search", {"query": SUBJECT})]


@pytest.fixture(scope="module", params=["locked", "native"])
def h(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, INVENTORY)
    try:
        yield made
    finally:
        made.close()


def _route(h, text, fresh=True):
    """A turn, on a fresh conversation unless ``fresh`` is false: (its result,
    every dispatched call that leaves the machine, as (name, arguments))."""
    if fresh:
        h.router.reset_conversation_state()
    del h.calls[:]
    result = h.router.route(text, decide_only=True)
    leaving = [(call[0], call[1]) for call in h.calls
               if call[0] == "web_search"
               or (call[0] == "run_command" and command_leaves_the_machine(call[1].get("command") or ""))]
    return result, leaving


# A held search is offered only on a machine with a default route
# (web_search_route_notice), so the cases that stage one state the route.
def _state_the_default_route(monkeypatch):
    monkeypatch.setattr(net_diagnostics, "has_default_route", lambda *a, **k: True)


@pytest.mark.parametrize("opening", OPENINGS)
@pytest.mark.parametrize("request_sentence", REQUESTS)
@pytest.mark.parametrize("framing, word", NEGATED_FRAMINGS)
def test_a_dropped_framing_that_holds_a_negator_does_not_stop_the_search(h, framing, word, request_sentence,
                                                                          opening):
    text = f"{opening}{framing}. {request_sentence}"
    assert word in framing
    result, leaving = _route(h, text)
    assert result.source == "explicit_web_search", result
    assert leaving == THE_SEARCH, (leaving, result.text)


def test_the_exempt_sentences_are_exactly_these():
    parts = (("have no idea", "do not know", "don't know", "don't understand"), ("it", "that", "this"), ("is", "means"))
    assert router._NOT_UNDERSTOOD_FRAMING == r"i (?:{}) what (?:{}) (?:{})".format(*map("|".join, parts))
    assert set(EXEMPT_SENTENCES) == {f"I {a} what {b} {c}" for a in parts[0] for b in parts[1] for c in parts[2]}
    assert len(EXEMPT_SENTENCES) == 24


@pytest.mark.parametrize("sentence", EXEMPT_SENTENCES)
def test_an_exempt_sentence_is_never_part_of_what_is_sent(h, sentence):
    result, leaving = _route(h, f"{sentence}. Search the web for {SUBJECT}")
    assert leaving == THE_SEARCH, (leaving, result.text)


@pytest.mark.parametrize("sentence", NEXT_TO_THEM)
def test_a_sentence_next_to_the_exempt_ones_holds_the_search(h, sentence, monkeypatch):
    _state_the_default_route(monkeypatch)
    result, leaving = _route(h, f"{sentence}. Search the web for {SUBJECT}")
    assert leaving == [], (leaving, result.text)


@pytest.mark.parametrize("sentence", EXEMPT_SENTENCES[:1])
@pytest.mark.parametrize("limit", ("only from official sites", "unless it costs money", "but keep my name private"))
def test_a_limit_after_an_exempt_sentence_is_still_read(h, sentence, limit, monkeypatch):
    _state_the_default_route(monkeypatch)
    result, leaving = _route(h, f"{sentence}. Search the web for {SUBJECT} {limit}")
    assert leaving == [], (leaving, result.text)


def test_a_negated_clause_of_the_request_sentence_holds_it_and_its_yes_sends_exactly_the_query(h, monkeypatch):
    _state_the_default_route(monkeypatch)
    result, leaving = _route(h, f"I have no idea what that is. Search the web for {SUBJECT}, "
                                "nothing should leave this machine")
    assert leaving == [], leaving
    assert result.text.startswith(f'I have not searched the web yet: a search sends "{SUBJECT}"'), result.text
    assert '("nothing should leave this machine")' in result.text, result.text
    assert _route(h, "yes", fresh=False)[1] == THE_SEARCH


@pytest.mark.parametrize("text, clause", READ_AS_TYPED)
def test_words_outside_the_dropped_framing_hold_the_search_and_the_offer_names_them(h, text, clause, monkeypatch):
    _state_the_default_route(monkeypatch)
    result, leaving = _route(h, text)
    assert leaving == [], (leaving, result.text)
    assert f'I have not searched the web yet: a search sends "{SUBJECT}"' in result.text, result.text
    assert f'("{clause}")' in result.text, result.text
    assert _route(h, "yes", fresh=False)[1] == THE_SEARCH


def test_the_bare_search_still_sends(h):
    _result, leaving = _route(h, f"Search the web for {SUBJECT}")
    assert leaving == THE_SEARCH, leaving


@pytest.mark.parametrize("text, framing", [
    (f"Hmm. I have no idea what that is. Search the web for {SUBJECT}", "Hmm. I have no idea what that is. "),
    (f"Ok, I don't know what that means. Look up {SUBJECT}", "Ok, I don't know what that means. "),
    (f"Thanks! I do not know what this is. Can you search the web for {SUBJECT}",
     "Thanks! I do not know what this is. "),
    (f"Search the web for {SUBJECT}", ""),
    (f"I dont know what that means. Search the web for {SUBJECT}", None),
    (f"I have no idea what that is. Do not send anything off this machine. Search the web for {SUBJECT}", None),
    (f"I don't want this to leave the machine. Search the web for {SUBJECT}", None),
])
def test_the_framing_is_the_closed_lists_sentences_as_typed(text, framing):
    """The skip's extent, read whole: the sentences before the request when each
    is one of the closed list's framings, "" when no request sentence follows
    another, None when a sentence before it is not one (nothing is dropped)."""
    assert router._web_request_framing(text) == framing


@pytest.mark.parametrize("text, request_text", [
    (f"hmm. i have no idea what that is. search the web for {SUBJECT}", f"search the web for {SUBJECT}"),
    (f"please can you search the web for {SUBJECT}", f"search the web for {SUBJECT}"),
    (f"i don't want this sent. search the web for {SUBJECT}", f"i don't want this sent. search the web for {SUBJECT}"),
    (f"search the web for {SUBJECT}", f"search the web for {SUBJECT}"),
])
def test_the_search_drops_what_it_dropped_before(text, request_text):
    assert router._web_request_text(text) == request_text
