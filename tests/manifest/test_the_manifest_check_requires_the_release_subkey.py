# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""check-manifest-signature.sh passes a manifest only when it carries one good signature by the release subkey.

The release key has more than one signing subkey, and a good signature by any of them verifies under the key the
check embeds. The check reads each signature's signer from gpg's status lines and passes only one signature made by
the release subkey S1, named by its full fingerprint: the one pinned in the script, or INTERGENOS_GPG_KEY_ID where it
is set. Throwaway keys stand in: a master M that can sign, its signing subkey S (made first) and a newer signing
subkey N. No release key is used.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CHECK = REPO_ROOT / "scripts" / "check-manifest-signature.sh"
PINNED_S1 = "D7AA641D81ACD690C5AD865E7276E14DD8886BFE"

_KEY_PARAMS = """%no-protection
Key-Type: eddsa
Key-Curve: ed25519
Key-Usage: sign,cert
Subkey-Type: eddsa
Subkey-Curve: ed25519
Subkey-Usage: sign
Name-Real: Throwaway Release Key
Name-Email: release@throwaway.invalid
Expire-Date: 0
%commit
"""
_MANIFEST = ("# InterGenOS archive integrity manifest\n# Build: test\n# Built: 2026-12-01\n# Built-on: test\n"
             "# Manifest-version: 1\nSHA256 (core/x.igos.tar.gz) = " + "0" * 64 + "\n# End of manifest.\n")

HOME = None
_TMP = None
M = S = N = None


def _gpg(*args, check=True):
    return subprocess.run(["gpg", "--homedir", str(HOME), "--batch", *args], capture_output=True, text=True,
                          check=check)


def _keys():
    master, subs, last = None, [], None
    for row in _gpg("--with-colons", "--list-keys").stdout.splitlines():
        fields = row.split(":")
        if fields[0] in ("pub", "sub"):
            last = fields
        elif fields[0] == "fpr" and last is not None:
            if last[0] == "pub":
                master = fields[9]
            else:
                subs.append((int(last[5]), fields[9]))
            last = None
    return master, [fpr for _, fpr in sorted(subs)]


def setUpModule():
    global HOME, _TMP, M, S, N
    if not shutil.which("gpg"):
        raise unittest.SkipTest("gpg is needed to make and read throwaway signatures")
    _TMP = tempfile.TemporaryDirectory(prefix="manifest-check-")
    HOME = Path(_TMP.name) / "gnupg"
    HOME.mkdir(mode=0o700)
    params = Path(_TMP.name) / "key.params"
    params.write_text(_KEY_PARAMS)
    _gpg("--faked-system-time", "20250101T000000", "--ignore-time-conflict", "--gen-key", str(params))
    master, _ = _keys()
    _gpg("--pinentry-mode", "loopback", "--passphrase", "", "--quick-add-key", master, "ed25519", "sign", "0")
    M, subs = _keys()
    S, N = subs[0], subs[-1]


def tearDownModule():
    if HOME is not None:
        for verb in (("--kill", "all"), ("--remove-socketdir",)):
            subprocess.run(["gpgconf", "--homedir", str(HOME), *verb], capture_output=True, timeout=60)
    if _TMP is not None:
        _TMP.cleanup()


def _check(*signers: str, expected: str | None = None) -> subprocess.CompletedProcess:
    """Run the check over a manifest signed by <signers> (each with the exact-key mark, all in one signature file)."""
    work = Path(tempfile.mkdtemp(dir=_TMP.name))
    manifest, sig, key = work / "m.txt", work / "m.txt.sig", work / "key.asc"
    manifest.write_text(_MANIFEST)
    users = [arg for signer in signers for arg in ("--local-user", signer + "!")]
    _gpg("--yes", "--detach-sign", "--armor", *users, "--output", str(sig), str(manifest))
    key.write_text(_gpg("--armor", "--export", M).stdout)
    env = {k: v for k, v in os.environ.items() if not k.startswith("INTERGENOS_")}
    if expected is not None:
        env["INTERGENOS_GPG_KEY_ID"] = expected
    return subprocess.run(["/usr/bin/bash", str(CHECK), str(manifest), str(sig), str(key)], capture_output=True,
                          text=True, env=env, timeout=120, check=False)


class TheManifestCheckRequiresTheReleaseSubkey(unittest.TestCase):

    def test_one_signature_by_the_named_release_subkey_passes_and_its_signer_is_named(self):
        done = _check(S, expected=S)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(f"signed by the release subkey {S}", done.stdout)

    def test_a_signature_by_another_signing_subkey_of_the_same_key_is_refused(self):
        done = _check(N, expected=S)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn(N, done.stdout)

    def test_a_signature_by_the_primary_key_is_refused(self):
        done = _check(M, expected=S)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn(M, done.stdout)

    def test_a_second_signature_beside_the_release_subkeys_is_refused(self):
        done = _check(S, N, expected=S)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("2 signatures", done.stdout)

    def test_the_mark_and_spaces_in_the_variable_are_accepted(self):
        spaced = " ".join(S[i:i + 4] for i in range(0, 40, 4)) + "!"
        done = _check(S, expected=spaced)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_a_variable_that_is_not_a_full_fingerprint_is_refused(self):
        done = _check(S, expected=S[-16:])
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("full fingerprint", done.stdout)

    def test_without_the_variable_the_pinned_release_subkey_is_required(self):
        done = _check(S)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn(PINNED_S1, done.stdout)


if __name__ == "__main__":
    unittest.main()
