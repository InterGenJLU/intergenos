#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
# sign-release.sh — sign an InterGenOS release
#
# Runs on the signing workstation (NOT the build VM) with the hardware
# token plugged in, PIN unlocked. Signs three classes of artifact:
#
#   1. pkm repo index       (GPG detached signature, --detach-sign --armor)
#   2. Kernel UKI binaries  (sbsign with PKCS#11 URI to PIV slot 9c)
#                           — UKI = vmlinuz + initramfs + cmdline bundled
#                             by systemd-stub; one signature covers all.
#                             We sign the UKI envelope, NOT bare vmlinuz.
#                             Per Q-INIT resolved 2026-05-05/06: April-10
#                             custom-init stands; UKI wrapping via
#                             systemd-stub + objcopy.
#   3. GRUB EFI binary      (sbsign with same PKCS#11 URI)
#
# Per D1-5 (split build/sign) and D1-4 (touch-to-sign on release subkey
# + PIV 9c). Module signing is NOT handled here — it runs inside the
# kernel build with an ephemeral per-build key that never touches the
# token.
#
# Invoked by the build orchestrator between the final package-build
# phase and the image-creation phase, or manually against a staged
# artifacts directory.
#
# Usage:
#   sign-release.sh --artifacts DIR --output DIR
#                   [--gpg-key-id FINGERPRINT]
#                   [--pkcs11-uri URI]
#                   [--strict]
#
# Arguments:
#   --artifacts DIR   Directory of unsigned release artifacts. Expected
#                     contents: InterGenOS.db (pkm index), *.uki.efi
#                     (Unified Kernel Images from build-uki.sh) plus
#                     optionally igos-live.efi, grubx64.efi. Missing
#                     files skip their sign step unless --strict is set.
#   --output DIR      Directory where signed artifacts + detached sigs
#                     are written. Created if missing.
#   --gpg-key-id      Full fingerprint of the release subkey [S1]; it alone signs.
#                     Defaults to $INTERGENOS_GPG_KEY_ID env var.
#   --pkcs11-uri      PKCS#11 URI for the sbsign key on PIV slot 9c.
#                     Defaults to $INTERGENOS_PKCS11_URI env var.
#   --vendor-cert FILE X.509 certificate matching the PKCS#11 key.
#                     Defaults to /etc/intergenos/signing/vendor-cert.pem
#                     (pre-positioned on signing workstation, not transported
#                     with unsigned artifacts). (SR3)
#
# Exit codes:
#   0   all signing steps succeeded (or were skipped non-strict)
#   1   token not present or unlocked
#   2   key material missing or not a full fingerprint, or a master key named
#   3   a sign step failed, or a signature is not the release subkey's alone
#   4   missing artifact under --strict
#   5   an archive manifest is malformed (refused before it is signed)
#
# Environment defaults (may be overridden by flags):
#   INTERGENOS_GPG_KEY_ID   — full GPG fingerprint of the release subkey
#   INTERGENOS_PKCS11_URI   — e.g. pkcs11:object=InterGenOS%20SB;type=private
#
# Pre-flight discipline (per signing_key_custody §7 step 7):
#   Treat every invocation as a signing ceremony. Close browsers + dev
#   tools + non-essential background processes before running. See
#   docs/signing-procedure.md for the full checklist.

set -euo pipefail

# -------- defaults --------
ARTIFACTS=""
OUTPUT=""
GPG_KEY_ID="${INTERGENOS_GPG_KEY_ID:-}"
GPG_MASTER_KEY_ID="${INTERGENOS_GPG_MASTER_KEY_ID:-}"
PKCS11_URI="${INTERGENOS_PKCS11_URI:-}"
VENDOR_CERT="${INTERGENOS_VENDOR_CERT:-/etc/intergenos/signing/vendor-cert.pem}"
# B-005 (T0-2): patched OpenSC 0.27.1 PKCS#11 module is required for
# RSA-4096 PIV support — stock OpenSC fails at first UKI sign. The
# patched module lives at /usr/local/lib/opensc-pkcs11.so on a properly
# provisioned signing workstation (see docs/signing-procedure.md).
PKCS11_MODULE="${INTERGENOS_PKCS11_MODULE:-/usr/local/lib/opensc-pkcs11.so}"
STRICT=0
MANIFEST_PATH=""
ISO_MANIFEST_PATH=""

