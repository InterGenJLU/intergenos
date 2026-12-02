#!/usr/bin/env python3
"""A signature by a revoked key is refused; a pinned key's good signature, and
an expired key's, pass as before (pkm.signature_reading and its verifiers).

gpgv exits 0 and prints a VALIDSIG line for a sound signature even when the
keyring marks the key that made it revoked (REVKEYSIG stands where GOODSIG
would), so a verifier that took exit 0 and a pinned VALIDSIG accepted it.
Throwaway keys only, made once in a scratch home: a master M whose signing
subkey S signs; a master R whose signing subkey RS signs and is then revoked,
the revocation exported into the keyring; a master E made in 2020 whose
signing subkey expired a day later and signed inside its life; and an unpinned
key O. Every verifier reads the same keyring: pkm's index check, the
installer's manifest check, the shipped smoke check and the assistant's
manifest load. The release key's own signatures pass the same verifiers: over
the tree's signed files, and over copies of the installed never-list and of
the mirror's signed index where present. These are read only; no release
secret key is used.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pkm.repo
from pkm.repo import RepoManager

REPO = Path(__file__).resolve().parents[2]
READING = REPO / "pkm" / "signature_reading.py"

_BATCH = ("%no-protection\nKey-Type: rsa\nKey-Length: 2048\nKey-Usage: sign,cert\n"
          "Subkey-Type: rsa\nSubkey-Length: 2048\nSubkey-Usage: sign\n{sub_expiry}"
          "Name-Real: Throwaway\nName-Email: {email}\nExpire-Date: 0\n{created}%commit\n")


class _Keys:
    """The throwaway keys, their signatures over one payload, and the keyring."""

    def __init__(self, root):
        self.root = Path(root)
        self.home = self.root / "g"
        self.home.mkdir(mode=0o700)
        self.data = self.root / "data.txt"
        # A JSON object, so the assistant's manifest load can parse what it verified.
        self.data.write_text('{"payload": "a release key signs"}\n')
        self.m, self.s = self._make("m@throwaway.invalid")
        self.r, self.rs = self._make("r@throwaway.invalid")
        self.e, self.es = self._make("e@throwaway.invalid", sub_expiry="Subkey-Expire-Date: 1d\n",
                                     created="Creation-Date: 20200101T000000\n")
        self.o, _ = self._make("o@throwaway.invalid")
        self.sig = {
            "GOOD": self._sign(self.s, "good"),
            "REVOKED": self._sign(self.rs, "revoked"),
            "EXPIRED": self._sign(self.es, "expired", faked="20200101T120000"),
            "OTHER": self._sign(self.o, "other"),
        }
        self.bad_data = self.root / "altered.txt"
        self.bad_data.write_text("a payload a release key did not sign\n")
        commands = self.root / "revoke.cmds"
        commands.write_text("key 1\nrevkey\ny\n1\n\ny\nsave\n")
        self._gpg("--pinentry-mode", "loopback", "--passphrase", "", "--command-file", str(commands),
                  "--edit-key", self.r)
        self.keyring = self.root / "trusted.gpg"
        self.keyring.write_bytes(self._gpg("--export", self.m, self.r, self.e, self.o).stdout)

    def _gpg(self, *args):
        return subprocess.run(["gpg", "--homedir", str(self.home), "--batch", "--yes", *args],
                              capture_output=True, check=True)

    def _make(self, email, sub_expiry="", created=""):
        batch = self.root / f"{email}.batch"
        batch.write_text(_BATCH.format(email=email, sub_expiry=sub_expiry, created=created))
        self._gpg("--quiet", "--ignore-time-conflict", "--gen-key", str(batch))
        rows = self._gpg("--list-secret-keys", "--with-colons", f"<{email}>").stdout.decode().splitlines()
        fprs = [row.split(":")[9] for row in rows if row.startswith("fpr:")]
        return fprs[0], (fprs[1] if len(fprs) > 1 else fprs[0])

    def _sign(self, key, name, faked=None):
        out = self.root / f"{name}.sig"
        timing = ["--faked-system-time", faked, "--ignore-time-conflict"] if faked else []
        self._gpg(*timing, "--detach-sign", "-u", key + "!", "--output", str(out), str(self.data))
        return out

    def status(self, label, data=None):
        done = subprocess.run(["gpgv", "--keyring", str(self.keyring), "--status-fd", "1",
                               str(self.sig[label]), str(data or self.data)],
                              capture_output=True, text=True)
        return done.returncode, done.stdout

    def close(self):
        for verb in (("--kill", "all"), ("--remove-socketdir",)):
            subprocess.run(["gpgconf", "--homedir", str(self.home), *verb], capture_output=True, timeout=60)


KEYS = None
_TMP = None


def setUpModule():
    global KEYS, _TMP
    if not (shutil.which("gpg") and shutil.which("gpgv")):
        raise unittest.SkipTest("gpg and gpgv are needed to make and read throwaway signatures")
    _TMP = tempfile.TemporaryDirectory(prefix="sigread-")
    KEYS = _Keys(_TMP.name)


def tearDownModule():
    if KEYS is not None:
        KEYS.close()
    if _TMP is not None:
        _TMP.cleanup()


class TheKeysAreWhatTheCasesSay(unittest.TestCase):
    """The fixture's own control: gpgv's words for each signature."""

    def test_gpgv_exits_0_for_the_revoked_and_the_expired_key_and_says_why(self):
        for label, word in (("GOOD", "GOODSIG"), ("REVOKED", "REVKEYSIG"), ("EXPIRED", "EXPKEYSIG")):
            code, status = KEYS.status(label)
            self.assertEqual((label, code), (label, 0))
            self.assertIn(f"[GNUPG:] {word} ", status, label)
            self.assertIn("[GNUPG:] VALIDSIG ", status, label)


class TheReading(unittest.TestCase):

    def read(self, label, pins, data=None):
        from pkm.signature_reading import read_signature
        code, status = KEYS.status(label, data)
        return read_signature(status, pins, exit_code=code)

    def test_a_pinned_masters_subkey_signature_passes_naming_the_master(self):
        self.assertEqual(self.read("GOOD", {KEYS.m}), (KEYS.m, None))

    def test_a_pinned_subkey_passes_by_its_own_fingerprint(self):
        self.assertEqual(self.read("GOOD", {KEYS.s}), (KEYS.s, None))

    def test_a_revoked_subkeys_signature_is_refused(self):
        self.assertEqual(self.read("REVOKED", {KEYS.r, KEYS.rs}), (None, f"gpgv reported REVKEYSIG for {KEYS.rs[-16:]}"))

    def test_an_expired_subkeys_signature_passes_as_before(self):
        self.assertEqual(self.read("EXPIRED", {KEYS.e}), (KEYS.e, None))

    def test_an_unpinned_keys_good_signature_is_refused(self):
        self.assertEqual(self.read("OTHER", {KEYS.m}), (None, "no good signature by a pinned key"))

    def test_a_signature_over_other_bytes_is_refused(self):
        fingerprint, why = self.read("GOOD", {KEYS.m}, data=KEYS.bad_data)
        self.assertIsNone(fingerprint)
        self.assertTrue(why.startswith("gpgv exited "), why)

    def test_a_result_line_naming_another_key_is_refused(self):
        from pkm.signature_reading import read_signature
        code, status = KEYS.status("GOOD")
        swapped = status.replace(f"GOODSIG {KEYS.s[-16:]}", f"GOODSIG {KEYS.o[-16:]}")
        self.assertNotEqual(swapped, status)
        self.assertEqual(read_signature(swapped, {KEYS.m}, exit_code=code),
                         (None, "no good signature by a pinned key"))

    def test_no_pin_refuses(self):
        self.assertEqual(self.read("GOOD", set()), (None, "no key is pinned"))

    def test_the_command_line_prints_the_signer_or_names_the_refusal(self):
        for label, pins, want_code, want_out in (("GOOD", [KEYS.m], 0, KEYS.m), ("REVOKED", [KEYS.r], 1, "")):
            code, status = KEYS.status(label)
            done = subprocess.run([sys.executable, "-I", str(READING), "--exit", str(code), *pins],
                                  input=status, capture_output=True, text=True)
            self.assertEqual((label, done.returncode, done.stdout.strip()), (label, want_code, want_out))
            if want_code:
                self.assertIn("refused: gpgv reported REVKEYSIG", done.stderr)


class PkmsIndexCheck(unittest.TestCase):
    """pkm/repo.py RepoManager._verify_signature, pinned by release-keys.json's subkeys."""

    def verify(self, label, pins):
        with patch.object(pkm.repo, "GPG_KEYRING", KEYS.keyring), \
                patch.object(pkm.repo, "PINNED_RELEASE_FINGERPRINTS", frozenset(pins)):
            return RepoManager.__new__(RepoManager)._verify_signature(KEYS.data, KEYS.sig[label])

    def test_a_pinned_subkeys_index_signature_is_accepted(self):
        self.assertEqual(self.verify("GOOD", {KEYS.s}), KEYS.s)

    def test_a_revoked_pinned_subkeys_index_signature_is_refused(self):
        self.assertIsNone(self.verify("REVOKED", {KEYS.rs}))

    def test_an_expired_pinned_subkeys_index_signature_is_accepted_as_before(self):
        self.assertEqual(self.verify("EXPIRED", {KEYS.es}), KEYS.es)

    def test_an_unpinned_keys_index_signature_is_refused(self):
        self.assertIsNone(self.verify("OTHER", {KEYS.s}))


