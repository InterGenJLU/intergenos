# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Only a whole request for an everyday program names the guide outright."""

import pytest

from intergen import howto


PROGRAM_QUESTIONS = (
    "is there an app like word?",
    "is there a program similar to Microsoft Excel?",
    "is there something instead of PowerPoint?",
    "do you have an app like Outlook?",
    "do we have a program instead of Microsoft Office?",
    "do you have something similar to word?",
    "do we have an app like excel?",
    "is there a program like Microsoft PowerPoint?",
    "do you have a program similar to outlook?",
    "is there something like office?",
    "do we have something instead of Microsoft Word?",
    "do you have an app instead of Excel?",
)

UNCHANGED = (
    "is firefox installed",
    "is libreoffice installed",
    "install word",
    "open writer",
    "is there an app for editing photos",
    "is there a word for this feeling",
)


@pytest.mark.parametrize("question", PROGRAM_QUESTIONS)
def test_a_whole_program_alternative_names_the_guide(question):
    assert howto.named_outright(question) == "everyday-word-app"


@pytest.mark.parametrize("question", UNCHANGED)
def test_nearby_questions_keep_their_existing_road(question):
    assert howto.named_outright(question) == ""
