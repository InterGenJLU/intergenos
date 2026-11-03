# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The largest files, and what takes the space under a named folder, are
answered from the bounded disk-usage probe; and the keyword stage answers a
disk question it cannot build a command for from the same probe.

The history: the shell-free run_command refuses a pipeline, so the command
table's "du ... | sort | head" lines were answered with the refusal itself;
each became one argv or left the table, and "largest files" and "eating my
disk" have mapped to no command since (the command table's class, October
2026). The direct-answer stage then gained the bounded read-only probe
(intergen.disk_usage), which answers where the space went over the root and
the home. What was left, measured 2026-11-03 at this lane's base:

  * "what are the largest files in my home directory" was answered with the
    largest FOLDERS: the probe reported consumers, never files;
  * a folder the question names ("in ~/Downloads", "my downloads folder")
    was not its scope: the answer covered the root and the home;
  * on the compound path, which does not ask the direct-answer stage, "find
    the largest files in my home folder" and "what is taking up all the space
    in my home folder" were claimed by the keyword stage, built no command,
    and went on to the model.

The probe's one walk now keeps the largest regular files it reads, and one
directory (the named one, else the home) is answered by one walk of it. The
keyword stage, when its builder builds nothing for a disk question, answers
it from the probe, with no command run.

THE TEST THAT FINDS THIS CLASS: a scratch tree of known sizes is measured by
the probe and answered as each question names it, and each question is asked
of the keyword stage as a compound clause reaches it, with the registry
recording every call: none is made, and the answer names the scratch files.
The probe's module has no path to a shell, the negative control beside the
executor's own refusal of a pipeline (test_executor_shell_free.py).
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from intergen import disk_usage as du
from intergen.tests.test_the_keyword_builders_hand_each_tool_its_object import (  # noqa: F401
    _no_wiki_index, stage)

MIB = 1024 * 1024


def _write(path: Path, size: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(b"\0" * size)


@pytest.fixture()
def tree(tmp_path, monkeypatch):
    """A home of known sizes: the largest file deep in a folder, a hard link
    counted once, a symlink to the largest file never followed."""
    home = tmp_path / "home"
    _write(home / "Videos" / "film.mkv", 5 * MIB)
    _write(home / "Downloads" / "disk.iso", 3 * MIB)
    _write(home / "Downloads" / "old" / "notes.tar", 2 * MIB)
    _write(home / "Documents" / "report.pdf", 1 * MIB)
    os.link(home / "Documents" / "report.pdf", home / "Documents" / "report-copy.pdf")
    os.symlink(home / "Videos" / "film.mkv", home / "film-link.mkv")
    monkeypatch.setenv("HOME", str(home))
    return home


def test_the_walk_keeps_the_largest_files_it_reads(tree):
    report = du.probe(str(tree), size_kind="apparent", max_entries=3)
    assert [(Path(e.path).name, e.size) for e in report.largest_files] == [
        ("film.mkv", 5 * MIB), ("disk.iso", 3 * MIB), ("notes.tar", 2 * MIB)]


def test_the_largest_files_under_a_directory_are_answered(tree):
    text = du.answer("both", files=True, size_kind="apparent", max_entries=3)
    assert text.splitlines()[0] == (
        "The largest files under ~: ~/Videos/film.mkv 5.0 MiB, "
        "~/Downloads/disk.iso 3.0 MiB, ~/Downloads/old/notes.tar 2.0 MiB.")
    assert text.splitlines()[-1] == "This is a complete measurement within the probe's bounds."


def test_a_named_directory_is_the_scope(tree):
    text = du.answer("both", directory="~/Downloads", size_kind="apparent")
    assert text.splitlines()[:2] == [
        "~/Downloads holds 5.0 MiB.",
        "The largest in it: ~/Downloads/old 2.0 MiB."]
    assert du.answer("both", directory=str(tree / "nowhere")) == (
        "There is no directory ~/nowhere on this machine to measure.")


#: (the question, the first line of its answer)
QUESTIONS = (
    ("what are the largest files in my home directory",
     "The largest files under ~: ~/Videos/film.mkv"),
    ("show me the biggest files", "The largest files under ~: ~/Videos/film.mkv"),
    ("what is taking up the space in my downloads folder", "~/Downloads holds"),
    ("what are the largest files in ~/Downloads",
     "The largest files under ~/Downloads: ~/Downloads/disk.iso"),
)


@pytest.mark.parametrize("question,first", QUESTIONS, ids=[q[0] for q in QUESTIONS])
def test_the_direct_answer_reads_the_files_and_the_folder_asked_for(stage, tree,
                                                                    question, first):
    router, calls, _launcher = stage
    router._DISK_USAGE_BUDGET_S = 2.0
    text = router._da_disk_usage(question)
    assert text is not None and text.startswith(first), (question, text)


#: Claimed by the keyword stage and built no command at the base; a line of
#: the probe's answer.
CLAUSES = (
    ("find the largest files in my home folder",
     "The largest files under ~: ~/Videos/film.mkv 5.0 MiB"),
    ("what is taking up all the space in my home folder", "Your home ("),
)


@pytest.mark.parametrize("clause,first", CLAUSES, ids=[c[0] for c in CLAUSES])
def test_the_keyword_stage_answers_a_disk_question_from_the_probe(stage, tree,
                                                                  clause, first):
    router, calls, _launcher = stage
    router._DISK_USAGE_BUDGET_S = 2.0
    calls.clear()
    result = router._try_keyword_match(clause)
    assert calls == [], ("a command was dispatched", calls)
    assert result.handled and any(line.startswith(first)
                                  for line in result.text.splitlines()), (
        clause, result.text)


def test_the_probe_has_no_path_to_a_shell():
    source = Path(du.__file__).read_text(encoding="utf-8")
    for word in ("subprocess", "os.system", "popen", "shell="):
        assert word not in source, word
