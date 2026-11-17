#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An archive holds no regular file with no directory part (the root-member gate).

A recipe kept a drop-in at the top of its files/ overlay. The builder deploys
that overlay rooted at /, so the sealed archive carried a second copy of the
drop-in at /<name>, beside the one its install step put in place. pkm's
remover refuses every single-segment path, so no upgrade ever takes such a
file off an installed machine.

The gate refuses the archive at the seal point both Python flows share
(igos-build/tracker.py _refuse_root_member_files, which reads the sealed
archive) and, in the bash builder, before its tar step
(scripts/pkg-functions.sh pkg_archive).

RED/GREEN: without the gate a root-level regular file seals and the bash
function does not exist; with it both refuse, while the archive's own
metadata member, a top-level symlink and a top-level directory still pass.
"""

import importlib
import io
import logging
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO_ROOT))

from .factories import make_dependencies, make_package  # noqa: E402
_tracker_mod = importlib.import_module("igos-build.tracker")
PackageTracker = _tracker_mod.PackageTracker

PKG_FUNCTIONS = _REPO_ROOT / "scripts" / "pkg-functions.sh"
LOGGER = "test_root_member_gate"


def _make_pkg(tmp, name="rootpkg", version="1.0"):
    yml = Path(tmp) / f"{name}.package.yml"
    yml.write_text(f'name: {name}\nversion: "{version}"\n')
    return make_package(
        name=name, version=version, description="t", license="t",
        tier="desktop", iso_include=True,
        dependencies=make_dependencies(), template_path=yml,
    )


def _fixture(dest, root_file=False):
    """A staging tree as the builder leaves it before the archive: the
    archive's metadata member, a payload under usr/ and the merged-usr compat
    link; with root_file, the drop-in also sits at the top."""
    dropin = dest / "usr/lib/systemd/system/demo.service.d"
    dropin.mkdir(parents=True)
    (dropin / "10-x.conf").write_text("[Service]\n")
    (dest / "usr/bin").mkdir(parents=True)
    os.symlink("usr/bin", dest / "bin")
    (dest / ".PKGINFO").write_text("pkgname = rootpkg\n")
    if root_file:
        (dest / "10-x.conf").write_text("[Service]\n")


class TestTheTrackerRefusesARootFile(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.archives = Path(self.tmp) / "archives"
        self.archives.mkdir()
        self.staging = Path(self.tmp) / "stage"
        self.staging.mkdir()
        self.tracker = PackageTracker()
        self.tracker.logger = logging.getLogger(LOGGER)
        self.tracker.pkg_archives = self.archives

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _tar(self, members):
        path = Path(self.tmp) / "crafted.igos.tar.gz"
        with tarfile.open(path, "w:gz") as tf:
            for name, kind in members:
                info = tarfile.TarInfo(name)
                data = b""
                if kind == "dir":
                    info.type = tarfile.DIRTYPE
                elif kind == "sym":
                    info.type = tarfile.SYMTYPE
                    info.linkname = "usr/bin"
                else:
                    data = b"x"
                info.size = len(data)
                tf.addfile(info, io.BytesIO(data) if data else None)
        return path

    def test_a_regular_file_at_the_root_is_refused(self):
        _fixture(self.staging, root_file=True)
        pkg = _make_pkg(self.tmp)
        with self.assertLogs(LOGGER, level="ERROR") as cm:
            sealed = self.tracker.pkg_archive(pkg, self.staging)
        self.assertFalse(sealed)
        self.assertTrue(any("root-member gate" in m and "/10-x.conf" in m
                            for m in cm.output), cm.output)
        left = sorted(p.name for p in self.archives.iterdir())
        self.assertEqual(len(left), 1, left)
        self.assertTrue(left[0].endswith(".igos.tar.gz.failed"), left)

    def test_the_metadata_member_a_symlink_and_a_directory_pass(self):
        _fixture(self.staging)
        pkg = _make_pkg(self.tmp)
        self.assertTrue(self.tracker.pkg_archive(pkg, self.staging))

    def test_the_gate_reads_the_sealed_archive_both_flows_share(self):
        pkg = _make_pkg(self.tmp)
        destdir_flow = self._tar([
            ("./", "dir"), ("./.PKGINFO", "file"), ("./usr/", "dir"),
            ("./usr/x", "file"), ("./foo.conf", "file")])
        with self.assertLogs(LOGGER, level="ERROR"):
            self.assertFalse(
                self.tracker._refuse_root_member_files(pkg, destdir_flow))
        # The direct-install flow archives absolute paths with the leading
        # slash stripped, so a file it found at / is a bare name.
        direct_flow = self._tar([("./.PKGINFO", "file"), ("bar.conf", "file"),
                                 ("usr/lib/libbar.so.1", "file")])
        with self.assertLogs(LOGGER, level="ERROR"):
            self.assertFalse(
                self.tracker._refuse_root_member_files(pkg, direct_flow))
        clean = self._tar([
            ("./", "dir"), ("./.PKGINFO", "file"), ("./bin", "sym"),
            ("./usr/", "dir"), ("./usr/x", "file"),
            ("tmp/stage/usr/lib/liby.so.1", "file")])
        self.assertTrue(self.tracker._refuse_root_member_files(pkg, clean))


class TestTheBashTwin(unittest.TestCase):
    """The bash builder's pkg_archive, extracted from scripts/pkg-functions.sh
    and run as a real bash process on a PATH of coreutils and no python3 (the
    pre-python bootstrap window, the same harness shape as
    test_the_archive_name_carries_the_release.py)."""

    TOOLS = ("bash", "tar", "gzip", "du", "stat", "sed", "grep", "awk", "cut",
             "cat", "rm", "mkdir", "printf", "dirname", "basename", "sort")

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        for tool in self.TOOLS:
            found = shutil.which(tool)
            if found:
                (self.bin / tool).symlink_to(found)
        self.staging = self.tmp / "staging" / "demo-1.0"
        self.staging.mkdir(parents=True)
        self.archives = self.tmp / "archives"
        self.archives.mkdir()

    def tearDown(self):
        self.staging.chmod(0o755)
        self._tmp.cleanup()

    def _run(self):
        text = PKG_FUNCTIONS.read_text(encoding="utf-8")
        start = text.index("\npkg_archive() {\n") + 1
        body = text[start:text.index("\n}\n", start) + 3]
        script = self.tmp / "run.sh"
        script.write_text(
            "set +e\n"
            f'IGOS_PKG_STAGING="{self.tmp}/staging"\n'
            f'IGOS_PKG_ARCHIVES="{self.archives}"\n'
            f'IGOS_PKG_DB="{self.tmp}/db"\n'
            f'IGOS_LOGS="{self.tmp}/logs"\n'
            'pkg_log() { printf "%s\\n" "$*"; }\n'
            'pkg_error() { printf "%s\\n" "$*" >&2; }\n'
            + body + "pkg_archive demo 1.0 3\nexit $?\n")
        return subprocess.run([shutil.which("bash"), str(script)],
                              env={"PATH": str(self.bin)},
                              capture_output=True, text=True, timeout=60)

    def test_a_regular_file_at_the_root_is_refused(self):
        _fixture(self.staging, root_file=True)
        r = self._run()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("root-member gate", r.stderr)
        self.assertIn("/10-x.conf", r.stderr)
        self.assertEqual(list(self.archives.iterdir()), [])

    def test_the_metadata_member_a_symlink_and_a_directory_pass(self):
        _fixture(self.staging)
        r = self._run()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(sorted(p.name for p in self.archives.iterdir()),
                         ["demo-1.0-3.igos.tar.gz"])

    def test_a_top_that_cannot_be_listed_is_refused(self):
        _fixture(self.staging, root_file=True)
        self.staging.chmod(0o300)  # searchable, not readable: no listing
        r = self._run()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("cannot list", r.stderr)


class TestTheCauseInTheRecipes(unittest.TestCase):
    """The files/ overlay is deployed rooted at / (igos-build/builder.py
    overlay_package_files: cp -an files/. DESTDIR/), so a regular file kept
    at the top of files/ becomes a member at the archive root."""

    def test_no_recipe_overlay_holds_a_regular_file_at_its_top(self):
        overlays = sorted((_REPO_ROOT / "packages").glob("*/*/files"))
        self.assertTrue(overlays, "no files/ overlay found: the walk measured nothing")
        stray = [str(p.relative_to(_REPO_ROOT)) for d in overlays
                 for p in d.iterdir() if p.is_file() and not p.is_symlink()]
        self.assertEqual(stray, [])

    def test_modemmanager_ships_its_drop_in_once_at_its_unit(self):
        """The recipe's own install step, then the builder's overlay copy,
        the same command builder.py runs: one copy, at the unit's drop-in
        directory, mode 0644, and nothing at the top."""
        recipe = _REPO_ROOT / "packages/desktop/modemmanager"
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(
                ["bash", "-e", "-c",
                 'source "$1"; DESTDIR="$2"; install_activation_policy',
                 "modem-dropin-test", str(recipe / "build.sh"), d],
                check=True, capture_output=True, text=True)
            subprocess.run(["cp", "-an", f"{recipe / 'files'}/.", f"{d}/"],
                           check=True, capture_output=True, text=True)
            top = sorted(p.name for p in Path(d).iterdir()
                         if p.is_file() and not p.is_symlink())
            dropin = Path(d) / ("usr/lib/systemd/system/"
                                "ModemManager.service.d/10-dbus-activation.conf")
            mode = dropin.stat().st_mode & 0o7777
        self.assertEqual(top, [])
        self.assertEqual(mode, 0o644)


if __name__ == "__main__":
    unittest.main()
