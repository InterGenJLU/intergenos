#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The hook recorder's walk stays on the system's own filesystems, walks each
directory once, says what it is doing while it runs, and stops cleanly.

A package that ships a post_install hook is installed between two walks of
the install root (pkm/hookrecord.py), and what appeared between them is
recorded as the package's own. Before these cases the walks entered every
filesystem mounted under the root: a data disk, a backup disk, a second path
to a tree through a bind mount. A machine with a large data disk mounted
under / was walked for many minutes, twice, and a file another program wrote
on that disk meanwhile was recorded as the package's. And nothing was
printed while the walks ran: the last line on the screen stayed "Deploy:
writing <package> into place" for as long as they took. A Ctrl-C during a
walk printed a Python traceback and nothing about the install it stopped.

Cases that need a filesystem mounted under the root run their scenario as the
root of a user and mount namespace of their own (unshare -r -m), so they need
no privilege; a host that refuses one skips them with the measured reason.
Every scenario builds its own throwaway root; nothing outside it is written.
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from unittest import mock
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
from pkm.output import NORMAL, QUIET, Reporter  # noqa: E402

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


def scenario_bind_mount(scratch, owner="canonical", encounter="usr-first"):
    """A bind mount, under the root, of a tree the walk already walks."""
    root, db, installer = _setup(scratch)
    owned = {"canonical": "usr/share", "deep": "usr/share/demo-data",
             "alias": "srv/again"}[owner]
    _own_directories(db, "srv", owned)
    for i in range(20):
        _touch(root / f"usr/share/demo-data/file-{i}", f"{i}\n")
    (root / "srv/again").mkdir(parents=True)
    subprocess.run([MOUNT, "--bind", str(root / "usr/share"),
                    str(root / "srv/again")], check=True, capture_output=True,
                   text=True)
    # Keep real directory entries, inode identities and the real bind mount;
    # control only the order in which the root's entries are encountered.
    wanted = ["usr", "srv"] if encounter == "usr-first" else ["srv", "usr"]
    real_scandir, orders = os.scandir, []

    class Entries:
        def __init__(self, entries):
            self.entries = entries

        def __enter__(self):
            return iter(self.entries)

        def __iter__(self):
            return iter(self.entries)

        def __exit__(self, *args):
            return False

    def ordered_scandir(path):
        entries = real_scandir(path)
        if path != str(root) and path != root:
            return entries
        with entries:
            values = sorted(entries, key=lambda e: (
                wanted.index(e.name) if e.name in wanted else 2, e.name))
        orders.append([entry.name for entry in values if entry.name in wanted])
        return Entries(values)

    with mock.patch.object(os, "scandir", side_effect=ordered_scandir):
        ok, msg, walks = _install_watching(installer, _archive(scratch))
    return {
        "ok": ok, "msg": msg,
        "root_orders": orders,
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


# The standing case of the silent walk: pkm's own command line, on a terminal,
# installing a package with a post_install hook into a root with a large tree
# of its own (the host's /usr/share, bound read-only under usr/) and a second
# filesystem that holds no package's files (mnt/other). The child is a
# launcher that stamps the start and end of each walk into a side file, never
# into the transcript; every piece of the transcript is stamped as it arrives,
# on the one clock both processes read.
LAUNCHER = """
import os, sys, time
sys.path.insert(0, {tree!r}); sys.path.insert(1, {build!r})
import pkm, pkm.installer as inst
assert os.path.realpath(pkm.__file__).startswith({tree!r} + os.sep), pkm.__file__
real = inst.fs_snapshot
def stamped(*a, **k):
    with open({walklog!r}, "a") as fh:
        fh.write("WALK-START %.6f\\n" % time.monotonic())
    snap = real(*a, **k)
    with open({walklog!r}, "a") as fh:
        fh.write("WALK-END %.6f %d\\n" % (time.monotonic(), len(snap)))
    return snap
inst.fs_snapshot = stamped
from pkm.cli import main
sys.argv = ["pkm", "--root", {root!r}, "install", "demo", "--archive",
            {archive!r}, "--archive-trust", "loose", "--yes"]
main()
"""


def _run_on_a_terminal(argv, env, columns=120):
    """Run argv with a terminal for its output; (exit, [(stamp, piece)]),
    each piece one stretch of text between carriage returns or newlines,
    stamped (time.monotonic) as it arrived."""
    import fcntl
    import pty
    import select
    import struct
    import termios
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 40, columns, 0, 0))
    proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=slave,
                            stderr=slave, env=env, close_fds=True)
    os.close(slave)
    pieces, tail = [], ""
    while True:
        ready, _, _ = select.select([master], [], [], 0.5)
        if not ready:
            if proc.poll() is not None:
                break
            continue
        try:
            data = os.read(master, 65536)
        except OSError:
            break
        if not data:
            break
        now = time.monotonic()
        text = tail + data.decode("utf-8", "replace")
        parts = re.split(r"[\r\n]", text)
        tail = parts.pop()
        pieces.extend((now, part) for part in parts if part.strip())
    if tail.strip():
        pieces.append((time.monotonic(), tail))
    os.close(master)
    return proc.wait(), pieces


