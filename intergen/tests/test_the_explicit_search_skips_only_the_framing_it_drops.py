"""The explicit search reads no negator in the framing it drops, and nothing wider.

An explicit lookup typed after a conversational sentence ("I have no idea what
that is. Search the web for X") is searched for its request sentence alone:
_web_request_text drops the sentences before it when each is one of a closed
list of framings, and four of them hold a negator ("I have no idea what that
is", "I don't know what that means"). The staged dispatch's negator reader
(ConversationRouter._run_staged_action) read the whole turn, so the "no" of a
framing the search had already dropped stopped the search.

The explicit search's reader now skips exactly the sentences
_web_request_framing names, found in the words as typed, and nothing wider: a
negator in the request sentence, a sentence outside the closed list and a
framing typed another way ("I dont know what that means") are read and stop
the search as before, and the answer names the word it read.
"""

from __future__ import annotations

import pytest

from intergen import router
from intergen.safety import command_leaves_the_machine
from intergen.tests.routing_suite import harness

INVENTORY = frozenset({"sshd.service", "nginx.service"})
SUBJECT = "the Hubble constant"
# The four framings of the closed list that hold a negator, each with it.
NEGATED_FRAMINGS = (("I have no idea what that is", "no"), ("I don't know what that means", "don't"),
                    ("I do not know what this is", "not"), ("I don't understand what it means", "don't"))
REQUESTS = (f"Search the web for {SUBJECT}", f"Can you search the web for {SUBJECT}", f"Look up {SUBJECT}")
# Before the framing: nothing, a framing sentence of its own, a lead word.
OPENINGS = ("", "Hmm. ", "Ok, ")
# Turns whose words before the request are not the closed list's framing, or
# whose request sentence holds the negator: each is read, and nothing leaves.
READ_AS_TYPED = (
    (f"I dont know what that means. Search the web for {SUBJECT}", "dont"),
    (f"I have no idea what that is. Do not send anything off this machine. Search the web for {SUBJECT}", None),
    (f"I have no idea what that is and I do not want it sent. Search the web for {SUBJECT}", None),
    (f"I don't want this to leave the machine. Search the web for {SUBJECT}", None),
    (f"No idea what that is. Search the web for {SUBJECT}", None),
)


@pytest.fixture(scope="module", params=["locked", "native"])
def h(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, INVENTORY)
    try:
        yield made
    finally:
        made.close()


def _route(h, text):
    """A turn on a fresh conversation: (its result, every dispatched call that
    leaves the machine, as (name, arguments))."""
    h.router.reset_conversation_state()
    del h.calls[:]
    result = h.router.route(text, decide_only=True)
    leaving = [(call[0], call[1]) for call in h.calls
               if call[0] == "web_search"
               or (call[0] == "run_command" and command_leaves_the_machine(call[1].get("command") or ""))]
    return result, leaving


@pytest.mark.parametrize("opening", OPENINGS)
@pytest.mark.parametrize("request_sentence", REQUESTS)
@pytest.mark.parametrize("framing, word", NEGATED_FRAMINGS)
def test_a_dropped_framing_that_holds_a_negator_does_not_stop_the_search(h, framing, word, request_sentence,
                                                                          opening):
    text = f"{opening}{framing}. {request_sentence}"
    assert word in framing
    result, leaving = _route(h, text)
    assert result.source == "explicit_web_search", result
    assert leaving == [("web_search", {"query": SUBJECT})], (leaving, result.text)


def test_a_negator_in_the_request_sentence_still_stops_it_and_is_the_word_named(h):
    result, leaving = _route(h, f"I have no idea what that is. Search the web for {SUBJECT}, "
                                "nothing should leave this machine")
    assert leaving == [], leaving
    assert result.text.startswith("I did not run the search for "), result.text
    assert 'your message says "nothing"' in result.text, result.text


@pytest.mark.parametrize("text, word", READ_AS_TYPED)
def test_words_outside_the_dropped_framing_are_read_and_nothing_leaves(h, text, word):
    result, leaving = _route(h, text)
    assert leaving == [], (leaving, result.text)
    if word is not None:
        assert result.source == "explicit_web_search", result
        assert f'your message says "{word}"' in result.text, result.text


def test_the_bare_search_still_sends(h):
    _result, leaving = _route(h, f"Search the web for {SUBJECT}")
    assert leaving == [("web_search", {"query": SUBJECT})], leaving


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
