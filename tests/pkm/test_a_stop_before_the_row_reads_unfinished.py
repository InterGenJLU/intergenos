"""A stop anywhere in an install, an upgrade, a reinstall or a removal reads
as unfinished in pkm list, pkm verify and the upgrade queue.

The install's row and its file list are written with the unfinished mark in
ONE commit before the first file is placed; an upgrade or a reinstall removes
the old payload under the old row, marked, and swaps the rows in the commit
that writes the new one; a removal opens its record before its file walk. Each
case here installs into a scratch root in a child process, stops that child
with SIGKILL on entry to a named step, and then reads what a person reads: the
row, pkm list, pkm verify --all, pkm verify <name>, and the upgrade queue
against a stub index at the build the step was installing.
"""
import json
import os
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
if str(REPO_ROOT / "igos-build") not in sys.path:
    sys.path.insert(1, str(REPO_ROOT / "igos-build"))

from pkm import rootpaths  # noqa: E402

HOOK = (
    'mkdir -p "$PKM_PACKAGE_ROOT/var/cache/demo"\n'
    'printf generated > "$PKM_PACKAGE_ROOT/var/cache/demo/index"\n'
)

PRELUDE = r'''
import os, signal, sys, types
sys.path.insert(0, {repo!r})
sys.path.insert(1, {repo!r} + "/igos-build")
import pkm, pkm.installer as inst, pkm.database as dbm, pkm.remover as rem
from pkm import rootpaths, cli
assert os.path.realpath(pkm.__file__).startswith({repo!r} + os.sep), pkm.__file__
side = open({side!r}, "a", buffering=1)
root = {root!r}
db = dbm.PackageDB(rootpaths.db_path(root), root=root)

def kill_on(owner, attr, nth=1):
    real = getattr(owner, attr)
    calls = []
    def wrapped(*a, **k):
        calls.append(1)
        if len(calls) == nth:
            side.write("STOP on entry to %s call %d\n" % (attr, nth))
            os.kill(os.getpid(), signal.SIGKILL)
        return real(*a, **k)
    setattr(owner, attr, wrapped)

def install(name, archive):
    ok, msg = inst.PackageInstaller(db, root=root).install(name, archive_path=archive)
    side.write("INSTALL %s RETURNED %r\n" % (name, ok))
'''

STEP = r'''
row = db.get_installed("demo")
ok, msg, removed = cli._replace_installed(
    db, inst.PackageInstaller(db, root=root), rem.PackageRemover(db),
    row, {archive!r})
side.write("STEP RETURNED %r %s\n" % (ok, msg))
'''

QUEUE = r'''
class _Repo:
    def __init__(self, **e): self.e = e
    def get_package(self, n): return self.e.get(n)
A = types.SimpleNamespace(allow_downgrade=False, ignore_holds=False,
                          upgrade_security_only=False, packages=[])
R = _Repo(**{{n: {{"name": n, "version": {version!r}, "release": 1,
                   "depends": [], "size": 0}} for n in ("demo", "demo2")}})
got, held = cli._repository_upgrade_candidates(db, R, A)
side.write("QUEUE %r\n" % sorted((p["name"], p["version"], r["version"]) for p, r in got))
'''


def _archive(tmp, version, name="demo", hook=True):
    stg = Path(tmp) / f"stg-{name}-{version}"
    (stg / "usr/bin").mkdir(parents=True)
    (stg / f"usr/bin/{name}").write_text(f"payload {version}\n")
    (stg / ".PKGINFO").write_text(f"pkgname = {name}\npkgver = {version}\n")
    if hook:
        scripts = stg / ".scripts"
        scripts.mkdir()
        script = scripts / "post_install.sh"
        script.write_text("#!/bin/bash\nset -e\n" + HOOK)
        script.chmod(0o755)
    arc = Path(tmp) / f"{name}-{version}.igos.tar.gz"
    with tarfile.open(arc, "w:gz") as tf:
        tf.add(stg, arcname=".")
    return arc


