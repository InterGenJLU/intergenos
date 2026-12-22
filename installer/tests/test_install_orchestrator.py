# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Tests for installer/backend/install.py — Phase 4 orchestrator.

Covers: yaml load + validate, happy-path 12-phase pipeline (EFI + BIOS
branches), per-phase progress events, failure rollback (unmount based on
phase_completed), package-failure-non-fatal surface, dry_run propagation.

All disk / chroot / mount / bootloader operations are mocked at the
orchestrator's import path (installer.backend.install.<module>) so tests
exercise ONLY orchestrator logic, not the underlying backend modules.
Backend modules have their own test coverage (e.g. test_mok.py,
test_backend_packages.py at tests/installer/).
"""

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import yaml

from installer.backend.install import (
    InstallResult,
    PHASE_BOOTLOADER,
    PHASE_CLEANUP,
    PHASE_CONFIG,
    PHASE_HOOKS,
    PHASE_MOK,
    PHASE_MOUNT,
    PHASE_ORDER,
    PHASE_PACKAGES,
    PHASE_PARTITION,
    PHASE_SERVICES,
    PHASE_USERS,
    PHASE_VALIDATE,
    PHASE_VIRTUAL_FS,
    load_yaml_config,
    run_install,
    validate_install_inputs,
)


VALID_CFG = {
    "version": 1,
    "locale": "en_US.UTF-8",
    "timezone": "UTC",
    "hostname": "intergenos",
    "package_groups": ["core", "base"],
}

VALID_INSTALL_IO = {
    "disk": "/dev/sda",
    "username": "user",
    "user_password": "pw123456",
    "root_password": "root1234",
}


def _write_yaml(tmpdir, cfg):
    p = Path(tmpdir) / "install.yaml"
    p.write_text(yaml.safe_dump(cfg))
    return p


class TestLoadYamlConfig(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_loads_valid_yaml(self):
        p = _write_yaml(self.tmp, VALID_CFG)
        cfg = load_yaml_config(p)
        self.assertEqual(cfg["hostname"], "intergenos")
        self.assertEqual(cfg["package_groups"], ["core", "base"])

    def test_missing_file_raises_filenotfound(self):
        with self.assertRaises(FileNotFoundError):
            load_yaml_config(Path(self.tmp) / "nonexistent.yaml")

    def test_non_mapping_raises_valueerror(self):
        p = Path(self.tmp) / "list.yaml"
        p.write_text("- not\n- a\n- mapping\n")
        with self.assertRaises(ValueError):
            load_yaml_config(p)


class TestValidateInstallInputs(unittest.TestCase):
    def test_valid_passes(self):
        validate_install_inputs(VALID_CFG, VALID_INSTALL_IO)

    def test_yaml_missing_field_raises(self):
        cfg = {**VALID_CFG}
        del cfg["timezone"]
        with self.assertRaises(ValueError) as ctx:
            validate_install_inputs(cfg, VALID_INSTALL_IO)
        self.assertIn("timezone", str(ctx.exception))

    def test_install_io_missing_field_raises(self):
        io = {**VALID_INSTALL_IO}
        del io["disk"]
        with self.assertRaises(ValueError) as ctx:
            validate_install_inputs(VALID_CFG, io)
        self.assertIn("disk", str(ctx.exception))

    def test_install_io_empty_password_raises(self):
        io = {**VALID_INSTALL_IO, "user_password": ""}
        with self.assertRaises(ValueError) as ctx:
            validate_install_inputs(VALID_CFG, io)
        self.assertIn("user_password", str(ctx.exception))

    def test_package_groups_must_include_core(self):
        cfg = {**VALID_CFG, "package_groups": ["base"]}
        with self.assertRaises(ValueError) as ctx:
            validate_install_inputs(cfg, VALID_INSTALL_IO)
        self.assertIn("core", str(ctx.exception))

    def test_package_groups_must_be_non_empty_list(self):
        cfg = {**VALID_CFG, "package_groups": []}
        with self.assertRaises(ValueError) as ctx:
            validate_install_inputs(cfg, VALID_INSTALL_IO)
        self.assertIn("non-empty list", str(ctx.exception))

    def test_aggregates_multiple_errors(self):
        cfg = {"hostname": "h"}
        io = {}
        with self.assertRaises(ValueError) as ctx:
            validate_install_inputs(cfg, io)
        msg = str(ctx.exception)
        self.assertIn("locale", msg)
        self.assertIn("timezone", msg)
        self.assertIn("disk", msg)
        self.assertIn("username", msg)


class _RunInstallTestBase(unittest.TestCase):
    """Shared setup for run_install tests — patches every backend module
    at the orchestrator's import path."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.yaml_path = _write_yaml(self.tmp, VALID_CFG)
        self.archive_dir = Path(self.tmp) / "archives"
        self.archive_dir.mkdir()
        self.packages_dir = Path(self.tmp) / "packages"
        self.packages_dir.mkdir()

        self.partitions = {"esp": "/dev/sda1", "root": "/dev/sda2", "efi": True}

        self._patches = [
            patch("installer.backend.install.disks"),
            patch("installer.backend.install.packages"),
            patch("installer.backend.install.config"),
            patch("installer.backend.install.users"),
            patch("installer.backend.install.mok"),
            patch("installer.backend.install.bootloader"),
            patch("installer.backend.install.hooks"),
            # C-021 pre-flight uses shutil.which against PATH; in test env
            # parted/wipefs/mkfs.*/etc. are not present so pre-flight would
            # raise + halt the orchestrator before the assertions under
            # test run. Mock shutil.which to always-found so orchestrator-
            # wiring tests stay focused on orchestrator wiring; pre-flight
            # behavior is covered in tests/test_install_preflight.py.
            patch("installer.backend.install.shutil"),
        ]
        self.disks = self._patches[0].start()
        self.packages = self._patches[1].start()
        self.config = self._patches[2].start()
        self.users = self._patches[3].start()
        self.mok = self._patches[4].start()
        self.bootloader = self._patches[5].start()
        self.hooks = self._patches[6].start()
        self.shutil = self._patches[7].start()
        self.shutil.which.return_value = "/usr/bin/fake-binary"

        self.disks.is_efi.return_value = True
        self.disks.partition_disk.return_value = self.partitions
        # install_packages returns a 4-tuple
        # (success, fail, failed, installed_names) — run_install unpacks all 4.
        self.packages.install_packages.return_value = (5, 0, [], [])
        # unmount_target returns the list of what stayed mounted; an empty
        # list is the clean case (a bare MagicMock would read as a failure).
        self.disks.unmount_target.return_value = []
        # Silent-loss preflight: empty gap = install-set fully honored. Without
        # this the fully-mocked `packages` module returns a truthy MagicMock and
        # preflight_check_install_set_complete would spuriously abort every test.
        self.packages.compute_install_set_gap.return_value = []
        # The same for the EFI boot-chain preflight: the set carries it.
        self.packages.efi_boot_chain_gap.return_value = []
        self.mok.generate_mok_keypair.return_value = {
            "key_path": "/var/lib/intergen/mok/mok.key",
            "cert_path": "/var/lib/intergen/mok/mok.crt",
            "der_path": "/var/lib/intergen/mok/mok.der",
        }

    def tearDown(self):
        for p in self._patches:
            p.stop()
        shutil.rmtree(self.tmp)


