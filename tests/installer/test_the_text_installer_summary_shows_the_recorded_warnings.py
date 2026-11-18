# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A warning the install recorded reaches the text installer's closing summary.

The text installer holds the InstallResult run_install returns, in-process, and
prints its summary from it. These cases run the real run_declarative with
run_install returning a recorded result and read every line the summary prints:
each warning in the backend's own words, under a title that does not report a
plain success, the security-relevant ones first, on every way the run can end.
"""

import io
import unittest
from unittest import mock

from installer.backend import disks, secureboot
from installer.backend import install as backend_install
from installer.backend.install import InstallResult
from installer.frontend import tui

SSH = ("no usable SSH public key was installed, so password authentication "
       "is still enabled for SSH")
MOK = ("retiring earlier Machine Owner Keys did not happen (RuntimeError: "
       "mokutil --delete failed: no such key); nothing was removed and the "
       "machine still trusts them")
AUDIT = ("audit log not copied to target (OSError: <boom> & co); review "
         "/var/log/igos-integrity-override.log on the install media manually "
         "before retiring it")
PANEL = ("could not enable the AI panel extension: glib-compile-schemas rc=1: "
         "no schema files found")
RESTORE = ("no restore point of the installed system was taken: the backup "
           "utility is not installed")
FIVE = [AUDIT, SSH, PANEL, RESTORE, MOK]
SECURITY_FIRST = [SSH, MOK, AUDIT, PANEL, RESTORE]
UNMOUNT = ("target /mnt/forge not unmounted (OSError: [Errno 16] Device or "
           "resource busy)")
CFG = {"locale": "en_US.UTF-8", "timezone": "UTC", "hostname": "testbox",
       "package_groups": ["core"]}


def summary_of(result, progress_lines=(), dry_run=False):
    """Run run_declarative with run_install returning result (after sending
    progress_lines through its progress callback); return (rc, every printed
    line without its timestamp), stdout and stderr in the order written."""
    stream = io.StringIO()
    reporter = tui._ForgeReporter(out=stream, err=stream)

    def run_install(*_args, progress_callback=None, **_kwargs):
        for phase, idx, message in progress_lines:
            progress_callback(phase, idx, len(backend_install.PHASE_ORDER),
                              message)
        return result

    with mock.patch.object(tui, "_reporter", reporter), \
         mock.patch.object(tui, "_load_yaml", return_value=CFG), \
         mock.patch.object(tui, "_build_verify_config_if_present",
                           return_value=None), \
         mock.patch.object(backend_install, "run_install", run_install), \
         mock.patch.object(disks, "live_media_kind", return_value=None), \
         mock.patch.object(secureboot, "allows_mok_enrollment",
                           return_value=False):
        rc = tui.run_declarative("/nonexistent/install.yaml",
                                 {"disk": "/dev/vdz"}, None, None, dry_run)
    lines = [line.split("] ", 1)[1] for line in stream.getvalue().splitlines()]
    return rc, lines


def _from(lines, word):
    (start,) = [i for i, line in enumerate(lines) if word in line][:1]
    return lines[start:]


class TestTheSummaryListsWhatTheInstallRecorded(unittest.TestCase):

    def test_five_warnings_are_listed_security_first_in_the_backends_words(self):
        rc, lines = summary_of(InstallResult(
            success=True, phase_completed="cleanup", warnings=FIVE))
        self.assertEqual(rc, 0)
        summary = _from(lines, "Install complete")
        at = [summary.index(f"⚠ warning: {w}") for w in SECURITY_FIRST]
        self.assertEqual(at, sorted(at))

    def test_the_title_is_not_a_plain_success_beside_a_warning(self):
        _rc, lines = summary_of(InstallResult(
            success=True, phase_completed="cleanup", warnings=FIVE))
        self.assertNotIn("✓ Install complete.", lines)
        title = _from(lines, "Install complete")[0]
        self.assertIn("5 warnings", title)
        self.assertFalse(title.startswith("✓"), title)

    def test_one_warning_is_counted_as_one(self):
        _rc, lines = summary_of(InstallResult(
            success=True, phase_completed="cleanup", warnings=[SSH]))
        title = _from(lines, "Install complete")[0]
        self.assertIn("1 warning", title)
        self.assertNotIn("1 warnings", title)
        self.assertIn(f"⚠ warning: {SSH}", lines)

    def test_no_warning_keeps_the_plain_success(self):
        rc, lines = summary_of(InstallResult(
            success=True, phase_completed="cleanup"))
        self.assertEqual(rc, 0)
        self.assertIn("✓ Install complete.", lines)
        self.assertFalse([line for line in lines if line.startswith("⚠")])

    def test_a_failed_install_lists_its_warnings(self):
        rc, lines = summary_of(InstallResult(
            success=False, phase_completed="packages",
            error_message="RuntimeError: the archive", warnings=[UNMOUNT]))
        self.assertEqual(rc, 1)
        self.assertIn(f"⚠ warning: {UNMOUNT}", _from(lines, "Install failed"))

    def test_an_integrity_abort_lists_its_warnings(self):
        rc, lines = summary_of(InstallResult(
            success=False, integrity_aborted_at="alpha",
            error_message="IntegrityAbort: alpha", warnings=[UNMOUNT]))
        self.assertEqual(rc, 1)
        self.assertIn(f"⚠ warning: {UNMOUNT}",
                      _from(lines, "aborted during integrity verification"))

    def test_a_dry_run_lists_its_warnings_under_a_qualified_line(self):
        rc, lines = summary_of(InstallResult(
            success=False, dry_run_complete=True, warnings=[UNMOUNT]),
            dry_run=True)
        self.assertEqual(rc, 0)
        summary = _from(lines, "Dry run complete")
        self.assertFalse(summary[0].startswith("✓"), summary[0])
        self.assertIn("1 warning", summary[0])
        self.assertIn(f"⚠ warning: {UNMOUNT}", summary)


if __name__ == "__main__":
    unittest.main()
