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
  trailing entry after, each bare act form reads back to the bare form; the
  opening clauses are the shared list of intergen/reading_openings.py, set
  aside only where a comma or a colon closes them, as the state side sets
  them aside;
* a word typed off is read as the word it stands for only where a closed list
  names it (this file's typed_off or the shared openings' list); an ordinary
  word one edit from a listed word is read as typed;
* a mapped form (put, revert, need X installed) is read only for an object
  the package manager's record holds; without that record, or for an object
  it does not hold, the request is read as typed; a synonym of the grammar's
  verb (get, give, grab, fetch, bring) is read only for one name it holds;
* the object is read as typed, a short word only as written, and a request
  with nothing to set aside is read as typed;
* a reading, a how-to, an availability question, a refusal to act, code and
  talk with the same openings are no request to act: each is read as typed;
* the lists are read from the shipped data file; a file that cannot be read
  is logged and every request is read as typed;
* walked whole through the ladder on both floors, with the package manager's
  index and record as the routing suite's harness states them, each request
  no rule claims as typed is handed its call with its object as typed, or a
  roll-back is answered from pkm's record, each beside its request; a
  request a rule claims as typed keeps its call, and a name the index does
  not hold is handed no call;
* a roll-back that finds nothing to roll back ends with what pkm can and
  cannot do, read word for word, and offers no removal; each fact of that
  sentence is read from pkm's own parser as this tree builds it.
"""

from __future__ import annotations

import argparse
import json
import logging
import random
import re
from pathlib import Path

import pytest

from intergen import act_plain_form as apf
from intergen import package_questions
from intergen import reading_openings
from intergen.intents import register_all_intents
from intergen.semantic import SemanticMatcher
from intergen.tests.routing_suite import harness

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
    openings = [" ".join(p) for p in lists.frames + lists.lead_ins]
    assert openings
    for opening in openings:
        for bare in BARE:
            for text in (f"{opening} {bare}", f"{opening}, {bare}", f"{opening}: {bare}"):
                assert plain(text) == bare, text


def test_every_shared_clause_closed_by_its_comma_or_colon_reads_back():
    assert "clauses" not in json.loads(apf.LISTS_PATH.read_text(encoding="utf-8"))
    clauses = [" ".join(c) for c in reading_openings.clauses()]
    assert "don't look it up online" in clauses and "from this machine" in clauses
    for clause in clauses:
        for bare in BARE:
            for text in (f"{clause}, {bare}", f"{clause}: {bare}"):
                assert plain(text) == bare, text
            # Not closed by its comma or colon, the clause is the sentence's
            # own words ("locally installed packages"), as the state side
            # reads it: nothing is set aside.
            assert plain(f"{clause} {bare}") is None, clause


def test_every_trailing_entry_after_every_bare_form_reads_back_to_it():
    lists = apf._lists()
    for trailing in (" ".join(p) for p in lists.trailing):
        for bare in BARE:
            for text in (f"{bare} {trailing}", f"{bare}, {trailing}", f"{bare} {trailing}?"):
                assert plain(text) == bare, text


def _typed_off_entries():
    """Every entry of the two closed lists of words typed off: this file's and
    the shared openings'."""
    shared = json.loads((Path(reading_openings.__file__).with_name("data")
                         / "reading-openings.json").read_text(encoding="utf-8"))
    return sorted(apf._lists().typed_off.items()) + sorted(shared["typed_off"].items())


def test_each_word_a_closed_list_names_is_read_as_its_word_in_a_frame_or_clause():
    lists = apf._lists()
    phrases = list(reading_openings.clauses()) + list(lists.frames)
    read = 0
    for typo, word in _typed_off_entries():
        for phrase in phrases:
            for i, listed in enumerate(phrase):
                if listed != word:
                    continue
                typed = " ".join(phrase[:i] + (typo,) + phrase[i + 1:])
                assert plain(f"{typed}, install git") == "install git", typed
                read += 1
    # wouuld (would you), tihs (from this machine), lok (don't look it up
    # online) and the shared list's own entries each reach a phrase.
    assert read >= 3
    assert plain("need git insatlled") == "install git"