class TheInstallersManifestCheck(unittest.TestCase):
    """installer/backend/integrity.py verify_manifest_signature, pinned by the master's fingerprint, the key file
    armored beside the manifest as the media carry it."""

    def verify(self, label, master):
        import installer.backend.integrity as integrity
        where = KEYS.root / f"installer-{label}"
        where.mkdir(exist_ok=True)
        manifest = where / "manifest.txt"
        manifest.write_bytes(KEYS.data.read_bytes())
        Path(str(manifest) + ".sig").write_bytes(KEYS.sig[label].read_bytes())
        key = where / "release-key.asc"
        key.write_bytes(KEYS._gpg("--armor", "--export", KEYS.m, KEYS.r, KEYS.e, KEYS.o).stdout)
        return integrity.verify_manifest_signature(manifest, key, expected_primary_fpr=master)

    def test_a_pinned_masters_subkey_signature_is_accepted(self):
        self.assertTrue(self.verify("GOOD", KEYS.m))

    def test_a_revoked_subkeys_signature_is_refused(self):
        self.assertFalse(self.verify("REVOKED", KEYS.r))

    def test_an_expired_subkeys_signature_is_accepted_as_before(self):
        self.assertTrue(self.verify("EXPIRED", KEYS.e))

    def test_an_unpinned_keys_signature_is_refused(self):
        self.assertFalse(self.verify("OTHER", KEYS.m))


