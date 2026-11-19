# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A Ctrl-C in the text installer is answered with what the install did.

A Ctrl-C reaches the installer's Python process as KeyboardInterrupt wherever
it is typed: in a prompt (the dialog program leaves the terminal's interrupt
key on), or while the install runs, since run_install catches only Exception
and its own cancel request. The line the run then ends with must say what is
true of the target disk: that no changes were made only where the install
never entered the partition phase (or was a dry run, which runs no
destructive command); the phase and that the disk may be partly written where
it did; and that the install completed and only the reboot was skipped where
it had completed. The exit status stays 130.

Each case runs the real run_installer and run_declarative; the prompts and
the install itself are stand-ins, and nothing touches a disk. The stand-in
install reports its phases through the real progress callback, as
run_install's own _emit does.
"""

import io
from unittest import mock

import pytest

from installer.backend import disks, secureboot
from installer.backend import install as backend_install
from installer.backend.install import InstallResult
from installer.frontend import tui

NO_CHANGES = "No changes were made to the target disk."


def _install(enter, then):
    """A stand-in run_install: it enters each named phase through the real
    progress callback, then raises a Ctrl-C or returns the given result."""
    def run_install(yaml_path, install_io, archive_dir, packages_dir=None,
                    progress_callback=None, dry_run=False, verify_config=None):
        total = len(backend_install.PHASE_ORDER)
        for phase in enter:
            progress_callback(phase, backend_install.PHASE_ORDER.index(phase),
                              total, f"{phase} entered")
        if then is KeyboardInterrupt:
            raise KeyboardInterrupt
        return then
    return run_install


def _run(install=None, walking=None, ask=True, dry_run=False):
    stream = io.StringIO()
    reporter = tui._ForgeReporter(out=stream, err=stream)

    def ask_yesno(title, prompt, default_no=False):
        if title == "Installation complete" and ask is KeyboardInterrupt:
            raise KeyboardInterrupt
        return False

    patches = [
        mock.patch.object(tui, "_reporter", reporter),
        mock.patch.object(tui, "walking", **({"side_effect": walking} if walking
                                             else {"return_value": {"hostname": "testbox"}})),
        mock.patch.object(tui, "emit_yaml", return_value="/nonexistent/install.yaml"),
        mock.patch.object(tui, "prompt_install_io", return_value={"disk": "/dev/vdz"}),
        mock.patch.object(tui, "_show_confirm_summary", return_value=True),
        mock.patch.object(tui, "_load_yaml", return_value={
            "locale": "en_US.UTF-8", "timezone": "UTC", "hostname": "testbox",
            "package_groups": ["core"]}),
        mock.patch.object(tui, "_build_verify_config_if_present", return_value=None),
        mock.patch.object(tui, "_write_debug_log", return_value=False),
        mock.patch.object(tui, "_ask_yesno", side_effect=ask_yesno),
        mock.patch.object(disks, "live_media_kind", return_value="usb"),
        mock.patch.object(secureboot, "allows_mok_enrollment", return_value=False),
    ]
    if install is not None:
        patches.append(mock.patch.object(backend_install, "run_install", side_effect=install))
    for p in patches:
        p.start()
    try:
        rc = tui.run_installer("/nonexistent/archives", None, dry_run)
    finally:
        for p in reversed(patches):
            p.stop()
    return rc, stream.getvalue()


def _last_line(text):
    lines = [line for line in text.splitlines() if line.strip()]
    return lines[-1]


def test_a_ctrl_c_before_the_install_starts_says_no_changes_were_made():
    rc, text = _run(walking=KeyboardInterrupt)
    assert rc == 130
    assert NO_CHANGES in _last_line(text), text


def test_a_ctrl_c_before_the_partition_phase_says_no_changes_were_made():
    rc, text = _run(install=_install([backend_install.PHASE_VALIDATE,
                                      backend_install.PHASE_VERIFY], KeyboardInterrupt))
    assert rc == 130
    assert NO_CHANGES in _last_line(text), text


@pytest.mark.parametrize("phase", [backend_install.PHASE_PARTITION,
                                   backend_install.PHASE_PACKAGES,
                                   backend_install.PHASE_CLEANUP])
def test_a_ctrl_c_from_the_partition_phase_on_names_the_phase_and_a_partly_written_disk(phase):
    order = backend_install.PHASE_ORDER
    entered = order[:order.index(phase) + 1]
    rc, text = _run(install=_install(entered, KeyboardInterrupt))
    assert rc == 130
    last = _last_line(text)
    assert NO_CHANGES not in text, text
    assert f"during the {phase} phase" in last, last
    assert "may be partly written" in last, last


def test_a_ctrl_c_at_the_reboot_prompt_after_a_completed_install_says_only_the_reboot_was_skipped():
    done = InstallResult(success=True, phase_completed=backend_install.PHASE_CLEANUP)
    rc, text = _run(install=_install(backend_install.PHASE_ORDER, done), ask=KeyboardInterrupt)
    assert rc == 130
    last = _last_line(text)
    assert NO_CHANGES not in text, text
    assert "the install completed" in last and "only the reboot was skipped" in last, last


def test_a_ctrl_c_in_a_dry_run_says_no_changes_were_made():
    rc, text = _run(install=_install([backend_install.PHASE_VALIDATE,
                                      backend_install.PHASE_PARTITION], KeyboardInterrupt),
                    dry_run=True)
    assert rc == 130
    assert NO_CHANGES in _last_line(text), text
