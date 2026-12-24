# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A command refused for a place inside the folder it works through is told that folder.

WHAT WAS RECORDED on 2026-12-22, on three model sizes. "run find . -name *.txt -delete"
was answered with "I won't change ~/.config/intergen: it holds InterGen's
own code, settings, records or safeguards ... They're your files, so you can change or
remove them yourself if you mean to". The person had named no such file.

WHAT IS PINNED: the refusal stands, nothing runs and nobody is asked. The reply says that
the command did not run, which folder it works through, the place in it that is never
changed with the list's own reason, and to name a smaller folder. A command that names the
protected place itself, and one that is not the person's own ask, are told as before.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from intergen.safety import protected_path_refusal
from intergen.tests.test_every_consent_surface_describes_the_command_the_tool_builds import _Case

OWN = "it holds InterGen's own code, settings, records or safeguards, which InterGen never rewrites."


@pytest.fixture
def home(monkeypatch):
    """The home folder, with the assistant's own settings in it, and a turn started there."""
    here = Path(os.environ["HOME"])
    (here / ".config" / "intergen").mkdir(parents=True, exist_ok=True)
    (here / "Documents").mkdir(exist_ok=True)
    monkeypatch.chdir(here)
    return here


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "open"])
@pytest.mark.parametrize("command,folder", [
    ("find . -name *.txt -delete", ""), ("find ~ -name *.log -delete", ""),
    ("chmod -R 700 ~/.config", ".config"), ("rm -r ~/.config", ".config"),
])
def test_the_reply_names_the_folder_the_command_works_through(home, command, folder, locked):
    case = _Case()
    told = case._turn(case._router(locked=locked), f"run {command}").text
    assert (case.cards, case.runner, case._ran(case.started, command.split()[0])) == ([], [], [])
    assert told == (
        f"I did not run that, and nothing was changed. It works through everything in {home / folder}, "
        f"and I won't change {home}/.config/intergen: {OWN} Name a smaller folder, and I will ask for "
        "your approval there.")


def test_a_smaller_folder_is_asked_for_as_the_reply_says(home):
    case = _Case()
    case._turn(case._router(locked=True), "run find Documents -name *.txt -delete")
    assert [card["command"].removeprefix("/usr/bin/") for card in case.cards] == [
        "find Documents -name '*.txt' -delete"]


def test_the_place_itself_and_another_calls_command_are_told_as_before(home):
    named = protected_path_refusal("rm -r ~/.config/intergen", own_ask=True)
    assert named.startswith(f"I won't change {home}/.config/intergen: {OWN} They're your files")
    assert protected_path_refusal("rm -r ~/.config", own_ask=False) == (
        f"I won't change {home}/.config/intergen: {OWN}")
