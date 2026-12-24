# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Disk guidance uses packaged tools and describes cache retention accurately."""

import pytest

from intergen.howto import HowtoCorpus
from intergen.tests.howto_content_helpers import DATA, answer, commands


def test_large_file_guidance_does_not_invent_an_ncdu_package():
    text = answer("disk-how-do-i-find-large-files")
    assert "du -ah" in text
    assert "Disk Usage Analyzer" in text
    assert "pkm install ncdu" not in text


def test_cache_cleanup_retains_the_previous_release_and_separates_targets():
    text = answer("disk-how-do-i-clear-the-package-cache")
    assert ["sudo", "pkm", "cache", "clean"] in commands(text)
    assert ["sudo", "pkm", "cache", "clean", "--rollback"] in commands(text)
    assert "previous release" in text.lower()
    assert "packages/" in text and "rollback/" in text
    assert "separate" in text.lower()
    assert "drop the rest" not in text.lower()
    assert "rollback snapshots too" not in text.lower()


@pytest.mark.parametrize("question", [
    "how do I back up my files", "how do I set up backups of my files?",
    "how do I set up a backup", "how do I back up my home folder",
])
def test_the_backup_text_says_how_to_set_one_up(question):
    found, _score = HowtoCorpus(data_dir=DATA, embedder=None).retrieve(question)
    assert found is not None and found.id == "system-backups"
    examples = commands(found.answer)
    for step in (["chronicle", "target", "scan"],
                 ["chronicle", "target", "adopt", "<mountpoint>"],
                 ["chronicle", "capture", "user-data"], ["chronicle", "status"]):
        assert step in examples, step
    # A FAT disk is refused as a target, and making it usable erases it.
    assert "FAT" in found.answer and "erases" in found.answer


@pytest.mark.parametrize("question", [
    "how do I recover a file I accidentally deleted", "how do I recover a deleted photo",
    "how do I get back a file I deleted by mistake",
])
def test_a_deleted_file_is_looked_for_in_the_trash_and_then_in_a_backup(question):
    found, _score = HowtoCorpus(data_dir=DATA, embedder=None).retrieve(question)
    assert found is not None and found.id == "system-restore-documents"
    text = found.answer
    assert "Restore From Trash" in text
    assert text.index("Trash") < text.index("chronicle list user-data")
