#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""pkm counts the room a package takes in the blocks its files take.

The room pkm proved before `pkm upgrade` or `pkm reinstall` removed the
installed build was the size the package's header states, times 1.1. The
build writes that size as the sum of the files' sizes, and a filesystem gives
every file whole blocks, so a package of many small files passed the check,
was removed, could not be unpacked again, and was left removed.

Now the room is counted from the archive's member list, read once: each entry
its size rounded up to whole blocks of the filesystem it lands on, at least
one block, the staging place and the root each by its own block size; and
what a removal frees is counted by the blocks its files hold.

A file with hard links is one file. Every count pkm takes of a package's
files takes each inode once, by (st_dev, st_ino), and follows no symbolic
link; what a removal frees counts an inode only when every link to it is one
of the package's own paths (st_nlink), since a file another link keeps stays
on the disk. Before, each link was counted as a file of its own: the check
before the removal took off the room of the file once a link, so a reinstall
or an upgrade of a package with hard links passed, removed it, and could not
put it back.

The cases that need a small filesystem run as the root of a user and mount
namespace of their own (unshare -r -m), on a tmpfs of their own under a
scratch directory, so they need no privilege; a host that refuses one skips
them with the measured reason.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "igos-build") not in sys.path:
    sys.path.insert(1, str(REPO_ROOT / "igos-build"))

from pkm import installer as installer_module  # noqa: E402
from pkm import rootpaths  # noqa: E402
from pkm.database import PackageDB  # noqa: E402
from pkm.installer import PackageInstaller  # noqa: E402
from pkm.output import human_size  # noqa: E402

UNSHARE = "/usr/bin/unshare"
MOUNT = "/usr/bin/mount"
UMOUNT = "/usr/bin/umount"
NAME = "icons"
MIB = 1024 * 1024
SMALL, EACH = 5000, 100          # many small files: 100 bytes each
BIG = 100 * MIB                  # and one large one, so the download check's
                                 # floor of 100 MiB (and a tenth) is passed
TMPFS_MIB = 320
LINKS = 3                        # one file's hard links in the unit cases
ONE = 64 * 1024                  # and that file's size
# The cases of one file and LINKS_NS hard links to it, on a tmpfs of
# LINKED_TMPFS_MIB: (command, leave): (MiB of build 1's file, of build 2's).
LINKED = {("reinstall-links", "short"): (160, 160),
          ("upgrade-links", "short"): (8, 160),
          ("reinstall-links", "fit"): (100, 100)}
LINKS_NS, LINKED_TMPFS_MIB = 60, 400
SHORT_MIB = 120                  # free once build 1 is in, where it cannot fit


