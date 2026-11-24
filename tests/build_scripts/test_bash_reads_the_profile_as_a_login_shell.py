# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""bash is built so that a login shell started with -c reads the login profile.

The desktop session relaunches itself through the person's login shell, its
argv[0] beginning with '-' and the command given with -c, so that what
/etc/profile and /etc/profile.d add (PATH entries, EDITOR, the locale) reaches
every app started from the desktop. bash reads those files in that form only
when it is built with NON_INTERACTIVE_LOGIN_SHELLS (config-top.h); without it
only the --login option makes a shell that is not interactive read them.

Both of bash's build paths are checked by running them: the bash tier's
configure() from build.sh, against a stand-in ./configure that records its
arguments, and the Python builder's configure command, composed from
package.yml by the autotools style.
"""

from __future__ import annotations

import importlib
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

RECIPE = REPO_ROOT / "packages" / "core" / "bash"
DEFINE = "-DNON_INTERACTIVE_LOGIN_SHELLS"


class BashIsBuiltToReadTheProfileAsALoginShell(unittest.TestCase):

    def test_the_bash_tier_configure_passes_the_define(self):
        with tempfile.TemporaryDirectory() as tmp:
            record = Path(tmp) / "args"
            stand_in = Path(tmp) / "configure"
            stand_in.write_text(textwrap.dedent(f"""\
                #!/bin/bash
                printf '%s\\n' "$@" > {record}
                printf 'CPPFLAGS=%s\\n' "${{CPPFLAGS:-}}" >> {record}
                """))
            stand_in.chmod(0o755)
            env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": tmp}
            proc = subprocess.run(
                ["/bin/bash", "-c", f"source {RECIPE / 'build.sh'} && configure"],
                cwd=tmp, env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            args = record.read_text().splitlines()
            self.assertIn(f"CPPFLAGS={DEFINE}", args,
                          f"build.sh's configure() does not pass {DEFINE}: {args}")

    def test_the_python_builder_configure_passes_the_define(self):
        parser = importlib.import_module("igos-build.parser")
        styles = importlib.import_module("igos-build.styles.autotools")
        pkg = parser.parse_template(RECIPE / "package.yml")
        commands = styles.AutotoolsStyle().configure(pkg).commands
        self.assertTrue(any(f"CPPFLAGS={DEFINE}" in c for c in commands),
                        f"package.yml's configure does not pass {DEFINE}: {commands}")


if __name__ == "__main__":
    unittest.main()