def scenario_transcript(scratch, keep=None):
    from pkm import rootpaths
    root = Path(scratch) / "root"
    root.mkdir()
    # The database pkm's command line opens for this root.
    db_file = Path(rootpaths.db_path(root))
    db_file.parent.mkdir(parents=True)
    db = PackageDB(db_file, root=str(root))
    _own_directories(db, "mnt")
    db.close()
    big = root / "usr/share/big"
    big.mkdir(parents=True)
    subprocess.run([MOUNT, "--bind", "-o", "ro", "/usr/share", str(big)],
                   check=True, capture_output=True, text=True)
    _mount_tmpfs(root / "mnt/other")
    _touch(root / "mnt/other/archive/old.bin", "data\n")
    archive = _archive(scratch, hook_body=HOOK + 'echo "demo: index written"\n')
    walklog = Path(scratch) / "walks.log"
    launcher = Path(scratch) / "launch.py"
    launcher.write_text(LAUNCHER.format(
        tree=str(REPO_ROOT), build=str(REPO_ROOT / "igos-build"),
        walklog=str(walklog), root=str(root), archive=str(archive)))
    t0 = time.monotonic()
    rc, pieces = _run_on_a_terminal(
        [sys.executable, "-B", str(launcher)],
        dict(os.environ, PYTHONUNBUFFERED="1"))
    walks, start = [], None
    for raw in (walklog.read_text().splitlines() if walklog.exists() else []):
        word, stamp, *rest = raw.split()
        if word == "WALK-START":
            start = float(stamp)
        else:
            walks.append([start - t0, float(stamp) - t0, int(rest[0])])
    facts = {"exit": rc, "walks": walks,
             "pieces": [[round(t - t0, 3), text] for t, text in pieces]}
    if keep:
        os.makedirs(keep, exist_ok=False)
        with open(os.path.join(keep, "transcript.txt"), "w") as fh:
            for t, text in facts["pieces"]:
                fh.write(f"[{t:8.3f}] {text}\n")
        with open(os.path.join(keep, "transcript.json"), "w") as fh:
            json.dump(facts, fh, indent=1)
    return facts


# Ctrl-C during the nth walk, made exact: the walk's third directory listing
# raises KeyboardInterrupt, as the interpreter does when the terminal's
# Ctrl-C arrives.
INTERRUPTER = """
import os, sys
sys.path.insert(0, {tree!r}); sys.path.insert(1, {build!r})
import pkm.installer as inst
real_walk, real_scandir, walks = inst.fs_snapshot, os.scandir, []
def walk(*a, **k):
    walks.append(1)
    if len(walks) != {nth}:
        return real_walk(*a, **k)
    calls = []
    def scandir(path):
        calls.append(path)
        if len(calls) == 3:
            raise KeyboardInterrupt
        return real_scandir(path)
    os.scandir = scandir
    try:
        return real_walk(*a, **k)
    finally:
        os.scandir = real_scandir
inst.fs_snapshot = walk
if {at_start!r}:
    import pkm.progress as progress
    real_start = progress.CountProgress.start
    def start(self):
        real_start(self)
        raise KeyboardInterrupt
    progress.CountProgress.start = start
from pkm.cli import main
sys.argv = ["pkm", "--root", {root!r}, "install", "demo", "--archive",
            {archive!r}, "--archive-trust", "loose", "--yes"]
main()
"""