def _blocks(size, block):
    """The bytes a file of SIZE takes where space is given in BLOCK-byte
    units: whole blocks, and at least one (this test's own rule, the one the
    measure states)."""
    return max(-(-size // block), 1) * block


class _Zeros(io.RawIOBase):
    """SIZE zero bytes, read in chunks, never held whole."""

    def __init__(self, size):
        self.left = size

    def readable(self):
        return True

    def readinto(self, buf):
        n = min(len(buf), self.left)
        buf[:n] = bytes(n)
        self.left -= n
        return n


def _many_small(path, release, small=SMALL, each=EACH, big=0):
    """A .igos.tar.gz of SMALL files of EACH bytes (and one of BIG bytes
    where BIG is given), its header stating the sum of their sizes, as the
    build writes it. Each small file's bytes name its release and number."""
    header = (f"pkgname = {NAME}\npkgver = 1.0\npkgrel = {release}\n"
              f"pkgdesc = many small files\nsize = {small * each + big}\n").encode()
    with tarfile.open(path, "w:gz", compresslevel=1) as tf:
        info = tarfile.TarInfo(".PKGINFO")
        info.size, info.mode = len(header), 0o644
        tf.addfile(info, io.BytesIO(header))
        for i in range(small):
            body = f"{release} {i}\n".encode().ljust(each, b".")
            info = tarfile.TarInfo(f"usr/share/{NAME}/d{i // 1000:02d}/f{i:05d}")
            info.size, info.mode = each, 0o644
            tf.addfile(info, io.BytesIO(body))
        if big:
            info = tarfile.TarInfo(f"usr/share/{NAME}/large")
            info.size, info.mode = big, 0o644
            tf.addfile(info, io.BufferedReader(_Zeros(big)))
    return path


def _linked(path, release, size, links, alias=True):
    """A .igos.tar.gz of one file of SIZE bytes, LINKS hard links to it (each
    a LNKTYPE member, as tar stores a link) and, where ALIAS, a symbolic link
    to it; its header states the size of every path, as the build wrote it."""
    header = (f"pkgname = {NAME}\npkgver = 1.0\npkgrel = {release}\n"
              f"pkgdesc = one file and its hard links\nsize = {size * (links + 1)}\n").encode()
    with tarfile.open(path, "w:gz", compresslevel=1) as tf:
        info = tarfile.TarInfo(".PKGINFO")
        info.size, info.mode = len(header), 0o644
        tf.addfile(info, io.BytesIO(header))
        info = tarfile.TarInfo(f"usr/share/{NAME}/one")
        info.size, info.mode = size, 0o644
        tf.addfile(info, io.BufferedReader(_Zeros(size)))
        for i in range(links):
            info = tarfile.TarInfo(f"usr/share/{NAME}/link{i:02d}")
            info.type, info.linkname, info.mode = tarfile.LNKTYPE, f"usr/share/{NAME}/one", 0o644
            tf.addfile(info)
        if alias:
            info = tarfile.TarInfo(f"usr/share/{NAME}/alias")
            info.type, info.linkname, info.mode = tarfile.SYMTYPE, "one", 0o777
            tf.addfile(info)
    return path


def _sha(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _files(root):
    """Every file of the package under ROOT: its inode, its change time and
    its bytes' sha256, so a file removed and written again is not the same."""
    top = Path(root) / "usr/share" / NAME
    out = {}
    digests = {}                 # a file and its hard links are read once
    if top.is_dir():
        for path in sorted(top.rglob("*")):
            if path.is_file():
                found = os.lstat(path)
                key = (found.st_dev, found.st_ino, found.st_mtime_ns)
                if key not in digests:
                    digests[key] = _sha(path)
                out[str(path.relative_to(root))] = [found.st_ino, found.st_mtime_ns, digests[key]]
    return out


# --- the measure, with what is free stood in -----------------------------

class TheRoomIsCountedInTheBlocksTheFilesTake(unittest.TestCase):

    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="room-by-blocks-")
        self.tmp = Path(self._td.name)
        self.root = self.tmp / "root"
        (self.root / "usr/share").mkdir(parents=True)
        self.place = rootpaths.under(self.root, "var/cache/pkm/staging")
        self.db = PackageDB(self.tmp / "pkm.db", root=str(self.root))
        self.installer = PackageInstaller(self.db, root=str(self.root))
        self.archive = _many_small(self.tmp / f"{NAME}-1.0-1.igos.tar.gz", 1)
        self.block = os.statvfs(self.tmp).f_frsize

    def tearDown(self):
        self.db.close()
        self._td.cleanup()

    def _stood_in(self, place_free, root_free, place_block=None, root_block=None,
                  one_filesystem=True):
        """What is free, which filesystem, and its block size, at the staging
        place and under the root."""
        def under_place(path):
            return os.path.realpath(path).startswith(os.path.realpath(self.place))

        def free(path):
            return place_free if under_place(path) else root_free

        def device(path):
            return 1 if one_filesystem or under_place(path) else 2

        def block(path):
            return (place_block if under_place(path) else root_block) or self.block

        return (patch.object(installer_module, "_free_bytes", free),
                patch.object(installer_module, "_device", device),
                patch.object(installer_module, "_block_size", block, create=True))

    def test_a_package_of_many_small_files_is_refused_where_its_blocks_do_not_fit(self):
        taken = SMALL * _blocks(EACH, self.block)
        need = int((taken + taken) * 1.1)
        free, device, block = self._stood_in(need - 1, need - 1)
        with free, device, block:
            said = installer_module.staging_space_refusal(NAME, self.archive, root=str(self.root))
        self.assertIsNotNone(said, "the header's size was measured, not the files' blocks")
        flat = " ".join(said.split())
        for part in (NAME, human_size(need), human_size(taken) + " to unpack",
                     human_size(need - 1) + " is free", "short", "Free that much there"):
            self.assertIn(part, flat)
        free, device, block = self._stood_in(need, need)
        with free, device, block:
            self.assertIsNone(installer_module.staging_space_refusal(
                NAME, self.archive, root=str(self.root)))

    def test_the_staging_place_is_counted_by_its_own_block_size(self):
        unpack = int(SMALL * _blocks(EACH, 4096) * 1.1)
        free, device, block = self._stood_in(unpack - 1, 1 << 40, place_block=4096,
                                             root_block=4096, one_filesystem=False)
        with free, device, block:
            said = installer_module.staging_space_refusal(NAME, self.archive, root=str(self.root))
        self.assertIn(f"to unpack in {self.place}", " ".join((said or "").split()))
        free, device, block = self._stood_in(unpack, 1 << 40, place_block=4096,
                                             root_block=4096, one_filesystem=False)
        with free, device, block:
            self.assertIsNone(installer_module.staging_space_refusal(
                NAME, self.archive, root=str(self.root)))

    def test_the_root_is_counted_by_its_own_block_size(self):
        files = int(SMALL * _blocks(EACH, 65536) * 1.1)
        free, device, block = self._stood_in(1 << 40, files - 1, place_block=4096,
                                             root_block=65536, one_filesystem=False)
        with free, device, block:
            said = installer_module.staging_space_refusal(NAME, self.archive, root=str(self.root))
        flat = " ".join((said or "").split())
        self.assertIn(f"under {self.root} for its files", flat)
        self.assertIn(human_size(files), flat)
        free, device, block = self._stood_in(1 << 40, files, place_block=4096,
                                             root_block=65536, one_filesystem=False)
        with free, device, block:
            self.assertIsNone(installer_module.staging_space_refusal(
                NAME, self.archive, root=str(self.root)))

    def test_the_room_asked_before_a_removal_is_what_the_install_asks_after_it(self):
        taken = SMALL * _blocks(EACH, self.block)
        after = int((taken + taken) * 1.1)       # install() once the removal is done
        before = after - taken                    # the check while the build stands
        free, device, block = self._stood_in(before - 1, before - 1)
        with free, device, block:
            said = installer_module.staging_space_refusal(
                NAME, self.archive, root=str(self.root), freed=taken)
        flat = " ".join((said or "").split())
        self.assertIn(f"needs {human_size(before)}", flat)
        self.assertIn(f"less the {human_size(taken)} its removal frees", flat)
        free, device, block = self._stood_in(before, before)
        with free, device, block:
            self.assertIsNone(installer_module.staging_space_refusal(
                NAME, self.archive, root=str(self.root), freed=taken))
        free, device, block = self._stood_in(after, after)
        with free, device, block:
            self.assertIsNone(installer_module.staging_space_refusal(
                NAME, self.archive, root=str(self.root)))

    def test_an_install_whose_room_its_caller_measured_is_not_measured_again(self):
        with patch.object(installer_module, "staging_space_refusal", return_value="no room") as measured, \
             patch.object(installer_module, "_safe_extract_tar", return_value=(False, "stopped here")):
            ok, msg = self.installer.install(NAME, archive_path=str(self.archive), room_measured=True)
        measured.assert_not_called()
        self.assertNotIn("no room", msg)
        with patch.object(installer_module, "staging_space_refusal", return_value="no room") as measured:
            ok, msg = self.installer.install(NAME, archive_path=str(self.archive))
        measured.assert_called_once()
        self.assertFalse(ok)
        self.assertIn("no room", msg)

    def test_what_a_removal_frees_is_counted_by_the_blocks_its_files_hold(self):
        small = _many_small(self.tmp / f"{NAME}-1.0-2.igos.tar.gz", 2, small=200)
        ok, msg = self.installer.install(NAME, archive_path=str(small))
        self.assertTrue(ok, msg)
        held = sizes = 0
        for row in self.db.get_files(NAME):
            path = self.root / row["path"].lstrip("/")
            if path.is_file() and not path.is_symlink():
                held += os.lstat(path).st_blocks * 512
                sizes += os.lstat(path).st_size
        if held <= sizes:
            self.skipTest(f"this filesystem holds {sizes} bytes of small files in {held} bytes of "
                          f"blocks (inline data or compression): nothing to tell apart")
        self.assertEqual(self.installer._installed_bytes(NAME), held)


class AFileAndItsHardLinksAreCountedOnce(unittest.TestCase):
    """One file, LINKS hard links to it and a symbolic link to it, installed
    by pkm: what pkm counts of them."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="room-by-inode-")
        self.tmp = Path(self._td.name)
        self.root = self.tmp / "root"
        (self.root / "usr/share").mkdir(parents=True)
        self.db = PackageDB(self.tmp / "pkm.db", root=str(self.root))
        self.installer = PackageInstaller(self.db, root=str(self.root))
        archive = _linked(self.tmp / f"{NAME}-1.0-1.igos.tar.gz", 1, ONE, LINKS)
        ok, msg = self.installer.install(NAME, archive_path=str(archive))
        self.assertTrue(ok, msg)
        self.one = self.root / "usr/share" / NAME / "one"
        found = os.lstat(self.one)
        self.assertEqual(found.st_nlink, LINKS + 1, "the extract did not land the hard links as links")
        self.assertTrue((self.root / "usr/share" / NAME / "alias").is_symlink())
        self.held = found.st_blocks * 512

    def tearDown(self):
        self.db.close()
        self._td.cleanup()

    def test_what_a_removal_frees_counts_the_file_once(self):
        self.assertEqual(self.installer._installed_bytes(NAME), self.held,
                         f"{LINKS + 1} links of one file of {self.held} bytes of blocks")

    def test_a_file_a_link_outside_the_package_keeps_is_not_counted_as_freed(self):
        os.link(self.one, self.tmp / "kept-by-another-link")
        self.assertEqual(self.installer._installed_bytes(NAME), 0,
                         "the removal leaves the file on the disk: another link keeps it")

    def test_the_manifest_states_the_files_size_once(self):
        manifest = (self.root / "var/lib/igos/packages" / f"{NAME}-1.0").read_text()
        size = [line for line in manifest.splitlines() if line.startswith("UNCOMPRESSED SIZE:")]
        self.assertEqual(len(size), 1, manifest[:400])
        self.assertTrue(size[0].endswith(f"({ONE} bytes)"), size[0])


class TheSweepCountsWhatItRemovesOnce(unittest.TestCase):
    """What a stopped pkm left unpacked, removed by the next one: the number
    in its line is what the removal returns to the filesystem."""

    def test_a_file_and_its_hard_links_are_counted_once_in_their_blocks(self):
        with tempfile.TemporaryDirectory(prefix="sweep-by-inode-") as td:
            root = Path(td) / "root"
            place = Path(rootpaths.staging_dir(root))
            left = place / "pkm-stopped"
            left.mkdir(parents=True)
            os.chmod(place, 0o700)
            one = left / "one"
            one.write_bytes(bytes(ONE))
            for i in range(LINKS):
                os.link(one, left / f"link{i:02d}")
            (left / "alias").symlink_to("one")
            alone = place / "alone"
            alone.write_bytes(bytes(ONE))
            os.link(alone, Path(td) / "kept-by-another-link")
            held = os.lstat(one).st_blocks * 512
            removed, counted = installer_module.empty_the_staging_place(str(root))
            self.assertEqual(removed, 2)
            self.assertFalse(left.exists() or alone.exists())
            self.assertEqual(counted, held,
                             "one file of its blocks once; the file another link keeps is not freed")


# --- the commands a person types, on a small filesystem of their own ------

class _StoodInRepository:
    """The signed index's answer for the package, and its download done."""

    def __init__(self, archive, release, unpacked):
        self.archive, self.release, self.unpacked = Path(archive), release, unpacked

    def get_package(self, name):
        if name != NAME:
            return None
        return {"name": name, "version": "1.0", "release": self.release, "depends": [],
                "size": self.archive.stat().st_size, "installed_size": self.unpacked,
                "sha256": _sha(self.archive), "filename": self.archive.name,
                "description": "many small files"}

    def resolve_dependencies(self, name, db):
        return True, [name]

    def download_package(self, name, reporter=None):
        return True, str(self.archive)


def _run(function, db, args, repository, root):
    """The command's own function, as its subcommand runs it: what it
    printed and its exit status."""
    import pkm.cli as cli
    from pkm import output
    from pkm.remover import PackageRemover

    def remover(db_, *a, **k):
        return PackageRemover(db_, root=str(root))

    buf = io.StringIO()
    prior = output.process_level()
    output.set_process_level(output.NORMAL)
    output._process_reporter.stream = buf
    output._process_reporter.err_stream = buf
    try:
        with redirect_stdout(buf), redirect_stderr(buf), \
             patch.object(cli, "RepoManager", lambda *a, **k: repository), \
             patch("pkm.remover.PackageRemover", remover), \
             patch.object(cli, "PackageRemover", remover), \
             patch.object(cli, "refresh_available_updates_after_transaction", lambda db_, **k: None), \
             patch.object(cli, "_print_transaction_next_steps", lambda *a, **k: None), \
             patch.object(cli, "helper_is_present", lambda n: False), \
             patch.object(cli, "helper_payload_present", lambda n: False), \
             patch("pkm.pretxn.run_pre_transaction_hook", lambda *a, **k: None):
            try:
                rc = function(db, args)
            except SystemExit as stop:
                rc = stop.code
    finally:
        output.set_process_level(prior)
        output._process_reporter.stream = None
        output._process_reporter.err_stream = None
    if rc is None or rc is True:
        rc = 0
    elif rc is False:
        rc = 1
    return rc, buf.getvalue()


def _fill(root, leave_free):
    """Fill ROOT's filesystem until exactly LEAVE_FREE bytes are free."""
    with open(Path(root) / "ballast", "wb") as ballast:
        remaining = shutil.disk_usage(root).free - leave_free
        while remaining > 0:
            remaining -= ballast.write(bytes(min(remaining, MIB)))
    return shutil.disk_usage(root).free


def scenario(command, leave, scratch):
    """COMMAND (reinstall or upgrade) of the installed build 1 on a tmpfs root
    of TMPFS_MIB, LEAVE bytes free before it starts ("short": less than the
    files take; "fit": exactly what the measure asks). Run as the root of a
    user and mount namespace of its own."""
    import pkm.cli as cli
    scratch = Path(scratch)
    archives = scratch / "archives"
    archives.mkdir()
    one = _many_small(archives / f"{NAME}-1.0-1.igos.tar.gz", 1, big=BIG)
    two = _many_small(archives / f"{NAME}-1.0-2.igos.tar.gz", 2, big=BIG)
    root = scratch / "root"
    root.mkdir()
    subprocess.run([MOUNT, "-t", "tmpfs", "-o", f"size={TMPFS_MIB}m", "roomcase", str(root)],
                   check=True, capture_output=True, text=True)
    try:
        (root / "usr/share").mkdir(parents=True)
        cli.set_install_root(root)
        Path(rootpaths.db_path(root)).parent.mkdir(parents=True, exist_ok=True)
        db = PackageDB(rootpaths.db_path(root), root=str(root))
        try:
            ok, msg = PackageInstaller(db, root=str(root)).install(
                NAME, archive_path=str(one), expected_sha256=_sha(one))
            if not ok:
                return {"setup": msg}
            cache = cli.repo_pkg_cache()
            cache.mkdir(parents=True, exist_ok=True)
            cached = {r: Path(shutil.copy2(a, cache / a.name)) for r, a in ((1, one), (2, two))}
            block = os.statvfs(root).f_frsize
            header = SMALL * EACH + BIG
            taken = SMALL * _blocks(EACH, block) + _blocks(BIG, block)
            # to unpack and for the files, a tenth on both, less what the
            # removal frees: what install() asks once the removal is done
            ask = int((taken + taken) * 1.1) - taken
            # an upgrade keeps a rollback copy of the installed build's
            # archive before its check: exactly what the check asks, then
            kept = _blocks(one.stat().st_size, block) if command == "upgrade" else 0
            free = _fill(root, ask + kept if leave == "fit" else taken - 4 * MIB)
            before = _files(root)
            release = 1 if command == "reinstall" else 2
            typed, rc, said = _typed(command, db, _StoodInRepository(cached[release], release, header), root)
            after = _files(root)
            row = db.get_installed(NAME)
        finally:
            db.close()
        mounts = [line.split() for line in open("/proc/self/mounts", encoding="utf-8")]
        return {"typed": typed, "exit": rc, "said": said, "block": block, "header": header,
                "taken": taken, "ask": ask, "free_before": free,
                "free_after": shutil.disk_usage(root).free,
                "filesystem": [m[2] for m in mounts if m[1] == str(root)],
                "row": None if row is None else [row["version"], row["release"]],
                "files_before": len(before), "files_after": len(after),
                "kept": sum(1 for path, seen in before.items() if after.get(path) == seen),
                "unchanged": before == after,
                "same_bytes": {k: v[2] for k, v in before.items()} == {k: v[2] for k, v in after.items()}}
    finally:
        subprocess.run([UMOUNT, str(root)], check=False, capture_output=True)


def _typed(command, db, repository, root):
    """The command a person types (reinstall or upgrade, of NAME), run as its
    subcommand runs it: what was typed, its exit status and what it said."""
    import pkm.cli as cli
    if command.startswith("reinstall"):
        args = argparse.Namespace(packages=[NAME], allow_downgrade=False, assume_yes=True,
                                  quiet=False, verbose=False, staging_dir=None)
        return (f"pkm reinstall {NAME}",) + _run(cli.cmd_reinstall, db, args, repository, root)
    args = argparse.Namespace(
        packages=[NAME], upgrade_all=False, allow_downgrade=False, ignore_holds=False,
        upgrade_security_only=False, upgrade_allow_kernel_replace=False, upgrade_yes=True,
        upgrade_dry_run=False, quiet=False, verbose=False, archive=None,
        archive_trust="strict", staging_dir=None)
    return (f"pkm upgrade {NAME} --yes",) + _run(cli.cmd_upgrade, db, args, repository, root)


def linked_scenario(command, leave, scratch):
    """COMMAND (reinstall-links or upgrade-links) of the installed build 1, one
    file and LINKS_NS hard links to it, on a tmpfs root of LINKED_TMPFS_MIB:
    SHORT_MIB free before it starts ("short": less than the install asks, its
    removal counted once) or exactly what the measure asks ("fit"). Run as
    the root of a user and mount namespace of its own."""
    import pkm.cli as cli
    first, second = LINKED[(command, leave)]
    scratch = Path(scratch)
    archives = scratch / "archives"
    archives.mkdir()
    one = _linked(archives / f"{NAME}-1.0-1.igos.tar.gz", 1, first * MIB, LINKS_NS, alias=False)
    two = _linked(archives / f"{NAME}-1.0-2.igos.tar.gz", 2, second * MIB, LINKS_NS, alias=False)
    root = scratch / "root"
    root.mkdir()
    subprocess.run([MOUNT, "-t", "tmpfs", "-o", f"size={LINKED_TMPFS_MIB}m", "linkcase", str(root)],
                   check=True, capture_output=True, text=True)
    try:
        (root / "usr/share").mkdir(parents=True)
        cli.set_install_root(root)
        Path(rootpaths.db_path(root)).parent.mkdir(parents=True, exist_ok=True)
        db = PackageDB(rootpaths.db_path(root), root=str(root))
        try:
            ok, msg = PackageInstaller(db, root=str(root)).install(
                NAME, archive_path=str(one), expected_sha256=_sha(one))
            if not ok:
                return {"setup": msg}
            cache = cli.repo_pkg_cache()
            cache.mkdir(parents=True, exist_ok=True)
            cached = {r: Path(shutil.copy2(a, cache / a.name)) for r, a in ((1, one), (2, two))}
            block = os.statvfs(root).f_frsize
            installed = os.lstat(root / "usr/share" / NAME / "one")
            freed = installed.st_blocks * 512          # the file, once
            # the new build's file in whole blocks and each link's entry
            # (at least one block), to unpack and for the files, a tenth on
            # both, less what the removal frees
            taken = _blocks(second * MIB, block) + LINKS_NS * _blocks(0, block)
            ask = max(int((taken + taken) * 1.1) - freed, 0)
            free = _fill(root, ask if leave == "fit" else SHORT_MIB * MIB)
            before = _files(root)
            release = 1 if command.startswith("reinstall") else 2
            header = (first if release == 1 else second) * MIB * (LINKS_NS + 1)
            typed, rc, said = _typed(command, db, _StoodInRepository(cached[release], release, header), root)
            after = _files(root)
            row = db.get_installed(NAME)
        finally:
            db.close()
        mounts = [line.split() for line in open("/proc/self/mounts", encoding="utf-8")]
        return {"typed": typed, "exit": rc, "said": said, "block": block, "links": installed.st_nlink,
                "freed": freed, "taken": taken, "ask": ask, "free_before": free,
                "free_after": shutil.disk_usage(root).free,
                "filesystem": [m[2] for m in mounts if m[1] == str(root)],
                "row": None if row is None else [row["version"], row["release"]],
                "files_before": len(before), "files_after": len(after),
                "kept": sum(1 for path, seen in before.items() if after.get(path) == seen),
                "unchanged": before == after,
                "same_bytes": {k: v[2] for k, v in before.items()} == {k: v[2] for k, v in after.items()}}
    finally:
        subprocess.run([UMOUNT, str(root)], check=False, capture_output=True)


_NS_REFUSAL = []


def _namespace_refusal():
    """Why this host cannot run a case in a user and mount namespace, or None
    when it can (measured once, by mounting a tmpfs in one)."""
    if not _NS_REFUSAL:
        if not (os.access(UNSHARE, os.X_OK) and os.access(MOUNT, os.X_OK)):
            _NS_REFUSAL.append(f"{UNSHARE} or {MOUNT} is not on this host")
        else:
            probe = tempfile.mkdtemp(prefix="pkm-room-ns-probe-")
            try:
                done = subprocess.run([UNSHARE, "-r", "-m", MOUNT, "-t", "tmpfs", "probe", probe],
                                      capture_output=True, text=True, stdin=subprocess.DEVNULL)
                _NS_REFUSAL.append(None if done.returncode == 0 else
                                   f"unshare -r -m refused a tmpfs mount: rc {done.returncode} "
                                   f"{(done.stdout + done.stderr).strip()}")
            finally:
                shutil.rmtree(probe, ignore_errors=True)
    return _NS_REFUSAL[0]


def run_in_namespace(command, leave):
    """One scenario, as the root of a user and mount namespace of its own;
    its findings as a dict."""
    scratch = tempfile.mkdtemp(prefix=f"pkm-room-{command}-{leave}-")
    try:
        done = subprocess.run(
            [UNSHARE, "-r", "-m", sys.executable, "-I", "-B", __file__, command, leave, scratch],
            capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=900)
        if done.returncode != 0:
            raise AssertionError(f"scenario {command} {leave} failed:\n{done.stdout}\n{done.stderr}")
        return json.loads(done.stdout.strip().splitlines()[-1])
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


class _NamespaceCase(unittest.TestCase):

    def run_scenario(self, command, leave):
        refusal = _namespace_refusal()
        if refusal:
            self.skipTest(refusal)
        found = run_in_namespace(command, leave)
        self.assertNotIn("setup", found, found.get("setup"))
        self.assertEqual(found["filesystem"], ["tmpfs"], "the root is not on its own tmpfs")
        self.assertGreater(found["taken"], int(found["header"] * 1.1),
                           "the files do not take more than the header's size and a tenth")
        return found

    def assertRefusedBeforeTheRemoval(self, found):
        exchange = f"$ {found['typed']}\n{found['said']}"
        self.assertNotEqual(found["exit"], 0, exchange)
        self.assertTrue(found["unchanged"],
                        f"the installed build changed: {found['kept']} of its "
                        f"{found['files_before']} files stand as they were, "
                        f"{found['files_after']} stand at all:\n{exchange}")
        self.assertEqual(found["row"], ["1.0", 1], exchange)
        flat = " ".join(found["said"].split())
        # What is free when the check runs is what was left less what the
        # command itself wrote first (an upgrade keeps its rollback copy).
        for part in (f"{NAME} needs {human_size(found['ask'])}", "is free there", "short",
                     "Free that much there", "Nothing was removed"):
            self.assertIn(part, flat, exchange)


class AReinstallOrAnUpgradeNeverRemovesWhatItCannotPutBack(_NamespaceCase):

    def test_a_reinstall_refuses_before_it_removes_where_the_files_blocks_do_not_fit(self):
        self.assertRefusedBeforeTheRemoval(self.run_scenario("reinstall", "short"))

    def test_an_upgrade_refuses_before_it_removes_where_the_files_blocks_do_not_fit(self):
        self.assertRefusedBeforeTheRemoval(self.run_scenario("upgrade", "short"))

    def test_a_reinstall_with_exactly_the_room_it_is_asked_for_still_installs(self):
        found = self.run_scenario("reinstall", "fit")
        exchange = f"$ {found['typed']}\n{found['said']}"
        self.assertEqual(found["free_before"], found["ask"], "the filesystem was not filled exactly")
        self.assertEqual(found["exit"], 0, exchange)
        self.assertEqual(found["row"], ["1.0", 1], exchange)
        self.assertEqual(found["files_after"], found["files_before"], exchange)
        self.assertTrue(found["same_bytes"], exchange)

    def test_an_upgrade_with_exactly_the_room_it_is_asked_for_still_installs(self):
        found = self.run_scenario("upgrade", "fit")
        exchange = f"$ {found['typed']}\n{found['said']}"
        self.assertEqual(found["exit"], 0, exchange)
        self.assertEqual(found["row"], ["1.0", 2], exchange)
        self.assertEqual(found["files_after"], found["files_before"], exchange)


class AReinstallOrAnUpgradeCountsAFileWithHardLinksOnce(_NamespaceCase):
    """One file of a package and its hard links: the room before the removal
    takes off the file once, so a command that cannot put the package back
    is refused before it removes it."""

    def run_linked(self, command, leave):
        refusal = _namespace_refusal()
        if refusal:
            self.skipTest(refusal)
        found = run_in_namespace(command, leave)
        self.assertNotIn("setup", found, found.get("setup"))
        self.assertEqual(found["filesystem"], ["tmpfs"], "the root is not on its own tmpfs")
        self.assertEqual(found["links"], LINKS_NS + 1, "the extract did not land the hard links as links")
        return found

    def test_a_reinstall_of_a_file_with_hard_links_refuses_before_it_removes_where_it_does_not_fit(self):
        self.assertRefusedBeforeTheRemoval(self.run_linked("reinstall-links", "short"))

    def test_an_upgrade_of_a_file_with_hard_links_refuses_before_it_removes_where_it_does_not_fit(self):
        self.assertRefusedBeforeTheRemoval(self.run_linked("upgrade-links", "short"))

    def test_a_reinstall_of_a_file_with_hard_links_and_exactly_the_room_it_is_asked_for_installs(self):
        found = self.run_linked("reinstall-links", "fit")
        exchange = f"$ {found['typed']}\n{found['said']}"
        self.assertEqual(found["free_before"], found["ask"], "the filesystem was not filled exactly")
        self.assertEqual(found["exit"], 0, exchange)
        self.assertEqual(found["row"], ["1.0", 1], exchange)
        self.assertEqual(found["files_after"], found["files_before"], exchange)
        self.assertTrue(found["same_bytes"], exchange)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] in ("reinstall", "upgrade"):
        print(json.dumps(scenario(sys.argv[1], sys.argv[2], sys.argv[3]), default=str))
        sys.exit(0)
    if len(sys.argv) == 4 and sys.argv[1] in ("reinstall-links", "upgrade-links"):
        print(json.dumps(linked_scenario(sys.argv[1], sys.argv[2], sys.argv[3]), default=str))
        sys.exit(0)
    unittest.main()