class TheAssistantsManifestLoad(unittest.TestCase):
    """intergen/destructive_policy.py load_verified_manifest_status (the never-list and the wiki's page manifest),
    pinned by the master's fingerprint, its own gpgv call reading the throwaway keyring."""

    def load(self, label, master):
        from intergen import destructive_policy as policy

        def verify(sig_path, data):
            return policy._default_gpg_verify(sig_path, data, keyring_path=str(KEYS.keyring))

        manifest, outcome = policy.load_verified_manifest_status(
            str(KEYS.data), str(KEYS.sig[label]), fingerprint=master, gpg_verify=verify)
        return outcome.value, manifest

    def test_a_pinned_masters_subkey_signature_loads(self):
        self.assertEqual(self.load("GOOD", KEYS.m), ("loaded", {"payload": "a release key signs"}))

    def test_a_revoked_subkeys_signature_is_untrusted(self):
        self.assertEqual(self.load("REVOKED", KEYS.r), ("untrusted", None))

    def test_an_expired_subkeys_signature_loads_as_before(self):
        self.assertEqual(self.load("EXPIRED", KEYS.e)[0], "loaded")

    def test_an_unpinned_keys_signature_is_untrusted(self):
        self.assertEqual(self.load("OTHER", KEYS.m), ("untrusted", None))

    def test_an_absent_reading_is_untrusted_and_the_log_says_why(self):
        with patch.dict(sys.modules, {"pkm.signature_reading": None}), \
                self.assertLogs("intergen.destructive_policy", level="ERROR") as logs:
            self.assertEqual(self.load("GOOD", KEYS.m), ("untrusted", None))
        self.assertIn("pkm.signature_reading", "\n".join(logs.output))


