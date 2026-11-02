# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The kernel post-install hook's degrade messages tell the truth about WHY.

WHY THIS EXISTS. Two conditions the linux-kernel post-install hook meets on
EVERY install are expected sequencing there and a real failure on a running
machine, and the hook printed one fixed message for each without saying which
situation it was in. Both messages were measured on the R001.1 install trace
of 2026-08-22 (/var/log/intergen-kernel-postinstall.log on the installed
system) and both misled:

  1. "ukify not on PATH - install ships systemd without UKI builder;
      grub-loads-vmlinuz path remains canonical for this host."
     Both halves are false. ukify is built and shipped - by the desktop-tier
     systemd-pass2 recipe (-D ukify=enabled), not by the core-tier systemd
     recipe (-D ukify=disabled) - and the signed UKI is this system's
     canonical boot path, with the grub-loads-vmlinuz entry as the recovery
     fallback. What actually happened is package ordering: the core-tier
     linux-kernel package extracts before the desktop-tier systemd-pass2, so
     the first fire of this hook in an install has no UKI builder yet. The
     same trace shows the second fire, at 02:28:09, finding ukify and building
     and signing the UKI - so nothing was wrong and the message said the
     system's boot design had changed.

  2. "WARNING: boot-menu update FAILED - ... the next boot can drop to
      emergency mode. Manual fix: point every kernel-release token in
      /boot/efi/EFI/intergenos/grub.cfg at <kver>"
     Printed during the initial install, where the installer composes the menu
     AFTER the package hooks run and there is by definition nothing to
     repoint. The updater it had just called said so in its own message on the
     line above. And the path it offered for the manual fix is lowercase
     `intergenos`, which exists on no installed system: the installer composes
     the menu at /boot/efi/EFI/InterGenOS/grub.cfg. scripts/update-boot-menu.sh
     resolves that correctly already; the hook spelled a second copy that had
     drifted from it.

WHAT THIS MEASURES. The real hook, fired as a script exactly as pkm fires it,
against real filesystem fixtures, with the REAL scripts/update-boot-menu.sh
staged where the linux-kernel package stages it (/usr/lib/intergen/) so the
menu-path resolution under test is the shipped one and not a stand-in.

NO TEST HERE MAY REACH THE MACHINE RUNNING IT, AND THAT IS ENFORCED RATHER
THAN INTENDED. The hook writes to absolute /boot, /boot/efi and /var/log; it
has no root-override knob and must not grow one just to be testable. So every
firing happens inside an unprivileged user+mount namespace (unshare
--map-root-user --mount) with fixture directories bind-mounted over those
three paths. The namespace is not decoration: test_host_is_isolated below
fires the hook with a fixture that makes it write, and then asserts the bytes
landed in the fixture and that the host's own files did not move.

