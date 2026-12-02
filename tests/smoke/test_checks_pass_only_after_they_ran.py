# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A smoke check prints PASS only after the read it rests on succeeded.

Each case runs one check module's function in bash with stand-in commands
first on PATH, so the check's producer can be made to fail the way a real
host fails it (a refused kernel log read, an unreadable service manager, an
unlistable device directory, a missing verifier), and reads the check's own
entry in the runner's result list: an input that could not be read is a
SKIP with a plain sentence, the runner's existing could-not-run status, and
never a PASS. A control beside each case keeps the producer working, so the
stand-ins are shown to reach the check and the verdict it gives stands.
"""
from __future__ import annotations

import os
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SMOKE_DIR = REPO_ROOT / "installer" / "smoke"
LIB_SH = SMOKE_DIR / "lib.sh"


def run_check(module: str, function: str, fakes: dict[str, str],
              extra_env: dict[str, str] | None = None) -> dict[str, tuple[str, str]]:
    """Run <function> from checks/<module>.sh, each fake command first on PATH.

    Returns {check id: (status, message)} from the runner's own result list.
    """
    with tempfile.TemporaryDirectory() as tmp:
        fakebin = Path(tmp) / "bin"
        fakebin.mkdir()
        for name, body in fakes.items():
            path = fakebin / name
            path.write_text("#!/bin/sh\n" + body + "\n")
            path.chmod(0o755)
        script = textwrap.dedent(
            f"""
            set -uo pipefail
            SMOKE_JSON=1
            . "{LIB_SH}"
            . "{SMOKE_DIR / 'checks' / (module + '.sh')}"
            {function}
            for r in "${{SMOKE_RESULTS[@]}}"; do printf '%s\\n' "$r"; done
            """
        )
        env = dict(os.environ, PATH=f"{fakebin}:{os.environ.get('PATH', '/usr/bin:/bin')}")
        env.update(extra_env or {})
        result = subprocess.run(
            ["/usr/bin/bash", "-c", script],
            capture_output=True, text=True, env=env, timeout=120, check=False,
            cwd=str(REPO_ROOT),
        )
    results = {}
    for line in result.stdout.splitlines():
        parts = line.split("|", 2)
        if len(parts) == 3 and parts[0] in ("PASS", "FAIL", "WARN", "SKIP"):
            results[parts[1]] = (parts[0], parts[2])
    return results


class CaptureSofLoadTests(unittest.TestCase):
    """capture/sof-load: the SOF firmware load is judged from a kernel log that was read."""

    # The SOF driver is bound (lsmod lists it); the session's audio tools stand
    # in so the module never reaches a real audio server.
    FAKES = {
        "lsmod": "echo 'Module Size Used by'; echo 'snd_sof 1 0'",
        "arecord": "exit 1",
        "wpctl": "exit 1",
    }

    def result(self, dmesg_body: str) -> tuple[str, str]:
        got = run_check("capture", "run_capture_checks", dict(self.FAKES, dmesg=dmesg_body))
        self.assertIn("capture/sof-load", got, got)
        return got["capture/sof-load"]

    def test_a_refused_kernel_log_is_a_skip_not_a_pass(self):
        status, message = self.result(
            "echo 'dmesg: read kernel buffer failed: Operation not permitted' >&2; exit 1")
        self.assertEqual(status, "SKIP", message)
        self.assertIn("kernel log could not be read", message)

    def test_a_read_log_with_a_firmware_error_fails(self):
        status, message = self.result("echo 'sof-audio-pci: error: sof firmware load failed'")
        self.assertEqual(status, "FAIL", message)

    def test_a_read_log_without_one_passes(self):
        status, message = self.result("echo 'a quiet boot'")
        self.assertEqual(status, "PASS", message)


class ServicesFailedTests(unittest.TestCase):
    """svc/failed: "no failed units" is said only after the service manager was read."""

    def result(self, failed_body: str) -> tuple[str, str]:
        fakes = {"systemctl": 'case " $* " in *" --failed "*) ' + failed_body + ' ;; *) exit 0 ;; esac'}
        got = run_check("services", "check_services_no_failed", fakes)
        self.assertIn("svc/failed", got, got)
        return got["svc/failed"]

    def test_an_unreadable_manager_is_a_skip_not_a_pass(self):
        status, message = self.result(
            "echo 'Failed to connect to bus: No such file or directory' >&2; exit 1")
        self.assertEqual(status, "SKIP", message)
        self.assertIn("service manager could not be read", message)

    def test_a_read_manager_with_a_failed_unit_fails(self):
        status, message = self.result(
            "echo '* demo.service loaded failed failed Demo'; exit 0")
        self.assertEqual(status, "FAIL", message)
        self.assertIn("demo.service", message)

    def test_a_read_manager_with_none_passes(self):
        status, message = self.result("exit 0")
        self.assertEqual(status, "PASS", message)


class HardwareUnclaimedPciTests(unittest.TestCase):
    """hw/unclaimed-pci: "no unexpected unclaimed PCI functions" is said only of a list that was read."""

    def result(self, root: Path) -> tuple[str, str]:
        got = run_check("hardware", "check_hardware_unclaimed_pci", {}, {"SMOKE_HW_ROOT": str(root)})
        self.assertIn("hw/unclaimed-pci", got, got)
        return got["hw/unclaimed-pci"]

    def device(self, devices: Path, addr: str, cls: str, bound: bool) -> None:
        dev = devices / addr
        dev.mkdir()
        (dev / "class").write_text(cls + "\n")
        if bound:
            (dev / "driver").mkdir()

    def test_an_unlistable_device_directory_is_a_skip_not_a_pass(self):
        if os.geteuid() == 0:
            self.skipTest("root reads a mode-000 directory, so it cannot stand for an unlistable one")
        with tempfile.TemporaryDirectory() as tmp:
            devices = Path(tmp) / "sys" / "bus" / "pci" / "devices"
            devices.mkdir(parents=True)
            self.device(devices, "0000:00:1f.6", "0x020000", bound=False)
            devices.chmod(0o000)
            try:
                status, message = self.result(Path(tmp))
            finally:
                devices.chmod(0o755)
        self.assertEqual(status, "SKIP", message)
        self.assertIn("PCI device list could not be read", message)

    def test_a_read_list_with_an_unclaimed_function_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            devices = Path(tmp) / "sys" / "bus" / "pci" / "devices"
            devices.mkdir(parents=True)
            self.device(devices, "0000:00:1f.6", "0x020000", bound=False)
            status, message = self.result(Path(tmp))
        self.assertEqual(status, "WARN", message)
        self.assertIn("0000:00:1f.6", message)

    def test_a_read_list_with_every_function_claimed_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            devices = Path(tmp) / "sys" / "bus" / "pci" / "devices"
            devices.mkdir(parents=True)
            self.device(devices, "0000:00:1f.6", "0x020000", bound=True)
            status, message = self.result(Path(tmp))
        self.assertEqual(status, "PASS", message)


class IntegrityBadsigTests(unittest.TestCase):
    """integrity/badsig: the attacker's signature is refused by a verifier shown to accept a good one."""

    def result(self, fakes: dict[str, str]) -> tuple[str, str]:
        got = run_check("signing", "check_integrity_badsig_rejected", fakes)
        self.assertIn("integrity/badsig", got, got)
        return got["integrity/badsig"]

    def test_a_verifier_that_cannot_run_is_a_skip_not_a_pass(self):
        status, message = self.result({"gpgv": "echo 'gpgv: cannot run here' >&2; exit 2"})
        self.assertEqual(status, "SKIP", message)

    def test_a_verifier_that_accepts_everything_fails(self):
        # A broken gate: the real gpgv, handed the release key's good signature
        # whatever signature it is asked about (the check calls it as
        # gpgv --keyring K --status-fd=1 SIG DATA).
        everything = 'exec /usr/bin/gpgv "$1" "$2" "$3" "$(dirname "$4")/good.sig" "$5"'
        status, message = self.result({"gpgv": everything})
        self.assertEqual(status, "FAIL", message)

    def test_the_real_verifier_refuses_the_attacker(self):
        status, message = self.result({})
        self.assertEqual(status, "PASS", message)