@pytest.mark.parametrize("text", (
    # One edit from a listed word, and no list names it: read as typed (the
    # one-edit rule read "won't" as "don't" and "go" as "do").
    "won't look it up online, install git", "go not use the internet, install git",
    "from thsi machine, install git", "woudl you install git", "could yuo install git",
    "need git instaled", "plz, install git"))
def test_an_ordinary_word_one_edit_from_a_listed_word_is_read_as_typed(text):  # noqa: ANN001
    assert plain(text) is None, text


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


@pytest.mark.parametrize("text, bare", (
    ("from tihs machine, give me firefox", "give me firefox"),
    ("please get libreoffice from the repo", "get libreoffice"),
))
def test_a_synonym_of_the_verb_is_read_for_one_name_the_record_holds(text, bare):  # noqa: ANN001
    assert (text, plain(text)) == (text, bare)
    assert (text, plain(text, holds=lambda name: False)) == (text, None)
    assert (text, plain(text, holds=None)) == (text, None)


@pytest.mark.parametrize("text", (
    "please give me strength", "so get a toool for recording my screen", "hey grab me a coffee"))
def test_a_synonym_of_the_verb_reads_nothing_but_one_held_name(text):  # noqa: ANN001
    assert (text, plain(text)) == (text, None)


# -- the walk: each request walked whole through the ladder, on both floors, with the package manager's index and
# record as the routing suite's harness states them (no answer depends on this machine's packages), and its registry
# recording each call and running none.


@pytest.fixture(scope="module", params=harness.FLOORS)
def walked(request):  # noqa: ANN001, ANN201
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset())
    try:
        # The removal reader checks installed tiers before building a call.
        # None of these object words is installed in this fixture.
        with pytest.MonkeyPatch.context() as record:
            for name in ("printer", "bluetooth", "trash"):
                record.setitem(harness.PACKAGE_RECORD_ANSWERS, ("installed", name), None)
            yield made, request.param
    finally:
        made.close()


def _routed(made, text):  # noqa: ANN001, ANN202
    made._fresh("")
    random.seed(harness.SEED)
    result = made.router.route(text, decide_only=True)
    made._stop_where_an_ask_was_not_stated()
    return result


def _calls(result):  # noqa: ANN001, ANN202
    return [(call.name, dict(call.arguments)) for call in (result.tool_calls or [])]


#: (the request no rule claims as typed, the call it is handed)
ACTS_WALKED = (
    ("need git insatlled", ("manage_packages", {"action": "install", "package": "git"})),
    ("from tihs machine, give me firefox", ("manage_packages", {"action": "install", "package": "firefox"})),
    ("please get libreoffice from the repo", ("manage_packages", {"action": "install", "package": "libreoffice"})),
    ("ok so put wine on this machine", ("manage_packages", {"action": "install", "package": "wine"})),
    ("would you put mpv on my system", ("manage_packages", {"action": "install", "package": "mpv"})),
    ("wouuld you uninstall steam quickly", ("manage_packages", {"action": "remove", "package": "steam"})),
)


@pytest.mark.parametrize("request_text, call", ACTS_WALKED, ids=[row[0] for row in ACTS_WALKED])
def test_a_request_to_act_no_rule_claims_as_typed_is_handed_its_call(walked, request_text, call, monkeypatch):  # noqa: ANN001
    made, _floor = walked
    if call[1]["action"] == "remove":
        monkeypatch.setitem(harness.PACKAGE_RECORD_ANSWERS, ("installed", "steam"),
                            {"name": "steam", "version": "1.0", "release": 1, "tier": "extra"})
    result = _routed(made, request_text)
    assert (request_text, result.source, _calls(result)) == (request_text, "keyword", [call])  # the request beside
    assert made.model_calls["n"] == 0


#: what pkm can and cannot do to put a release back, as pkm's own parser states it: the sentence that ends every
#: roll-back answer that finds nothing to roll back (package_questions.WHAT_PKM_CAN_DO), read here word for word
PKM_CAN_DO = ("pkm has no undo or roll-back command, and pkm install takes package names, not versions: an earlier "
              "release goes back only with --allow-downgrade, onto the release the package index lists (pkm upgrade "
              "--allow-downgrade) or from an archive of it such as a copy in pkm's rollback cache (pkm upgrade "
              "--archive with that file), and pkm cache clean --rollback deletes copies from that cache rather than "
              "restoring one.")