def scenario_interrupt(scratch, nth, at_start=""):
    from pkm import rootpaths
    root = Path(scratch) / "root"
    (root / "usr/share/data").mkdir(parents=True)
    for i in range(50):
        _touch(root / f"usr/share/data/d{i}/f", "x\n")
    launcher = Path(scratch) / "launch.py"
    launcher.write_text(INTERRUPTER.format(
        tree=str(REPO_ROOT), build=str(REPO_ROOT / "igos-build"),
        nth=int(nth), at_start=bool(at_start), root=str(root),
        archive=str(_archive(scratch))))
    done = subprocess.run([sys.executable, "-B", str(launcher)],
                          capture_output=True, text=True,
                          stdin=subprocess.DEVNULL)
    db = PackageDB(Path(rootpaths.db_path(root)), root=str(root))
    try:
        row = dict(db.get_installed("demo") or {})
        rows = _rows(db, "var/cache/demo")
    finally:
        db.close()
    return {"exit": done.returncode, "stdout": done.stdout,
            "stderr": done.stderr, "installed": row, "rows": rows,
            "hook_output_exists": (root / "var/cache/demo/index").exists()}


SCENARIOS = {
    "interrupt": scenario_interrupt,
    "mount_without_payload": scenario_mount_without_payload,
    "bind_mount": scenario_bind_mount,
    "two_filesystems": scenario_two_filesystems,
    "transcript": scenario_transcript,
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

    def run_scenario(self, name, *args):
        refusal = _namespace_refusal()
        if refusal:
            self.skipTest(refusal)
        scratch = tempfile.mkdtemp(prefix=f"pkm-walk-{name}-")
        self.addCleanup(shutil.rmtree, scratch, ignore_errors=True)
        done = subprocess.run(
            [UNSHARE, "-r", "-m", sys.executable, "-I", "-B", __file__,
             name, scratch, *args],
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

    def test_the_owned_bind_path_wins_under_both_encounter_orders(self):
        for owner in ("canonical", "deep", "alias"):
            for encounter in ("usr-first", "srv-first"):
                with self.subTest(owner=owner, encounter=encounter):
                    f = self.run_scenario("bind_mount", owner, encounter)
                    self.assertTrue(f["ok"], f["msg"])
                    wanted = (["usr", "srv"] if encounter == "usr-first"
                              else ["srv", "usr"])
                    self.assertTrue(f["root_orders"])
                    self.assertTrue(all(order == wanted for order in f["root_orders"]))
                    alias = owner == "alias"
                    self.assertEqual([len(w) for w in f["walked_through_the_bind"]],
                                     [21, 21] if alias else [0, 0], f["msg"])
                    self.assertEqual([len(w) for w in f["walked_by_its_own_path"]],
                                     [0, 0] if alias else [20, 20], f["msg"])
                    skipped, walked = (("usr/share", "srv/again") if alias
                                       else ("srv/again", "usr/share"))
                    self.assertIn(f"not walked twice: /{skipped} — the same directory as "
                                  f"/{walked}", f["msg"])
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


class TheWalkSaysWhatItIsDoing(_NamespaceCase):

    def test_the_declaration_comes_before_the_first_walk_and_each_walk_shows_progress(self):
        """leg1 v as a standing case: FAILS when a walk prints nothing, when
        its count stands still while it runs, when its first line is drawn
        only after it counted its first entry, or when the first walk, whose
        only total is an upper bound, draws a bar it cannot fill (a bar that
        stood empty until the walk ended)."""
        f = self.run_scenario("transcript")
        self.assertEqual(f["exit"], 0, "\n".join(t for _, t in f["pieces"]))
        self.assertEqual(len(f["walks"]), 2, f["walks"])
        pieces = f["pieces"]
        declared = [t for t, text in pieces
                    if "Recording what demo's post-install script writes"
                    in text]
        self.assertTrue(declared, "no declaration line:\n"
                        + "\n".join(text for _, text in pieces))
        order = [i for i, (_, text) in enumerate(pieces)
                 if "Recording what demo's" in text or "the script [" in text
                 or "the script  " in text]
        self.assertIn("Recording what demo's", pieces[order[0]][1],
                      "a walk line came before the declaration line")
        self.assertLess(declared[0], f["walks"][0][1],
                        "the declaration line was not on the screen while "
                        "the first walk ran")
        # The first walk counts against nothing it can fill, so it shows its
        # count alone; the second counts against the first walk's count and
        # shows its bar.
        shapes = (("before the script", r"before the script  ([\d,]+) entries",
                   r"before the script  0 entries", False),
                  ("after the script", r"\] ([\d,]+) ",
                   r"after the script \[ *\] 0 of ", True))
        for (start, end, _), (label, count_re, first_re, bar) in zip(
                f["walks"], shapes):
            during = [text for t, text in pieces
                      if start < t < end and label in text]
            self.assertTrue(
                during, f"the walk {label} ({end - start:.1f} s) printed "
                        f"nothing while it ran")
            counts = [int(m.group(1).replace(",", "")) for m in
                      (re.search(count_re, text) for text in during)
                      if m]
            self.assertTrue(counts, during)
            # The walk's final line is drawn after the walk returns; its
            # arrival, rounded to the millisecond, can fall inside the walk.
            moving = [int(m.group(1).replace(",", "")) for m in
                      (re.search(count_re, text) for text in during
                       if not text.rstrip().endswith(("done", "stopped")))
                      if m]
            self.assertTrue(
                any(count > 0 for count in moving),
                f"the walk {label} showed a count that stood still while it "
                f"ran: {during}")
            first = next(text for _, text in pieces if label in text)
            self.assertRegex(
                first, first_re,
                f"the walk {label} drew its first line only after it counted "
                f"its first entry: {first!r}")
            if not bar:
                drawn = [text for _, text in pieces
                         if label in text and "[" in text]
                self.assertFalse(
                    drawn, f"the walk {label} drew a bar against an upper "
                           f"bound, which stays empty until the walk ends: "
                           f"{drawn[:2]}")
            for text in during:
                self.assertNotRegex(text, r"elapsed|still working|/s\b",
                                    "a walk line prints a time or a rate")
        finals = [text for _, text in pieces if text.strip().endswith("done")
                  and ("before the script" in text
                       or "after the script" in text)]
        self.assertEqual(len(finals), 2, finals)
        before_count = re.search(r"before the script  ([\d,]+) entries",
                                 finals[0]).group(1)
        self.assertTrue(any(f"of {before_count} entries" in text
                            for _, text in pieces if "after the script" in text),
                        "the second walk does not count against the first "
                        "walk's count")
        self.assertTrue(any("not walked: /mnt/other" in text
                            for _, text in pieces),
                        "the skipped filesystem is not named")


class CtrlCDuringAWalkSaysWhatItLeft(_NamespaceCase):

    def stopped(self, nth, *more):
        import signal
        f = self.run_scenario("interrupt", str(nth), *more)
        text = f["stdout"] + f["stderr"]
        self.assertNotIn("Traceback", text,
                         "a Ctrl-C during the walk printed a traceback:\n"
                         + text)
        lines = [line for line in f["stderr"].splitlines()
                 if line.startswith("pkm: Stopped by Ctrl-C")]
        self.assertEqual(len(lines), 1, text)
        self.assertEqual(f["exit"], -signal.SIGINT,
                         "pkm did not end by the interrupt it was sent")
        self.assertIn("demo 1.0-1 is installed", lines[0])
        self.assertTrue(lines[0].endswith("Retry it with: sudo pkm reinstall "
                                          "demo"), lines[0])
        self.assertEqual(f["installed"].get("version"), "1.0",
                         "the install's committed row is gone")
        # The row the install committed carries the unfinished mark from that
        # commit, and the interrupt leaves it standing: an install stopped
        # before its last step has ended never reads as a finished one.
        self.assertTrue(
            (f["installed"].get("degraded") or "").startswith(
                "unfinished: the post-install work of 1.0-1 began at "),
            f"the interrupted install reads {f['installed'].get('degraded')!r}")
        self.assertEqual(f["rows"], [])
        return lines[0], f

    def test_ctrl_c_during_the_walk_before_the_script_prints_one_line(self):
        line, f = self.stopped(1)
        self.assertIn("before demo's post-install script ran", line)
        self.assertFalse(f["hook_output_exists"],
                         "the script ran although the line says it did not")

    def test_ctrl_c_as_the_bar_first_draws_closes_the_bar_before_the_line(self):
        line, f = self.stopped(1, "at-start")
        self.assertIn("before demo's post-install script ran", line)
        bars = [piece for piece in re.split(r"[\r\n]", f["stdout"])
                if "before the script" in piece]
        self.assertTrue(bars and bars[-1].rstrip().endswith("stopped"),
                        "the bar was left drawing: " + repr(bars[-1:]))

    def test_ctrl_c_during_the_walk_after_the_script_prints_one_line(self):
        line, f = self.stopped(2)
        self.assertIn("while recording what demo's post-install script "
                      "wrote", line)
        self.assertIn("belongs to no package", line)
        self.assertTrue(f["hook_output_exists"])


class _ReportedInstallCase(_InstallCase):

    def install_reported(self, level=NORMAL):
        out = io.StringIO()
        reporter = Reporter(level=level, stream=out, err_stream=io.StringIO())
        ok, msg = self.installer.install(
            "demo", archive_path=str(_archive(self.tmp)), reporter=reporter)
        self.assertTrue(ok, msg)
        return out.getvalue().splitlines()


class TheWalkReportsACountAndABar(_ReportedInstallCase):

    def test_the_declaration_names_the_walk_before_it_starts(self):
        lines = self.install_reported()
        declared = [i for i, line in enumerate(lines)
                    if "Recording what demo's post-install script writes: "
                       "walking / (" in line]
        self.assertEqual(len(declared), 1, "\n".join(lines))
        first_walk = [i for i, line in enumerate(lines)
                      if "before the script" in line]
        self.assertTrue(first_walk, "\n".join(lines))
        self.assertLess(declared[0], first_walk[0])
        deploy = [i for i, line in enumerate(lines)
                  if "writing demo into place" in line]
        self.assertTrue(deploy and deploy[-1] < declared[0],
                        "the deploy line still stands over the walk")

    def test_the_second_walk_counts_against_the_first_walk_s_count(self):
        lines = self.install_reported()
        done_before = [line for line in lines if "before the script" in line
                       and line.rstrip().endswith("done")]
        self.assertEqual(len(done_before), 1, "\n".join(lines))
        walked = re.search(r"before the script  ([\d,]+) entries",
                           done_before[0]).group(1)
        self.assertTrue([line for line in lines if "after the script" in line
                         and f"of {walked} entries" in line],
                        "\n".join(lines))

    def test_at_quiet_the_declaration_still_prints_and_no_bar_does(self):
        lines = self.install_reported(level=QUIET)
        self.assertTrue([line for line in lines if "Recording what demo's "
                         "post-install script writes" in line],
                        "-q silenced the line that says a wait is work")
        self.assertFalse([line for line in lines if "the script" in line
                          and "entries" in line], "\n".join(lines))

    def test_the_entries_in_use_are_read_without_privilege(self):
        if os.geteuid() == 0:
            self.skipTest("runs as root; the case is about an unprivileged read")
        st = os.statvfs(self.root)
        if not st.f_files:
            self.skipTest("the scratch root's filesystem keeps no inode count")
        bound = hookrecord.walk_bound(self.root, {"usr/bin/demo"})
        self.assertIsInstance(bound.in_use, int)
        self.assertGreater(bound.in_use, 0)

    def test_a_walk_line_prints_no_time_and_no_rate(self):
        from pkm.progress import CountProgress
        for upper in (False, True):
            meter = CountProgress("before the script", total=4000,
                                  stream=io.StringIO(), level=NORMAL,
                                  upper_bound=upper)
            meter.advance(1500)
            for tty in (False, True):
                for outcome in (None, meter.DONE, "stopped"):
                    text = meter._render(time.monotonic(), tty=tty,
                                         outcome=outcome)
                    self.assertNotRegex(
                        text, r"elapsed|still working|/s\b|\ds\b")
                    self.assertIn("1,500", text)
            during = meter._render(time.monotonic(), tty=False)
            self.assertEqual("of 4,000 entries" in during, not upper, during)
            self.assertEqual("%" in during, not upper, during)
            self.assertNotIn("at most", during)

    def test_a_walk_with_no_total_to_fill_shows_its_count_alone(self):
        # The first walk's total is the entries in use on the walked
        # filesystems, an upper bound the walk ends far below (418,820 of
        # 25,346,546 in a transcript), and a filesystem that keeps no inode
        # count gives no total at all. A bar against either stood empty while
        # the walk ran and filled at once when it ended; the count alone moves.
        from pkm.progress import CountProgress
        for total, upper in ((24_985_691, True), (None, False)):
            meter = CountProgress("before the script", total=total,
                                  stream=io.StringIO(), level=NORMAL,
                                  upper_bound=upper)
            meter.advance(396_288)
            for tty in (False, True):
                for outcome in (None, meter.DONE, "stopped"):
                    text = meter._render(time.monotonic(), tty=tty,
                                         outcome=outcome).rstrip()
                    tail = f"  {outcome}" if outcome else ""
                    self.assertEqual(
                        text, f"  before the script  396,288 entries{tail}",
                        f"total {total}, tty {tty}")

    def test_a_walk_s_label_stays_whole_on_an_eighty_column_terminal(self):
        # The two labels are pkm's own phrases, not file names. On a terminal
        # of 80 columns, with the counts a system's walk reaches, the bar
        # narrows before a label loses a letter, and the line still fits.
        import fcntl
        import pty
        import struct
        import termios
        from pkm.progress import CountProgress
        walks = (("before the script", 24_985_691, True),
                 ("after the script", 1_234_567, False))
        for columns in (80, 100, 120):
            master, slave = pty.openpty()
            fcntl.ioctl(slave, termios.TIOCSWINSZ,
                        struct.pack("HHHH", 24, columns, 0, 0))
            terminal = os.fdopen(slave, "w")
            try:
                for label, total, upper in walks:
                    for count in (0, 396_288, 1_234_567):
                        meter = CountProgress(label, total=total,
                                              stream=terminal, level=NORMAL,
                                              upper_bound=upper)
                        meter.advance(count)
                        for outcome in (None, meter.DONE, "stopped"):
                            line = meter._render(time.monotonic(), tty=True,
                                                 outcome=outcome).rstrip()
                            # The first walk shows its count alone, the
                            # second its bar.
                            whole = (f"  {label}  {count:,} entries" if upper
                                     else f"  {label} [")
                            self.assertIn(whole, line,
                                          f"{columns} columns: {line!r}")
                            self.assertLessEqual(len(line), columns - 1,
                                                 f"{columns} columns: {line!r}")
            finally:
                terminal.close()
                os.close(master)


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] in SCENARIOS:
        os.environ.setdefault("PKM_PRETXN_HANDLER_DIR",
                              tempfile.mkdtemp(prefix="pkm-walk-pretxn-"))
        print(json.dumps(SCENARIOS[sys.argv[1]](*sys.argv[2:]), default=str))
    else:
        unittest.main()
