#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The emitted Codex helper installs only after its advisory check runs."""

import importlib.util
from pathlib import Path
import shlex
import tempfile
import unittest


SPEC = importlib.util.spec_from_file_location(
    "helper_fixture", Path(__file__).with_name("test_helper_records_skipped_extension.py")
)
FIXTURE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FIXTURE)


class CodexAdvisoryCheck(unittest.TestCase):
    def run_helper(self, case):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            harness = FIXTURE._HelperHarness(root, "codex", "success")
            FIXTURE._executable(harness.bin_dir / "codex",
                                "#!/bin/sh\necho 'codex-cli fixture'\n")
            original = harness.bin_dir / "npm-original"
            (harness.bin_dir / "npm").rename(original)
            calls = root / "npm-calls.txt"
            FIXTURE._executable(
                harness.bin_dir / "npm",
                "#!/bin/sh\n"
                f"printf '%s\\n' \"$*\" >> {shlex.quote(str(calls))}\n"
                'case "$1 $2" in\n'
                '  "install --package-lock-only")\n'
                + ('    echo "registry unavailable (stand-in)" >&2; exit 73 ;;\n'
                   if case == "lock-failed" else "    exit 0 ;;\n")
                + '  "audit --audit-level=critical")\n'
                + ('    echo "critical advisory (stand-in)"; exit 1 ;;\n'
                   if case == "critical" else "    exit 0 ;;\n")
                + "esac\n"
                + f'exec {shlex.quote(str(original))} "$@"\n',
            )
            result = harness.run()
            invoked = calls.read_text().splitlines()
            print(f"CASE {case}\nPerson ran: sudo pkm install codex\n"
                  f"Offline firing: /bin/bash {harness.helper}\n"
                  "npm is a stand-in first on PATH; all writes are private.\n"
                  f"Script exit: {result.returncode}\nScript stdout:\n{result.stdout}"
                  f"Script stderr:\n{result.stderr}\nStand-in calls: {invoked}")
            return result, invoked, harness.actions()

    def test_lock_failure_refuses_before_audit_and_install(self):
        result, calls, actions = self.run_helper("lock-failed")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].startswith("install --package-lock-only "))
        self.assertNotIn("No critical security advisories.", result.stdout)
        self.assertIn("advisory check could not run", result.stdout + result.stderr)
        self.assertIn("Nothing was installed", result.stdout + result.stderr)
        self.assertIn("sudo pkm install codex", result.stdout + result.stderr)
        self.assertEqual(actions, [])

    def test_clean_check_reaches_the_pinned_install(self):
        result, calls, actions = self.run_helper("clean")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls[1], "audit --audit-level=critical")
        pin = FIXTURE._pinned_version(FIXTURE.RECIPES["codex"]["dir"] / "build.sh",
                                      "CODEX_PINNED_VERSION")
        self.assertEqual(calls[2], f"install -g @openai/codex@{pin}")
        self.assertEqual(result.stdout.count("No critical security advisories."), 1)
        self.assertIn("Codex installed!", result.stdout)
        self.assertTrue(actions)

    def test_critical_advisory_refuses_before_install(self):
        result, calls, actions = self.run_helper("critical")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1], "audit --audit-level=critical")
        self.assertNotIn("No critical security advisories.", result.stdout)
        self.assertIn("CRITICAL-severity advisories", result.stdout)
        self.assertIn("Nothing was installed", result.stdout)
        self.assertEqual(actions, [])


if __name__ == "__main__":
    unittest.main()
