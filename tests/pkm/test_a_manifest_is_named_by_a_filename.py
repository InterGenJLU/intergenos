#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A manifest pkm keeps by a package's name and version is named by a filename.

pkm keeps a package's text manifest at var/lib/igos/packages/NAME-VERSION and a
download helper's footprint manifest at var/lib/igos/helpers/NAME.manifest,
each joined from the name and the version a record holds: the database's
installed row at a removal, the archive's sealed header (.PKGINFO) at an
install. A name or a version that holds a slash joins to a path elsewhere,
with no link on the way, so no walk of links refuses it: under an install
root other than /, as root, a removal unlinked a file outside the root through
a recorded version (x/../../../../../../outside/payload, with a plain
directory big-x in the manifest directory) or a recorded name, and an install
of an archive whose header carried such a version, with its verification
switched off, wrote the text manifest over a file outside the root.

Each such path is now proven a filename in its directory first
(rootpaths.manifest_file, the rule the database's manifest repair makes: its
parent must be the directory). The removal refuses before anything changes,
naming the record, under every root; the install refuses at its read of the
archive's header, before anything changes, so no row of it is written; the
manifest writer and every place the remover names a manifest use the same
guard.
"""

from __future__ import annotations

import hashlib
import io
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pkm import rootpaths  # noqa: E402

PRECIOUS = b"a file outside the root, never pkm's\n"
UNSHARE = "/usr/bin/unshare"
ROW = "usr/share/big/payload"
# Six levels up from ROOT/var/lib/igos/packages/big-x (or ROOT/var/lib/igos/
# helpers/big) is the directory that holds ROOT and, beside it, outside.
CLIMB = "/.." * 6
BIG_X = ["var/", "var/lib/", "var/lib/igos/", "var/lib/igos/packages/",
         "var/lib/igos/packages/big-x/"]

# pkm's own command line, from this tree, as a process of its own.
PKM = ("import sys; sys.path.insert(0, {tree!r}); sys.path.insert(1, {build!r}); "
       "sys.argv[0] = 'pkm'; from pkm.cli import main; main()").format(
           tree=str(REPO_ROOT), build=str(REPO_ROOT / "igos-build"))

_NO_NAMESPACE = []


def _namespace_refusal():
    """Why this host cannot run pkm as the root of a user namespace with no
    network, or None. A mutating command needs uid 0; the namespace gives it
    one that reaches nothing but this account's own files."""
    if not _NO_NAMESPACE:
        if not os.access(UNSHARE, os.X_OK):
            _NO_NAMESPACE.append(f"{UNSHARE} is not on this host")
        else:
            done = subprocess.run([UNSHARE, "-r", "-n", "/usr/bin/true"],
                                  capture_output=True, text=True,
                                  stdin=subprocess.DEVNULL)
            _NO_NAMESPACE.append(
                None if done.returncode == 0 else
                f"unshare -r -n was refused: {(done.stdout + done.stderr).strip()}")
    return _NO_NAMESPACE[0]


def _snapshot(top):
    """Every entry under TOP: a directory, a link and where it leads, or a
    file's size and sha256."""
    found = {}
    for dirpath, dirs, files in os.walk(top):
        for name in dirs + files:
            path = os.path.join(dirpath, name)
            if os.path.islink(path):
                found[path] = "link " + os.readlink(path)
            elif os.path.isdir(path):
                found[path] = "dir"
            else:
                data = Path(path).read_bytes()
                found[path] = f"{len(data)} {hashlib.sha256(data).hexdigest()}"
    return found


class TheGuardItself(unittest.TestCase):

    DIRECTORY = Path("/r/var/lib/igos/packages")

    def test_a_filename_is_its_path(self):
        self.assertEqual(rootpaths.manifest_file(self.DIRECTORY, "big-1.0", "a record"),
                         self.DIRECTORY / "big-1.0")

    def test_what_is_not_a_filename_is_refused_naming_the_record(self):
        for identity in ("big-x" + CLIMB + "/t", "/t", "big-1.0/", ".", "..", "", "big\0x"):
            with self.subTest(identity=identity):
                with self.assertRaises(rootpaths.NotAFilename) as caught:
                    rootpaths.manifest_file(self.DIRECTORY, identity, "the record R")
                self.assertIsInstance(caught.exception, rootpaths.LeavesTheRoot)
                for word in ("the record R", "is not a filename", "Nothing was changed"):
                    self.assertIn(word, str(caught.exception))


