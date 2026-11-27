#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Refuse a models list whose detached signature does not hold.

intergen/data/models-manifest.json pins the sha256 of every model the
assistant fetches, and intergen/data/models-manifest.json.asc is the
project's detached signature over it. This check verifies that pair against
the tree's own keyring, packages/core/intergenos-keyring/trusted.gpg (the
keyring installed as /etc/pkm/trusted.gpg), and passes only when ALL of these
hold:

  1. gpgv exits 0 over the list's bytes, read once and handed to it on
     standard input, so the bytes judged are the bytes read;
  2. gpgv's status output carries a GOODSIG and none of BADSIG, ERRSIG,
     EXPSIG, EXPKEYSIG, REVKEYSIG, NO_PUBKEY or NODATA;
  3. every VALIDSIG names the pinned primary key fingerprint;
  4. the list's own signing.fingerprint names the same key.

Anything else fails and says why: a bad or stale signature, another key, or
a missing gpgv, keyring, list or signature. gpgv is given no network.

Exit status: 0 the signature holds; 1 it does not; 2 the check could not
run, which is not a pass.

Run by packages/ai/intergen/build.sh before the list is installed, and by
the pre-push release checker against the commit being pushed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

#: The project's primary signing key (docs/signing-key.md). The keyring is only
#: the vehicle: trust is this fingerprint, read from gpgv's VALIDSIG line.
PINNED_FINGERPRINT = "5597A3E0587B253006D0DD7B8C50826182083050"

LIST = Path("intergen/data/models-manifest.json")
SIGNATURE = Path("intergen/data/models-manifest.json.asc")
KEYRING = Path("packages/core/intergenos-keyring/trusted.gpg")

_REFUSING_WORDS = ("BADSIG", "ERRSIG", "EXPSIG", "EXPKEYSIG", "REVKEYSIG",
                   "NO_PUBKEY", "NODATA")


def run_gpgv(gpgv: str, keyring: Path, signature: Path,
             data: bytes) -> tuple[int, str]:
    """gpgv over ``data`` on standard input; (exit status, status lines)."""
    proc = subprocess.run(
        [gpgv, "--keyring", str(keyring), "--status-fd=1", str(signature), "-"],
        input=data, capture_output=True, check=False, timeout=120,
    )
    return proc.returncode, proc.stdout.decode("utf-8", "replace")


def judge(rc: int, status: str, listed_fingerprint: object,
          pinned: str = PINNED_FINGERPRINT) -> list[str]:
    """Every reason the signature does not hold; empty when it holds."""
    reasons: list[str] = []
    lines = [line.split() for line in status.splitlines()
             if line.startswith("[GNUPG:] ")]
    words = {parts[1] for parts in lines if len(parts) > 1}
    if rc != 0:
        reasons.append(f"gpgv exited {rc}")
    for word in _REFUSING_WORDS:
        if word in words:
            reasons.append(f"gpgv reported {word}")
    if "GOODSIG" not in words:
        reasons.append("gpgv reported no GOODSIG")
    validsigs = [parts for parts in lines if len(parts) > 1 and parts[1] == "VALIDSIG"]
    if not validsigs:
        reasons.append("gpgv reported no VALIDSIG")
    for parts in validsigs:
        if parts[-1].upper() != pinned:
            reasons.append(f"a signature's primary key is {parts[-1]}, not the "
                           f"pinned {pinned}")
    listed = str(listed_fingerprint or "").replace(" ", "").upper()
    if listed != pinned:
        reasons.append(f"the list names {listed_fingerprint!r} as its signing "
                       f"key, not the pinned {pinned}")
    return reasons


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path,
                        default=Path(__file__).resolve().parents[1],
                        help="the tree to check (default: this script's tree)")
    parser.add_argument("--gpgv", default="gpgv",
                        help="the gpgv program to run (default: gpgv on PATH)")
    args = parser.parse_args(argv)
    root = args.root
    files = {"the list": root / LIST, "the signature": root / SIGNATURE,
             "the keyring": root / KEYRING}
    missing = [f"{what} {path}" for what, path in files.items()
               if not path.is_file()]
    gpgv = shutil.which(args.gpgv)
    if gpgv is None:
        missing.append(f"gpgv ({args.gpgv!r} is not on PATH)")
    if missing:
        print("models list signature: COULD NOT RUN, which is not a pass: "
              "missing " + "; ".join(missing))
        return 2
    data = files["the list"].read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    try:
        listed = (json.loads(data).get("signing") or {}).get("fingerprint")
    except (ValueError, AttributeError) as exc:
        print(f"models list signature: FAIL: {LIST} is not a readable list "
              f"({exc})")
        return 1
    try:
        rc, status = run_gpgv(gpgv, files["the keyring"],
                              files["the signature"], data)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print("models list signature: COULD NOT RUN, which is not a pass: "
              f"gpgv did not run ({exc})")
        return 2
    reasons = judge(rc, status, listed)
    if reasons:
        print(f"models list signature: FAIL: {SIGNATURE} does not hold over "
              f"{LIST} (sha256 {digest}) with the keyring {KEYRING}:")
        for reason in reasons:
            print(f"  - {reason}")
        print(f"  To pass, sign the list again: bash scripts/sign-with-gpg.sh "
              f"--file {LIST} --sha256 {digest}")
        return 1
    print(f"models list signature: OK: {LIST} (sha256 {digest}) is signed by "
          f"{PINNED_FINGERPRINT} ({SIGNATURE}, keyring {KEYRING})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
