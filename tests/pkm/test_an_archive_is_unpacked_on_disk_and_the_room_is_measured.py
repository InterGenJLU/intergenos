#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""pkm unpacks an archive on disk, under the install root, and measures the
room before it unpacks or removes anything.

pkm unpacked every archive in the system's temporary directory. On a default
installation that is a memory-backed filesystem half the size of the machine's
memory, smaller than the larger packages: their install ended in "No space
left on device", and an upgrade of one removed the installed build and then
could unpack neither the new build nor the copy kept to restore the old one.

Now:

  1. the four places pkm makes a temporary directory (the private copy of an
     archive a person named, the payload check of that archive, the staging
     tree of an install, the license helper a package ships) are made under
     var/cache/pkm/staging of the install root, a directory of mode 0700;
  2. a staging directory that is not this account's own, or that another
     account can write to, is not used;
  3. before anything is unpacked, and before `pkm upgrade` or `pkm reinstall`
     removes the installed build, the room is measured against the size the
     archive unpacks to, and a shortfall is said with the package, the place,
     the need, what is free, and what to do.
"""
from __future__ import annotations

import io
import os
import stat
import sys
import tarfile
import tempfile
import unittest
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
from pkm.installer import PackageInstaller, archive_preflight, hold_named_archive  # noqa: E402

NAME = "widget"
HELPER = "widget-eula"
MIB = 1024 * 1024


def _make_archive(path, release, payload=b"x" * 4096, stated_size=None, helper=False,
                  header_size=None):
    """A minimal .igos.tar.gz. ``stated_size`` makes its payload that many
    zero bytes and writes the header's size line the same; ``header_size``
    writes the header's size line alone, whatever the payload holds."""
    pkginfo = (f"pkgname = {NAME}\npkgver = 1.0\npkgrel = {release}\n"
               f"pkgdesc = test package\n")
    if stated_size is not None:
        payload = bytes(stated_size)
        header_size = stated_size
    if header_size is not None:
        pkginfo += f"size = {header_size}\n"
    members = {".PKGINFO": pkginfo.encode(), f"usr/share/{NAME}/payload": payload}
    if helper:
        members[f"usr/lib/intergen/eula-helpers/{HELPER}"] = b"#!/bin/sh\nexit 0\n"
    with tarfile.open(path, "w:gz", compresslevel=1) as tf:
        for rel, data in members.items():
            info = tarfile.TarInfo(rel)
            info.size = len(data)
            info.mode = 0o644
            tf.addfile(info, io.BytesIO(data))
    return path


