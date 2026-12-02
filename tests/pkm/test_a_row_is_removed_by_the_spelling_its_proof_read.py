#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A database row is removed by the very spelling its proof read.

Under an install root other than / (pkm --root ROOT), the remover proves each
path of the package stays inside the root before anything changes
(rootpaths.inside). The proof read each database row with its slashes
stripped, ROOT / row.strip("/"); the file and directory loops then acted on
the row joined as written, ROOT / row. pathlib drops everything before an
absolute part, so a row of the root's own database spelled as an absolute
path was proven inside the root and removed outside it: as root, a file
outside the root was unlinked, or an empty directory outside it removed, with
exit 0.

The proof now refuses, naming the row, before anything changes, a database
row that is absolute or that its strip changes: pkm writes every row relative
to the root with no slash at either end (PackageDB.add_files), so such a row
is not one of its own. The file and directory loops act on the stripped
spelling the proof read. A row with a slash at its end only names the same
path; it is refused all the same, as a row pkm never writes. The text
manifest keeps its strip, which the proof and the act already share: its
directory entries end in a slash by its format.

Each case installs a one-file package into a scratch root with pkm's own
command line, rewrites one of the package's rows in the root's database (its
file's or its directory's), and runs pkm --root ROOT remove; what stands
outside the root is read before and after.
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

PRECIOUS = b"a file outside the root, never pkm's\n"
UNSHARE = "/usr/bin/unshare"
ROW = "usr/share/big/payload"
DIR = "usr/share/big"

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


class _Rows(unittest.TestCase):
    """pkm's own command line under --root on a scratch root, as uid 0 of a
    user namespace with no network, beside a place outside the root."""

    def setUp(self):
        refusal = _namespace_refusal()
        if refusal:
            self.skipTest(refusal)
        self.tmp = Path(tempfile.mkdtemp(prefix="pkm-row-spelling-"))
        self.addCleanup(shutil.rmtree, self.tmp)
        self.archive = self.tmp / "big-1.0-1.igos.tar.gz"
        pkginfo = (b"pkgname = big\npkgver = 1.0\npkgrel = 1\n"
                   b"pkgdesc = a package for this proof\n")
        with tarfile.open(self.archive, "w:gz") as tf:
            for rel, data in ((".PKGINFO", pkginfo), (ROW, b"payload\n")):
                info = tarfile.TarInfo(rel)
                info.size = len(data)
                info.mode = 0o644
                tf.addfile(info, io.BytesIO(data))

    def _pkm(self, root, *words):
        return subprocess.run(
            [UNSHARE, "-r", "-n", sys.executable, "-I", "-B", "-c", PKM,
             "--root", str(root), *words],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            stdin=subprocess.DEVNULL, cwd=str(self.tmp), timeout=300)

    def _installed(self, label):
        """A scratch root with big installed by pkm, and a place beside it."""
        top = self.tmp / label
        root, outside = top / "root", top / "outside"
        (root / "usr" / "share").mkdir(parents=True)
        outside.mkdir()
        done = self._pkm(root, "install", "big", "--archive", str(self.archive),
                         "--archive-trust", "loose", "--yes")
        self.assertEqual(done.returncode, 0, done.stdout)
        # The install records the payload's directories as rows of their own.
        rows = self._rows(root)
        self.assertIn(ROW, rows)
        self.assertIn(DIR, rows)
        return root, outside

    def _db(self, root):
        return root / "var" / "lib" / "igos" / "pkm.db"

    def _rows(self, root):
        c = sqlite3.connect(str(self._db(root)))
        try:
            return [p for (p,) in c.execute(
                "SELECT f.path FROM files f JOIN installed i ON i.id = f.package_id "
                "WHERE i.name = 'big' ORDER BY f.path")]
        finally:
            c.close()

    def _rewrite(self, root, row, spelled):
        """The package's row ROW rewritten to SPELLED; the rows it then has."""
        before = self._rows(root)
        c = sqlite3.connect(str(self._db(root)))
        try:
            n = c.execute("UPDATE files SET path = ? WHERE path = ?", (spelled, row)).rowcount
            c.commit()
        finally:
            c.close()
        self.assertEqual(n, 1, f"the row {row} was not rewritten to {spelled!r}")
        rows = self._rows(root)
        self.assertEqual(rows, sorted(spelled if p == row else p for p in before))
        return rows

    def _refused(self, root, outside, spelled, rows):
        """pkm --root ROOT remove big refused, naming the row as written and
        the package, with nothing changed inside the root or outside it."""
        before = _snapshot(outside)
        payload = (root / ROW).read_bytes()
        done = self._pkm(root, "remove", "big", "--yes")
        self.assertEqual(_snapshot(outside), before,
                         f"pkm acted outside the root:\n{done.stdout}")
        self.assertEqual(done.returncode, 1, done.stdout)
        # pkm wraps its messages to the terminal's width (80 where there is
        # none), breaking a path longer than that inside itself, so the words
        # are read with every space and line break taken out.
        said = "".join(done.stdout.split())
        for word in ("Nothing was changed", spelled, "of big", "starts or ends with a slash"):
            self.assertIn("".join(word.split()), said, done.stdout)
        self.assertEqual((root / ROW).read_bytes(), payload)
        self.assertEqual(self._rows(root), rows, "the database changed")
        return done


class ARowSpelledFromTheRealRootIsRefused(_Rows):

    def test_a_file_row_spelled_from_the_real_root(self):
        """The reader's E1: the payload's row names a file outside the root."""
        root, outside = self._installed("file")
        (outside / "payload").write_bytes(PRECIOUS)
        spelled = str(outside / "payload")
        rows = self._rewrite(root, ROW, spelled)
        self._refused(root, outside, spelled, rows)
        self.assertEqual((outside / "payload").read_bytes(), PRECIOUS)

    def test_a_directory_row_spelled_from_the_real_root(self):
        """Its directory twin: the payload directory's row names an empty
        directory outside the root, which the directory loop's rmdir reached."""
        root, outside = self._installed("directory")
        (outside / "empty").mkdir()
        spelled = str(outside / "empty")
        rows = self._rewrite(root, DIR, spelled)
        self._refused(root, outside, spelled, rows)
        self.assertTrue((outside / "empty").is_dir())
        self.assertTrue((root / DIR).is_dir())

    def test_a_row_led_by_two_slashes(self):
        """//x is the kernel's /x, and pathlib keeps // as an anchor of its own."""
        root, outside = self._installed("two-slashes")
        (outside / "payload").write_bytes(PRECIOUS)
        spelled = "/" + str(outside / "payload")
        rows = self._rewrite(root, ROW, spelled)
        self._refused(root, outside, spelled, rows)
        self.assertEqual((outside / "payload").read_bytes(), PRECIOUS)


class ARowItsStripChangesIsRefused(_Rows):

    def test_a_row_with_a_slash_at_its_end(self):
        """The same path inside the root, by a spelling pkm never writes."""
        root, outside = self._installed("trailing")
        spelled = ROW + "/"
        rows = self._rewrite(root, ROW, spelled)
        self._refused(root, outside, spelled, rows)


class TheRowAsTheInstallWroteItIsRemovedAsBefore(_Rows):

    def test_the_control(self):
        root, outside = self._installed("control")
        (outside / "payload").write_bytes(PRECIOUS)
        before = _snapshot(outside)
        done = self._pkm(root, "remove", "big", "--yes")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("Removed big 1.0-1", done.stdout)
        self.assertFalse(os.path.lexists(root / ROW))
        self.assertEqual(_snapshot(outside), before)
        self.assertEqual(self._rows(root), [])


if __name__ == "__main__":
    unittest.main()
