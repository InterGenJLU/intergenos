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
     stopped, which shows the absences above are measurements;
  4. while the packages are being resolved, before the loop begins: the TERM
     is held, and the install stops at its first point with nothing begun.

The child runs the command as pkm's main runs one that changes the system
(stop.command(), where the tree has it). A TERM held during pkm's own upgrade
is carried into the pkm it executes, which stops at its first point. An index
refresh is stopped by a TERM in its download at once, its cached index
unchanged and nothing of the download left, and one in the replacement of
the cached index is held until the new index is whole; its control refreshes.
"""

import gzip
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
    import argparse, contextlib, io, os, signal, sys, time
    from unittest.mock import MagicMock, patch
    sys.path.insert(0, sys.argv[1])
    import pkm.cli as cli
    from pkm import stop
    marks, term_at = sys.argv[2], sys.argv[3]

    def resolve(*args, **kwargs):
        if term_at == "resolve":
            os.kill(os.getpid(), signal.SIGTERM)
            time.sleep(0.05)              # the rest of the resolution
        mark("resolved")
        return True, ["a", "b", "c"]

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
        repo.resolve_dependencies.side_effect = resolve
        repo.download_package.side_effect = download
        Installer.return_value._find_archive.return_value = None
        Installer.return_value.install.side_effect = install
        try:
            with getattr(stop, "command", contextlib.nullcontext)():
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

    def test_a_term_before_the_loop_is_held_and_stops_it_before_its_first_package(self):
        seen = _run("resolve")
        self.assertEqual(seen["exit"], 75, seen)
        self.assertIn("resolved", seen["marks"], seen)
        self.assertFalse([m for m in seen["marks"] if m.startswith(("downloaded", "write"))], seen)
        self.assertIn("Stopped. Nothing was installed. Not installed: a, b, c.", seen["stdout"])
        self.assertEqual(_last_line(seen), {"verb": "installed", "done": [], "also": {},
                                            "not_done": ["a", "b", "c"], "finished": None})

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


CHILD_SYNC = """\
    import contextlib, gzip, json, os, signal, sys, time
    from datetime import datetime, timezone
    from pathlib import Path
    from unittest.mock import patch
    sys.path.insert(0, sys.argv[1])
    from pkm import repo, stop
    work, term_at = Path(sys.argv[2]), sys.argv[3]
    manager = repo.RepoManager.__new__(repo.RepoManager)
    manager.root = work / "target"
    manager.repos = {"main": {"url": "https://mirror.example/current", "enabled": True}}
    manager.indexes = {}
    cache = manager.db_cache()
    cache.mkdir(parents=True)
    generated = datetime.now(timezone.utc).isoformat()

    def body(count):
        return gzip.compress(json.dumps({
            "version": 1, "arch": "x86_64", "generated": generated, "package_count": count,
            "packages": {"p%d" % i: {"version": "1"} for i in range(count)}}).encode(), mtime=0)

    (cache / "main.db").write_bytes(body(1))
    (cache / "main.db.sig").write_bytes(b"previous signature")
    keyring = work / "keyring"
    keyring.write_bytes(b"keyring")
    save = repo._save_last_seen_state

    def download(url, destination):
        if term_at == "download" and not url.endswith(".sig"):
            os.kill(os.getpid(), signal.SIGTERM)
            for _ in range(200):          # the body still arriving
                time.sleep(0.01)
        Path(destination).write_bytes(b"new signature" if url.endswith(".sig") else body(2))

    def saving(name, generated_at, root):
        if term_at == "replacement":      # the first step of the cached index's replacement
            os.kill(os.getpid(), signal.SIGTERM)
            time.sleep(0.05)
        return save(name, generated_at, root)

    with patch.object(repo, "GPG_KEYRING", keyring), \
         patch.object(manager, "_download", side_effect=download), \
         patch.object(manager, "_verify_signature", return_value="FIXTURE-PIN"), \
         patch.object(repo, "_save_last_seen_state", side_effect=saving):
        try:
            with getattr(stop, "command", contextlib.nullcontext)():
                results = manager.sync()
        except BaseException as exc:
            if type(exc).__name__ != "Stopped":
                raise
            sys.exit(stop.report(exc))
    print("results " + json.dumps(results))
    sys.exit(0)
"""


def _run_sync(term_at):
    with tempfile.TemporaryDirectory(prefix="pkmsync-") as work:
        script = os.path.join(work, "child.py")
        Path(script).write_text(textwrap.dedent(CHILD_SYNC), encoding="utf-8")
        started = time.monotonic()
        child = subprocess.run([sys.executable, "-I", script, TREE, work, term_at],
                               capture_output=True, text=True, timeout=60)
        cache = min(Path(work, "target").rglob("main.db"), key=lambda p: len(p.parts)).parent
        index = gzip.decompress(Path(cache, "main.db").read_bytes())
        return {"exit": child.returncode, "stdout": child.stdout, "stderr": child.stderr,
                "seconds": time.monotonic() - started,
                "cached_count": json.loads(index)["package_count"],
                "cached_signature": Path(cache, "main.db.sig").read_bytes(),
                "left_in_the_cache": sorted(p.name for p in cache.iterdir()
                                            if p.name not in ("main.db", "main.db.sig"))}


class ATermStopsAnIndexRefresh(unittest.TestCase):

    def test_a_term_inside_the_index_download_stops_it_at_once_with_the_index_unchanged(self):
        seen = _run_sync("download")
        self.assertEqual(seen["exit"], 75, seen)
        self.assertLess(seen["seconds"], 30, seen)
        self.assertEqual((seen["cached_count"], seen["cached_signature"]),
                         (1, b"previous signature"), seen)
        self.assertEqual(seen["left_in_the_cache"], [], seen)
        self.assertIn("Stopped. Nothing was refreshed. Not refreshed: main.", seen["stdout"])
        self.assertEqual(_last_line(seen), {"verb": "refreshed", "done": [], "also": {},
                                            "not_done": ["main"], "finished": None})

    def test_a_term_inside_the_index_replacement_is_held_until_it_is_whole(self):
        seen = _run_sync("replacement")
        self.assertEqual(seen["exit"], 75, seen)
        self.assertEqual((seen["cached_count"], seen["cached_signature"]),
                         (2, b"new signature"), seen)
        self.assertEqual(seen["left_in_the_cache"], [], seen)
        self.assertIn("Stopped. main was being written when the stop came, and was "
                      "finished. Refreshed: main.", seen["stdout"])
        self.assertEqual(_last_line(seen), {"verb": "refreshed", "done": ["main"], "also": {},
                                            "not_done": [], "finished": "main"})

    def test_the_control_refreshes_the_index_and_says_nothing_stopped(self):
        seen = _run_sync("none")
        self.assertEqual(seen["exit"], 0, seen)
        self.assertEqual((seen["cached_count"], seen["cached_signature"]),
                         (2, b"new signature"), seen)
        self.assertNotIn(STOPPED_PREFIX, seen["stdout"])
