# SPDX-License-Identifier: GPL-3.0-or-later
"""The words people use for a thing reach the answer that is there for it.

Asked of the 965 questions the manual's texts list and of the everyday words around
them (2026-12-27): 26 of those questions went to the model although their answer was
written, "check for updates and install them" was split and asked which package was
meant, and "will you remember this tomorrow" was taken as a request to remember."""
from __future__ import annotations

import pytest

from intergen import howto
from intergen.intents import asks_to_update_everything
from intergen.memory import MemoryManager
from intergen.router import _DA_UPDATES_RE, _state_question
from intergen.semantic import _TYPO_FIXES, SemanticMatcher, spelt
from intergen.tests.test_requested_changes import machine  # noqa: F401

INSTALL_THEM = (
    "check for updates and install them", "check for updates and install any system updates",
    "check for and install any system updates", "check for updates, then install them",
    "check for updates and install any you find", "check if there are updates and install them",
    "can you check for updates and install them?", "please check for any updates and install them if there are any",
    "look for new updates and apply them", "search for updates and install them", "find updates and install them all",
    "download updates and install them", "download and install updates", "check and install updates",
    "run the updates", "do the updates", "apply all updates", "run a full system update", "get the latest updates",
    "make sure everything is up to date", "could you please run the updates for me?")
NOT_ALL_OF_THEM = (
    "check for updates", "get updates", "are there updates", "check for updates but don't install them",
    "check for updates and tell me before you install them", "check for updates and install firefox",
    "check for updates and restart", "don't run the updates", "how do I run the updates", "when did you run the updates",
    "run the updates tomorrow", "install the update for steam", "do the update for my phone",
    "make sure firefox is up to date", "check for updates on the election", "get the latest updates on the war")


@pytest.mark.parametrize("said", INSTALL_THEM)
def test_the_updates_are_installed_by_one_request(machine, said):  # noqa: F811
    assert asks_to_update_everything(said)
    machine._fresh("")
    reply = machine.router.route(said)
    assert "which package" not in reply.text and "two things" not in reply.text, reply.text
    called = [call.arguments.get("action") for call in reply.tool_calls or ()] + (
        ["update"] if "pkm upgrade --all" in reply.text else [])
    assert "update" in called and "install" not in called, (reply.source, called, reply.text)


@pytest.mark.parametrize("said", NOT_ALL_OF_THEM)
def test_another_request_about_updates_is_not_read_as_that_one(said):
    assert not asks_to_update_everything(said)


@pytest.mark.parametrize("said", ["find out if there are updates", "can you find out whether there are any updates",
                                  "find out if there are updates for this computer"])
def test_find_out_asks_for_the_state(said):
    assert _DA_UPDATES_RE.search(_state_question(SemanticMatcher._normalize_input(said), _DA_UPDATES_RE))


FIRST_DAY = (
    "what should I configure before I start using this daily?", "what should I do first on a new computer",
    "what should I set up first", "can you walk me through the initial system setup?", "walk me through setting this computer up",
    "help me set up this computer", "what do I need to do before I can use this computer",
    "is there anything I should set up first", "what's the first thing to do on this machine",
    "what are the first things I should do on this computer", "what should I set up before I use this")
SOMETHING_ELSE_FIRST = (
    "what should I do first", "walk me through setting up a printer", "help me set up the printer",
    "what should I set up first for my printer", "what should I do first to learn guitar", "help me set this up",
    "walk me through the setup of steam", "what should I configure first in firefox", "how do I get started with python")


@pytest.mark.parametrize("said", FIRST_DAY)
def test_the_first_day_has_its_text(said):
    assert howto.named_outright(said) == "igos-first-steps"


@pytest.mark.parametrize("said", SOMETHING_ELSE_FIRST)
def test_the_first_step_of_something_else_is_not_the_first_day(said):
    assert not howto.named_outright(said)


@pytest.mark.parametrize("said", ["show me the update commands in a code block with a comment on each", "show me the commands to update",
                                  "tell me the commands to update my system", "can you show me the commands for updating everything"])
def test_the_update_commands_are_shown(said):
    assert howto.named_outright(said) == "pkm-update-system"


@pytest.mark.parametrize("said", ["show me the update command for firefox", "show me the updates",
                                  "show me the commands to update my resume"])
def test_the_command_of_one_thing_is_not_the_update_of_all(said):
    assert not howto.named_outright(said)


CORPUS = howto.HowtoCorpus(embedder=None)
QUESTIONS = [(entry, trigger) for entry in CORPUS._entries for trigger in entry.triggers if howto._listed_form(trigger)]


def test_a_question_a_text_lists_is_that_texts():
    """Word for word, with or without its mark and its capitals; a request to act is not read."""
    assert len(QUESTIONS) > 600
    for _entry, trigger in QUESTIONS:
        for said in (trigger, trigger.upper() + "?", " " + trigger + " "):
            found = CORPUS.own_question(said)
            assert found is not None and any(t.casefold() == trigger.casefold() for t in found.triggers), said
    assert CORPUS.own_question("open an xlsx spreadsheet") is None and CORPUS.own_question("") is None
    assert CORPUS.own_question("what should I set up first for my printer") is None


def test_a_question_that_is_listed_does_not_reach_the_model(machine):  # noqa: F811
    for said in ("how to add someone to the system", "what if the system update fails", "how do I repeat the system update"):
        machine._fresh("")
        assert machine.router.route(said).source == "explain", said


# Words of their own, one slip away from a word of the table.
THEIR_OWN = ("painter", "pointer", "professor", "kennel", "batter", "whether", "wether", "leather", "ruining", "dose", "spice",
             "scream", "dick", "desk", "volumes", "networks", "programs", "passwords", "updates", "installs", "prints", "printed")


