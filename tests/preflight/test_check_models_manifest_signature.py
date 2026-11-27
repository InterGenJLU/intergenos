# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The models list's signature gate, scripts/check-models-manifest-signature.py.

The gate passes only when gpgv verifies the list's detached signature with the
tree's keyring and the pinned primary key, and the list itself names that key.
The status lines below are gpgv's own, from a run over the shipped list and its
signature (GOOD) and over the same list with one entry removed (BAD); the user
id is shortened. gpgv is replaced by a stand-in that prints them, so these
cases need no keyring. The real gpgv over the real pair is the gate's own proof
and runs outside this suite.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check-models-manifest-signature.py"
PIN = "5597A3E0587B253006D0DD7B8C50826182083050"

GOOD = (
    "[GNUPG:] NEWSIG\n"
    "[GNUPG:] KEY_CONSIDERED 5597A3E0587B253006D0DD7B8C50826182083050 0\n"
    "[GNUPG:] SIG_ID 69Z60MXPRKBlb9pTHhPqui7Hdeg 2026-08-14 1786742036\n"
    "[GNUPG:] GOODSIG 7276E14DD8886BFE InterGenOS Project Signing Key (primary)\n"
    "[GNUPG:] VALIDSIG D7AA641D81ACD690C5AD865E7276E14DD8886BFE 2026-08-14 "
    "1786742036 0 4 0 1 8 00 5597A3E0587B253006D0DD7B8C50826182083050\n"
)
BAD = (
    "[GNUPG:] NEWSIG\n"
    "[GNUPG:] KEY_CONSIDERED 5597A3E0587B253006D0DD7B8C50826182083050 0\n"
    "[GNUPG:] BADSIG 7276E14DD8886BFE InterGenOS Project Signing Key (primary)\n"
)