def _sign_manifest_check(where, master, reading=READING, path=None):
    """sign/manifest over the triplet in <where>, as the runner calls it: (status, message). <path>, when given,
    is the whole PATH the check runs with."""
    smoke = REPO / "installer" / "smoke"
    script = (f'set -uo pipefail; SMOKE_JSON=1; . "{smoke}/lib.sh"; . "{smoke}/checks/signing.sh"; '
              'check_signing_manifest_signature; for r in "${SMOKE_RESULTS[@]}"; do printf "%s\\n" "$r"; done')
    env = dict(os.environ, SMOKE_MANIFEST_DIR=str(where), SMOKE_MASTER_FPR=master,
               SMOKE_SIGNATURE_READING=str(reading))
    if path is not None:
        env["PATH"] = path
    done = subprocess.run(["/usr/bin/bash", "-c", script], capture_output=True, text=True, env=env,
                          timeout=120, check=False)
    for line in done.stdout.splitlines():
        status, _, rest = line.partition("|")
        if rest.startswith("sign/manifest|"):
            return status, rest.split("|", 1)[1]
    return None, f"no sign/manifest result: {done.stdout!r} {done.stderr!r}"


class TheSmokeChecksManifestSignature(unittest.TestCase):
    """installer/smoke/checks/signing.sh check_signing_manifest_signature (sign/manifest, the shipped smoke check),
    pinned by the master's fingerprint, the triplet as an installed system keeps it, gpgv's lines read by the
    tree's pkm/signature_reading.py."""

    def check(self, label, master, reading=READING):
        where = KEYS.root / f"smoke-{label}"
        where.mkdir(exist_ok=True)
        manifest = where / "intergenos-archive-manifest.txt"
        manifest.write_bytes(KEYS.data.read_bytes())
        Path(str(manifest) + ".sig").write_bytes(KEYS.sig[label].read_bytes())
        (where / "intergenos-release-key.asc").write_bytes(
            KEYS._gpg("--armor", "--export", KEYS.m, KEYS.r, KEYS.e, KEYS.o).stdout)
        return _sign_manifest_check(where, master, reading)

    def test_a_pinned_masters_subkey_signature_passes(self):
        status, message = self.check("GOOD", KEYS.m)
        self.assertEqual(status, "PASS", message)

    def test_a_revoked_subkeys_signature_fails_and_says_why(self):
        status, message = self.check("REVOKED", KEYS.r)
        self.assertEqual(status, "FAIL", message)
        self.assertIn("REVKEYSIG", message)

    def test_an_expired_subkeys_signature_passes_as_before(self):
        status, message = self.check("EXPIRED", KEYS.e)
        self.assertEqual(status, "PASS", message)

    def test_an_unpinned_keys_signature_fails(self):
        status, message = self.check("OTHER", KEYS.m)
        self.assertEqual(status, "FAIL", message)

    def test_a_reading_that_cannot_run_is_a_skip(self):
        status, message = self.check("GOOD", KEYS.m, reading=KEYS.root / "no-such-reading.py")
        self.assertEqual(status, "SKIP", message)

    def refused_by_gpgv(self, label):
        """A triplet whose manifest is not the bytes the good signature covers: gpgv reports BADSIG and exits 1."""
        where = KEYS.root / f"smoke-{label}"
        where.mkdir(exist_ok=True)
        manifest = where / "intergenos-archive-manifest.txt"
        manifest.write_bytes(KEYS.bad_data.read_bytes())
        Path(str(manifest) + ".sig").write_bytes(KEYS.sig["GOOD"].read_bytes())
        (where / "intergenos-release-key.asc").write_bytes(
            KEYS._gpg("--armor", "--export", KEYS.m, KEYS.r, KEYS.e, KEYS.o).stdout)
        return where

    def test_a_signature_gpgv_refuses_fails_where_the_reading_cannot_run(self):
        status, message = _sign_manifest_check(self.refused_by_gpgv("BAD-no-reading"), KEYS.m,
                                               reading=KEYS.root / "no-such-reading.py")
        self.assertEqual(status, "FAIL", message)
        self.assertIn("gpgv exited 1", message)

    def test_a_signature_gpgv_refuses_fails_where_python3_is_not_in_path(self):
        tools = KEYS.root / "tools-without-python3"
        tools.mkdir(exist_ok=True)
        for tool in ("gpg", "gpgv", "mktemp", "rm", "id"):
            if not (tools / tool).exists():
                (tools / tool).symlink_to(shutil.which(tool))
        status, message = _sign_manifest_check(self.refused_by_gpgv("BAD-no-python3"), KEYS.m, path=str(tools))
        self.assertEqual(status, "FAIL", message)
        self.assertIn("gpgv exited 1", message)