class _Scratch:
    def __init__(self, tmp):
        self.tmp = Path(tmp)
        self.root = self.tmp / "root"
        self.root.mkdir()
        self.side = self.tmp / "side.log"
        self.n = 0

    def child(self, body):
        self.n += 1
        script = self.tmp / f"child-{self.n}.py"
        script.write_text(PRELUDE.format(repo=str(REPO_ROOT), side=str(self.side),
                                         root=str(self.root)) + body)
        done = subprocess.run([sys.executable, "-I", "-B", str(script)],
                              capture_output=True, text=True, timeout=300,
                              stdin=subprocess.DEVNULL)
        return done.returncode, done.stdout + done.stderr

    def pkm(self, *argv):
        done = subprocess.run(
            [sys.executable, "-I", "-B", "-c",
             "import sys; sys.path.insert(0, %r); sys.path.insert(1, %r); "
             "from pkm.cli import main; sys.argv = ['pkm', '--root', %r] + %r; "
             "main()" % (str(REPO_ROOT), str(REPO_ROOT / "igos-build"),
                         str(self.root), list(argv))],
            capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=300)
        return done.returncode, " ".join((done.stdout + done.stderr).split())

    def row(self, name="demo"):
        db_file = rootpaths.db_path(str(self.root))
        if not Path(db_file).exists():
            return None
        conn = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
        try:
            got = conn.execute(
                "SELECT version, degraded FROM installed WHERE name = ? "
                "AND superseded_by IS NULL", (name,)).fetchone()
        finally:
            conn.close()
        return None if got is None else {"version": got[0], "degraded": got[1]}

    def readings(self, version, name="demo"):
        self.child(QUEUE.format(version=version))
        side = self.side.read_text()
        queue = [ln[6:] for ln in side.splitlines() if ln.startswith("QUEUE ")]
        record_path = Path(rootpaths.transaction_record_path(str(self.root)))
        record = json.loads(record_path.read_text()) if record_path.exists() else None
        return {
            "stopped_install_record": (record if record and record.get("operation") == "install"
                                       and record.get("package") == name else None),
            "row": self.row(name),
            "list": self.pkm("list"),
            "verify_all": self.pkm("verify", "--all"),
            "verify": self.pkm("verify", name),
            "queue": queue[-1] if queue else "NO QUEUE LINE",
            "side": side,
        }


class _StopCase(unittest.TestCase):

    def assert_stopped(self, got, point):
        """The last stop is the one this case fired, and nothing after it
        returned."""
        stops = [ln for ln in got["side"].splitlines() if ln.startswith("STOP ")]
        self.assertTrue(stops and f"STOP on entry to {point} " in stops[-1] + " ",
                        f"the stop at {point} did not fire:\n" + got["side"])
        self.assertNotIn("RETURNED", got["side"].split(stops[-1])[-1],
                         "the step ran to its end:\n" + got["side"])

    def assert_install_unfinished(self, got, point, version, queue, name="demo"):
        """The row is there at `version`, marked unfinished, and every reading
        a person has names it so."""
        self.assert_stopped(got, point)
        row = got["row"]
        self.assertIsNotNone(row, f"no row for {name}: nothing names the stop\n"
                             + repr(got))
        self.assertEqual(row["version"], version, repr(got))
        self.assertTrue((row["degraded"] or "").startswith("unfinished: "),
                        f"the row reads {row['degraded']!r}\n" + repr(got))
        list_rc, listed = got["list"]
        self.assertEqual(list_rc, 0, listed)
        record = got["stopped_install_record"]
        if record:
            self.assertIn("[stopped install — not installed]", listed)
            self.assertIn(f"{name} is not installed", listed)
        else:
            self.assertIn("[DEGRADED: unfinished: ", listed)
        for key in ("verify_all", "verify"):
            rc, said = got[key]
            self.assertEqual(rc, 1, f"{key}: {said}")
            if record and key == "verify_all":
                self.assertIn("stopped install", said.lower())
                self.assertIn("Finish the install with:", said)
                self.assertIn("Or take it back out with:", said)
                self.assertNotIn(f"sudo pkm reinstall {name}", said)
            else:
                self.assertIn("did not finish", said, f"{key}: {said}")
        self.assertEqual(got["queue"], repr(queue), repr(got))

    def assert_removal_unfinished(self, got, point):
        """The removal's record is open: pkm list and pkm verify name it with
        the command that finishes it, and pkm upgrade offers nothing."""
        self.assert_stopped(got, point)
        list_rc, listed = got["list"]
        self.assertIn("Unfinished removals (1)", listed, listed)
        self.assertIn("pkm remove --finish demo", listed, listed)
        for key in ("verify_all", "verify"):
            rc, said = got[key]
            self.assertEqual(rc, 1, f"{key}: {said}")
            self.assertIn("demo 1.0 — its removal began at", said, f"{key}: {said}")
            self.assertIn("pkm remove --finish demo", said, f"{key}: {said}")
        self.assertEqual(got["queue"], "[]", repr(got))