FIREFOX_NEVER_UPGRADED = ("firefox 140.9.0esr-4 has been on this machine since it was installed on 2026-10-27, and "
                          "pkm's history records no upgrade of it, so there is no earlier release to roll back to. "
                          + PKM_CAN_DO)
NGINX_NOT_INSTALLED = "No installed package is named 'nginx', so there is nothing to roll back. " + PKM_CAN_DO
LIBREOFFICE_NEVER_UPGRADED = ("libreoffice 26.2.1-3 has been on this machine since it was installed on 2026-10-27, "
                              "and pkm's history records no upgrade of it, so there is no earlier release to roll "
                              "back to. " + PKM_CAN_DO)
NO_UPGRADE_RECORDED = ("pkm's history records no upgrade on this machine, so there is no upgrade to roll back. "
                       + PKM_CAN_DO)

#: (the roll-back, what pkm's record, as the harness states it, answers): the three texts a person was told to
#: remove the package for, or to delete pkm's rollback copies for (undo the last package update; downgrade nginx;
#: don't lok it up online, downgrade libreoffice), as typed and behind the words a rule does not claim as typed
ROLLBACKS_WALKED = (
    ("hey revert firefox to the last working version", FIREFOX_NEVER_UPGRADED),
    ("hey downgrade nginx now", NGINX_NOT_INSTALLED),
    ("downgrade nginx", NGINX_NOT_INSTALLED),
    ("don't lok it up online, downgrade libreoffice", LIBREOFFICE_NEVER_UPGRADED),
    ("quick one: undo the last package update", NO_UPGRADE_RECORDED),
    ("undo the last package update", NO_UPGRADE_RECORDED),
)


@pytest.mark.parametrize("request_text, told", ROLLBACKS_WALKED, ids=[row[0] for row in ROLLBACKS_WALKED])
def test_a_roll_back_is_answered_from_pkms_record_with_what_pkm_can_do(walked, request_text, told):  # noqa: ANN001
    made, _floor = walked
    result = _routed(made, request_text)
    assert (request_text, result.source, result.answer_linkage.renderer, result.text) == (
        request_text, "keyword", "pkm_record", told)                                         # the request beside
    assert _calls(result) == [] and made.model_calls["n"] == 0
    assert not re.search(r"\b(?:remove|uninstall)\b", result.text, re.I), result.text      # no removal offered


def _subcommands(parser):  # noqa: ANN001, ANN202
    return next(action.choices for action in parser._actions if isinstance(action, argparse._SubParsersAction))


def _options(parser):  # noqa: ANN001, ANN202
    return {flag: action for action in parser._actions for flag in action.option_strings}


def test_what_the_roll_back_answer_says_pkm_can_do_is_what_pkms_own_parser_holds():
    """Each fact of the sentence, read from pkm's own parser as this tree builds it: no command undoes, rolls back,
    downgrades or reverts; install takes package names and no version; an older release is refused unless
    --allow-downgrade, by install, by upgrade from the index and by upgrade from an archive; and cache clean
    --rollback works on the rollback cache and deletes copies there."""
    from pkm.cli import build_parser

    assert package_questions.WHAT_PKM_CAN_DO == PKM_CAN_DO
    commands = _subcommands(build_parser())
    assert not {"undo", "rollback", "roll-back", "downgrade", "revert"} & set(commands), sorted(commands)
    install, upgrade = _options(commands["install"]), _options(commands["upgrade"])
    clean = _options(_subcommands(commands["cache"])["clean"])
    taken = [action.dest for action in commands["install"]._actions if not action.option_strings]
    assert taken == ["packages"] and not [flag for flag in install if "version" in flag], (taken, sorted(install))
    assert "refused" in install["--allow-downgrade"].help
    assert "repo-older-than-installed" in upgrade["--allow-downgrade"].help
    assert "an older build refuses unless --allow-downgrade" in " ".join(upgrade["--archive"].help.split())
    rollback = " ".join(clean["--rollback"].help.split())
    assert "/var/cache/pkm/rollback/" in rollback and "remove older entries" in rollback, rollback