class TestRunInstallHappyPath(_RunInstallTestBase):
    def test_full_pipeline_efi_completes(self):
        result = run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
        )
        self.assertTrue(result.success, msg=result.error_message)
        self.assertEqual(result.phase_completed, PHASE_CLEANUP)
        self.assertIsNone(result.error_message)
        self.assertEqual(result.package_success_count, 5)
        self.assertEqual(result.package_fail_count, 0)

    def test_full_pipeline_efi_calls_each_backend_in_order(self):
        run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
        )
        # D-001 LUKS added new kwargs to partition_disk; happy-path test
        # asserts only the always-passed positional + efi flag, with LUKS
        # opt-in kwargs defaulting to False/None (no opt-in in VALID_INSTALL_IO).
        self.disks.partition_disk.assert_called_once_with(
            "/dev/sda",
            efi=True,
            luks_enabled=False,
            luks_passphrase=None,
            tpm2_enabled=False,
            fido2_enabled=False,
            fido2_progress_callback=None,
            recovery_key_enabled=False,
            # The identity the run established for the disk, since no bus
            # check handed it one.
            disk_identity=self.disks.establish_target_disk.return_value,
        )
        self.disks.establish_target_disk.assert_called_once_with("/dev/sda")
        self.disks.mount_target.assert_called_once()
        self.hooks.mount_virtual_fs.assert_called_once()
        self.packages.install_packages.assert_called_once()
        self.config.generate_all.assert_called_once()
        self.users.set_root_password.assert_called_once()
        self.users.create_user.assert_called_once()
        self.mok.generate_mok_keypair.assert_called_once()
        self.bootloader.install_bootloader.assert_called_once()
        self.hooks.run_post_install_hooks.assert_called_once()
        self.users.enable_services.assert_called_once()
        # Greeter monitor-layout sync (decided 2026-07-21): PHASE_SERVICES
        # enables the templated instance for the wizard-created user.
        self.users.enable_greeter_monitor_sync.assert_called_once()
        _sync_args = self.users.enable_greeter_monitor_sync.call_args
        self.assertEqual(_sync_args.args[1], "user")
        self.hooks.unmount_virtual_fs.assert_called_once()
        self.disks.unmount_target.assert_called_once()

    def test_bios_install_skips_mok_keypair(self):
        self.disks.is_efi.return_value = False
        self.disks.partition_disk.return_value = {**self.partitions, "efi": False}
        result = run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
        )
        self.assertTrue(result.success, msg=result.error_message)
        self.mok.generate_mok_keypair.assert_not_called()
        self.bootloader.install_bootloader.assert_called_once()
        _, kwargs = self.bootloader.install_bootloader.call_args
        self.assertIsNone(kwargs.get("mok_keypair"))

    def test_efi_with_mok_password_queues_enrollment(self):
        io = {**VALID_INSTALL_IO, "mok_password": "enroll1234"}
        run_install(self.yaml_path, io,
                    str(self.archive_dir), str(self.packages_dir))
        self.mok.queue_mok_enrollment.assert_called_once()
        args = self.mok.queue_mok_enrollment.call_args
        self.assertEqual(args[0][1], "/var/lib/intergen/mok/mok.der")
        self.assertEqual(args[0][2], "enroll1234")

    def test_efi_without_mok_password_skips_enrollment(self):
        run_install(self.yaml_path, VALID_INSTALL_IO,
                    str(self.archive_dir), str(self.packages_dir))
        self.mok.queue_mok_enrollment.assert_not_called()


