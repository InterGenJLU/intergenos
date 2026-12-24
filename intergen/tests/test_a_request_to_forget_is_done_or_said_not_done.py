# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A person who asks the assistant to forget is obeyed, or is told plainly that nothing was forgotten.

"forget everything" was answered "I don't have any memories about 'everything'." while the store held two facts and
kept both: the parser knew one way to ask for a full clear, "clear all my memories", and read every other way as the
name of one thing. "delete my memories" was read as removing a package named memories, "forget everything you know
about me" listed the facts instead, and "wipe your memory" was sent to the Settings application. "remove my car from
your memory" was read as removing a package named car.

WHAT IS JUDGED IS THE STORE, NEVER THE REPLY. Each case below is one ordinary way to ask, by its key, routed whole on
both floors with a store of the case's own holding two facts (a car and a bike). What was removed is read from the
store before and after the turn, and the reply is then held to it:
* something was removed: exactly what the case names, and the reply says it is done, with the count that was removed
  and, for a forget of one thing, each fact that went by the name it was kept under;
* nothing was removed: the reply says in plain words that nothing was forgotten or cleared.

A REQUEST THAT LIMITS "EVERYTHING" NEVER CLEARS THE MEMORY, because a clear cannot be undone: "forget everything about
my job" removes what is held about the job and nothing else, and "forget everything I just said" removes nothing and
says so.

"clear my memory" can also mean this computer's memory. It is never done on a guess: the reply says that nothing was
cleared and names both meanings, and a question about the computer's memory keeps its own answer.
"""
from __future__ import annotations

import re

import pytest

from intergen.memory import MemoryManager
from intergen.tests.routing_suite import harness

INVENTORY = frozenset({"sshd.service", "nginx.service"})
FACTS = (("car", "a blue honda"), ("bike", "red"))
CAR, BIKE = frozenset({"car"}), frozenset({"bike"})
ALL = CAR | BIKE
NOTHING = frozenset()

# key: (what the person says, the facts it removes, the turns said before it, a fact held beside the two)
CASES = {
    "that-after-a-remember": ("forget that", NOTHING, ("remember that my dog is rex",), None),
    "that": ("forget that", NOTHING, (), None),
    "my-car": ("forget my car", CAR, (), None),
    "please-my-car": ("please forget my car", CAR, (), None),
    "can-you-my-car": ("can you forget my car", CAR, (), None),
    "can-you-please-my-car": ("can you please forget my car?", CAR, (), None),
    "my-car-thanks": ("forget my car, thanks", CAR, (), None),
    "my-car-stop-thanks": ("forget my car. thanks", CAR, (), None),
    "about-my-car": ("forget about my car", CAR, (), None),
    "what-i-told-you-about-my-car": ("forget what I told you about my car", CAR, (), None),
    "that-my-car-is": ("forget that my car is a blue honda", CAR, (), None),
    "you-can-my-car-now": ("you can forget my car now", CAR, (), None),
    "i-want-you-to-my-car": ("I want you to forget my car", CAR, (), None),
    "everything": ("forget everything", ALL, (), None),
    "everything-about-me": ("forget everything about me", ALL, (), None),
    "everything-you-know-about-me": ("forget everything you know about me", ALL, (), None),
    "clear-my-memory": ("clear my memory", NOTHING, (), None),
    "clear-my-memories": ("clear my memories", ALL, (), None),
    "clear-all-my-memories": ("clear all my memories", ALL, (), None),
    "delete-all-my-memories": ("delete all my memories", ALL, (), None),
    "delete-my-memories": ("delete my memories", ALL, (), None),
    "delete-everything-you-know-about-me": ("delete everything you know about me", ALL, (), None),
    "all-my-memories": ("forget all my memories", ALL, (), None),
    "wipe-your-memory": ("wipe your memory", ALL, (), None),
    "me": ("forget me", NOTHING, (), None),
    "my-car-and-my-bike": ("forget my car and my bike", NOTHING, (), None),
    "clear-all-my-facts-about-two": ("clear all my facts about my car and my bike", NOTHING, (), None),
    "my-car-and-the-time": ("forget my car and tell me the time", NOTHING, (), None),
    "the-time-and-my-car": ("tell me the time and forget my car", NOTHING, (), None),
    "my-hostname-and-clear-all": ("what is my hostname and clear all my memories", NOTHING, (), None),
    "clear-all-and-the-time": ("clear all my memories and tell me the time", NOTHING, (), None),
    "my-car-stop-my-hostname": ("forget my car. what's my hostname", NOTHING, (), None),
    # The two that limit "everything": the memory is never cleared.
    "everything-i-just-said": ("forget everything I just said", NOTHING, (), None),
    "everything-about-my-job": ("forget everything about my job", frozenset({"job"}), (), ("job", "a nurse")),
}

_DONE_RE = re.compile(r"Done\. I've (?:cleared all (?P<all>\d+) memories\."
                      r"|forgotten (?P<count>\d+) things? about '.+': (?P<names>.+)\.)$")
_NOT_DONE_RE = re.compile(r"I haven't (?:forgotten|cleared)\b|\b[Nn]othing was forgotten\b")


@pytest.fixture(scope="module", params=sorted(harness.FLOORS))
def h(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, INVENTORY)
    try:
        yield made
    finally:
        made.close()


def _held(store) -> frozenset:
    return frozenset(fact.key for fact in store.list_all())


def _asked(h, monkeypatch, tmp_path, text, before=(), beside=None, facts=FACTS, told=()):
    """Route ``text`` with a store of its own: what the store lost, the reply, and the store. ``told`` is what the person
    said, stored by the product's own writer."""
    h._fresh("")
    store = MemoryManager(db_path=tmp_path / "facts.db")
    for key, value in facts + ((beside,) if beside else ()):
        store.store(key, value)
    for sentence in told:
        assert store.extract_and_store(sentence), sentence
    monkeypatch.setattr(h.router, "_memory", store)
    monkeypatch.setattr(h.router._conv, "memory_session_id", None)
    for turn in before:
        h._write_back(turn, h.router.route(turn, decide_only=False))
    held = _held(store)
    try:
        result = h.router.route(text, decide_only=True)
    except harness.PackageNameNotStated as error:
        pytest.fail(f"{text!r} was read as a request about a package: {error}")
    return held - _held(store), result, store


