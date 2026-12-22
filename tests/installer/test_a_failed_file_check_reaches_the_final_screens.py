# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A failed check of the installed files reaches the install's final screens.

After the post-install hooks, run_install records every installed file's
checksum as the file now stands (packages.reconcile_checksums), so a later
integrity check does not flag what the hooks legitimately changed. The step is
not fatal: when it raises, the install goes on. Its failure was written as a
'warning: ' progress line only, so the install result's warnings never held it
and neither final screen listed it: the person read "Install complete" with no
word that the installed system's checksums were left as the archives had them.

The first cases drive the real run_install with every backend module replaced
at the orchestrator's import path, as installer/tests/test_install_orchestrator.py
does, and the reconcile raising. The others hand that same result, and the
progress lines it sent, to the two final screens through the harnesses their
own cases use: the graphical installer's Done page (the service, the client,
the Progress page, the Done page) and the text installer's summary.
"""

import contextlib
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from installer.backend import install as backend_install
from installer.backend.install import PHASE_CLEANUP, PHASE_HOOKS

HERE = Path(__file__).resolve().parent

ERROR = OSError(5, "Input/output error", "/mnt/forge/var/lib/igos/pkm.db")
RECORDED = ("checksum reconcile skipped ([Errno 5] Input/output error: "
            "'/mnt/forge/var/lib/igos/pkm.db')")
PROGRESS_LINE = f"warning: {RECORDED}"

CFG = {"version": 1, "locale": "en_US.UTF-8", "timezone": "UTC",
       "hostname": "intergenos", "package_groups": ["core", "base"]}
INSTALL_IO = {"disk": "/dev/vdz", "username": "user",
              "user_password": "pw123456", "root_password": "root1234"}
BACKENDS = ("disks", "packages", "config", "users", "mok", "bootloader",
            "hooks", "shutil")


def _install(reconcile):
    """run_install with every backend module replaced and
    packages.reconcile_checksums set up by reconcile(mock); return the result
    and every (phase, index, message) the progress callback received."""
    progress = []

    def record(phase, idx, _total, message):
        progress.append((phase, idx, message))

    with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
        root = Path(tmp)
        (root / "install.yaml").write_text(yaml.safe_dump(CFG))
        (root / "archives").mkdir()
        (root / "packages").mkdir()
        m = {name: stack.enter_context(
                 mock.patch(f"installer.backend.install.{name}"))
             for name in BACKENDS}
        m["shutil"].which.return_value = "/usr/bin/fake-binary"
        m["disks"].is_efi.return_value = True
        m["disks"].partition_disk.return_value = {
            "esp": "/dev/vdz1", "root": "/dev/vdz2", "efi": True}
        m["disks"].unmount_target.return_value = []
        m["packages"].install_packages.return_value = (5, 0, [], [])
        m["packages"].compute_install_set_gap.return_value = []
        m["packages"].efi_boot_chain_gap.return_value = []
        m["mok"].generate_mok_keypair.return_value = {
            "key_path": "/var/lib/intergen/mok/mok.key",
            "cert_path": "/var/lib/intergen/mok/mok.crt",
            "der_path": "/var/lib/intergen/mok/mok.der",
        }
        # The test-account scrub finds nothing, so no other step adds a
        # warning: the reconcile's is the only one a run can record.
        m["users"].remove_test_accounts.return_value = {
            "removed": [], "survivors": []}
        reconcile(m["packages"].reconcile_checksums)
        # The target is this case's own empty directory: the steps that are
        # not replaced (the restore point, the trace) find nothing there.
        result = backend_install.run_install(
            str(root / "install.yaml"), dict(INSTALL_IO),
            str(root / "archives"), str(root / "packages"),
            progress_callback=record, target=str(root / "target"))
        assert m["packages"].reconcile_checksums.call_count == 1
    return result, progress


def _failing(reconcile):
    reconcile.side_effect = ERROR


def _passing(reconcile):
    reconcile.return_value = 3


def _sibling(stem):
    """A sibling case file, loaded by its path for its harness (the suite
    imports test files by path, so they cannot be imported by name)."""
    spec = importlib.util.spec_from_file_location(
        f"_sibling_{stem}", HERE / f"{stem}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestTheResultRecordsAFailedFileCheck(unittest.TestCase):

    def test_the_recorded_text_is_the_exception_as_written(self):
        self.assertEqual(RECORDED, f"checksum reconcile skipped ({ERROR})")

    def test_the_warnings_hold_the_failed_check_once(self):
        result, _progress = _install(_failing)
        self.assertTrue(result.success, result.error_message)
        self.assertEqual(result.phase_completed, PHASE_CLEANUP)
        self.assertEqual(result.warnings, [RECORDED])

    def test_the_progress_line_is_still_written_once(self):
        _result, progress = _install(_failing)
        self.assertEqual(
            [p for p in progress if p[2] == PROGRESS_LINE],
            [(PHASE_HOOKS, 11, PROGRESS_LINE)])

    def test_a_check_that_completes_records_no_warning(self):
        result, progress = _install(_passing)
        self.assertEqual(result.warnings, [])
        self.assertIn((PHASE_HOOKS, 11,
                       "reconciled 3 file checksums to installed state"),
                      progress)


class TestBothFinalScreensListIt(unittest.TestCase):

    def test_the_done_page_lists_it_as_written(self):
        gui = _sibling("test_the_gui_final_screens_show_the_recorded_warnings")
        result, _progress = _install(_failing)
        done, _progress_page = gui._after_the_install(result)
        self.assertIn(RECORDED, gui._shown(done._status.description))
        self.assertIn("1 warning", done._status.title)
        self.assertNotEqual(done._status.icon_name, "object-select-symbolic")

    def test_the_text_summary_lists_it(self):
        tui = _sibling(
            "test_the_text_installer_summary_shows_the_recorded_warnings")
        result, progress = _install(_failing)
        rc, lines = tui.summary_of(result, progress_lines=progress)
        self.assertEqual(rc, 0)
        summary = tui._from(lines, "Install complete")
        self.assertIn(f"⚠ warning: {RECORDED}", summary)
        self.assertIn("1 warning", summary[0])
        self.assertFalse(summary[0].startswith("✓"), summary[0])


if __name__ == "__main__":
    unittest.main()
