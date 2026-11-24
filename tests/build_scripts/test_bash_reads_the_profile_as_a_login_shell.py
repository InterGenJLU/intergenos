# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""bash is built so that a login shell started with -c reads the login profile,
and so that a shell started with no PATH never searches its working directory.

The desktop session relaunches itself through the person's login shell, its
argv[0] beginning with '-' and the command given with -c, so that what
/etc/profile and /etc/profile.d add (PATH entries, EDITOR, the locale) reaches
every app started from the desktop. bash reads those files in that form only
when it is built with NON_INTERACTIVE_LOGIN_SHELLS (config-top.h); without it
only the --login option makes a shell that is not interactive read them.

A shell whose environment has no PATH sets DEFAULT_PATH_VALUE (config-top.h).
Upstream's value ends in '.', so such a shell runs a program from its working
directory by name. The build sets it to the PATH /etc/environment gives every
login session (the intergenos-default-settings recipe writes that file).

Both of bash's build paths are checked by running them: the bash tier's
configure() from build.sh, and the Python builder's configure command composed
from package.yml by the autotools style, each against a stand-in ./configure
that records its arguments. The CPPFLAGS value is then split by /bin/sh, as
make hands every compile line to the shell, to read what the compiler gets.
"""

from __future__ import annotations

import importlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

RECIPE = REPO_ROOT / "packages" / "core" / "bash"
SESSION_ENVIRONMENT_RECIPE = (REPO_ROOT / "packages" / "core"
                              / "intergenos-default-settings" / "build.sh")
DEFINE = "-DNON_INTERACTIVE_LOGIN_SHELLS"
PATH_DEFINE = "-DDEFAULT_PATH_VALUE="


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


def _bash_tier_args() -> list[str]:
    return _configure_args(f"source {RECIPE / 'build.sh'} && configure")


def _python_builder_args() -> list[str]:
    parser = importlib.import_module("igos-build.parser")
    styles = importlib.import_module("igos-build.styles.autotools")
    pkg = parser.parse_template(RECIPE / "package.yml")
    commands = styles.AutotoolsStyle().configure(pkg).commands
    configure = [c for c in commands if c.startswith("./configure")]
    if len(configure) != 1:
        raise AssertionError(f"not one ./configure command: {commands}")
    return _configure_args(configure[0])


def _compiler_words(args: list[str]) -> list[str]:
    """The CPPFLAGS words as the compiler gets them from make's shell."""
    values = [a[len("CPPFLAGS="):] for a in args if a.startswith("CPPFLAGS=")]
    if len(values) != 1:
        raise AssertionError(f"not one CPPFLAGS argument: {args}")
    proc = subprocess.run(["/bin/sh", "-c", "printf '%s\\0' " + values[0]],
                          env={"PATH": "/usr/bin:/bin"}, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise AssertionError(f"/bin/sh refused CPPFLAGS {values[0]!r}: {proc.stderr}")
    return proc.stdout.split("\0")[:-1]


def _session_path() -> str:
    lines = [line for line in SESSION_ENVIRONMENT_RECIPE.read_text().splitlines()
             if line.startswith("PATH=")]
    if len(lines) != 1:
        raise AssertionError(f"not one PATH= line in {SESSION_ENVIRONMENT_RECIPE}: {lines}")
    return lines[0][len("PATH="):]


class BashIsBuiltToReadTheProfileAsALoginShell(unittest.TestCase):

    def test_the_bash_tier_configure_passes_the_define(self):
        words = _compiler_words(_bash_tier_args())
        self.assertIn(DEFINE, words,
                      f"build.sh's configure() does not pass {DEFINE}: {words}")

    def test_the_python_builder_configure_passes_the_define(self):
        words = _compiler_words(_python_builder_args())
        self.assertIn(DEFINE, words,
                      f"package.yml's configure does not pass {DEFINE}: {words}")


class AShellStartedWithNoPathNeverSearchesItsWorkingDirectory(unittest.TestCase):

    def _default_path(self, words: list[str], where: str) -> list[str]:
        values = [w[len(PATH_DEFINE):] for w in words if w.startswith(PATH_DEFINE)]
        self.assertEqual(len(values), 1,
                         f"{where} does not set DEFAULT_PATH_VALUE once: {words}")
        literal = values[0]
        self.assertTrue(len(literal) > 2 and literal[0] == literal[-1] == '"',
                        f"{where}: DEFAULT_PATH_VALUE is not a C string literal: {literal!r}")
        elements = literal[1:-1].split(":")
        for element in elements:
            self.assertTrue(element.startswith("/"),
                            f"{where}: DEFAULT_PATH_VALUE element {element!r} is not an "
                            f"absolute directory ('.' and an empty element both mean "
                            f"the working directory): {literal}")
        return elements

    def test_the_bash_tier_default_path_is_the_session_path(self):
        elements = self._default_path(_compiler_words(_bash_tier_args()),
                                      "build.sh's configure()")
        self.assertEqual(":".join(elements), _session_path())

    def test_the_python_builder_default_path_is_the_session_path(self):
        elements = self._default_path(_compiler_words(_python_builder_args()),
                                      "package.yml's configure")
        self.assertEqual(":".join(elements), _session_path())


if __name__ == "__main__":
    unittest.main()
