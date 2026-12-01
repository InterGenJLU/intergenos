# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""What questions retain the measured form and its precedence."""

import importlib

import pytest


def read(text):
    reader = getattr(importlib.import_module("intergen.request_asked"), "read_what_form", None)
    assert callable(reader), "what-form reader is absent"
    return reader(text)


@pytest.mark.parametrize(("text", "expected"), [
    ("what does swap mean", "means"),
    ("what is swap short for", "means"),
    ("what is using my memory", "doing"),
    ("what's eating the disk", "doing"),
    ("what fills the system drive", "doing"),
    ("what is the load", "is"),
    ("what's my ip", "is"),
    ("what do i have installed", "do"),
    ("what kernel is this", "noun"),
    ("tell me what is using the disk", "doing"),
    ("can you tell me what is using the disk", "doing"),
    ("is the firewall on", ""),
    ("show me what is using the disk", ""),
])
def test_measured_questions(text, expected):
    assert read(text) == expected


@pytest.mark.parametrize("word", ["mean", "meaning", "means", "meant"])
def test_meaning_words_take_precedence_and_are_not_bounded_to_five_words(word):
    assert read(f"what is using this thing supposed to {word}") == "means"


@pytest.mark.parametrize("pair", ["short for", "stand for", "stands for"])
def test_meaning_pairs_must_be_adjacent(pair):
    assert read(f"what is using this thing as a word {pair}") == "means"
    first, second = pair.split()
    assert read(f"what {first} something {second}") == "noun"


@pytest.mark.parametrize("word", [
    "blocking", "causing", "consuming", "doing", "draining", "eating", "filling",
    "happening", "hogging", "holding", "keeping", "making", "slowing", "taking", "using",
    "blocks", "causes", "consumes", "drains", "eats", "fills", "happens", "hogs",
    "holds", "keeps", "makes", "slows", "takes", "uses",
])
@pytest.mark.parametrize("before", [0, 4, 5])
def test_doing_words_in_the_first_five_words_after_what(word, before):
    expected = "doing" if before < 5 else "noun"
    assert read("what " + "thing " * before + word) == expected


@pytest.mark.parametrize("word", [
    "is", "are", "was", "were", "am", "be", "been", "being", "isn't", "aren't",
])
def test_be_next_to_what(word):
    assert read(f"what {word} this thing") == "is"


@pytest.mark.parametrize("word", ["can", "could", "did", "do", "does", "should", "will", "would"])
def test_do_next_to_what(word):
    assert read(f"what {word} this thing") == "do"


@pytest.mark.parametrize(("text", "expected"), [
    ("", ""), ("memory?", ""), ("what", "noun"),
    ("whats my ip", "is"), ("what’s my ip", "noun"),
    ("WHAT IS USING THE DISK?", "doing"),
    ("hey, what is the load", "is"),
    ("please can you tell me what is using the disk", "doing"),
    ("what is one two three using", "doing"),
    ("what is one two three four using", "is"),
    ("what is using swap meaning", "means"),
    ("what should users mean", "means"),
    ("what does swap stand far for", "do"),
    ("what is swap short-for", "means"),
    ("what meaningful uses2 usingly", "noun"),
    ("why what is using the disk", ""),
    ("who's asking what is using the disk", ""),
    ("have you asked what is using the disk", ""),
    ("how do i see what is using the disk", ""),
    ("run a command showing what is using the disk", ""),
    ("showing what is using the disk", ""),
    ("what does uname print", ""),
    ("tell me what is in /tmp/example", ""),
])
def test_frame_boundaries_and_precedence(text, expected):
    assert read(text) == expected