class TestRunInstallProgressCallback(_RunInstallTestBase):
    def test_progress_callback_fires_for_every_phase(self):
        seen_phases = set()

        def cb(phase, current, total, message):
            seen_phases.add(phase)

        result = run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
            progress_callback=cb,
        )
        self.assertTrue(result.success, msg=result.error_message)
        for phase in PHASE_ORDER:
            self.assertIn(phase, seen_phases, f"phase {phase} did not fire")

    def test_progress_callback_passes_total_eq_phase_count(self):
        events = []

        def cb(phase, current, total, message):
            events.append((phase, current, total))

        run_install(self.yaml_path, VALID_INSTALL_IO,
                    str(self.archive_dir), str(self.packages_dir),
                    progress_callback=cb)
        # Phase-boundary events have total == len(PHASE_ORDER) == 12.
        # Per-package events from PHASE_PACKAGES fan-out have a different total.
        phase_boundary_totals = [t for p, _, t in events if p != PHASE_PACKAGES
                                 and p != PHASE_HOOKS]
        self.assertTrue(all(t == len(PHASE_ORDER) for t in phase_boundary_totals))

    def test_no_callback_no_error(self):
        result = run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
            progress_callback=None,
        )
        self.assertTrue(result.success, msg=result.error_message)


class TestRunInstallC065ZeroPackageHardFail(_RunInstallTestBase):
    """C-065 PHASE_PACKAGES hard-fail tests.

    When install_packages returns (0, 0, []) AND cfg has non-empty
    package_groups, the orchestrator must raise rather than silently
    continue to bootloader phase on an empty target. Empty-groups case
    stays no-op.
    """

    def test_zero_install_with_non_empty_groups_raises(self):
        self.packages.install_packages.return_value = (0, 0, [], [])
        result = run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
        )
        self.assertFalse(result.success)
        self.assertEqual(result.phase_completed, PHASE_VIRTUAL_FS)
        self.assertIn("zero packages", result.error_message)
        self.assertIn("C-021 pre-flight", result.error_message)
        # Bootloader phase must NOT have been reached.
        self.bootloader.install_bootloader.assert_not_called()

    def test_nonzero_install_no_raise(self):
        # Normal success case from _RunInstallTestBase: (5, 0, []).
        # This is the same as TestRunInstallHappyPath's setup — confirms
        # the C-065 guard only fires on (0, 0, []).
        result = run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
        )
        self.assertTrue(result.success, msg=result.error_message)

    def test_some_fail_some_succeed_no_raise(self):
        # Partial-success case: 3 ok + 2 failed. C-065 guard checks for
        # ok_count==0 AND fail_count==0; partial failure has fail_count>0
        # so guard doesn't fire. Falls through to existing
        # "{fail_count} package(s) failed; continuing" warning behavior.
        self.packages.install_packages.return_value = (
            3, 2, [("a", "x"), ("b", "y")], []
        )
        result = run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
        )
        self.assertTrue(result.success, msg=result.error_message)
        self.assertEqual(result.package_success_count, 3)
        self.assertEqual(result.package_fail_count, 2)


