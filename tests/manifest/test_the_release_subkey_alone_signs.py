# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""sign-release.sh, run whole: it delivers every file it signed and returns its own exit codes; it signs
with the release subkey alone and says which key signed.

The script runs whole against throwaway keys in a scratch GnuPG home: a master
key M that can sign, its signing subkey S (the release subkey the script is
handed, made first) and a newer signing subkey N of the same key. gpg signs
with the newest usable signing subkey unless a key is named with the
exact-key mark, and a master named beside an unmarked subkey makes no
signature of its own. Each signature the script delivers is read back with
gpg's status lines. Stand-ins
answer only what a signing workstation's token would (the card check; no
PKCS#11 tool reads anything), and no UKI or GRUB binary is staged, so no
Secure Boot key is asked for (an empty placeholder stands in for the vendor
certificate, which the script asks to find before it looks for any binary).
Each run has its own temporary directory, so the script's own scratch can be
seen to go. No release key and no card is used.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SIGN_RELEASE = REPO_ROOT / "scripts" / "sign-release.sh"
SIGNED = ("InterGenOS.db", "intergenos-archive-manifest.txt", "intergenos-archive-manifest-iso.txt")
DELIVERED = sorted([*SIGNED, *(name + ".sig" for name in SIGNED), "intergenos-release-key.asc"])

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
             "# Manifest-version: 1\n{scope}SHA256 (core/x.igos.tar.gz) = {zeros}\n# End of manifest.\n")

HOME = None
_TMP = None
M = S = N = None


def _gpg(*args, check=True):
    return subprocess.run(["gpg", "--homedir", str(HOME), "--batch", *args], capture_output=True, text=True,
                          check=check)


def _master_and_subkeys():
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
    _TMP = tempfile.TemporaryDirectory(prefix="sign-release-")
    HOME = Path(_TMP.name) / "gnupg"
    HOME.mkdir(mode=0o700)
    params = Path(_TMP.name) / "key.params"
    params.write_text(_KEY_PARAMS)
    _gpg("--faked-system-time", "20250101T000000", "--ignore-time-conflict", "--gen-key", str(params))
    master, subs = _master_and_subkeys()
    _gpg("--pinentry-mode", "loopback", "--passphrase", "", "--quick-add-key", master, "ed25519", "sign", "0")
    M, subs = _master_and_subkeys()
    S, N = subs[0], subs[-1]


def tearDownModule():
    if HOME is not None:
        for verb in (("--kill", "all"), ("--remove-socketdir",)):
            subprocess.run(["gpgconf", "--homedir", str(HOME), *verb], capture_output=True, timeout=60)
    if _TMP is not None:
        _TMP.cleanup()


def _run(*extra: str, env_extra: dict[str, str] | None = None,
         swap_to: str | None = None) -> tuple[subprocess.CompletedProcess, Path, Path]:
    """Run sign-release.sh whole over the three files: (the run, its output directory, its work directory).

    <swap_to> makes the gpg stand-in sign as that key. The run's TMPDIR is <work>/tmp, empty at the start.
    """
    work = Path(tempfile.mkdtemp(dir=_TMP.name))
    artifacts, output, fakebin = work / "artifacts", work / "output", work / "bin"
    for d in (artifacts, fakebin, work / "tmp"):
        d.mkdir()
    (artifacts / "InterGenOS.db").write_bytes(b"a package index a release key signs\n")
    zeros = "0" * 64
    (artifacts / "intergenos-archive-manifest.txt").write_text(_MANIFEST.format(scope="", zeros=zeros))
    (artifacts / "intergenos-archive-manifest-iso.txt").write_text(
        _MANIFEST.format(scope="# Manifest-scope: iso\n", zeros=zeros))
    module = work / "opensc-pkcs11.so"
    module.write_bytes(b"")
    cert = work / "vendor-cert.pem"
    cert.write_bytes(b"")
    swap = ""
    if swap_to:
        swap = ('args=(); next=0\nfor a in "$@"; do\n  if [ "$next" = 1 ]; then args+=("' + swap_to + '!"); next=0;'
                ' continue; fi\n  [ "$a" = --local-user ] && next=1\n  args+=("$a")\ndone\nset -- "${args[@]}"\n')
    (fakebin / "gpg").write_text('#!/bin/bash\n[ "$1" = --card-status ] && exit 0\n' + swap
                                 + 'exec /usr/bin/gpg "$@"\n')
    for tool in ("pkcs11-tool", "p11tool"):
        (fakebin / tool).write_text("#!/bin/sh\nexit 1\n")
    for f in fakebin.iterdir():
        f.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith("INTERGENOS_")}
    env.update(GNUPGHOME=str(HOME), TMPDIR=str(work / "tmp"),
               PATH=f"{fakebin}:{os.environ.get('PATH', '/usr/bin:/bin')}")
    env.update(env_extra or {})
    done = subprocess.run(
        ["/usr/bin/bash", str(SIGN_RELEASE), "--artifacts", str(artifacts), "--output", str(output),
         "--gpg-key-id", S, "--pkcs11-uri", "pkcs11:id=%02;type=private", "--pkcs11-module", str(module),
         "--vendor-cert", str(cert), *extra],
        capture_output=True, text=True, env=env, timeout=300, check=False, cwd=str(REPO_ROOT))
    return done, output, work


