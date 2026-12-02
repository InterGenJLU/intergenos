#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Every pkm command says the install or removal that was stopped, and the
commands that end it.

A stopped transaction leaves its record (pkm/journal.py). While the record
stands:

  1. every command prints, before its own output and on stderr, what was
     stopped, what state it left, the command that finishes it and the other
     way out;
  2. a command that would place or remove another package's files is not
     started, and exits with its own status;
  3. the two commands that end it run: the same operation again, or the
     other way out (a stopped install taken back out by `pkm remove`);
  4. a Ctrl-C that falls between a record and its commit says the same lines
     at once, in place of a traceback;
  5. a record whose transaction did commit is passed over by a command that
     reads and cleared by one that changes the system.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import os
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "igos-build") not in sys.path:
    sys.path.insert(1, str(REPO_ROOT / "igos-build"))

from pkm import cli  # noqa: E402
from pkm import rootpaths  # noqa: E402
from pkm.database import PackageDB  # noqa: E402
from pkm.installer import PackageInstaller  # noqa: E402

NAME = "widget"
OTHER = "gadget"
FILES = 30
PLACED = 10
RECORD = "var/lib/igos/pkm.transaction"
UNSHARE = "/usr/bin/unshare"

# pkm's own command line, from this tree, as a process of its own.
PKM = ("import sys; sys.path.insert(0, {tree!r}); sys.path.insert(1, {build!r}); "
       "sys.argv[0] = 'pkm'; from pkm.cli import main; main()").format(
           tree=str(REPO_ROOT), build=str(REPO_ROOT / "igos-build"))

# The same, with a Ctrl-C arriving as the eleventh file is about to be placed.
PKM_INTERRUPTED = (
    "import os, sys; sys.path.insert(0, {tree!r}); sys.path.insert(1, {build!r}); "
    "import pkm.installer as inst\n"
    "real, seen = inst._unlink_existing_file_or_link, []\n"
    "def first(target):\n"
    "    if os.sep + 'usr' + os.sep in str(target) and 'staging' not in str(target):\n"
    "        seen.append(target)\n"
    "        if len(seen) == 11:\n"
    "            raise KeyboardInterrupt\n"
    "    return real(target)\n"
    "inst._unlink_existing_file_or_link = first\n"
    "sys.argv[0] = 'pkm'\n"
    "from pkm.cli import main; main()").format(
        tree=str(REPO_ROOT), build=str(REPO_ROOT / "igos-build"))

_NO_NAMESPACE = []


def _namespace_refusal():
    """Why this host cannot run pkm as the root of a user namespace, or None."""
    if not _NO_NAMESPACE:
        if not os.access(UNSHARE, os.X_OK):
            _NO_NAMESPACE.append(f"{UNSHARE} is not on this host")
        else:
            done = subprocess.run([UNSHARE, "-r", "/usr/bin/true"],
                                  capture_output=True, text=True,
                                  stdin=subprocess.DEVNULL)
            _NO_NAMESPACE.append(
                None if done.returncode == 0 else
                f"unshare -r was refused: {(done.stdout + done.stderr).strip()}")
    return _NO_NAMESPACE[0]


