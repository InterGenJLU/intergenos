# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A kernel update that worked is not reported as one that failed.

WHAT A PERSON MET. An updated machine keeps the previous kernel's module tree
beside the new one. Both kernel packages end their install by rebuilding the
module index, and that step counted the trees under /usr/lib/modules, found two
and refused: `FATAL: 2 staged module trees`. The package manager then said the
install did not finish and marked both packages DEGRADED, although the new kernel
was installed, indexed and booted. Every update from R001.3 to R001.4 met it.

The step now reads its module tree out of the package's own installed record,
which the package manager writes before it runs the step. The version alone would
not do: R001.3 to R001.4 moved 6.18.51-igos-10 to 6.18.51-igos-11, the same
version. Nor would the package's own release: linux-kernel-pass2 has one of its
own, and its module tree carries linux-kernel's.

These cases run the real sealer over the real recipes and the real installer over
the archives, on a scratch root. Only depmod is a stand-in, which records what it
was asked to index.
"""

import os
import shutil
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO_ROOT))
sys.path.insert(0, str(_REPO_ROOT / "igos-build"))

import hookseal  # noqa: E402
import pkm.hooks as hooks_mod  # noqa: E402
from pkm.database import PackageDB  # noqa: E402
from pkm.installer import PackageInstaller  # noqa: E402

KERNELS = ("linux-kernel", "linux-kernel-pass2")
# (what the machine had, what the update brings): the version moves, as R001.5's
# kernel does; the release alone moves, as R001.4's did.
UPDATES = (("6.18.51-igos-11", "6.18.60-igos-17"),
           ("6.18.51-igos-10", "6.18.51-igos-11"))


class AKernelUpdate(unittest.TestCase):

    def machine(self):
        """A scratch root with its own package database and a recording depmod."""
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        root = tmp / "root"
        root.mkdir()
        db = PackageDB(tmp / "t.db", root=str(root))
        self.addCleanup(db.close)
        calls = tmp / "depmod-calls"
        calls.touch()
        stub = tmp / "bin" / "depmod"
        stub.parent.mkdir()
        stub.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{calls}"\n')
        stub.chmod(0o755)
        for patch in (mock.patch.object(hooks_mod, "DEPMOD", str(stub)),
                      mock.patch.dict(os.environ, {
                          "PATH": f"{stub.parent}:{os.environ['PATH']}"})):
            patch.start()
            self.addCleanup(patch.stop)
        return tmp, root, db, calls

    def update(self, kernel, trees, new, payload):
        """Install `kernel` `new` with `payload` where `trees` already stand."""
        tmp, root, db, calls = self.machine()
        for tree in trees:
            (root / "usr/lib/modules" / tree).mkdir(parents=True)
        staging = tmp / "staging"
        for rel in payload:
            target = staging / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"{rel}\n")
        version = new.split("-igos-")[0]
        recipe = _REPO_ROOT / "packages/core" / kernel / "build.sh"
        self.assertEqual(
            hookseal.seal_into_staging(staging, recipe, kernel, version),
            ["post_install"])
        # A release that is not the kernel's, as linux-kernel-pass2's is not.
        (staging / ".PKGINFO").write_text(
            f"pkgname = {kernel}\npkgver = {version}\npkgrel = 99\n")
        archive = tmp / f"{kernel}-{version}-99.igos.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(staging, arcname=".")
        ok, said = PackageInstaller(db, root=str(root)).install(
            kernel, archive_path=str(archive))
        return ok, said, db.get_installed(kernel), root, calls.read_text().splitlines()

    def test_an_update_beside_the_previous_kernel_finishes(self):
        for kernel in KERNELS:
            for before, after in UPDATES:
                with self.subTest(kernel=kernel, before=before, after=after):
                    ok, said, row, root, calls = self.update(
                        kernel, [before], after,
                        [f"boot/vmlinuz-{after}",
                         f"usr/lib/modules/{after}/modules.order"])
                    self.assertTrue(ok, said)
                    self.assertFalse(row["degraded"], row["degraded"])
                    # The package's own step, for the tree it brought; the
                    # package manager's own depmod step adds -a.
                    self.assertIn(f"-b {root} {after}", calls)
                    self.assertEqual([c for c in calls if before in c], [])

    def test_two_trees_and_a_record_that_names_neither_are_refused(self):
        """Guessing would index a kernel that is not the one just installed."""
        for kernel in KERNELS:
            before, after = UPDATES[0]
            with self.subTest(kernel=kernel):
                ok, said, row, _root, calls = self.update(
                    kernel, [before, after], after, [f"boot/vmlinuz-{after}"])
                self.assertFalse(ok, said)
                self.assertIn("refusing to guess", " ".join(said.split()))
                self.assertTrue(row["degraded"])
                self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
