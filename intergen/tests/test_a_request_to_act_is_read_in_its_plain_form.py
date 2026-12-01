"""A request to act is read in the form the package rules read.

Every keyword rule that names a package act reads the request's first words,
so a request worded around that form (a lead-in or a clause before the verb,
a frame typed one letter off, a clause after the object, a verb the rules do
not list, the object before the verb) was named by no rule, and the turn
ended in a model's own words where the act's card was owed.
intergen/act_plain_form.py reads such a request in the rules' own words from
the closed lists of intergen/data/act-plain-forms.json:

* each phrasing below reads to the bare form, and the package rules claim
  that plain form as they claim the bare one;
* the lists' entries are read generally: each opening entry before, and each
  trailing entry after, each bare act form reads back to the bare form, and
  a frame or clause word typed one letter off is read as the word listed;
* a mapped form (put, revert, need X installed) is read only for an object
  the package manager's record holds; without that record, or for an object
  it does not hold, the request is read as typed;
* the object is read as typed, a short word only as written, and a request
  with nothing to set aside is read as typed;
* a reading, a how-to, an availability question, a refusal to act, code and
  talk with the same openings are no request to act: each is read as typed;
* the lists are read from the shipped data file; a file that cannot be read
  is logged and every request is read as typed.
"""

from __future__ import annotations

import logging

import pytest

from intergen import act_plain_form as apf
from intergen.intents import register_all_intents
from intergen.semantic import SemanticMatcher

HELD = frozenset({"git", "firefox", "libreoffice", "wine", "mpv", "nginx", "steam",
                  "htop", "vscode"})


def held(name: str) -> bool:
    return name.lower() in HELD


def plain(text: str, holds=held) -> "str | None":  # noqa: ANN001
    form = apf.act_plain_form(text, holds=holds)
    return None if form is None else form.text


@pytest.fixture(scope="module")
def rules() -> SemanticMatcher:
    matcher = SemanticMatcher(embedder=None)
    register_all_intents(matcher)
    return matcher


@pytest.fixture(autouse=True)
def _the_lists_are_read_afresh():
    apf._lists.cache_clear()
    yield
    apf._lists.cache_clear()


# Each phrasing, the bare form it reads to, and the mapped verb where one is read.
PHRASINGS = (
    ("need git insatlled", "install git", "need"),
    ("from tihs machine, give me firefox", "give me firefox", None),
    ("please get libreoffice from the repo", "get libreoffice", None),
    ("ok so put wine on this machine", "install wine", "put"),
    ("would you put mpv on my system", "install mpv", "put"),
    ("hey revert firefox to the last working version", "roll back firefox", "revert"),
    ("hey downgrade nginx now", "downgrade nginx", None),
    ("don't lok it up online, downgrade libreoffice", "downgrade libreoffice", None),
    ("quick one: undo the last package update", "undo the last package update", None),
    ("wouuld you uninstall steam quickly", "uninstall steam", None),
)


@pytest.mark.parametrize("text,bare,verb", PHRASINGS)
def test_each_phrasing_reads_to_its_bare_form(text, bare, verb):  # noqa: ANN001
    form = apf.act_plain_form(text, holds=held)
    assert form is not None, text
    assert (form.text, form.mapped) == (bare, verb)
    assert form.set_aside or form.mapped


@pytest.mark.parametrize("text,bare,verb", PHRASINGS)
def test_the_package_rules_claim_the_plain_form_as_the_bare_one(rules, text, bare, verb):  # noqa: ANN001
    assert rules._match_keywords(text).intent_id is None, text
    claim = rules._match_keywords(plain(text))
    assert (claim.intent_id, claim.tool_name) == ("manage_packages", "manage_packages")
    assert claim.intent_id == rules._match_keywords(bare).intent_id


BARE = ("install git", "uninstall steam", "remove htop", "update firefox",
        "upgrade mpv", "downgrade nginx", "roll back firefox",
        "undo the last package update", "get libreoffice", "give me firefox")


def test_every_opening_entry_before_every_bare_form_reads_back_to_it():
    lists = apf._lists()
    openings = [" ".join(p) for p in lists.clauses + lists.frames + lists.lead_ins]
    assert openings
    for opening in openings:
        for bare in BARE:
            for text in (f"{opening} {bare}", f"{opening}, {bare}", f"{opening}: {bare}"):
                assert plain(text) == bare, text


def test_every_trailing_entry_after_every_bare_form_reads_back_to_it():
    lists = apf._lists()
    for trailing in (" ".join(p) for p in lists.trailing):
        for bare in BARE:
            for text in (f"{bare} {trailing}", f"{bare}, {trailing}", f"{bare} {trailing}?"):
                assert plain(text) == bare, text


