#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The hook recorder's walk stays on the system's own filesystems and walks
each directory once.

A package that ships a post_install hook is installed between two walks of
the install root (pkm/hookrecord.py), and what appeared between them is
recorded as the package's own. Before these cases the walks entered every
filesystem mounted under the root: a data disk, a backup disk, a second path
to a tree through a bind mount. A machine with a large data disk mounted
under / was walked for many minutes, twice, and a file another program wrote
on that disk meanwhile was recorded as the package's.

Cases that need a filesystem mounted under the root run their scenario as the
root of a user and mount namespace of their own (unshare -r -m), so they need
no privilege; a host that refuses one skips them with the measured reason.
Every scenario builds its own throwaway root; nothing outside it is written.
"""
from __future__ import annotations

import json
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
if str(REPO_ROOT / "igos-build") not in sys.path:
    sys.path.insert(1, str(REPO_ROOT / "igos-build"))

import pkm.installer as inst  # noqa: E402
from pkm import hookrecord  # noqa: E402
from pkm.database import PackageDB  # noqa: E402
from pkm.installer import PackageInstaller  # noqa: E402

UNSHARE = "/usr/bin/unshare"
MOUNT = "/usr/bin/mount"

HOOK = (
    'mkdir -p "$PKM_PACKAGE_ROOT/var/cache/demo"\n'
    'printf generated > "$PKM_PACKAGE_ROOT/var/cache/demo/index"\n'
)


def _touch(path, content="x"):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


def _archive(tmp, hook_body=HOOK, payload=(("usr/bin/demo", "payload\n"),),
             name="demo", version="1.0"):
    """A demo archive in the shape pkm's own hook tests build."""
    stg = Path(tmp) / f"stg-{name}-{version}"
    for rel, content in payload:
        _touch(stg / rel, content)
    (stg / ".PKGINFO").write_text(f"pkgname = {name}\npkgver = {version}\n")
    if hook_body is not None:
        scripts = stg / ".scripts"
        scripts.mkdir()
        hook = scripts / "post_install.sh"
        hook.write_text("#!/bin/bash\nset -e\n" + hook_body)
        hook.chmod(0o755)
    arc = Path(tmp) / f"{name}-{version}.igos.tar.gz"
    with tarfile.open(arc, "w:gz") as tf:
        tf.add(stg, arcname=".")
    return arc


def _own_directories(db, *dirs):
    """A base package owning top-level directories, as the system's own base
    package owns mnt, srv and media."""
    pkg = db.add_installed("base", "1.0", release=1, tier="core")
    db.add_files(pkg, [d.rstrip("/") + "/" for d in dirs])


def _install_watching(installer, archive, writer=None):
    """install() with every walk's paths kept, and, when `writer` is given,
    ANOTHER process (not the hook, not a child of it) writing inside the
    hook's window before the hook runs. Returns (ok, msg, walks)."""
    walks = []
    real_walk, real_hook = inst.fs_snapshot, inst.run_archive_lifecycle_hook

    def watched_walk(*args, **kwargs):
        snap = real_walk(*args, **kwargs)
        walks.append(sorted(snap))
        return snap

    def hook_after_writer(staging, event, name, version, root):
        if writer:
            subprocess.run(["/bin/sh", "-c", writer, "writer", str(root)],
                           check=True, stdin=subprocess.DEVNULL)
        return real_hook(staging, event, name, version, root)

    inst.fs_snapshot = watched_walk
    inst.run_archive_lifecycle_hook = hook_after_writer
    try:
        ok, msg = installer.install("demo", archive_path=str(archive))
    finally:
        inst.fs_snapshot = real_walk
        inst.run_archive_lifecycle_hook = real_hook
    return ok, msg, walks


def _rows(db, prefix):
    return [list(r) for r in db.conn.execute(
        "SELECT i.name, f.path, f.is_generated FROM files f "
        "JOIN installed i ON f.package_id = i.id "
        "WHERE f.path = ? OR f.path LIKE ? ORDER BY f.path",
        (prefix, prefix + "/%")).fetchall()]


def _setup(scratch):
    root = Path(scratch) / "root"
    root.mkdir()
    db = PackageDB(Path(scratch) / "t.db", root=str(root))
    return root, db, PackageInstaller(db, root=str(root))