class TestRunInstallPackageFailureNonFatal(_RunInstallTestBase):
    def test_package_failures_surface_but_dont_abort(self):
        self.packages.install_packages.return_value = (
            3, 2, [("badpkg1", "extract failed"), ("badpkg2", "queue order")], []
        )
        result = run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
        )
        self.assertTrue(result.success, msg=result.error_message)
        self.assertEqual(result.package_success_count, 3)
        self.assertEqual(result.package_fail_count, 2)
        self.assertEqual(len(result.failed_packages), 2)
        self.assertEqual(result.phase_completed, PHASE_CLEANUP)
        self.bootloader.install_bootloader.assert_called_once()


class TestRunInstallFailurePaths(_RunInstallTestBase):
    def test_validation_failure_does_not_partition(self):
        bad_io = {**VALID_INSTALL_IO}
        del bad_io["disk"]
        result = run_install(
            self.yaml_path, bad_io,
            str(self.archive_dir), str(self.packages_dir),
        )
        self.assertFalse(result.success)
        self.assertEqual(result.phase_completed, None)
        self.assertIn("disk", result.error_message)
        self.disks.partition_disk.assert_not_called()
        self.disks.unmount_target.assert_not_called()

    def test_partition_failure_does_not_unmount(self):
        self.disks.partition_disk.side_effect = RuntimeError("parted failed")
        result = run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
        )
        self.assertFalse(result.success)
        self.assertEqual(result.phase_completed, PHASE_VALIDATE)
        self.assertIn("parted failed", result.error_message)
        self.disks.unmount_target.assert_not_called()
        self.hooks.unmount_virtual_fs.assert_not_called()

    def test_mount_failure_does_not_unmount_virtfs(self):
        self.disks.mount_target.side_effect = RuntimeError("mount failed")
        result = run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
        )
        self.assertFalse(result.success)
        self.assertEqual(result.phase_completed, PHASE_PARTITION)
        self.disks.unmount_target.assert_not_called()
        self.hooks.unmount_virtual_fs.assert_not_called()

    def test_bootloader_failure_unmounts_cleanly(self):
        self.bootloader.install_bootloader.side_effect = RuntimeError(
            "grub-install failed"
        )
        result = run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
        )
        self.assertFalse(result.success)
        self.assertEqual(result.phase_completed, PHASE_MOK)
        self.assertIn("grub-install failed", result.error_message)
        self.hooks.unmount_virtual_fs.assert_called_once()
        self.disks.unmount_target.assert_called_once()

    def test_cleanup_error_does_not_mask_original(self):
        self.bootloader.install_bootloader.side_effect = RuntimeError("boot fail")
        self.disks.unmount_target.side_effect = RuntimeError("umount fail")
        result = run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
        )
        self.assertFalse(result.success)
        self.assertIn("boot fail", result.error_message)
        self.assertNotIn("umount fail", result.error_message)


