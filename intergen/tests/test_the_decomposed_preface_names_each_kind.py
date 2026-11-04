# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The preface describes the parts and meets the first answer without a gap."""

import re

import pytest

from intergen.decomposer import decomposition_preface
from intergen.tests.test_the_decomposed_answer_says_what_it_does import (
    INDEPENDENT, PRINTED, SURFACES, _parts, _turn,
)


MIXED = "run uname -r and what year was Linux created?"
TURNS = [
    (INDEPENDENT, "I see two questions."),
    (PRINTED, "I see two things you'd like done."),
    (MIXED, "I see one question and one thing you'd like done."),
]


@pytest.mark.parametrize("surface", SURFACES)
@pytest.mark.parametrize("ask,prefix", TURNS)
def test_the_surface_names_the_kinds_of_parts(surface, ask, prefix):
    text, _prompts, _outputs = _turn(surface, ask)
    assert _parts(text) == 2, text
    assert text.startswith(prefix), text


@pytest.mark.parametrize("surface", SURFACES)
@pytest.mark.parametrize("ask,_prefix", TURNS)
def test_no_empty_line_precedes_the_first_answer(surface, ask, _prefix):
    text, _prompts, _outputs = _turn(surface, ask)
    assert re.match(r"[^\n]+\n\*\*1\.\*\* ", text), repr(text)
    assert "\n\n**2.** " in text, text


@pytest.mark.parametrize("parts,prefix", [
    (["what is my hostname?", "what is my shell?"], "I see two questions."),
    (["please what is my hostname?", "am I in wheel?"], "I see two questions."),
    (["can I use sudo?", "is authentication cached?"], "I see two questions."),
    (["how does sudo work?", "where is its configuration?", "why does it ask?"],
     "I see 3 questions."),
    (["what is my hostname?"] * 5, "I see 5 questions."),
    (["run uname -r", "show my files"], "I see two things you'd like done."),
    (["run uname -r", "show my files", "list my services"],
     "I see 3 things you'd like done."),
    (["run uname -r"] * 5, "That's a lot to tackle at once — 5 actions."),
    (["run uname -r", "what is my hostname?"],
     "I see one question and one thing you'd like done."),
    (["what is my hostname?", "what is my shell?", "run uname -r"],
     "I see two questions and one thing you'd like done."),
    (["run uname -r", "show my files", "what is my hostname?"],
     "I see one question and two things you'd like done."),
    (["what is my hostname?"] * 3 + ["run uname -r"] * 2,
     "I see 3 questions and two things you'd like done."),
])
def test_the_preface_counts_each_kind_across_its_size_branches(parts, prefix):
    assert decomposition_preface(parts).startswith(prefix)
