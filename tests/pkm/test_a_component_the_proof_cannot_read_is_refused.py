#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A component the proof cannot read is refused, never taken as not a link.

Under an install root other than / (pkm --root ROOT), pkm proves a path stays
inside the root before it acts through it (rootpaths.inside): a component at a
time, each link's target followed in the kernel's order. Each component was
read with os.path.islink, which answers False when it cannot read the
component at all. A link's target that descends far enough grows the walk's
path past PATH_MAX (4096 bytes); no component beyond that length can be read
by its whole path, so each was taken for one that is not a link and walked by
its text, a link out of the root among them. The kernel never meets that
limit: it follows pkm's own short path a link at a time, and followed the
link out. As root, a removal deleted a file outside the root with exit 0, an
install emptied a lock file outside it and made its cache outside it, while
the same shape short of PATH_MAX was refused.

The proof now reads each component with lstat. A component that is not there,
or lies under something that is not a directory, is not there yet, as before.
One that cannot be read for any other reason is refused before any change,
naming the path it could not read and the link whose target led there. A walk
past PATH_MAX is refused even where its links stay inside the root: what the
proof cannot read, it cannot prove.

Each case below builds ROOT/a/a/.../a/L, deep enough that the walk's path at L
passes PATH_MAX (or, for the controls, stays 64 bytes short of it), with L a
link to a place outside the root (or inside it), and a link two levels below
the root whose target is ../../a/.../a/L. What the kernel resolves is read
first, by a stat of pkm's own short path; what stands outside the root is
read before and after each command.
"""

from __future__ import annotations

import hashlib
import io
import os
import stat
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
PATH_MAX = os.pathconf("/", "PC_PATH_MAX")
# A long name for each root, so the chain's links stay well short of the
# longest text a link may hold while the walk at L passes PATH_MAX.
ROOT_NAME = "root-" + "r" * 40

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


def _remove_tree(top):
    """Remove TOP and everything under it, however deep it runs: each
    directory's own directories are first moved up into TOP under new names,
    so no path longer than two components is ever named and at most two
    directories are open at once. shutil.rmtree keeps a descriptor open for
    every level it stands in, and these trees run deeper than a process may
    hold descriptors."""
    top = os.fspath(top)
    if not os.path.lexists(top):
        return
    topfd = os.open(top, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        moved = 0
        names = os.listdir(topfd)
        while names:
            name = names.pop()
            if not stat.S_ISDIR(os.lstat(name, dir_fd=topfd).st_mode):
                os.unlink(name, dir_fd=topfd)
                continue
            os.chmod(name, 0o700, dir_fd=topfd)
            fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=topfd)
            try:
                for entry in os.listdir(fd):
                    if stat.S_ISDIR(os.lstat(entry, dir_fd=fd).st_mode):
                        moved += 1
                        up = f".removing-{moved}"
                        os.rename(entry, up, src_dir_fd=fd, dst_dir_fd=topfd)
                        names.append(up)
                    else:
                        os.unlink(entry, dir_fd=fd)
            finally:
                os.close(fd)
            os.rmdir(name, dir_fd=topfd)
    finally:
        os.close(topfd)
    os.rmdir(top)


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


def _deep_link(root, rel, last, past, tail=""):
    """ROOT/REL, a link two levels below ROOT, to ../../a/.../a/L plus TAIL;
    ROOT/a/.../a/L a link to LAST. The chain of a's is deep enough that the
    walk's path at L passes PATH_MAX (PAST) or stays 64 bytes short of it; the
    link's own text stays under PATH_MAX. The chain is made a level at a time
    by short names, as no path can name its deepest place whole. Returns the
    link and the length of the walk's path at L."""
    walked = len(os.fsencode(os.path.realpath(root))) + len("/L")
    most = (PATH_MAX - 1 - len("../../") - len("L") - len(tail)) // 2
    if past:
        n = min(most, -(-(PATH_MAX + 16 - walked) // 2))
    else:
        n = (PATH_MAX - 64 - walked) // 2
    walked += 2 * n
    if past and walked < PATH_MAX:
        raise AssertionError(f"the walk at L is {walked} bytes, not past PATH_MAX ({PATH_MAX})")
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for _ in range(n):
            os.mkdir("a", dir_fd=fd)
            below = os.open("a", os.O_RDONLY | os.O_DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = below
        os.symlink(os.fspath(last), "L", dir_fd=fd)
    finally:
        os.close(fd)
    link = Path(root) / rel
    link.parent.mkdir(parents=True, exist_ok=True)
    os.symlink("../../" + "a/" * n + "L" + tail, link)
    return link, walked


class TheProofRefusesWhatItCannotRead(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pkm-unreadable-"))
        self.addCleanup(_remove_tree, self.tmp)
        self.root = self.tmp / ROOT_NAME
        (self.root / "usr" / "share").mkdir(parents=True)
        (self.root / "var" / "cache").mkdir(parents=True)
        (self.root / "var" / "lock").mkdir(parents=True)
        self.outside = self.tmp / "outside"
        self.outside.mkdir()

    def _kernel_reaches(self, path, there):
        # The kernel's own answer, by a stat of pkm's short path.
        self.assertTrue(os.path.samestat(os.stat(path), os.stat(there)),
                        f"the kernel does not take {path} to {there}")

    def _refused_unread(self, refused, link):
        said = str(refused.exception)
        self.assertIn("could not be read (File name too long)", said)
        self.assertIn(f"where the link {link} leads", said)
        self.assertIn("Nothing was changed", said)

    def test_the_removals_proof_past_PATH_MAX_is_refused(self):
        (self.outside / "payload").write_bytes(PRECIOUS)
        link, walked = _deep_link(self.root, "usr/share/big", self.outside, past=True)
        path = link / "payload"
        self._kernel_reaches(path, self.outside / "payload")
        with self.assertRaises(rootpaths.LeavesTheRoot) as refused:
            rootpaths.inside(self.root, path, follow_the_last=False)
        self._refused_unread(refused, link)

    def test_a_state_directory_past_PATH_MAX_is_refused(self):
        link, walked = _deep_link(self.root, "var/cache/pkm", self.outside, past=True)
        self._kernel_reaches(link, self.outside)
        with self.assertRaises(rootpaths.LeavesTheRoot) as refused:
            rootpaths.its_state_stays_inside(self.root)
        self._refused_unread(refused, link)

    def test_the_lock_file_past_PATH_MAX_is_refused(self):
        (self.outside / "pkm.lock").write_bytes(PRECIOUS)
        link, walked = _deep_link(self.root, "var/lock/pkm.lock", self.outside,
                                  past=True, tail="/pkm.lock")
        self._kernel_reaches(link, self.outside / "pkm.lock")
        with self.assertRaises(rootpaths.LeavesTheRoot) as refused:
            rootpaths.inside(self.root, rootpaths.lock_path(self.root))
        self._refused_unread(refused, link)

    def test_the_same_shape_short_of_PATH_MAX_is_refused_as_before(self):
        (self.outside / "payload").write_bytes(PRECIOUS)
        link, walked = _deep_link(self.root, "usr/share/big", self.outside, past=False)
        self.assertLess(walked, PATH_MAX)
        path = link / "payload"
        self._kernel_reaches(path, self.outside / "payload")
        with self.assertRaises(rootpaths.LeavesTheRoot) as refused:
            rootpaths.inside(self.root, path, follow_the_last=False)
        said = str(refused.exception)
        self.assertIn(f"is a link that leads out of it, to {self.outside}", said)

    def test_a_walk_past_PATH_MAX_whose_links_stay_inside_is_refused(self):
        # The cost of the remedy, stated: the kernel stays inside here, but
        # the proof cannot read the way, so it cannot prove it.
        inside_dir = Path(os.path.realpath(self.root)) / "srv"
        inside_dir.mkdir()
        (inside_dir / "payload").write_bytes(b"inside the root\n")
        link, walked = _deep_link(self.root, "usr/share/big", inside_dir, past=True)
        path = link / "payload"
        self._kernel_reaches(path, inside_dir / "payload")
        with self.assertRaises(rootpaths.LeavesTheRoot) as refused:
            rootpaths.inside(self.root, path, follow_the_last=False)
        self._refused_unread(refused, link)

    def test_the_same_depth_short_of_PATH_MAX_whose_links_stay_inside_is_proven(self):
        inside_dir = Path(os.path.realpath(self.root)) / "srv"
        inside_dir.mkdir()
        (inside_dir / "payload").write_bytes(b"inside the root\n")
        link, walked = _deep_link(self.root, "usr/share/big", inside_dir, past=False)
        path = link / "payload"
        self._kernel_reaches(path, inside_dir / "payload")
        self.assertEqual(rootpaths.inside(self.root, path, follow_the_last=False), path)
        self.assertEqual(rootpaths.inside(self.root, path), path)

    def test_a_path_not_there_yet_or_under_a_file_is_proven_as_before(self):
        (self.root / "usr" / "share" / "file").write_bytes(b"a file\n")
        for path in (self.root / "usr" / "share" / "new" / "deeper" / "thing",
                     self.root / "usr" / "share" / "file" / "under" / "it"):
            self.assertEqual(rootpaths.inside(self.root, path), path)

    def test_a_component_this_process_may_not_read_is_refused(self):
        if os.geteuid() == 0:
            self.skipTest("uid 0 reads a directory whatever its mode")
        closed = self.root / "usr" / "share" / "closed"
        (closed / "inner").mkdir(parents=True)
        closed.chmod(0)
        self.addCleanup(closed.chmod, 0o700)
        path = closed / "inner" / "thing"
        with self.assertRaises(rootpaths.LeavesTheRoot) as refused:
            rootpaths.inside(self.root, path)
        said = str(refused.exception)
        self.assertIn(f"{closed / 'inner'} could not be read (Permission denied)", said)
        self.assertIn("Nothing was changed", said)


class _Commands(unittest.TestCase):
    """pkm's own command line under --root on a scratch root, as uid 0 of a
    user namespace with no network, beside a place outside the root."""

    def setUp(self):
        refusal = _namespace_refusal()
        if refusal:
            self.skipTest(refusal)
        self.tmp = Path(tempfile.mkdtemp(prefix="pkm-unreadable-cmd-"))
        self.addCleanup(_remove_tree, self.tmp)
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
        root, outside = top / ROOT_NAME, top / "outside"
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

    def _refused(self, done, outside, before, words):
        self.assertEqual(_snapshot(outside), before,
                         f"pkm acted outside the root:\n{done.stdout}")
        self.assertEqual(done.returncode, 1, done.stdout)
        # pkm wraps its messages to the terminal's width (80 where there is
        # none), breaking a path longer than that inside itself, so the words
        # are read with every space and line break taken out.
        said = "".join(done.stdout.split())
        for word in ("Nothing was changed",) + tuple(words):
            self.assertIn("".join(word.split()), said, done.stdout)


class ARemovalThroughTheChainIsRefused(_Commands):

    def _case(self, past):
        root, outside = self._fresh("remove-past" if past else "remove-short")
        installed = self._install(root)
        self.assertEqual(installed.returncode, 0, installed.stdout)
        (root / "usr/share/big/payload").unlink()
        (root / "usr/share/big").rmdir()
        (outside / "payload").write_bytes(PRECIOUS)
        link, walked = _deep_link(root, "usr/share/big", outside, past=past)
        self.assertTrue(os.path.samestat(os.stat(link / "payload"), os.stat(outside / "payload")))
        before = _snapshot(outside)
        done = self._pkm(root, "remove", "big", "--yes")
        words = ((f"where the link {link} leads, could not be read",) if past
                 else ("is a link that leads out of it",))
        self._refused(done, outside, before, words)

    def test_past_PATH_MAX(self):
        self._case(past=True)

    def test_short_of_PATH_MAX_as_before(self):
        self._case(past=False)


class AnInstallThroughTheChainIsRefused(_Commands):

    def test_the_cache_directory(self):
        root, outside = self._fresh("cache-past")
        (outside / "staging").mkdir()
        (outside / "staging" / "precious").write_bytes(PRECIOUS)
        link, walked = _deep_link(root, "var/cache/pkm", outside, past=True)
        self.assertTrue(os.path.samestat(os.stat(link), os.stat(outside)))
        before = _snapshot(outside)
        done = self._install(root)
        self._refused(done, outside, before, (f"where the link {link} leads, could not be read",))

    def test_the_lock_file(self):
        root, outside = self._fresh("lock-past")
        (outside / "pkm.lock").write_bytes(PRECIOUS)
        link, walked = _deep_link(root, "var/lock/pkm.lock", outside, past=True, tail="/pkm.lock")
        self.assertTrue(os.path.samestat(os.stat(link), os.stat(outside / "pkm.lock")))
        before = _snapshot(outside)
        done = self._install(root)
        self._refused(done, outside, before, (f"where the link {link} leads, could not be read",))


if __name__ == "__main__":
    unittest.main()
