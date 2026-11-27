#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An install stopped after its database transaction commits reads as
unfinished until its last post-install step has ended.

install() commits the package's row and file list first and then does the
post-install work: the configuration sidecars, the text manifest and its
stamp, the package's own post-install hook, sysusers and tmpfiles, the hook
recorder's bound and its two walks around the package's script, the script
itself, the recording of what the script wrote, the tables hook-managed by
rule, the system updates, the manifest re-emit and the checksum reconcile.
Before these cases a stop anywhere in that stretch left a row that read
whole: `pkm list` plain, `pkm verify` 0, and `pkm upgrade` passing the
package over as current, although the work had not run. Measured: every one
of 94 stops, at 15 points under six kinds of stop.

The row now carries an unfinished marker in its `degraded` column, written in
the same transaction as the row itself, so it is on disk before the first
step starts and survives a kill or a power loss with the row. Only the end of
the last step clears it; a step that fails in a way pkm already marks keeps
its own reason in its place.

Each case installs a demo archive into a throwaway root in a child process,
stops the child on entry to one point (a signal it sends itself, a fault
raised inside pkm, or an abort with core dumps disabled), and then reads the
row through a fresh connection once the child has ended. Nothing outside the
throwaway root is written.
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

HOOK = (
    'mkdir -p "$PKM_PACKAGE_ROOT/var/cache/demo"\n'
    'printf generated > "$PKM_PACKAGE_ROOT/var/cache/demo/index"\n'
)

# The points after the commit, in the order install() reaches them: the
# function stopped on entry, where it lives, and which of its calls.
POINTS = {
    "p01_config_sidecars": ("inst", "materialize_pkmnew_sidecars", 1),
    "p02_text_manifest": ("PackageInstaller", "_write_manifest", 1),
    "p03_manifest_stamp": ("PackageDB", "set_manifest_sha256", 1),
    "p04_own_post_install_hook": ("PackageInstaller", "_run_post_install_hook", 1),
    "p05_sysusers_tmpfiles": ("inst", "run_canonical_hooks", 1),
    "p06_the_bound": ("inst", "walk_bound", 1),
    "p07_walk_before": ("inst", "fs_snapshot", 1),
    "p08_own_payload_states": ("PackageInstaller", "_own_payload_states", 1),
    "p09_the_script": ("inst", "run_archive_lifecycle_hook", 1),
    "p10_walk_after": ("inst", "fs_snapshot", 2),
    "p11_the_recording": ("PackageDB", "record_generated_files", 1),
    "p12_by_rule_tables": ("PackageInstaller", "_record_hook_managed_by_rule", 1),
    "p13_system_updates": ("inst", "run_canonical_hooks", 2),
    "p14_manifest_re_emit": ("PackageInstaller", "_write_manifest", 2),
    "p15_checksum_reconcile": ("PackageDB", "reconcile_checksums_from_live", 1),
}
KINDS = ("sigint", "sigterm", "sighup", "sigkill", "fault", "abort")
# The script stops pkm while it runs: the signal goes to its parent.
RUNNING_KINDS = {"sigint": "INT", "sigterm": "TERM", "sighup": "HUP",
                 "sigkill": "KILL"}

CHILD = r'''
import ctypes, os, signal, sys
sys.path.insert(0, {repo!r})
sys.path.insert(1, {repo!r} + "/igos-build")
import pkm, pkm.installer as inst, pkm.database as dbm
from pkm import rootpaths
assert os.path.realpath(pkm.__file__).startswith({repo!r} + os.sep), pkm.__file__
KIND, POINT, TARGET = {kind!r}, {point!r}, {target!r}
side = open({side!r}, "a", buffering=1)
side.write("PID %d\n" % os.getpid())

def no_core_dump():
    # An abort with the process marked non-dumpable: the kernel writes no
    # core and hands nothing to a core handler. Refused, the case ends here.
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
    elif KIND == "dberror":
        import sqlite3
        raise sqlite3.OperationalError("disk I/O error (at " + POINT + ")")
    side.write("AFTER-STOP\n")

if TARGET:
    owner = {{"inst": inst, "PackageInstaller": inst.PackageInstaller,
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
ok, msg = inst.PackageInstaller(db, root=root).install(
    "demo", archive_path={archive!r})
side.write("INSTALL RETURNED %r\n" % (ok,))
'''