class _Commands(unittest.TestCase):
    """pkm's own command line under --root on a scratch root, as uid 0 of a
    user namespace with no network, beside a place outside the root."""

    def setUp(self):
        refusal = _namespace_refusal()
        if refusal:
            self.skipTest(refusal)
        self.tmp = Path(tempfile.mkdtemp(prefix="pkm-manifest-name-"))
        self.addCleanup(shutil.rmtree, self.tmp)
        self.archive = self._archive("plain")

    def _archive(self, label, pkgver="1.0", dirs=()):
        # Each archive under the file name its header's name and release
        # agree with, in a directory of its own.
        (self.tmp / "archives" / label).mkdir(parents=True)
        path = self.tmp / "archives" / label / "big-1.0-1.igos.tar.gz"
        pkginfo = (f"pkgname = big\npkgver = {pkgver}\npkgrel = 1\n"
                   f"pkgdesc = a package for this proof\n").encode()
        with tarfile.open(path, "w:gz") as tf:
            for d in dirs:
                info = tarfile.TarInfo(d)
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                tf.addfile(info)
            for rel, data in ((".PKGINFO", pkginfo), (ROW, b"payload\n")):
                info = tarfile.TarInfo(rel)
                info.size = len(data)
                info.mode = 0o644
                tf.addfile(info, io.BytesIO(data))
        return path

    def _fresh(self, label):
        top = self.tmp / label
        root, outside = top / "root", top / "outside"
        (root / "usr" / "share").mkdir(parents=True)
        outside.mkdir()
        return root, outside

    def _pkm(self, root, *words):
        return subprocess.run(
            [UNSHARE, "-r", "-n", sys.executable, "-I", "-B", "-c", PKM,
             "--root", str(root), *words],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            stdin=subprocess.DEVNULL, cwd=str(self.tmp), timeout=300)

    def _install(self, root, archive=None):
        return self._pkm(root, "install", "big", "--archive", str(archive or self.archive),
                         "--archive-trust", "loose", "--yes")

    def _installed(self, root):
        db = root / "var" / "lib" / "igos" / "pkm.db"
        self.assertTrue(db.exists(), "no database in the root")
        c = sqlite3.connect(str(db))
        try:
            return c.execute("SELECT name, version FROM installed ORDER BY name").fetchall()
        finally:
            c.close()

    def _sql(self, root, statement, args):
        c = sqlite3.connect(str(root / "var" / "lib" / "igos" / "pkm.db"))
        try:
            n = c.execute(statement, args).rowcount
            c.commit()
        finally:
            c.close()
        self.assertGreater(n, 0, statement)

    def _ok(self, done):
        self.assertEqual(done.returncode, 0, done.stdout)

    def _refused(self, done, outside, before, words):
        self.assertEqual(_snapshot(outside), before,
                         f"pkm acted outside the root:\n{done.stdout}")
        self.assertNotEqual(done.returncode, 0, done.stdout)
        # pkm wraps its messages to the terminal's width (80 where there is
        # none), breaking a long name inside itself, so the words are read
        # with every space and line break taken out.
        said = "".join(done.stdout.split())
        for word in ("Nothing was changed", "is not a filename") + tuple(words):
            self.assertIn("".join(word.split()), said, done.stdout)