class TheReleaseKeysRealSignaturesPass(unittest.TestCase):
    """The release key's real signatures pass the reading and every verifier that now reads through it, with the
    tree's keyring (packages/core/intergenos-keyring/trusted.gpg, as /etc/pkm/trusted.gpg ships), its pins
    (pkm/release-keys.json's subkeys; the master's fingerprint) and its armored key (docs/signing-key.asc): the
    tree's signed models and wiki page manifests, and fixture copies of the never-list this machine has installed
    and of the mirror's signed index, where present. (tests/preflight/test_intree_signature_pairs.py checks that
    every signed pair in the tree verifies.)"""

    KEYRING = REPO / "packages" / "core" / "intergenos-keyring" / "trusted.gpg"
    KEY_FILE = REPO / "docs" / "signing-key.asc"
    MASTER = "5597A3E0587B253006D0DD7B8C50826182083050"
    MANIFESTS = (REPO / "intergen" / "data" / "models-manifest.json",
                 REPO / "packages" / "desktop" / "intergenos-wiki" / "pages-manifest.json")
    INSTALLED_NEVER_LIST = Path("/usr/share/intergen/destructive-policy-manifest.json")
    SYNCED_INDEX = Path("/var/cache/pkm/db/intergenos-current.db")

    def every_verifier(self, data, sig, *, json_manifest):
        from pkm.signature_reading import read_signature
        done = subprocess.run(["gpgv", "--keyring", str(self.KEYRING), "--status-fd", "1", str(sig), str(data)],
                              capture_output=True, text=True)
        self.assertEqual(read_signature(done.stdout, {self.MASTER}, exit_code=done.returncode),
                         (self.MASTER, None))
        pins = pkm.repo.PINNED_RELEASE_FINGERPRINTS
        signer, why = read_signature(done.stdout, pins, exit_code=done.returncode)
        self.assertIn(signer, pins, why)
        with patch.object(pkm.repo, "GPG_KEYRING", self.KEYRING):
            self.assertEqual(RepoManager.__new__(RepoManager)._verify_signature(data, sig), signer)
        # The media's layout, for the installer's check and the smoke check.
        import installer.backend.integrity as integrity
        where = Path(_TMP.name) / f"real-{data.name}"
        where.mkdir(exist_ok=True)
        manifest = where / "intergenos-archive-manifest.txt"
        manifest.write_bytes(data.read_bytes())
        Path(str(manifest) + ".sig").write_bytes(sig.read_bytes())
        shutil.copyfile(self.KEY_FILE, where / "intergenos-release-key.asc")
        self.assertTrue(integrity.verify_manifest_signature(manifest, where / "intergenos-release-key.asc"))
        status, message = _sign_manifest_check(where, self.MASTER)
        self.assertEqual(status, "PASS", message)
        if json_manifest:
            from intergen import destructive_policy as policy

            def verify(sig_path, data_bytes):
                return policy._default_gpg_verify(sig_path, data_bytes, keyring_path=str(self.KEYRING))

            _, outcome = policy.load_verified_manifest_status(str(data), str(sig), gpg_verify=verify)
            self.assertEqual(outcome.value, "loaded")

    def fixture_copy(self, data, sig_suffix, label):
        sig = Path(str(data) + sig_suffix)
        if not (data.is_file() and sig.is_file()):
            self.skipTest(f"this machine has no {data} and {sig.name} to copy")
        where = Path(_TMP.name) / label
        where.mkdir(exist_ok=True)
        shutil.copyfile(data, where / data.name)
        shutil.copyfile(sig, where / sig.name)
        return where / data.name, where / sig.name

    def test_the_trees_signed_models_and_wiki_manifests_pass(self):
        for manifest in self.MANIFESTS:
            with self.subTest(manifest=manifest.name):
                self.every_verifier(manifest, Path(str(manifest) + ".asc"), json_manifest=True)

    def test_a_fixture_copy_of_the_installed_never_list_passes(self):
        data, sig = self.fixture_copy(self.INSTALLED_NEVER_LIST, ".asc", "installed-never-list")
        self.every_verifier(data, sig, json_manifest=True)

    def test_a_fixture_copy_of_the_mirrors_signed_index_passes(self):
        data, sig = self.fixture_copy(self.SYNCED_INDEX, ".sig", "mirror-index")
        self.every_verifier(data, sig, json_manifest=False)


if __name__ == "__main__":
    unittest.main()