def _archive(tmp, hook_body=HOOK):
    """A demo archive in the shape pkm's own hook tests build."""
    import tarfile
    stg = Path(tmp) / "stg-demo-1.0"
    (stg / "usr/bin").mkdir(parents=True)
    (stg / "usr/bin/demo").write_text("payload\n")
    (stg / ".PKGINFO").write_text("pkgname = demo\npkgver = 1.0\n")
    scripts = stg / ".scripts"
    scripts.mkdir()
    hook = scripts / "post_install.sh"
    hook.write_text("#!/bin/bash\nset -e\n" + hook_body)
    hook.chmod(0o755)
    arc = Path(tmp) / "demo-1.0.igos.tar.gz"
    with tarfile.open(arc, "w:gz") as tf:
        tf.add(stg, arcname=".")
    return arc


def fire(scratch, kind, point=None, target=None, hook_body=HOOK):
    """Install the demo archive in a child stopped as asked; return what is
    left: (the child's exit, its side log, the row or None, the child's
    output)."""
    scratch = Path(scratch)
    root = scratch / "root"
    root.mkdir()
    archive = _archive(scratch, hook_body=hook_body)
    side = scratch / "side.log"
    child = scratch / "child.py"
    child.write_text(CHILD.format(
        repo=str(REPO_ROOT), kind=kind, point=point, target=target,
        side=str(side), root=str(root), archive=str(archive)))
    done = subprocess.run([sys.executable, "-I", "-B", str(child)],
                          capture_output=True, text=True, timeout=300,
                          stdin=subprocess.DEVNULL)
    db_file = rootpaths.db_path(str(root))
    row = None
    if Path(db_file).exists():
        conn = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
        try:
            got = conn.execute(
                "SELECT version, release, degraded FROM installed "
                "WHERE name = 'demo' AND superseded_by IS NULL").fetchone()
        finally:
            conn.close()
        row = None if got is None else {
            "version": got[0], "release": got[1], "degraded": got[2]}
    text = side.read_text() if side.exists() else ""
    return done.returncode, text, row, done.stdout + done.stderr


def _wait_for_exit(pid_file, seconds=10.0):
    """Wait until the process whose pid the script wrote has ended."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            pid = int(Path(pid_file).read_text().strip())
        except (OSError, ValueError):
            return
        if not Path(f"/proc/{pid}").exists():
            return
        time.sleep(0.05)


class _StoppedInstallCase(unittest.TestCase):
    """The assertions every stopped install answers to."""

    def assert_stop_fired(self, side, output):
        self.assertIn("STOP ", side, "the stop did not fire:\n" + output)
        self.assertNotIn("AFTER-STOP", side,
                         "the stop did not end the step:\n" + output)
        self.assertNotIn("INSTALL RETURNED", side,
                         "the install ran to its end:\n" + output)

    def assert_reads_unfinished(self, row, output):
        self.assertIsNotNone(
            row, "the row is not there: the stop came before the commit\n"
            + output)
        self.assertEqual(row["version"], "1.0")
        self.assertTrue(
            (row["degraded"] or "").startswith("unfinished: "),
            f"the row reads {row['degraded']!r}, not unfinished\n" + output)
        self.assertIn("1.0-1", row["degraded"])
        self.assertIn("has not ended", row["degraded"])


class AStoppedInstallReadsUnfinished(_StoppedInstallCase):
    """One case for each point after the commit and each kind of stop."""


def _point_case(point, target, kind):
    def case(self):
        with tempfile.TemporaryDirectory(prefix="unfinished-") as scratch:
            rc, side, row, output = fire(scratch, kind, point, target)
        self.assert_stop_fired(side, output)
        self.assert_reads_unfinished(row, output)
    case.__name__ = f"test_{point}_{kind}"
    case.__doc__ = f"A {kind} on entry to {point} leaves the row unfinished."
    return case


def _running_case(kind, sig):
    def case(self):
        body = HOOK + (
            'printf "%s\\n" "$$" > "$PKM_PACKAGE_ROOT/../script-pid"\n'
            'printf "%s\\n" "$PPID" > "$PKM_PACKAGE_ROOT/../script-ppid"\n'
            f'kill -s {sig} "$PPID"\n'
            'sleep 1\n'
        )
        with tempfile.TemporaryDirectory(prefix="unfinished-") as scratch:
            rc, side, row, output = fire(scratch, kind, hook_body=body)
            _wait_for_exit(Path(scratch) / "script-pid")
            ppid_file = Path(scratch) / "script-ppid"
            ppid = ppid_file.read_text().strip() if ppid_file.exists() else ""
        pids = [ln.split()[1] for ln in side.splitlines()
                if ln.startswith("PID ")]
        self.assertTrue(pids and ppid == pids[0],
                        f"the script's parent {ppid!r} is not the install "
                        f"{pids!r}: the stop did not reach pkm\n" + output)
        self.assertNotIn("INSTALL RETURNED", side,
                         "the install ran to its end:\n" + output)
        self.assert_reads_unfinished(row, output)
    case.__name__ = f"test_p09b_script_running_{kind}"
    case.__doc__ = (f"A {kind} to pkm while its script runs leaves the row "
                    f"unfinished.")
    return case


for _point, _target in POINTS.items():
    for _kind in KINDS:
        _case = _point_case(_point, _target, _kind)
        setattr(AStoppedInstallReadsUnfinished, _case.__name__, _case)
for _kind, _sig in RUNNING_KINDS.items():
    _case = _running_case(_kind, _sig)
    setattr(AStoppedInstallReadsUnfinished, _case.__name__, _case)


def pkm_cli(root, *argv):
    """pkm's own command line in a fresh process, against `root`."""
    done = subprocess.run(
        [sys.executable, "-I", "-B", "-c",
         "import sys; sys.path.insert(0, %r); sys.path.insert(1, %r); "
         "from pkm.cli import main; sys.argv = ['pkm', '--root', %r] + %r; "
         "main()" % (str(REPO_ROOT), str(REPO_ROOT / "igos-build"), str(root),
                     list(argv))],
        capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=300)
    return done.returncode, done.stdout + done.stderr


