# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A rollback answer identifies real cache archives from their metadata.

The archive table exercises the record and the router with actual gzip tar
files. Package history and the cache location belong to each test; no package
operation or model runs. Unreadable identity must remain unknown in the answer.
"""
import io
import tarfile
from types import SimpleNamespace

import pytest

from intergen import package_questions
from intergen.tests.test_the_keyword_builders_hand_each_tool_its_object import (
    _no_wiki_index, stage)  # noqa: F401
from pkm.archive_names import archive_filename


def write_archive(path, metadata, member=".PKGINFO"):
    with tarfile.open(path, "w:gz") as archive:
        raw = metadata.encode()
        info = tarfile.TarInfo(member)
        info.size = len(raw)
        archive.addfile(info, io.BytesIO(raw))
    return path


class _Record(package_questions.PackageRecord):
    def installed(self, name):
        return {"version": "3.0", "release": 1}

    def history(self, name):
        return [{"operation": "upgrade", "package_name": "widget",
                 "old_version": "1.0", "new_version": "3.0",
                 "timestamp": "2026-11-01", "success": True}]

    def index_entry(self, name):
        return {"version": "3.0", "release": 1}


@pytest.fixture
def cache(tmp_path, monkeypatch):
    import pkm.repo
    monkeypatch.setattr(pkm.repo, "RepoManager", lambda **_: SimpleNamespace(
        rollback_dir=lambda: tmp_path))
    return tmp_path


def _answer_through_router(stage_, record):
    router, calls, _launcher = stage_
    router._pkm_record = record
    result = router._try_keyword_match("roll back widget")
    assert result.handled and not result.used_llm
    assert result.answer_linkage.renderer == "pkm_record"
    assert calls == []
    return result.text


@pytest.mark.parametrize("names", [
    ["widget"], ["widget-2"], ["widget", "widget-2"],
    ["widget-extra"], ["widget", "widget-extra"],
], ids=["exact", "numeric-sibling", "exact-and-numeric-sibling",
        "alphabetic-sibling", "exact-and-alphabetic-sibling"])
def test_only_the_requested_package_is_a_rollback_copy(cache, stage, names):
    paths = {}
    for name in names:
        paths[name] = write_archive(cache / archive_filename(name, "1.0", 1),
                                    f"pkgname = {name}\npkgver = 1.0\npkgrel = 1\n")
    record = _Record()
    expected = [("1.0", 1, paths["widget"])] if "widget" in names else []
    assert record.rollback_copies("widget") == expected
    answer = _answer_through_router(stage, record)
    assert answer == package_questions.rollback_answer("widget", record)
    if expected:
        assert f"a copy of 1.0-1 in its rollback cache ({paths['widget']})" in answer
    else:
        assert "holds no copy of an earlier release of widget" in answer
    for name, path in paths.items():
        if name != "widget":
            assert str(path) not in answer


@pytest.mark.parametrize("member", [".PKGINFO", "./.PKGINFO"])
def test_the_copy_version_and_release_come_from_its_metadata(cache, stage, member):
    path = write_archive(cache / "widget-0.1-9.igos.tar.gz",
                         "pkgname = widget\npkgver = 2.0\npkgrel = 4\n", member)
    record = _Record()
    assert record.rollback_copies("widget") == [("2.0", 4, path)]
    answer = _answer_through_router(stage, record)
    assert f"a copy of 2.0-4 in its rollback cache ({path})" in answer
    assert "a copy of 0.1-9" not in answer


@pytest.mark.parametrize("metadata,member", [
    ("", ".PKGINFO"),
    ("pkgname = widget\npkgrel = 1\n", ".PKGINFO"),
    ("pkgver = 1.0\npkgrel = 1\n", ".PKGINFO"),
    ("pkgname = widget\npkgver = 1.0\n", ".PKGINFO"),
    ("pkgname = widget\npkgver = 1.0\npkgrel = invalid\n", ".PKGINFO"),
    ("pkgname = widget\npkgver = 1.0\npkgrel = 1\nsize = invalid\n", ".PKGINFO"),
    ("payload", "payload.txt"),
    (None, ".PKGINFO"),
], ids=["empty", "no-version", "no-name", "no-release", "bad-release",
        "invalid-metadata", "no-metadata", "not-an-archive"])
def test_an_unreadable_archive_identity_is_said_unknown(cache, stage, metadata,
                                                       member):
    path = cache / "widget-1.0-1.igos.tar.gz"
    if metadata is None:
        path.write_bytes(b"not a package archive")
    else:
        write_archive(path, metadata, member)
    record = _Record()
    with pytest.raises(package_questions.RecordUnreadable, match="could not be read"):
        record.rollback_copies("widget")
    answer = _answer_through_router(stage, record)
    assert "is not known" in answer and str(path) in answer
    assert "holds no copy" not in answer
    assert "pkm kept a copy" not in answer
    assert "pkm upgrade --archive" not in answer
