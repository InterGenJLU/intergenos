# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""check-manifest-signature.sh passes a manifest only when it carries one good signature by the release subkey.

The release key has more than one signing subkey, and a good signature by any of them verifies under the key the
check embeds. The check reads each signature's signer from gpg's status lines and passes only one signature made by
the release subkey S1, named by its full fingerprint: the one pinned in the script, or INTERGENOS_GPG_KEY_ID where it
is set. Throwaway keys stand in: a master M that can sign, its signing subkey S (made first) and a newer signing
subkey N. No release key is used. The signers are read only from a verification that succeeded: a run that failed,
whatever status lines it wrote, passes nothing.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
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
# A gpg ahead of the real one on PATH: a verification that writes status lines runs the real gpg, which completes it;
# this writes the status lines only through the first VALIDSIG, records the run, and exits 127. Every other call is
# the real gpg's own.
_CUT_SHORT_GPG = """#!{python} -I
import json, os, subprocess, sys
REAL = {real!r}
args = sys.argv[1:]
if "--verify" in args and any(a == "--status-fd" or a.startswith("--status-fd=") for a in args):
    done = subprocess.run([REAL, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    lines = done.stdout.splitlines(keepends=True)
    cut = next((i + 1 for i, line in enumerate(lines) if line.startswith(b"[GNUPG:] VALIDSIG ")), len(lines))
    emitted = b"".join(lines[:cut])
    with open(os.environ["CUT_SHORT_AUDIT"], "a", encoding="utf-8") as audit:
        audit.write(json.dumps({{"real_exit": done.returncode, "real_status": done.stdout.decode(),
                                "emitted_status": emitted.decode()}}) + "\\n")
    sys.stdout.buffer.write(emitted)
    sys.stdout.buffer.flush()
    raise SystemExit(127)
os.execv(REAL, [REAL, *args])
"""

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


def _sign(*signers: str) -> tuple[Path, Path, Path]:
    """A manifest, one signature file holding a signature by each of <signers> (with the exact-key mark), the key."""
    work = Path(tempfile.mkdtemp(dir=_TMP.name))
    manifest, sig, key = work / "m.txt", work / "m.txt.sig", work / "key.asc"
    manifest.write_text(_MANIFEST)
    users = [arg for signer in signers for arg in ("--local-user", signer + "!")]
    _gpg("--yes", "--detach-sign", "--armor", *users, "--output", str(sig), str(manifest))
    key.write_text(_gpg("--armor", "--export", M).stdout)
    return manifest, sig, key


def _run(manifest: Path, sig: Path, key: Path, expected: str | None = None,
         extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if not k.startswith("INTERGENOS_")}
    if expected is not None:
        env["INTERGENOS_GPG_KEY_ID"] = expected
    env.update(extra_env or {})
    return subprocess.run(["/usr/bin/bash", str(CHECK), str(manifest), str(sig), str(key)], capture_output=True,
                          text=True, env=env, timeout=120, check=False)


def _check(*signers: str, expected: str | None = None) -> subprocess.CompletedProcess:
    """Run the check over a manifest signed by <signers> (each with the exact-key mark, all in one signature file)."""
    return _run(*_sign(*signers), expected=expected)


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

    def test_a_signer_read_from_a_verification_that_failed_is_refused(self):
        # Good signatures by S and by N; the verification that writes status lines completes in the real gpg, but
        # the check is handed its status lines only through the first signature, and an exit of 127.
        manifest, sig, key = _sign(S, N)
        real = _gpg("--status-fd", "1", "--verify", str(sig), str(manifest), check=False)
        validsig = [row.split()[2] for row in real.stdout.splitlines() if row.startswith("[GNUPG:] VALIDSIG ")]
        self.assertEqual((real.returncode, len(validsig)), (0, 2), real.stdout + real.stderr)
        first = validsig[0]
        bindir = Path(tempfile.mkdtemp(dir=_TMP.name))
        wrapper, audit = bindir / "gpg", bindir / "audit.jsonl"
        wrapper.write_text(_CUT_SHORT_GPG.format(python=sys.executable, real=shutil.which("gpg")))
        wrapper.chmod(0o755)
        done = _run(manifest, sig, key, expected=first,
                    extra_env={"PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}", "CUT_SHORT_AUDIT": str(audit)})
        # The case is the one it names before its result is read: one verification wrote status lines, the real gpg
        # completed it with both signatures, and the check was handed only the first signature's lines.
        runs = [json.loads(row) for row in audit.read_text().splitlines()]
        self.assertEqual(len(runs), 1, runs)
        self.assertEqual(runs[0]["real_exit"], 0, runs[0])
        self.assertEqual(runs[0]["real_status"].count("[GNUPG:] VALIDSIG "), 2, runs[0])
        self.assertEqual(runs[0]["emitted_status"].count("[GNUPG:] NEWSIG"), 1, runs[0])
        self.assertEqual(runs[0]["emitted_status"].count("[GNUPG:] VALIDSIG "), 1, runs[0])
        self.assertIn(f"[GNUPG:] VALIDSIG {first} ", runs[0]["emitted_status"])
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("signature verification failed (gpg exit 127)", done.stdout)

    def test_the_cosignature_count_is_not_read_from_a_verification_that_failed(self):
        # One signature file holding the master M's and S's signatures over the manifest and S's over other bytes: gpg
        # verifies the first two, refuses the third and exits nonzero. With the master cosignature required, none is
        # counted, though the two good ones are the master's own and another key's.
        work = Path(tempfile.mkdtemp(dir=_TMP.name))
        manifest, other, sig, key = work / "m.txt", work / "other.txt", work / "m.txt.sig", work / "key.asc"
        manifest.write_text(_MANIFEST)
        other.write_text(_MANIFEST.replace("# Build: test", "# Build: other"))
        parts = []
        for signer, data in ((M, manifest), (S, manifest), (S, other)):
            part = work / f"part-{len(parts)}.sig"
            _gpg("--yes", "--detach-sign", "--local-user", signer + "!", "--output", str(part), str(data))
            parts.append(part.read_bytes())
        sig.write_bytes(b"".join(parts))
        key.write_text(_gpg("--armor", "--export", M).stdout)
        real = _gpg("--status-fd", "1", "--verify", str(sig), str(manifest), check=False)
        words = [row.split()[1] for row in real.stdout.splitlines() if row.startswith("[GNUPG:] ")]
        self.assertNotEqual(real.returncode, 0, real.stdout + real.stderr)
        self.assertEqual((words.count("NEWSIG"), words.count("GOODSIG"), words.count("BADSIG")), (3, 2, 1),
                         real.stdout)
        done = _run(manifest, sig, key, expected=S, extra_env={"INTERGENOS_GPG_MASTER_KEY_ID": M})
        check3 = done.stdout.split("[3/3]", 1)[1].split("=== summary ===", 1)[0]
        self.assertNotIn("PASS", check3, done.stdout)
        self.assertIn("no signature was counted", check3, done.stdout)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
