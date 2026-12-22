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

THE REST OF THE CLASS. Before a command under a root acts, every path of
pkm's own state there is proven, with every entry of pkm's own directories
(rootpaths.its_state_stays_inside): the database and its directory, the
transaction record and its partial, the text manifests, the lock (opened for
writing), the repository cache and its own directories, the rollback cache,
the staging place. A removal proves every path its records name (the database
rows and the text manifest in the root's tree), each last component left as
it stands; a stopped install taken back out proves every name its record
holds; the prune proves the way to each sweep root; the bytecode pass passes
over a cache that a link leads out of the root. A record can also name a path
that climbs above the root with '..': the proof walks it, and refuses it.

THE IMPORT. pkm --root ROOT import reads ROOT's own text manifests into ROOT's
database, never the manifests of the system pkm runs on.
"""
from __future__ import annotations

import contextlib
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

from pkm import installer as installer_module  # noqa: E402
from pkm import rootpaths  # noqa: E402
from pkm import stop  # noqa: E402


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


PRECIOUS = b"a file outside the root\n"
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


def _make_archive(path):
    pkginfo = ("pkgname = big\npkgver = 1.0\npkgrel = 1\n"
               "pkgdesc = a package for this proof\n").encode()
    with tarfile.open(path, "w:gz") as tf:
        for rel, data in ((".PKGINFO", pkginfo), ("usr/share/big/payload", b"payload\n")):
            info = tarfile.TarInfo(rel)
            info.size = len(data)
            info.mode = 0o644
            tf.addfile(info, io.BytesIO(data))
    return path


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


def _manifest(root):
    return Path(rootpaths.manifest_dir(root)) / "big-1.0"


def _append_to_the_manifest(root, line):
    """Whoever writes the root's tree adds a line to the package's text
    manifest, which pkm remove reads beside the database rows."""
    with open(_manifest(root), "a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def _add_a_row(root, path):
    """Whoever writes the root's tree adds a row to its database."""
    conn = sqlite3.connect(str(rootpaths.db_path(root)))
    try:
        pid = conn.execute("SELECT id FROM installed WHERE name = 'big'").fetchone()[0]
        conn.execute("INSERT INTO files (package_id, path) VALUES (?, ?)", (pid, path))
        conn.commit()
    finally:
        conn.close()


def _still_recorded(root):
    conn = sqlite3.connect(str(rootpaths.db_path(root)))
    try:
        return conn.execute(
            "SELECT 1 FROM installed WHERE name = 'big'").fetchone() is not None
    finally:
        conn.close()


class _Commands(unittest.TestCase):
    """pkm's own command line under --root on a scratch root, as uid 0 of a
    user namespace with no network, beside a place outside the root that
    holds a file pkm never made."""

    def setUp(self):
        refusal = _namespace_refusal()
        if refusal:
            self.skipTest(refusal)
        self.tmp = Path(tempfile.mkdtemp(prefix="pkm-stays-inside-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.archive = _make_archive(self.tmp / "big-1.0-1.igos.tar.gz")

    def _fresh(self, label):
        top = self.tmp / label.replace(" ", "-").replace("'", "")
        root, outside = top / "root", top / "outside"
        (root / "usr" / "share").mkdir(parents=True)
        outside.mkdir()
        (outside / "precious").write_bytes(PRECIOUS)
        return root, outside

    @staticmethod
    def _link_out(root, outside, rel, kind):
        """A link at ROOT/REL to OUTSIDE/target, a file or a directory that
        holds a file and a staging directory with a file in it."""
        target = outside / "target"
        if kind == "file":
            target.write_bytes(PRECIOUS)
        else:
            (target / "staging").mkdir(parents=True)
            (target / "precious").write_bytes(PRECIOUS)
            (target / "staging" / "precious").write_bytes(PRECIOUS)
        link = root / rel
        link.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(target, link)
        return link

    def _install_words(self):
        return ("install", "big", "--archive", str(self.archive),
                "--archive-trust", "loose", "--yes")

    def _pkm(self, root, *words):
        return subprocess.run(
            [UNSHARE, "-r", "-n", sys.executable, "-I", "-B", "-c", PKM,
             "--root", str(root), *words],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            stdin=subprocess.DEVNULL, cwd=str(self.tmp), timeout=300)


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



class TheProofWalksAClimbAndCanLeaveTheLastAsItStands(_Root):

    def test_a_climb_above_the_root_is_refused(self):
        with self.assertRaises(rootpaths.LeavesTheRoot) as refused:
            rootpaths.inside(self.root, self.root / ".." / "outside" / "x")
        self.assertIn("Nothing was changed", str(refused.exception))

    def test_a_climb_that_stays_inside_the_root_is_proven(self):
        path = self.root / "var" / ".." / "usr" / "x"
        self.assertEqual(rootpaths.inside(self.root, path), path)

    def test_the_last_component_is_left_as_it_stands_when_the_act_is_on_it(self):
        self.outside.mkdir()
        (self.root / "usr").mkdir()
        os.symlink(self.outside, self.root / "usr" / "x")
        path = self.root / "usr" / "x"
        self.assertEqual(rootpaths.inside(self.root, path, follow_the_last=False), path)
        with self.assertRaises(rootpaths.LeavesTheRoot):
            rootpaths.inside(self.root, path)

    def test_a_last_climb_is_walked_even_where_the_last_is_left_as_it_stands(self):
        (self.root / "usr").mkdir()
        rootpaths.inside(self.root, self.root / "usr" / "..", follow_the_last=False)
        with self.assertRaises(rootpaths.LeavesTheRoot):
            rootpaths.inside(self.root, self.root / "usr" / ".." / "..", follow_the_last=False)


class TheStateStaysInsideTheRoot(_Root):

    def test_a_plain_root_holds(self):
        self.assertIsNone(rootpaths.its_state_stays_inside(self.root))
        for rel in rootpaths.state_relpaths().values():
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        self.assertIsNone(rootpaths.its_state_stays_inside(self.root))

    def test_a_lock_directory_that_is_a_link_inside_the_root_holds(self):
        (self.root / "run" / "lock").mkdir(parents=True)
        os.symlink("../run/lock", self.root / "var" / "lock")
        self.assertIsNone(rootpaths.its_state_stays_inside(self.root))

    def test_another_programs_entry_in_the_lock_directory_is_not_pkms_to_prove(self):
        self.outside.mkdir()
        (self.root / "var" / "lock").mkdir()
        os.symlink(self.outside, self.root / "var" / "lock" / "another.lock")
        self.assertIsNone(rootpaths.its_state_stays_inside(self.root))

    def test_an_entry_of_pkms_own_directory_that_leads_out_is_refused(self):
        self.outside.mkdir()
        (self.outside / "target").write_bytes(PRECIOUS)
        (self.root / "var" / "lib" / "igos").mkdir(parents=True)
        os.symlink(self.outside / "target", self.root / "var" / "lib" / "igos" / "pkm.db-wal")
        with self.assertRaises(rootpaths.LeavesTheRoot) as refused:
            rootpaths.its_state_stays_inside(self.root)
        self.assertIn(str(self.root / "var" / "lib" / "igos" / "pkm.db-wal"), str(refused.exception))

    def test_the_running_systems_root_is_not_walked(self):
        self.assertIsNone(rootpaths.its_state_stays_inside("/"))


# A link at each path of the finder's table (and at the paths beside them
# that pkm writes by a name it chooses), pointing out of the root: what it
# names outside, a file or a directory.
STATE_ROWS = (
    ("db", "var/lib/igos/pkm.db", "file"),
    ("record", "var/lib/igos/pkm.transaction", "file"),
    ("record's partial", "var/lib/igos/pkm.transaction.new", "file"),
    ("manifests", "var/lib/igos/packages", "dir"),
    ("a manifest", "var/lib/igos/packages/big-1.0", "file"),
    ("lock", "var/lock/pkm.lock", "file"),
    ("cache", "var/cache/pkm", "dir"),
    ("staging", "var/cache/pkm/staging", "dir"),
    ("downloads", "var/cache/pkm/packages", "dir"),
    ("rollback", "var/cache/pkm/rollback", "dir"),
    ("igos", "var/lib/igos", "dir"),
    ("lockdir", "var/lock", "dir"),
    ("pkmstate", "var/lib/pkm", "dir"),
    ("pretxn", "usr/lib/pkm/pre-transaction.d", "dir"),
)


class UnderARootACommandRefusesBeforeAnyChange(_Commands):
    """The finder's firing, as a test: a link at each path, then pkm --root
    ROOT install big --archive FILE, then pkm --root ROOT remove big."""

    def test_install_and_remove_refuse_and_nothing_outside_the_root_changes(self):
        for label, rel, kind in STATE_ROWS:
            with self.subTest(label):
                root, outside = self._fresh(label)
                link = self._link_out(root, outside, rel, kind)
                before = _snapshot(outside)
                for words in (self._install_words(), ("remove", "big", "--yes")):
                    done = self._pkm(root, *words)
                    self.assertEqual(_snapshot(outside), before,
                                     f"{words[0]} changed something outside the root:\n{done.stdout}")
                    self.assertEqual(done.returncode, 1, done.stdout)
                    self.assertIn("Nothing was changed", " ".join(done.stdout.split()))
                    self.assertIn(str(link), done.stdout)

    def test_cache_clean_rollback_through_a_link_refuses(self):
        root, outside = self._fresh("rollback-clean")
        self._link_out(root, outside, "var/cache/pkm/rollback", "dir")
        for release in (1, 2):
            (outside / "target" / f"big-1.0-{release}.igos.tar.gz").write_bytes(PRECIOUS)
        before = _snapshot(outside)
        done = self._pkm(root, "cache", "clean", "--rollback")
        self.assertEqual(_snapshot(outside), before, done.stdout)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("Nothing was changed", " ".join(done.stdout.split()))

    def test_upgrade_under_a_root_is_refused_before_it_reaches_the_rollback_cache(self):
        root, outside = self._fresh("upgrade")
        self._link_out(root, outside, "var/cache/pkm/rollback", "dir")
        before = _snapshot(outside)
        done = self._pkm(root, "upgrade", "big", "--yes")
        self.assertEqual(_snapshot(outside), before, done.stdout)
        self.assertNotEqual(done.returncode, 0, done.stdout)

    def test_a_plain_root_installs_and_removes_as_before(self):
        root, _outside = self._fresh("plain")
        self.assertEqual(self._pkm(root, *self._install_words()).returncode, 0)
        self.assertTrue((root / "usr/share/big/payload").is_file())
        self.assertEqual(self._pkm(root, "remove", "big", "--yes").returncode, 0)
        self.assertFalse((root / "usr/share/big/payload").exists())

    def test_a_lock_directory_that_is_a_link_inside_the_root_installs_as_before(self):
        root, _outside = self._fresh("lock-inside")
        (root / "run" / "lock").mkdir(parents=True)
        (root / "var").mkdir()
        os.symlink("../run/lock", root / "var" / "lock")
        done = self._pkm(root, *self._install_words())
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertTrue((root / "run" / "lock" / "pkm.lock").is_file())


class ARemovalStaysInsideTheRoot(_Commands):
    """pkm --root ROOT remove acts on every path the package's records name:
    its database rows and its text manifest in the root's tree. Each is proven
    to stay inside the root before the first change; a link in its way out of
    the root, or a climb above the root, refuses the removal."""

    def _installed(self, label):
        root, outside = self._fresh(label)
        done = self._pkm(root, *self._install_words())
        self.assertEqual(done.returncode, 0, done.stdout)
        return root, outside

    def _refused(self, root, outside):
        before = _snapshot(outside)
        done = self._pkm(root, "remove", "big", "--yes")
        self.assertEqual(_snapshot(outside), before,
                         f"the removal changed something outside the root:\n{done.stdout}")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("Nothing was changed", " ".join(done.stdout.split()))
        self.assertTrue(_still_recorded(root), "the package's record went")
        return done

    def test_a_link_placed_after_the_install_refuses_the_removal(self):
        root, outside = self._installed("moved-out")
        os.rename(root / "usr/share/big", root / "usr/share/big.moved")
        (outside / "target").mkdir()
        (outside / "target" / "payload").write_bytes(PRECIOUS)
        os.symlink(outside / "target", root / "usr/share/big")
        done = self._refused(root, outside)
        self.assertIn(str(root / "usr/share/big"), done.stdout)

    def test_a_manifest_line_that_climbs_out_refuses_the_removal(self):
        root, outside = self._installed("manifest-climb")
        _append_to_the_manifest(root, os.path.relpath(outside / "precious", root))
        self._refused(root, outside)

    def test_a_database_row_that_climbs_out_refuses_the_removal(self):
        root, outside = self._installed("row-climb")
        _add_a_row(root, os.path.relpath(outside / "precious", root))
        self._refused(root, outside)

    def test_a_manifest_directory_that_climbs_out_refuses_the_removal(self):
        root, outside = self._installed("directory-climb")
        (outside / "emptydir").mkdir()
        _append_to_the_manifest(root, os.path.relpath(outside / "emptydir", root) + "/")
        self._refused(root, outside)

    def test_a_link_that_stays_inside_the_root_is_removed_through_as_before(self):
        root, _outside = self._installed("moved-inside")
        (root / "opt").mkdir()
        os.rename(root / "usr/share/big", root / "opt/big")
        os.symlink("../../opt/big", root / "usr/share/big")
        done = self._pkm(root, "remove", "big", "--yes")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertFalse((root / "opt/big/payload").exists())
        self.assertFalse(_still_recorded(root))


class AStoppedInstallIsTakenOutInsideTheRoot(_Commands):
    """A stopped install's record (pkm/journal.py) stands in the root's tree;
    pkm --root ROOT remove NAME takes what it names back out. Each name is
    proven to stay inside the root before the first removal."""

    def _stopped(self, root, files):
        from pkm import journal
        journal.set_command(["--root", str(root), "install", "big"], "install")
        journal.begin(root, journal.INSTALL, "big", "1.0", files, release=1,
                      pre_existing=["usr/", "usr/share/"])

    def _refused(self, root, outside):
        before = _snapshot(outside)
        done = self._pkm(root, "remove", "big", "--yes")
        self.assertEqual(_snapshot(outside), before,
                         f"the take-out changed something outside the root:\n{done.stdout}")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("Nothing was changed", " ".join(done.stdout.split()))
        self.assertTrue((root / "var/lib/igos/pkm.transaction").is_file())

    def test_a_record_that_climbs_out_refuses_the_take_out(self):
        root, outside = self._fresh("record-climb")
        self._stopped(root, ["usr/share/big/payload",
                             "usr/" + os.path.relpath(outside / "precious", root / "usr")])
        self._refused(root, outside)

    def test_a_record_under_a_link_that_leads_out_refuses_the_take_out(self):
        root, outside = self._fresh("record-link")
        (outside / "target").mkdir()
        (outside / "target" / "payload").write_bytes(PRECIOUS)
        os.symlink(outside / "target", root / "usr/share/big")
        self._stopped(root, ["usr/share/big/payload", "usr/share/big/"])
        self._refused(root, outside)

    def test_a_plain_stopped_install_is_taken_out_as_before(self):
        root, _outside = self._fresh("record-plain")
        (root / "usr/share/big").mkdir()
        (root / "usr/share/big/payload").write_bytes(b"placed\n")
        self._stopped(root, ["usr/share/big/payload", "usr/share/big/"])
        done = self._pkm(root, "remove", "big", "--yes")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertFalse((root / "usr/share/big/payload").exists())
        self.assertFalse((root / "var/lib/igos/pkm.transaction").exists())


class AnImportUnderARootReadsTheRootsOwnManifests(_Commands):
    """pkm --root ROOT import brings ROOT's own text manifests into ROOT's
    database. It read the manifest directory of the system pkm runs on
    instead, so the root's database was filled with that system's packages
    and the root's own were left out."""

    def test_the_roots_own_manifests_and_nothing_else_are_imported(self):
        root, _outside = self._fresh("import")
        done = self._pkm(root, *self._install_words())
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertTrue(_manifest(root).is_file())
        # The database is made again from the root's text manifests alone.
        db = Path(rootpaths.db_path(root))
        for made in (db, Path(f"{db}-wal"), Path(f"{db}-shm"), Path(f"{db}-journal")):
            with contextlib.suppress(FileNotFoundError):
                made.unlink()
        done = self._pkm(root, "import")
        self.assertEqual(done.returncode, 0, done.stdout[-1500:])
        conn = sqlite3.connect(str(db))
        try:
            names = sorted(row[0] for row in conn.execute("SELECT name FROM installed"))
        finally:
            conn.close()
        self.assertEqual(names, ["big"],
                         f"{len(names)} package(s) in the root's database:\n{done.stdout[-1500:]}")


class ThePruneAndTheBytecodePassStayInsideTheRoot(_Root):

    def _database(self):
        from pkm.database import PackageDB
        path = Path(rootpaths.db_path(self.root))
        path.parent.mkdir(parents=True, exist_ok=True)
        db = PackageDB(path, root=str(self.root))
        self.addCleanup(db.close)
        return db

    def test_a_candidate_reached_through_a_link_out_is_refused_and_kept(self):
        from pkm.remover import prune_empty_unowned_dirs
        db = self._database()
        (self.outside / "share" / "big").mkdir(parents=True)
        (self.root / "usr").mkdir()
        os.symlink(self.outside / "share", self.root / "usr" / "share")
        with self.assertRaises(rootpaths.LeavesTheRoot):
            prune_empty_unowned_dirs(db, self.root, {"usr/share/big"})
        self.assertTrue((self.outside / "share" / "big").is_dir())

    def test_a_plain_empty_unowned_directory_is_pruned_as_before(self):
        from pkm.remover import prune_empty_unowned_dirs
        db = self._database()
        (self.root / "usr" / "share" / "big").mkdir(parents=True)
        removed, _exempt = prune_empty_unowned_dirs(db, self.root, {"usr/share/big"})
        self.assertIn("usr/share/big", removed)
        self.assertFalse((self.root / "usr" / "share" / "big").exists())

    def test_a_bytecode_cache_that_leads_out_is_left_and_said(self):
        pyc = self.outside / "pycache" / "mod.cpython-314.pyc"
        pyc.parent.mkdir(parents=True)
        pyc.write_bytes(PRECIOUS)
        package = self.root / "usr/lib/python3.14/site-packages/pkg"
        package.mkdir(parents=True)
        (package / "mod.py").write_text("x = 1\n")
        os.symlink(self.outside / "pycache", package / "__pycache__")
        said = io.StringIO()
        with contextlib.redirect_stderr(said), contextlib.redirect_stdout(said):
            removed = installer_module._purge_stale_bytecode(
                self.root, ["usr/lib/python3.14/site-packages/pkg/mod.py"])
        self.assertTrue(pyc.is_file(), "the bytecode pass removed a file outside the root")
        self.assertEqual(removed, [])
        self.assertIn(str(package / "__pycache__"), said.getvalue())

    def test_a_plain_bytecode_cache_is_purged_as_before(self):
        package = self.root / "usr/lib/python3.14/site-packages/pkg"
        (package / "__pycache__").mkdir(parents=True)
        (package / "mod.py").write_text("x = 1\n")
        stale = package / "__pycache__" / "mod.cpython-314.pyc"
        stale.write_bytes(b"stale")
        removed = installer_module._purge_stale_bytecode(
            self.root, ["usr/lib/python3.14/site-packages/pkg/mod.py"])
        self.assertEqual(removed, [str(stale)])


# pkm's command line with the install handler stood in for, as a process of its
# own: the stand-in says whether a TERM is held while it runs, then raises what
# its first word names (a stop, a refusal) or returns.
PKM_STAND_IN = (
    "import signal, sys; sys.path.insert(0, {tree!r}); sys.path.insert(1, {build!r})\n"
    "sys.argv[0] = 'pkm'; then = sys.argv.pop(1)\n"
    "import pkm.cli as cli\n"
    "from pkm import rootpaths, stop\n"
    "def stand_in(db, args):\n"
    "    held = signal.getsignal(signal.SIGTERM) is stop._on_term\n"
    "    print('a TERM is held' if held else 'a TERM is NOT held', flush=True)\n"
    "    if then == 'stop':\n"
    "        raise stop.Stopped()\n"
    "    if then == 'refusal':\n"
    "        raise rootpaths.LeavesTheRoot('a path leads out of the root. Nothing was changed.')\n"
    "    return 0\n"
    "cli.cmd_install = stand_in\n"
    "cli.main()\n").format(tree=str(REPO_ROOT), build=str(REPO_ROOT / "igos-build"))


class ACommandsRunHoldsATermAndSaysWhatStoppedIt(_Commands):
    """A command that changes the system runs its handler inside one try: a
    TERM is held for the handler's whole run (stop.command()), a stop between
    packages is reported (stop.report()), and a refusal a handler raises is
    said in a person's words (LeavesTheRoot): each, never a traceback."""

    def _run(self, then):
        root, _outside = self._fresh(then)
        return subprocess.run(
            [UNSHARE, "-r", "-n", sys.executable, "-I", "-B", "-c", PKM_STAND_IN,
             then, "--root", str(root), "install", "big", "--yes"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            stdin=subprocess.DEVNULL, cwd=str(self.tmp), timeout=300)

    def test_a_term_is_held_while_the_handler_runs(self):
        done = self._run("return")
        self.assertIn("a TERM is held", done.stdout)
        self.assertEqual(done.returncode, 0, done.stdout)

    def test_a_stop_the_handler_raises_is_reported(self):
        done = self._run("stop")
        self.assertNotIn("Traceback", done.stdout)
        self.assertIn("Stopped.", done.stdout)
        self.assertEqual(done.returncode, stop.STOPPED_EXIT, done.stdout)

    def test_a_refusal_the_handler_raises_is_said(self):
        done = self._run("refusal")
        self.assertNotIn("Traceback", done.stdout)
        self.assertIn("a path leads out of the root. Nothing was changed.", done.stdout)
        self.assertEqual(done.returncode, 1, done.stdout)


if __name__ == "__main__":
    unittest.main()