def _make_archive(path, name):
    members = {".PKGINFO": (f"pkgname = {name}\npkgver = 1.0\npkgrel = 1\n"
                            f"pkgdesc = test package\n").encode()}
    for index in range(FILES):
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
        self.tmp = Path(tempfile.mkdtemp(prefix="stopped-said-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = self.tmp / "root"
        (self.root / "usr/share").mkdir(parents=True)
        dbfile = Path(rootpaths.db_path(self.root))
        dbfile.parent.mkdir(parents=True)
        self.db = PackageDB(dbfile, root=str(self.root))
        self.addCleanup(self.db.close)
        self.archive = _make_archive(self.tmp / f"{NAME}-1.0-1.igos.tar.gz", NAME)
        self.other = _make_archive(self.tmp / f"{OTHER}-1.0-1.igos.tar.gz", OTHER)
        self.payload = self.root / "usr/share" / NAME
        self.files = [f"usr/share/{NAME}/f{index:03d}" for index in range(FILES)]

    def _a_stopped_install(self, command=None, verb="install"):
        """PLACED of the package's files on the disk, its record, no row."""
        from pkm import journal
        self.payload.mkdir()
        for rel in self.files[:PLACED]:
            (self.root / rel).write_text("placed\n")
        journal.set_command(
            (command or f"--root {self.root} install {NAME}").split(), verb)
        journal.begin(self.root, journal.INSTALL, NAME, "1.0",
                      self.files + [f"usr/share/{NAME}/"], release=1,
                      pre_existing=["usr/", "usr/share/"])

    def _a_stopped_removal(self, command=None, verb="remove"):
        """The package installed, PLACED of its files gone, its record."""
        from pkm import journal
        ok, msg = PackageInstaller(self.db, root=str(self.root)).install(
            NAME, archive_path=str(self.archive))
        self.assertTrue(ok, msg)
        for rel in self.files[:PLACED]:
            (self.root / rel).unlink()
        journal.set_command(
            (command or f"--root {self.root} remove {NAME}").split(), verb)
        journal.begin(self.root, journal.REMOVE, NAME, "1.0", self.files,
                      release=1)

    def _pkm(self, *argv, as_root=False, source=PKM):
        if as_root:
            refusal = _namespace_refusal()
            if refusal:
                self.skipTest(refusal)
        lead = [UNSHARE, "-r"] if as_root else []
        return subprocess.run(
            lead + [sys.executable, "-I", "-B", "-c", source,
                    "--root", str(self.root), *argv],
            capture_output=True, text=True, stdin=subprocess.DEVNULL,
            cwd=str(self.tmp))

    def _asked(self, command, names=(), dry_run=False):
        """_say_a_stopped_transaction for one command line: (status, stderr)."""
        prior = cli.install_root()
        cli.set_install_root(self.root)
        self.addCleanup(cli.set_install_root, prior)
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            status = cli._say_a_stopped_transaction(
                self.db, argparse.Namespace(packages=list(names)), command,
                dry_run)
        return status, said.getvalue()


class EveryCommandSaysIt(_Case):

    def test_a_stopped_install_is_said_before_the_commands_own_output(self):
        self._a_stopped_install()
        for argv, status in ((["list"], 0), (["history"], 0),
                             (["verify", NAME], 4)):
            with self.subTest(command=" ".join(argv)):
                done = self._pkm(*argv)
                self.assertEqual(done.returncode, status, done.stderr)
                lines = done.stderr.splitlines()
                self.assertEqual(
                    lines[0], f"pkm: the install of {NAME} 1.0-1 was stopped "
                              f"before it finished.")
                self.assertEqual(
                    lines[1], f"     {PLACED} of its {FILES} files are in "
                              f"place, and {NAME} is not installed.")
                self.assertEqual(
                    lines[2], f"     Finish the install with:   sudo pkm "
                              f"--root {self.root} install {NAME}")
                self.assertEqual(
                    lines[3], f"     Or take it back out with:  sudo pkm "
                              f"--root {self.root} remove {NAME}")
                self.assertEqual(
                    lines[4], "     Until then pkm installs, removes and "
                              "upgrades nothing else.")
                self.assertNotIn("was stopped", done.stdout)

    def test_a_stopped_removal_is_said_with_its_two_ways_out(self):
        self._a_stopped_removal()
        done = self._pkm("list")
        self.assertEqual(done.returncode, 0, done.stderr)
        lines = done.stderr.splitlines()
        self.assertEqual(
            lines[:4],
            [f"pkm: the removal of {NAME} 1.0-1 was stopped before it finished.",
             f"     {PLACED} of its {FILES} files are gone, and {NAME} is "
             f"still recorded as installed.",
             f"     Finish the removal with:  sudo pkm --root {self.root} "
             f"remove {NAME}",
             f"     Or put {NAME} back with:  sudo pkm --root {self.root} "
             f"remove {NAME} && sudo pkm --root {self.root} install {NAME}"])
        self.assertIn(NAME, done.stdout)

    def test_the_command_is_named_where_it_was_not_the_operation_itself(self):
        self._a_stopped_removal(command=f"upgrade {NAME}", verb="upgrade")
        done = self._pkm("list")
        self.assertIn(
            f"was stopped before it finished (the command was: pkm upgrade "
            f"{NAME}).", done.stderr.splitlines()[0])

    def test_nothing_is_said_where_no_record_stands(self):
        done = self._pkm("list")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stderr, "")


class OnlyTheCommandsThatEndItRun(_Case):

    def test_while_an_install_is_stopped(self):
        self._a_stopped_install()
        for command, names, dry_run, status in (
                ("install", [OTHER], False, 75), ("remove", [OTHER], False, 75),
                ("upgrade", [NAME], False, 75), ("reinstall", [NAME], False, 75),
                ("autoremove", [], False, 75), ("iso-prep", [], False, 75),
                ("install", [NAME, OTHER], False, 75),
                ("install", [NAME], False, 0), ("remove", [NAME], False, 0),
                ("update", [], False, 0), ("hold", [OTHER], False, 0),
                ("install", [OTHER], True, 0)):
            with self.subTest(command=command, names=names, dry_run=dry_run):
                got, said = self._asked(command, names, dry_run)
                self.assertEqual(got, status, said)
                self.assertIn(f"the install of {NAME} 1.0-1 was stopped", said)
                self.assertEqual(
                    f"pkm: '{command}' was not started and changed nothing."
                    in said, status == 75, said)

    def test_while_a_removal_is_stopped(self):
        self._a_stopped_removal()
        for command, names, status in (
                ("remove", [NAME], 0), ("reinstall", [NAME], 0),
                ("upgrade", [NAME], 0), ("install", [OTHER], 75),
                ("install", [NAME], 75), ("remove", [NAME, OTHER], 75)):
            with self.subTest(command=command, names=names):
                got, said = self._asked(command, names)
                self.assertEqual(got, status, said)
                self.assertIn(f"the removal of {NAME} 1.0-1 was stopped", said)

    def test_an_install_of_another_package_is_not_started(self):
        self._a_stopped_install()
        done = self._pkm("install", "--archive", str(self.other),
                         "--archive-trust", "loose", "--yes", OTHER,
                         as_root=True)
        self.assertEqual(done.returncode, 75, done.stdout + done.stderr)
        self.assertIn(f"the install of {NAME} 1.0-1 was stopped", done.stderr)
        self.assertIn("pkm: 'install' was not started and changed nothing.",
                      done.stderr)
        self.assertFalse((self.root / "usr/share" / OTHER).exists())
        self.assertTrue((self.root / RECORD).exists())


class AStoppedInstallIsTakenBackOutByRemove(_Case):

    def test_remove_takes_out_what_it_placed_and_says_so(self):
        self._a_stopped_install()
        done = self._pkm("remove", "--yes", NAME, as_root=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(
            f"Took the stopped install of {NAME} 1.0-1 back out: {PLACED} "
            f"files removed. {NAME} is not installed.",
            " ".join(done.stdout.split()))
        self.assertFalse(self.payload.exists())
        self.assertFalse((self.root / RECORD).exists())
        again = self._pkm("list")
        self.assertEqual(again.stderr, "")

    def test_a_preview_changes_nothing(self):
        self._a_stopped_install()
        done = self._pkm("remove", "--dry-run", NAME)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("Nothing was changed.", " ".join(done.stdout.split()))
        self.assertEqual(len(list(self.payload.iterdir())), PLACED)
        self.assertTrue((self.root / RECORD).exists())


class ACtrlCBetweenTheRecordAndTheCommitSaysItAtOnce(_Case):

    def test_the_record_s_lines_stand_in_place_of_a_traceback(self):
        done = self._pkm("install", "--archive", str(self.archive),
                         "--archive-trust", "loose", "--yes", NAME,
                         as_root=True, source=PKM_INTERRUPTED)
        self.assertEqual(done.returncode, -signal.SIGINT,
                         done.stdout + done.stderr)
        self.assertNotIn("Traceback", done.stderr)
        self.assertIn(f"pkm: the install of {NAME} 1.0-1 was stopped before "
                      f"it finished.", done.stderr)
        self.assertIn(f"     {PLACED} of its {FILES} files are in place, and "
                      f"{NAME} is not installed.", done.stderr)


class ARecordWhoseTransactionCommittedIsALeftover(_Case):

    def _a_leftover(self):
        from pkm import journal
        ok, msg = PackageInstaller(self.db, root=str(self.root)).install(
            NAME, archive_path=str(self.archive))
        self.assertTrue(ok, msg)
        journal.begin(self.root, journal.INSTALL, NAME, "1.0", self.files,
                      release=1)

    def test_a_command_that_reads_says_nothing_and_leaves_it(self):
        self._a_leftover()
        done = self._pkm("list")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertTrue((self.root / RECORD).exists())

    def test_a_command_that_changes_the_system_clears_it(self):
        self._a_leftover()
        self.assertEqual(self._asked("hold", [NAME]), (0, ""))
        self.assertFalse((self.root / RECORD).exists())

    def test_a_preview_leaves_it(self):
        self._a_leftover()
        self.assertEqual(self._asked("upgrade", [NAME], dry_run=True), (0, ""))
        self.assertTrue((self.root / RECORD).exists())


class WhatAStoppedPkmLeftUnpackedIsRemovedAtTheNextChange(_Case):

    def _left_behind(self):
        place = Path(rootpaths.staging_dir(self.root))
        (place / f"pkm-{NAME}-abc123").mkdir(parents=True)
        os.chmod(place, 0o700)
        (place / f"pkm-{NAME}-abc123" / "payload").write_bytes(b"x" * 2048)
        return place

    def test_a_command_that_changes_the_system_removes_it_and_says_so(self):
        place = self._left_behind()
        done = self._pkm("install", "--archive", str(self.archive),
                         "--archive-trust", "loose", "--yes", NAME,
                         as_root=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        said = " ".join(done.stdout.split())
        self.assertIn(
            f"Removed what a stopped pkm had left unpacked in {place}: ", said)
        self.assertIn(" in 1 entry.", said)
        self.assertEqual(os.listdir(place), [])

    def test_a_command_that_reads_leaves_it(self):
        place = self._left_behind()
        done = self._pkm("list")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(len(os.listdir(place)), 1)


if __name__ == "__main__":
    unittest.main()