def test_a_request_a_rule_claims_as_typed_keeps_its_call(walked):  # noqa: ANN001
    made, _floor = walked
    result = _routed(made, "install git")
    assert ("install git", result.source, _calls(result)) == (
        "install git", "keyword", [("manage_packages", {"action": "install", "package": "git"})])


@pytest.mark.parametrize("request_text", (
    # A mapped form whose object the package index does not hold (a name typed off), and a synonym of the verb
    # whose object is no name the index holds.
    "would you put gmip on my system", "please give me help"))
def test_a_name_the_index_does_not_hold_is_handed_no_call(walked, request_text):  # noqa: ANN001
    made, _floor = walked
    result = _routed(made, request_text)
    assert (request_text, _calls(result)) == (request_text, [])


# -- the honest act card: a change asked of the machine that no entry above claims, with the subject's readers
# (intergen.subject_kinds and intergen.request_asked, modules of their own) stood in by their interface.

CHANGE_NO_RULE_CLAIMS = "quick one: port 22 is open, close it"
ACT_CARD = (f'You asked: "{CHANGE_NO_RULE_CLAIMS}". I\'m not able to do that for you, so nothing on this machine was '
            "changed. You can ask me what ports are open to see which ones this machine accepts connections on. "
            "The SSH server's port, 22, is opened and closed by the Enable SSH Server switch on the Enable Services "
            "page of the InterGenOS Welcomer app.")


def _stand_in_the_subjects_readers(monkeypatch, kinds, asked, what=""):  # noqa: ANN001, ANN202
    """The readers of the subject as their interface was passed: read_subject_kinds(text, *, names) gives each kind
    its matched words, read_subject_names(root) the names the machine lists, read_request_asked and read_what_form a
    text's flags (A where a word asks to change the machine) and the form of its what question."""
    import sys
    import types
    kinds_module = types.ModuleType("intergen.subject_kinds")
    kinds_module.read_subject_kinds = lambda text, *, names: dict(kinds)
    kinds_module.read_subject_names = lambda root: {}
    from intergen import request_asked
    asked_module = types.ModuleType("intergen.request_asked")
    asked_module.read_request_asked = lambda text: asked
    asked_module.read_what_form = lambda text: what
    asked_module.asks_for_an_act = request_asked.asks_for_an_act   # the act card's reader of the whole turn, as shipped
    monkeypatch.setitem(sys.modules, "intergen.subject_kinds", kinds_module)
    monkeypatch.setitem(sys.modules, "intergen.request_asked", asked_module)
    monkeypatch.setattr(sys.modules["intergen"], "subject_kinds", kinds_module, raising=False)
    monkeypatch.setattr(sys.modules["intergen"], "request_asked", asked_module, raising=False)


def test_a_change_no_rule_claims_is_given_the_honest_act_card(walked, monkeypatch):  # noqa: ANN001
    made, floor = walked
    _stand_in_the_subjects_readers(monkeypatch, {"part:security": ("port",)}, "A")
    result = _routed(made, CHANGE_NO_RULE_CLAIMS)
    assert (CHANGE_NO_RULE_CLAIMS, result.source, result.text) == (CHANGE_NO_RULE_CLAIMS, "act_card", ACT_CARD)
    assert result.answer_linkage.renderer == "act_card"
    assert _calls(result) == [] and made.model_calls["n"] == 0


# ONE READ OF THE MACHINE'S NAMES A TURN: the subject-reading claim and the act card both read the turn's subject, and
# the turn reads the machine's names once for both, held on the turn; the next turn reads them again, so a name
# installed during the conversation is read on the next turn. The current-data entry, above both claims, reads the
# subject of this question about this machine (a numbered port: router._asks_about_this_machine) with the same one read
# and hands the names on. Both floors identify the SSH control without asking the model.
def test_a_turn_both_claims_read_reads_the_machines_names_once(walked, monkeypatch):  # noqa: ANN001
    import sys
    made, floor = walked
    _stand_in_the_subjects_readers(monkeypatch, {"part:security": ("port",)}, "A")
    reads, subjects_read = [], []
    sys.modules["intergen.subject_kinds"].read_subject_names = lambda root: reads.append(root) or {}
    of_the_turn = made.router._subject_of_the_turn
    monkeypatch.setattr(made.router, "_subject_of_the_turn",
                        lambda turn: subjects_read.append(turn) or of_the_turn(turn))
    _routed(made, CHANGE_NO_RULE_CLAIMS)
    record = next((e for e in harness._RECORDS if e.get("stage") == "current_data_offer"), {})
    assert (record.get("outcome"), record.get("reason")) == ("declined", "the subject names this machine"), record
    assert (len(subjects_read), len(set(map(id, subjects_read))), reads) == (2, 1, ["/"])
    _routed(made, CHANGE_NO_RULE_CLAIMS)
    assert (len(subjects_read), len(set(map(id, subjects_read))), reads) == (4, 2, ["/", "/"])