# -------- arg parsing --------
while [[ $# -gt 0 ]]; do
    case "$1" in
        --artifacts)         ARTIFACTS="$2"; shift 2 ;;
        --output)            OUTPUT="$2"; shift 2 ;;
        --gpg-key-id)        GPG_KEY_ID="$2"; shift 2 ;;
        --gpg-master-key-id) GPG_MASTER_KEY_ID="$2"; shift 2 ;;
        --pkcs11-uri)        PKCS11_URI="$2"; shift 2 ;;
        --pkcs11-module)     PKCS11_MODULE="$2"; shift 2 ;;
        --vendor-cert)       VENDOR_CERT="$2"; shift 2 ;;
        --manifest)          MANIFEST_PATH="$2"; shift 2 ;;
        --iso-manifest)      ISO_MANIFEST_PATH="$2"; shift 2 ;;
        --strict)            STRICT=1; shift ;;
        -h|--help)
            sed -n '2,45p' "$0"
            exit 0
            ;;
        *)
            echo "error: unknown argument: $1" >&2
            exit 2
            ;;
    esac
done

# Shared build-output library — for the ✓/✗/⚠ markers + TTY-aware color.
# shellcheck source=lib/logging.sh
[ -f "$(dirname "$0")/lib/logging.sh" ] && source "$(dirname "$0")/lib/logging.sh"

# Defined after the library, whose own die always exits 1: this one returns
# the exit code documented above for each refusal.
die() { echo "error: $1" >&2; exit "${2:-3}"; }

# The release subkey alone signs, for routine builds and tagged releases alike:
# no master-key cosignature is made, so a master key named here is refused
# rather than printed as a signer it never was.
if [[ -n "$GPG_MASTER_KEY_ID" ]]; then
    die "a master key was named (INTERGENOS_GPG_MASTER_KEY_ID or --gpg-master-key-id): the release subkey alone signs here and the master key makes no cosignature; unset it and run again" 2
fi

[[ -n "$ARTIFACTS" ]] || die "--artifacts required" 2
[[ -n "$OUTPUT"    ]] || die "--output required"    2
[[ -d "$ARTIFACTS" ]] || die "artifacts dir not found: $ARTIFACTS" 2
mkdir -p "$OUTPUT"

# -------- SBAT generation precheck (Q14 — Tails-6.5-class footgun mitigation) --------
# Block before signing if any vendor entry in shim/grub SBAT CSVs fell below
# the upstream baseline. Source-of-truth CSVs are in-repo; precheck operates
# on the working tree. If invoked from outside the repo (manual operator run
# against staged artifacts), the precheck is best-effort and will warn-only.
SR_SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -x "$SR_SCRIPT_DIR/check-sbat-generations.sh" ] && \
   [ -f "$SR_SCRIPT_DIR/../packages/core/grub/sbat.csv" ]; then
    (cd "$SR_SCRIPT_DIR/.." && bash scripts/check-sbat-generations.sh) || {
        echo "error: SBAT generation precheck failed; refusing to sign regressed entries." >&2
        exit 1
    }
fi

# -------- staging for atomic sign (SR1) --------
OUTPUT_STAGING="$OUTPUT/.signing-$$"
mkdir -p "$OUTPUT_STAGING"
trap 'rm -rf "$OUTPUT_STAGING"' EXIT
# The script's own scratch (the card certificate the modulus guard reads, the
# OpenSSL engine configuration) is kept out of staging, so staging holds only
# what the promotion delivers.
SCRATCH="$(mktemp -d -t sign-release.XXXXXX)" || die "could not make a scratch directory" 3
trap 'rm -rf "$OUTPUT_STAGING" "$SCRATCH"' EXIT