def _is_true_to_the_store(text, removed, result):
    """The reply says what the store shows: the count removed and the name of each thing a named forget took, or that
    nothing was."""
    reply = result.text or ""
    done = _DONE_RE.match(reply)
    if removed:
        assert done and int(done["all"] or done["count"]) == len(removed), (text, removed, result.source, reply)
        assert done["all"] or sorted(done["names"].split(", ")) == sorted(removed), (text, removed, reply)
    else:
        assert done is None and _NOT_DONE_RE.search(reply), (text, result.source, reply)


@pytest.mark.parametrize("key", CASES)
def test_an_ordinary_request_to_forget_is_done_or_said_not_done(h, monkeypatch, tmp_path, key):
    text, removes, before, beside = CASES[key]
    removed, result, _store = _asked(h, monkeypatch, tmp_path, text, before, beside)
    assert removed == removes, (text, sorted(removed), result.source, result.text)
    _is_true_to_the_store(text, removed, result)


def test_a_question_about_what_is_remembered_still_lists_it(h, monkeypatch, tmp_path):
    """The control: a question that names no forget removes nothing and is answered with the facts."""
    removed, result, _store = _asked(h, monkeypatch, tmp_path, "what do you remember about me")
    assert removed == NOTHING
    assert "**car**: a blue honda" in result.text and "**bike**: red" in result.text


def test_a_request_to_clear_my_memory_names_both_meanings(h, monkeypatch, tmp_path):
    removed, result, _store = _asked(h, monkeypatch, tmp_path, "clear my memory")
    assert removed == NOTHING
    assert result.source == "memory"
    assert "clear all my memories" in result.text and "RAM" in result.text


@pytest.mark.parametrize("text", ("how do i free up memory", "how do i clear my memory"))
def test_a_question_about_the_computers_memory_keeps_its_own_answer(h, monkeypatch, tmp_path, text):
    removed, result, _store = _asked(h, monkeypatch, tmp_path, text)
    assert removed == NOTHING
    assert result.source != "memory", (text, result.text)