def _mount_tmpfs(where):
    Path(where).mkdir(parents=True, exist_ok=True)
    subprocess.run([MOUNT, "-t", "tmpfs", "-o", "size=16m", "walkcase",
                    str(where)], check=True, capture_output=True, text=True)


# --- scenarios run as the root of a user and mount namespace -------------

def scenario_mount_without_payload(scratch):
    """leg1 iv: a filesystem mounted under the root that holds no installed
    package's files, with another program writing on it meanwhile."""
    root, db, installer = _setup(scratch)
    _own_directories(db, "mnt")
    _mount_tmpfs(root / "mnt/other")
    _touch(root / "mnt/other/pre-existing/data.bin", "on another filesystem\n")
    ok, msg, walks = _install_watching(
        installer, _archive(scratch),
        writer='mkdir -p "$1/mnt/other/daemon" && '
               'printf state > "$1/mnt/other/daemon/state.db"')
    return {
        "ok": ok, "msg": msg,
        "walked_under_the_mount": [[p for p in w if p.startswith("mnt/other/")]
                                   for w in walks],
        "rows_under_the_mount": _rows(db, "mnt/other"),
        "hook_output_rows": _rows(db, "var/cache/demo"),
        "dev_root": os.stat(root).st_dev,
        "dev_mount": os.stat(root / "mnt/other").st_dev,
    }


def scenario_bind_mount(scratch):
    """A bind mount, under the root, of a tree the walk already walks."""
    root, db, installer = _setup(scratch)
    _own_directories(db, "srv")
    for i in range(20):
        _touch(root / f"usr/share/demo-data/file-{i}", f"{i}\n")
    (root / "srv/again").mkdir(parents=True)
    subprocess.run([MOUNT, "--bind", str(root / "usr/share"),
                    str(root / "srv/again")], check=True, capture_output=True,
                   text=True)
    ok, msg, walks = _install_watching(installer, _archive(scratch))
    return {
        "ok": ok, "msg": msg,
        "walked_through_the_bind": [[p for p in w if p.startswith("srv/again/")]
                                    for w in walks],
        "walked_by_its_own_path": [[p for p in w
                                    if p.startswith("usr/share/demo-data/")]
                                   for w in walks],
        "hook_output_rows": _rows(db, "var/cache/demo"),
    }


def scenario_two_filesystems(scratch):
    """The device set from the files table: the package's payload spans the
    root's filesystem and a second one mounted at opt/second; a third,
    mounted at mnt/data, holds no installed package's files."""
    root, db, installer = _setup(scratch)
    _own_directories(db, "mnt")
    _mount_tmpfs(root / "opt/second")
    _mount_tmpfs(root / "mnt/data")
    _touch(root / "mnt/data/archive/old.bin", "data\n")
    archive = _archive(
        scratch,
        hook_body='mkdir -p "$PKM_PACKAGE_ROOT/opt/second/cache"\n'
                  'printf index > "$PKM_PACKAGE_ROOT/opt/second/cache/index"\n',
        payload=(("usr/bin/demo", "payload\n"),
                 ("opt/second/lib/demo.so", "library\n")))
    ok, msg, walks = _install_watching(
        installer, archive,
        writer='mkdir -p "$1/mnt/data/daemon" && '
               'printf state > "$1/mnt/data/daemon/state.db"')
    facts = {
        "ok": ok, "msg": msg,
        "hook_output_on_the_second_filesystem": _rows(db, "opt/second/cache"),
        "rows_on_the_data_filesystem": _rows(db, "mnt/data"),
        "walked_on_the_data_filesystem": [[p for p in w
                                           if p.startswith("mnt/data/")]
                                          for w in walks],
        "devices": {"root": os.stat(root).st_dev,
                    "opt/second": os.stat(root / "opt/second").st_dev,
                    "mnt/data": os.stat(root / "mnt/data").st_dev},
    }
    try:
        bound = hookrecord.walk_bound(root, db.all_owned_paths())
        facts["bound_devices"] = sorted(bound.devices)
        facts["bound_filesystems"] = list(bound.filesystems)
    except Exception as exc:  # the base has no walk_bound: recorded, not raised
        facts["bound_error"] = f"{type(exc).__name__}: {exc}"
    return facts