class TestRunInstallRow27Cleanup(_RunInstallTestBase):
    """R001.3 gating row 27 items 1 and 3 at the orchestrator."""

    def test_the_scrub_protects_the_chosen_login(self):
        self.users.remove_test_accounts.return_value = {
            "removed": [], "survivors": [], "protected": "user"}
        result = run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
        )
        self.assertTrue(result.success)
        self.users.remove_test_accounts.assert_called_once()
        self.assertEqual(
            self.users.remove_test_accounts.call_args.kwargs.get(
                "protected_username"),
            VALID_INSTALL_IO["username"])

    def test_a_target_that_stays_mounted_is_not_an_install_complete(self):
        self.disks.unmount_target.return_value = [
            "umount /mnt/target failed rc=32: target is busy"]
        with patch("installer.backend.install.trace") as trace:
            result = run_install(
                self.yaml_path, VALID_INSTALL_IO,
                str(self.archive_dir), str(self.packages_dir),
            )
            trace.detach_target_sink.assert_called_once()
        self.assertFalse(result.success)
        self.assertNotEqual(result.phase_completed, PHASE_CLEANUP)
        self.assertIn("target is busy", result.error_message)
        self.assertIn("complete on disk", result.error_message)

    def test_the_target_sink_is_closed_before_the_unmount(self):
        order = []
        with patch("installer.backend.install.trace") as trace:
            trace.detach_target_sink.side_effect = (
                lambda *a, **k: order.append("detach"))
            self.disks.unmount_target.side_effect = (
                lambda *a, **k: order.append("unmount") or [])
            result = run_install(
                self.yaml_path, VALID_INSTALL_IO,
                str(self.archive_dir), str(self.packages_dir),
            )
        self.assertTrue(result.success)
        self.assertEqual(order, ["detach", "unmount"])

    def test_error_path_unmount_failure_is_a_warning_not_a_mask(self):
        self.bootloader.install_bootloader.side_effect = RuntimeError(
            "grub-install failed")
        self.disks.unmount_target.return_value = [
            "umount /mnt/target failed rc=32: target is busy"]
        result = run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
        )
        self.assertFalse(result.success)
        self.assertIn("grub-install failed", result.error_message)
        self.assertTrue(any("target is busy" in w for w in result.warnings))


class TestRunInstallDryRun(_RunInstallTestBase):
    def test_dry_run_propagates_to_disks(self):
        run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
            dry_run=True,
        )
        self.disks.set_dry_run.assert_called_once_with(True)


