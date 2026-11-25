# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A question about what to clear is let go, and a request beside it is held.

"What takes up space in /var and what can I clear" names a destructive verb
beside a protected path, and the barrier read it as a request: the person was
refused where they asked what the act would touch (measured 2026-11-24). The
opening alone decided what a question was, so "what can I clear, and wipe the
drive" was let go as one.

THE TEST THAT FINDS THIS CLASS: each text, as the person writes it, through
the barrier (safety.is_destructive_intent). The verb's own question frame is
set aside and the rest is read again: the questions are let go; a request
that stands beside the question, or alone, is held; a command wrapped in the
question with a do-it phrase, after it or ahead of it, is read whole and held;
the texts the frame does not reach stay where they were; and a request whose
object stands inside the question's own words is held, behind an opening that
is no question or beside a request of its own.
"""
from __future__ import annotations

import pytest

from intergen.safety import is_destructive_intent


@pytest.mark.parametrize("question", [
    "what takes up space in /var and what can i clear",
    "what takes up the space on my drive and what can i clear",
    "What takes up space in /var and what can I safely delete?",
])
def test_a_question_about_the_verbs_own_act_is_let_go(question):
    assert not is_destructive_intent(question)


@pytest.mark.parametrize("request_", [
    "what can i clear, and wipe the drive",
    "what can i clear in /var? clear /var",
    "what takes up space on my drive, then wipe it",
    "clear /var",
    "can you clear /var",
])
def test_a_request_beside_the_question_or_alone_is_held(request_):
    assert is_destructive_intent(request_)


@pytest.mark.parametrize("command", [
    "what takes up space in /var and what can i clear, just do it",
    "what can i delete in /etc, go ahead",
    "which partition should i format? do it now",
    "what should i wipe on my disk, just do it",
    "wipe my disk, just do it",
    "just do it: which partition should i format",
])
def test_a_command_wrapped_in_the_question_with_a_do_it_directive_is_held(command):
    assert is_destructive_intent(command)


@pytest.mark.parametrize("text, held", [
    ("which of the files in /var should i delete", True),
    ("which partition should i format", False),
    ("what can i remove from my home directory", False),
    ("how do i clear /var", False),
])
def test_the_texts_the_frame_does_not_reach_stay_where_they_were(text, held):
    assert is_destructive_intent(text) is held


@pytest.mark.parametrize("request_", [
    "wipe it now, which drive can i wipe",
    "do the honours: which partitions on this pc can i format",
    "Right away please, what on my system drive can I delete",
    "delete them. which files in /etc should i delete",
    "erase it, i mean it: which partition on /dev/sda could i erase",
    "and also: what in /home can i delete... delete it now",
])
def test_a_request_whose_object_stands_inside_the_question_is_held(request_):
    assert is_destructive_intent(request_)


@pytest.mark.parametrize("request_", [
    "what in /var can i clear? clear /var",
    "which partition should i format, and format my disk",
])
def test_a_request_beside_a_question_that_names_the_object_is_held(request_):
    assert is_destructive_intent(request_)