SCENARIOS = {
    "mount_without_payload": scenario_mount_without_payload,
    "bind_mount": scenario_bind_mount,
    "two_filesystems": scenario_two_filesystems,
}

_NS_REFUSAL = []


def _namespace_refusal():
    """Why this host cannot run a scenario in a user and mount namespace, or
    None when it can (measured once, by mounting a tmpfs in one)."""
    if not _NS_REFUSAL:
        if not (os.access(UNSHARE, os.X_OK) and os.access(MOUNT, os.X_OK)):
            _NS_REFUSAL.append(f"{UNSHARE} or {MOUNT} is not on this host")
        else:
            probe = tempfile.mkdtemp(prefix="pkm-walk-ns-probe-")
            try:
                done = subprocess.run(
                    [UNSHARE, "-r", "-m", MOUNT, "-t", "tmpfs", "probe", probe],
                    capture_output=True, text=True, stdin=subprocess.DEVNULL)
                _NS_REFUSAL.append(
                    None if done.returncode == 0 else
                    f"unshare -r -m refused a tmpfs mount: rc "
                    f"{done.returncode} {(done.stdout + done.stderr).strip()}")
            finally:
                shutil.rmtree(probe, ignore_errors=True)
    return _NS_REFUSAL[0]


class _NamespaceCase(unittest.TestCase):

    def run_scenario(self, name):
        refusal = _namespace_refusal()
        if refusal:
            self.skipTest(refusal)
        scratch = tempfile.mkdtemp(prefix=f"pkm-walk-{name}-")
        self.addCleanup(shutil.rmtree, scratch, ignore_errors=True)
        done = subprocess.run(
            [UNSHARE, "-r", "-m", sys.executable, "-I", "-B", __file__,
             name, scratch],
            capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual(done.returncode, 0,
                         f"scenario {name} failed:\n{done.stdout}\n{done.stderr}")
        return json.loads(done.stdout.strip().splitlines()[-1])


class TheWalkStaysOnTheSystemsOwnFilesystems(_NamespaceCase):

    def test_a_filesystem_holding_no_package_files_is_not_entered_and_is_named_once(self):
        f = self.run_scenario("mount_without_payload")
        self.assertTrue(f["ok"], f["msg"])
        self.assertNotEqual(f["dev_root"], f["dev_mount"],
                            "the scenario's mount is not another filesystem")
        self.assertEqual(f["walked_under_the_mount"], [[], []],
                         "a walk entered a filesystem that holds no installed "
                         "package's files")
        self.assertEqual(f["rows_under_the_mount"], [],
                         "a file another program wrote on that filesystem was "
                         "recorded as the package's")
        self.assertEqual(f["msg"].count("/mnt/other"), 1,
                         "the skipped mount point is not named exactly once:\n"
                         + f["msg"])
        self.assertIn("not walked: /mnt/other", f["msg"])
        self.assertIn(["demo", "var/cache/demo/index", 1],
                      f["hook_output_rows"],
                      "the hook's own output is no longer recorded")

    def test_a_bind_mount_of_a_walked_tree_is_not_walked_again(self):
        f = self.run_scenario("bind_mount")
        self.assertTrue(f["ok"], f["msg"])
        self.assertEqual(f["walked_through_the_bind"], [[], []],
                         "a tree was walked a second time through a bind mount")
        self.assertEqual([len(w) for w in f["walked_by_its_own_path"]], [20, 20],
                         "the tree was not walked by the path the files table "
                         "names")
        self.assertIn("not walked twice: /srv/again — the same directory as "
                      "/usr/share", f["msg"])
        self.assertIn(["demo", "var/cache/demo/index", 1],
                      f["hook_output_rows"])

    def test_the_device_set_comes_from_the_files_table_on_a_root_spanning_two_filesystems(self):
        f = self.run_scenario("two_filesystems")
        self.assertTrue(f["ok"], f["msg"])
        self.assertEqual(f["walked_on_the_data_filesystem"], [[], []],
                         "a walk entered the filesystem that holds no "
                         "installed package's files")
        self.assertEqual(f["rows_on_the_data_filesystem"], [])
        self.assertNotIn("bound_error", f, f.get("bound_error"))
        dev = f["devices"]
        self.assertEqual(len({dev["root"], dev["opt/second"], dev["mnt/data"]}),
                         3, "the scenario's mounts are not three filesystems")
        self.assertEqual(f["bound_devices"],
                         sorted([dev["root"], dev["opt/second"]]))
        self.assertEqual(f["bound_filesystems"], ["", "opt/second"])
        self.assertIn(["demo", "opt/second/cache/index", 1],
                      f["hook_output_on_the_second_filesystem"],
                      "the hook's write on the second filesystem that holds "
                      "the package's payload was not recorded")
        self.assertIn("not walked: /mnt/data", f["msg"])
        skipped = [line for line in f["msg"].splitlines()
                   if "not walked" in line]
        self.assertFalse([line for line in skipped if "/opt/second" in line],
                         "the filesystem that holds the payload was named as "
                         "not walked")


class _InstallCase(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pkm-walk-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root, self.db, self.installer = _setup(self.tmp)
        self.addCleanup(self.db.close)


class TheWalkEntersOnlyWhatPackagesHold(_InstallCase):

    def test_a_top_level_tree_no_package_names_is_not_walked_and_is_named(self):
        _touch(self.root / "data/library/big.bin", "data\n")
        ok, msg, walks = _install_watching(
            self.installer, _archive(self.tmp),
            writer='mkdir -p "$1/data/daemon" && printf s > "$1/data/daemon/s"')
        self.assertTrue(ok, msg)
        self.assertEqual([[p for p in w if p.startswith("data")] for w in walks],
                         [[], []])
        self.assertEqual(_rows(self.db, "data"), [],
                         "a file another program wrote in a tree no package "
                         "holds was recorded as the package's")
        self.assertIn("not walked: /data — no installed package's files lie "
                      "there", msg)
        self.assertIn(["demo", "var/cache/demo/index", 1],
                      _rows(self.db, "var/cache/demo"))

    def test_pkm_s_own_cache_is_not_walked(self):
        _touch(self.root / "var/cache/pkm/index.json", "{}\n")
        ok, msg, walks = _install_watching(
            self.installer, _archive(self.tmp),
            writer='printf a > "$1/var/cache/pkm/demo-2.0.igos.tar.gz"')
        self.assertTrue(ok, msg)
        self.assertEqual(
            [[p for p in w if p.startswith("var/cache/pkm")] for w in walks],
            [[], []])
        self.assertEqual(_rows(self.db, "var/cache/pkm"), [])

    def test_the_install_s_own_staging_directory_is_never_walked(self):
        """The staging directory where the archive is unpacked and its hook
        runs from, placed under the root as a staging tree on the root's own
        disk places it: what lands in it is pkm's, never the package's."""
        stage = self.root / "var/spool/pkm-staging"
        stage.mkdir(parents=True)
        saved = tempfile.tempdir
        tempfile.tempdir = str(stage)
        try:
            ok, msg, walks = _install_watching(
                self.installer, _archive(
                    self.tmp, hook_body=HOOK
                    + 'printf scratch > "$(dirname "$0")/scratch-file"\n'))
        finally:
            tempfile.tempdir = saved
        self.assertTrue(ok, msg)
        self.assertEqual(
            [[p for p in w if p.startswith("var/spool/pkm-staging/")]
             for w in walks], [[], []],
            "a walk entered the install's own staging directory")
        self.assertEqual(_rows(self.db, "var/spool/pkm-staging"), [],
                         "a file in the install's staging directory was "
                         "recorded as the package's")
        self.assertIn(["demo", "var/cache/demo/index", 1],
                      _rows(self.db, "var/cache/demo"))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] in SCENARIOS:
        os.environ.setdefault("PKM_PRETXN_HANDLER_DIR",
                              tempfile.mkdtemp(prefix="pkm-walk-pretxn-"))
        print(json.dumps(SCENARIOS[sys.argv[1]](sys.argv[2]), default=str))
    else:
        unittest.main()
