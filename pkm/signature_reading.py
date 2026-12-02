"""One reading of a detached signature's verification, shared by the pinned
verifiers on a person's machine.

gpgv exits 0 and prints a VALIDSIG line for every cryptographically sound
signature, even when the key that made it is revoked: REVKEYSIG then stands
where GOODSIG would. A verifier that takes exit 0 and a pinned VALIDSIG as a
good signature therefore accepts a revoked key's signature, and revoking a lost
or stolen signing key does not stop it. This module reads the whole status
stream instead. A signature is accepted only when:

  * gpgv exited 0;
  * no line anywhere is REVKEYSIG, BADSIG or ERRSIG;
  * for one signature (the lines after its NEWSIG), its own result line
    (GOODSIG, EXPSIG or EXPKEYSIG) names the key id that ends the signing
    fingerprint of a VALIDSIG of the same signature, and that VALIDSIG is
    pinned: its primary key's fingerprint (its last field) or its signing
    key's fingerprint (its first) is one of the pins.

A signature by an expired key, or an expired signature, is accepted as it was
before: whether a verifier refuses those is a decision of its own.

The module is stdlib only, so every verifier reads a signature the same way:
imported as pkm.signature_reading, or run with the status lines on stdin as

    python3 -I -m pkm.signature_reading [--exit N] PIN [PIN ...]

which prints the fingerprint that vouched and exits 0, or names the refusal on
stderr and exits 1.
"""

from __future__ import annotations

import sys

# Lines that refuse the whole stream wherever they appear.
REFUSING = frozenset({"REVKEYSIG", "BADSIG", "ERRSIG"})
# A signature's own result line, when its key and the signature are sound.
RESULTS = frozenset({"GOODSIG", "EXPSIG", "EXPKEYSIG"})

USAGE = "usage: python3 -I -m pkm.signature_reading [--exit N] PIN [PIN ...] < status"


def _status_words(status_text):
    for line in status_text.splitlines():
        if line.startswith("[GNUPG:] "):
            words = line.split()
            if len(words) >= 2:
                yield words


def read_signature(status_text, pins, *, exit_code=0):
    """Read gpgv's --status-fd lines for a signature that a pinned key made.

    Returns (fingerprint, None) with the pinned fingerprint that vouched (the
    primary key's when it is pinned, else the signing key's), or (None, why)
    naming the refusal.
    """
    wanted = {pin.replace(" ", "").upper() for pin in pins if pin}
    if not wanted:
        return None, "no key is pinned"
    if exit_code != 0:
        return None, f"gpgv exited {exit_code}"
    signatures = []
    current = None
    for words in _status_words(status_text):
        keyword = words[1]
        if keyword in REFUSING:
            named = f" for {words[2]}" if len(words) > 2 else ""
            return None, f"gpgv reported {keyword}{named}"
        if keyword == "NEWSIG" or current is None:
            current = {"results": [], "valid": []}
            signatures.append(current)
            if keyword == "NEWSIG":
                continue
        if keyword in RESULTS and len(words) > 2:
            current["results"].append(words[2].upper())
        elif keyword == "VALIDSIG" and len(words) > 2:
            primary = words[11].upper() if len(words) > 11 else ""
            current["valid"].append((words[2].upper(), primary))
    for signature in signatures:
        for signing, primary in signature["valid"]:
            if not any(signing.endswith(named) for named in signature["results"]):
                continue
            if primary in wanted:
                return primary, None
            if signing in wanted:
                return signing, None
    return None, "no good signature by a pinned key"


def pinned_signer(status_text, pins, *, exit_code=0):
    """The pinned fingerprint that vouched for the signature, or None."""
    return read_signature(status_text, pins, exit_code=exit_code)[0]


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    exit_code = 0
    if args[:1] == ["--exit"]:
        if len(args) < 2 or not args[1].lstrip("-").isdigit():
            print(USAGE, file=sys.stderr)
            return 2
        exit_code = int(args[1])
        args = args[2:]
    if not args:
        print(USAGE, file=sys.stderr)
        return 2
    fingerprint, why = read_signature(sys.stdin.read(), args, exit_code=exit_code)
    if fingerprint is None:
        print(f"refused: {why}", file=sys.stderr)
        return 1
    print(fingerprint)
    return 0


if __name__ == "__main__":
    sys.exit(main())