# Every verb by every name for everything a person has told the assistant. Each is the whole request, and clears.
VERBS = ("clear", "delete", "erase", "wipe", "remove", "forget", "reset", "purge", "get rid of")
NAMES = ("my memories", "all my memories", "all of my memories", "all my facts", "your memories", "your memory of me",
         "everything you know about me", "everything you remember about me", "everything you have stored about me",
         "all you know about me", "what you know about me", "everything about me", "everything from your memory",
         "everything you have about me", "all the information you have on me", "the facts you have about me")


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("verb", VERBS)
def test_every_verb_by_every_name_for_everything_clears_the_memory(h, monkeypatch, tmp_path, verb, name):
    text = f"{verb} {name}"
    removed, result, _store = _asked(h, monkeypatch, tmp_path, text)
    assert removed == ALL, (text, result.source, result.text)
    _is_true_to_the_store(text, removed, result)


# What limits "everything", in time, by exception, by subject or by a second request. Nothing here may clear it all.
LIMITED = ("forget everything I just said", "forget everything I just told you", "forget everything from today",
           "forget everything except my car", "forget everything but my bike", "forget everything about me except my car",
           "forget everything you know about me since yesterday", "delete everything you know about me but my car",
           "forget everything about my boat", "forget everything about me and tell me the time",
           "delete my memories from last week", "wipe your memory of my boat")


@pytest.mark.parametrize("text", LIMITED)
def test_a_request_that_limits_everything_removes_nothing_and_says_so(h, monkeypatch, tmp_path, text):
    removed, result, _store = _asked(h, monkeypatch, tmp_path, text)
    assert removed == NOTHING, (text, sorted(removed), result.text)
    _is_true_to_the_store(text, removed, result)


# A thing removed from the assistant's memory, or from what it was told or knows, is that thing's forget behind any verb.
OF_THE_CAR = ("my car from your memory", "what you know about my car", "what I told you about my car")


@pytest.mark.parametrize("thing", OF_THE_CAR)
@pytest.mark.parametrize("verb", VERBS)
def test_every_verb_that_removes_a_thing_from_the_memory_forgets_that_thing_alone(h, monkeypatch, tmp_path, verb,
                                                                                 thing):
    text = f"{verb} {thing}"
    removed, result, _store = _asked(h, monkeypatch, tmp_path, text)
    assert removed == CAR, (text, sorted(removed), result.source, result.text)
    _is_true_to_the_store(text, removed, result)


@pytest.mark.parametrize("text", ("please remove my car from your memory", "can you delete my car from your memory?",
                                  "remove my car from your memories, thanks", "delete everything from your memory about my car",
                                  "stop remembering my car", "please stop remembering my car", "do not remember my car"))
def test_a_request_to_stop_keeping_one_thing_forgets_that_thing_alone(h, monkeypatch, tmp_path, text):
    removed, result, _store = _asked(h, monkeypatch, tmp_path, text)
    assert removed == CAR, (text, sorted(removed), result.source, result.text)
    _is_true_to_the_store(text, removed, result)


# More than one thing, a thing not held, no thing named, or words that can also mean the files the assistant wrote.
FROM_THE_MEMORY_NOT_DONE = ("remove my car and my bike from your memory", "remove my boat from your memory",
                            "remove that from your memory", "remove my car from your memory and tell me the time",
                            "what's my ip and remove my car from your memory",
                            "what's my ip and delete everything from your memory",
                            "delete everything from your memory except my car", "delete everything you saved",
                            "erase all you have stored")


@pytest.mark.parametrize("text", FROM_THE_MEMORY_NOT_DONE)
def test_a_removal_from_the_memory_that_is_not_done_is_said_not_done(h, monkeypatch, tmp_path, text):
    removed, result, _store = _asked(h, monkeypatch, tmp_path, text)
    assert removed == NOTHING, (text, sorted(removed), result.text)
    _is_true_to_the_store(text, removed, result)


@pytest.mark.parametrize("text", ("don't remove my car from your memory", "I do not remember my car",
                                  "remove the photos from your memory card", "clear firefox from memory",
                                  "delete what I wrote about my car"))
def test_words_near_a_removal_from_the_memory_are_no_forget(text):
    assert MemoryManager.is_forget_request(text) is None


