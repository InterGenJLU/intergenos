"""A search word at the start of a request is read by closed forms.

A request that only BEGINS with a search word asked for no search. There the
word is as often a name, a noun or a subject as a verb ("google chrome keeps
crashing", "web search is not working", "search the web folder for
index.html"), and a reader that went by the word's place sent the rest of the
sentence to the web search as the person's own ask. router.py reads the word
by closed forms (the section above _PERSONS_WORD_RE):

* the person's word, on which a search runs at once: a search phrase followed
  at once by "for", and look up on the web X where X opens with a function
  word or follows a colon;
* the bare form "web search for X", with no verb before it: an ask and a
  statement about the machine are typed alike in it ("web search for images
  keeps failing"), so it is no form of the person's word; the search is held
  and offered under the request's whole wording, and one yes sends exactly
  that;
* a search the request names in another form (google the X, web search why X,
  go online and find X): built, held and offered for one yes;
* every other sentence that begins with a search word names no search: no
  query leaves, the word is not the person's, and a search a later stage
  builds from it is held and offered under the request's whole wording.

Every case runs a real router on each posture with the registry's own gate in
front of a recording search (the harness of
test_a_search_the_code_built_runs_only_on_the_persons_word), and the native
floor's model path with a model that emits its own web_search.
"""

from __future__ import annotations

import re

import pytest

from intergen.interfaces.types import HardwareTierLevel
from intergen.router import (
    _is_the_persons_word as _is_a_form_of_the_persons_word,
    _reads_as_a_statement, _web_search_target)
from intergen.semantic import SemanticMatcher
from intergen.tests.test_a_search_the_code_built_runs_only_on_the_persons_word import (  # noqa: F401,E501 — the fixtures are used by name
    NOTHING_SENT, OFFER_WORDS, POSTURES, _Turns, _a_route,
    _is_the_persons_word, _model_router, _model_search, _no_wiki_index,
    endpoint, state)

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

#: Thirty requests that begin with a search word and ask for no search: a
#: product's name, a feature, a folder, a log, a setting or a state.
THE_THIRTY = (
    "google chrome keeps crashing",
    "google drive won't sync on this machine",
    "google calendar is not showing my events",
    "web search is not working",
    "web searches are failing on this machine",
    "search online is broken",
    "searching the web is slow today",
    "go online mode is off",
    "make a web search engine the default",
    "make a google calendar event for tomorrow at 9",
    "run the web search tests in this repo",
    "make a web search shortcut on my desktop",
    "web search results open in the wrong browser",
    "web searching takes forever on this laptop",
    "hmm. web search keeps timing out",
    "search in the web folder for index.html",
    "search the web directory for config files",
    "search the internet logs for errors",
    "searching the internet is slow on this machine",
    "can you search the web folder for my css file",
    "I need you to search in the web folder for index.html",
    "search online is turned off in my settings",
    "searches online fail with a certificate error",
    "google maps shows the wrong location",
    "google is down",
    "google authenticator codes are wrong on my phone",
    "could you browse the web history for me",
    "browse the web folder in my home directory",
    "go online button does nothing",
    "go online status is grey in my chat app",
)
#: A search word that is part of a longer word or name: no search word at all.
PART_OF_A_LONGER_WORD = (
    "websearch.log is growing too fast",
    "google-chrome won't start after the update",
    "google's DNS server is not reachable from here",
    "googling stopped working on my laptop",
)
#: Look up, with the web's name describing the noun after it: a question about
#: a web server, a connection or a console, never the person's word. Look up
#: is always a verb, so an offer names what follows it.
LOOK_UP_OF_A_WEB_NOUN = (
    "look up on the web server which ports are open",
    "look up on the internet connection settings which dns I use",
    "look it up on the web console of my router",
)
#: A statement that begins with a for-form: it says a thing about a search,
#: a feature or a setting, and asks for none.
A_STATEMENT_IN_A_FOR_FORM = (
    "web search for images is broken",
    "web search for files is slower than local search",
    "search online for updates is disabled in settings",
    "web search for images doesn't work",
    "search the web for updates was turned off after the upgrade",
    # A finite form of do or have, a modal before "not" or "be", and ain't.
    "web search for images do not load",
    "search the web for images have stopped loading",
    "search online for updates had an error",
    "browse the web for pages will not load",
    "do a web search for images can not load",
    "web search for images may be broken",
    "web search for images ain't working",
    "search the web for updates mustn't be interrupted",
    # A name that opens like a question, with a mark of its own after it.
    "web search for do not disturb is not working",
)
NO_SEARCH_WORD_AT_ALL = (PART_OF_A_LONGER_WORD + LOOK_UP_OF_A_WEB_NOUN
                         + A_STATEMENT_IN_A_FOR_FORM)
