# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An update of the kernel starts the kernel it brought.

WHAT WENT WRONG. The kernel's post-install hook took the kernel file with the
latest DATE in /boot for the one just installed. The package manager keeps the
date a file had when its package was built, and the installer signs the kernel
it installed, which dates that file at the installation. So on every machine
installed after the day an update was built, the installed kernel had the later
date: `pkm upgrade --all` rebuilt the boot image of the OLD kernel, left the boot
menu on it and reported success, and the machine went on starting it, with the
faults the new one closes. Only the separate command that names linux-kernel,
which takes the old kernel's file away, moved it. Measured on an installed R001.4
on 2026-12-22: its kernel signed at 10:00, the update's built at 09:49.

WHAT THE HOOK GOES BY NOW. Each kernel recipe writes the release it ships as one
line beside the hook (kernel-release), and a fire for that package builds that
kernel and no other. Every other start of the hook - another package's
post-install, a person at a terminal who built a kernel of their own - takes the
kernel that landed on this disk last, and so does a fire that finds no line.

WHAT THIS MEASURES. The real hook, laid down by the real recipe's own commands
and fired as the package manager fires it, in the private mount namespace of
test_kernel_hook_install_ordering_messages.py, with the shipped menu updater.
"""

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
for _dir in (REPO_ROOT, REPO_ROOT / "tests"):
    if str(_dir) not in sys.path:
        sys.path.insert(0, str(_dir))

import test_kernel_boot_artifacts_carry_the_release as recipes  # noqa: E402
import test_kernel_hook_install_ordering_messages as firing  # noqa: E402

PACKAGES = ("linux-kernel", "linux-kernel-pass2")
# The kernel the machine was installed with, the one an update brings, and one a
# person built and copied to /boot under the name this system's tools read.
INSTALLED = firing.KVER
UPDATE = "6.18.70-igos-17"
BY_HAND = "6.18.70-igos-mine"
DAY = 86400


def lay_down(package, release, root):
    """The hook's folder as the recipe of ``package`` lays it down.

    The commands of do_install that name the folder, and those alone, run with
    the recipe's own words: what they leave is what the package ships.
    """
    recipe = REPO_ROOT / "packages" / "core" / package / "build.sh"
    body = recipes._do_install_body(recipe.read_text())
    folder = f"${{DESTDIR}}/var/lib/pkm/hooks/{package}"
    commands = []
    for line in body.replace("\\\n", " ").splitlines():
        line = line.strip()
        if line.startswith("#") or (f"{folder}/" not in line and f'{folder}"' not in line):
            continue
        assert line.split()[0] in ("install", "printf", "chmod"), line
        commands.append(line.replace("/mnt/intergenos/", f"{REPO_ROOT}/"))
    assert commands, f"{package}: do_install lays down no hook"
    proc = subprocess.run(["bash", "-euc", "\n".join(commands)],
                          env=dict(os.environ, DESTDIR=str(root), KVER=release),
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    return Path(root) / "var" / "lib" / "pkm" / "hooks" / package / "post-install"


class KernelHookCase(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def machine(self, name="machine"):
        """An installed machine, its kernel dated at its installation: today."""
        return firing._booted(str(self.tmp / name), previous_image=True)

    @staticmethod
    def put(fixture, release, days_old):
        """A kernel lands in /boot now, with the date it was built."""
        time.sleep(1.1)     # the landing time is read in whole seconds
        path = fixture.root / "boot" / f"vmlinuz-{release}"
        path.write_text("not a real kernel\n")
        built = time.time() - days_old * DAY
        os.utime(path, (built, built))

    def fire(self, fixture, hook, package_name):
        with mock.patch.object(firing, "HOOK", hook):
            return firing._run(fixture, package_version="6.18.70",
                               package_name=package_name)

    def assert_starts(self, fixture, proc, release):
        messages = firing.hook_lines(proc.stderr)
        self.assertEqual(proc.returncode, 0, messages)
        esp = fixture.root / "boot" / "efi" / "EFI"
        self.assertEqual(
            sorted(p.name for p in (esp / "Linux").iterdir()),
            sorted([firing.PREVIOUS_IMAGE, f"intergenos-{release}.efi"]),
            "the boot image was not built for the kernel this machine is to "
            f"start, {release}:\n{messages}")
        menu = (esp / "InterGenOS" / "grub.cfg").read_text()
        self.assertIn(f"chainloader /EFI/Linux/intergenos-{release}.efi", menu)
        self.assertEqual(menu.count("chainloader"), 1, menu)


class AnUpdateStartsTheKernelItBrought(KernelHookCase):

    def test_on_a_machine_installed_after_the_update_was_built(self):
        for package in PACKAGES:
            with self.subTest(package=package):
                machine = self.machine(package)
                self.put(machine, UPDATE, days_old=2)
                hook = lay_down(package, UPDATE, self.tmp / f"{package}-files")
                proc = self.fire(machine, hook, package)
                self.assert_starts(machine, proc, UPDATE)

    def test_also_when_the_old_kernels_file_was_changed_last(self):
        """A restore or a copy can give any file any date; the package's own
        line does not move with it."""
        machine = self.machine()
        self.put(machine, UPDATE, days_old=2)
        self.put(machine, INSTALLED, days_old=0)
        hook = lay_down("linux-kernel", UPDATE, self.tmp / "files")
        self.assert_starts(machine, self.fire(machine, hook, "linux-kernel"), UPDATE)

    def test_without_the_line_the_kernel_that_landed_last(self):
        machine = self.machine()
        self.put(machine, UPDATE, days_old=2)
        hook = lay_down("linux-kernel", UPDATE, self.tmp / "files")
        (hook.parent / "kernel-release").unlink(missing_ok=True)
        self.assert_starts(machine, self.fire(machine, hook, "linux-kernel"), UPDATE)

    def test_a_kernel_that_is_not_there_is_not_replaced_by_another(self):
        """Its own kernel missing from /boot, the package is not finished; the
        image of another kernel would be built under a report of success."""
        machine = self.machine()
        hook = lay_down("linux-kernel", UPDATE, self.tmp / "files")
        proc = self.fire(machine, hook, "linux-kernel")
        messages = firing.hook_lines(proc.stderr)
        self.assertEqual(proc.returncode, firing.BOOT_PATH_STALE_EXIT, messages)
        self.assertIn(f"/boot/vmlinuz-{UPDATE}", messages)
        images = machine.root / "boot" / "efi" / "EFI" / "Linux"
        self.assertEqual([p.name for p in images.iterdir()], [firing.PREVIOUS_IMAGE])


class EveryOtherStartKeepsTheKernelThatLandedLast(KernelHookCase):

    def test_new_microcode_or_a_new_driver_leaves_the_updated_kernel_started(self):
        """intel-ucode and nvidia start the kernel's hook after an update too."""
        for package in ("intel-ucode", "nvidia"):
            with self.subTest(package=package):
                machine = self.machine(package)
                self.put(machine, UPDATE, days_old=2)
                hook = lay_down("linux-kernel", UPDATE, self.tmp / f"{package}-files")
                self.assert_starts(machine, self.fire(machine, hook, package), UPDATE)

    def test_a_kernel_built_by_hand_starts_as_it_did(self):
        """A person copies a kernel of their own to /boot and runs the hook; new
        microcode afterwards keeps it. True before this change, and after it."""
        for started_by in ("", "intel-ucode"):
            with self.subTest(started_by=started_by or "a person"):
                machine = self.machine(started_by or "by-hand")
                self.put(machine, UPDATE, days_old=2)
                self.put(machine, BY_HAND, days_old=0)
                hook = lay_down("linux-kernel", UPDATE,
                                self.tmp / f"{started_by or 'by-hand'}-files")
                self.assert_starts(machine, self.fire(machine, hook, started_by), BY_HAND)


if __name__ == "__main__":
    unittest.main()