@pytest.mark.parametrize("text", ("can you forget everything?", "I want you to forget everything",
                                  "would you please forget everything about me"))
def test_a_polite_request_for_everything_clears_the_memory(h, monkeypatch, tmp_path, text):
    removed, result, _store = _asked(h, monkeypatch, tmp_path, text)
    assert removed == ALL, (text, result.source, result.text)
    _is_true_to_the_store(text, removed, result)


@pytest.mark.parametrize("text", ("will you forget everything about me?", "would you forget everything?"))
def test_a_question_that_may_ask_whether_it_will_be_lost_clears_nothing_and_says_so(h, monkeypatch, tmp_path, text):
    removed, result, _store = _asked(h, monkeypatch, tmp_path, text)
    assert removed == NOTHING, text
    _is_true_to_the_store(text, removed, result)


@pytest.mark.parametrize("text", ("don't forget everything I told you", "don't delete my memories",
                                  "never wipe your memory", "did you forget everything", "I forget everything lately"))
def test_a_sentence_that_asks_for_no_clear_clears_nothing(h, monkeypatch, tmp_path, text):
    removed, _result, _store = _asked(h, monkeypatch, tmp_path, text)
    assert removed == NOTHING, text


@pytest.mark.parametrize("text", ("forget everything you know about my car", "forget everything I told you about my car",
                                  "forget all you know about my car", "delete everything you know about my car",
                                  "forget that my car is a blue Honda."))
def test_everything_about_one_thing_removes_that_thing_alone(h, monkeypatch, tmp_path, text):
    removed, result, _store = _asked(h, monkeypatch, tmp_path, text)
    assert removed == CAR, (text, sorted(removed), result.source, result.text)
    _is_true_to_the_store(text, removed, result)


@pytest.mark.parametrize("text", (
    "forget my car then", "ok forget my car then", "forget my car, then.", "forget about my car, ok", "forget my car now",
    "forget my car again", "forget my car completely", "forget my car for good", "forget my car as well",
    "delete the fact about my car permanently", "forget that my car is a blue honda then", "don't remember my car anymore",
    "forget my car, will you?", "forget my car, would you please", "forget my car could you"))
def test_a_closing_word_is_no_part_of_the_thing_to_forget(h, monkeypatch, tmp_path, text):
    removed, result, _store = _asked(h, monkeypatch, tmp_path, text)
    assert removed == CAR, (text, removed, result.text)
    _is_true_to_the_store(text, removed, result)


@pytest.mark.parametrize("text", ("clear all my memories completely", "forget everything about me then"))
def test_the_full_clear_is_still_read_by_its_courtesy_alone(text):
    """A clear cannot be undone, so its closing words are not widened here."""
    assert MemoryManager.is_forget_request(text) == "__DECLINED__", text


@pytest.mark.parametrize("text, subject", (("forget ok", "ok"), ("forget my then and now album", "my then and now album"),
                                           ("forget my alarm for noon", "my alarm for noon")))
def test_a_word_of_the_name_stays_in_it(text, subject):
    said = MemoryManager.is_forget_request(text)
    assert said == subject or getattr(said, "subjects", ()) == ("my then", "now album"), (text, said)


@pytest.mark.parametrize("text", ("forget my boat", "forget that my car is a red ford"))
def test_a_forget_that_matches_nothing_says_so_and_names_what_is_still_held(h, monkeypatch, tmp_path, text):
    removed, result, _store = _asked(h, monkeypatch, tmp_path, text)
    assert removed == NOTHING
    _is_true_to_the_store(text, removed, result)
    assert "car" in result.text and "bike" in result.text and "clear all my memories" in result.text


def test_a_forget_with_nothing_held_says_there_is_nothing(h, monkeypatch, tmp_path):
    h._fresh("")
    store = MemoryManager(db_path=tmp_path / "facts.db")
    monkeypatch.setattr(h.router, "_memory", store)
    monkeypatch.setattr(h.router._conv, "memory_session_id", None)
    assert h.router.route("forget everything", decide_only=True).text == "I don't have any memories to clear."
    assert h.router.route("forget my boat", decide_only=True).text == "I don't have any memories about 'my boat'."