class ARemovalByARecordedVersionOrNameIsRefused(_Commands):

    def _version_climbs(self, label, no_files):
        root, outside = self._fresh(label)
        self._ok(self._install(root))
        (outside / "payload").write_bytes(PRECIOUS)
        (root / "var/lib/igos/packages/big-x").mkdir()
        if no_files:
            self._sql(root, "DELETE FROM files WHERE package_id = "
                            "(SELECT id FROM installed WHERE name = 'big')", ())
            (root / "var/lib/igos/packages/big-1.0").unlink()
        version = "x" + CLIMB + "/outside/payload"
        self._sql(root, "UPDATE installed SET version = ? WHERE name = 'big'", (version,))
        before = _snapshot(outside)
        done = self._pkm(root, "remove", "big", "--yes")
        self._refused(done, outside, before, ("big-" + version,))
        self.assertEqual(self._installed(root), [("big", version)])
        self.assertEqual((outside / "payload").read_bytes(), PRECIOUS)
        if not no_files:
            self.assertTrue((root / ROW).exists(), "the payload went")

    def test_the_text_manifest_named_by_a_recorded_version(self):
        """The reader's E3 (the remover's manifest unlink after the files)."""
        self._version_climbs("e3", no_files=False)

    def test_the_same_with_no_files_tracked(self):
        """E3n (the branch for a package with no files tracked)."""
        self._version_climbs("e3n", no_files=True)

    def test_the_helper_manifest_named_by_a_recorded_name(self):
        """E4: the name the database lists, as the person names it."""
        root, outside = self._fresh("e4")
        self._ok(self._install(root))
        (outside / "x.manifest").write_bytes(PRECIOUS)
        (root / "var/lib/igos/helpers/big").mkdir(parents=True)
        name = "big" + CLIMB + "/outside/x"
        self._sql(root, "UPDATE installed SET name = ? WHERE name = 'big'", (name,))
        before = _snapshot(outside)
        done = self._pkm(root, "remove", name, "--yes")
        self._refused(done, outside, before, (name,))
        self.assertEqual(self._installed(root), [(name, "1.0")])
        self.assertTrue((root / ROW).exists(), "the payload went")


class AnInstallByAnArchiveVersionIsRefused(_Commands):

    def test_the_text_manifest_named_by_the_archive_version(self):
        """E5: the header's version climbs out of the manifest directory."""
        root, outside = self._fresh("e5")
        (outside / "payload").write_bytes(PRECIOUS)
        archive = self._archive("e5", pkgver="x" + CLIMB + "/outside/payload", dirs=BIG_X)
        before = _snapshot(outside)
        done = self._install(root, archive)
        self._refused(done, outside, before, (".PKGINFO", "x" + CLIMB + "/outside/payload"))
        self.assertFalse((root / ROW).exists(), "the payload was deployed")
        db = root / "var" / "lib" / "igos" / "pkm.db"
        if db.exists():
            self.assertEqual(self._installed(root), [])


class AnOrdinaryNameAndVersionAsBefore(_Commands):

    def test_install_list_and_remove(self):
        root, outside = self._fresh("ordinary")
        before = _snapshot(outside)
        self._ok(self._install(root))
        self.assertTrue((root / "var/lib/igos/packages/big-1.0").is_file())
        listed = self._pkm(root, "list")
        self._ok(listed)
        self.assertIn("big", listed.stdout)
        self._ok(self._pkm(root, "remove", "big", "--yes"))
        self.assertFalse((root / ROW).exists())
        self.assertFalse((root / "var/lib/igos/packages/big-1.0").exists())
        self.assertEqual(self._installed(root), [])
        self.assertEqual(_snapshot(outside), before)

    def test_a_plain_directory_beside_the_manifests_changes_nothing(self):
        """The controls of E3 and E4: the directories their climbs pass
        through, with the version and the name as the install wrote them."""
        root, outside = self._fresh("plain-directories")
        self._ok(self._install(root))
        (outside / "payload").write_bytes(PRECIOUS)
        (outside / "x.manifest").write_bytes(PRECIOUS)
        (root / "var/lib/igos/packages/big-x").mkdir()
        (root / "var/lib/igos/helpers/big").mkdir(parents=True)
        before = _snapshot(outside)
        self._ok(self._pkm(root, "remove", "big", "--yes"))
        self.assertFalse((root / "var/lib/igos/packages/big-1.0").exists())
        self.assertEqual(_snapshot(outside), before)

    def test_the_archive_of_E5_with_its_version_1_0(self):
        root, outside = self._fresh("e5-control")
        (outside / "payload").write_bytes(PRECIOUS)
        before = _snapshot(outside)
        self._ok(self._install(root, self._archive("e5c", dirs=BIG_X)))
        self.assertTrue((root / "var/lib/igos/packages/big-1.0").is_file())
        self.assertEqual(self._installed(root), [("big", "1.0")])
        self.assertEqual(_snapshot(outside), before)


if __name__ == "__main__":
    unittest.main()
