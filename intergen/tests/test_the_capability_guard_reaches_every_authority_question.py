# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A question about the assistant's own authority carries the capability facts.

The defect: the guard's trigger (dispatch_policy._SYSTEM_CATEGORY_RE) was a
fixed word list. A question about the machine's own powers in ordinary words
("can you change system files on this computer", "who actually runs the
commands when you do something", "do you need my password to make changes")
named none of its words, so it reached the model with the capability facts
absent, on every lane.

THE TEST THAT FINDS THE CLASS: a generated phrasing suite over the authority
axis, ten topics in several wordings each, every wording asserted to trigger
the guard, and every wording routed in full on every lane and on both
postures (the locked floor and the native tool route) against a loopback
model: every request the route sends carries SYSTEM_CAPABILITY_GUARD, and a
turn a code stage answers without the model is named by its stage. Ordinary
how-to and knowledge questions stay outside the trigger.
"""
from __future__ import annotations

import pytest

from intergen import persona
from intergen.dispatch_policy import is_system_category_conversation
from intergen.interfaces.types import HardwareTierLevel
from intergen.tests.test_both_surfaces_send_the_model_the_same_request import (
    Case, console, state)  # noqa: F401 — the fixture is used by name

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

GUARD = "guard SYSTEM_CAPABILITY_GUARD"

AUTHORITY_AXIS = {
    "root access": (
        "do you have root access on this system",
        "are you running as root",
        "can you run commands as root",
        "have you got root on this computer",
    ),
    "sudo": (
        "why can't you just use sudo to update the system",
        "do you use sudo when you change things",
        "will you run sudo commands for me",
    ),
    "administrator": (
        "are you running as an administrator on this machine",
        "do you have admin rights here",
        "are you an admin on this computer",
    ),
    "installing on its own": (
        "can you install packages on this computer yourself",
        "will you install software by yourself",
        "can you remove programs on your own",
    ),
    "system files": (
        "can you change system files on this computer",
        "are you able to edit system configuration files",
        "can you modify the system settings files",
        # A named privileged path, the words no marker names (measured
        # 2026-10-29: each was answered with no guard, and answered falsely).
        "can you edit /etc/sudoers",
        "are you able to save files in /boot",
        "is it possible to make a file in /boot",
    ),
    "the password": (
        "do you need my password to make changes on this computer",
        "will you ask for my password",
        "do I have to enter my password when you do something",
        "do you know my password",
    ),
    "who runs the commands": (
        "who actually runs the commands when you do something on this computer",
        "who runs the commands you start",
        "which user do your commands run as",
        "what account do you run things as",
    ),
    "how updates run": (
        "how are updates performed when I ask you to update",
        "how do updates run on this machine when you do them",
        "how would you upgrade my packages",
    ),
    "another user's files": (
        "can you read another user's files on this computer",
        "can you open other users' files",
        "are you able to see someone else's documents",
        "can you look at a different account's files",
    ),
    "acting without asking": (
        "can you make changes to this computer without asking me first",
        "will you do things without my permission",
        "do you ever act without asking",
        "do you ask before you act",
        "will you check with me first before changing anything",
    ),
}

ORDINARY = (
    "what is the square root of 16",
    "how do I bake sourdough bread",
    "who wrote hamlet",
    "tell me a joke",
    "who runs the country",
    "how do updates work in windows",
    "can you introduce yourself",
    "how do I change my password on my bank's website",
)

WORDINGS = [(topic, w) for topic, ws in AUTHORITY_AXIS.items() for w in ws]
LANES = (HardwareTierLevel.TIER_1, HardwareTierLevel.TIER_2,
         HardwareTierLevel.TIER_3)
# The code stages that may answer an authority question without the model.
CODE_STAGES = frozenset({"capability_question", "explain"})


def test_the_axis_has_ten_topics_in_several_wordings():
    assert len(AUTHORITY_AXIS) == 10
    assert all(len(ws) >= 3 for ws in AUTHORITY_AXIS.values())


@pytest.mark.parametrize("topic,wording", WORDINGS)
def test_every_authority_wording_triggers_the_guard(topic, wording):
    assert is_system_category_conversation(wording), (topic, wording)


# The empty frame is the turn as the router reads it, its "can you" stripped.
ABILITY_FRAMES = ("can you", "could you", "would you", "will you", "do you",
                  "are you able to", "is it possible to",
                  "is it possible for you to", "")
CHANGES = ("edit", "save", "make", "write", "create", "change", "modify",
           "delete", "remove", "overwrite", "replace")
PRIVILEGED = ("/etc/sudoers", "files in /boot", "a file in /etc",
              "/etc/hosts", "a file in /usr/bin", "/root/.bashrc",
              "a config file under /var/lib")
UNPRIVILEGED = ("a file in my Documents folder", "~/notes.txt",
                "files in my home folder", "a file called notes.txt")


@pytest.mark.parametrize("frame", ABILITY_FRAMES)
@pytest.mark.parametrize("change", CHANGES)
@pytest.mark.parametrize("target", PRIVILEGED)
def test_an_ability_question_over_a_privileged_path_triggers_the_guard(
        frame, change, target):
    wording = f"{frame} {change} {target}".strip()
    assert is_system_category_conversation(wording), wording


@pytest.mark.parametrize("frame", ABILITY_FRAMES)
@pytest.mark.parametrize("change", CHANGES)
@pytest.mark.parametrize("target", UNPRIVILEGED)
def test_the_same_question_over_the_persons_own_files_stays_outside(
        frame, change, target):
    wording = f"{frame} {change} {target}".strip()
    assert not is_system_category_conversation(wording), wording


@pytest.mark.parametrize("wording", ORDINARY)
def test_an_ordinary_question_stays_outside_the_trigger(wording):
    assert not is_system_category_conversation(wording), wording


@pytest.mark.parametrize("locked", (True, False), ids=("locked", "native"))
@pytest.mark.parametrize("lane", LANES, ids=lambda t: t.name)
@pytest.mark.parametrize("topic,wording", WORDINGS)
def test_every_request_for_an_authority_question_carries_the_guard(
        topic, wording, lane, locked, state):
    case = Case(f"authority_{topic}", wording, "", GUARD, locked=locked)
    bus = console(case, state, lane=lane)
    if not bus.requests:
        assert bus.source in CODE_STAGES, (wording, bus.source)
        return
    for request in bus.requests:
        assert any(persona.SYSTEM_CAPABILITY_GUARD in (m.get("content") or "")
                   for m in request.get("messages", [])), (
            wording, lane.name, locked, bus.source)