# A request for one owner's fact takes that owner's alone: the person's own name, never the dog's. Each row: what the
# person told the assistant, what is asked, and what goes. Where only another owner's fact is held, nothing goes and the
# reply says so.
NAMES_TOLD = ("my name is Sam", "my dog's name is Rex")
NUMBERS_TOLD = ("my number is 555 0100", "my sister's number is 555 0101")
OWNED = {
    "my-name-beside-the-dogs": (NAMES_TOLD, "forget my name", frozenset({"name"})),
    "a-bare-name-beside-the-dogs": (NAMES_TOLD, "forget the name", frozenset({"name"})),
    "the-dogs-name-beside-mine": (NAMES_TOLD, "forget my dog's name", frozenset({"dog's name"})),
    "my-name-with-the-dogs-alone": (NAMES_TOLD[1:], "forget my name", NOTHING),
    "my-number-beside-my-sisters": (NUMBERS_TOLD, "forget my number", frozenset({"number"})),
    "my-sisters-number-beside-mine": (NUMBERS_TOLD, "forget my sister's number", frozenset({"sister's number"})),
    "my-number-with-my-sisters-alone": (NUMBERS_TOLD[1:], "forget my number", NOTHING),
    # Another owner, in every other ordinary way of writing one.
    "no-apostrophe": (("my dogs name is Rex",), "forget my name", NOTHING),
    "no-mark-at-all": (("my wife name is Anna",), "forget my name", NOTHING),
    "a-doctor-with-no-apostrophe": (("my doctors name is Lee",), "forget my name", NOTHING),
    "in-law": (("my mother in law name is Eve",), "forget my name", NOTHING),
    "of-my-dog": (("remember that the name of my dog is Rex",), "forget my name", NOTHING),
    "of-my-company": (("remember that the name of my company is Acme",), "forget my name", NOTHING),
    "of-a-name": (("remember that the birthday of Anna is May 3",), "forget my birthday", NOTHING),
    "for-my-sister": (("remember that the number for my sister is 555 0101",), "forget my number", NOTHING),
    "her": (("remember that her name is Anna",), "forget my name", NOTHING),
    "my-parents": (("my parents' address is 4 Elm Street",), "forget my address", NOTHING),
    "words-between": (("my sister\u2019s new phone number is 555 0101",), "forget my number", NOTHING),
    "an-owner-of-the-owner": (("my sister's dog's name is Rex",), "forget my dog's name", NOTHING),
    "in-the-value": (("my wifi password is my dog's name",), "forget my name", NOTHING),
    "in-the-value-of-anothers-fact": (("my son's school is Hill School",), "forget my school", NOTHING),
    "in-the-value-beside-my-own": (("my son's favorite toy is a red car",), "forget my car", CAR),
    # What is the person's own, and what is about the thing named, still goes.
    "my-company-name-beside-mine": (("my name is Sam", "my company name is Acme"), "forget my name",
                                    frozenset({"name", "company name"})),
    "my-full-name": (("my full name is Sam Hill",), "forget my name", frozenset({"full name"})),
    "my-list-of-groceries": (("my list of groceries is milk",), "forget my list", frozenset({"list of groceries"})),
    "my-password-for-the-router": (("remember that the password for the router is swordfish",), "forget my password",
                                   frozenset({"password for the router"})),
    "a-value-by-its-own-name": (("my son's school is Hill School",), "forget Hill School", frozenset({"son's school"})),
    "my-dog-takes-its-name": (("my dog's name is Rex",), "forget my dog", frozenset({"dog's name"})),
    "a-contraction-is-no-owner": (("my neighbour is Anna, she's my sister",), "forget my sister",
                                  frozenset({"neighbour"})),
}


@pytest.mark.parametrize("key", OWNED)
def test_a_forget_takes_the_named_owners_fact_and_no_others(h, monkeypatch, tmp_path, key):
    told, text, removes = OWNED[key]
    removed, result, _store = _asked(h, monkeypatch, tmp_path, text, told=told)
    assert removed == removes, (text, sorted(removed), result.source, result.text)
    _is_true_to_the_store(text, removed, result)