PATH is replaced outright, not prepended to, so "ukify is absent" is true by
construction rather than by hoping the host has none. For the same reason the
target's /etc/crypttab and /etc/kernel/cmdline are the fixture's, through an
overlay on /etc inside the namespace: the hook reads both, and the machine
running the suite has its own.
"""

import hashlib
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from pkm.installer import BOOT_PATH_STALE_EXIT

REPO_ROOT = Path(__file__).resolve().parents[1]
HOOK = REPO_ROOT / "packages" / "core" / "linux-kernel" / "hooks" / "post-install.sh"
UPDATER = REPO_ROOT / "scripts" / "update-boot-menu.sh"
# The hook sources this before it does anything, and refuses to run without it,
# so every fixture stages it at the path the linux-kernel recipe installs it to.
# It is the REAL helper for the same reason the updater is: the message under
# test is the shipped one or it is not the message under test.
MOK_HELPER = REPO_ROOT / "scripts" / "mok-signing.sh"

KVER = "6.18.10-igos-17"
VALID_MACHINE_ID = "0123456789abcdef0123456789abcdef"
# The target's own kernel command line (/etc/kernel/cmdline).
FIXTURE_CMDLINE = "root=PARTUUID=fixture-root ro quiet"
# The image an earlier release left on the ESP, where a case needs one.
PREVIOUS_IMAGE = "intergenos-6.18.10-igos-16.efi"

# The commands the hook reaches for through PATH. Anything not listed is
# absent inside the fixture, which is how "ukify not on PATH" is made true.
NEEDED = (
    "bash", "cat", "stat", "date", "mkdir", "grep", "tr", "sed", "basename",
    "tee", "cp", "ls", "rm", "find", "readlink", "dirname", "cut", "sort",
    "head", "awk", "chmod", "mv", "sh",
    # The signing helper reads the key's protection state with openssl and its
    # Secure Boot state with od. Both are present on any machine this hook runs
    # on; leaving them out would make the helper fail for a reason that has
    # nothing to do with the messages under test. tail is the helper's last step
    # in reading the Secure Boot state byte; without it a fixture's enforcing
    # state reads as unreadable.
    "openssl", "od", "tail",
)


def _which(name):
    return shutil.which(name)


class Fixture:
    """A throwaway target tree the hook can be fired against."""

    def __init__(self, tmp, *, machine_id=None, with_ukify=False,
                 with_updater=False, esp_menu_dir=None, menu_repointable=True,
                 with_helper=True, encrypted_key=False,
                 secure_boot_enforcing=False, driver_rebuild_rc=None,
                 luks=False, cmdline=True, ukify_rc=0, microcode_helper_rc=0,
                 fde_builder_rc=None, cryptsetup_static=True, fde_cpio=False,
                 prune_rc=None, with_vmlinuz=True, esp_creatable=True,
                 previous_image=False, esp_mounted=True, efi_firmware=True):
        self.root = Path(tmp)
        for rel in ("boot/efi", "varlog", "libintergen", "bin",
                    "pkgroot/etc", "efivars", "varlibintergen/mok",
                    "varlibpkm", "etc-upper/kernel", "etc-work", "sysfirmware",
                    "espfs"):
            (self.root / rel).mkdir(parents=True, exist_ok=True)
        if efi_firmware:
            (self.root / "sysfirmware" / "efi" / "efivars").mkdir(parents=True)
        # An unmounted /boot/efi is the empty directory the root filesystem
        # holds for the partition to be mounted on.
        self.esp_mounted = esp_mounted
        if esp_mounted and esp_creatable:
            (self.root / "boot" / "efi" / "EFI" / "Linux").mkdir(parents=True)
        elif esp_mounted:
            # A file where the ESP's EFI directory belongs: the hook's
            # mkdir -p of its image directory fails on it, as it does on an
            # ESP that is read-only or full.
            (self.root / "boot" / "efi" / "EFI").write_text("not a directory\n")
        self.cmdline = cmdline

        # The target's own configuration, laid over the machine's /etc in
        # the namespace (an overlay, so the rest of /etc stays the machine's):
        # whether it is an encrypted install, and its kernel command line.
        (self.root / "etc-upper" / "crypttab").write_text(
            "cryptroot UUID=00000000-0000-4000-8000-000000000000 none luks\n"
            if luks else "# a plain install: no active entries\n")
        if cmdline:
            (self.root / "etc-upper" / "kernel" / "cmdline").write_text(
                FIXTURE_CMDLINE + "\n")
        else:
            # No command line at all: the machine's is whited out here, and
            # /proc/cmdline is covered inside the namespace (see _run).
            os.mknod(self.root / "etc-upper" / "kernel" / "cmdline",
                     stat.S_IFCHR, os.makedev(0, 0))
        # The machine's command-line fragments are its own too: a whiteout
        # (the overlay's own mark for "absent") hides that directory.
        os.mknod(self.root / "etc-upper" / "kernel" / "cmdline.d",
                 stat.S_IFCHR, os.makedev(0, 0))

        # The driver's module rebuild the hook chains to when the driver is
        # installed, at the fixed path the hook names (/var/lib/pkm/hooks/...;
        # the fixture's own directory is bound over /var/lib/pkm, so the hook
        # finds this stand-in or none, never the machine's). It exits with the
        # given status, 77 being the signing refusal.
        if driver_rebuild_rc is not None:
            rebuild = self.root / "varlibpkm" / "hooks" / "nvidia" / "rebuild-modules"
            rebuild.parent.mkdir(parents=True, exist_ok=True)
            rebuild.write_text("#!/bin/sh\n"
                               "echo '[nvidia:rebuild-modules] stand-in' >&2\n"
                               f"exit {driver_rebuild_rc}\n")
            rebuild.chmod(0o755)

        # The REAL signing helper, at the path the linux-kernel recipe installs
        # it to. The hook sources it before anything else and refuses without
        # it, which is correct on a machine — the same package ships both — and
        # would otherwise make every test here fail for that one reason.
        if with_helper:
            helper = self.root / "libintergen" / "mok-signing.sh"
            shutil.copy2(MOK_HELPER, helper)
            helper.chmod(0o644)

        # The signing key lives at a fixed path the hook names itself
        # (/var/lib/intergen/mok); the fixture's own directory is bound over it,
        # so the key the hook finds is this one or none — never the host's.
        if encrypted_key:
            env = dict(os.environ, IGOS_TEST_PASS="fixture-passphrase-1")
            mok = self.root / "varlibintergen" / "mok"
            proc = subprocess.run(
                ["openssl", "req", "-new", "-x509", "-newkey", "rsa:2048",
                 "-keyout", str(mok / "mok.key"), "-out", str(mok / "mok.crt"),
                 "-days", "30", "-subj", "/CN=fixture owner key/",
                 "-passout", "env:IGOS_TEST_PASS"],
                env=env, capture_output=True, text=True)
            assert proc.returncode == 0, proc.stderr

        # Four attribute bytes and one state byte, as the firmware writes it.
        if secure_boot_enforcing:
            (self.root / "efivars"
             / "SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c").write_bytes(
                 b"\x06\x00\x00\x00\x01")

        # A vmlinuz has to exist or the hook exits before anything under test.
        if with_vmlinuz:
            (self.root / "boot" / f"vmlinuz-{KVER}").write_text("not a real kernel\n")
        if previous_image:
            (self.root / "boot" / "efi" / "EFI" / "Linux" / PREVIOUS_IMAGE).write_bytes(
                b"the previous release's signed image\n")

        # Stand-ins for the tools the hook starts from /usr/lib/intergen, each
        # printing one line on each stream so a test can find its whole output,
        # and exiting with the status given (None: the tool is absent). The
        # microcode helper is present by default: the kernel package ships it.
        def tool(name, rc, body=""):
            if rc is None:
                return
            path = self.root / "libintergen" / name
            path.write_text("#!/bin/sh\n"
                            f"echo '{name} stand-in: its stdout'\n"
                            f"echo '{name} stand-in: its stderr' >&2\n"
                            + body + f"exit {rc}\n")
            path.chmod(0o755)
        tool("build-microcode-cpio.sh", microcode_helper_rc)
        tool("prune-old-kernels.sh", prune_rc)
        # The unlock initramfs builder writes its output file only on success.
        tool("build-fde-initramfs.sh", fde_builder_rc,
             "" if fde_builder_rc else 'printf "fresh unlock initramfs for %s\\n" "$1" > "$2"\n')
        if cryptsetup_static:
            tool("cryptsetup-static", 0)
        if fde_cpio:
            (self.root / "libintergen" / "fde-initramfs.cpio.gz").write_bytes(
                b"an unlock initramfs made for an earlier kernel\n")

        for name in NEEDED:
            src = _which(name)
            if src:
                (self.root / "bin" / name).symlink_to(src)

        if with_ukify:
            # Stands in for the real builder only so the hook can reach the
            # boot-menu step below. It produces a file and exits 0; nothing
            # here asserts anything about UKI contents.
            ukify = self.root / "bin" / "ukify"
            ukify.write_text(
                "#!/bin/sh\n"
                f": > '{self.root}/ukify.ran'\n"
                "echo 'ukify stand-in: its stdout'\n"
                "echo 'ukify stand-in: its stderr' >&2\n"
                f"[ {ukify_rc} -eq 0 ] || exit {ukify_rc}\n"
                "for a in \"$@\"; do\n"
                "  case \"$a\" in --output=*) out=${a#--output=} ;; esac\n"
                "done\n"
                "[ -n \"${out:-}\" ] && : > \"$out\"\n"
                "exit 0\n"
            )
            ukify.chmod(0o755)

        if with_updater:
            # The REAL shipped updater, at the path the linux-kernel recipe
            # installs it to (packages/core/linux-kernel/build.sh).
            dst = self.root / "libintergen" / "update-boot-menu.sh"
            shutil.copy2(UPDATER, dst)
            dst.chmod(0o755)

        if esp_menu_dir:
            d = self.root / "boot" / "efi" / "EFI" / esp_menu_dir
            d.mkdir(parents=True, exist_ok=True)
            if menu_repointable:
                # The installer's shape: the default entry is pinned by the id
                # /etc/default/grub names, which the updater requires.
                body = ('menuentry "InterGenOS 6.18.10-igos-1 (UKI)" --id intergenos-uki {\n'
                        "    chainloader /EFI/Linux/intergenos-6.18.10-igos-1.efi\n"
                        "}\n")
            else:
                # Carries kernel-release tokens, so the updater recognizes the
                # menu and edits it, but no UKI chainloader line, so its own
                # post-edit verification refuses the result and restores the
                # backup. That is a REAL update failure at a REAL resolved
                # path - the case whose warning has to name that path.
                body = ('menuentry "InterGenOS 6.18.10-igos-1" {\n'
                        "    linux /boot/vmlinuz-6.18.10-igos-1 ro\n"
                        "}\n")
            (d / "grub.cfg").write_text(body)

        if machine_id is not None:
            (self.root / "pkgroot" / "etc" / "machine-id").write_text(machine_id)

    @property
    def log(self):
        return self.root / "varlog" / "intergen-kernel-postinstall.log"


def hook_lines(out):
    """Only the hook's OWN messages.

    Everything the hook shells out to also writes here - the updater's
    diagnostics among them - and an assertion against the whole blob would
    pass on the strength of a message some other program printed. That is how
    a check goes green on the very defect it exists to catch, so the stream is
    split by its author before anything is asserted about it.
    """
    return "\n".join(l for l in out.splitlines()
                      if "[linux-kernel:post-install]" in l)


def _run(fixture, package_version="6.18.10", package_name="linux-kernel"):
    """Run the real hook inside a user+mount namespace over the fixture.

    The namespace is what keeps this off the machine running the suite; see
    the module docstring. ``package_version`` is what pkm passes in
    PKM_PACKAGE_VERSION; the installer's own re-run passes "installer-final".
    ``package_name`` is PKM_PACKAGE_NAME: the package whose post-install pkm
    ran, which is intel-ucode or nvidia when either starts this hook, and the
    one pkm marks unfinished when it refuses.
    """
    inner = (
        'mount --bind "$FIXTURE_ROOT/boot" /boot && '
        # The EFI system partition is a filesystem of its own at /boot/efi: the
        # fixture's directory is copied onto a tmpfs mounted there, and back
        # after the firing, so a case reads what the hook left on it. A case
        # where it is not mounted fires on the directory itself.
        '{ [ "$FIXTURE_ESP_MOUNTED" != 1 ] || { '
        'mount -t tmpfs fixture-esp "$FIXTURE_ROOT/espfs" && '
        'cp -a "$FIXTURE_ROOT/boot/efi/." "$FIXTURE_ROOT/espfs/" && '
        'mount --bind "$FIXTURE_ROOT/espfs" /boot/efi; }; } && '
        'mount --bind "$FIXTURE_ROOT/varlog" /var/log && '
        'mount --bind "$FIXTURE_ROOT/libintergen" /usr/lib/intergen && '
        'mount --bind "$FIXTURE_ROOT/varlibintergen" /var/lib/intergen && '
        # The driver's module rebuild is found under /var/lib/pkm; a machine
        # without that directory has none for the hook to reach.
        '{ [ ! -d /var/lib/pkm ] || mount --bind "$FIXTURE_ROOT/varlibpkm" /var/lib/pkm; } && '
        # An EMPTY directory over the firmware variables, so the fixture's
        # Secure Boot state is UNREADABLE rather than whatever the machine
        # running the suite happens to report. Without this these tests would
        # read the host: on a host with Secure Boot enforcing, a fixture with no
        # signing key is a refusal, and every message assertion below would fail
        # for that reason instead of the one it is testing. The unreadable state
        # is also the true state of a system being composed, which is the case
        # these install-ordering messages are about. Whether the machine booted
        # through EFI at all is the fixture's too: its own /sys/firmware, with
        # an efi directory unless the case is a machine without one.
        'mount --bind "$FIXTURE_ROOT/sysfirmware" /sys/firmware && '
        '{ [ ! -d "$FIXTURE_ROOT/sysfirmware/efi" ] || '
        'mount --bind "$FIXTURE_ROOT/efivars" /sys/firmware/efi/efivars; } && '
        # The target's /etc/crypttab and /etc/kernel/cmdline are the fixture's,
        # laid over the machine's /etc.
        'mount -t overlay overlay -o "lowerdir=/etc,upperdir=$FIXTURE_ROOT/etc-upper,'
        'workdir=$FIXTURE_ROOT/etc-work" /etc && '
        '{ [ "$FIXTURE_CMDLINE" = 1 ] || mount --bind /dev/null /proc/cmdline; } && '
        '{ PATH="$FIXTURE_ROOT/bin" "$FIXTURE_ROOT/bin/bash" "$HOOK_PATH"; rc=$?; } && '
        '{ [ "$FIXTURE_ESP_MOUNTED" != 1 ] || { umount /boot/efi && '
        'find "$FIXTURE_ROOT/boot/efi" -mindepth 1 -delete && '
        'cp -a "$FIXTURE_ROOT/espfs/." "$FIXTURE_ROOT/boot/efi/"; }; } && '
        'exit "$rc"'
    )
    env = dict(os.environ)
    env.update({
        "FIXTURE_ROOT": str(fixture.root),
        "FIXTURE_CMDLINE": "1" if fixture.cmdline else "0",
        "FIXTURE_ESP_MOUNTED": "1" if fixture.esp_mounted else "0",
        "HOOK_PATH": str(HOOK),
        "PKM_PACKAGE_NAME": package_name,
        "PKM_PACKAGE_VERSION": package_version,
        "PKM_PACKAGE_ROOT": str(fixture.root / "pkgroot"),
    })
    proc = subprocess.run(
        ["unshare", "--map-root-user", "--mount", "/bin/bash", "-c", inner],
        capture_output=True, text=True, env=env, timeout=180,
    )
    return proc


def fire(fixture, **kwargs):
    """The hook's combined output."""
    proc = _run(fixture, **kwargs)
    return proc.stdout + proc.stderr