class AFreshInstallStoppedBeforeItsRow(_StopCase):

    def _fire(self, attr, nth=1):
        with tempfile.TemporaryDirectory(prefix="stoprow-") as tmp:
            s = _Scratch(tmp)
            a10 = _archive(tmp, "1.0")
            s.child(f"kill_on(inst, {attr!r}, {nth})\ninstall('demo', {str(a10)!r})\n")
            return s.readings("1.0")

    def test_a_stop_before_its_first_file_reads_unfinished(self):
        self.assert_install_unfinished(self._fire("_purge_stale_bytecode"),
                                       "_purge_stale_bytecode call 1", "1.0", [("demo", "1.0", "1.0")])

    def test_a_stop_after_its_deploy_reads_unfinished(self):
        self.assert_install_unfinished(self._fire("_stamp_deployed_python_sources"),
                                       "_stamp_deployed_python_sources call 1", "1.0", [("demo", "1.0", "1.0")])


class TheMediumsPackagePhaseStoppedBeforeARow(_StopCase):

    def test_the_second_package_reads_unfinished(self):
        with tempfile.TemporaryDirectory(prefix="stoprow-") as tmp:
            s = _Scratch(tmp)
            a10 = _archive(tmp, "1.0")
            b10 = _archive(tmp, "1.0", name="demo2")
            s.child(
                "from installer.backend import packages\n"
                "packages.get_group_packages = lambda groups, archive_dir, "
                f"package_dir=None: [('demo', '1.0', {str(a10)!r}), "
                f"('demo2', '1.0', {str(b10)!r})]\n"
                "kill_on(inst, '_stamp_deployed_python_sources', 2)\n"
                f"side.write('PHASE RETURNED %r\\n' % (packages.install_packages("
                f"root, {str(tmp)!r}, ['core']),))\n")
            got = s.readings("1.0", name="demo2")
            first = s.row("demo")
        self.assertEqual(first, {"version": "1.0", "degraded": None}, repr(got))
        self.assert_install_unfinished(got, "_stamp_deployed_python_sources call 2",
                                       "1.0", [("demo2", "1.0", "1.0")],
                                       name="demo2")


class ARemovalStoppedBeforeItsRecord(_StopCase):

    def _fire(self, body):
        with tempfile.TemporaryDirectory(prefix="stoprow-") as tmp:
            s = _Scratch(tmp)
            a10 = _archive(tmp, "1.0", hook=False)
            s.child(f"install('demo', {str(a10)!r})\n")
            s.child(body)
            return s.readings("1.0")

    WALK_STOP = (
        "def stop_here(i, n, p):\n"
        "    side.write('STOP on entry to the walk call 1\\n')\n"
        "    os.kill(os.getpid(), signal.SIGKILL)\n"
        "ok, msg = rem.PackageRemover(db).remove('demo', on_file=stop_here)\n"
        "side.write('REMOVE RETURNED %r\\n' % (ok,))\n")

    def test_a_stop_in_its_file_walk_reads_unfinished(self):
        self.assert_removal_unfinished(self._fire(self.WALK_STOP), "the walk call 1")

    def test_finish_completes_a_removal_stopped_in_its_walk(self):
        with tempfile.TemporaryDirectory(prefix="stoprow-") as tmp:
            s = _Scratch(tmp)
            a10 = _archive(tmp, "1.0", hook=False)
            s.child(f"install('demo', {str(a10)!r})\n")
            s.child(self.WALK_STOP)
            s.child("record = db.open_removals('demo')[-1]\n"
                    "side.write('FINISH %r\\n' % "
                    "(rem.PackageRemover(db).finish_removal(record),))\n")
            got = s.readings("1.0")
            on_disk = (s.root / "usr/bin/demo").exists()
        self.assertIn("FINISH False", got["side"], got["side"])
        self.assertIsNone(got["row"], repr(got))
        self.assertFalse(on_disk, repr(got))
        self.assertNotIn("Unfinished removals", got["list"][1])
        self.assertEqual(got["verify_all"][0], 0, got["verify_all"][1])

    def test_a_stop_after_its_file_walk_reads_unfinished(self):
        self.assert_removal_unfinished(self._fire(
            "kill_on(rem.PackageRemover, '_record_removal_and_finish')\n"
            "ok, msg = rem.PackageRemover(db).remove('demo')\n"
            "side.write('REMOVE RETURNED %r\\n' % (ok,))\n"), "_record_removal_and_finish call 1")