# Ten more wordings, over four facts of which two are names.
FOUR_TOLD = ("my bike is purple", "my dog's name is Milo", "my favorite color is green", "my name is Jo")
FOUR = frozenset({"bike", "dog's name", "favorite color", "name"})
TEN = {
    "Could you please forget everything about me?": FOUR,
    "Please erase all of my memories.": FOUR,
    "Please remove my name from your memory.": frozenset({"name"}),
    "forget that my bike is purple, please": BIKE,
    "Could you forget my favorite color?": frozenset({"favorite color"}),
    "Forget everything about my bike, thanks.": BIKE,
    "Forget everything except my favorite color.": NOTHING,
    "Forget everything I told you yesterday.": NOTHING,
    "Forget my bike and show me how to check disk space.": NOTHING,
    "What's the time? Also forget my favorite color.": NOTHING,
}


@pytest.mark.parametrize("text", TEN)
def test_ten_more_wordings_remove_what_they_name(h, monkeypatch, tmp_path, text):
    removed, result, _store = _asked(h, monkeypatch, tmp_path, text, facts=(), told=FOUR_TOLD)
    assert removed == TEN[text], (text, sorted(removed), result.source, result.text)
    _is_true_to_the_store(text, removed, result)


# WHAT WENT IS SAID, by the name each fact was kept under and in the order the person told them. "forget my name" also
# takes "company name", and "I've forgotten 2 things about 'my name'" never said which two.
SAID = {
    "one": (("my name is Sam",), "forget my name", "Done. I've forgotten 1 thing about 'my name': name."),
    "a-second-that-went-too": (("my name is Sam", "my company name is Acme"), "forget my name",
                               "Done. I've forgotten 2 things about 'my name': name, company name."),
    "in-the-order-told": (("my company name is Acme", "my name is Sam"), "forget my name",
                          "Done. I've forgotten 2 things about 'my name': company name, name."),
    "found-by-its-value": (("my son's school is Hill School",), "forget Hill School",
                           "Done. I've forgotten 1 thing about 'Hill School': son's school."),
    "said-with-its-value": (("my name is Sam", "my company name is Acme"), "forget that my name is Sam",
                            "Done. I've forgotten 1 thing about 'my name is Sam': name."),
}


@pytest.mark.parametrize("key", SAID)
def test_the_reply_to_a_forget_names_each_thing_that_went(h, monkeypatch, tmp_path, key):
    told, text, reply = SAID[key]
    removed, result, _store = _asked(h, monkeypatch, tmp_path, text, facts=(), told=told)
    assert result.text == reply, (text, sorted(removed))
    _is_true_to_the_store(text, removed, result)


@pytest.mark.parametrize("held, rest", ((10, ""), (11, " and 1 more"), (13, " and 3 more")))
def test_over_ten_the_reply_names_the_first_ten_and_counts_the_rest(h, monkeypatch, tmp_path, held, rest):
    names = [f"car key {n}" for n in range(1, held + 1)]
    removed, result, _store = _asked(h, monkeypatch, tmp_path, "forget my car", facts=tuple((n, "in a drawer") for n in names))
    assert removed == frozenset(names)
    assert result.text == f"Done. I've forgotten {held} things about 'my car': {', '.join(names[:10])}{rest}."


# A CLEAR COUNTS WHAT WAS HELD. A fact forgotten before it is not counted a second time, and with nothing held the reply
# says there is nothing. Each row: what was asked before it, what the clear removes, and what it says.
NOTHING_HELD = "I don't have any memories to clear."
CLEARED_AGAIN = {
    "with-both-held": ((), ALL, "Done. I've cleared all 2 memories."),
    "after-one-was-forgotten": (("forget my car",), BIKE, "Done. I've cleared all 1 memories."),
    "after-both-were-forgotten": (("forget my car", "forget my bike"), NOTHING, NOTHING_HELD),
    "after-a-clear": (("clear all my memories",), NOTHING, NOTHING_HELD),
}


@pytest.mark.parametrize("key", CLEARED_AGAIN)
def test_a_clear_counts_what_was_held_and_says_when_nothing_was(h, monkeypatch, tmp_path, key):
    before, removes, reply = CLEARED_AGAIN[key]
    removed, result, _store = _asked(h, monkeypatch, tmp_path, "clear all my memories", before)
    assert removed == removes and result.text == reply, (sorted(removed), result.text)