def _one_off(word: str):
    """The word with a letter dropped, doubled, changed and two swapped."""
    mid = len(word) // 2
    yield word[:mid] + word[mid + 1:]
    yield word[:mid] + word[mid] + word[mid:]
    yield word[:mid] + ("x" if word[mid] != "x" else "z") + word[mid + 1:]
    yield word[:mid - 1] + word[mid] + word[mid - 1] + word[mid + 1:]


def test_a_frame_or_clause_word_one_letter_off_is_read_as_listed():
    lists = apf._lists()
    for phrase in lists.clauses + lists.frames:
        for i, word in enumerate(phrase):
            if len(word) < lists.fold_min:
                continue
            for typo in _one_off(word):
                typed = " ".join(phrase[:i] + (typo,) + phrase[i + 1:])
                assert plain(f"{typed}, install git") == "install git", typed


@pytest.mark.parametrize("text", (
    "put wine on this machine", "revert firefox", "need git installed",
    "i want mpv installed"))
def test_a_mapped_form_needs_an_object_the_record_holds(text):  # noqa: ANN001
    assert plain(text) is not None
    assert plain(text, holds=lambda name: False) is None
    assert plain(text, holds=None) is None


@pytest.mark.parametrize("text", (
    "ok so put the kettle on", "put a smile on my face", "revert the last commit",
    "hey put it on this machine", "revert this", "need it installed"))
def test_a_mapped_form_reads_no_object_that_is_no_name(text):  # noqa: ANN001
    assert plain(text, holds=lambda name: True) is None


def test_the_object_is_read_as_typed():
    assert plain("hey install gti") == "install gti"
    assert plain("hey, install Firefox please") == "install Firefox"
    assert plain("would you put VSCode on here") == "install VSCode"


@pytest.mark.parametrize("text", (
    "sp install git", "hye install git", "ko install git", "jsut install git"))
def test_a_lead_in_is_read_only_as_written(text):  # noqa: ANN001
    assert plain(text) is None


@pytest.mark.parametrize("text", (
    "install git", "remove htop", "pkm install git", "downgrade nginx",
    "undo the last package update", "give me firefox"))
def test_a_request_with_nothing_to_set_aside_is_read_as_typed(text):  # noqa: ANN001
    assert apf.act_plain_form(text, holds=held) is None


@pytest.mark.parametrize("text", (
    # readings with the same openings
    "hey is the firewall on", "quick one: is git installed",
    "ok so what is using the memory", "without going online, is secure boot on",
    "plaese is the firewall running now", "quick one: port 22 is open, close it",
    # how-to and availability
    "how do i install git", "is git installed", "can you tell me how to install git",
    "what does downgrade mean", "hey, do an install of steam",
    # a refusal to act, a statement
    "don't install git", "hey don't uninstall steam", "do not remove htop",
    "i installed git yesterday", "i need help",
    # code
    "would you please show me how to parse a csv file in rust with an example",
    "can you tell me how do i load a csv file in python?",
    "please how do i write a for loop in bash?",
    "can you please create a php function that renames files in a folder",
    "Write a one-liner that counts words in a file",
    "can you please write a c program that prints hello world",
    "ok so code up a javascript snippet with a var named flag",
    # talk
    "say thaat one more time", "um, disregard that, i changed my mind",
    "ok so go back to what we were doing before",
    "can you tell me what setp are you on currently?", "so stop this right now",
    "what were you sayng", "hey, what did i tell you earlier",
    # what the assistant or a thing is
    "so how do you work", "CAN YOU TELL ME HOW DO I TALK TO YOU",
    "OFFLINE PLEASE, ARE YOU A PERSON", "HEY WHAT ARE BACKGROUND APPS"))
def test_no_request_to_act_is_read_in_a_plain_form(text):  # noqa: ANN001
    assert apf.act_plain_form(text, holds=lambda name: True) is None, text


def test_the_lists_are_read_from_the_shipped_data_file():
    assert apf.LISTS_PATH.parent.name == "data"
    assert apf.LISTS_PATH.parent.parent == __import__("pathlib").Path(apf.__file__).parent
    assert apf._lists() is not None


def test_a_list_file_that_cannot_be_read_is_logged_and_reads_nothing(
        monkeypatch, tmp_path, caplog):  # noqa: ANN001
    monkeypatch.setattr(apf, "LISTS_PATH", tmp_path / "absent.json")
    apf._lists.cache_clear()
    with caplog.at_level(logging.WARNING, logger=apf.__name__):
        assert apf.act_plain_form("hey install git", holds=held) is None
    assert any("could not be read" in r.getMessage() for r in caplog.records)
