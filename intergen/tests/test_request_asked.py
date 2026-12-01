# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Action and state readings keep the distinction on the same subject."""

import importlib
import importlib.util
from pathlib import Path
import subprocess
import sys

import pytest


def read(text):
    name = "intergen.request_asked"
    assert importlib.util.find_spec(name) is not None, "request reader is absent"
    return importlib.import_module(name).read_request_asked(text)


@pytest.mark.parametrize(("question", "action", "action_flags"), [
    ("is the firewall on", "turn the firewall on", "AS"),
    ("is ssh running", "restart ssh", "A"),
    ("is bluetooth enabled", "enable bluetooth", "A"),
    ("is the disk mounted", "mount the disk", "A"),
    ("is the editor open", "open the editor", "A"),
    ("is the screen locked", "lock the screen", "A"),
    ("is the update pending", "update the packages", "A"),
    ("is the editor closed", "close the editor", "A"),
    ("is the printer connected", "connect the printer", "A"),
    ("is the package installed", "install the package", "A"),
])
def test_subject_asked_and_acted_on(question, action, action_flags):
    assert read(question) == "S"
    assert read(action) == action_flags


@pytest.mark.parametrize("word", ["open", "lock", "update"])
@pytest.mark.parametrize("be", [
    "is", "are", "was", "were", "am", "be", "been", "being", "isn't", "aren't",
])
@pytest.mark.parametrize("between", ["", "the ", "the current "])
def test_shared_words_are_states_after_a_nearby_be(word, be, between):
    assert read(f"{be} {between}{word}") == "S"


@pytest.mark.parametrize("word", ["open", "lock", "update"])
def test_be_outside_the_three_previous_words_does_not_change_the_reading(word):
    assert read(f"is the plain editor {word}") == "A"
    assert read(f"{word} is") == "A"


@pytest.mark.parametrize(("text", "expected"), [
    ("", ""),
    ("what is a firewall", ""),
    ("memory?", ""),
    ("OPEN THE EDITOR", "A"),
    ("is the editor OPEN?", "S"),
    ("open; close; restart", "A"),
    ("running active enabled", "S"),
    ("running; restart", "AS"),
    ("restart; running", "AS"),
    ("open the editor; is the update pending", "AS"),
    ("is open; lock", "S"),
    ("is open; please now lock", "AS"),
    ("is___open", "S"),
    ("is 1 2 open", "S"),
    ("is 1 2 3 open", "A"),
    ("reopen openness open2 1open opené", ""),
    ("open's", ""),
    ("isn't open", "S"),
    ("isn’t open", "A"),
    ("'open'", ""),
    ("open-close", "A"),
    ("open\nclosed", "AS"),
])
def test_flags_preserve_tokens_order_and_the_closed_vocabulary(text, expected):
    assert read(text) == expected


def test_reader_can_be_imported_before_the_classifier():
    assert importlib.util.find_spec("intergen.request_asked") is not None
    root = str(Path(__file__).resolve().parents[2])
    result = subprocess.run([
        sys.executable, "-I", "-B", "-c",
        "import sys; sys.path.insert(0, sys.argv[1]); "
        "from intergen.request_asked import read_request_asked; "
        "assert 'intergen.route_classifier' not in sys.modules; "
        "assert read_request_asked('is the firewall on') == 'S'; "
        "assert read_request_asked('turn the firewall on') == 'AS'", root,
    ], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