class IntegrityAbsentFailclosedTests(unittest.TestCase):
    """integrity/absent-failclosed: the staging gate's refusal of an absent triplet is a PASS only after
    its verifier accepted a good signature and the gate refused one by a key that is not the release key."""

    def result(self, fakes: dict[str, str]) -> tuple[str, str]:
        got = run_check("signing", "check_integrity_absent_failclosed", fakes)
        self.assertIn("integrity/absent-failclosed", got, got)
        return got["integrity/absent-failclosed"]

    def test_a_gate_that_cannot_run_is_a_skip_not_a_pass(self):
        status, message = self.result(
            {"bash": "echo 'bash: scripts/check-install-integrity-staging.sh: Permission denied' >&2; exit 126"})
        self.assertEqual(status, "SKIP", message)

    def test_a_verifier_that_cannot_run_is_a_skip_not_a_pass(self):
        # The gate's verifier runs in python3; without it the gate refuses every
        # triplet, so its refusal of an absent one proves nothing.
        status, message = self.result({"python3": "echo 'python3: not found' >&2; exit 127"})
        self.assertEqual(status, "SKIP", message)

    def test_a_verifier_that_prints_accepted_and_fails_is_a_skip_not_a_pass(self):
        # The check's own python3 call prints accepted and then exits 127;
        # every other python3 call, the gate's verifier step included, is the
        # real one. Its words without its success prove nothing.
        failing = 'if [ "$1" = "-I" ]; then echo accepted; exit 127; fi\nexec /usr/bin/python3 "$@"'
        status, message = self.result({"python3": failing})
        self.assertEqual(status, "SKIP", message)

    def test_a_gate_whose_verifier_accepts_any_key_fails(self):
        # A broken gate: its verifier step (python3 reading the program on
        # stdin) reports success whatever signed the triplet; every other
        # python3 call is the real one.
        accepts_any = 'if [ "$1" = "-" ]; then cat >/dev/null; exit 0; fi\nexec /usr/bin/python3 "$@"'
        status, message = self.result({"python3": accepts_any})
        self.assertEqual(status, "FAIL", message)

    def test_the_real_gate_refuses_the_absent_triplet(self):
        status, message = self.result({})
        self.assertEqual(status, "PASS", message)


if __name__ == "__main__":
    unittest.main()