def _load():
    spec = importlib.util.spec_from_file_location("check_models_manifest_signature", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class JudgeTests(unittest.TestCase):
    gate = _load()

    def test_the_shipped_signature_holds(self):
        self.assertEqual(self.gate.judge(0, GOOD, PIN), [])

    def test_a_stale_signature_is_refused(self):
        reasons = self.gate.judge(1, BAD, PIN)
        self.assertIn("gpgv exited 1", reasons)
        self.assertIn("gpgv reported BADSIG", reasons)
        self.assertIn("gpgv reported no GOODSIG", reasons)
        self.assertIn("gpgv reported no VALIDSIG", reasons)

    def test_a_good_signature_by_another_primary_key_is_refused(self):
        other = GOOD.replace("00 " + PIN, "00 " + "0" * 40)
        reasons = self.gate.judge(0, other, PIN)
        self.assertTrue(any("not the pinned" in r for r in reasons), reasons)

    def test_a_list_that_names_another_key_is_refused(self):
        reasons = self.gate.judge(0, GOOD, "0" * 40)
        self.assertTrue(any("the list names" in r for r in reasons), reasons)

    def test_an_empty_status_is_refused(self):
        self.assertIn("gpgv reported no GOODSIG", self.gate.judge(0, "", PIN))

    def test_the_pin_is_the_projects_key_and_the_list_names_it(self):
        from intergen.destructive_policy import OPERATOR_FINGERPRINT
        self.assertEqual(self.gate.PINNED_FINGERPRINT, OPERATOR_FINGERPRINT)
        listed = json.loads((ROOT / "intergen" / "data" / "models-manifest.json")
                            .read_text())["signing"]["fingerprint"]
        self.assertEqual(listed, self.gate.PINNED_FINGERPRINT)


class GateRunTests(unittest.TestCase):
    """The script end to end over a scratch tree, with gpgv stood in."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.scratch = Path(self._tmp.name)

    def _tree(self, *, without: str = "") -> Path:
        root = self.scratch / "tree"
        (root / "intergen" / "data").mkdir(parents=True)
        (root / "packages" / "core" / "intergenos-keyring").mkdir(parents=True)
        if without != "list":
            (root / "intergen" / "data" / "models-manifest.json").write_text(
                json.dumps({"entries": [], "signing": {"fingerprint": PIN}}))
        if without != "signature":
            (root / "intergen" / "data" / "models-manifest.json.asc").write_text("sig\n")
        if without != "keyring":
            (root / "packages" / "core" / "intergenos-keyring" / "trusted.gpg").write_bytes(b"k")
        return root

    def _gpgv(self, status: str, rc: int) -> Path:
        stand_in = self.scratch / f"gpgv-{rc}"
        stand_in.write_text("#!/bin/sh\ncat > \"$0.stdin\"\nprintf '%s' \"$STATUS\"\n"
                            f"exit {rc}\n")
        stand_in.chmod(0o755)
        self._status = status
        return stand_in

    def _run(self, root: Path, gpgv: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-I", str(SCRIPT), "--root", str(root), "--gpgv", gpgv],
            capture_output=True, text=True, timeout=60,
            env={"PATH": "/usr/bin:/bin", "STATUS": getattr(self, "_status", "")},
        )

    def test_a_holding_signature_passes_over_the_bytes_read(self):
        root = self._tree()
        stand_in = self._gpgv(GOOD, 0)
        done = self._run(root, str(stand_in))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("models list signature: OK", done.stdout)
        self.assertEqual(Path(str(stand_in) + ".stdin").read_bytes(),
                         (root / "intergen" / "data" / "models-manifest.json").read_bytes())

    def test_a_stale_signature_fails_and_says_how_to_sign_again(self):
        done = self._run(self._tree(), str(self._gpgv(BAD, 1)))
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("models list signature: FAIL", done.stdout)
        self.assertIn("To pass, sign the list again: bash scripts/sign-with-gpg.sh "
                      "--file intergen/data/models-manifest.json --sha256 ", done.stdout)

    def test_each_missing_file_means_the_check_could_not_run(self):
        for missing in ("list", "signature", "keyring"):
            with self.subTest(missing=missing):
                sub = self.scratch / missing
                sub.mkdir()
                self.scratch, keep = sub, self.scratch
                try:
                    done = self._run(self._tree(without=missing), str(self._gpgv(GOOD, 0)))
                finally:
                    self.scratch = keep
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                self.assertIn("COULD NOT RUN", done.stdout)
                self.assertIn(f"the {missing}", done.stdout)

    def test_no_gpgv_means_the_check_could_not_run(self):
        done = self._run(self._tree(), str(self.scratch / "no-such-gpgv"))
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertIn("COULD NOT RUN", done.stdout)
        self.assertIn("gpgv", done.stdout)


class WiringTests(unittest.TestCase):
    """The gate runs where the list is installed and before a push lands."""

    def test_the_recipe_checks_the_list_before_installing_it(self):
        text = (ROOT / "packages" / "ai" / "intergen" / "build.sh").read_text()
        check = text.index("python3 /mnt/intergenos/scripts/check-models-manifest-signature.py")
        install = text.index("install -Dm644 /mnt/intergenos/intergen/data/models-manifest.json ")
        self.assertLess(check, install)
        self.assertIn("exit 1", text[check:install])

    def test_the_release_checker_runs_the_gate_on_the_pushed_commit(self):
        text = (ROOT / ".githooks" / "pre-push").read_text()
        run = text.index('"$RELCHECK_WT/scripts/check-models-manifest-signature.py"')
        cleanup = text.index("\n    cleanup_relcheck_worktree\n    trap - EXIT HUP INT TERM")
        self.assertLess(run, cleanup, "the gate must run while the pushed commit's worktree exists")
        self.assertIn('--root "$RELCHECK_WT"', text[run:cleanup])
        self.assertIn("MODELS_SIG_RC=2", text[run:cleanup])
        self.assertIn('if [ "$MODELS_SIG_RC" -ne 0 ]; then', text[cleanup:])
        self.assertIn("(gate 9f)", text[cleanup:])


if __name__ == "__main__":
    unittest.main()