class AnUpgradeOrAReinstallStoppedBetweenItsRows(_StopCase):
    """pkm upgrade's step and pkm reinstall's step: the same call."""

    def _fire(self, version, kill, first="install('demo', {a10!r})\n"):
        with tempfile.TemporaryDirectory(prefix="stoprow-") as tmp:
            s = _Scratch(tmp)
            a10 = _archive(tmp, "1.0")
            target = _archive(tmp, version) if version != "1.0" else a10
            s.child(first.format(a10=str(a10)))
            s.child(kill + STEP.format(archive=str(target)))
            return s.readings(version)

    def test_an_upgrade_stopped_in_the_old_payload_s_walk_reads_unfinished(self):
        got = self._fire("1.1", "kill_on(os, 'remove')\n")
        self.assert_install_unfinished(got, "remove call 1", "1.0", [("demo", "1.0", "1.1")])

    def test_an_upgrade_stopped_before_the_new_row_reads_unfinished(self):
        got = self._fire("1.1", "kill_on(inst.PackageInstaller, 'install')\n")
        self.assert_install_unfinished(got, "install call 1", "1.0", [("demo", "1.0", "1.1")])

    def test_an_upgrade_stopped_after_the_new_deploy_reads_unfinished(self):
        got = self._fire("1.1", "kill_on(inst, '_stamp_deployed_python_sources')\n")
        self.assert_install_unfinished(got, "_stamp_deployed_python_sources call 1", "1.1", [("demo", "1.1", "1.1")])

    def test_a_reinstall_stopped_before_the_new_row_reads_unfinished(self):
        got = self._fire("1.0", "kill_on(inst.PackageInstaller, 'install')\n")
        self.assert_install_unfinished(got, "install call 1", "1.0", [("demo", "1.0", "1.0")])

    def test_a_reinstall_of_a_marked_row_keeps_it_marked_until_it_finishes(self):
        got = self._fire(
            "1.0", "kill_on(inst.PackageInstaller, 'install')\n",
            first="kill_on(inst, 'run_canonical_hooks', 2)\ninstall('demo', {a10!r})\n")
        self.assert_install_unfinished(got, "install call 1", "1.0", [("demo", "1.0", "1.0")])

    def test_a_step_that_runs_to_its_end_reads_whole(self):
        with tempfile.TemporaryDirectory(prefix="stoprow-") as tmp:
            s = _Scratch(tmp)
            a10, a11 = _archive(tmp, "1.0"), _archive(tmp, "1.1")
            s.child(f"install('demo', {str(a10)!r})\n")
            s.child(STEP.format(archive=str(a11)))
            got = s.readings("1.1")
        self.assertIn("STEP RETURNED True", got["side"], got["side"])
        self.assertEqual(got["row"], {"version": "1.1", "degraded": None}, repr(got))
        self.assertEqual(got["verify"][0], 0, got["verify"][1])
        self.assertEqual(got["queue"], "[]", repr(got))


class BothCommandsTakeTheOneStep(unittest.TestCase):
    """pkm upgrade and pkm reinstall replace a package by the same call."""

    def test_the_step_is_called_by_both(self):
        source = (REPO_ROOT / "pkm" / "cli.py").read_text()
        upgrade = source[source.index("def cmd_upgrade("):]
        upgrade = upgrade[:upgrade.index("\ndef ")]
        reinstall = source[source.index("def cmd_reinstall("):]
        reinstall = reinstall[:reinstall.index("\ndef ")]
        for name, body in (("cmd_upgrade", upgrade), ("cmd_reinstall", reinstall)):
            self.assertIn("_replace_installed(", body, name)
            self.assertNotIn("run_pre_remove_hook=False", body, name)


if __name__ == "__main__":
    unittest.main()
