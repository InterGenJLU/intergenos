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

The gate reads each member as pkm's extract lands it. A hard link at the
root passed the first gate, which tested isreg() alone, though the extract
lands one that names a regular file as a regular file; so did a file whose
name reaches the root through `.` or `..` segments (././x, usr/../x, x/.).
test_the_gate_holds_to_what_the_extract_lands runs pkm's own deploy
extract (pkm/installer.py _safe_extract_tar) on every tar member type at
the root, on a bare root and on one with the merged-usr links, reads back
what it landed, and holds the gate to it: a member it lands as a file is
refused. RED/GREEN: the hard-link and respelled rows pass the first gate and
are refused now; every other row is refused, or passes, at both.
"""

import importlib
import io
import logging
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO_ROOT))

from .factories import make_dependencies, make_package  # noqa: E402
_tracker_mod = importlib.import_module("igos-build.tracker")
PackageTracker = _tracker_mod.PackageTracker
_installer = importlib.import_module("pkm.installer")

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


def _archive(path, members):
    """A GNU-format archive (GNU tar's own) of the root entry, the metadata
    member, ./usr/ and ``members``: (name, tar type, link name, data)."""
    head = [("./", tarfile.DIRTYPE, "", b""),
            ("./.PKGINFO", tarfile.REGTYPE, "", b"pkgname = rootpkg\n"),
            ("./usr/", tarfile.DIRTYPE, "", b"")]
    with tarfile.open(path, "w:gz", format=tarfile.GNU_FORMAT) as tf:
        for name, kind, link, data in head + list(members):
            info = tarfile.TarInfo(name)
            info.type = kind
            info.linkname = link
            info.mode = 0o755 if kind == tarfile.DIRTYPE else 0o644
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data) if data else None)
    return path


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

    def test_a_hard_link_at_the_root_is_named_in_the_refusal(self):
        pkg = _make_pkg(self.tmp)
        archive = _archive(Path(self.tmp) / "hardlink.igos.tar.gz", [
            ("./usr/x", tarfile.REGTYPE, "", b"x"),
            ("./foo", tarfile.LNKTYPE, "./usr/x", b"")])
        with self.assertLogs(LOGGER, level="ERROR") as cm:
            self.assertFalse(
                self.tracker._refuse_root_member_files(pkg, archive))
        self.assertTrue(any("/foo (a hard link to ./usr/x)" in m
                            for m in cm.output), cm.output)

    def test_a_hard_link_beneath_the_root_passes(self):
        """A second name of a file inside a directory is ordinary payload
        (tar writes one for every file with more than one name)."""
        pkg = _make_pkg(self.tmp)
        archive = _archive(Path(self.tmp) / "deep.igos.tar.gz", [
            ("./usr/x", tarfile.REGTYPE, "", b"x"),
            ("./usr/y", tarfile.LNKTYPE, "./usr/x", b"")])
        self.assertTrue(self.tracker._refuse_root_member_files(pkg, archive))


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

    def test_a_hard_link_at_the_root_is_refused(self):
        """On disk a hard link is a regular file with a second name, so the
        twin's -f test refuses it before tar writes either name."""
        _fixture(self.staging)
        dropin = self.staging / "usr/lib/systemd/system/demo.service.d/10-x.conf"
        os.link(dropin, self.staging / "10-x.conf")
        r = self._run()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("root-member gate", r.stderr)
        self.assertIn("/10-x.conf", r.stderr)
        self.assertEqual(list(self.archives.iterdir()), [])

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


# --- the gate holds to what pkm's extract lands ------------------------------

_X = ("./usr/x", tarfile.REGTYPE, "", b"x")

# Each tar member type at the archive root, under the name foo: the members
# after ./, ./.PKGINFO and ./usr/; whether the gate refuses the archive; and
# what pkm's deploy extract lands at /foo on a bare root and on a root with
# the merged-usr links ("refused": the extract refused the whole archive).
ROWS = [
    ("regular", [("./foo", tarfile.REGTYPE, "", b"x")],
     True, "file", "file"),
    ("old regular", [("./foo", tarfile.AREGTYPE, "", b"x")],
     True, "file", "file"),
    ("contiguous", [("./foo", tarfile.CONTTYPE, "", b"x")],
     True, "file", "file"),
    ("sparse", [("./foo", tarfile.GNUTYPE_SPARSE, "", b"")],
     True, "file", "file"),
    ("hard link to a file", [_X, ("./foo", tarfile.LNKTYPE, "./usr/x", b"")],
     True, "file", "file"),
    ("hard link to a symbolic link",
     [("./usr/l", tarfile.SYMTYPE, "x", b""),
      ("./foo", tarfile.LNKTYPE, "./usr/l", b"")],
     True, "link", "link"),
    ("hard link to a directory",
     [("./usr/d/", tarfile.DIRTYPE, "", b""),
      ("./foo", tarfile.LNKTYPE, "./usr/d", b"")],
     True, "dir", "dir"),
    ("hard link to nothing", [("./foo", tarfile.LNKTYPE, "./usr/none", b"")],
     True, "refused", "refused"),
    # lib/x and usr/lib/x are one path where lib links to usr/lib, so the
    # same hard link names the symbolic link on a bare root and the regular
    # file written after it on a merged one.
    ("hard link the merged-usr links resolve to a file",
     [("./lib/", tarfile.DIRTYPE, "", b""),
      ("./lib/x", tarfile.SYMTYPE, "y", b""),
      ("./usr/lib/", tarfile.DIRTYPE, "", b""),
      ("./usr/lib/x", tarfile.REGTYPE, "", b"x"),
      ("./foo", tarfile.LNKTYPE, "./lib/x", b"")],
     True, "link", "file"),
    ("symbolic link", [("./foo", tarfile.SYMTYPE, "usr/bin", b"")],
     False, "link", "link"),
    ("directory", [("./foo/", tarfile.DIRTYPE, "", b"")],
     False, "dir", "dir"),
    ("character device", [("./foo", tarfile.CHRTYPE, "", b"")],
     False, "refused", "refused"),
    ("block device", [("./foo", tarfile.BLKTYPE, "", b"")],
     False, "refused", "refused"),
    ("fifo", [("./foo", tarfile.FIFOTYPE, "", b"")],
     False, "refused", "refused"),
    ("a type tarfile does not know", [("./foo", b"D", "", b"")],
     False, "refused", "refused"),
    ("regular spelled ././foo", [("././foo", tarfile.REGTYPE, "", b"x")],
     True, "file", "file"),
    ("regular spelled usr/../foo", [("./usr/../foo", tarfile.REGTYPE, "", b"x")],
     True, "file", "file"),
    ("regular spelled foo/.", [("./foo/.", tarfile.REGTYPE, "", b"x")],
     True, "file", "file"),
]


def _landing(archive, root):
    """What pkm's deploy extract lands at <root>/foo: its call in install(),
    the archive's metadata excluded, the merged-usr remaps read from root."""
    ok, _ = _installer._safe_extract_tar(
        archive, root, exclude_paths=(_installer._ARCHIVE_METADATA_FILES
                                      | _installer._ARCHIVE_METADATA_DIRS))
    try:
        mode = os.lstat(root / "foo").st_mode
    except FileNotFoundError:
        return "nothing" if ok else "refused"
    if stat.S_ISLNK(mode):
        return "link"
    if stat.S_ISDIR(mode):
        return "dir"
    return "file" if stat.S_ISREG(mode) else "other"


@pytest.mark.parametrize("row,members,refused,bare,merged", ROWS,
                         ids=[r[0] for r in ROWS])
def test_the_gate_holds_to_what_the_extract_lands(
        tmp_path, row, members, refused, bare, merged):
    archive = _archive(tmp_path / "row.igos.tar.gz", members)
    roots = {"bare": tmp_path / "bare", "merged": tmp_path / "merged"}
    for root in roots.values():
        (root / "usr").mkdir(parents=True)
    # The links intergenos-base-files ships; /lib64 is a real directory there.
    for name in ("bin", "lib", "sbin"):
        (roots["merged"] / "usr" / name).mkdir()
        os.symlink(f"usr/{name}", roots["merged"] / name)
    (roots["merged"] / "lib64").mkdir()
    landed = {k: _landing(archive, root) for k, root in roots.items()}

    tracker = PackageTracker()
    tracker.logger = logging.getLogger(LOGGER)
    tracker.pkg_archives = tmp_path
    gate_refused = not tracker._refuse_root_member_files(
        _make_pkg(tmp_path), archive)
    print(f"{row}: the gate {'refuses' if gate_refused else 'passes'} it; "
          f"the extract lands /foo as {landed['bare']} on a bare root and as "
          f"{landed['merged']} on a merged-usr root")

    assert (landed["bare"], landed["merged"]) == (bare, merged), landed
    if "file" in landed.values():
        assert gate_refused, f"{row}: the extract lands a file at / and the gate passed it"
    assert gate_refused is refused, row


if __name__ == "__main__":
    unittest.main()
