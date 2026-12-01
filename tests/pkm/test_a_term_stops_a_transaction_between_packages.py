#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A TERM stops an install between packages, never inside a package's write.

`pkm install c` resolves a, b and c, then downloads and installs each in turn.
A TERM was pkm's default end wherever it landed, a package's write among the
places: its files partly on disk and its record missing. Each case runs the
shipped command code in a process of its own, its collaborators stood in for,
and sends that process a real SIGTERM at a named point:

  1. inside b's write: the TERM is held, b is finished, c is never begun, and
     pkm says so, the facts only, with one line for its caller last;
  2. inside b's download: the install stops there at once, b not installed;
  3. no TERM (the control): every package is installed and nothing says
     stopped, which shows the absences above are measurements.

A TERM held during pkm's own upgrade is carried into the pkm it executes,
which stops at its first point (the last case).
"""

import json
import os
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

TREE = str(Path(__file__).resolve().parents[2])
STOPPED_PREFIX = "pkm stopped: "

CHILD = """\
    import argparse, io, os, signal, sys, time
    from unittest.mock import MagicMock, patch
    sys.path.insert(0, sys.argv[1])
    import pkm.cli as cli
    marks, term_at = sys.argv[2], sys.argv[3]

    def mark(what):
        with open(os.path.join(marks, "log"), "a") as f:
            f.write(what + "\\n")

    def entry(name):
        return {"name": name, "version": "1.0", "release": 1,
                "sha256": "a" * 64, "size": 1000, "installed_size": 4000}

    def download(name, reporter=None):
        if term_at == "download" and name == "b":
            os.kill(os.getpid(), signal.SIGTERM)
            for _ in range(200):          # the body still arriving
                time.sleep(0.01)
        mark("downloaded " + name)
        return True, "/nonexistent/%s.igos.tar.gz" % name

    first = [(False, "No archive found for 'c'")]

    def install(name, **kwargs):
        if first:
            return first.pop()
        mark("write begun " + name)
        if term_at == "write" and name == "b":
            os.kill(os.getpid(), signal.SIGTERM)
            time.sleep(0.05)              # the rest of the write
        mark("write finished " + name)
        return True, "installed"

    db = MagicMock()
    db.get_installed.return_value = None
    args = argparse.Namespace(packages=["c"], archive=None, archive_trust="strict",
                              quiet=False, verbose=False, allow_downgrade=False,
                              assume_yes=True)
    with patch("pkm.cli.PackageInstaller") as Installer, \\
         patch("pkm.cli.RepoManager") as Repo, \\
         patch("pkm.pretxn.run_pre_transaction_hook"), \\
         patch("pkm.cli.refuse_unrunnable_package_hook", return_value=None), \\
         patch("pkm.cli.helper_is_present", return_value=False), \\
         patch("pkm.cli.refresh_available_updates_after_transaction"), \\
         patch("pkm.cli._print_transaction_next_steps"), \\
         patch("pkm.cli._continue_into_payload_if_helper"):
        repo = Repo.return_value
        repo.get_package.side_effect = entry
        repo.resolve_dependencies.return_value = (True, ["a", "b", "c"])
        repo.download_package.side_effect = download
        Installer.return_value._find_archive.return_value = None
        Installer.return_value.install.side_effect = install
        try:
            cli.cmd_install(db, args)
        except BaseException as exc:
            # As pkm's main answers a stopped transaction.
            if type(exc).__name__ != "Stopped":
                raise
            from pkm import stop
            sys.exit(stop.report(exc))
    sys.exit(0)
"""


def _run(term_at):
    with tempfile.TemporaryDirectory(prefix="pkmterm-") as marks:
        script = os.path.join(marks, "child.py")
        Path(script).write_text(textwrap.dedent(CHILD), encoding="utf-8")
        started = time.monotonic()
        child = subprocess.run([sys.executable, "-I", script, TREE, marks, term_at],
                               capture_output=True, text=True, timeout=60)
        log = Path(marks, "log")
        lines = log.read_text().splitlines() if log.exists() else []
    return {"exit": child.returncode, "stdout": child.stdout, "stderr": child.stderr,
            "marks": lines, "seconds": time.monotonic() - started}


def _last_line(seen):
    last = seen["stdout"].rstrip("\n").rpartition("\n")[2]
    assert last.startswith(STOPPED_PREFIX), seen
    return json.loads(last[len(STOPPED_PREFIX):])


class ATermStopsAnInstallBetweenPackages(unittest.TestCase):

    def test_a_term_inside_a_write_is_held_until_the_package_is_whole(self):
        seen = _run("write")
        self.assertEqual(seen["exit"], 75, seen)
        self.assertIn("write finished b", seen["marks"], seen)
        self.assertNotIn("write begun c", seen["marks"], seen)
        self.assertNotIn("downloaded c", seen["marks"], seen)
        self.assertIn("Stopped. b was being written when the stop came, and was "
                      "finished. Installed: a, b. Not installed: c.", seen["stdout"])
        self.assertEqual(_last_line(seen), {"verb": "installed", "done": ["a", "b"],
                                            "also": {}, "not_done": ["c"],
                                            "finished": "b"})

    def test_a_term_inside_a_download_stops_the_install_at_once(self):
        seen = _run("download")
        self.assertEqual(seen["exit"], 75, seen)
        self.assertLess(seen["seconds"], 30, seen)
        self.assertNotIn("downloaded b", seen["marks"], seen)
        self.assertNotIn("write begun b", seen["marks"], seen)
        self.assertIn("Stopped. Installed: a. Not installed: b, c.", seen["stdout"])
        self.assertIsNone(_last_line(seen)["finished"], seen)

    def test_the_control_installs_every_package_and_says_nothing_stopped(self):
        seen = _run("none")
        self.assertEqual(seen["exit"], 0, seen)
        self.assertEqual([m for m in seen["marks"] if m.startswith("write finished")],
                         ["write finished a", "write finished b", "write finished c"], seen)
        self.assertNotIn(STOPPED_PREFIX, seen["stdout"])


class AHeldTermCrossesPkmsOwnReexec(unittest.TestCase):

    def test_the_new_pkm_stops_at_its_first_point(self):
        from pkm import stop
        env = {}
        before = signal.getsignal(signal.SIGTERM)
        for name in stop.packages(["pkm", "d"], verb="upgraded"):
            stop.begin_write(name)            # pkm's own upgrade, a TERM inside it
            os.kill(os.getpid(), signal.SIGTERM)
            time.sleep(0.02)
            stop.done(name)
            stop.hand_on(env)                 # then pkm executes its new self
            break
        self.assertIs(signal.getsignal(signal.SIGTERM), before)
        self.assertEqual(env, {"PKM_STOP_HELD": "1"})
        os.environ.update(env)                # as the re-executed pkm finds it
        try:
            with self.assertRaises(stop.Stopped):
                for _ in stop.packages(["d"], verb="upgraded"):
                    self.fail("the new pkm began a package after a held TERM")
        finally:
            os.environ.pop("PKM_STOP_HELD", None)
