# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Installed-status questions use the package record on both routing floors."""
from types import SimpleNamespace

import pytest

from intergen.package_questions import PackageRecord, asked
from intergen.router import ConversationRouter
from intergen.tests.test_an_availability_question_is_answered_from_the_package_record import (
    ABSENT, AVAILABLE, INSTALLED, _Record, _answered_in_code,
    _no_wiki_index, turn)  # noqa: F401


FORMS = [
    "is {name} installed?", "Is the {name} package installed?",
    "check if {name} is installed", "check whether the {name} package is installed",
    "see if {name} is installed", "see whether {name} is installed",
    "do I have {name} installed?", "do we have the {name} package installed?",
    "do you have {name} installed?", "is {name} app installed?",
    "is {name} installed please?",
    # Asked once more at its end, or told as a statement with that question.
    "checking whether {name} is installed, is it?", "is {name} installed, or not?",
    "I'm checking whether {name} is installed", "check whether {name} is installed, is it",
    "{name} is installed, isn't it?", "the {name} package is installed on this machine, right?",
]


@pytest.mark.parametrize("typed", [
    "everything is installed, right?", "htop is installed", "it is installed, isn't it?",
    "the update is installed and running, isn't it?"])
def test_a_statement_is_the_question_only_with_a_name_and_the_question_behind_it(typed):
    assert asked(typed) is None


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("name,expected", [
    ("steam", AVAILABLE), ("htop", INSTALLED), ("photoshop", ABSENT),
], ids=["available", "installed", "absent"])
def test_the_installed_question_is_answered_without_a_model(turn, form, name, expected):
    assert _answered_in_code(*turn(form.format(name=name))) == expected


@pytest.mark.parametrize("record,said", [
    (_Record(db_error="database unreadable"), "is not known: database unreadable"),
    (_Record(index_error="index unreadable"), "package index could not be read"),
], ids=["database-unreadable", "index-unreadable"])
def test_an_unreadable_record_does_not_become_an_absence(turn, record, said):
    answer = _answered_in_code(*turn("is steam installed?", record))
    assert said in answer
    assert "lists no package" not in answer


@pytest.mark.parametrize("name,expected", [
    ("steam", AVAILABLE), ("htop", INSTALLED), ("photoshop", ABSENT),
])
def test_the_answer_reads_the_database_pkm_writes(turn, tmp_path, monkeypatch,
                                               name, expected):
    import pkm.database
    import pkm.repo
    path = tmp_path / "pkm.db"
    db = pkm.database.PackageDB(db_path=path)
    db.add_installed("htop", "3.4.1", release=1)
    db.close()
    monkeypatch.setattr(pkm.database, "DB_PATH", path)
    repo = SimpleNamespace(indexes={"test": {}}, get_package=lambda name: (
        {"name": "steam", "version": "1.0", "release": 11}
        if name == "steam" else None))
    monkeypatch.setattr(pkm.repo, "RepoManager", lambda **_: repo)
    assert _answered_in_code(*turn(f"is {name} installed?", PackageRecord())) == expected


def test_a_resolved_package_reference_uses_the_same_record(turn, monkeypatch):
    monkeypatch.setattr(ConversationRouter, "_resolved_referent", lambda self: "htop")
    assert _answered_in_code(*turn("is it installed?")) == INSTALLED