def fire_rc(fixture):
    """Same firing, returning the hook's exit status."""
    return _run(fixture).returncode


class FirmwareStateIsNotReadFromTheHost(unittest.TestCase):
    """The fixture's Secure Boot state must come from the fixture.

    Added 2026-09-17 with the signing-passphrase change. The hook now asks what
    the firmware is doing, and without the empty bind over the firmware
    variables it would ask the machine running the suite — so on a host with
    Secure Boot enforcing, a fixture with no signing key is a refusal and every
    message assertion in this file fails for that reason instead of its own.
    A bind that silently stopped working would put the tests back on the host,
    so the state is asserted rather than assumed.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name
        self.addCleanup(self._tmp.cleanup)

    def test_the_fixture_reports_an_unreadable_secure_boot_state(self):
        msgs = hook_lines(fire(Fixture(self.tmp, machine_id=VALID_MACHINE_ID,
                                       with_ukify=True, with_updater=True)))
        self.assertIn("COULD NOT BE READ", msgs,
                      "the hook read a Secure Boot state from somewhere; if that "
                      "is the host's, these tests are reading the machine they "
                      "run on")

    def test_the_three_firmware_answers_are_three_different_sentences(self):
        """On, off and unreadable are three answers and must not collapse.

        Asserted against the shipped hook's own text because only one of the
        three is reachable from a fixture: "enabled" needs firmware that
        enforces, and "off" needs firmware that does not.
        """
        text = HOOK.read_text(encoding="utf-8")
        self.assertIn("Secure Boot is enabled on this machine", text)
        self.assertIn("Secure Boot OFF", text)
        self.assertIn("COULD NOT BE READ", text)

    def test_an_unsigned_build_still_happens_when_nothing_enforces_it(self):
        """A system being composed has no firmware to ask and must still build."""
        msgs = hook_lines(fire(Fixture(self.tmp, machine_id=VALID_MACHINE_ID,
                                       with_ukify=True, with_updater=True)))
        self.assertIn("UKI built at", msgs)
        self.assertIn("UNSIGNED", msgs)


class TargetConfigurationIsNotReadFromTheHost(unittest.TestCase):
    """The target's crypttab and kernel command line come from the fixture.

    The hook reads /etc/crypttab to decide whether it is building for an
    encrypted install, and /etc/kernel/cmdline for the image's command line.
    The fixture supplied neither, so the hook read the machine running the
    suite: on an encrypted host (2026-11-02, an active /etc/crypttab entry)
    every fixture here was an encrypted install with no unlock initramfs, and
    every image carried the host's own command line. Asserted rather than
    assumed, as the firmware state is above.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name
        self.addCleanup(self._tmp.cleanup)

    def test_a_plain_fixture_is_a_plain_install(self):
        msgs = hook_lines(fire(Fixture(self.tmp, machine_id=VALID_MACHINE_ID,
                                       with_ukify=True, with_updater=True)))
        self.assertIn("UKI built at", msgs)
        self.assertNotIn("LUKS install detected", msgs,
                         "a fixture with no active crypttab entry was read as an "
                         "encrypted install; the hook read the host's /etc/crypttab")

    def test_an_encrypted_fixture_is_an_encrypted_install(self):
        msgs = hook_lines(fire(Fixture(self.tmp, machine_id=VALID_MACHINE_ID,
                                       with_ukify=True, with_updater=True,
                                       luks=True)))
        self.assertIn("LUKS install detected", msgs,
                      "a fixture with an active crypttab entry was not read as an "
                      "encrypted install; the hook read the host's /etc/crypttab")

    def test_the_image_carries_the_fixtures_command_line(self):
        out = fire(Fixture(self.tmp, machine_id=VALID_MACHINE_ID,
                           with_ukify=True, with_updater=True))
        self.assertIn(f"--cmdline={FIXTURE_CMDLINE}\n", out,
                      "the image's command line is not the fixture's; the hook "
                      "read the host's")