class WhatAPersonSeesAfterAStoppedInstall(_StoppedInstallCase):

    def test_pkm_list_and_pkm_verify_say_the_install_did_not_finish(self):
        point = "p13_system_updates"
        with tempfile.TemporaryDirectory(prefix="unfinished-") as scratch:
            rc, side, row, output = fire(scratch, "sigkill", point,
                                         POINTS[point])
            root = Path(scratch) / "root"
            list_rc, listed = pkm_cli(root, "list")
            verify_rc, verified = pkm_cli(root, "verify", "demo")
        self.assert_stop_fired(side, output)
        self.assert_reads_unfinished(row, output)
        # Both commands wrap their lines to the terminal; read them as words.
        listed_words = " ".join(listed.split())
        verified_words = " ".join(verified.split())
        self.assertEqual(list_rc, 0, listed)
        self.assertIn("[DEGRADED: unfinished: the post-install work of "
                      "1.0-1 began at ", listed_words)
        self.assertEqual(verify_rc, 1, verified)
        self.assertIn("demo: DEGRADED — files ok, but its install did not "
                      "finish (unfinished: the post-install work of 1.0-1",
                      verified_words)
        self.assertNotIn("critical hook(s) failed", verified_words)


class TheMarkIsClearedOnlyByTheEnd(_StoppedInstallCase):

    def test_an_install_that_runs_to_its_end_reads_whole(self):
        with tempfile.TemporaryDirectory(prefix="unfinished-") as scratch:
            rc, side, row, output = fire(scratch, "none")
        self.assertIn("INSTALL RETURNED True", side, output)
        self.assertIsNotNone(row, output)
        self.assertIsNone(row["degraded"], output)

    def test_a_step_pkm_marks_keeps_its_own_reason_over_the_mark(self):
        # The recording fails in a way pkm already marks: its reason, not the
        # unfinished mark, is what the row says at the end, and the end does
        # not clear it.
        with tempfile.TemporaryDirectory(prefix="unfinished-") as scratch:
            rc, side, row, output = fire(
                scratch, "dberror", "p11_the_recording",
                POINTS["p11_the_recording"])
        self.assertIn("INSTALL RETURNED", side, output)
        self.assertIsNotNone(row, output)
        self.assertTrue(
            (row["degraded"] or "").startswith("hook-output recording failed"),
            f"the row reads {row['degraded']!r}\n" + output)


if __name__ == "__main__":
    unittest.main()