class _Case(unittest.TestCase):
    """A scratch root, and a system temporary directory that cannot be used:
    whatever still asks for the default temporary directory fails loudly."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="staging-on-disk-")
        self.tmp = Path(self._td.name)
        self.root = self.tmp / "root"
        (self.root / "usr/share").mkdir(parents=True)
        self.place = rootpaths.under(self.root, "var/cache/pkm/staging")
        self.db = PackageDB(self.tmp / "pkm.db", root=str(self.root))
        self.installer = PackageInstaller(self.db, root=str(self.root))
        self.archive = _make_archive(self.tmp / f"{NAME}-1.0-1.igos.tar.gz", 1)
        self._prior_tempdir = tempfile.tempdir
        tempfile.tempdir = str(self.tmp / "no-such-temporary-directory")

    def tearDown(self):
        tempfile.tempdir = self._prior_tempdir
        self.db.close()
        self._td.cleanup()

    def _staged_under_the_place(self, path):
        return Path(os.path.realpath(path)).parent == Path(os.path.realpath(self.place))


class TheFourPlacesAreUnderTheRootsStagingDirectory(_Case):

    def test_an_install_stages_there_and_leaves_it_empty(self):
        seen = []
        real = installer_module._safe_extract_tar

        def recording(archive_path, dest, *args, **kwargs):
            seen.append(Path(dest))
            return real(archive_path, dest, *args, **kwargs)

        with patch.object(installer_module, "_safe_extract_tar", recording):
            ok, msg = self.installer.install(NAME, archive_path=str(self.archive))
        self.assertTrue(ok, msg)
        # The same function then unpacks into the root itself; the staging
        # tree is the destination that is not the root.
        staged = [dest for dest in seen
                  if os.path.realpath(dest) != os.path.realpath(self.root)]
        self.assertEqual(len(staged), 1, seen)
        self.assertTrue(self._staged_under_the_place(staged[0]), seen)
        self.assertEqual(stat.S_IMODE(os.lstat(self.place).st_mode), 0o700)
        self.assertEqual(os.listdir(self.place), [], "the staging tree was left behind")
        self.assertTrue((self.root / "usr/share" / NAME / "payload").is_file())

    def test_the_private_copy_of_a_named_archive_is_made_there(self):
        held = hold_named_archive(str(self.archive), root=str(self.root))
        try:
            self.assertTrue(self._staged_under_the_place(held.directory), held.directory)
        finally:
            held.release()
        self.assertEqual(os.listdir(self.place), [])

    def test_the_payload_check_of_a_named_archive_unpacks_there(self):
        seen = []
        real = installer_module._safe_extract_tar

        def recording(archive_path, dest, *args, **kwargs):
            seen.append(Path(dest))
            return real(archive_path, dest, *args, **kwargs)

        with patch.object(installer_module, "_safe_extract_tar", recording):
            meta, refusal = archive_preflight(NAME, self.archive, root=str(self.root),
                                              check_payload=True)
        self.assertIsNone(refusal)
        self.assertEqual(meta.get("name"), NAME)
        self.assertEqual(len(seen), 1, seen)
        self.assertTrue(self._staged_under_the_place(seen[0]), seen)
        self.assertEqual(os.listdir(self.place), [])

    def test_the_license_helper_a_package_ships_is_unpacked_there(self):
        archive = _make_archive(self.tmp / f"{NAME}-1.0-2.igos.tar.gz", 2, helper=True)
        directory, helper = self.installer._extract_eula_helper_from_archive(archive, HELPER)
        self.assertIsNotNone(directory, "the helper was not unpacked")
        self.assertTrue(self._staged_under_the_place(directory), directory)
        self.assertTrue(Path(helper).is_file())


class AStagingDirectoryOthersCanChangeIsNotUsed(_Case):
    """Run by an ordinary account, pkm falls back to the system's temporary
    directory (a dry run, a test); run by root it refuses and says why."""

    def _expect_not_used(self):
        tempfile.tempdir = str(self.tmp)
        if os.geteuid() == 0:
            with self.assertRaises(installer_module.StagingRefused) as caught:
                installer_module.staging_place(str(self.root))
            self.assertIn(str(self.place), str(caught.exception))
        else:
            self.assertEqual(Path(installer_module.staging_place(str(self.root))), self.tmp)

    def test_a_directory_another_account_can_write_to(self):
        self.place.mkdir(parents=True)
        os.chmod(self.place, 0o777)
        self._expect_not_used()

    def test_a_symbolic_link_standing_where_the_directory_belongs(self):
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        self.place.parent.mkdir(parents=True)
        os.symlink(elsewhere, self.place)
        self._expect_not_used()
        self.assertEqual(os.listdir(elsewhere), [])

    def test_the_directory_pkm_makes_is_private(self):
        place = Path(installer_module.staging_place(str(self.root)))
        self.assertEqual(place, self.place)
        self.assertEqual(stat.S_IMODE(os.lstat(place).st_mode), 0o700)


class ADirectoryAPersonNamed(_Case):
    """--staging-dir: used where nobody else can change it, or what is above it."""

    def setUp(self):
        super().setUp()
        self.named = self.tmp / "named"
        self.named.mkdir()
        self.addCleanup(installer_module.set_staging_dir, None)

    def test_the_option_is_read_ahead_of_the_command(self):
        from pkm import cli
        args = cli.build_parser().parse_args(
            ["--staging-dir", "/somewhere", "install", NAME])
        self.assertEqual(args.staging_dir, "/somewhere")

    def test_an_install_stages_in_it(self):
        installer_module.set_staging_dir(self.named)
        seen = []
        real = installer_module._safe_extract_tar

        def recording(archive_path, dest, *args, **kwargs):
            seen.append(Path(dest))
            return real(archive_path, dest, *args, **kwargs)

        with patch.object(installer_module, "_safe_extract_tar", recording):
            ok, msg = self.installer.install(NAME, archive_path=str(self.archive))
        self.assertTrue(ok, msg)
        staged = [Path(os.path.realpath(dest)).parent for dest in seen
                  if os.path.realpath(dest) != os.path.realpath(self.root)]
        self.assertEqual(staged, [Path(os.path.realpath(self.named))])
        self.assertFalse(self.place.exists(),
                         "the default place was made although another was named")
        self.assertEqual(os.listdir(self.named), [])

    def test_one_another_account_can_write_to_is_refused(self):
        os.chmod(self.named, 0o775)
        installer_module.set_staging_dir(self.named)
        with self.assertRaises(installer_module.StagingRefused) as caught:
            installer_module.staging_place(str(self.root))
        self.assertIn(str(self.named), str(caught.exception))
        ok, msg = self.installer.install(NAME, archive_path=str(self.archive))
        self.assertFalse(ok)
        self.assertIn("Nothing was changed", msg)
        self.assertIsNone(self.db.get_installed(NAME))
        self.assertEqual(os.listdir(self.named), [])

    def test_one_under_a_directory_another_account_can_write_to_is_refused(self):
        loose = self.tmp / "loose"
        loose.mkdir()
        os.chmod(loose, 0o777)
        inner = loose / "inner"
        inner.mkdir()
        installer_module.set_staging_dir(inner)
        with self.assertRaises(installer_module.StagingRefused) as caught:
            installer_module.staging_place(str(self.root))
        self.assertIn(f"{os.path.realpath(loose)} is not a directory", str(caught.exception))

    def test_a_shared_directory_above_it_is_accepted_where_it_is_sticky(self):
        shared = self.tmp / "shared"
        shared.mkdir()
        os.chmod(shared, 0o1777)
        inner = shared / "inner"
        inner.mkdir()
        installer_module.set_staging_dir(inner)
        self.assertEqual(Path(installer_module.staging_place(str(self.root))),
                         Path(os.path.realpath(inner)))


class TheRoomIsMeasuredBeforeAnythingIsUnpackedOrRemoved(_Case):

    def _free(self, staging_free, root_free=None, one_filesystem=True):
        """Stand in what is free at the staging place and under the root."""
        def free(path):
            under_place = os.path.realpath(path).startswith(os.path.realpath(self.place))
            return staging_free if under_place or root_free is None else root_free

        def device(path):
            under_place = os.path.realpath(path).startswith(os.path.realpath(self.place))
            return 1 if one_filesystem or under_place else 2

        return (patch.object(installer_module, "_free_bytes", free),
                patch.object(installer_module, "_device", device))

    def test_the_size_is_the_files_blocks_not_the_headers(self):
        archive = _make_archive(self.tmp / "stated.igos.tar.gz", 3, payload=b"y" * 9000,
                                header_size=100)
        sizes = installer_module._entry_sizes(archive)
        self.assertEqual(sizes, [9000])
        self.assertEqual(installer_module.unpacked_size(sizes, 4096), 3 * 4096)

    def test_every_entry_takes_whole_blocks_and_at_least_one(self):
        self.assertEqual(installer_module.unpacked_size([0, 0, 1, 4096, 4097], 4096),
                         (1 + 1 + 1 + 1 + 2) * 4096)
        self.assertEqual(installer_module.unpacked_size([9000], 1), 9000)

    def test_room_enough_is_no_refusal(self):
        archive = _make_archive(self.tmp / "fits.igos.tar.gz", 3, stated_size=5 * MIB)
        free, device = self._free(100 * MIB)
        with free, device:
            self.assertIsNone(installer_module.staging_space_refusal(
                NAME, archive, root=str(self.root)))

    def test_a_shortfall_names_the_package_the_place_the_need_and_the_way_out(self):
        archive = _make_archive(self.tmp / "short.igos.tar.gz", 3, stated_size=50 * MIB)
        free, device = self._free(70 * MIB)
        with free, device:
            said = installer_module.staging_space_refusal(NAME, archive, root=str(self.root))
        self.assertIsNotNone(said)
        flat = " ".join(said.split())
        for part in (NAME, str(self.place), "110 MiB", "50 MiB to unpack", "50 MiB for its files",
                     "70 MiB is free", "40 MiB short", "--staging-dir"):
            self.assertIn(part, flat)

    def test_another_disk_is_not_offered_where_the_files_themselves_do_not_fit(self):
        archive = _make_archive(self.tmp / "short.igos.tar.gz", 3, stated_size=50 * MIB)
        free, device = self._free(30 * MIB)
        with free, device:
            said = installer_module.staging_space_refusal(NAME, archive, root=str(self.root))
        flat = " ".join(said.split())
        self.assertIn("80 MiB short", flat)
        self.assertIn("try again", flat)
        self.assertNotIn("--staging-dir", flat)

    def test_on_another_filesystem_only_the_unpacking_is_asked_of_the_staging_place(self):
        archive = _make_archive(self.tmp / "split.igos.tar.gz", 3, stated_size=50 * MIB)
        free, device = self._free(60 * MIB, root_free=60 * MIB, one_filesystem=False)
        with free, device:
            self.assertIsNone(installer_module.staging_space_refusal(
                NAME, archive, root=str(self.root)))
        free, device = self._free(60 * MIB, root_free=20 * MIB, one_filesystem=False)
        with free, device:
            said = installer_module.staging_space_refusal(NAME, archive, root=str(self.root))
        flat = " ".join(said.split())
        self.assertIn(f"under {self.root}", flat)
        self.assertIn("20 MiB is free", flat)
        self.assertNotIn("--staging-dir", flat)

    def test_an_install_refuses_before_it_unpacks(self):
        archive = _make_archive(self.tmp / f"{NAME}-1.0-3.igos.tar.gz", 3, stated_size=50 * MIB)
        free, device = self._free(30 * MIB)
        with free, device, patch.object(installer_module, "_safe_extract_tar") as extract:
            ok, msg = self.installer.install(NAME, archive_path=str(archive))
        self.assertFalse(ok)
        self.assertIn("80 MiB short", " ".join(msg.split()))
        extract.assert_not_called()
        self.assertEqual(os.listdir(self.place), [])
        self.assertIsNone(self.db.get_installed(NAME))

    def test_the_payload_check_refuses_before_it_unpacks(self):
        archive = _make_archive(self.tmp / f"{NAME}-1.0-3.igos.tar.gz", 3, stated_size=50 * MIB)
        free, device = self._free(30 * MIB)
        with free, device, patch.object(installer_module, "_safe_extract_tar") as extract:
            _meta, refusal = archive_preflight(NAME, archive, root=str(self.root),
                                               check_payload=True)
        # Only the unpacking is asked of the staging place here: 50 MiB and a
        # tenth. The files' own room is measured where the install is decided.
        self.assertIn("25 MiB short", " ".join((refusal or "").split()))
        extract.assert_not_called()

    def test_the_private_copy_of_a_named_archive_is_refused_where_it_has_no_room(self):
        free, device = self._free(100)
        with free, device, self.assertRaises(installer_module.NamedArchiveRefused) as caught:
            hold_named_archive(str(self.archive), root=str(self.root))
        flat = " ".join(str(caught.exception).split())
        for part in (str(self.place), "100 B is free", "Nothing was changed", "--staging-dir"):
            self.assertIn(part, flat)
        self.assertEqual(os.listdir(self.place), [])

    def test_the_check_ahead_of_a_removal_counts_what_the_removal_frees(self):
        old = _make_archive(self.tmp / f"{NAME}-1.0-1.igos.tar.gz", 1, payload=b"o" * (2 * MIB))
        ok, msg = self.installer.install(NAME, archive_path=str(old))
        self.assertTrue(ok, msg)
        new = _make_archive(self.tmp / f"{NAME}-1.0-2.igos.tar.gz", 2, stated_size=10 * MIB)
        # 10 to unpack and 10 for the files, less the 2 the removal frees, and
        # a tenth: 19.8 MiB. 20 is enough only because the 2 are counted.
        free, device = self._free(20 * MIB)
        with free, device:
            self.assertIsNone(self.installer.refusal_before_replacing(
                NAME, new, replacing=NAME))
        free, device = self._free(19 * MIB)
        with free, device:
            said = self.installer.refusal_before_replacing(NAME, new, replacing=NAME)
        self.assertIn("short", said or "")
        self.assertTrue((self.root / "usr/share" / NAME / "payload").is_file())


class WhatAStoppedInstallLeftUnpackedIsRemoved(_Case):
    """A pkm that is stopped leaves its staging tree on the disk, where
    nothing removes it at a restart. The next command that changes the system
    empties the root's own staging directory, under its exclusive lock."""

    def _left_behind(self):
        os.makedirs(self.place, mode=0o700)
        tree = Path(self.place) / f"pkm-{NAME}-abc123" / "usr/share" / NAME
        tree.mkdir(parents=True)
        (tree / "payload").write_bytes(b"x" * 4096)
        (Path(self.place) / "pkm-named-archive-xyz").write_bytes(b"y" * 1024)

    def test_a_tree_and_a_file_left_there_go_and_their_size_is_counted(self):
        self._left_behind()
        # what their removal returns: the blocks the filesystem gave them
        held = sum(os.lstat(path).st_blocks * 512 for path in (
            Path(self.place) / f"pkm-{NAME}-abc123" / "usr/share" / NAME / "payload",
            Path(self.place) / "pkm-named-archive-xyz"))
        self.assertEqual(
            installer_module.empty_the_staging_place(self.root), (2, held))
        self.assertEqual(os.listdir(self.place), [])
        self.assertEqual(stat.S_IMODE(os.lstat(self.place).st_mode), 0o700)

    def test_nothing_is_made_where_there_is_no_staging_place(self):
        self.assertEqual(
            installer_module.empty_the_staging_place(self.root), (0, 0))
        self.assertFalse(os.path.lexists(self.place))

    def test_a_link_left_there_is_removed_and_what_it_names_is_not(self):
        os.makedirs(self.place, mode=0o700)
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "kept").write_text("kept\n")
        os.symlink(outside, Path(self.place) / "pkm-link")
        removed, _held = installer_module.empty_the_staging_place(self.root)
        self.assertEqual(removed, 1)
        self.assertEqual(os.listdir(self.place), [])
        self.assertTrue((outside / "kept").is_file())

    def test_a_place_another_account_can_write_to_is_left_as_it_is(self):
        self._left_behind()
        os.chmod(self.place, 0o777)
        self.assertEqual(
            installer_module.empty_the_staging_place(self.root), (0, 0))
        self.assertEqual(len(os.listdir(self.place)), 2)

    def test_a_directory_a_person_named_is_not_emptied(self):
        named = self.tmp / "named"
        (named / f"pkm-{NAME}-abc123").mkdir(parents=True)
        installer_module.set_staging_dir(named)
        self.addCleanup(installer_module.set_staging_dir, None)
        self.assertEqual(
            installer_module.empty_the_staging_place(self.root), (0, 0))
        self.assertTrue((named / f"pkm-{NAME}-abc123").is_dir())


if __name__ == "__main__":
    unittest.main()
