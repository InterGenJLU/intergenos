# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""pkm's record, as package_questions.PackageRecord reads it, says what it
could not read, never an absence in its place.

Measured at the record's reader before this change:

  * a rollback cache the process cannot list was read as an empty one: a glob
    of a directory the process may not read answers an empty list, so "roll
    back htop" was told the cache holds no earlier copy when nothing had been
    read;
  * a package index pkm refused (its signature, its age, its expiry) was
    reported as "no package index has been synced on this machine";
  * the database was opened through a class pkm's database module does not
    define (PackageDatabase; pkm's is PackageDB), so on a real machine every
    question that reads the installed record raised ImportError: the cases
    stood a record of their own where the reader opens pkm's database, and
    the one real read of a machine's record found it.

THE TEST THAT FINDS THIS CLASS: the record's own reader, with pkm's repository
manager stood in where the reader imports it (pkm.repo.RepoManager) and pkm's
own database written by pkm's own class in the case's directory, each part of
the record made unreadable the way the filesystem or pkm makes it; each answer
must say that part was not read, and the controls (a cache that is not there,
a cache that holds copies, an index never synced, a database pkm wrote) keep
their answers.
"""
from __future__ import annotations

import io
import os
import tarfile

import pytest

try:
    from intergen import package_questions
except ImportError:  # the tree before the change: each cell fails on its own
    package_questions = None


class _Repo:
    """pkm's repository manager, as a case writes it."""

    def __init__(self):
        self.rollback = None
        self.cache = None
        self.repos = {"intergenos-current": {}}
        self.indexes = {}

    def rollback_dir(self):
        return self.rollback

    def db_cache(self):
        return self.cache

    def get_package(self, name):
        return None


@pytest.fixture
def repo(monkeypatch):
    import pkm.repo
    made = _Repo()
    monkeypatch.setattr(pkm.repo, "RepoManager", lambda *a, **k: made)
    return made


def _rollback_answer():
    """The roll-back answer for htop, upgraded 3.4.0 -> 3.4.1, with pkm's
    database as a case writes it and the rollback cache read for real."""
    class _Upgraded(package_questions.PackageRecord):
        def installed(self, name):
            return {"version": "3.4.1", "release": 1,
                    "install_date": "2026-10-26"}

        def history(self, name):
            return [{"operation": "upgrade", "package_name": "htop",
                     "old_version": "3.4.0", "new_version": "3.4.1",
                     "timestamp": "2026-10-30T09:00:00", "success": True}]

    return package_questions.rollback_answer("htop", _Upgraded())


# ── the rollback cache ──────────────────────────────────────────────────────

def test_a_rollback_cache_that_is_not_there_holds_no_copy(repo, tmp_path):
    repo.rollback = tmp_path / "rollback"
    assert package_questions.PackageRecord().rollback_copies("htop") == []


def test_the_copies_a_rollback_cache_holds_are_read_by_their_identity(
        repo, tmp_path):
    repo.rollback = tmp_path / "rollback"
    repo.rollback.mkdir()
    from pkm.archive_names import archive_filename
    for name, version, release in (("htop", "3.4.0", 2), ("htop", "3.3.0", 1),
                                   ("htop-tools", "1.0", 1), ("nano", "8.0", 1)):
        path = repo.rollback / archive_filename(name, version, release)
        raw = (f"pkgname = {name}\npkgver = {version}\npkgrel = {release}\n").encode()
        with tarfile.open(path, "w:gz") as archive:
            member = tarfile.TarInfo(".PKGINFO")
            member.size = len(raw)
            archive.addfile(member, io.BytesIO(raw))
    (repo.rollback / "htop-3.4.0-2.igos.tar.gz.part").write_bytes(b"")
    assert package_questions.PackageRecord().rollback_copies("htop") == [
        ("3.3.0", 1, repo.rollback / "htop-3.3.0-1.igos.tar.gz"),
        ("3.4.0", 2, repo.rollback / "htop-3.4.0-2.igos.tar.gz")]


@pytest.mark.skipif(os.geteuid() == 0,
                    reason="root lists a directory whatever its mode")
def test_a_rollback_cache_the_process_cannot_list_is_said_unread(
        repo, tmp_path):
    repo.rollback = tmp_path / "rollback"
    repo.rollback.mkdir()
    (repo.rollback / "htop-3.4.0-2.igos.tar.gz").write_bytes(b"")
    repo.rollback.chmod(0)
    try:
        told = _rollback_answer()
    finally:
        repo.rollback.chmod(0o755)
    assert told == (
        "htop was upgraded from 3.4.0 to 3.4.1 on 2026-10-30. htop 3.4.1-1 is "
        "installed. Whether a copy of an earlier release is on this machine "
        f"is not known: pkm's rollback cache {repo.rollback} could not be "
        "read (Permission denied).")


def test_a_rollback_cache_that_is_not_a_directory_is_said_unread(
        repo, tmp_path):
    repo.rollback = tmp_path / "rollback"
    repo.rollback.write_bytes(b"")
    told = _rollback_answer()
    assert told.endswith(f"is not known: pkm's rollback cache {repo.rollback} "
                         f"could not be read (Not a directory).")
    assert "holds no copy" not in told


# ── the package index ───────────────────────────────────────────────────────

def _index_unread(repo):
    with pytest.raises(package_questions.RecordUnreadable) as raised:
        package_questions.PackageRecord().index_entry("htop")
    return str(raised.value)


def test_an_index_never_synced_is_said_never_synced(repo, tmp_path):
    repo.cache = tmp_path / "db"
    assert _index_unread(repo) == ("no package index has been synced on this "
                                   "machine")


def test_an_index_pkm_refused_is_said_refused_and_never_unsynced(
        repo, tmp_path):
    repo.cache = tmp_path / "db"
    repo.cache.mkdir()
    (repo.cache / "intergenos-current.db").write_bytes(b"")
    (repo.cache / "intergenos-current.db.sig").write_bytes(b"")
    assert _index_unread(repo) == ("pkm refused the package index synced on "
                                   "this machine, and pkm search names why")


# ── the database ────────────────────────────────────────────────────────────

def test_the_record_reads_the_database_pkm_writes(repo, tmp_path, monkeypatch):
    import pkm.database
    path = tmp_path / "pkm.db"
    db = pkm.database.PackageDB(db_path=path)
    db.add_installed("htop", "3.4.1", release=1)
    db.log_operation("upgrade", "htop", old_version="3.4.0",
                     new_version="3.4.1", method="archive")
    db.close()
    monkeypatch.setattr(pkm.database, "DB_PATH", path)
    repo.rollback = tmp_path / "rollback"
    record = package_questions.PackageRecord()
    assert record.installed("htop")["version"] == "3.4.1"
    assert record.installed("nano") is None
    told = package_questions.rollback_answer("htop", record)
    assert told.startswith("htop was upgraded from 3.4.0 to 3.4.1 on "), told
    assert told.endswith("htop 3.4.1-1 is installed. pkm's rollback cache "
                         "holds no copy of an earlier release of htop, so "
                         "this machine has no archive to put it back from. "
                         + package_questions.WHAT_PKM_CAN_DO)


def test_the_history_is_read_to_its_oldest_row(repo, tmp_path, monkeypatch):
    # What was installed last may stand behind hundreds of updates: cut at its
    # newest 200 rows, the history was told to record no installation at all.
    import pkm.database
    path = tmp_path / "pkm.db"
    db = pkm.database.PackageDB(db_path=path)
    db.log_operation("install", "gimp", new_version="3.0", method="archive")
    for _update in range(250):
        db.log_operation("upgrade", "mesa", old_version="1", new_version="2", method="archive")
    db.close()
    monkeypatch.setattr(pkm.database, "DB_PATH", path)
    record = package_questions.PackageRecord()
    assert [row["package_name"] for row in record.history("")].count("gimp") == 1
    assert len(record.history("")) == 251 and len(record.history("mesa")) == 250


def test_a_database_pkm_has_not_written_is_said_unread(repo, tmp_path,
                                                         monkeypatch):
    import pkm.database
    path = tmp_path / "pkm.db"
    monkeypatch.setattr(pkm.database, "DB_PATH", path)
    told = package_questions.currency_answer(
        "htop", package_questions.PackageRecord())
    assert told == ("Whether htop is up to date is not known: pkm's database "
                    f"could not be read (pkm database does not exist at "
                    f"{path}).")
    assert not path.exists()