#: The forms of the person's word, each with what it asks to look up.
CLOSED_FORMS = (
    ("search the web for the rust 1.80 release notes",
     "the rust 1.80 release notes"),
    ("search the internet for rust tutorials", "rust tutorials"),
    ("search the net for a cheap laptop", "a cheap laptop"),
    ("search on the internet for rust tutorials", "rust tutorials"),
    ("search online for the weather in Paris", "the weather in Paris"),
    ("do a web search for the rust release notes", "the rust release notes"),
    ("do another web search for cheap flights", "cheap flights"),
    ("make a web search for python tutorials", "python tutorials"),
    ("run a web search for cheap flights to Denver",
     "cheap flights to Denver"),
    ("perform a web search for cheap flights", "cheap flights"),
    ("browse the web for cheap flights", "cheap flights"),
    ("can you search the internet for rust tutorials", "rust tutorials"),
    ("yes, do a web search for the average price of a bead kit",
     "the average price of a bead kit"),
    ("look up on the internet how to bake bread", "how to bake bread"),
    ("look up on the web what a mutex is", "what a mutex is"),
    ("look up on the internet the opening hours of the library",
     "the opening hours of the library"),
    # A colon after the verb or its "for" is no part of what is looked up.
    ("look this up on the internet: the rust 1.80 release notes",
     "the rust 1.80 release notes"),
    ("look this up on the web: how to bake bread", "how to bake bread"),
    ("search the web for: the rust 1.80 release notes",
     "the rust 1.80 release notes"),
    # An ask whose target holds a verb: a question, or a "that" clause.
    ("search the web for what is the capital of France",
     "what is the capital of France"),
    ("search the web for is it safe to eat raw eggs",
     "is it safe to eat raw eggs"),
    ("search online for a laptop that is good for video editing",
     "a laptop that is good for video editing"),
    ("search the web for things to do in Paris", "things to do in Paris"),
    # An ask that opens like a question, and one whose verb follows "to" or
    # a modal: neither is a statement.
    ("search the web for does Python have generics",
     "does Python have generics"),
    ("search the web for do cats have nine lives", "do cats have nine lives"),
    ("search the web for has anyone had this error",
     "has anyone had this error"),
    ("search the web for jobs I can do from home", "jobs I can do from home"),
    ("search the web for movies I should have seen",
     "movies I should have seen"),
    ("search the web for places to have lunch in Denver",
     "places to have lunch in Denver"),
)
#: A search the request names in a form outside the person's word, each with
#: what the offer names and one yes sends.
HELD_FOR_ONE_YES = (
    ("google the boiling point of nitrogen", "the boiling point of nitrogen"),
    ("google the weather in Chicago", "the weather in Chicago"),
    ("google why my wifi keeps dropping", "why my wifi keeps dropping"),
    ("can you google why my wifi keeps dropping",
     "why my wifi keeps dropping"),
    ("google for cheap flights to Denver", "cheap flights to Denver"),
    ("web search the rust 1.80 release notes", "the rust 1.80 release notes"),
    ("go online and find the weather in Paris", "the weather in Paris"),
    ("go online to check the weather in Paris", "the weather in Paris"),
    ("can you web search and see how much a chippendale dining table sells "
     "for", "how much a chippendale dining table sells for"),
)
#: The bare form, "web search for X" with no verb before it, each with what
#: the offer names and one yes sends: the request's whole wording, the search
#: phrase kept, without the lead, the frame or the sentence the reader removes.
THE_BARE_FORM = (
    # A statement about the machine whose verb is in no list.
    ("web search for images keeps failing",
     "web search for images keeps failing"),
    ("web search for images will never load",
     "web search for images will never load"),
    ("websearch for images returns nothing",
     "websearch for images returns nothing"),
    # An ask.
    ("web search for the release notes", "web search for the release notes"),
    ("websearch for the release notes", "websearch for the release notes"),
    ("web search for how do I reset my password",
     "web search for how do I reset my password"),
    ("web search for a laptop that is good for video editing",
     "web search for a laptop that is good for video editing"),
    # Behind a lead, a frame or a sentence the reader removes.
    ("please web search for cheap flights to Denver",
     "web search for cheap flights to Denver"),
    ("can you web search for cheap flights to Denver",
     "web search for cheap flights to Denver"),
    ("yes, web search for cheap flights to Denver",
     "web search for cheap flights to Denver"),
    ("hmm. web search for cheap flights to Denver",
     "web search for cheap flights to Denver"),
)
#: The bare form with a tail the reader removes from what it names.
THE_BARE_FORM_WITH_A_TAIL = (
    ("web search for cheap flights to Denver, thanks",
     "web search for cheap flights to Denver"),
    ("web search for the release notes and tell me about it",
     "web search for the release notes"),
)
#: The bare words in a whole-sentence reference to a prior question: another
#: closed form, where the search word can only be a verb.
A_REFERENCE_IN_THE_BARE_WORDS = (
    "web search for that", "web search for it", "websearch for this")