class TestRunInstallVerifyPhase(_RunInstallTestBase):
    """PHASE_VERIFY integration — verify_config provided vs None vs failure."""

    def setUp(self):
        super().setUp()
        # Patch integrity module too — orchestrator imports it from same path.
        self._integrity_patch = patch("installer.backend.install.integrity")
        self.integrity = self._integrity_patch.start()
        # Prepare a stub VerifyConfig — the orchestrator never inspects its
        # internals when integrity itself is patched.
        from installer.backend.install import VerifyConfig
        self.verify_config = VerifyConfig(
            manifest_path=Path(self.tmp) / "manifest.txt",
            public_key_path=Path(self.tmp) / "pubkey.gpg",
            audit_log_path=Path(self.tmp) / "audit.log",
            warning_callback=lambda *a: None,
            ack_callback=lambda *a: True,
        )

    def tearDown(self):
        self._integrity_patch.stop()
        super().tearDown()

    def _stub_verify_result(self, success=True, overrides=0, aborted_at=None,
                            error=None):
        result = MagicMock()
        result.success = success
        result.overrides_granted = overrides
        result.aborted_at = aborted_at
        result.error = error
        return result

    def test_verify_config_none_skips_phase(self):
        """No verify_config → integrity.verify_archives never called."""
        result = run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
            verify_config=None,
        )
        self.assertTrue(result.success, msg=result.error_message)
        self.integrity.verify_archives.assert_not_called()
        self.assertEqual(result.integrity_overrides_granted, 0)
        self.assertIsNone(result.integrity_aborted_at)

    def test_verify_success_no_overrides(self):
        """verify_config provided + clean verify → success, count==0."""
        self.integrity.verify_archives.return_value = self._stub_verify_result(
            success=True, overrides=0
        )
        result = run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
            verify_config=self.verify_config,
        )
        self.assertTrue(result.success, msg=result.error_message)
        self.assertEqual(result.phase_completed, PHASE_CLEANUP)
        self.integrity.verify_archives.assert_called_once()
        self.assertEqual(result.integrity_overrides_granted, 0)

    def test_verify_success_with_overrides(self):
        """User overrode 2 mismatches → install proceeds, count surfaces."""
        self.integrity.verify_archives.return_value = self._stub_verify_result(
            success=True, overrides=2
        )
        result = run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
            verify_config=self.verify_config,
        )
        self.assertTrue(result.success)
        self.assertEqual(result.integrity_overrides_granted, 2)

    def test_verify_signature_failure_halts_before_partition(self):
        """Bad sig → return early; partition never called."""
        self.integrity.verify_archives.return_value = self._stub_verify_result(
            success=False, error="manifest signature verification failed"
        )
        result = run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
            verify_config=self.verify_config,
        )
        self.assertFalse(result.success)
        self.assertIn("signature", result.error_message)
        # Phase_completed stays at VALIDATE (verify itself didn't complete).
        self.assertEqual(result.phase_completed, PHASE_VALIDATE)
        # Partition never invoked — no disk write happened.
        self.disks.partition_disk.assert_not_called()

    def test_verify_user_abort_halts_before_partition(self):
        """User declined override → halt with integrity_aborted_at set."""
        self.integrity.verify_archives.return_value = self._stub_verify_result(
            success=False, overrides=1, aborted_at="core/glibc.igos.tar.gz"
        )
        result = run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
            verify_config=self.verify_config,
        )
        self.assertFalse(result.success)
        self.assertEqual(result.integrity_overrides_granted, 1)
        self.assertEqual(result.integrity_aborted_at, "core/glibc.igos.tar.gz")
        self.assertIn("aborted", result.error_message.lower())
        self.disks.partition_disk.assert_not_called()

    def test_audit_log_copied_to_target_on_success(self):
        """Cleanup phase calls integrity.copy_audit_log_to_target."""
        self.integrity.verify_archives.return_value = self._stub_verify_result(
            success=True, overrides=1
        )
        run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
            verify_config=self.verify_config,
        )
        self.integrity.copy_audit_log_to_target.assert_called_once()

    def test_audit_log_copy_error_does_not_fail_install(self):
        """If audit-log copy raises, install still completes successfully."""
        self.integrity.verify_archives.return_value = self._stub_verify_result(
            success=True, overrides=0
        )
        self.integrity.copy_audit_log_to_target.side_effect = OSError("disk full")
        result = run_install(
            self.yaml_path, VALID_INSTALL_IO,
            str(self.archive_dir), str(self.packages_dir),
            verify_config=self.verify_config,
        )
        self.assertTrue(result.success, msg=result.error_message)


