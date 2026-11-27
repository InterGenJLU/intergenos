# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The image build refuses an image whose default installation misses a basic
function.

scripts/preflight-install-set.py --kept-list resolves the installation a
person gets when they change nothing from the staged archives, by the
installer's own resolver, and fails when it carries no package for a row of
the kept list; a kept list that is absent, empty or holds no row is refused
rather than taken for a list with nothing in it. These cases build real gzip
archives and a small recipe tree and run the real audit script as a program.

The image build passes the list at its call of the audit
(scripts/build-squashfs.sh); the last cases hold that call to the basic-set
recipe's README, so the check cannot drop out of the build unnoticed.
"""

import io
import re
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
AUDIT = REPO_ROOT / "scripts" / "preflight-install-set.py"
BUILD = REPO_ROOT / "scripts" / "build-squashfs.sh"
KEPT_LIST = "desktop/intergenos-basic-set/README"

KEPT = """Kept list
---------

  read the news: reader
  a core function: corelib
"""


def _archive(path: Path, name, version):
    with tarfile.open(path, "w:gz") as tar:
        payload = b"payload\n"
        member = tarfile.TarInfo(f"./usr/bin/{name}")
        member.size = len(payload)
        tar.addfile(member, io.BytesIO(payload))
        body = f"pkgname={name}\npkgver={version}\n".encode()
        info = tarfile.TarInfo("./.PKGINFO")
        info.size = len(body)
        tar.addfile(info, io.BytesIO(body))


def _recipe(packages: Path, tier, name, runtime=()):
    d = packages / tier / name
    d.mkdir(parents=True)
    deps = "".join(f"  - {dep}\n" for dep in runtime)
    (d / "package.yml").write_text(
        f'name: {name}\nversion: "1.0"\nrelease: 1\ntier: {tier}\n'
        f"dependencies:\n  runtime:{' []' if not runtime else ''}\n{deps}")


class _Audit(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.archives = self.tmp / "archives"
        self.packages = self.tmp / "packages"
        self.archives.mkdir()
        self.packages.mkdir()
        self.kept = self.tmp / "README"
        self.kept.write_text(KEPT)

    def tearDown(self):
        self._tmp.cleanup()

    def tree(self, meta_pulls_the_reader=True):
        _recipe(self.packages, "core", "corelib")
        _recipe(self.packages, "base", "tool")
        _recipe(self.packages, "desktop", "meta",
                ["reader"] if meta_pulls_the_reader else [])
        _recipe(self.packages, "extra", "reader")
        for name in ("corelib", "tool", "meta", "reader"):
            _archive(self.archives / f"{name}-1.0.igos.tar.gz", name, "1.0")

    def audit(self, kept_list):
        return subprocess.run(
            [sys.executable, "-B", str(AUDIT), "--archive-dir",
             str(self.archives), "--packages-dir", str(self.packages),
             "--strict-tier", "--kept-list", str(kept_list)],
            capture_output=True, text=True, stdin=subprocess.DEVNULL)


class TestTheDefaultInstallationIsHeldToTheKeptList(_Audit):
    def test_a_default_installation_that_carries_the_list_passes(self):
        self.tree()
        run = self.audit(self.kept)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("kept list: 2 functions", run.stdout)
        self.assertIn("the default installation carrying every kept function",
                      run.stdout)

    def test_a_default_installation_that_misses_a_function_is_refused(self):
        self.tree(meta_pulls_the_reader=False)
        run = self.audit(self.kept)
        self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
        refusals = [line for line in run.stderr.splitlines()
                    if "KEPT-LIST:" in line]
        self.assertEqual(len(refusals), 4, run.stderr)  # each vendor case
        self.assertTrue(all("'read the news' (any one of: reader)" in line
                            for line in refusals), refusals)
        self.assertNotIn("'a core function'", run.stderr)


class TestAKeptListThatCannotBeReadIsRefused(_Audit):
    def assertRefused(self, run, reason):
        self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
        self.assertIn("ERROR: refusing:", run.stderr)
        self.assertIn(reason, run.stderr)

    def test_an_absent_list(self):
        self.tree()
        self.assertRefused(self.audit(self.tmp / "no-such-README"),
                           "cannot be read")

    def test_an_empty_list(self):
        self.tree()
        self.kept.write_text("")
        self.assertRefused(self.audit(self.kept), "headings, not one")

    def test_a_list_that_holds_no_row(self):
        self.tree()
        self.kept.write_text("Kept list\n---------\n\nNothing here yet.\n")
        self.assertRefused(self.audit(self.kept), "holds no row")

    def test_a_row_that_does_not_read_as_one(self):
        self.tree()
        self.kept.write_text(KEPT + "  read the news reader\n")
        self.assertRefused(self.audit(self.kept), "is not a kept-list row")


_CALL = re.compile(r'python3 "\$ISET_SCRIPT"(?P<args>[^)]*)\)')


def _the_kept_list_the_build_passes(text):
    """The file the image build's call of the audit names after --kept-list,
    with $PKGS_DIR as written, or None when the call carries none; refuses a
    build that calls the audit other than once."""
    calls = _CALL.findall(text)
    if len(calls) != 1:
        raise AssertionError(f"the build calls the audit {len(calls)} times, "
                             f"not once")
    found = re.search(r'--kept-list "([^"]+)"', calls[0])
    return found.group(1) if found else None


class TestTheImageBuildPassesTheRecipesKeptList(unittest.TestCase):
    def test_the_call_names_the_basic_set_recipes_readme(self):
        text = BUILD.read_text(encoding="utf-8")
        self.assertEqual(_the_kept_list_the_build_passes(text),
                         f"$PKGS_DIR/{KEPT_LIST}")
        self.assertIn('PKGS_DIR="$PROJECT_DIR/packages"', text)
        self.assertTrue((REPO_ROOT / "packages" / KEPT_LIST).is_file())

    def test_a_call_without_the_list_is_seen(self):
        text = ('iset_out="$(python3 "$ISET_SCRIPT" --archive-dir "$A" '
                '--packages-dir "$PKGS_DIR" --strict-tier 2>&1)"')
        self.assertIsNone(_the_kept_list_the_build_passes(text))

    def test_a_call_naming_another_file_is_seen(self):
        text = ('iset_out="$(python3 "$ISET_SCRIPT" --archive-dir "$A" '
                '--kept-list "$PKGS_DIR/desktop/other/README" 2>&1)"')
        self.assertNotEqual(_the_kept_list_the_build_passes(text),
                            f"$PKGS_DIR/{KEPT_LIST}")


if __name__ == "__main__":
    unittest.main()