class KernelHookMessages(unittest.TestCase):

    def setUp(self):
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = self._tmp.name

    # ---------- the harness itself ----------

    def test_unshare_is_available(self):
        """A harness that cannot build its namespace must fail, not skip."""
        self.assertIsNotNone(_which("unshare"),
                             "unshare(1) absent: this suite cannot isolate the host")
        probe = subprocess.run(
            ["unshare", "--map-root-user", "--mount", "/bin/true"],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(probe.returncode, 0,
                         f"unprivileged mount namespaces unavailable: {probe.stderr}")

    def test_host_is_isolated(self):
        """The hook writes; prove the writes land in the fixture, not the host."""
        host_log = Path("/var/log/intergen-kernel-postinstall.log")
        before = (host_log.stat().st_mtime, host_log.stat().st_size) if host_log.exists() else None
        host_boot_before = hashlib.sha256(
            "\n".join(sorted(os.listdir("/boot"))).encode()).hexdigest()

        f = Fixture(self.tmp)
        out = fire(f)

        self.assertTrue(f.log.exists(),
                        f"the hook wrote no log inside the fixture; it may not have run: {out}")
        self.assertIn("linux-kernel:post-install", f.log.read_text())

        after = (host_log.stat().st_mtime, host_log.stat().st_size) if host_log.exists() else None
        self.assertEqual(before, after,
                         "the hook reached the HOST's kernel post-install log")
        self.assertEqual(
            host_boot_before,
            hashlib.sha256("\n".join(sorted(os.listdir("/boot"))).encode()).hexdigest(),
            "the hook changed the HOST's /boot listing")

    # ---------- I-03: the ukify-absent message ----------

    def test_ukify_absent_on_first_install_names_the_ordering(self):
        f = Fixture(self.tmp)          # no machine-id -> not yet booted
        msgs = hook_lines(fire(f))
        self.assertIn("ukify", msgs)
        self.assertIn("first-install ordering", msgs,
                      "the message does not say the ordering is why ukify is absent")
        self.assertIn("systemd-pass2", msgs,
                      "the message does not name the package that ships ukify")

    def test_ukify_absent_message_makes_no_false_claim(self):
        msgs = hook_lines(fire(Fixture(self.tmp)))
        self.assertNotIn("install ships systemd without UKI builder", msgs,
                         "still claims the install ships no UKI builder; "
                         "systemd-pass2 builds ukify with -D ukify=enabled")
        self.assertNotIn("grub-loads-vmlinuz path remains canonical", msgs,
                         "still calls grub-loads-vmlinuz canonical; the signed "
                         "UKI is the canonical path and that entry is the fallback")

    def test_ukify_absent_on_a_running_system_is_a_warning(self):
        f = Fixture(self.tmp, machine_id=VALID_MACHINE_ID)
        msgs = hook_lines(fire(f))
        self.assertIn("NOT FINISHED", msgs,
                      "a missing UKI builder on a system that has already booted "
                      "is a real failure and must be reported as one")
        self.assertIn(KVER, msgs)
        self.assertNotIn("first-install ordering", msgs,
                         "a booted system is not a first install and must not be "
                         "told its ordering explains anything")

    def test_ukify_absent_during_an_install_still_exits_zero(self):
        """The expected order during an install never fails the kernel install.

        On a system that has booted the same absence leaves the boot path
        stale and exits 78 (StaleBootPathIsNotFinished below)."""
        self.assertEqual(fire_rc(Fixture(self.tmp)), 0)

    # ---------- I-04: the boot-menu message ----------

    def test_menu_message_never_prints_the_lowercase_path(self):
        for machine_id in (None, VALID_MACHINE_ID):
            with self.subTest(machine_id=machine_id):
                f = Fixture(os.path.join(self.tmp, f"lc-{machine_id}"),
                            machine_id=machine_id, with_ukify=True,
                            with_updater=True)
                self.assertNotIn("/EFI/intergenos/grub.cfg", hook_lines(fire(f)),
                                 "still offers /boot/efi/EFI/intergenos/grub.cfg, "
                                 "which exists on no installed system")

    def test_menu_message_names_the_path_the_updater_resolved(self):
        """Resolution comes from the updater, so a discovered menu is named."""
        f = Fixture(self.tmp, machine_id=VALID_MACHINE_ID, with_ukify=True,
                    with_updater=True, esp_menu_dir="IGOSMENU",
                    menu_repointable=False)
        msgs = hook_lines(fire(f))
        self.assertIn("/boot/efi/EFI/IGOSMENU/grub.cfg", msgs,
                      "the hook's own message does not name the menu the shipped "
                      "updater resolved; the path is still spelled in the hook")

    def test_menu_absent_on_first_install_is_not_an_emergency_warning(self):
        msgs = hook_lines(fire(Fixture(self.tmp, with_ukify=True, with_updater=True)))
        self.assertNotIn("can drop to emergency mode", msgs,
                         "the initial install's expected ordering is still "
                         "reported as an impending emergency-mode boot")
        self.assertIn("has not booted", msgs,
                      "the message does not say why this is the expected order")

    def test_menu_failure_on_a_running_system_stays_loud(self):
        f = Fixture(self.tmp, machine_id=VALID_MACHINE_ID, with_ukify=True,
                    with_updater=True)
        msgs = hook_lines(fire(f))
        self.assertIn("WARNING", msgs)
        self.assertIn("emergency mode", msgs,
                      "on a system that has booted, a failed menu update is "
                      "still the one degrade that breaks the NEXT boot")

    def test_a_menu_naming_the_release_without_its_image_is_a_failure(self):
        """Every entry already names the release and none chainloads its image
        (the menu has no unified-kernel section): the updater said "nothing to
        do" and this hook "boot menu updated". The updater refuses it now,
        naming the section's state, and the warning sends the reader to that
        reason rather than to a token rewrite the menu already has."""
        f = Fixture(self.tmp, machine_id=VALID_MACHINE_ID, with_ukify=True,
                    with_updater=True)
        menu_dir = f.root / "boot" / "efi" / "EFI" / "InterGenOS"
        menu_dir.mkdir(parents=True, exist_ok=True)
        (menu_dir / "grub.cfg").write_text(
            "menuentry 'InterGenOS GNU/Linux' {\n"
            f"    linux /boot/vmlinuz-{KVER} ro\n"
            "}\n")
        out = fire(f)
        msgs = hook_lines(out)
        self.assertNotIn(f"boot menu updated to {KVER}", msgs,
                         "a menu with nothing that starts the release's image "
                         "is reported as updated")
        self.assertIn("boot-menu update FAILED", msgs)
        self.assertIn("the updater's own reason is on the line above", msgs)
        self.assertIn("unified-kernel section is absent", out,
                      "the updater's refusal does not name the section's state")

    def test_the_installers_own_rebuild_is_not_an_emergency_warning(self):
        """The installer re-runs this hook (bootloader.build_final_uki, which
        passes PKM_PACKAGE_VERSION=installer-final) after the target's
        machine-id is written, so the hook reads a system that has booted, and
        before the installer composes the menu from the image it builds. The
        fixture is the running-system case's above, which stays loud; only the
        version differs."""
        f = Fixture(self.tmp, machine_id=VALID_MACHINE_ID, with_ukify=True,
                    with_updater=True)
        msgs = hook_lines(fire(f, package_version="installer-final"))
        self.assertNotIn("emergency mode", msgs,
                         "the installer's own rebuild, before the installer "
                         "composes the menu, is reported as an impending "
                         "emergency-mode boot")
        self.assertNotIn("boot-menu update FAILED", msgs)
        self.assertIn("the installer composes the boot menu", msgs,
                      "the message does not say who composes the menu next")


class RefusalsCarryTheRefusalStatus(unittest.TestCase):
    """A refused signing exits 77, which the package manager reports.

    Measured on a real driver install, 2026-10-16: the boot-image signing was
    refused, the hook exited 1, the driver's post-install logged a warning, and
    the package manager reported the install complete; the machine rebooted
    into an image without the driver's cmdline. 77 is the signing helper's
    MOK_REFUSED_EXIT, the status pkm reads as "this install did not finish".
    On the tree before the change every case below exited 1.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = self._tmp.name

    def test_no_usable_passphrase_is_the_refusal_status(self):
        # A protected key and no way to ask the owner: the refusal path.
        f = Fixture(self.tmp, machine_id=VALID_MACHINE_ID, with_ukify=True,
                    with_updater=True, encrypted_key=True)
        proc = _run(f)
        msgs = hook_lines(proc.stdout + proc.stderr)
        self.assertIn("REFUSING TO SIGN", msgs)
        self.assertEqual(proc.returncode, 77, msgs)
        # The recovery line names the secret it needs and the one it is not.
        self.assertIn("signing key passphrase", msgs)
        self.assertIn("not the MOK enrollment password", msgs)

    def test_no_key_where_secure_boot_enforces_is_the_refusal_status(self):
        f = Fixture(self.tmp, machine_id=VALID_MACHINE_ID, with_ukify=True,
                    with_updater=True, secure_boot_enforcing=True)
        proc = _run(f)
        msgs = hook_lines(proc.stdout + proc.stderr)
        self.assertIn("Secure Boot is enabled on this machine", msgs)
        self.assertEqual(proc.returncode, 77, msgs)

    def test_no_helper_on_a_booted_system_is_the_refusal_status(self):
        f = Fixture(self.tmp, machine_id=VALID_MACHINE_ID, with_helper=False)
        proc = _run(f)
        msgs = hook_lines(proc.stdout + proc.stderr)
        self.assertIn("FATAL", msgs)
        self.assertEqual(proc.returncode, 77, msgs)

    def test_no_helper_during_an_install_is_the_expected_order(self):
        # The second kernel pass installs this same hook and extracts before
        # the package that ships the helper (the R001.3 install of 2026-10-16:
        # its fire exited 1 at 23:57:21). The installer signs the boot image
        # itself after the package phase, so this fire has nothing to refuse.
        f = Fixture(self.tmp, with_helper=False)       # not yet booted
        proc = _run(f)
        msgs = hook_lines(proc.stdout + proc.stderr)
        self.assertIn("first-install ordering", msgs)
        self.assertEqual(proc.returncode, 0, msgs)

    def test_the_boot_image_is_signed_only_through_the_helper(self):
        # The helper runs the signer away from the terminal; a second copy of
        # the signing line in the hook would be the raw-prompt defect again.
        text = HOOK.read_text(encoding="utf-8")
        self.assertIn("mok_build_signed_uki", text)
        self.assertNotIn('ukify "${UKIFY_ARGS[@]}" 2>&1 < <(printf', text)


def _recovery_lines(msgs):
    """The hook's lines that end in a command, the command alone."""
    return [l.split("[linux-kernel:post-install]", 1)[1].strip()
            for l in msgs.splitlines() if "sudo " in l]


class RefusalsNameTheInstallThatDidNotFinish(unittest.TestCase):
    """A refusal names the reinstall that clears what pkm marks unfinished.

    pkm marks the package whose post-install exited 77 as degraded and names
    `sudo pkm reinstall <that package>`. When intel-ucode's or nvidia's
    post-install started this hook, that package is the one marked, yet the
    refusal line named linux-kernel, and following it left the mark in place
    (pkm verify failing, the Welcomer's driver step unfinished). A refused
    driver-module signing named the driver's rebuild script, which signs the
    modules and leaves the mark too.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = self._tmp.name

    def test_a_refused_signing_names_the_package_pkm_ran(self):
        for name in ("linux-kernel", "linux-kernel-pass2", "intel-ucode", "nvidia"):
            with self.subTest(package=name):
                f = Fixture(os.path.join(self.tmp, name), machine_id=VALID_MACHINE_ID,
                            with_ukify=True, with_updater=True, encrypted_key=True)
                proc = _run(f, package_name=name)
                msgs = hook_lines(proc.stdout + proc.stderr)
                self.assertEqual(proc.returncode, 77, msgs)
                self.assertEqual(_recovery_lines(msgs), [f"sudo pkm reinstall {name}"], msgs)

    def test_a_missing_helper_names_the_kernel_then_the_package_pkm_ran(self):
        f = Fixture(os.path.join(self.tmp, "chained"), machine_id=VALID_MACHINE_ID,
                    with_helper=False)
        proc = _run(f, package_name="intel-ucode")
        msgs = hook_lines(proc.stdout + proc.stderr)
        self.assertEqual(proc.returncode, 77, msgs)
        self.assertIn("restore the helper: sudo pkm reinstall linux-kernel", msgs)
        self.assertIn("then finish the install of intel-ucode: sudo pkm reinstall intel-ucode", msgs)
        f = Fixture(os.path.join(self.tmp, "own"), machine_id=VALID_MACHINE_ID,
                    with_helper=False)
        msgs = hook_lines(fire(f))
        self.assertIn("restore the helper: sudo pkm reinstall linux-kernel", msgs)
        self.assertNotIn("then finish the install", msgs)

    def test_a_refused_driver_signing_names_the_install_not_the_rebuild(self):
        for name in ("linux-kernel", "intel-ucode"):
            with self.subTest(package=name):
                f = Fixture(os.path.join(self.tmp, name), machine_id=VALID_MACHINE_ID,
                            with_ukify=True, with_updater=True, driver_rebuild_rc=77)
                proc = _run(f, package_name=name)
                msgs = hook_lines(proc.stdout + proc.stderr)
                self.assertEqual(proc.returncode, 77, msgs)
                self.assertIn("NVIDIA", msgs)
                self.assertIn(f"sudo pkm reinstall {name}", _recovery_lines(msgs), msgs)
                self.assertNotIn("rebuild-modules", "\n".join(_recovery_lines(msgs)),
                                 "the refusal still offers the rebuild alone, which "
                                 "leaves the install marked unfinished")


def _booted(tmp, **kwargs):
    """A booted system whose kernel upgrade has everything it needs.

    The menu is the installer's, naming an earlier release, so the shipped
    updater repoints it; every case below changes one thing from this."""
    opts = dict(machine_id=VALID_MACHINE_ID, with_ukify=True, with_updater=True,
                esp_menu_dir="InterGenOS")
    opts.update(kwargs)
    return Fixture(tmp, **opts)


def _tool_output_logged(fixture, name):
    """Both lines a stand-in printed are in the hook's log file."""
    log = fixture.log.read_text()
    return (f"{name} stand-in: its stdout" in log
            and f"{name} stand-in: its stderr" in log)


class StaleBootPathIsNotFinished(unittest.TestCase):
    """A fire that leaves this machine's boot path stale exits 78.

    78 is the package manager's BOOT_PATH_STALE_EXIT: a package whose
    post-install hook exits with it is reported as an install that did not
    finish and is marked degraded, where any other non-zero status is a warning
    and zero a success. On the tree before the change every case below exited
    0 on a system that had booted, most of them with a WARNING in the log, so a
    kernel upgrade that left the next boot on a stale path was reported
    installed. The reason reaches the package manager's own output on the
    hook's stderr, which the package manager passes through as the hook runs;
    each failing tool's whole output is in the hook's log file.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = self._tmp.name

    def _stale(self, fixture, reason, package_name="linux-kernel", **kwargs):
        proc = _run(fixture, package_name=package_name, **kwargs)
        msgs = hook_lines(proc.stderr)
        self.assertEqual(proc.returncode, BOOT_PATH_STALE_EXIT, msgs)
        self.assertIn("NOT FINISHED", msgs)
        self.assertIn(reason, msgs)
        self.assertIn("Do not reboot until this is finished", msgs)
        self.assertIn(f"sudo pkm reinstall {package_name}", _recovery_lines(msgs))
        return msgs

    def test_a_complete_upgrade_exits_zero(self):
        """The control: nothing below fires on the fixture it starts from."""
        proc = _run(_booted(self.tmp))
        msgs = hook_lines(proc.stderr)
        self.assertEqual(proc.returncode, 0, msgs)
        self.assertIn(f"boot menu updated to {KVER}", msgs)
        self.assertNotIn("NOT FINISHED", msgs)

    def test_a_failed_unlock_initramfs_build(self):
        f = _booted(self.tmp, luks=True, fde_builder_rc=3, fde_cpio=True)
        msgs = self._stale(f, "the unlock initramfs was not rebuilt for")
        self.assertIn("exit 3", msgs)
        self.assertTrue(_tool_output_logged(f, "build-fde-initramfs.sh"),
                        "the builder's own output is not in the hook's log")
        # The fallback is unchanged: the image is built with the existing one.
        self.assertIn("UKI built at", msgs)
        self.assertIn("bundling FDE initramfs", msgs)

    def test_an_incomplete_unlock_chain(self):
        for name, kwargs in (("no-builder", {}),
                             ("no-cryptsetup", dict(fde_builder_rc=0,
                                                    cryptsetup_static=False))):
            with self.subTest(name):
                f = _booted(os.path.join(self.tmp, name), luks=True,
                            fde_cpio=True, **kwargs)
                msgs = self._stale(f, "the unlock initramfs was not rebuilt for")
                missing = "cryptsetup-static" if kwargs else "build-fde-initramfs.sh"
                self.assertIn(f"/usr/lib/intergen/{missing} is missing", msgs)
                self.assertIn("UKI built at", msgs)

    def test_a_failed_microcode_refresh(self):
        f = _booted(self.tmp, microcode_helper_rc=4)
        msgs = self._stale(f, "the microcode images were not refreshed")
        self.assertIn("exit 4", msgs)
        self.assertTrue(_tool_output_logged(f, "build-microcode-cpio.sh"),
                        "the helper's own output is not in the hook's log")
        self.assertIn("UKI built at", msgs)

    def test_a_missing_microcode_helper(self):
        f = _booted(self.tmp, microcode_helper_rc=None)
        self._stale(f, "/usr/lib/intergen/build-microcode-cpio.sh is missing")

    def test_no_ukify(self):
        for name in ("linux-kernel", "intel-ucode"):
            with self.subTest(package=name):
                f = _booted(os.path.join(self.tmp, name), with_ukify=False)
                msgs = self._stale(f, "ukify absent on a system that has already booted",
                                   package_name=name)
                # One command finishes it: the reinstall of the package pkm ran.
                self.assertEqual(_recovery_lines(msgs), [f"sudo pkm reinstall {name}"])

    def test_a_failed_unsigned_build(self):
        f = _booted(self.tmp, ukify_rc=1)
        msgs = self._stale(f, "the boot image could not be built (builder exit 1")
        self.assertTrue(_tool_output_logged(f, "ukify"))
        self.assertNotIn("UKI built at", msgs)

    def test_a_failed_menu_update(self):
        f = _booted(self.tmp, menu_repointable=False)
        msgs = self._stale(f, f"the boot menu was not moved to {KVER}")
        self.assertIn("boot-menu update FAILED", msgs)

    def test_no_menu_updater(self):
        f = _booted(self.tmp, with_updater=False)
        self._stale(f, "/usr/lib/intergen/update-boot-menu.sh is missing")

    def test_a_failed_driver_rebuild(self):
        f = _booted(self.tmp, driver_rebuild_rc=1)
        msgs = self._stale(f, f"the NVIDIA driver's modules were not rebuilt for {KVER}")
        self.assertIn("exit 1", msgs)

    def test_a_failed_prune_stays_a_warning(self):
        """Kernels kept, not kernels lost: the boot path is the new one."""
        f = _booted(self.tmp, prune_rc=2)
        proc = _run(f)
        msgs = hook_lines(proc.stderr)
        self.assertEqual(proc.returncode, 0, msgs)
        self.assertIn("WARNING: kernel retention prune reported an error", msgs)
        self.assertNotIn("NOT FINISHED", msgs)
        self.assertTrue(_tool_output_logged(f, "prune-old-kernels.sh"))

    def test_no_new_kernel(self):
        f = _booted(self.tmp, with_vmlinuz=False)
        self._stale(f, "no /boot/vmlinuz-*-igos* found")

    def test_no_command_line_source(self):
        f = _booted(self.tmp, cmdline=False)
        self._stale(f, "no kernel command line to build the boot image with")

    def test_an_image_directory_that_cannot_be_created(self):
        f = _booted(self.tmp, esp_creatable=False, esp_menu_dir=None)
        msgs = self._stale(f, "cannot create /boot/efi/EFI/Linux")
        # mkdir's own reason, not a guess at it.
        self.assertIn("Not a directory", msgs)

    def test_no_unlock_initramfs_builds_no_image(self):
        """An image without the unlock initramfs would stop at its unlock, so
        none is built or signed and the previous one stays the boot target."""
        for name, kwargs in (("no-builder", {}), ("failed-builder", dict(fde_builder_rc=3))):
            with self.subTest(name):
                f = _booted(os.path.join(self.tmp, name), luks=True,
                            previous_image=True, **kwargs)
                previous = f.root / "boot" / "efi" / "EFI" / "Linux" / PREVIOUS_IMAGE
                before = previous.read_bytes()
                msgs = self._stale(f, "there is no unlock initramfs at "
                                      "/usr/lib/intergen/fde-initramfs.cpio.gz")
                self.assertFalse((f.root / "ukify.ran").exists(),
                                 "the image builder ran with no unlock initramfs")
                self.assertEqual(previous.read_bytes(), before)
                self.assertEqual(sorted(p.name for p in previous.parent.iterdir()),
                                 [PREVIOUS_IMAGE])

    def test_an_unmounted_efi_system_partition_is_refused_before_writing(self):
        """An image written to an unmounted /boot/efi lands on the root
        filesystem, where the firmware never reads it, and was reported built."""
        f = _booted(self.tmp, esp_mounted=False, esp_menu_dir=None)
        msgs = self._stale(f, "the EFI system partition is not mounted at /boot/efi")
        self.assertIn("the same filesystem as /boot", msgs)
        self.assertEqual(list((f.root / "boot" / "efi").iterdir()), [],
                         "something was written to the unmounted /boot/efi")
        self.assertFalse((f.root / "ukify.ran").exists())
        self.assertNotIn("build-microcode-cpio.sh stdout+stderr", f.log.read_text(),
                         "the refusal came after the hook had started writing")

    def test_a_machine_that_did_not_boot_through_efi_is_not_asked(self):
        """No EFI firmware: there is no system partition for /boot/efi to be."""
        f = _booted(self.tmp, esp_mounted=False, efi_firmware=False)
        proc = _run(f)
        msgs = hook_lines(proc.stderr)
        self.assertEqual(proc.returncode, 0, msgs)
        self.assertNotIn("not mounted at /boot/efi", msgs)
        self.assertIn("UKI built at", msgs)

    def test_a_package_phase_fire_still_exits_zero(self):
        """During an install the installer re-runs the hook after the package
        phase and checks that image, so a package-phase fire never marks the
        install; it says what it left and who finishes it."""
        f = Fixture(self.tmp, with_ukify=True, with_updater=True,
                    microcode_helper_rc=4, ukify_rc=1)     # not yet booted
        proc = _run(f)
        msgs = hook_lines(proc.stderr)
        self.assertEqual(proc.returncode, 0, msgs)
        self.assertIn("the microcode images were not refreshed", msgs)
        self.assertIn("the installer runs this hook again after the package", msgs)


class TheInstallersFinalFire(unittest.TestCase):
    """The installer's own build of the boot image stops the install.

    installer/backend/bootloader.py build_final_uki runs the hook in the target
    (PKM_PACKAGE_VERSION=installer-final) and raises on any status but zero, the
    hook's stderr in the error. A stale boot artifact there is a real failure of
    the install, so the hook's 78 reaches it as one. Only the chroot transport
    is replaced here: the hook and build_final_uki are the real ones.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = self._tmp.name

    def test_a_failed_unlock_initramfs_build_stops_the_install(self):
        from unittest import mock
        from installer.backend import bootloader
        f = _booted(os.path.join(self.tmp, "fixture"), luks=True,
                    fde_builder_rc=3, fde_cpio=True)
        target = Path(self.tmp) / "target"
        hook = target / "var" / "lib" / "pkm" / "hooks" / "linux-kernel" / "post-install"
        hook.parent.mkdir(parents=True)
        shutil.copy2(HOOK, hook)
        fired = []

        def run_in_target(_target, cmd, **_kwargs):
            if "/var/lib/pkm/hooks/linux-kernel/post-install" not in cmd:
                return 0, "", ""
            self.assertIn("PKM_PACKAGE_VERSION=installer-final", cmd)
            proc = _run(f, package_version="installer-final")
            fired.append(proc.returncode)
            return proc.returncode, proc.stdout, proc.stderr

        with mock.patch.object(bootloader.trace, "traced_run_chroot", run_in_target), \
                mock.patch.object(bootloader, "ingest_kernel_hook_log", lambda _t: None), \
                mock.patch.object(bootloader.mok, "signing_env", lambda _p: {}):
            with self.assertRaises(RuntimeError) as raised:
                bootloader.build_final_uki(str(target), {"efi": "/dev/fixture-esp",
                                                         "luks_enabled": True},
                                           mok_passphrase="fixture-passphrase")
        self.assertEqual(fired, [BOOT_PATH_STALE_EXIT])
        self.assertIn(f"rc={BOOT_PATH_STALE_EXIT}", str(raised.exception))
        self.assertIn("the unlock initramfs was not rebuilt for", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
