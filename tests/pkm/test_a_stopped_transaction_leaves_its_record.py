#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A stopped install or removal leaves a record of itself, and its own
command, run again, finishes it.

pkm places a package's files, or unlinks them, before the database
transaction that records the change. A process stopped in between left files
no record owned, or a package recorded as installed with files gone, and
nothing said a transaction had been under way.

Now a record of the transaction is written, and is on the disk, before the
first file is placed or removed, and it is removed straight after the
database commit (pkm/journal.py). Each case here stops pkm at one exact
point, in a process of its own, by the signal a stop sends, and reads what
is left:

  1. the record stands from before the first file to the commit, with the
     operation, the package, its version and its files;
  2. a stop after the commit leaves a record the package's row disproves;
  3. the same command, run again, finishes a stopped install and a stopped
     removal, and the record is gone;
  4. a stopped install is taken back out without touching what the disk
     held before it or what another package owns;
  5. while one package's record stands, nothing of another is placed or
     removed;
  6. a removal that only makes room for the build installed next (an
     upgrade, a reinstall) hands its record to that install at its commit,
     so a stop while the new archive is unpacked is known too.
"""
from __future__ import annotations

import io
import json
import os
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "igos-build") not in sys.path:
    sys.path.insert(1, str(REPO_ROOT / "igos-build"))

from pkm import installer as installer_module  # noqa: E402
from pkm.database import PackageDB  # noqa: E402
from pkm.installer import PackageInstaller  # noqa: E402
from pkm.remover import PackageRemover  # noqa: E402
from pkm.verifier import PackageVerifier  # noqa: E402

NAME = "widget"
OTHER = "gadget"
FILES = 30
RECORD = "var/lib/igos/pkm.transaction"

# One pkm transaction in a process of its own, stopped at one exact point by
# a signal it sends itself: the process ends there as it does when a stop
# reaches it, with no handler and no cleanup.
DRIVER = r"""
import os, signal, sys, time
tree, build, root, dbfile, archive, name, operation, point, at, sig = sys.argv[1:11]
sys.path.insert(0, tree); sys.path.insert(1, build)
import pkm.installer as inst
import pkm.remover as rem
from pkm.database import PackageDB
at = int(at)
def stop():
    os.kill(os.getpid(), getattr(signal, sig))
    time.sleep(30)
payload = os.path.join(root, "usr") + os.sep
def placed_any():
    where = os.path.join(root, "usr", "share", name)
    return os.path.isdir(where) and any(
        entry.startswith("f") for entry in os.listdir(where))
calls = []
def counted(path):
    if str(path).startswith(payload):
        calls.append(path)
        if len(calls) == at:
            stop()
if point == "place":
    real_unlink = inst._unlink_existing_file_or_link
    def unlink_first(target):
        counted(target)
        return real_unlink(target)
    inst._unlink_existing_file_or_link = unlink_first
if point == "unpack":
    staging = os.path.join(root, "var", "cache", "pkm", "staging") + os.sep
    real_unlink = inst._unlink_existing_file_or_link
    def unlink_first(target):
        if str(target).startswith(staging):
            stop()
        return real_unlink(target)
    inst._unlink_existing_file_or_link = unlink_first
if point == "unlink":
    real_remove = os.remove
    def remove(path, *a, **k):
        counted(path)
        return real_remove(path, *a, **k)
    os.remove = remove
if point == "clear":
    import pkm.journal as journal
    journal.clear = lambda root: stop()
db = PackageDB(dbfile, root=root)
class Conn:
    armed = False
    def __init__(self, real):
        self._real = real
    def execute(self, sql, *a):
        # The install's own commit, after its files: the commit before its
        # first file writes its row, marked unfinished (pkm/database.py).
        if (point == "commit" and operation == "install" and sql == "COMMIT"
                and placed_any()):
            stop()
        return self._real.execute(sql, *a)
    def commit(self):
        if point == "commit" and Conn.armed:
            stop()
        return self._real.commit()
    def __enter__(self):
        return self._real.__enter__()
    def __exit__(self, *a):
        return self._real.__exit__(*a)
    def __getattr__(self, attr):
        return getattr(self._real, attr)