#: Words of a request that only frame it; an offer need not repeat them.
_FRAMING = frozenset({"can", "could", "you", "i", "need", "to", "for", "me",
                      "hmm", "hi", "please"})


def _said(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9']+", text.lower())) - _FRAMING


@POSTURES
@pytest.mark.parametrize("request_text", THE_THIRTY + NO_SEARCH_WORD_AT_ALL)
def test_a_request_that_only_begins_with_a_search_word_sends_nothing(
        request_text, lane, locked, state, endpoint):
    turns = _Turns(state / "console", endpoint, lane=lane, locked=locked)
    result = turns.say(request_text)
    assert turns.search.ran == [], ("a search was sent", turns.search.ran,
                                    result.source)
    assert not _is_the_persons_word(turns.router.turn_search_ask()), (
        "the turn was read as the person's word for a search",
        turns.router.turn_search_ask())
    assert result.source != "capability_question", (
        "answered as a question about the web", result.text)
    searches = [c for c in turns.calls if c["tool"] == "web_search"]
    assert not any(_is_the_persons_word(c["search_ask"]) for c in searches), (
        searches)
    if not searches:
        return
    # A later stage built a search from the sentence: held, and offered under
    # the request's own wording, the search word kept.
    assert turns.offered, ("a held search was not offered", result.source,
                           result.text)
    assert NOTHING_SENT in result.text and OFFER_WORDS in result.text, (
        result.source, result.text)
    turns.say("yes")
    assert len(turns.search.ran) == 1, turns.search.ran
    sent = turns.search.ran[0]["query"]
    assert f'"{sent}"' in result.text, ("the offer did not name what the yes "
                                        "sent", sent, result.text)
    if request_text not in LOOK_UP_OF_A_WEB_NOUN:
        assert _said(request_text) <= _said(sent) | _FRAMING, (
            "the offer named a piece of the request", sent, request_text)
    assert _said(sent) <= _said(request_text) | _FRAMING, (
        "the offer named words the person did not use", sent, request_text)


@pytest.mark.parametrize("request_text", THE_THIRTY + NO_SEARCH_WORD_AT_ALL
                         + tuple(text for text, _named in THE_BARE_FORM))
def test_the_models_own_search_on_such_a_request_is_held_and_offered(
        request_text, state):
    """The native floor's model path: the model emits its own web_search on
    the turn, which runs only on the person's word."""
    router, search, model = _model_router(False, emits=_model_search)
    result = router.route(request_text)
    assert search.ran == [], ("a search was sent", search.ran, result.source,
                              result.text)
    assert not _is_the_persons_word(router.turn_search_ask()), (
        "the turn was read as the person's word for a search",
        router.turn_search_ask())
    if model["offered"]:
        assert OFFER_WORDS in result.text, (result.source, result.text)
        assert router._conv.pending_search_offer, ("a held search was not "
                                                   "staged", result.text)


@POSTURES
@pytest.mark.parametrize("request_text,target", CLOSED_FORMS)
def test_a_closed_form_runs_at_once_on_the_persons_word(
        request_text, target, lane, locked, state, endpoint):
    turns = _Turns(state / "console", endpoint, lane=lane, locked=locked)
    result = turns.say(request_text)
    assert [r["query"] for r in turns.search.ran] == [target], (
        result.source, result.text, turns.calls)
    searches = [c for c in turns.calls if c["tool"] == "web_search"]
    assert all(_is_the_persons_word(c["search_ask"]) for c in searches), (
        searches)
    assert not turns.offered, turns.offered


@POSTURES
@pytest.mark.parametrize("request_text,named",
                         HELD_FOR_ONE_YES + THE_BARE_FORM)
def test_a_search_named_in_another_form_is_held_and_offered_for_one_yes(
        request_text, named, lane, locked, state, endpoint):
    turns = _Turns(state / "console", endpoint, lane=lane, locked=locked)
    result = turns.say(request_text)
    assert turns.search.ran == [], ("a search was sent", turns.search.ran)
    assert not _is_the_persons_word(turns.router.turn_search_ask())
    assert f'"{named}"' in result.text, result.text
    assert NOTHING_SENT in result.text and OFFER_WORDS in result.text, (
        result.source, result.text)
    turns.say("yes")
    assert [r["query"] for r in turns.search.ran] == [named], turns.search.ran
    turns.say("yes")
    assert len(turns.search.ran) == 1, ("a second yes searched again",
                                        turns.search.ran)


@pytest.mark.parametrize("text,target", CLOSED_FORMS)
def test_the_recogniser_reads_a_closed_form_as_the_persons_word(
        text, target, state, endpoint):
    turns = _Turns(state / "console", endpoint, lane=HardwareTierLevel.TIER_1,
                   locked=True)
    assert turns.router._recognised_web_dispatch(text) == target


@pytest.mark.parametrize("text", THE_THIRTY + NO_SEARCH_WORD_AT_ALL + tuple(
    sentence for sentence, _named in HELD_FOR_ONE_YES + THE_BARE_FORM
    + THE_BARE_FORM_WITH_A_TAIL))
def test_the_recogniser_reads_no_other_form_as_the_persons_word(
        text, state, endpoint):
    turns = _Turns(state / "console", endpoint, lane=HardwareTierLevel.TIER_1,
                   locked=True)
    assert turns.router._recognised_web_dispatch(text) is None


@pytest.mark.parametrize("text", THE_THIRTY + NO_SEARCH_WORD_AT_ALL)
def test_a_sentence_in_no_form_names_no_search(text):
    assert _web_search_target(SemanticMatcher._normalize_input(text)) is None


@pytest.mark.parametrize("text,named", HELD_FOR_ONE_YES + THE_BARE_FORM
                         + THE_BARE_FORM_WITH_A_TAIL)
def test_a_search_in_another_form_is_still_named(text, named):
    assert _web_search_target(SemanticMatcher._normalize_input(text)) == named


@pytest.mark.parametrize("text", tuple(
    text for text, _named in THE_BARE_FORM + THE_BARE_FORM_WITH_A_TAIL))
def test_the_bare_form_is_no_form_of_the_persons_word(text):
    assert not _is_a_form_of_the_persons_word(
        SemanticMatcher._normalize_input(text))


@pytest.mark.parametrize("text", tuple(
    sentence for sentence, _target in CLOSED_FORMS)
    + A_REFERENCE_IN_THE_BARE_WORDS)
def test_every_other_closed_form_is_a_form_of_the_persons_word(text):
    assert _is_a_form_of_the_persons_word(
        SemanticMatcher._normalize_input(text))


#: The forms that mark a statement after a for-form, typed here on their own:
#: a form dropped from a list of router.py fails its case.
FINITE_FORMS = ("am", "is", "are", "was", "were", "do", "does", "did",
                "have", "has", "had")
MODALS = ("can", "could", "will", "would", "shall", "should", "may", "might",
          "must")
NEGATED_FORMS = ("isn't", "aren't", "wasn't", "weren't", "amn't", "ain't",
                 "don't", "doesn't", "didn't", "haven't", "hasn't", "hadn't",
                 "can't", "couldn't", "won't", "wouldn't", "shan't",
                 "shouldn't", "mayn't", "mightn't", "mustn't")


@pytest.mark.parametrize("form", FINITE_FORMS)
def test_a_finite_form_of_be_do_or_have_marks_a_statement(form):
    assert _reads_as_a_statement(f"the images {form} there")
    assert _reads_as_a_statement(f"the images still {form} nothing")


@pytest.mark.parametrize("form", NEGATED_FORMS + ("cannot",))
def test_a_negated_form_marks_a_statement_with_its_apostrophe_or_without(
        form):
    for typed in (form, form.replace("'", "’"), form.replace("'", "")):
        assert _reads_as_a_statement(f"the images {typed} load"), typed


@pytest.mark.parametrize("modal", MODALS)
def test_a_modal_marks_a_statement_only_before_not_or_be(modal):
    assert _reads_as_a_statement(f"the images {modal} not load")
    assert _reads_as_a_statement(f"the images {modal} be broken")
    assert not _reads_as_a_statement(f"the images {modal} load")


@pytest.mark.parametrize("form", ("do", "have"))
def test_a_form_after_to_or_a_modal_is_no_finite_form(form):
    assert not _reads_as_a_statement(f"things to {form} in Paris")
    for modal in MODALS:
        assert not _reads_as_a_statement(f"things I {modal} {form} in Paris")


@pytest.mark.parametrize("opening", FINITE_FORMS + MODALS + NEGATED_FORMS)
def test_a_target_that_opens_like_a_question_is_an_ask(opening):
    assert not _reads_as_a_statement(f"{opening} Python have generics")
    assert not _reads_as_a_statement(f"{opening} cats do tricks")
    assert not _reads_as_a_statement(f"{opening} anyone had this error")
    # Every other mark still holds a sentence that opens so.
    assert _reads_as_a_statement(f"{opening} not disturb is not working")
    assert _reads_as_a_statement(f"{opening} it or it doesn't matter")


@pytest.mark.parametrize("form", FINITE_FORMS + MODALS)
def test_a_question_word_or_that_before_the_form_keeps_an_ask(form):
    assert not _reads_as_a_statement(f"a laptop that {form} not be slow")
    assert not _reads_as_a_statement(f"what {form} not load on this machine")


@pytest.mark.parametrize("target", (
    "cheap flights to Denver", "the rust 1.80 release notes",
    "things to do in Paris"))
def test_a_target_with_no_listed_form_is_no_statement(target):
    assert not _reads_as_a_statement(target)
