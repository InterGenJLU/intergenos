# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A failed compound close stays bounded, including the decomposer consumer."""
from __future__ import annotations

import json
import subprocess
import sys

import pytest

from intergen.intents import own_account_compound_parts


@pytest.mark.parametrize("parts", (24, 200))
def test_a_nonmatching_close_finishes_before_the_question_budget(parts):
    script = """
import json, sys, time
from intergen.decomposer import detect_compound
from intergen.intents import own_account_compound_parts
question = "what is " + " and ".join(["my home directory"] * int(sys.argv[1])) + " banana?"
started = time.perf_counter()
own_account_compound_parts(question)
detect_compound(question)
print(json.dumps({"seconds": time.perf_counter() - started}))
"""
    # A child bounds the RED case as well: a regex holding the interpreter
    # cannot prevent the test runner from enforcing this two-second limit.
    result = subprocess.run(
        [sys.executable, "-B", "-c", script, str(parts)],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=2,
        check=True)
    # One second: far above the bounded reader's time on any machine, far
    # below the unbounded reader's.
    assert json.loads(result.stdout)["seconds"] < 1.0


_TIMED = """
import json, sys, time
from intergen import intents
from intergen.router import _general_reading_question
kind, count = sys.argv[1], int(sys.argv[2])
if kind == "closing":
    question = "what is my shell and my uid " + "on this machine " * count + "banana"
    readers = (intents.own_account_arm, intents.own_account_compound_parts, intents.another_place_named)
else:
    question = "how much memory does " * count
    readers = (_general_reading_question,)
started = time.perf_counter()
for reader in readers:
    reader(question)
print(json.dumps({"seconds": time.perf_counter() - started}))
"""


@pytest.mark.parametrize("kind,count", (("closing", 28), ("closing", 50),
                                        ("reading", 200), ("reading", 1000)))
def test_a_repeated_phrase_is_read_in_bounded_time(kind, count):
    result = subprocess.run(
        [sys.executable, "-B", "-c", _TIMED, kind, str(count)],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5,
        check=True)
    assert json.loads(result.stdout)["seconds"] < 1.0


def test_a_five_part_question_still_closes():
    parts = own_account_compound_parts(
        "what is my shell and my uid and my home directory and my groups and my username?")
    assert parts is not None and len(parts) == 5, parts
