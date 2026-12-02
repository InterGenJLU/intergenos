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


def _make_archive(path, release, payload=b"x" * 4096, stated_size=None, helper=False):
    """A minimal .igos.tar.gz; ``stated_size`` writes the header's size line."""
    pkginfo = (f"pkgname = {NAME}\npkgver = 1.0\npkgrel = {release}\n"
               f"pkgdesc = test package\n")
    if stated_size is not None:
        pkginfo += f"size = {stated_size}\n"
    members = {".PKGINFO": pkginfo.encode(), f"usr/share/{NAME}/payload": payload}
    if helper:
        members[f"usr/lib/intergen/eula-helpers/{HELPER}"] = b"#!/bin/sh\nexit 0\n"
    with tarfile.open(path, "w:gz") as tf:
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


if __name__ == "__main__":
    unittest.main()
