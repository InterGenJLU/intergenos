#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""`pkm upgrade` offers a package whose install did not finish again at the
build it already has, names it as a reinstall, and the reinstall clears the
mark.

`pkm upgrade` chose its queue by comparing versions and releases alone, so a
package whose row says its install did not finish (or that a failed critical
hook left degraded) was passed over as current whenever the repository, or
the archive named, carried the same build: the mark stood and the command a
person reaches for to bring the machine up to date never offered to clear it.

The same-build entry is now in the queue, its plan line says why, and the
reinstall runs the post-install work again; its row reads whole once that
work has ended.
"""
from __future__ import annotations

import contextlib
import io
import sqlite3
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "igos-build") not in sys.path:
    sys.path.insert(1, str(REPO_ROOT / "igos-build"))

from pkm import cli, rootpaths  # noqa: E402
from pkm.database import PackageDB  # noqa: E402

UNFINISHED = ("unfinished: the post-install work of 1.0-1 began at "
              "2026-11-27T15:00:00+00:00 and has not ended")


class _Repo:
    """The signed index's answer for one package."""

    def __init__(self, **entries):
        self.entries = entries

    def get_package(self, name):
        return self.entries.get(name)


def _args(**over):
    base = dict(allow_downgrade=False, ignore_holds=False,
                upgrade_security_only=False, packages=[])
    base.update(over)
    return types.SimpleNamespace(**base)


class _CandidacyCase(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="upgrade-again-")
        self.root = Path(self._tmp.name) / "root"
        self.root.mkdir()
        self.db = PackageDB(Path(self._tmp.name) / "t.db", root=str(self.root))
        self.db.add_installed(name="demo", version="1.0", release=1,
                              install_method="archive")
        self.remote = {"name": "demo", "version": "1.0", "release": 1,
                       "depends": [], "size": 0}
        self.repo = _Repo(demo=self.remote)

    def tearDown(self):
        self.db.close()
        self._tmp.cleanup()

    def _mark(self, reason):
        # The row as a stopped install, or a failed critical hook, left it.
        self.db.conn.execute(
            "UPDATE installed SET degraded = ? WHERE name = 'demo'", (reason,))
        self.db.conn.commit()

    def _candidates(self, **over):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            got, _held = cli._repository_upgrade_candidates(
                self.db, self.repo, _args(**over))
        return got, out.getvalue()


class TheQueueOffersTheSameBuildAgain(_CandidacyCase):

    def test_an_unfinished_install_at_the_repository_s_build_is_queued(self):
        self._mark(UNFINISHED)
        got, said = self._candidates()
        self.assertEqual([(p["name"], r["version"]) for p, r in got],
                         [("demo", "1.0")], said)

    def test_a_degraded_install_at_the_repository_s_build_is_not_queued(self):
        # A failed critical hook's cause (a signing that needs its passphrase
        # in hand, for one) stands until the person acts: offered again, the
        # reinstall would fail on it again at every pkm upgrade.
        self._mark("linux-uki-sign")
        got, said = self._candidates()
        self.assertEqual(got, [], said)

    def test_a_replacement_that_did_not_finish_is_queued(self):
        self._mark("unfinished: the replacement of 1.0-1 began at "
                   "2026-11-27T00:00:00+00:00 and has not ended")
        got, said = self._candidates()
        self.assertEqual([(p["name"], r["version"]) for p, r in got],
                         [("demo", "1.0")], said)

    def test_a_whole_install_at_the_repository_s_build_is_not(self):
        got, said = self._candidates()
        self.assertEqual(got, [], said)
        out = io.StringIO()
        with patch.object(cli, "repo_manager", return_value=self.repo), \
                patch.object(cli, "_INSTALL_ROOT", self.root), contextlib.redirect_stdout(out):
            self.assertEqual(cli.cmd_upgrade(self.db, _args(upgrade_all=True)), 0)
        self.assertIn("Everything is up to date.", out.getvalue())

    def test_a_named_unfinished_install_is_queued(self):
        self._mark(UNFINISHED)
        got, said = self._candidates(packages=["demo"])
        self.assertEqual([p["name"] for p, _r in got], ["demo"], said)

    def test_the_plan_names_it_as_a_reinstall_and_why(self):
        self._mark(UNFINISHED)
        got, _said = self._candidates()
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            cli._print_upgrade_plan_summary(got, [], self.db)
        words = " ".join(out.getvalue().split())
        self.assertIn("demo 1.0-1 -> 1.0-1 (reinstall: its last install did "
                      "not finish)", words)


