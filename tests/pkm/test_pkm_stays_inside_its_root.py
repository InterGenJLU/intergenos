#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""pkm stays inside the root it was given.

Under an install root other than / (pkm --root ROOT), the paths pkm makes,
writes or removes are built under ROOT. A link placed in ROOT's tree by whoever
wrote that tree could lead such a path out of the root, and pkm, run as root,
would then act outside it with root's authority. Before pkm acts on such a
path it proves the path stays inside the root, the proof the deploy gives its
own paths (resolved, then read against the resolved root), one component at a
time from the resolved root, so no link is followed out; where a link leads
out, pkm refuses before any change and says which path leaves the root, that
nothing was changed, and what to do. A link that stays inside the root, and a
plain root, act as before; the running system's root (no --root) is not
walked.

THE SWEEP. Before every command that changes the system, pkm empties what a
stopped pkm left unpacked in the root's staging directory
(empty_the_staging_place). A link at var/cache/pkm, or above it, made that
sweep delete the contents of a directory named staging outside the root.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pkm import installer as installer_module  # noqa: E402
from pkm import rootpaths  # noqa: E402


class _Root(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pkm-root-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = self.tmp / "root"
        (self.root / "var" / "cache").mkdir(parents=True)
        self.outside = self.tmp / "outside"

    @staticmethod
    def _left_in(pkm_dir):
        """A staging directory under PKM_DIR, this account's own (0700),
        holding one file a stopped pkm could have left there."""
        staging = Path(pkm_dir) / "staging"
        os.makedirs(staging, mode=0o700)
        os.chmod(staging, 0o700)
        (staging / "precious").write_bytes(b"x" * 24)
        return staging / "precious"

    @staticmethod
    def _taken_by(path):
        """What the sweep's removal of PATH returns, read before the sweep:
        the blocks the file takes (its inode once), the measure the sweep
        counts in, never the file's apparent size."""
        return os.lstat(path).st_blocks * 512

    def _swept(self):
        try:
            return installer_module.empty_the_staging_place(self.root), None
        except Exception as error:  # noqa: BLE001 - the refusal is read below
            return None, error


class TheSweepStaysInsideTheRoot(_Root):

    def test_a_link_at_the_cache_that_leads_out_refuses_and_removes_nothing(self):
        precious = self._left_in(self.outside / "pkm")
        os.symlink(self.outside / "pkm", self.root / "var" / "cache" / "pkm")
        done, refused = self._swept()
        self.assertTrue(precious.is_file(), "the sweep removed a file outside the root")
        self.assertIsNone(done)
        self.assertEqual(type(refused).__name__, "LeavesTheRoot", repr(refused))
        said = str(refused)
        self.assertIn(str(self.root / "var" / "cache" / "pkm"), said)
        self.assertIn(str(self.outside / "pkm"), said)
        self.assertIn("Nothing was changed", said)

    def test_a_link_above_the_cache_that_leads_out_refuses_and_removes_nothing(self):
        precious = self._left_in(self.outside / "cache" / "pkm")
        shutil.rmtree(self.root / "var" / "cache")
        os.symlink(self.outside / "cache", self.root / "var" / "cache")
        done, refused = self._swept()
        self.assertTrue(precious.is_file(), "the sweep removed a file outside the root")
        self.assertEqual(type(refused).__name__, "LeavesTheRoot", repr(refused))
        self.assertIn(str(self.root / "var" / "cache"), str(refused))

    def test_a_link_that_stays_inside_the_root_is_swept_as_before(self):
        precious = self._left_in(self.root / "elsewhere" / "pkm")
        os.symlink(self.root / "elsewhere" / "pkm", self.root / "var" / "cache" / "pkm")
        taken = self._taken_by(precious)
        done, refused = self._swept()
        self.assertIsNone(refused)
        self.assertEqual(done, (1, taken))
        self.assertFalse(precious.exists())

    def test_a_plain_root_is_swept_as_before(self):
        precious = self._left_in(self.root / "var" / "cache" / "pkm")
        taken = self._taken_by(precious)
        done, refused = self._swept()
        self.assertIsNone(refused)
        self.assertEqual(done, (1, taken))
        self.assertFalse(precious.exists())


class TheProofItself(_Root):

    def test_the_running_systems_root_is_not_walked(self):
        self.assertEqual(rootpaths.inside("/", "/var/cache/pkm/staging"),
                         Path("/var/cache/pkm/staging"))

    def test_a_path_with_no_link_is_returned_as_given(self):
        path = rootpaths.staging_dir(self.root)
        self.assertEqual(rootpaths.inside(self.root, path), path)

    def test_a_link_that_leaves_and_comes_back_is_refused(self):
        (self.root / "var" / "cache" / "real").mkdir()
        self.outside.mkdir()
        os.symlink(self.root / "var" / "cache" / "real", self.outside / "back")
        os.symlink(self.outside / "back", self.root / "var" / "cache" / "pkm")
        with self.assertRaises(rootpaths.LeavesTheRoot):
            rootpaths.inside(self.root, rootpaths.staging_dir(self.root))


if __name__ == "__main__":
    unittest.main()
