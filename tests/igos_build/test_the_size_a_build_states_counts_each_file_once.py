# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The size a build states for a package counts each of its files once.

A build states the size of a package in its .PKGINFO (the index's installed
size, which pkm shows in a plan) and in its manifest (UNCOMPRESSED SIZE). Each
summed the size of every path: a file with hard links once a link, and in the
staged and the direct-install manifests a symbolic link to a file once more,
followed to its target. Now each states what the package's regular files
hold, each inode once, by (st_dev, st_ino), and no symbolic link is followed.
"""
from __future__ import annotations

import importlib
import os
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from pkm.database import PackageDB  # noqa: E402

from .factories import make_package, make_tracker_stub  # noqa: E402

_tracker_mod = importlib.import_module("igos-build.tracker")
PackageTracker = _tracker_mod.PackageTracker

ONE = 64 * 1024   # one file of this size
LINKS = 3         # and its hard links


class _Logger:
    def __init__(self):
        self.errors, self.infos = [], []

    def error(self, msg):
        self.errors.append(msg)

    def info(self, msg):
        self.infos.append(msg)

    def warning(self, msg):
        self.infos.append(msg)


def _one_file_and_its_links(top: Path) -> list[Path]:
    """ONE bytes in top/one, LINKS hard links to it and a symbolic link to
    it: every path, the file first."""
    top.mkdir(parents=True, exist_ok=True)
    one = top / "one"
    one.write_bytes(bytes(ONE))
    paths = [one]
    for i in range(LINKS):
        os.link(one, top / f"link{i:02d}")
        paths.append(top / f"link{i:02d}")
    (top / "alias").symlink_to("one")
    paths.append(top / "alias")
    return paths


def _stated(manifest: str) -> str:
    lines = [line for line in manifest.splitlines() if line.startswith("UNCOMPRESSED SIZE:")]
    assert len(lines) == 1, manifest[:400]
    return lines[0]


class TheSizeABuildStatesCountsEachFileOnce(unittest.TestCase):

    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="size-by-inode-")
        self.tmp = Path(self._td.name)
        recipe = self.tmp / "packages" / "core" / "demo"
        recipe.mkdir(parents=True)
        (recipe / "package.yml").write_text("name: demo\n")
        self.pkg = make_package(name="demo", version="1.0", template_path=recipe / "package.yml")
        # the build's own record of the package goes to a database of this
        # case's own, never the machine's
        self._db = _tracker_mod.PackageDB
        root = self.tmp / "root"
        root.mkdir()
        _tracker_mod.PackageDB = lambda: PackageDB(self.tmp / "build.db", root=str(root))
        self._trace = importlib.import_module("igos-build._trace")
        self._traced_run = self._trace.traced_run
        self._trace.traced_run = lambda cmd, **kw: subprocess.run(cmd, capture_output=True, text=True)

    def tearDown(self):
        _tracker_mod.PackageDB = self._db
        self._trace.traced_run = self._traced_run
        self._td.cleanup()

    def test_a_staged_package_states_its_files_once(self):
        staging = self.tmp / "staging"
        _one_file_and_its_links(staging / "usr/share/demo")
        stub = make_tracker_stub(logger=_Logger(), pkg_db=self.tmp / "pkg_db")
        stub.pkg_db.mkdir()
        self.assertTrue(PackageTracker.pkg_manifest(stub, self.pkg, staging), stub.logger.errors)
        header = (staging / ".PKGINFO").read_text().splitlines()
        self.assertIn(f"size={ONE}", header)
        self.assertTrue(_stated((stub.pkg_db / "demo-1.0").read_text()).endswith(f"({ONE} bytes)"))

    def test_a_direct_install_states_its_files_once(self):
        root = self.tmp / "live"
        root.mkdir()
        stub = make_tracker_stub(logger=_Logger(), pkg_db=self.tmp / "pkg_db")
        stub.pkg_db.mkdir()
        before = stub.fs_snapshot(dirs=[str(root)], prune=set())
        started = time.time()
        time.sleep(0.01)
        _one_file_and_its_links(root / "usr/share/demo")
        after = stub.fs_snapshot(dirs=[str(root)], prune=set())
        self.assertTrue(PackageTracker.pkg_manifest_from_diff(
            stub, self.pkg, before, after, build_start_time=started), stub.logger.errors)
        self.assertTrue(_stated((stub.pkg_db / "demo-1.0").read_text()).endswith(f"({ONE} bytes)"))

    def test_a_direct_install_archive_states_its_files_once(self):
        paths = _one_file_and_its_links(self.tmp / "payload")
        stub = make_tracker_stub(logger=_Logger(), pkg_archives=self.tmp / "archives")
        stub.pkg_archives.mkdir()
        stated = []
        stub._build_pkginfo = lambda pkg, size, count: (
            stated.append(size) or f"pkgname = {pkg.name}\npkgver = {pkg.version}\n")
        stub._enforce_mirror_archive_verify_paths = lambda pkg, path: True
        self.assertTrue(stub.pkg_archive_from_files(self.pkg, [str(p) for p in paths]),
                        stub.logger.errors)
        self.assertEqual(stated, [ONE])
        archives = list(stub.pkg_archives.iterdir())
        self.assertEqual(len(archives), 1, archives)
        with tarfile.open(archives[0], "r:gz") as tf:
            links = [m for m in tf.getmembers() if m.islnk()]
        self.assertEqual(len(links), LINKS, "the archive did not carry the hard links as links")
