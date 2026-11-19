# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The Welcomer's install step ships the previews or stops and says why.

The previews are the examples the Appearance and Layout pages draw for each
choice, so a package without them is a Welcomer whose choice pages draw
nothing. do_install used to copy them only when previews/ was present and
not empty, and it discarded the copy's errors and its exit status
(`cp -a previews/. ... 2>/dev/null || true`): a source tree without the
directory, with an empty one or with one the copy could not read produced a
package and a successful install step either way.

Each case runs the recipe's real do_install the way the builder's install
phase runs it (`source build.sh`, then the function), in a source tree of the
case's own holding a stand-in for every other file the step installs, into a
DESTDIR of the case's own. A tree with no previews/, an empty one, one that
cannot be read and one whose copy fails must each end the step with a
non-zero status and a line that names what is wrong; a complete tree must
install every preview, byte for byte.
"""

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BUILD_SH = REPO_ROOT / "packages/desktop/intergen-welcome/build.sh"

# The builder's install phase for a build.sh package (igos-build/styles/
# custom.py, CustomStyle.install), without the package-function preamble,
# which do_install does not use.
INSTALL_PHASE = (
    'source "$1" && if declare -f do_install >/dev/null 2>&1; then do_install; '
    'else echo "FATAL: $1 defines no do_install()" >&2; exit 1; fi'
)

# `install -mNNN <bare-file> <dest>` inside do_install: a source that is a
# bare relative name comes from the extracted tarball root.
_INSTALL_SRC = re.compile(r"^\s*install\s+-m\s*\d+\s+([A-Za-z0-9_.@+][A-Za-z0-9_.@+-]*)\s")


def _do_install_inputs() -> list[str]:
    text = BUILD_SH.read_text(encoding="utf-8")
    body = re.search(r"^do_install\(\)\s*\{(.*?)^\}", text, re.S | re.M)
    assert body, "build.sh has no do_install() function"
    found = []
    for line in body.group(1).splitlines():
        match = _INSTALL_SRC.match(line)
        if match and match.group(1) not in found:
            found.append(match.group(1))
    return found


class ThePreviewsAreRequired(unittest.TestCase):

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="iw-previews-"))
        self.addCleanup(shutil.rmtree, self.root)
        self.src = self.root / "src"
        self.dest = self.root / "dest"
        self.home = self.root / "home"
        for directory in (self.src, self.dest, self.home):
            directory.mkdir()
        inputs = _do_install_inputs()
        # The step installs these before the previews; without a stand-in for
        # each, every case would stop at an earlier `install: cannot stat`.
        for name in ("intergen-welcome.py", "intergen-welcome-privhelper",
                     "net_diagnostics.py"):
            self.assertIn(name, inputs)
        for name in inputs:
            (self.src / name).write_text(f"stand-in for {name}\n", encoding="utf-8")

    def _previews(self, files):
        previews = self.src / "previews"
        previews.mkdir()
        for name, data in files.items():
            (previews / name).write_bytes(data)
        return previews

    def _run_install(self):
        return subprocess.run(
            ["/bin/bash", "-c", INSTALL_PHASE, "bash", str(BUILD_SH)],
            cwd=self.src, capture_output=True, text=True, timeout=60,
            env={"PATH": "/usr/bin:/bin", "HOME": str(self.home),
                 "LC_ALL": "C", "DESTDIR": str(self.dest)},
        )

    def _assert_stopped(self, proc, line):
        self.assertNotEqual(proc.returncode, 0,
                            "the install step succeeded without the previews; "
                            f"stderr: {proc.stderr!r}")
        self.assertIn(line, proc.stderr)
        # The step ended there: the launcher it writes after the previews
        # was never written.
        self.assertFalse((self.dest / "usr/bin/intergen-welcome").exists())

    def _assert_not_root(self):
        self.assertNotEqual(
            os.geteuid(), 0,
            "this case makes a file unreadable by its mode, which binds no "
            "process running as root; run the suite as an ordinary user")

    def test_a_tree_without_previews_ends_the_install_and_says_so(self):
        proc = self._run_install()
        self._assert_stopped(
            proc, "intergen-welcome: the source tree has no previews/ directory")

    def test_an_empty_previews_directory_ends_the_install_and_says_so(self):
        self._previews({})
        proc = self._run_install()
        self._assert_stopped(
            proc, "intergen-welcome: previews/ in the source tree is empty")

    def test_an_unreadable_previews_directory_ends_the_install_and_says_so(self):
        self._assert_not_root()
        previews = self._previews({"stock.png": b"\x89PNG stand-in\n"})
        previews.chmod(0o000)
        self.addCleanup(previews.chmod, 0o755)
        with self.assertRaises(PermissionError):
            os.listdir(previews)
        proc = self._run_install()
        self._assert_stopped(
            proc, "intergen-welcome: previews/ in the source tree cannot be read")

    def test_a_copy_that_fails_ends_the_install_and_says_so(self):
        self._assert_not_root()
        previews = self._previews({"a.png": b"\x89PNG a\n", "b.png": b"\x89PNG b\n"})
        (previews / "b.png").chmod(0o000)
        with self.assertRaises(PermissionError):
            (previews / "b.png").open("rb")
        proc = self._run_install()
        self._assert_stopped(proc, "intergen-welcome: copying previews/ into ")
        self.assertIn("/usr/libexec/intergen-welcome/previews/ failed", proc.stderr)
        # The copy's own error reaches the build log; it used to be discarded.
        self.assertRegex(proc.stderr, r"cp: .*b\.png")

    def test_a_complete_tree_installs_every_preview(self):
        files = {".gitkeep": b"", "layout-stock.png": b"\x89PNG stock\n",
                 "theme-01.png": b"\x89PNG one\n"}
        self._previews(files)
        proc = self._run_install()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        installed = self.dest / "usr/libexec/intergen-welcome/previews"
        self.assertEqual(sorted(p.name for p in installed.iterdir()), sorted(files))
        for name, data in files.items():
            self.assertEqual((installed / name).read_bytes(), data, name)
        self.assertTrue((self.dest / "usr/bin/intergen-welcome").is_file())
