#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A link's target is walked as the kernel walks it, never by its text.

Under an install root other than / (pkm --root ROOT), pkm proves a path stays
inside the root before it acts through it (rootpaths.inside). A link on the
way is followed one component at a time. Its target used to be straightened by
its text first (the link's directory joined with the target, then '..' taken
away by text), so in a target such as s/../t the component s was never read:
the text says t, beside the link, inside the root. The kernel does not read a
target that way. It follows s first, to wherever s leads, and climbs from
there. A link at s that leads out of the root therefore took pkm out with it,
as root, while the proof said the path stayed inside: a removal deleted a file
outside the root, the sweep emptied a directory outside it, the lock emptied a
file outside it, and the database was made outside it, each with exit 0.

The proof now walks a target in the kernel's order: a relative target from the
link's own directory, an absolute one from the resolved root where its first
components are the root's own. Each case below sets a link at ROOT/X to
s/../t (relative) or to ROOT/<X's directory>/s/../t (absolute), and a link at
ROOT/<X's directory>/s to a directory outside the root: by its text the target
stays inside, and the kernel leaves. Every case is refused before any change,
and what stands outside the root is read before and after. A link that stays
inside the root, and a climb that stays inside it, are proven as before.
"""

from __future__ import annotations

import hashlib
import io
import os
import shutil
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


def _climbing_link(root, outside, rel, absolute, last=None):
    """ROOT/REL a link whose target climbs after a link: s/../t (or, ABSOLUTE,
    the same target spelled from the root down), with LAST after t when the
    link names a file; and ROOT/<REL's directory>/s a link to OUTSIDE/deep.
    By its text the target is ROOT/<REL's directory>/t; the kernel reaches
    OUTSIDE/t."""
    link = root / rel
    link.parent.mkdir(parents=True, exist_ok=True)
    (outside / "deep").mkdir(parents=True, exist_ok=True)
    (outside / "t").mkdir(exist_ok=True)
    os.symlink(outside / "deep", link.parent / "s")
    target = "s/../t" if last is None else f"s/../t/{last}"
    if absolute:
        target = f"{link.parent}/{target}"
    os.symlink(target, link)
    return link


class TheProofWalksATargetInTheKernelsOrder(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pkm-kernel-order-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = self.tmp / "root"
        (self.root / "var" / "cache").mkdir(parents=True)
        self.outside = self.tmp / "outside"

    def _refused_where_the_kernel_leaves(self, absolute):
        _climbing_link(self.root, self.outside, "var/cache/pkm", absolute)
        path = rootpaths.staging_dir(self.root)
        # The kernel's own answer, read first: the path leads out of the root.
        self.assertEqual(Path(os.path.realpath(path)), Path(os.path.realpath(self.outside)) / "t" / "staging")
        with self.assertRaises(rootpaths.LeavesTheRoot) as refused:
            rootpaths.inside(self.root, path)
        said = str(refused.exception)
        self.assertIn(str(self.root / "var" / "cache" / "s"), said)
        self.assertIn(str(self.outside / "deep"), said)
        self.assertIn("Nothing was changed", said)

    def test_a_relative_target_that_climbs_after_a_link_out_is_refused(self):
        self._refused_where_the_kernel_leaves(absolute=False)

    def test_an_absolute_target_that_climbs_after_a_link_out_is_refused(self):
        self._refused_where_the_kernel_leaves(absolute=True)

    def test_the_last_component_left_as_it_stands_is_walked_up_to_it(self):
        # A removal's proof (follow_the_last=False) walks every component
        # before the last: a climbing link on the way is read.
        _climbing_link(self.root, self.outside, "usr/share/big", absolute=False)
        path = self.root / "usr" / "share" / "big" / "payload"
        with self.assertRaises(rootpaths.LeavesTheRoot):
            rootpaths.inside(self.root, path, follow_the_last=False)

    def test_a_target_led_by_two_slashes_is_read_as_absolute(self):
        self.outside.mkdir()
        os.symlink("/" + str(self.outside), self.root / "var" / "cache" / "pkm")
        with self.assertRaises(rootpaths.LeavesTheRoot):
            rootpaths.inside(self.root, rootpaths.staging_dir(self.root))

    def test_a_climb_after_a_link_that_stays_inside_the_root_is_proven(self):
        (self.root / "srv" / "a" / "b").mkdir(parents=True)
        (self.root / "srv" / "a" / "t").mkdir()
        os.symlink("../srv/a/b", self.root / "var" / "s")
        os.symlink("../s/../t", self.root / "var" / "cache" / "pkm")
        path = rootpaths.staging_dir(self.root)
        # The kernel's answer and the proof's agree: s leads to srv/a/b, the
        # climb from there is srv/a, and t there is inside the root.
        self.assertEqual(Path(os.path.realpath(path)),
                         Path(os.path.realpath(self.root)) / "srv" / "a" / "t" / "staging")
        self.assertEqual(rootpaths.inside(self.root, path), path)

    def test_an_absolute_target_inside_the_root_is_proven(self):
        (self.root / "elsewhere").mkdir()
        os.symlink(self.root / "elsewhere", self.root / "var" / "cache" / "pkm")
        path = rootpaths.staging_dir(self.root)
        self.assertEqual(rootpaths.inside(self.root, path), path)


class _Commands(unittest.TestCase):
    """pkm's own command line under --root on a scratch root, as uid 0 of a
    user namespace with no network, beside a place outside the root."""

    def setUp(self):
        refusal = _namespace_refusal()
        if refusal:
            self.skipTest(refusal)
        self.tmp = Path(tempfile.mkdtemp(prefix="pkm-kernel-order-cmd-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.archive = self.tmp / "big-1.0-1.igos.tar.gz"
        pkginfo = (b"pkgname = big\npkgver = 1.0\npkgrel = 1\n"
                   b"pkgdesc = a package for this proof\n")
        with tarfile.open(self.archive, "w:gz") as tf:
            for rel, data in ((".PKGINFO", pkginfo), ("usr/share/big/payload", b"payload\n")):
                info = tarfile.TarInfo(rel)
                info.size = len(data)
                info.mode = 0o644
                tf.addfile(info, io.BytesIO(data))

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

    def _install(self, root):
        return self._pkm(root, "install", "big", "--archive", str(self.archive),
                         "--archive-trust", "loose", "--yes")

    def _refused(self, done, outside, before, link):
        self.assertEqual(_snapshot(outside), before,
                         f"pkm acted outside the root:\n{done.stdout}")
        self.assertEqual(done.returncode, 1, done.stdout)
        # pkm wraps its messages to the terminal's width (80 where there is
        # none), so the words are read with the wrap taken out.
        said = " ".join(done.stdout.split())
        self.assertIn("Nothing was changed", said)
        self.assertIn("leads out of", said)
        self.assertIn(f"{link.parent / 's'} is a link that leads out of it", said)


class ARemovalThroughAClimbingLinkIsRefused(_Commands):

    def _case(self, absolute):
        root, outside = self._fresh("remove-absolute" if absolute else "remove-relative")
        installed = self._install(root)
        self.assertEqual(installed.returncode, 0, installed.stdout)
        (root / "usr/share/big/payload").unlink()
        (root / "usr/share/big").rmdir()
        link = _climbing_link(root, outside, "usr/share/big", absolute)
        (outside / "t" / "payload").write_bytes(PRECIOUS)
        before = _snapshot(outside)
        done = self._pkm(root, "remove", "big", "--yes")
        self._refused(done, outside, before, link)

    def test_a_relative_target(self):
        self._case(absolute=False)

    def test_an_absolute_target(self):
        self._case(absolute=True)


class TheStateThroughAClimbingLinkIsRefused(_Commands):
    """A path of pkm's own state is such a link before the first command."""

    def _case(self, label, rel, absolute, last=None, victims=()):
        root, outside = self._fresh(f"{label}-{'absolute' if absolute else 'relative'}")
        link = _climbing_link(root, outside, rel, absolute, last)
        for name in victims:
            victim = outside / "t" / name
            victim.parent.mkdir(parents=True, exist_ok=True)
            victim.write_bytes(PRECIOUS)
        before = _snapshot(outside)
        done = self._install(root)
        self._refused(done, outside, before, link)

    def test_the_staging_sweep_relative(self):
        self._case("sweep", "var/cache/pkm", False, victims=("staging/precious",))

    def test_the_staging_sweep_absolute(self):
        self._case("sweep", "var/cache/pkm", True, victims=("staging/precious",))

    def test_the_lock_relative(self):
        self._case("lock", "var/lock/pkm.lock", False, last="pkm.lock", victims=("pkm.lock",))

    def test_the_lock_absolute(self):
        self._case("lock", "var/lock/pkm.lock", True, last="pkm.lock", victims=("pkm.lock",))

    def test_the_database_directory_relative(self):
        self._case("database", "var/lib/igos", False)

    def test_the_database_directory_absolute(self):
        self._case("database", "var/lib/igos", True)


class APlainRootActsAsBefore(_Commands):

    def test_install_and_remove(self):
        root, outside = self._fresh("plain")
        installed = self._install(root)
        self.assertEqual(installed.returncode, 0, installed.stdout)
        self.assertTrue((root / "usr/share/big/payload").is_file())
        removed = self._pkm(root, "remove", "big", "--yes")
        self.assertEqual(removed.returncode, 0, removed.stdout)
        self.assertFalse((root / "usr/share/big/payload").exists())
        self.assertEqual(_snapshot(outside), {})


if __name__ == "__main__":
    unittest.main()