def test_a_misspelt_word_is_read_and_a_word_of_its_own_is_left():
    assert not set(THEIR_OWN) & set(_TYPO_FIXES)
    assert not set(_TYPO_FIXES.values()) & set(_TYPO_FIXES)
    assert spelt("what is the cpu temprature?") == "what is the cpu temperature?"
    assert spelt("Is my Wi-Fi conected, or is bluetooh on?") == "Is my Wi-Fi connected, or is bluetooth on?"
    for kept in ("open procesor.txt", "read /home/me/adress", "mail me@adres.example", "what's the painter's name", "it isn't"):
        assert spelt(kept) == kept


def test_the_misspelt_question_gets_the_answer_of_the_right_one(machine):  # noqa: F811
    for wrong, right in (("what is my batery level", "what is my battery level"), ("is bluetooh on", "is bluetooth on"),
                         ("is my wifi conected", "is my wifi connected"), ("what verison am I running", "what version am I running")):
        told = []
        for said in (wrong, right):
            machine._fresh("")
            told.append(machine.router.route(said))
        assert told[0].source == told[1].source == "direct_answer" and told[0].text == told[1].text, (wrong, told[0].source, told[0].text)


HOW_IT_REMEMBERS = (
    "will you remember this tomorrow", "will you remember this conversation", "will you remember me next time",
    "will you remember what I said", "are you going to remember this", "if I close this, will you remember what I said?",
    "do you forget everything when I close this", "will you forget this when I close the window", "will you forget this conversation",
    "do you have memory between conversations", "do you keep a memory of our talks",
    "do you learn from me", "do you learn from our conversations", "how long do you remember things", "how does your memory work",
    "can you remember something for me", "how do I make you remember something", "how do I make you forget something",
    "do you lose your memory when I restart")
ONE_NAMED_THING = (
    "will you remember my car", "remember that my car is a volvo", "forget my car", "please forget this conversation",
    "will you please forget everything", "would you forget everything?", "do you remember things between conversations", "do you remember that", "can you remember this", "do you remember the french revolution",
    "do you remember where I parked", "how much memory do you use", "how does memory work", "how do I remember my password",
    "will you forget everything about me?", "can you keep what I tell you between us?", "will you keep this between us",
    "can you keep what I tell you from my boss?")


@pytest.mark.parametrize("said", HOW_IT_REMEMBERS)
def test_how_its_memory_works_is_told(said):
    assert MemoryManager.asks_how_it_remembers(said)


@pytest.mark.parametrize("said", ONE_NAMED_THING)
def test_one_named_thing_or_a_request_is_another_question(said):
    assert not MemoryManager.asks_how_it_remembers(said)


def test_the_answer_names_what_stays_and_what_does_not(machine, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(machine.router, "_memory", MemoryManager(db_path=tmp_path / "memory.db"))
    machine._fresh("")
    machine.router.route("remember that my printer is in the study")
    for said in HOW_IT_REMEMBERS:
        machine._fresh("")
        reply = machine.router.route(said)
        assert reply.source == "memory" and "**printer**: in the study" in reply.text, (said, reply.source, reply.text)
        assert "Sessions" in reply.text, said
    assert [fact.key for fact in machine.router._memory.list_all()] == ["printer"]
    machine._fresh("")
    assert "printer" in machine.router.route("Forget my printer").text and not machine.router._memory.list_all()


@pytest.mark.parametrize("said", ["what have I told you to remember", "what did I ask you to remember", "list what you remember",
                                  "do you remember me", "what's in your memory"])
def test_what_is_held_is_listed(said):
    assert MemoryManager.is_transparency_request(said)


@pytest.mark.parametrize("said", ["do you remember me saying that", "list what you remember of the film", "what is in memory"])
def test_a_longer_request_is_not_the_list(said):
    assert not MemoryManager.is_transparency_request(said)


NAMED = "~/Documents/report.txt"


@pytest.mark.parametrize("said, tool", [
    *((said, "analyze_file") for said in (
        f"summarize {NAMED}", f"can you summarize {NAMED} for me?", f"summarise the notes at {NAMED} please", f"give me a summary of {NAMED}",
        f"sum up {NAMED}", f"what is {NAMED} about?", f"tl;dr {NAMED}", f"give me a short overview of the file {NAMED}", f"explain {NAMED} to me")),
    *((said, "read_file") for said in (
        f"read {NAMED}", f"read {NAMED} to me", f"what does {NAMED} say?", f"what's in {NAMED}?", f"read me {NAMED} out loud"))])
def test_a_file_named_by_its_path_is_read(machine, said, tool):  # noqa: F811
    machine._fresh("")
    machine.router.route(said)
    assert [(name, arguments.get("path")) for name, arguments in _calls(machine)] == [(tool, NAMED)], (said, machine.calls)


@pytest.mark.parametrize("said", [
    "what does ~/.ssh/id_rsa say?", "give me a summary of ~/.config/secret.txt", f"write a summary to {NAMED}", f"delete {NAMED}",
    f"what does {NAMED} cost", f"summarize {NAMED} and delete it", f"give me a summary of the war at {NAMED} please and thanks a lot"])
def test_another_request_about_a_path_is_not_a_reading_of_it(machine, said):  # noqa: F811
    from types import SimpleNamespace
    from intergen.class_routes import files
    machine._fresh("")
    assert files.at_its_place(machine.router, SimpleNamespace(user_input=said), said) is None and not machine.calls, said


def _calls(machine):  # noqa: F811
    return [(call[0], call[1]) if isinstance(call, (tuple, list)) else (call.name, call.arguments) for call in machine.calls]