CHILD_STOPPED_INSTALL = r'''
import os, signal, sys
sys.path.insert(0, {repo!r})
sys.path.insert(1, {repo!r} + "/igos-build")
import pkm, pkm.installer as inst, pkm.database as dbm
from pkm import rootpaths
assert os.path.realpath(pkm.__file__).startswith({repo!r} + os.sep), pkm.__file__
real = inst.run_canonical_hooks
calls = []
def stopped(*a, **k):
    calls.append(1)
    if len(calls) == 2:  # the system updates, the install's last hooks
        os.kill(os.getpid(), signal.SIGKILL)
    return real(*a, **k)
inst.run_canonical_hooks = stopped
root = {root!r}
db = dbm.PackageDB(rootpaths.db_path(root), root=root)
inst.PackageInstaller(db, root=root).install("demo", archive_path={archive!r})
'''


def _archive(tmp):
    """The demo archive with no script of its own: its post-install work is
    the system updates alone, and the archive is exactly the build its
    install records, so the queue's same-build reading applies to it."""
    import tarfile
    stg = Path(tmp) / "stg-demo-1.0"
    (stg / "usr/bin").mkdir(parents=True)
    (stg / "usr/bin/demo").write_text("payload\n")
    (stg / ".PKGINFO").write_text("pkgname = demo\npkgver = 1.0\n")
    arc = Path(tmp) / "demo-1.0.igos.tar.gz"
    with tarfile.open(arc, "w:gz") as tf:
        tf.add(stg, arcname=".")
    return arc


def _row(root):
    conn = sqlite3.connect(
        f"file:{rootpaths.db_path(str(root))}?mode=ro", uri=True)
    try:
        return conn.execute(
            "SELECT version, release, degraded FROM installed "
            "WHERE name = 'demo' AND superseded_by IS NULL").fetchone()
    finally:
        conn.close()


REINSTALL_STEP = r'''
import sys
sys.path.insert(0, {repo!r})
sys.path.insert(1, {repo!r} + "/igos-build")
import pkm.database as dbm
from pkm import rootpaths
from pkm.installer import PackageInstaller
from pkm.remover import PackageRemover
root = {root!r}
db = dbm.PackageDB(rootpaths.db_path(root), root=root)
# The step cmd_upgrade takes for each entry of its queue: the installed
# release out without its removal hooks, then the queued archive in.
ok, msg = PackageRemover(db).remove("demo", force=True, run_pre_remove_hook=False)
assert ok, msg
ok, msg = PackageInstaller(db, root=root).install("demo", archive_path={archive!r})
print("REINSTALL", ok, msg)
'''


class TheSameBuildReinstallClearsTheMark(unittest.TestCase):
    """`pkm upgrade` refuses an install root other than the running system
    (it can restart that system's services), so the command is read here in
    its two halves: the queue it builds from a named archive, and the step it
    takes for each queued entry, each in a process of its own."""

    def test_the_archive_s_own_build_is_queued_and_its_reinstall_finishes_it(self):
        with tempfile.TemporaryDirectory(prefix="upgrade-again-") as tmp:
            tmp = Path(tmp)
            root = tmp / "root"
            root.mkdir()
            archive = _archive(tmp)
            child = tmp / "child.py"
            child.write_text(CHILD_STOPPED_INSTALL.format(
                repo=str(REPO_ROOT), root=str(root), archive=str(archive)))
            stopped = subprocess.run(
                [sys.executable, "-I", "-B", str(child)], capture_output=True,
                text=True, stdin=subprocess.DEVNULL, timeout=300)
            before = _row(root)
            db = PackageDB(rootpaths.db_path(str(root)), root=str(root))
            out = io.StringIO()
            try:
                with contextlib.redirect_stdout(out), \
                        contextlib.redirect_stderr(out):
                    queued, _held = cli._local_archive_upgrade_candidates(
                        db, _Repo(), _args(packages=["demo"],
                                           archive_trust="loose"),
                        str(archive))
            finally:
                db.close()
            step = tmp / "step.py"
            step.write_text(REINSTALL_STEP.format(
                repo=str(REPO_ROOT), root=str(root), archive=str(archive)))
            done = subprocess.run(
                [sys.executable, "-I", "-B", str(step)], capture_output=True,
                text=True, stdin=subprocess.DEVNULL, timeout=300)
            after = _row(root)
        said = " ".join(out.getvalue().split())
        self.assertEqual(stopped.returncode, -9,
                         stopped.stdout + stopped.stderr)
        self.assertIsNotNone(before)
        self.assertTrue((before[2] or "").startswith("unfinished: "),
                        f"the stopped install reads {before[2]!r}")
        self.assertIn("is installed at exactly the archive's build", said)
        self.assertIn("but its last install did not finish. Reinstalling it "
                      "from the archive runs that work again.", said)
        self.assertEqual([p["name"] for p, _c in queued], ["demo"], said)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("REINSTALL True", done.stdout, done.stderr)
        self.assertEqual(after[:2], ("1.0", 1))
        self.assertIsNone(after[2], done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
