# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A curated subject grounds a question that carries its keyword in an
inflected or prefixed form, and still grounds nothing on a word that only
contains the keyword.

The whole-word matcher ended "tar" in "start" grounding the archive facts, and
with it every inflected and prefixed form of a keyword: "installing",
"reinstalling" and "installer" lost the install facts, "printing" the printing
facts, "decompress", "gzip" and "compressed" the archive facts, "iphone" and
"unmount" the external-media facts, "pairing" the bluetooth facts; "compiling"
and "automating" never had theirs. The forms are a bounded table beside the
keywords (reference.KEYWORD_FORMS), never free stemming. "updating" has no
keyword of its own in the map, so it has no form here.

THE TEST THAT FINDS THIS CLASS: each named form grounds its subject, and each
word that only contains a keyword — "display", "amount", "help me",
"description", "repair", "stopwatch", "transcript", "blueprint", "telephone" —
grounds none.
"""
from __future__ import annotations

import pytest

from intergen import reference
from intergen.reference import ReferenceIndex, keyword_in

# Read by name so a tree without the table runs the cases (and fails them).
KEYWORD_FORMS = getattr(reference, "KEYWORD_FORMS", {})

#: (question, the subject its keyword's form names)
FORMS = (
    ("how do I go about installing gimp", "install software"),
    ("is reinstalling firefox safe", "install software"),
    ("how do I reinstall firefox", "install software"),
    ("the installer keeps failing", "install software"),
    ("removing packages I no longer use", "install software"),
    ("printing is stuck", "printing"),
    ("how do I cancel printing", "printing"),
    ("how do I decompress this file", "archives"),
    ("how do I gzip a folder", "archives"),
    ("the compressed folder won't open", "archives"),
    ("how do I import pictures from my iphone", "phone photos / external media"),
    ("how do I unmount a drive", "phone photos / external media"),
    ("pairing mode will not start", "bluetooth"),
    ("compiling a kernel module", "scripting / building from source"),
    ("automating my backups", "scripting / building from source"),
)
#: A word that contains a keyword and is not it.
NEGATIVES = (
    "my display is flickering",
    "what is the amount of free space",
    "can you help me",
    "show me the description of this package",
    "how do I repair a broken file system",
    "the stopwatch app is slow",
    "read me the transcript of the meeting",
    "a blueprint of the house",
    "what are the telephone support hours",
)


def _subject(question: str) -> str | None:
    """The subject lookup's choice, read back from the block it returns."""
    block = ReferenceIndex().lookup(question)
    if block is None:
        return None
    return block.splitlines()[0].removeprefix("Subject: ")


@pytest.mark.parametrize("question,subject", FORMS)
def test_a_keywords_form_grounds_its_subject(question, subject):
    assert _subject(question) == subject


@pytest.mark.parametrize("question", NEGATIVES)
def test_a_word_that_only_contains_a_keyword_grounds_nothing(question):
    assert _subject(question) is None


def test_every_form_belongs_to_a_curated_keyword():
    keywords = {kw.strip() for cap in reference._CAPABILITIES for kw in cap.keywords}
    assert set(KEYWORD_FORMS) <= keywords, set(KEYWORD_FORMS) - keywords


def test_every_form_matches_itself_as_a_word():
    """No form is written so that it can never match."""
    for keyword, forms in KEYWORD_FORMS.items():
        for form in forms:
            assert keyword_in(keyword, f"about {form} here".lower()), form
