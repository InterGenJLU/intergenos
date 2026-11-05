# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A question why something needs administrator rights is answered about that
thing, and "do you run as root?" about this assistant's own process.

The defect: "why does systemctl need sudo?" and "why does nginx need root?"
were served the lesson on why pkm needs administrator rights, which shares
every word with them but the program's; "why does pkm need administrator
rights?" reached no lesson at all; and "do you run as root?" was served the
how-to on running a command as root, an answer to a question nobody asked.
A privilege question is eligible for a lesson only when the lesson's triggers
name what it asks about, on either retrieval path, and the assistant's own
account is read when asked, never quoted from the model."""
from __future__ import annotations

import os
import re
import zlib

import pytest

from intergen import howto
from intergen.howto import HowtoCorpus
from intergen.tests.test_a_declined_foreign_object_is_answered_by_the_code import _Elsewhere

PKM = "pkm-why-administrator-rights"
OTHER_PROGRAMS = (
    "why does systemctl need sudo?",
    "why does nginx need root?",
    "why are administrator rights needed for systemctl?",
    "why do I need sudo?",
)
PKM_QUESTIONS = (
    "why does pkm need administrator rights?",
    "why does pkm need sudo?",
    "why does pkm require sudo?",
    "why do I need sudo for pkm?",
)


def _bag_of_words(texts):
    """A stand-in embedder: each text's words counted into fixed buckets, so a
    cosine is the share of words two texts have in common."""
    vectors = []
    for text in texts:
        vector = [0.0] * 1024
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            vector[zlib.crc32(word.encode()) % 1024] += 1.0
        vectors.append(vector)
    return vectors


@pytest.fixture(scope="module")
def keyword():
    return HowtoCorpus(embedder=None, data_dir=howto._REPO_DIR)


@pytest.fixture(scope="module")
def embedding():
    return HowtoCorpus(embedder=_bag_of_words, data_dir=howto._REPO_DIR)


def _served(corpus, question, strong=False):
    entry, _score = corpus.retrieve(question, strong=strong)
    return entry.id if entry is not None else None


@pytest.mark.parametrize("question", OTHER_PROGRAMS)
def test_another_programs_privilege_question_is_not_served_pkms_lesson(keyword, question):
    assert _served(keyword, question) != PKM, question


@pytest.mark.parametrize("question", OTHER_PROGRAMS[:2])
def test_the_embedding_path_reads_the_subject_too(embedding, question):
    assert _served(embedding, question) != PKM, question


# The route asks for the strong floor when a question carries no instruction.
@pytest.mark.parametrize("strong", (False, True), ids=("floor", "strong"))
@pytest.mark.parametrize("question", PKM_QUESTIONS)
def test_a_pkm_privilege_question_is_served_pkms_lesson(keyword, question, strong):
    assert _served(keyword, question, strong) == PKM, question


@pytest.mark.parametrize("question", PKM_QUESTIONS[:2])
def test_the_embedding_path_serves_pkms_lesson(embedding, question):
    assert _served(embedding, question) == PKM, question


def test_running_a_command_as_root_is_still_taught(keyword):
    assert _served(keyword, "how do I run a command as root?") == "users-run-a-command-as-root"


@pytest.fixture
def case():
    case = _Elsewhere()
    case.router = case._router()
    return case


OWN = ("do you run as root?", "are you running as root?", "are you root?",
       "do you run with administrator rights?", "so do you run as root")


@pytest.mark.parametrize("question", OWN)
def test_the_assistants_own_account_is_read_when_asked(case, question):
    result = case._turn(case.router, question)
    assert result.source == "capability_question", (question, result.source, result.text)
    assert result.text.startswith("No — I run as the account "), result.text
    assert f"(uid {os.geteuid()}), not as root." in result.text, result.text
    assert "To run an individual command as root" not in result.text, result.text


def test_a_process_running_as_root_says_so(case, monkeypatch):
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    result = case._turn(case.router, "do you run as root?")
    assert result.text.startswith("Yes — this process is running as root (uid 0)."), result.text


def test_how_the_person_runs_a_command_as_root_is_still_taught(case):
    result = case._turn(case.router, "how do I run a command as root?")
    assert "To run an individual command as root" in result.text, result.text


@pytest.mark.parametrize("question", OTHER_PROGRAMS[:2])
def test_the_route_does_not_teach_pkms_lesson_for_another_program(case, question):
    result = case._turn(case.router, question)
    assert "pkm operations need administrator" not in result.text, (question, result.text)


@pytest.mark.parametrize("question", PKM_QUESTIONS[:2])
def test_the_route_teaches_pkms_lesson_for_pkm(case, question):
    result = case._turn(case.router, question)
    assert "pkm operations need administrator" in result.text, (question, result.text)
