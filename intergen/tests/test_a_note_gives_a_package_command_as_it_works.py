# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Where the assistant is told how a package command is typed, it is told the
form that works.

pkm refuses a command that changes the system to an account without
administrator rights (pkm.cli, PKM_MUTATING_COMMANDS). Two notes gave "pkm
install <name>" and "pkm remove <name>" as they are, and a model passed them on:
"How do I install Firefox on this thing?" was answered with a command that
fails. A call is the other way round: the approval gives it its rights, and a
call that brings its own sudo is refused.

THE TEST THAT FINDS THIS CLASS: in every note, in what goes with each, and in
the facts on the assistant's own rights, a pkm command that is refused without
administrator rights stands behind sudo where a person types it; and the request
that offers tools gives the command a call holds without it.
"""
from __future__ import annotations

import re

import pytest

from intergen import capability_registry, persona, reference
from intergen.reference import ReferenceIndex
from intergen.router import ConversationRouter
from pkm.cli import PKM_MUTATING_COMMANDS

A_COMMAND = re.compile(r"(?P<sudo>\bsudo\s+)?\bpkm\s+(?P<act>[a-z][a-z-]*)\s+(?=[<-])")
TEXTS = [reference.CONVENTIONS] + [
    " ".join((c.how, c.pointer, c.absent_note)) for c in reference._CAPABILITIES]
#: The recorded questions of 2026-12-22 and two more wordings.
HOW = ("How do I install Firefox on this thing?", "How would I uninstall GIMP if I wanted to?",
       "what do I type to install vlc", "remove package gimp, how?")


def _refused(text: str) -> list[str]:
    """The commands in it that pkm refuses as they stand."""
    return [m.group(0).strip() for m in A_COMMAND.finditer(text)
            if m.group("act") in PKM_MUTATING_COMMANDS and not m.group("sudo")]


def _handed(question: str, *, for_tools: bool) -> str:
    router = object.__new__(ConversationRouter)
    router._reference = ReferenceIndex()
    return router._grounding_context(question, for_tools=for_tools)


def test_the_reader_of_this_test_sees_a_command_without_sudo():
    assert _refused("run `pkm install <name>`, then pkm remove <name>") == ["pkm install", "pkm remove"]
    assert _refused("sudo pkm install <name>; pkm search <word>") == []


@pytest.mark.parametrize("text", TEXTS)
def test_no_note_gives_a_command_that_is_refused(text):
    assert _refused(text) == []


@pytest.mark.parametrize("question", HOW)
def test_what_a_person_types_stands_with_sudo(question):
    handed = _handed(question, for_tools=False)
    assert "sudo pkm install <name>" in handed and "sudo pkm remove <name>" in handed
    assert "administrator rights" in handed and _refused(handed) == []


@pytest.mark.parametrize("question", HOW)
def test_a_call_has_it_without_and_the_person_is_told_it_with(question):
    handed = _handed(question, for_tools=True)
    told, facts = handed.split("\n\n", 1)
    assert "sudo" not in facts.replace("need no sudo", "")
    assert "pkm install <name>" in facts and "pkm remove <name>" in facts
    assert "`sudo pkm install <name>`" in told and "In a call it stands without sudo" in told


def test_a_note_without_such_a_command_says_nothing_of_it():
    handed = _handed("how do I pair a headset", for_tools=True)
    facts = handed.split("\n\n", 2)[2]
    assert "pkm" not in facts


def test_the_facts_on_its_own_rights_say_how_a_person_types_it():
    guard = capability_registry.build_system_capability_guard()
    assert persona.SYSTEM_CAPABILITY_GUARD == guard
    assert "In a terminal pkm refuses them without sudo: `sudo pkm install <name>`." in guard
    # What it says of the assistant itself stands beside it, unchanged.
    assert "you never use `sudo` yourself" in guard