db.conn = Conn(db.conn)
if operation == "install":
    ok, msg = inst.PackageInstaller(db, root=root).install(name, archive_path=archive)
elif operation == "replace":
    import pkm.journal as journal
    with journal.making_room_for(name):
        ok, msg = rem.PackageRemover(db, root=root).remove(name)
    if ok:
        ok, msg = inst.PackageInstaller(db, root=root).install(name, archive_path=archive)
elif operation == "replace-row":
    import pkm.journal as journal
    from pkm import cli
    with journal.making_room_for(name):
        ok, msg, removed = cli._replace_installed(
            db, inst.PackageInstaller(db, root=root),
            rem.PackageRemover(db, root=root), db.get_installed(name), archive)
else:
    real_finish = rem.PackageRemover._record_removal_and_finish
    def finish(self, *a, **k):
        Conn.armed = True
        return real_finish(self, *a, **k)
    rem.PackageRemover._record_removal_and_finish = finish
    ok, msg = rem.PackageRemover(db, root=root).remove(name)
print("ENDED", ok, msg)
sys.exit(0 if ok else 3)
"""


def _make_archive(path, name=NAME, files=FILES):
    members = {".PKGINFO": (f"pkgname = {name}\npkgver = 1.0\npkgrel = 1\n"
                            f"pkgdesc = test package\n").encode()}
    for index in range(files):
        members[f"usr/share/{name}/f{index:03d}"] = f"{name} {index}\n".encode()
    with tarfile.open(path, "w:gz") as tf:
        for rel, data in members.items():
            info = tarfile.TarInfo(rel)
            info.size = len(data)
            info.mode = 0o644
            tf.addfile(info, io.BytesIO(data))
    return path


class _Case(unittest.TestCase):

    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="stopped-transaction-")
        self.tmp = Path(self._td.name)
        self.root = self.tmp / "root"
        (self.root / "usr/share").mkdir(parents=True)
        self.dbfile = self.tmp / "pkm.db"
        self.db = PackageDB(self.dbfile, root=str(self.root))
        self.installer = PackageInstaller(self.db, root=str(self.root))
        self.remover = PackageRemover(self.db, root=str(self.root))
        self.archive = _make_archive(self.tmp / f"{NAME}-1.0-1.igos.tar.gz")
        self.driver = self.tmp / "driver.py"
        self.driver.write_text(DRIVER)
        self.payload = self.root / "usr/share" / NAME

    def tearDown(self):
        self.db.close()
        self._td.cleanup()

    def _stopped(self, operation, point, at=1, sig="SIGKILL"):
        """Run one transaction in its own process and require that it ended
        by the signal, at the point named."""
        done = subprocess.run(
            [sys.executable, "-I", "-B", str(self.driver), str(REPO_ROOT),
             str(REPO_ROOT / "igos-build"), str(self.root), str(self.dbfile),
             str(self.archive), NAME, operation, point, str(at), sig],
            capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual(done.returncode, -getattr(signal, sig),
                         f"the transaction was not stopped at {point}:\n"
                         f"{done.stdout}\n{done.stderr}")

    def _record(self):
        path = self.root / RECORD
        if not path.exists():
            return None
        return json.loads(path.read_text())

    def _standing(self):
        from pkm import journal
        return journal.standing(self.db, self.root)

    def _placed(self):
        return len(list(self.payload.glob("f*"))) if self.payload.is_dir() else 0

    def _install(self):
        ok, msg = self.installer.install(NAME, archive_path=str(self.archive))
        self.assertTrue(ok, msg)

    def _row_is_marked_unfinished(self):
        row = self.db.get_installed(NAME)
        self.assertIsNotNone(row, "the install writes its row before its first file")
        self.assertTrue(str(row.get("degraded") or "").startswith("unfinished: "),
                        row.get("degraded"))

    def _verified(self):
        result = PackageVerifier(self.db).verify(NAME)
        self.assertIsNotNone(result, f"{NAME} is not installed")
        self.assertEqual(
            (result["total"], list(result["missing"]), list(result["modified"])),
            (FILES, [], []), repr(result)[:400])


class AStoppedInstallLeavesItsRecord(_Case):

    def test_the_record_is_on_the_disk_before_the_first_file_is_placed(self):
        self._stopped("install", "place", at=1)
        self.assertEqual(self._placed(), 0)
        record = self._record()
        self.assertIsNotNone(record, "nothing recorded the stopped install")
        self.assertEqual(
            (record["operation"], record["package"], record["version"],
             record["release"]),
            ("install", NAME, "1.0", 1))
        files = [entry for entry in record["files"] if not entry.endswith("/")]
        self.assertEqual(
            sorted(files),
            sorted(f"usr/share/{NAME}/f{index:03d}" for index in range(FILES)))
        self.assertEqual(self._standing()["package"], NAME)
        self._row_is_marked_unfinished()

    def test_a_stop_among_the_files_leaves_the_record_and_the_files_placed(self):
        self._stopped("install", "place", at=11, sig="SIGTERM")
        self.assertEqual(self._placed(), 10)
        from pkm import journal
        record = self._standing()
        self.assertEqual(journal.counts(record, self.root), (10, FILES))
        self._row_is_marked_unfinished()

    def test_the_record_still_stands_when_the_stop_falls_at_the_commit(self):
        self._stopped("install", "commit")
        self.assertEqual(self._placed(), FILES)
        self._row_is_marked_unfinished()
        self.assertEqual((self._standing() or {}).get("package"), NAME,
                         "the record was removed before the commit")

    def test_a_stop_after_the_commit_leaves_a_record_the_same_install_finishes(self):
        # The row carries the unfinished mark until the install's last step
        # has ended, so a record left between the install's second commit
        # and its clear stands while the row carries the mark, and the same
        # install run again finishes it.
        self._stopped("install", "clear")
        self._row_is_marked_unfinished()
        self.assertIsNotNone(self._record(), "the stop was to fall before the "
                             "record was removed")
        self.assertEqual((self._standing() or {}).get("package"), NAME)
        self._install()
        self.assertIsNone(self._record())
        self.assertEqual(self._placed(), FILES)
        self._verified()

    def test_the_record_is_gone_once_an_install_has_committed(self):
        self._install()
        self.assertIsNone(self._record())
        self._verified()

    def test_the_same_install_run_again_finishes_it(self):
        self._stopped("install", "place", at=11)
        self._install()
        self.assertIsNone(self._record())
        self.assertEqual(self._placed(), FILES)
        self._verified()

    def test_the_record_and_its_directory_are_synced_before_the_first_file(self):
        from pkm import journal
        events = []
        real_fsync, real_replace = os.fsync, os.replace
        real_unlink = installer_module._unlink_existing_file_or_link

        def fsync(fd):
            kind = "directory" if stat.S_ISDIR(os.fstat(fd).st_mode) else "file"
            events.append(f"sync {kind}")
            return real_fsync(fd)

        def replace(src, dst, **kwargs):
            if str(dst) == str(self.root / RECORD):
                events.append("record in place")
            return real_replace(src, dst, **kwargs)

        def unlink_first(target):
            if str(target).startswith(str(self.root / "usr") + os.sep):
                events.append("file placed")
            return real_unlink(target)

        with patch.object(journal.os, "fsync", fsync), \
                patch.object(journal.os, "replace", replace), \
                patch.object(installer_module, "_unlink_existing_file_or_link",
                             unlink_first):
            self._install()
        first_file = events.index("file placed")
        self.assertEqual(
            events[:first_file],
            ["sync file", "record in place", "sync directory"], events)


class AStoppedInstallIsTakenBackOut(_Case):

    def test_what_it_placed_goes_and_what_was_there_before_stays(self):
        from pkm import journal
        self.payload.mkdir()
        mine = self.payload / "f000"
        mine.write_text("a file of the machine's own\n")
        self._stopped("install", "place", at=11)
        record = self._standing()
        self.assertIn(f"usr/share/{NAME}/f000", record["pre_existing"])
        removed, left = installer_module.take_out_stopped_install(
            self.db, self.root, record)
        journal.clear(self.root)
        # f000 was the machine's own: it is on the disk still, with whatever
        # the stopped run made of it, and it is counted as left.
        self.assertEqual((removed, left), (9, 1))
        self.assertEqual(sorted(p.name for p in self.payload.iterdir()), ["f000"])

    def test_the_stopped_install_s_own_row_keeps_none_of_what_it_placed(self):
        # The row an install writes before its first file, marked unfinished
        # and carrying its whole file list, names every file the stop placed.
        # It is the stopped install's own claim, not another package's, and
        # keeps none of them on the disk.
        self._stopped("install", "place", at=11)
        row = self.db.get_installed(NAME)
        self.assertIsNotNone(row, "the install writes its row before its first file")
        self.assertTrue(str(row.get("degraded") or "").startswith("unfinished: "),
                        row.get("degraded"))
        self.assertTrue(installer_module._a_package_owns(
            self.db, f"usr/share/{NAME}/f000"), "the marked row names f000")
        self.assertEqual(self._placed(), 10)
        removed, left = installer_module.take_out_stopped_install(
            self.db, self.root, self._standing())
        self.assertEqual((removed, left), (10, 0))
        self.assertEqual(self._placed(), 0)

    def test_a_directory_the_install_made_goes_when_it_is_empty(self):
        self._stopped("install", "place", at=11)
        record = self._standing()
        installer_module.take_out_stopped_install(self.db, self.root, record)
        self.assertFalse(self.payload.exists())
        self.assertTrue((self.root / "usr/share").is_dir())

    def test_a_file_another_package_owns_is_never_removed(self):
        other = _make_archive(self.tmp / f"{OTHER}-1.0-1.igos.tar.gz", name=OTHER)
        ok, msg = self.installer.install(OTHER, archive_path=str(other))
        self.assertTrue(ok, msg)
        record = {"operation": "install", "package": NAME, "version": "1.0",
                  "files": [f"usr/share/{OTHER}/f000", f"usr/share/{OTHER}/"],
                  "pre_existing": []}
        removed, left = installer_module.take_out_stopped_install(
            self.db, self.root, record)
        self.assertEqual((removed, left), (0, 1))
        self.assertTrue((self.root / "usr/share" / OTHER / "f000").is_file())

    def test_a_path_that_climbs_out_of_the_root_is_never_touched(self):
        outside = self.tmp / "outside"
        outside.write_text("not under the root\n")
        record = {"operation": "install", "package": NAME, "version": "1.0",
                  "files": ["../outside"], "pre_existing": []}
        # Under a root other than / the take-out refuses before anything is
        # removed (rootpaths.inside), and says which path leaves the root.
        with self.assertRaises(installer_module.rootpaths.LeavesTheRoot):
            installer_module.take_out_stopped_install(
                self.db, self.root, record)
        self.assertTrue(outside.is_file())


class AStoppedRemovalLeavesItsRecord(_Case):

    def setUp(self):
        super().setUp()
        self._install()

    def test_the_record_is_on_the_disk_before_the_first_file_is_removed(self):
        self._stopped("remove", "unlink", at=1)
        self.assertEqual(self._placed(), FILES)
        record = self._record()
        self.assertIsNotNone(record, "nothing recorded the stopped removal")
        self.assertEqual(
            (record["operation"], record["package"], record["version"]),
            ("remove", NAME, "1.0"))
        self.assertEqual(self._standing()["package"], NAME)
        self.assertIsNotNone(self.db.get_installed(NAME))

    def test_a_stop_among_the_files_leaves_the_record_and_the_rest(self):
        self._stopped("remove", "unlink", at=11, sig="SIGTERM")
        from pkm import journal
        self.assertEqual(self._placed(), FILES - 10)
        self.assertEqual(journal.counts(self._standing(), self.root),
                         (FILES - 10, FILES))

    def test_the_record_still_stands_when_the_stop_falls_at_the_commit(self):
        self._stopped("remove", "commit")
        self.assertEqual(self._placed(), 0)
        self.assertIsNotNone(self.db.get_installed(NAME),
                             "the stop was to fall before the row was removed")
        self.assertEqual((self._standing() or {}).get("package"), NAME,
                         "the record was removed before the commit")

    def test_a_stop_after_the_commit_leaves_a_record_the_row_disproves(self):
        self._stopped("remove", "clear")
        self.assertIsNone(self.db.get_installed(NAME))
        self.assertIsNotNone(self._record())
        self.assertIsNone(self._standing())

    def test_the_same_removal_run_again_finishes_it(self):
        self._stopped("remove", "unlink", at=11)
        ok, msg = self.remover.remove(NAME)
        self.assertTrue(ok, msg)
        self.assertIsNone(self._record())
        self.assertIsNone(self.db.get_installed(NAME))
        self.assertFalse(self.payload.exists())

    def test_a_preview_of_a_removal_writes_no_record(self):
        ok, msg = self.remover.remove(NAME, dry_run=True)
        self.assertTrue(ok, msg)
        self.assertIsNone(self._record())
        self.assertEqual(self._placed(), FILES)


class WhileOneRecordStandsNothingElseMoves(_Case):

    def setUp(self):
        super().setUp()
        self.other = _make_archive(
            self.tmp / f"{OTHER}-1.0-1.igos.tar.gz", name=OTHER)

    def test_another_package_is_not_installed_and_is_told_why(self):
        self._stopped("install", "place", at=11)
        ok, msg = self.installer.install(OTHER, archive_path=str(self.other))
        self.assertFalse(ok)
        self.assertIn(f"the install of {NAME} 1.0-1 was stopped", msg)
        self.assertIn(f"10 of its {FILES} files are in place", msg)
        self.assertFalse((self.root / "usr/share" / OTHER).exists())
        self.assertEqual(self._standing()["package"], NAME)

    def test_another_package_is_not_removed_and_is_told_why(self):
        ok, msg = self.installer.install(OTHER, archive_path=str(self.other))
        self.assertTrue(ok, msg)
        self._stopped("install", "place", at=11)
        ok, msg = self.remover.remove(OTHER)
        self.assertFalse(ok)
        self.assertIn(f"the install of {NAME} 1.0-1 was stopped", msg)
        self.assertTrue((self.root / "usr/share" / OTHER / "f000").is_file())
        self.assertIsNotNone(self.db.get_installed(OTHER))

    def test_a_record_that_cannot_be_read_stands_and_is_said(self):
        from pkm import journal
        path = self.root / RECORD
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("not a record\n")
        ok, msg = self.installer.install(OTHER, archive_path=str(self.other))
        self.assertFalse(ok)
        self.assertIn("cannot be read", msg)
        self.assertIn(str(path), msg)
        self.assertTrue(journal.standing(self.db, self.root)["unreadable"])


class ARemovalThatMakesRoomHandsItsRecordToTheInstall(_Case):

    def setUp(self):
        super().setUp()
        self._install()

    def _statement(self):
        from pkm import journal
        return journal.statement(self._standing(), self.root)

    def test_the_removal_s_commit_leaves_the_record_of_the_install_to_come(self):
        from pkm import journal
        with journal.making_room_for(NAME):
            ok, msg = self.remover.remove(NAME)
        self.assertTrue(ok, msg)
        self.assertIsNone(journal.room_is_for())
        record = self._standing()
        self.assertEqual(
            (record["operation"], record["package"], record["files"],
             record["replacing"]),
            ("install", NAME, [], f"{NAME} 1.0-1"))
        self.assertTrue(journal.is_own(record))
        self.assertIsNone(self.db.get_installed(NAME))

    def test_the_install_that_follows_goes_on_and_ends_with_no_record(self):
        from pkm import journal
        from pkm.output import NORMAL, Reporter
        with journal.making_room_for(NAME):
            ok, msg = self.remover.remove(NAME)
        self.assertTrue(ok, msg)
        out = io.StringIO()
        ok, msg = self.installer.install(
            NAME, archive_path=str(self.archive),
            reporter=Reporter(level=NORMAL, stream=out, err_stream=io.StringIO()))
        self.assertTrue(ok, msg)
        self.assertNotIn("Repair", out.getvalue())
        self.assertIsNone(self._record())
        self._verified()

    def test_a_stop_while_the_new_build_is_unpacked_is_known_and_said(self):
        self._stopped("replace", "unpack")
        self.assertIsNone(self.db.get_installed(NAME))
        self.assertFalse(self.payload.exists())
        said = self._statement()
        self.assertEqual(
            said[1], f"     {NAME} 1.0-1 was removed to make room for it; none "
                     f"of the new build's files are in place, and {NAME} is "
                     f"not installed.")
        self.assertEqual(
            said[2], f"     Finish the install with:   sudo pkm --root "
                     f"{self.root} install {NAME}")

    def test_the_replacement_that_keeps_its_row_hands_its_record_over_too(self):
        # pkm upgrade and pkm reinstall replace through _replace_installed:
        # its removal takes the old payload off disk under the row itself,
        # marked unfinished, and its record is handed to the install that
        # follows all the same.
        self._stopped("replace-row", "unpack")
        row = self.db.get_installed(NAME)
        self.assertIsNotNone(row, "the replacement keeps the old row, marked")
        self.assertTrue(str(row.get("degraded") or "").startswith(
            "unfinished: the replacement of "), row.get("degraded"))
        record = self._standing() or {}
        self.assertEqual(
            (record.get("operation"), record.get("package"),
             record.get("replacing"), record.get("files")),
            ("install", NAME, f"{NAME} 1.0-1", []))

    def test_that_stop_is_finished_by_an_install(self):
        from pkm.output import NORMAL, Reporter
        self._stopped("replace", "unpack")
        out = io.StringIO()
        ok, msg = self.installer.install(
            NAME, archive_path=str(self.archive),
            reporter=Reporter(level=NORMAL, stream=out, err_stream=io.StringIO()))
        self.assertTrue(ok, msg)
        self.assertIn(f"the stopped install of {NAME} had placed nothing; "
                      f"{NAME} is being installed afresh", out.getvalue())
        self.assertIsNone(self._record())
        self._verified()

    def test_a_stop_among_the_new_build_s_files_still_names_what_was_removed(self):
        self._stopped("replace", "place", at=11)
        record = self._standing()
        self.assertEqual(record["replacing"], f"{NAME} 1.0-1")
        self.assertIn(f"10 of the new build's {FILES} files are in place",
                      self._statement()[1])

    def test_an_upgrade_and_a_reinstall_name_the_install_that_follows(self):
        import inspect
        from pkm import cli
        self.assertIn("with journal.making_room_for(pkg_name):",
                      inspect.getsource(cli.cmd_reinstall))
        self.assertIn('with journal.making_room_for(remote_pkg["name"]):',
                      inspect.getsource(cli.cmd_upgrade))
        self.assertIn("journal.room_no_longer_needed(install_root(), pkg_name)",
                      inspect.getsource(cli.cmd_reinstall))
        self.assertIn(
            'journal.room_no_longer_needed(install_root(), remote_pkg["name"])',
            inspect.getsource(cli.cmd_upgrade))

    def test_an_install_that_returned_before_placing_anything_ends_the_record(self):
        from pkm import journal
        with journal.making_room_for(NAME):
            ok, msg = self.remover.remove(NAME)
        self.assertTrue(ok, msg)
        journal.room_no_longer_needed(self.root, NAME)
        self.assertIsNone(self._record())

    def test_a_record_another_process_left_is_not_ended_that_way(self):
        from pkm import journal
        self._stopped("replace", "unpack")
        journal.room_no_longer_needed(self.root, NAME)
        self.assertEqual((self._standing() or {}).get("package"), NAME)

    def test_a_record_that_names_placed_files_is_not_ended_that_way(self):
        from pkm import journal
        with journal.making_room_for(NAME):
            ok, msg = self.remover.remove(NAME)
        self.assertTrue(ok, msg)
        journal.begin(self.root, journal.INSTALL, NAME, "1.0",
                      [f"usr/share/{NAME}/f000"], replacing=f"{NAME} 1.0-1")
        journal.room_no_longer_needed(self.root, NAME)
        self.assertEqual((self._standing() or {}).get("package"), NAME)


class ARecordThatCannotBeWrittenLeavesNoRow(_Case):
    """The record of an install is written before the commit that writes the
    package's row, marked unfinished: a record that cannot be written (another
    package's record stands, a leftover among them, or the disk refuses) ends
    the install with no row, so nothing reads the package as installed."""

    def setUp(self):
        super().setUp()
        self.other = _make_archive(
            self.tmp / f"{OTHER}-1.0-1.igos.tar.gz", name=OTHER)
        self.other_payload = self.root / "usr/share" / OTHER

    def _leftover(self):
        """A removal of NAME that committed, its record left on the disk."""
        from pkm import journal
        self._install()
        ok, msg = self.remover.remove(NAME)
        self.assertTrue(ok, msg)
        journal.begin(self.root, journal.REMOVE, NAME, "1.0",
                      [f"usr/share/{NAME}/f000"], release=1)
        self.assertIsNone(self._standing(),
                          "a committed removal's record is a leftover")

    def test_another_package_s_leftover_refuses_the_install_before_its_row(self):
        self._leftover()
        ok, msg = self.installer.install(OTHER, archive_path=str(self.other))
        self.assertFalse(ok, msg)
        self.assertIsNone(self.db.get_installed(OTHER),
                          "a refused install wrote its row")
        self.assertFalse(self.other_payload.exists())
        self.assertEqual(self._record()["package"], NAME)

    def test_once_the_leftover_goes_the_same_install_installs(self):
        from pkm import journal
        self._leftover()
        self.installer.install(OTHER, archive_path=str(self.other))
        journal.clear(self.root)
        ok, msg = self.installer.install(OTHER, archive_path=str(self.other))
        self.assertTrue(ok, msg)
        self.assertEqual(len(list(self.other_payload.glob("f*"))), FILES)
        self.assertIsNone(self._record())

    def test_another_package_s_leftover_refuses_a_removal_before_it_opens(self):
        ok, msg = self.installer.install(OTHER, archive_path=str(self.other))
        self.assertTrue(ok, msg)
        self._leftover()
        ok, msg = self.remover.remove(OTHER)
        self.assertFalse(ok, msg)
        self.assertEqual(self.db.open_removals(OTHER), [],
                         "a refused removal left its removal open")
        self.assertIsNotNone(self.db.get_installed(OTHER))
        self.assertEqual(len(list(self.other_payload.glob("f*"))), FILES)
        self.assertEqual(self._record()["package"], NAME)

    def test_another_package_s_leftover_refuses_a_replacement_before_its_mark(self):
        ok, msg = self.installer.install(OTHER, archive_path=str(self.other))
        self.assertTrue(ok, msg)
        self._leftover()
        ok, msg = self.remover.remove(OTHER, replacing=True)
        self.assertFalse(ok, msg)
        row = self.db.get_installed(OTHER)
        self.assertIsNotNone(row)
        self.assertIsNone(row.get("degraded"),
                          "a refused replacement left its mark on the row")
        self.assertEqual(len(list(self.other_payload.glob("f*"))), FILES)
        self.assertEqual(self._record()["package"], NAME)

    def test_a_record_the_disk_refuses_leaves_no_row(self):
        from pkm import journal
        refused = OSError(28, "No space left on device")
        with patch.object(journal, "begin", side_effect=refused):
            with self.assertRaises(OSError):
                self.installer.install(OTHER, archive_path=str(self.other))
        self.assertIsNone(self.db.get_installed(OTHER),
                          "the row stands with no record")
        self.assertFalse(self.other_payload.exists())
        self.assertIsNone(self._record())


if __name__ == "__main__":
    unittest.main()