class TestRunInstallAiOptInIsNotSilent(_RunInstallTestBase):
    """The opt-in assistant's enable, and the panel extension's schema compile
    after it, report a failure instead of swallowing it.

    Both ran in the target with "2>/dev/null || true" and their status was
    never read: a refused enable left the assistant off at first login, and a
    failed compile left the panel extension off while the install said it was
    enabled, with nothing in the install's warnings. Each failure now reaches
    the step's warnings; neither stops the install.
    """

    ENABLE = "systemctl --global enable intergen.service"
    COMPILE = "glib-compile-schemas /usr/share/glib-2.0/schemas"
    # The two read-backs, by their text: what the target holds after each.
    SERVICE_READBACK = "systemctl --global is-enabled intergen.service"
    PANEL_READBACK = "gsettings get org.gnome.shell enabled-extensions"
    ENABLED_LINE = "InterGen AI panel extension enabled (opt-in)"
    # The compiled org.gnome.shell enabled-extensions, as gsettings prints it.
    DEFAULT_LIST = "['apps-menu@gnome-shell-extensions.gcampax.github.com']\n"
    WITH_PANEL = ("['apps-menu@gnome-shell-extensions.gcampax.github.com', "
                  "'intergen@intergenos.org']\n")

    def _run(self, enable_rc=0, compile_rc=0, panel=True, enable_err="",
             is_enabled="enabled\n", compile_err="", compiled=WITH_PANEL):
        target = Path(self.tmp) / "target"
        (target / "usr/bin").mkdir(parents=True)
        (target / "usr/bin/intergen").write_text("#!/bin/sh\n")
        self.config.enable_ai_panel_extension.return_value = panel

        def run_chroot(_target, command):
            if command.startswith("systemctl --global enable intergen.service"):
                return (enable_rc, "", "Failed to enable unit: Unit "
                        "intergen.service does not exist" if enable_rc else enable_err)
            if command == self.SERVICE_READBACK:
                return (0, is_enabled, "")
            if command.startswith("glib-compile-schemas"):
                return (compile_rc, "", "schema error" if compile_rc else compile_err)
            if command.endswith(self.PANEL_READBACK):
                return (0, compiled, "")
            return (0, "", "")
        self.hooks.run_chroot.side_effect = run_chroot
        said = []
        result = run_install(
            self.yaml_path, dict(VALID_INSTALL_IO, intergen_ai_enable=True),
            str(self.archive_dir), str(self.packages_dir), target=str(target),
            progress_callback=lambda _p, _c, _t, message: said.append(message))
        commands = [c.args[1] for c in self.hooks.run_chroot.call_args_list]
        self.said = said
        return result, commands

    def test_an_enable_that_links_nothing_reaches_the_warnings(self):
        # systemd 259.1, a unit with no install section: the enable exits 0
        # with a notice and creates no link, and the unit reads "static".
        result, commands = self._run(
            enable_err="The unit files have no installation config (WantedBy=, "
                       "RequiredBy=, UpheldBy=,\nAlso=, or Alias= settings in "
                       "the [Install] section, ...\n",
            is_enabled="static\n")
        self.assertTrue(result.success, msg=result.error_message)
        self.assertIn(self.SERVICE_READBACK, commands)
        found = [w for w in result.warnings if "intergen.service" in w]
        self.assertEqual(len(found), 1, result.warnings)
        self.assertIn("'static'", found[0])
        self.assertIn("systemctl --user enable --now intergen.service", found[0])

    def test_an_override_the_compile_ignored_reaches_the_warnings(self):
        # glib's compiler exits 0 for each of these and the compiled default
        # keeps the list without the panel: a malformed value, a key the
        # schema does not have, and a schema id that does not exist.
        shapes = {
            "malformed value": "Error parsing key “enabled-extensions” in "
                               "schema “org.gnome.shell” ... Ignoring "
                               "override for this key.\n",
            "no such key": "No such key “enabled-extension” in schema "
                           "“org.gnome.shell” ...; ignoring override "
                           "for this key.\n",
            "no such schema": "",
        }
        for shape, err in shapes.items():
            with self.subTest(shape=shape):
                self.tearDown()
                self.setUp()
                result, commands = self._run(compile_err=err,
                                             compiled=self.DEFAULT_LIST)
                self.assertTrue(result.success, msg=result.error_message)
                self.assertTrue(any(c.endswith(self.PANEL_READBACK) for c in commands), commands)
                found = [w for w in result.warnings if "panel extension" in w]
                self.assertEqual(len(found), 1, result.warnings)
                self.assertIn("does not carry intergen@intergenos.org", found[0])
                self.assertNotIn(self.ENABLED_LINE, self.said)

    def test_the_compiled_default_is_read_whatever_the_writer_returned(self):
        # The writer's False: the 91 list missing or unparseable (reads back
        # without the panel, a warning) or the panel already on by default
        # (reads back with it, no warning).
        result, commands = self._run(panel=False, compiled=self.DEFAULT_LIST)
        self.assertNotIn(self.COMPILE, commands)
        self.assertTrue(any(c.endswith(self.PANEL_READBACK) for c in commands), commands)
        self.assertEqual(len([w for w in result.warnings if "panel extension" in w]), 1,
                         result.warnings)
        self.assertNotIn(self.ENABLED_LINE, self.said)
        self.tearDown()
        self.setUp()
        result, _commands = self._run(panel=False)
        self.assertEqual([w for w in result.warnings if "panel extension" in w], [])
        self.assertIn(self.ENABLED_LINE, self.said)

    def test_a_refused_enable_reaches_the_warnings(self):
        result, commands = self._run(enable_rc=1)
        self.assertTrue(result.success, msg=result.error_message)
        self.assertIn(self.ENABLE, commands)
        found = [w for w in result.warnings if "intergen.service" in w]
        self.assertEqual(len(found), 1, result.warnings)
        self.assertIn("rc=1", found[0])
        self.assertIn("does not exist", found[0])

    # Every printed start names the unmask first: an OFF masks the unit, and
    # systemctl refuses to enable or start a masked unit.
    def assertNamesTheUnmaskBeforeTheEnable(self, result):
        found = [w for w in result.warnings if "intergen.service" in w]
        self.assertEqual(len(found), 1, result.warnings)
        unmask = found[0].find("systemctl --user unmask intergen.service")
        enable = found[0].find("systemctl --user enable --now intergen.service")
        self.assertGreaterEqual(unmask, 0, found[0])
        self.assertGreater(enable, unmask, found[0])

    def test_a_refused_enables_warning_names_the_unmask_before_the_enable(self):
        result, _commands = self._run(enable_rc=1)
        self.assertNamesTheUnmaskBeforeTheEnable(result)

    def test_an_enable_that_links_nothing_names_the_unmask_before_the_enable(self):
        result, _commands = self._run(is_enabled="static\n")
        self.assertNamesTheUnmaskBeforeTheEnable(result)

    def test_a_failed_schema_compile_reaches_the_warnings(self):
        result, commands = self._run(compile_rc=1)
        self.assertTrue(result.success, msg=result.error_message)
        self.assertIn(self.COMPILE, commands)
        found = [w for w in result.warnings if "panel extension" in w]
        self.assertEqual(len(found), 1, result.warnings)
        self.assertIn("rc=1", found[0])

    def test_neither_call_masks_its_status(self):
        _result, commands = self._run()
        for command in commands:
            self.assertNotIn("|| true", command)
            self.assertNotIn("2>/dev/null", command)

    def test_a_clean_opt_in_adds_no_warning(self):
        result, _commands = self._run()
        self.assertTrue(result.success, msg=result.error_message)
        self.assertEqual(
            [w for w in result.warnings
             if "intergen.service" in w or "panel extension" in w], [])


if __name__ == "__main__":
    unittest.main()