def _names(directory: Path) -> list[str]:
    return sorted(p.name for p in directory.iterdir()) if directory.exists() else []


def _signers(sig: Path, data: Path) -> tuple[int, list[str]]:
    """(the number of signatures in <sig>, the signing fingerprint of each good one), from gpg's status lines."""
    done = _gpg("--status-fd", "1", "--verify", str(sig), str(data), check=False)
    words = [line.split() for line in done.stdout.splitlines() if line.startswith("[GNUPG:] ")]
    return sum(1 for w in words if w[1] == "NEWSIG"), [w[2] for w in words if w[1] == "VALIDSIG"]


def _said(done: subprocess.CompletedProcess, output: Path) -> str:
    """The run's own words, then each signature it delivered as gpg reads it: how many, and by which key."""
    who = {M: "M (the master key)", S: "S (the release subkey)", N: "N (the newer subkey)"}
    lines = [done.stdout, done.stderr]
    for sig in sorted(output.glob("*.sig")):
        count, signers = _signers(sig, sig.with_suffix(""))
        by = ", ".join(who.get(fpr, fpr) for fpr in signers) or "no key gpg could check"
        lines.append(f"[delivered] {sig.name}: {count} signature(s), by {by}")
    return "\n".join(lines)


class TheWholeRunDelivers(unittest.TestCase):

    def test_a_whole_run_delivers_every_signed_file_and_leaves_no_scratch(self):
        done, output, work = _run()
        said = done.stdout + done.stderr
        self.assertEqual(done.returncode, 0, said)
        self.assertEqual(_names(output), DELIVERED, said)
        self.assertEqual([n for n in _names(work / "tmp") if n.startswith("sign-release.")], [], said)

    def test_a_documented_failure_returns_its_own_code_and_delivers_nothing(self):
        done, output, work = _run("--strict")
        said = done.stdout + done.stderr
        self.assertEqual(done.returncode, 4, said)
        self.assertEqual(done.stderr.strip().splitlines()[-1],
                         "error: strict: no UKI files (*.uki.efi / igos-live.efi / *-live.efi / igos-install-*.efi)"
                         f" in {work / 'artifacts'}", said)
        self.assertEqual(_names(output), [], said)
        self.assertEqual([n for n in _names(work / "tmp") if n.startswith("sign-release.")], [], said)


class TheReleaseSubkeyAloneSigns(unittest.TestCase):

    def test_each_file_is_signed_by_the_named_subkey_alone_and_said_so(self):
        done, output, _ = _run()
        said = _said(done, output)
        self.assertEqual(done.returncode, 0, said)
        for name in SIGNED:
            self.assertEqual((name, _signers(output / (name + ".sig"), output / name)), (name, (1, [S])), said)
        self.assertEqual(done.stdout.count(f"signed by: [S1] {S} (read from the signature)"), 3, said)

    def test_a_master_key_named_by_the_variable_is_refused_and_nothing_is_signed(self):
        done, output, _ = _run(env_extra={"INTERGENOS_GPG_MASTER_KEY_ID": M})
        said = _said(done, output)
        self.assertEqual(done.returncode, 2, said)
        self.assertIn("the release subkey alone signs", done.stderr, said)
        self.assertNotIn("signed by", done.stdout, said)
        self.assertEqual(sorted(output.glob("*.sig")), [], said)

    def test_a_master_key_named_by_the_flag_is_refused_and_nothing_is_signed(self):
        done, output, _ = _run("--gpg-master-key-id", M)
        said = _said(done, output)
        self.assertEqual(done.returncode, 2, said)
        self.assertIn("the release subkey alone signs", done.stderr, said)
        self.assertNotIn("signed by", done.stdout, said)
        self.assertEqual(sorted(output.glob("*.sig")), [], said)

    def test_a_signature_by_another_key_is_refused_and_nothing_is_delivered(self):
        done, output, _ = _run(swap_to=N)
        said = _said(done, output)
        self.assertEqual(done.returncode, 3, said)
        self.assertIn(N, done.stderr, said)
        self.assertNotIn("signed by", done.stdout, said)
        self.assertEqual(sorted(output.glob("*.sig")), [], said)

    def test_the_master_key_named_as_the_release_subkey_is_refused_and_nothing_is_delivered(self):
        done, output, _ = _run("--gpg-key-id", M)
        said = _said(done, output)
        self.assertEqual(done.returncode, 3, said)
        self.assertIn(f"made by the primary key {M}", done.stderr, said)
        self.assertNotIn("signed by", done.stdout, said)
        self.assertEqual(sorted(output.glob("*.sig")), [], said)

    def test_a_key_named_by_less_than_its_full_fingerprint_is_refused(self):
        done, output, _ = _run("--gpg-key-id", S[-16:])
        said = _said(done, output)
        self.assertEqual(done.returncode, 2, said)
        self.assertIn("full fingerprint", done.stderr, said)
        self.assertEqual(sorted(output.glob("*.sig")), [], said)


if __name__ == "__main__":
    unittest.main()