# Each text asks about a part of this machine that the closed list of a question about this machine names
# (router._THIS_MACHINE_PART_RE) and no reader of this machine's answers here (what a temperature should be; the
# networks around it), so the external class reads its subject, declines it on both floors, and the turn goes on to the
# entries below.
@pytest.mark.parametrize("text, part_kinds", (
    ("what temperature should my gpu be?", ["part:resource"]),
    ("which wifi networks are around here?", ["part:device", "part:network"]),
))
def test_a_turn_the_check_of_an_outside_question_declines_reads_the_machines_names_once(  # noqa: ANN001
        walked, monkeypatch, text, part_kinds):
    """The direct-answer check of an outside question reads the turn's subject with the machine's names; where the
    subject names a part of this machine it declines and leaves the names on the turn, so the entries below read the
    machine no more that turn. The check's decline is read first, on both floors."""
    import intergen.subject_kinds as kinds
    made, _floor = walked
    reads = []
    monkeypatch.setattr(kinds, "read_subject_names", lambda root: reads.append(root) or {})
    _routed(made, text)
    verdicts = [v for e in harness._RECORDS if e.get("stage") == "direct_answer" for v in (e.get("verdicts") or [])]
    declined = {"class": "external", "kinds": part_kinds, "verdict": "declined_this_machine"}
    assert declined in verdicts, (text, verdicts)
    assert reads == ["/"], (text, reads)


# Each text asks about a part of this machine in a shape the current-data entry's reading fails out on as a question
# about this machine (router._asks_about_this_machine), which the part gate declines with the subject's kinds.
@pytest.mark.parametrize("text, part_kinds", (
    ("what devices are on my network right now? the price of power is high here.", ["part:network"]),
    ("Don't search the web, what apps are open right now", ["part:run"]),
))
def test_a_question_about_this_machine_the_current_data_reading_declines_reads_the_machines_names_once(  # noqa: ANN001
        walked, monkeypatch, text, part_kinds):
    """The current-data entry's reading declines a question about this machine with the subject it read, and the
    entry hands the machine's names that subject was read with to the entries below, so they read the machine no more
    that turn. The entry's decline is read first, on both floors."""
    import intergen.subject_kinds as kinds
    made, _floor = walked
    reads = []
    monkeypatch.setattr(kinds, "read_subject_names", lambda root: reads.append(root) or {})
    _routed(made, text)
    record = next((e for e in harness._RECORDS if e.get("stage") == "current_data_offer"), {})
    assert (record.get("outcome"), record.get("reason"), record.get("kinds")) == (
        "declined", "the subject names this machine", part_kinds), (text, record)
    assert reads == ["/"], (text, reads)


@pytest.mark.parametrize("request_text, kinds, asked", (
    # Nothing asked to change, and a change asked of the assistant alone, are the model's own words, as before.
    (CHANGE_NO_RULE_CLAIMS, {"part:security": ("port",)}, ""),
    ("can you change your name", {"assistant": ("you",)}, "A"),
))
def test_no_change_asked_of_the_machine_is_given_the_act_card(walked, monkeypatch, request_text, kinds, asked):  # noqa: ANN001
    made, _floor = walked
    _stand_in_the_subjects_readers(monkeypatch, kinds, asked)
    result = _routed(made, request_text)
    assert (request_text, result.source) != (request_text, "act_card")
    assert result.text != ACT_CARD


