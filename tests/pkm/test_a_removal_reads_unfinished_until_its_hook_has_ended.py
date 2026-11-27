#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A removal stopped before its post-remove hook has ended is recorded as
unfinished, named by `pkm list` and `pkm verify`, and finished by
`pkm remove --finish`.

A removal unlinks the package's files, deletes its row and then runs its
post-remove hook, which needs the payload gone. The row cannot carry the
truth about the work after it, because it no longer exists. Before these
cases the deletion and the removal's history row were two commits, so a stop
between them left no record at all, and a stop on entry to the hook or while
it ran left a record that read as a finished removal.

The deletion and the removal's record are now one commit, and the record's
`ended` stays empty until the hook has ended. A stop before that commit
leaves the package's row in place (its files then read as missing to `pkm
verify`); a stop after it leaves the record open.

Each case removes a demo package from a throwaway root in a child process,
stops the child at one point (a signal it sends itself, a fault raised inside
pkm, an abort with core dumps disabled, or the hook signalling pkm while it
runs), and reads the database through a fresh connection once the child has
ended. A stand-in for chroot runs the hook under the throwaway root, as pkm's
own post-remove hook cases do. Nothing outside the throwaway root is written.
"""
from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "igos-build") not in sys.path:
    sys.path.insert(1, str(REPO_ROOT / "igos-build"))

from pkm import rootpaths  # noqa: E402
from pkm.database import PackageDB  # noqa: E402

UNSHARE = "/usr/bin/unshare"

POINTS = {
    # The removal's record, written after the deletion.
    "r0_the_record": ("PackageDB", "log_operation", 1),
    # The package's post-remove hook, on entry.
    "r1_the_post_remove_hook": ("PackageRemover", "_run_post_remove_hook", 1),
}
KINDS = ("sigint", "sigterm", "sighup", "sigkill", "fault", "abort")
RUNNING_KINDS = {"sigint": "INT", "sigterm": "TERM", "sighup": "HUP",
                 "sigkill": "KILL"}

STUB_CHROOT = (
    "#!/bin/bash\n"
    "root=\"$1\"; shift\n"
    "prog=\"$1\"; shift\n"
    "exec \"${root%/}$prog\" \"$@\"\n"
)

CHILD = r'''
import ctypes, os, signal, sys
sys.path.insert(0, {repo!r})
sys.path.insert(1, {repo!r} + "/igos-build")
import pkm, pkm.remover as rem, pkm.database as dbm
from pkm import rootpaths
assert os.path.realpath(pkm.__file__).startswith({repo!r} + os.sep), pkm.__file__
rem.CHROOT = {chroot!r}
KIND, POINT, TARGET = {kind!r}, {point!r}, {target!r}
side = open({side!r}, "a", buffering=1)
side.write("PID %d\n" % os.getpid())

def no_core_dump():
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(4, 0, 0, 0, 0) != 0 or libc.prctl(3, 0, 0, 0, 0) != 0:
        side.write("REFUSED: the child could not be made non-dumpable\n")
        os._exit(97)

def stop():
    side.write("STOP %s at %s\n" % (KIND, POINT))
    if KIND == "sigint":
        os.kill(os.getpid(), signal.SIGINT)
    elif KIND == "sigterm":
        os.kill(os.getpid(), signal.SIGTERM)
    elif KIND == "sighup":
        os.kill(os.getpid(), signal.SIGHUP)
    elif KIND == "sigkill":
        os.kill(os.getpid(), signal.SIGKILL)
    elif KIND == "fault":
        raise RuntimeError("a fault inside pkm at " + POINT)
    elif KIND == "abort":
        no_core_dump()
        os.abort()
    side.write("AFTER-STOP\n")

if TARGET:
    owner = {{"PackageRemover": rem.PackageRemover,
              "PackageDB": dbm.PackageDB}}[TARGET[0]]
    real = getattr(owner, TARGET[1])
    calls = []
    def wrapped(*a, **k):
        calls.append(1)
        if len(calls) == TARGET[2]:
            stop()
        return real(*a, **k)
    setattr(owner, TARGET[1], wrapped)

root = {root!r}
db = dbm.PackageDB(rootpaths.db_path(root), root=root)
ok, msg = rem.PackageRemover(db, root=root).remove("demo")
side.write("REMOVE RETURNED %r\n" % (ok,))
'''


def _setup(scratch, hook_body=None):
    """A throwaway root with demo 1.0 installed, its post-remove hook shipped
    when `hook_body` is given, and the chroot stand-in."""
    scratch = Path(scratch)
    root = scratch / "root"
    (root / "usr/bin").mkdir(parents=True)
    (root / "usr/bin/demo").write_text("payload\n")
    db = PackageDB(rootpaths.db_path(str(root)), root=str(root))
    try:
        pid = db.add_installed(name="demo", version="1.0",
                               install_method="archive")
        db.add_files(pid, ["usr/bin/demo"])
    finally:
        db.close()
    if hook_body is not None:
        hook = root / "var/lib/pkm/hooks/demo/post-remove"
        hook.parent.mkdir(parents=True)
        hook.write_text("#!/bin/bash\n" + hook_body)
        hook.chmod(0o755)
    stub = scratch / "stub-chroot"
    stub.write_text(STUB_CHROOT)
    stub.chmod(0o755)
    return root, stub


def _witness_hook(scratch):
    return f'printf ran >> {Path(scratch) / "hook-ran"}\n'


def fire(scratch, kind, point=None, target=None, hook_body=None):
    """Remove demo in a child stopped as asked; return (the side log, the
    row or None, the history columns, the removal rows, the child's output)."""
    scratch = Path(scratch)
    if hook_body is None:
        hook_body = _witness_hook(scratch)
    root, stub = _setup(scratch, hook_body)
    side = scratch / "side.log"
    child = scratch / "child.py"
    child.write_text(CHILD.format(
        repo=str(REPO_ROOT), kind=kind, point=point, target=target,
        side=str(side), root=str(root), chroot=str(stub)))
    done = subprocess.run([sys.executable, "-I", "-B", str(child)],
                          capture_output=True, text=True, timeout=300,
                          stdin=subprocess.DEVNULL)
    conn = sqlite3.connect(
        f"file:{rootpaths.db_path(str(root))}?mode=ro", uri=True)
    try:
        row = conn.execute(
            "SELECT version FROM installed WHERE name = 'demo'").fetchone()
        cols = [r[1] for r in conn.execute("PRAGMA table_info(history)")]
        removals = [dict(zip(cols, r)) for r in conn.execute(
            "SELECT * FROM history WHERE package_name = 'demo' "
            "AND operation = 'remove' ORDER BY id")]
    finally:
        conn.close()
    text = side.read_text() if side.exists() else ""
    return text, row, cols, removals, done.stdout + done.stderr


def _wait_for_exit(pid_file, seconds=10.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            pid = int(Path(pid_file).read_text().strip())
        except (OSError, ValueError):
            return
        if not Path(f"/proc/{pid}").exists():
            return
        time.sleep(0.05)


class _StoppedRemovalCase(unittest.TestCase):

    def assert_stop_fired(self, side, output):
        self.assertIn("STOP ", side, "the stop did not fire:\n" + output)
        self.assertNotIn("AFTER-STOP", side,
                         "the stop did not end the step:\n" + output)
        self.assertNotIn("REMOVE RETURNED", side,
                         "the removal ran to its end:\n" + output)

    def assert_record_open(self, row, cols, removals, output):
        self.assertIsNone(row, "the row is still there\n" + output)
        self.assertIn("ended", cols,
                      "no record can say that the removal's post-remove "
                      "work has not ended\n" + output)
        self.assertEqual(len(removals), 1, output)
        self.assertIsNone(removals[0]["ended"],
                          f"the removal reads ended at "
                          f"{removals[0]['ended']!r}\n" + output)


class AStoppedRemovalIsRecordedUnfinished(_StoppedRemovalCase):
    """One case for each point and each kind of stop."""


def _before_the_record_case(kind):
    point = "r0_the_record"

    def case(self):
        with tempfile.TemporaryDirectory(prefix="unfinished-rm-") as scratch:
            side, row, cols, removals, output = fire(
                scratch, kind, point, POINTS[point])
        self.assert_stop_fired(side, output)
        # The deletion rides the record's commit: stopped before it, the
        # package's row is still there to say what is on disk.
        self.assertIsNotNone(
            row, "the row is gone and nothing records its removal\n" + output)
        self.assertEqual(removals, [], output)
    case.__name__ = f"test_{point}_{kind}"
    case.__doc__ = (f"A {kind} before the removal's record leaves the row "
                    f"in place.")
    return case


def _hook_entry_case(kind):
    point = "r1_the_post_remove_hook"

    def case(self):
        with tempfile.TemporaryDirectory(prefix="unfinished-rm-") as scratch:
            side, row, cols, removals, output = fire(
                scratch, kind, point, POINTS[point])
            hook_ran = (Path(scratch) / "hook-ran").exists()
        self.assert_stop_fired(side, output)
        self.assertFalse(hook_ran, output)
        self.assert_record_open(row, cols, removals, output)
    case.__name__ = f"test_{point}_{kind}"
    case.__doc__ = (f"A {kind} on entry to the post-remove hook leaves the "
                    f"removal open.")
    return case


def _hook_running_case(kind, sig):
    def case(self):
        with tempfile.TemporaryDirectory(prefix="unfinished-rm-") as scratch:
            body = (
                f'printf "%s\\n" "$$" > {Path(scratch) / "hook-pid"}\n'
                f'printf "%s\\n" "$PPID" > {Path(scratch) / "hook-ppid"}\n'
                f'kill -s {sig} "$PPID"\n'
                'sleep 1\n'
            )
            side, row, cols, removals, output = fire(
                scratch, kind, hook_body=body)
            _wait_for_exit(Path(scratch) / "hook-pid")
            ppid_file = Path(scratch) / "hook-ppid"
            ppid = ppid_file.read_text().strip() if ppid_file.exists() else ""
        pids = [ln.split()[1] for ln in side.splitlines()
                if ln.startswith("PID ")]
        self.assertTrue(pids and ppid == pids[0],
                        f"the hook's parent {ppid!r} is not the removal "
                        f"{pids!r}: the stop did not reach pkm\n" + output)
        self.assertNotIn("REMOVE RETURNED", side,
                         "the removal ran to its end:\n" + output)
        self.assert_record_open(row, cols, removals, output)
    case.__name__ = f"test_r2_hook_running_{kind}"
    case.__doc__ = (f"A {kind} to pkm while the post-remove hook runs leaves "
                    f"the removal open.")
    return case


for _kind in KINDS:
    for _make in (_before_the_record_case, _hook_entry_case):
        _case = _make(_kind)
        setattr(AStoppedRemovalIsRecordedUnfinished, _case.__name__, _case)
for _kind, _sig in RUNNING_KINDS.items():
    _case = _hook_running_case(_kind, _sig)
    setattr(AStoppedRemovalIsRecordedUnfinished, _case.__name__, _case)


class TheRecordEndsOnlyWhenTheHookHasEnded(_StoppedRemovalCase):

    def test_a_removal_that_runs_its_hook_to_the_end_is_ended(self):
        with tempfile.TemporaryDirectory(prefix="unfinished-rm-") as scratch:
            side, row, cols, removals, output = fire(scratch, "none")
            hook_ran = (Path(scratch) / "hook-ran").exists()
        self.assertIn("REMOVE RETURNED True", side, output)
        self.assertTrue(hook_ran, output)
        self.assertIsNone(row, output)
        self.assertEqual(len(removals), 1, output)
        self.assertIsNotNone(removals[0].get("ended"), output)

    def test_a_removal_with_no_hook_is_ended_in_the_row_s_commit(self):
        # The record is opened before the removal's first change and, with no
        # hook to run, ends in the commit that deletes the row.
        with tempfile.TemporaryDirectory(prefix="unfinished-rm-") as scratch:
            root, _stub = _setup(scratch)
            db = PackageDB(rootpaths.db_path(str(root)), root=str(root))
            try:
                from pkm.remover import PackageRemover
                ok, _msg = PackageRemover(db, root=str(root)).remove("demo")
                rows = db.conn.execute(
                    "SELECT timestamp, ended FROM history "
                    "WHERE operation = 'remove'").fetchall()
            finally:
                db.close()
        self.assertTrue(ok)
        self.assertEqual(len(rows), 1)
        self.assertIsNotNone(rows[0][1])
        self.assertLessEqual(rows[0][0], rows[0][1])


def _namespace_refusal():
    done = subprocess.run([UNSHARE, "-r", "/bin/true"], capture_output=True,
                          text=True, stdin=subprocess.DEVNULL)
    if done.returncode != 0:
        return (f"unshare -r refused: rc {done.returncode}: "
                f"{done.stderr.strip()}")
    return None


def pkm_cli(root, stub, *argv, as_root=False):
    """pkm's command line in a fresh process against `root`, with the
    chroot stand-in; `as_root` runs it as the root of a user namespace of
    its own, which pkm's mutating commands require."""
    code = ("import sys; sys.path.insert(0, %r); sys.path.insert(1, %r); "
            "import pkm.remover as rem; rem.CHROOT = %r; "
            "from pkm.cli import main; "
            "sys.argv = ['pkm', '--root', %r] + %r; main()"
            % (str(REPO_ROOT), str(REPO_ROOT / "igos-build"), str(stub),
               str(root), list(argv)))
    argv_ = [sys.executable, "-I", "-B", "-c", code]
    if as_root:
        argv_ = [UNSHARE, "-r"] + argv_
    done = subprocess.run(argv_, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=300)
    return done.returncode, done.stdout + done.stderr


class WhatAPersonSeesAfterAStoppedRemoval(_StoppedRemovalCase):

    def setUp(self):
        refused = _namespace_refusal()
        if refused:
            self.skipTest(refused)

    def test_list_and_verify_name_it_and_finish_runs_the_hook_and_ends_it(self):
        point = "r1_the_post_remove_hook"
        with tempfile.TemporaryDirectory(prefix="unfinished-rm-") as scratch:
            side, row, cols, removals, output = fire(
                scratch, "sigkill", point, POINTS[point])
            root, stub = Path(scratch) / "root", Path(scratch) / "stub-chroot"
            list_rc, listed = pkm_cli(root, stub, "list")
            verify_rc, verified = pkm_cli(root, stub, "verify", "--all")
            one_rc, one = pkm_cli(root, stub, "verify", "demo")
            hook_before = (Path(scratch) / "hook-ran").exists()
            finish_rc, finished = pkm_cli(root, stub, "remove", "--finish",
                                          "demo", as_root=True)
            hook_after = (Path(scratch) / "hook-ran").exists()
            after_rc, after = pkm_cli(root, stub, "list")
            again_rc, again = pkm_cli(root, stub, "remove", "--finish",
                                      "demo", as_root=True)
        self.assert_stop_fired(side, output)
        self.assert_record_open(row, cols, removals, output)
        words = {k: " ".join(v.split()) for k, v in (
            ("list", listed), ("verify", verified), ("one", one),
            ("finish", finished), ("after", after), ("again", again))}
        line = "demo 1.0 — its removal began at "
        self.assertEqual(list_rc, 0, listed)
        self.assertIn("Unfinished removals (1):", words["list"])
        self.assertIn(line, words["list"])
        self.assertIn("Finish it with: sudo pkm remove --finish demo",
                      words["list"])
        self.assertEqual(verify_rc, 1, verified)
        self.assertIn(line, words["verify"])
        self.assertIn(line, words["one"])
        self.assertFalse(hook_before)
        self.assertEqual(finish_rc, 0, finished)
        self.assertTrue(hook_after, finished)
        self.assertIn("Finished the removal of demo 1.0: its post-remove "
                      "hook ran again.", words["finish"])
        self.assertNotIn("Unfinished removals", words["after"])
        self.assertEqual(again_rc, 1, again)
        self.assertIn("no unfinished removal of demo is recorded",
                      words["again"])


if __name__ == "__main__":
    unittest.main()
