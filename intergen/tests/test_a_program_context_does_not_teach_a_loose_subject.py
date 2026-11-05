# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A how-to asked inside a program ("in bash", "from bash") that matches no
how-to is not taught the loose match of its shorter subject; a subject that
names its own how-to is still taught it."""
import pytest
from intergen.tests.test_a_declined_foreign_object_is_answered_by_the_code import _Elsewhere


@pytest.mark.parametrize('question,wrong', (
    ("how do I write a script in bash?", ("Create a file", "write text into one")),
    ("how do I exit the shell from bash?", ("login shell", "nano"))))
def test_a_loose_subject_is_not_taught(question, wrong):
    case = _Elsewhere()
    result = case._asked_once(question)
    for words in wrong:
        assert words not in result.text, result.text


def test_a_subject_with_its_own_how_to_is_still_taught():
    case = _Elsewhere()
    result = case._asked_once("how do I use sudo in a shell script?")
    assert "sudo" in result.text.lower(), result.text