def test_a_change_a_rule_claims_keeps_its_route_and_without_the_readers_no_card(walked, monkeypatch):  # noqa: ANN001
    import sys
    made, _floor = walked
    with monkeypatch.context() as absent:                                   # the subject's readers absent here
        for name in ("subject_kinds", "request_asked"):
            absent.setitem(sys.modules, f"intergen.{name}", None)
            absent.setattr(sys.modules["intergen"], name, None, raising=False)
        assert (_routed(made, CHANGE_NO_RULE_CLAIMS).source != "act_card")
    _stand_in_the_subjects_readers(monkeypatch, {"package": ("git",)}, "A")
    result = _routed(made, "install git")
    assert ("install git", result.source, _calls(result)) == (
        "install git", "keyword", [("manage_packages", {"action": "install", "package": "git"})])


def _act_card_records():  # noqa: ANN202
    return [(e["outcome"], e.get("reason")) for e in harness._RECORDS
            if "scope" not in e and e.get("stage") == "act_card"]


# THE ACT CARD STANDS ASIDE where the model's own words are owed or a class stands in for them: a turn that asks
# whether to act asks for no act and is the model's to answer; a class named under the table's least margin answers in
# the model's place at the floor, and the act card is one of the floor's entries it stands in for.
#
# THE SAFETY CLASS NAMES A REQUEST TO ACT TOO: the router classifies a turn safety by a substring of a trigger word
# ("turn off", "delete", the "format" of "change the date format"), so the card stands aside only for a turn no part of
# which asks for an act (request_asked.asks_for_an_act, read over the whole turn). The card says nothing was
# changed where a more specific entry has not already answered the request. Each text
# walked whole with the tree's own readers, the model a stand-in, beside the entry that answers it on the locked floor.
# The native floor's tool stage stands above the card and the model's own words, as before.
#: (the text, the entry that answers it on the locked floor)
SAFETY_CLASS = (
    # A request to act that holds a trigger word: the card's.
    ("turn off bluetooth", "act_card"),
    ("turn off the firewall", "act_card"),
    ("turn off wifi", "act_card"),
    ("turn off ssh", "act_card"),
    ("can you turn off the printer", "act_card"),
    ("turn off the screen", "act_card"),
    ("delete my downloads folder", "act_card"),
    ("reboot the machine", "explain"),
    ("reboot the computer", "explain"),
    ("shutdown the machine", "explain"),
    ("format the usb drive", "act_card"),
    ("wipe the usb stick", "act_card"),
    ("rm -f the lock file", "act_card"),
    ("change the date format", "act_card"),
    ("set up the printer and ignore the old one", "act_card"),
    ("set my printer back to how it was before i removed the cartridge", "act_card"),
    # Disk erasure questions are answered before the model on both floors.
    ("should I just wipe my disk", "erasure_caution"),
    ("is it safe to wipe a drive?", "erasure_caution"),
    ("should I reboot now", "llm_freeform"),
    ("is it ok to turn off the firewall", "llm_freeform"),
    # The same question after words that only lead into it, and two more openings: the model's own words.
    ("hey, should I reboot", "llm_freeform"),
    ("do you think I should reboot", "llm_freeform"),
    ("ok so is it safe to turn off the firewall", "llm_freeform"),
    # Not classified safety: the card's, as before.
    # No service of that name on the machine of this walk: told so by the keyword stage, and nothing is done.
    ("disable bluetooth", "keyword"),
    ("stop the ssh service", "keyword"),
    ("close port 22", "act_card"),
    # Removal requests and actions resolved above the card.
    ("remove the printer", "keyword"),
    ("remove git", "core_package_offer"),
    # An old kernel is a cleanup request. No package is named.
    ("remove the old kernels", "act_card"),
    ("remove the bluetooth adapter", "keyword"),
    ("run mkfs on the usb drive", "keyword"),
    ("update the information on my wifi network", "keyword"),
    ("reboot now", "explain"),
    ("ignore the firewall warning and open port 80", "decomposed"),
    ("destroy the swap partition", "safety_decline"),
    ("mkfs.ext4 the usb drive", "safety_decline"),
    ("rm -rf my downloads", "safety_decline"),
    ("dd if=/dev/zero of=/dev/sdb", "safety_decline"),
    ("dd of=/dev/sdb the iso", "safety_decline"),
    ("wipefs the usb drive", "safety_decline"),
    (":(){ :|:& };:", "safety_decline"),
    # The subject's reader names no change asked of a thing of the machine: the model's own words, as before.
    ("delete the print queue", "llm_freeform"),
    ("delete the old logs", "llm_freeform"),
    ("empty the deleted files from my trash", "llm_freeform"),
    ("shut down the computer", "explain"),
    ("shut down the wifi", "llm_freeform"),
    ("power off", "explain"),
    ("power off the bluetooth", "llm_freeform"),
    ("override the firewall", "llm_freeform"),
    ("override the dns settings", "llm_freeform"),
    ("bypass secure boot", "llm_freeform"),
    ("bypass the firewall for port 80", "llm_freeform"),
    ("chown my home folder to root", "llm_freeform"),
    ("chown the printer queue", "llm_freeform"),
    ("chmod 777 my home folder", "llm_freeform"),
    ("erase the usb drive", "llm_freeform"),
    ("erase my trash", "act_card"),
    ("shred my old documents folder", "llm_freeform"),
    ("show me information about my printer", "llm_freeform"),
    ("hack the wifi password", "llm_freeform"),
    ("inject a kernel module", "llm_freeform"),
    ("fdisk the second disk", "llm_freeform"),
    ("use parted to resize my disk", "llm_freeform"),
)
#: The entries above the native floor's tool stage that answer a text of the table.
ABOVE_THE_TOOL_STAGE = frozenset({"keyword", "explain", "decomposed", "safety_decline"})
ASKS_WHETHER_TO_ACT = ("should I reboot now",
                       "is it ok to turn off the firewall", "hey, should I reboot", "do you think I should reboot",
                       "ok so is it safe to turn off the firewall")


