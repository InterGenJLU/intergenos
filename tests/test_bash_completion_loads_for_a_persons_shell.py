# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""bash-completion installs its loader where the login profile reads it.

The package's loader, bash_completion.sh, is what makes a shell a person
types in load the programmable completions: /etc/profile sources every
/etc/profile.d/*.sh for a login shell, and /etc/bashrc does the same for
a terminal window's shell. The loader goes to $(sysconfdir)/profile.d;
configured with --prefix=/usr alone, sysconfdir is /usr/etc, which
nothing reads, so no shell loaded a completion. Its compatibility
directory, $(sysconfdir)/bash_completion.d, moves with it to
/etc/bash_completion.d, where other packages put their completions.

Both of the recipe's build paths are checked by running them against a
stand-in ./configure that records its arguments: build.sh's configure()
and the Python builder's configure command composed from package.yml.
verify_paths names the loader, so the release audit checks it is where
it belongs.
"""

from __future__ import annotations

import importlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

RECIPE = REPO_ROOT / "packages" / "core" / "bash-completion"
SYSCONFDIR = "--sysconfdir=/etc"
LOADER = "/etc/profile.d/bash_completion.sh"


def _configure_args(command: str) -> list[str]:
    """Run a configure command against a stand-in ./configure; its argv."""
    with tempfile.TemporaryDirectory() as tmp:
        record = Path(tmp) / "args"
        stand_in = Path(tmp) / "configure"
        stand_in.write_text(f"#!/bin/bash\nprintf '%s\\0' \"$@\" > {record}\n")
        stand_in.chmod(0o755)
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": tmp}
        proc = subprocess.run(["/bin/bash", "-c", command], cwd=tmp, env=env,
                              stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=60)
        if proc.returncode != 0:
            raise AssertionError(f"{command!r} exited {proc.returncode}: {proc.stderr}")
        return record.read_text().split("\0")[:-1]


class TheLoaderGoesWhereTheProfileReadsIt(unittest.TestCase):

    def test_build_sh_configures_sysconfdir_etc(self):
        args = _configure_args(f"source {RECIPE / 'build.sh'} && configure")
        self.assertIn(SYSCONFDIR, args, f"build.sh's configure() passes {args}")

    def test_the_python_builder_configures_sysconfdir_etc(self):
        parser = importlib.import_module("igos-build.parser")
        styles = importlib.import_module("igos-build.styles.autotools")
        pkg = parser.parse_template(RECIPE / "package.yml")
        commands = styles.AutotoolsStyle().configure(pkg).commands
        configure = [c for c in commands if c.startswith("./configure")]
        self.assertEqual(len(configure), 1, f"not one ./configure command: {commands}")
        args = _configure_args(configure[0])
        self.assertIn(SYSCONFDIR, args, f"package.yml's configure passes {args}")

    def test_verify_paths_names_the_loader_and_nothing_under_usr_etc(self):
        paths = yaml.safe_load((RECIPE / "package.yml").read_text())["verify_paths"]
        self.assertIn(LOADER, paths)
        self.assertEqual([p for p in paths if p.startswith("/usr/etc")], [])


if __name__ == "__main__":
    unittest.main()