# -------- cert pre-positioning check (SR3) --------
shopt -s nullglob
_uki_check=( "$ARTIFACTS"/*.uki.efi "$ARTIFACTS"/igos-live.efi "$ARTIFACTS"/*-live.efi "$ARTIFACTS"/igos-install-*.efi )
if [[ ${#_uki_check[@]} -gt 0 ]] || [[ -f "$ARTIFACTS/grubx64.efi" ]]; then
    [[ -f "$VENDOR_CERT" ]] || die "vendor cert not found: $VENDOR_CERT" 2
fi
unset _uki_check

# -------- GnuPG lock pre-flight --------
# Runs before the token check on purpose. A lock GnuPG will not break makes
# every gpg call wait without a bound, and the first gpg call here is the token
# check — so the stall is reported as a missing token and the operator goes to
# the USB port instead of to the lock file. Measured on this project's signing
# workstation: a lock left by the machine's previous install, naming a host
# name this machine no longer has, stalled a ceremony exactly that way.
echo "[*] checking GnuPG lock state"
if [ -f "$SR_SCRIPT_DIR/lib-gnupg-lock-preflight.sh" ]; then
    # shellcheck disable=SC1090
    . "$SR_SCRIPT_DIR/lib-gnupg-lock-preflight.sh"
    gnupg_lock_preflight "${GNUPGHOME:-$HOME/.gnupg}" 0 \
        || die "GnuPG lock pre-flight refused — see the lock(s) named above; nothing was signed and nothing was deleted" 1
else
    echo "note: lib-gnupg-lock-preflight.sh not found beside this script; lock states are unchecked" >&2
fi

# -------- token presence check --------
# GPG side: gpg --card-status lists the token if connected + readable.
# If the card is missing we want to fail before we touch any artifact.
echo "[*] checking hardware token"
if ! gpg --card-status >/dev/null 2>&1; then
    die "no OpenPGP card detected — plug in the signing token" 1
fi

# sbsign / PKCS#11 side: the token advertises its objects via p11tool.
# If p11tool isn't installed we accept the GPG card as sufficient
# evidence for now; the sbsign step below will fail fast if the URI
# doesn't resolve.
if command -v p11tool >/dev/null 2>&1; then
    if ! p11tool --list-tokens 2>/dev/null | grep -q "Nitrokey\|YubiKey\|PIV"; then
        echo "warning: p11tool saw no PIV-capable token; sbsign may fail" >&2
    fi
fi

# -------- key-material configuration check --------
[[ -n "$GPG_KEY_ID"  ]] || die "GPG key id not set (flag or \$INTERGENOS_GPG_KEY_ID)"  2
[[ -n "$PKCS11_URI"  ]] || die "PKCS#11 URI not set (flag or \$INTERGENOS_PKCS11_URI)" 2

# The release subkey is named by its full fingerprint, so gpg can be told to
# sign with that subkey and no other (the exact-key mark; without it gpg picks
# the newest signing subkey of the same key) and every signature can be checked
# against it. Spaces and a trailing ! are accepted.
RELEASE_FPR="${GPG_KEY_ID//[[:space:]]/}"
RELEASE_FPR="${RELEASE_FPR%!}"
RELEASE_FPR="${RELEASE_FPR^^}"
[[ "$RELEASE_FPR" =~ ^[0-9A-F]{40}$ ]] \
    || die "GPG key id '$GPG_KEY_ID' is not a full fingerprint: name the release subkey by all 40 hex digits of its fingerprint (flag or \$INTERGENOS_GPG_KEY_ID)" 2

# B-049 (T0-2): refuse PIN-in-URI. PIN as a URI fragment leaks into
# process listings, env dumps, and any error output that echoes the URI.
# Canonical URI per docs/signing-procedure.md is `pkcs11:id=%02;type=private`;
# the OpenSSL pkcs11 engine prompts for PIN interactively from the
# operator's terminal during the signing ceremony.
if [[ "$PKCS11_URI" == *"pin-value="* ]] || [[ "$PKCS11_URI" == *"pin-source="* ]]; then
    die "PKCS11_URI must not embed PIN material. Use canonical 'pkcs11:id=%02;type=private' and let the engine prompt." 2  # B-049
fi

# B-005 (T0-2): verify patched OpenSC PKCS#11 module is present. The
# stock OpenSC build packaged with most distros pre-0.27.1 cannot drive
# RSA-4096 PIV — sbsign fails at the first UKI. The patched module
# lives at $PKCS11_MODULE (see signing-procedure.md for build steps).
if [[ ! -f "$PKCS11_MODULE" ]]; then
    die "patched OpenSC PKCS#11 module not found at $PKCS11_MODULE. See docs/signing-procedure.md." 2  # B-005
fi

# B-023 (T0-2): modulus-match guard. The cert stored at $VENDOR_CERT
# (which we'll pass to sbsign as --cert and which clients use as
# `sbverify --cert`) MUST match the key currently on PIV slot 9c by
# modulus. If they diverge we'd produce signatures against an unknown
# key — a silent ceremony failure that wouldn't show up until first
# Secure Boot verification by a user. Catch it before the first sign.
if command -v pkcs11-tool >/dev/null 2>&1 && command -v openssl >/dev/null 2>&1; then
    _card_cert_der="$SCRATCH/card-cert.der"
    _card_cert_pem="$SCRATCH/card-cert.pem"
    if pkcs11-tool --module "$PKCS11_MODULE" --read-object --type cert --id 02 \
            -o "$_card_cert_der" >/dev/null 2>&1; then
        openssl x509 -inform DER -in "$_card_cert_der" -outform PEM -out "$_card_cert_pem" 2>/dev/null
        _card_modulus=$(openssl x509 -in "$_card_cert_pem" -noout -modulus 2>/dev/null | sed 's/Modulus=//')
        _repo_modulus=$(openssl x509 -in "$VENDOR_CERT" -noout -modulus 2>/dev/null | sed 's/Modulus=//')
        if [[ -z "$_card_modulus" ]] || [[ -z "$_repo_modulus" ]]; then
            die "modulus extraction failed (card or vendor cert unreadable) — refusing to sign" 2
        fi
        if [[ "$_card_modulus" != "$_repo_modulus" ]]; then
            die "modulus mismatch: PIV slot 9c cert does not match $VENDOR_CERT. Signing would produce verify-broken artifacts." 2  # B-023
        fi
        echo "${IGOS_MARK_OK:-✓} modulus match: PIV slot 9c <-> $VENDOR_CERT"
        rm -f "$_card_cert_der" "$_card_cert_pem"
    else
        echo "warning: could not read cert from PIV slot 9c via $PKCS11_MODULE; skipping modulus guard" >&2
    fi
else
    echo "warning: pkcs11-tool or openssl not available; skipping modulus guard" >&2  # B-023
fi

# B-005 (T0-2 continued): set OPENSSL_CONF to load the patched OpenSC
# module via the pkcs11 engine. Without this, OpenSSL picks up the
# system pkcs11 provider config which on most workstations points at
# unpatched OpenSC.
_ssl_conf="$SCRATCH/openssl-pkcs11.cnf"
cat > "$_ssl_conf" <<CONF
openssl_conf = openssl_init

[openssl_init]
engines = engine_section

[engine_section]
pkcs11 = pkcs11_section

[pkcs11_section]
engine_id = pkcs11
dynamic_path = /usr/lib/x86_64-linux-gnu/engines-3/pkcs11.so
MODULE_PATH = $PKCS11_MODULE
init = 0
CONF
export OPENSSL_CONF="$_ssl_conf"
export LD_LIBRARY_PATH="/usr/local/lib:${LD_LIBRARY_PATH:-}"

# sign_detached <file> <sig>: sign <file> with the release subkey alone, then
# (SR2) read the signature back from gpg's status lines and refuse it unless it
# holds exactly one good signature, made by that subkey. Prints the signer read.
sign_detached() {
    local file="$1" sig="$2" name status rc=0 bad newsig validsig primary goodsig
    name=$(basename "$file")
    gpg --batch --yes --local-user "${RELEASE_FPR}!" --detach-sign --armor --output "$sig" "$file" \
        || die "gpg could not sign $name with the release subkey $RELEASE_FPR" 3
    status=$(gpg --batch --status-fd=1 --verify "$sig" "$file" 2>/dev/null) || rc=$?
    bad=$(printf '%s\n' "$status" | awk '$1 == "[GNUPG:]" && ($2 == "BADSIG" || $2 == "ERRSIG" || $2 == "REVKEYSIG" || $2 == "EXPKEYSIG" || $2 == "EXPSIG") {printf "%s ", $2}')
    newsig=$(printf '%s\n' "$status" | awk '$1 == "[GNUPG:]" && $2 == "NEWSIG" {n++} END {print n + 0}')
    validsig=$(printf '%s\n' "$status" | awk '$1 == "[GNUPG:]" && $2 == "VALIDSIG" {print toupper($3)}')
    # VALIDSIG's last field is the primary key's fingerprint: equal to the
    # signer's own when a primary key signed.
    primary=$(printf '%s\n' "$status" | awk '$1 == "[GNUPG:]" && $2 == "VALIDSIG" {print toupper($NF)}')
    goodsig=$(printf '%s\n' "$status" | awk '$1 == "[GNUPG:]" && $2 == "GOODSIG" {print toupper($3)}')
    [[ "$rc" -eq 0 && -z "$bad" ]] \
        || die "the signature of $name does not verify (gpg exit $rc${bad:+; $bad}) — refusing it" 3
    [[ "$newsig" -eq 1 ]] \
        || die "the signature of $name holds $newsig signatures, not the release subkey's one — refusing it" 3
    [[ "$validsig" == "$RELEASE_FPR" ]] \
        || die "the signature of $name was made by ${validsig:-a key gpg did not name}, not the release subkey $RELEASE_FPR — refusing it" 3
    [[ "$primary" != "$validsig" ]] \
        || die "the signature of $name was made by the primary key $validsig, not by a subkey: name the release subkey [S1] — refusing it" 3
    [[ "$goodsig" == "$RELEASE_FPR" || "$goodsig" == "${RELEASE_FPR: -16}" ]] \
        || die "the signature of $name names ${goodsig:-no key} as its good signer, not the release subkey $RELEASE_FPR — refusing it" 3
    echo "    signed by: [S1] $validsig (read from the signature)"
}

# -------- step 1: pkm repo index --------
# The release subkey signs the pkm repository index. One touch per sign.
# Output filename convention: InterGenOS.db.sig (per pkm/repo.py L438).
INDEX="$ARTIFACTS/InterGenOS.db"
if [[ -f "$INDEX" ]]; then
    echo "[*] signing pkm repo index: $INDEX"
    # The staged copy is the one signed, so the signature covers exactly the
    # bytes delivered.
    cp "$INDEX" "$OUTPUT_STAGING/InterGenOS.db"
    sign_detached "$OUTPUT_STAGING/InterGenOS.db" "$OUTPUT_STAGING/InterGenOS.db.sig"
    echo "    -> $OUTPUT_STAGING/InterGenOS.db.sig"
elif [[ "$STRICT" == "1" ]]; then
    die "strict: missing $INDEX" 4
else
    echo "[-] skipping pkm repo index (not present)"
fi

# -------- step 2: kernel UKI(s) --------
# Distro EFI X.509 key (PIV slot 9c) signs each UKI envelope. The UKI
# bundles vmlinuz + initramfs + cmdline + os-release into a single PE
# binary via systemd-stub; one signature covers all the bundled content.
# shim-signed GRUB verifies the UKI under check_signatures=enforce via
# the embedded shim_lock module. Bare vmlinuz is NEVER loaded directly —
# only via the UKI envelope.
#
# UKI naming conventions accepted in artifacts dir:
#   *.uki.efi              — explicit UKI suffix (preferred for build pipelines)
#   igos-live.efi          — convention used by ESP grub.cfg menu entries
#   *-live.efi             — variants for other live-mode UKIs (recovery, etc.)
#   igos-install-gui.efi   — Forge GUI installer UKI (B-002 T0-2)
#   igos-install-tui.efi   — Forge TUI installer UKI (B-002 T0-2)
#   igos-install-*.efi     — future installer UKI variants
#
# B-002 (T0-2): the install-gui + install-tui globs were added 2026-05-18.
# Pre-fix shipped ISOs had unsigned install UKIs because the glob silently
# dropped them while the signing loop reported success.
#
# Verifies post-sign that the signed binary still has .linux + .initrd
# sections (UKI shape preserved through the sign operation). The post-loop
# count assertion (B-025) catches future regressions where a new UKI
# class is added to the build but the glob is not extended.
ukis=( "$ARTIFACTS"/*.uki.efi "$ARTIFACTS"/igos-live.efi "$ARTIFACTS"/*-live.efi "$ARTIFACTS"/igos-install-*.efi )
# Deduplicate (e.g., igos-live.efi may match multiple globs)
declare -A _seen=()
unique_ukis=()
for u in "${ukis[@]}"; do
    [[ -f "$u" ]] || continue
    bn=$(basename "$u")
    [[ -n "${_seen[$bn]:-}" ]] && continue
    _seen[$bn]=1
    unique_ukis+=( "$u" )
done
unset _seen
signed_uki_count=0
if [[ ${#unique_ukis[@]} -gt 0 ]]; then
    for uki in "${unique_ukis[@]}"; do
        uname=$(basename "$uki")
        echo "[*] sbsigning UKI: $uname"
        # Sanity-check UKI shape pre-sign
        if ! objdump -h "$uki" 2>/dev/null | grep -q '\.linux'; then
            die "$uname does not appear to be a UKI (no .linux section)" 3
        fi
        if ! objdump -h "$uki" 2>/dev/null | grep -q '\.initrd'; then
            die "$uname missing .initrd section" 3
        fi
        sbsign --engine pkcs11 \
               --key "$PKCS11_URI" \
               --cert "$VENDOR_CERT" \
               --output "$OUTPUT_STAGING/$uname" \
               "$uki"
        # SR2: verify signature + UKI shape post-sign
        sbverify --cert "$VENDOR_CERT" "$OUTPUT_STAGING/$uname" \
            || die "sbsign verification failed for $uname" 3
        if ! objdump -h "$OUTPUT_STAGING/$uname" 2>/dev/null | grep -q '\.linux'; then
            die "post-sign UKI shape broken for $uname (.linux missing)" 3
        fi
        echo "    -> $OUTPUT_STAGING/$uname"
        signed_uki_count=$((signed_uki_count + 1))
    done
    # B-025 (T0-2): per-loop count assertion — every UKI we enumerated
    # pre-sign MUST have produced a signed artifact post-sign. If
    # signed_uki_count diverges from ${#unique_ukis[@]}, a future loop
    # body change silently short-circuited a sign step.
    if (( signed_uki_count != ${#unique_ukis[@]} )); then
        die "post-sign UKI count mismatch: enumerated ${#unique_ukis[@]} input UKIs but signed $signed_uki_count" 3  # B-025
    fi
    echo "${IGOS_MARK_OK:-✓} UKI count: signed $signed_uki_count of ${#unique_ukis[@]} input"  # B-025
elif [[ "$STRICT" == "1" ]]; then
    die "strict: no UKI files (*.uki.efi / igos-live.efi / *-live.efi / igos-install-*.efi) in $ARTIFACTS" 4
else
    echo "[-] skipping UKIs (none present)"
fi

# -------- step 3: GRUB EFI binary --------
# Distro EFI X.509 key signs our custom GRUB so shim's vendor_db
# recognises it. One touch per sign.
GRUB="$ARTIFACTS/grubx64.efi"
if [[ -f "$GRUB" ]]; then
    echo "[*] sbsigning GRUB: $GRUB"
    sbsign --engine pkcs11 \
           --key "$PKCS11_URI" \
           --cert "$VENDOR_CERT" \
           --output "$OUTPUT_STAGING/grubx64.efi" \
           "$GRUB"
    # SR2: verify signature
    sbverify --cert "$VENDOR_CERT" "$OUTPUT_STAGING/grubx64.efi" \
        || die "sbsign verification failed for grubx64.efi" 3
    echo "    -> $OUTPUT_STAGING/grubx64.efi"
elif [[ "$STRICT" == "1" ]]; then
    die "strict: missing $GRUB" 4
else
    echo "[-] skipping GRUB (not present)"
fi

# -------- step 4: archive integrity manifest --------
# Per install-time integrity verification design doc §5.2: sign the
# build-emitted intergenos-archive-manifest.txt with the release subkey [S1]
# so install-time PHASE_VERIFY can validate the manifest signature before
# trusting any per-archive sha256. Produces:
#
#   $OUTPUT/intergenos-archive-manifest.txt        (canonical copy)
#   $OUTPUT/intergenos-archive-manifest.txt.sig    (detached, one signature,
#                                                   by the release subkey)
#   $OUTPUT/intergenos-release-key.asc             (public key export of
#                                                   the release key — embedded
#                                                   in the ISO so the user
#                                                   can self-validate)
#
# The release subkey alone signs, for routine builds and tagged releases
# alike. The master key stays offline and makes no cosignature here; a master
# key named to this script is refused at its start. See
# docs/signing-procedure.md.
MANIFEST="${MANIFEST_PATH:-$ARTIFACTS/intergenos-archive-manifest.txt}"
if [[ -f "$MANIFEST" ]]; then
    echo "[*] signing archive manifest: $MANIFEST"

    # Verify the manifest looks sane before committing a signature to it.
    # A malformed or empty manifest signed at this stage would compromise
    # the install-time integrity surface.
    if ! grep -q '^# Manifest-version: 1$' "$MANIFEST"; then
        die "manifest missing 'Manifest-version: 1' header — refusing to sign" 5
    fi
    if ! grep -q '^# End of manifest\.$' "$MANIFEST"; then
        die "manifest missing '# End of manifest.' terminator — refusing to sign" 5
    fi
    if ! grep -q '^SHA256 ' "$MANIFEST"; then
        die "manifest contains no SHA256 entries — refusing to sign empty manifest" 5
    fi

    cp "$MANIFEST" "$OUTPUT_STAGING/intergenos-archive-manifest.txt"

    # Signed by the release subkey alone; the signature is read back (SR2).
    sign_detached "$OUTPUT_STAGING/intergenos-archive-manifest.txt" \
                  "$OUTPUT_STAGING/intergenos-archive-manifest.txt.sig"

    # Export the public key (the release subkey's enclosing primary key) so
    # the install-time verifier can self-validate without external network.
    # Per design doc §5.2: "Place release-key public component at
    # /install/intergenos-release-key.asc".
    gpg --batch --yes --armor --export "$RELEASE_FPR" \
        > "$OUTPUT_STAGING/intergenos-release-key.asc"

    echo "    -> $OUTPUT_STAGING/intergenos-archive-manifest.txt"
    echo "    -> $OUTPUT_STAGING/intergenos-archive-manifest.txt.sig"
    echo "    -> $OUTPUT_STAGING/intergenos-release-key.asc"
elif [[ "$STRICT" == "1" ]]; then
    die "strict: missing manifest at $MANIFEST" 4
else
    echo "[-] skipping archive manifest (not present at $MANIFEST)"
fi

# -------- step 4b: ISO archive manifest (the shipped subset) --------
# phase_manifest emits a second manifest beside the full one:
# intergenos-archive-manifest-iso.txt = the full census minus the mirror-only
# archives build-squashfs keeps off the ISO. It is the manifest the ISO
# carries (Step 4.8 stages it under the canonical installer name); the full
# one is the mirror's. Same key, same detached-signature shape. Signed when
# present (or named via --iso-manifest); a release squashfs refuses to build
# without its signature.
ISO_MANIFEST="${ISO_MANIFEST_PATH:-$ARTIFACTS/intergenos-archive-manifest-iso.txt}"
if [[ -f "$ISO_MANIFEST" ]]; then
    echo "[*] signing ISO archive manifest: $ISO_MANIFEST"
    if ! grep -q '^# Manifest-version: 1$' "$ISO_MANIFEST"; then
        die "ISO manifest missing 'Manifest-version: 1' header — refusing to sign" 5
    fi
    if ! grep -q '^# Manifest-scope: iso$' "$ISO_MANIFEST"; then
        die "ISO manifest missing '# Manifest-scope: iso' header — not an ISO manifest; refusing to sign it under that name" 5
    fi
    if ! grep -q '^# End of manifest\.$' "$ISO_MANIFEST"; then
        die "ISO manifest missing '# End of manifest.' terminator — refusing to sign" 5
    fi
    if ! grep -q '^SHA256 ' "$ISO_MANIFEST"; then
        die "ISO manifest contains no SHA256 entries — refusing to sign empty manifest" 5
    fi
    cp "$ISO_MANIFEST" "$OUTPUT_STAGING/intergenos-archive-manifest-iso.txt"
    sign_detached "$OUTPUT_STAGING/intergenos-archive-manifest-iso.txt" \
                  "$OUTPUT_STAGING/intergenos-archive-manifest-iso.txt.sig"
    echo "    -> $OUTPUT_STAGING/intergenos-archive-manifest-iso.txt"
    echo "    -> $OUTPUT_STAGING/intergenos-archive-manifest-iso.txt.sig"
else
    echo "[-] skipping ISO archive manifest (not present at $ISO_MANIFEST)"
fi

# -------- B-025 (T0-2) cross-cutting .efi count assertion --------
# Final defensive check: every .efi input in $ARTIFACTS must have produced
# a corresponding .efi output in $OUTPUT_STAGING. Catches the case where
# a new EFI artifact class is added to the build but no signing branch is
# added to this script. (Distinct from the per-loop assertion above which
# guards the UKI loop alone.)
shopt -s nullglob
_in_efi=( "$ARTIFACTS"/*.efi )
_out_efi=( "$OUTPUT_STAGING"/*.efi )
if (( ${#_in_efi[@]} != ${#_out_efi[@]} )); then
    _in_names=$(cd "$ARTIFACTS" && ls *.efi 2>/dev/null | sort | tr '\n' ' ')
    _out_names=$(cd "$OUTPUT_STAGING" && ls *.efi 2>/dev/null | sort | tr '\n' ' ')
    die "post-sign .efi count mismatch: ${#_in_efi[@]} input(s) [$_in_names] vs ${#_out_efi[@]} output(s) [$_out_names]" 3  # B-025
fi
echo "${IGOS_MARK_OK:-✓} .efi count: ${#_out_efi[@]} signed = ${#_in_efi[@]} input"  # B-025

# -------- atomic promotion (SR1) --------
# S2-F2: the promotion is the step that DELIVERS the signed set — it must not
# swallow errors. A masked failure here leaves $OUTPUT holding the PRIOR run's
# validly-signed artifacts and the script reports success over a stale set
# (stale-input-that-verifies-anyway). Fail loud, then assert staging is empty
# before disarming the cleanup trap.
mv "$OUTPUT_STAGING"/* "$OUTPUT/" || die "promotion failed: mv $OUTPUT_STAGING/* -> $OUTPUT" 3  # S2-F2
_unmoved=$(ls -A "$OUTPUT_STAGING" 2>/dev/null || true)
[[ -z "$_unmoved" ]] || die "promotion incomplete — left in staging: $_unmoved" 3  # S2-F2
rmdir "$OUTPUT_STAGING" || die "promotion incomplete: staging dir not removable after move" 3  # S2-F2

# Clean up the scratch: the transient OPENSSL_CONF and any card certificate
# copy (no secrets, but no need to persist)
rm -rf "$SCRATCH"
trap - EXIT
unset OPENSSL_CONF

# -------- done --------
echo
echo "[*] sign-release.sh complete."
echo "    signed artifacts: $OUTPUT"
echo
echo "Next: hand signed artifacts back to the build orchestrator for"
echo "      image-creation phase. Verify with:"
echo "        gpg --verify $OUTPUT/InterGenOS.db.sig $OUTPUT/InterGenOS.db"
echo "        for u in $OUTPUT/*.uki.efi $OUTPUT/igos-live.efi $OUTPUT/*-live.efi; do"
echo "            [ -f \"\$u\" ] && sbverify --cert $VENDOR_CERT \"\$u\""
echo "        done"
echo "        sbverify --cert $VENDOR_CERT $OUTPUT/grubx64.efi"
echo "        bash scripts/check-manifest-signature.sh \\"
echo "             $OUTPUT/intergenos-archive-manifest.txt \\"
echo "             $OUTPUT/intergenos-archive-manifest.txt.sig \\"
echo "             $OUTPUT/intergenos-release-key.asc"
