# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The Welcomer's post-install hook says when a refresh fails, and goes on.

post_install refreshes the icon cache and the desktop database after the
package's files land. Both calls discarded their errors and their exit
status (`... 2>/dev/null || true`), so a refresh that failed left the icon or
the app-grid entry stale until the next refresh and the hook's notes said
nothing. Each failure is now a line on standard error that names the refresh,
the tool's own error is kept beside it, and the hook goes on to the rest of
its work.

Each case seals the recipe's post_install with the tree's own sealer
(igos-build/hookseal.py, as the build does) and runs the sealed script with
the command pkm's archive hook runner uses (pkm/hooks.py), with stand-ins for
the two refresh tools first on PATH. The hook also runs the installed
privileged helper by its absolute path, so every case runs in a private user
and mount namespace whose /usr/libexec is an empty tmpfs holding only a
stand-in for that helper: the machine's own helper is never reached, and the
stand-in records that the hook got that far.
"""

import importlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
for _p in (str(REPO_ROOT), str(REPO_ROOT / "igos-build")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

hookseal = importlib.import_module("igos-build.hookseal")
pkm_hooks = importlib.import_module("pkm.hooks")

BUILD_SH = REPO_ROOT / "packages/desktop/intergen-welcome/build.sh"
HELPER = "/usr/libexec/intergen-welcome/intergen-welcome-privhelper"

# Run inside the namespace before the hook: an empty tmpfs over /usr/libexec,
# checked to be one, holding only the stand-in helper; then the hook command.
NAMESPACE_SETUP = (
    "set -e\n"
    "mount -t tmpfs -o mode=0755 tmpfs /usr/libexec\n"
    '[ "$(stat -f -c %T /usr/libexec)" = tmpfs ]\n'
    "mkdir /usr/libexec/intergen-welcome\n"
    f'install -m755 "$HELPER_STANDIN" {HELPER}\n'
    'exec "$@"\n'
)

TOOL = (
    "#!/usr/bin/bash\n"
    'printf "%s %s\\n" "${0##*/}" "$*" >> "$TOOL_RECORD"\n'
)
FAILING_TOOL = TOOL + 'echo "${0##*/}: stand-in failure for this case" >&2\nexit 1\n'
HELPER_STANDIN = '#!/usr/bin/bash\nprintf "%s\\n" "$*" >> "$HELPER_RECORD"\n'

ICON_LINE = ("intergen-welcome: refreshing the icon cache of "
             "/usr/share/icons/hicolor failed")
DESKTOP_LINE = ("intergen-welcome: refreshing the desktop database of "
                "/usr/share/applications failed")


class TheRefreshesReportAFailure(unittest.TestCase):

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="iw-post-install-"))
        self.addCleanup(shutil.rmtree, self.root)
        self.staging = self.root / "staging"
        self.tools = self.root / "tools"
        self.home = self.root / "home"
        for directory in (self.staging, self.tools, self.home):
            directory.mkdir()
        sealed = hookseal.seal_into_staging(
            self.staging, BUILD_SH, "intergen-welcome", "1.0")
        self.assertIn("post_install", sealed)
        self.script = pkm_hooks.archive_lifecycle_hook_path(
            self.staging, "post_install")
        self.assertIsNotNone(self.script)
        self.helper_standin = self.root / "helper-standin"
        self.helper_standin.write_text(HELPER_STANDIN, encoding="utf-8")
        self.tool_record = self.root / "tool-record"
        self.helper_record = self.root / "helper-record"

    def _tool(self, name, failing):
        path = self.tools / name
        path.write_text(FAILING_TOOL if failing else TOOL, encoding="utf-8")
        path.chmod(0o755)

    def _run_hook(self):
        command = pkm_hooks._archive_lifecycle_command(self.script)
        return subprocess.run(
            ["unshare", "--user", "--map-root-user", "--mount",
             "/usr/bin/bash", "-c", NAMESPACE_SETUP, "namespace", *command],
            capture_output=True, text=True, timeout=60,
            env={"PATH": f"{self.tools}:/usr/sbin:/usr/bin", "HOME": str(self.home),
                 "LC_ALL": "C", "TOOL_RECORD": str(self.tool_record),
                 "HELPER_RECORD": str(self.helper_record),
                 "HELPER_STANDIN": str(self.helper_standin)},
        )

    def _assert_went_on(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stderr)
        # Both refreshes were asked for, and the hook reached the helper.
        self.assertEqual(
            self.tool_record.read_text(encoding="utf-8").splitlines(),
            ["gtk-update-icon-cache --quiet --force /usr/share/icons/hicolor",
             "update-desktop-database -q /usr/share/applications"])
        self.assertEqual(self.helper_record.read_text(encoding="utf-8"),
                         "dns-reapply-selection\n")

    def test_a_failed_icon_cache_refresh_is_reported_and_the_hook_goes_on(self):
        self._tool("gtk-update-icon-cache", failing=True)
        self._tool("update-desktop-database", failing=False)
        proc = self._run_hook()
        self._assert_went_on(proc)
        self.assertIn(ICON_LINE, proc.stderr)
        self.assertIn("gtk-update-icon-cache: stand-in failure for this case",
                      proc.stderr)
        self.assertNotIn(DESKTOP_LINE, proc.stderr)

    def test_a_failed_desktop_database_refresh_is_reported_and_the_hook_goes_on(self):
        self._tool("gtk-update-icon-cache", failing=False)
        self._tool("update-desktop-database", failing=True)
        proc = self._run_hook()
        self._assert_went_on(proc)
        self.assertIn(DESKTOP_LINE, proc.stderr)
        self.assertIn("update-desktop-database: stand-in failure for this case",
                      proc.stderr)
        self.assertNotIn(ICON_LINE, proc.stderr)

    def test_refreshes_that_succeed_say_nothing(self):
        self._tool("gtk-update-icon-cache", failing=False)
        self._tool("update-desktop-database", failing=False)
        proc = self._run_hook()
        self._assert_went_on(proc)
        self.assertNotIn("intergen-welcome:", proc.stderr)