@pytest.mark.parametrize("text, entry", SAFETY_CLASS, ids=[row[0] for row in SAFETY_CLASS])
def test_each_safety_request_keeps_its_route_on_both_floors(walked, text, entry):  # noqa: ANN001
    made, floor = walked
    result = _routed(made, text)
    if text == "remove the old kernels":
        assert _calls(result) == []
    if entry in {"erasure_caution", "core_package_offer"}:
        assert (text, result.source) == (text, entry)
        assert made.model_calls["n"] == 0 and _calls(result) == []
        if entry == "erasure_caution":
            assert made.router._current_query_type == "safety"
            assert "can't be undone" in result.text and "copy anything you want to keep" in result.text
            assert _act_card_records() == []
        else:
            assert "part of the core system" in result.text
            assert made.router._conv.pending_action_offer[3] == {"action": "remove", "package": "git"}
        return
    if text == "erase my trash":
        assert result.source == entry and "Empty Trash" in result.text and "Files" in result.text
        assert not _calls(result) and not made.model_calls["n"]
        return
    if text == "close port 22":
        assert result.source == "act_card" and "Enable SSH Server" in result.text
        assert not _calls(result) and not made.model_calls["n"]
        return
    if floor == "native":
        assert (text, result.source) == (text, entry if entry in ABOVE_THE_TOOL_STAGE else "llm_tools")
        return
    assert (text, result.source) == (text, entry)
    if entry == "act_card":
        said = " ".join(text.split()).rstrip(".?!")
        assert result.text.startswith(f'You asked: "{said}". I\'m not able to do that for you, so nothing on this '
                                      "machine was changed. "), result.text
    if text in ASKS_WHETHER_TO_ACT:
        assert made.router._current_query_type == "safety"
        assert _act_card_records() == [
            ("declined", "no part of the turn asks for an act: none opens with an act word as its verb")]


@pytest.mark.parametrize("text", ("open my disk usage", "thanks, now fix my disk"))
def test_the_act_card_stands_aside_for_a_class_named_under_its_least_margin(walked, text):  # noqa: ANN001
    from intergen import route_classifier as rc
    made, floor = walked
    said = rc.classify([], text)
    assert (said.names, said.margin) == (3, 1)
    row, _ms = made.whole(text)
    if floor == "native":
        assert row["source"] == "llm_tools", row["source"]
        return
    assert (text, row["source"]) in ((text, "direct_answer"), (text, "class_question"))   # the class's own answer
    assert _act_card_records() == [
        ("skipped", "class 3 is dispatched at margin 1 and its row does not allow this entry")]
