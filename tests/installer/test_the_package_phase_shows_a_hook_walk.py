#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The system installer's package phase shows what the recording of a
post-install script is doing while it runs.

A package that ships a post_install script is installed between two walks of
the install root (pkm/hookrecord.py), and what appeared between them is
recorded as the package's own. pkm's command line says what is walked before
the first walk and shows a count while each walk runs. The installer's
package phase (installer/backend/packages.py install_packages) passed pkm no
reporter, so the walks printed nothing there: on a target with the host's
/usr/share bound under it each walk lasted 1.8 s, and not one line reached
the text installer's terminal, or the backend's journal that the graphical
installer's live log pane follows, while either ran. The package's own line
stood on the screen for both.
"""
import io
import shutil
import tarfile
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from installer.backend.packages import install_packages

HOOK = (
    'mkdir -p "$PKM_PACKAGE_ROOT/var/cache/demo"\n'
    'printf generated > "$PKM_PACKAGE_ROOT/var/cache/demo/index"\n'
)


def _archive(tmp):
    """A demo archive with a post_install script, in the shape pkm's own hook
    tests build."""
    stg = Path(tmp) / "stg"
    (stg / "usr/bin").mkdir(parents=True)
    (stg / "usr/bin/demo").write_text("payload\n")
    (stg / ".PKGINFO").write_text("pkgname = demo\npkgver = 1.0\n")
    scripts = stg / ".scripts"
    scripts.mkdir()
    hook = scripts / "post_install.sh"
    hook.write_text("#!/bin/bash\nset -e\n" + HOOK)
    hook.chmod(0o755)
    arc = Path(tmp) / "demo-1.0.igos.tar.gz"
    with tarfile.open(arc, "w:gz") as tf:
        tf.add(stg, arcname=".")
    return arc


class ThePackagePhaseShowsAHookWalk(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="forge-walk-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.target = self.tmp / "target"
        self.target.mkdir()
        self.archive = _archive(self.tmp)

    def run_phase(self):
        """The phase's own loop, database and installer on a scratch target;
        only the queue's source is the one archive."""
        out, err = io.StringIO(), io.StringIO()
        with patch("installer.backend.packages.get_group_packages",
                   return_value=[("demo", "1.0", self.archive)]), \
                redirect_stdout(out), redirect_stderr(err):
            result = install_packages(str(self.target), str(self.tmp),
                                      ["core"])
        self.assertEqual(result[:2], (1, 0), (result, err.getvalue()))
        self.assertEqual(result[3], ["demo"])
        return out.getvalue().splitlines()

    def test_the_walk_is_declared_before_it_starts(self):
        lines = self.run_phase()
        declared = [i for i, line in enumerate(lines)
                    if "Recording what demo's post-install script writes: "
                       "walking " in line]
        self.assertEqual(len(declared), 1,
                         "\n".join(lines) or "the phase printed nothing")
        first = [i for i, line in enumerate(lines)
                 if "before the script" in line]
        self.assertTrue(first, "\n".join(lines))
        self.assertLess(declared[0], first[0])

    def test_each_walk_shows_its_count_and_the_second_its_share(self):
        lines = self.run_phase()
        before = [line for line in lines
                  if "before the script" in line and " entries" in line]
        after = [line for line in lines
                 if "after the script" in line and " entries" in line]
        self.assertTrue(before, "the walk before the script showed no "
                                "count:\n" + "\n".join(lines))
        self.assertTrue(after, "the walk after the script showed no "
                               "count:\n" + "\n".join(lines))
        self.assertTrue(any("%" in line for line in after), "\n".join(after))
        self.assertTrue(before[-1].rstrip().endswith("done"), before[-1])
        self.assertTrue(after[-1].rstrip().endswith("done"), after[-1])


if __name__ == "__main__":
    unittest.main()
