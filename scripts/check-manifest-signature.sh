#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
# scripts/check-manifest-signature.sh — validate the signed archive manifest.
#
# Q14-style post-sign precheck for the install-time integrity verification
# feature (design doc: docs/research/security/install-integrity-verification.md
# §5.2). Run this AFTER scripts/sign-release.sh has produced a signed manifest
# bundle, BEFORE feeding that bundle into build-iso.sh.
#
# What we check:
#
#   1. Manifest format — header (Build, Built, Built-on, Manifest-version),
#      at least one SHA256 entry, terminator. A malformed manifest signed
#      at sign-time would still be cryptographically valid but would break
#      install-time PHASE_VERIFY's parser; catch it now rather than at the
#      install-media smoke test.
#
#   2. Manifest signature — `gpg --verify` against the embedded
#      release-key.asc (NOT the operator's host keychain — we want to
#      verify what the install-time verifier will see, using the same
#      key material that ships in the ISO), and exactly one good signature,
#      made by the release subkey S1 by its full fingerprint (pinned below;
#      INTERGENOS_GPG_KEY_ID names another): every signing subkey of the
#      release key verifies under that key, so the signer is read from the
#      status lines of that one verification, and only when it succeeded.
#
#   3. Master cosignature — if INTERGENOS_GPG_MASTER_KEY_ID is set (the master
#      key's long key id or full fingerprint), assert a good signature made by
#      that master key itself, not by a subkey, and one by another key
#      (release-grade build). Unset, S1-only is acceptable (routine build).
#
# Wired into:
#   - End of scripts/sign-release.sh "Next: ... Verify with:" block (manual
#     operator verification step)
#   - Pre-ISO-build gate before build-iso.sh embeds these files
#
# Usage:
#   bash scripts/check-manifest-signature.sh \
#        <manifest.txt> <manifest.txt.sig> <release-key.asc>
#
# Exit codes:
#   0  — every check that ran passed; a check that did not run (the master
#        cosignature check without INTERGENOS_GPG_MASTER_KEY_ID) is named
#        NOT RUN in the summary, with its reason
#   1  — at least one check failed (specific failure printed to stderr)
#   2  — usage error / file not found

set -euo pipefail

usage() {
    sed -n '2,33p' "$0" >&2
    exit 2
}

if [ "$#" -ne 3 ]; then
    usage
fi

MANIFEST="$1"
SIG="$2"
KEY="$3"

[ -f "$MANIFEST" ] || { echo "ERROR: manifest not found: $MANIFEST" >&2; exit 2; }
[ -f "$SIG" ]      || { echo "ERROR: signature not found: $SIG" >&2; exit 2; }
[ -f "$KEY" ]      || { echo "ERROR: release-key not found: $KEY" >&2; exit 2; }

FAIL_COUNT=0
# Each check that did not run, with its reason: the summary names it, so it
# never reads as a check that passed.
NOT_RUN=()

echo "=== check-manifest-signature: $MANIFEST ==="

# ---- check 1: format ----
echo ""
echo "[1/3] manifest format"
fmt_errors=()
grep -q '^# InterGenOS archive integrity manifest$' "$MANIFEST" \
    || fmt_errors+=("missing 'InterGenOS archive integrity manifest' header line")
grep -q '^# Build: '            "$MANIFEST" || fmt_errors+=("missing 'Build:' header")
grep -q '^# Built: '             "$MANIFEST" || fmt_errors+=("missing 'Built:' header")
grep -q '^# Built-on: '          "$MANIFEST" || fmt_errors+=("missing 'Built-on:' header")
grep -q '^# Manifest-version: 1$' "$MANIFEST" || fmt_errors+=("missing 'Manifest-version: 1' header")
grep -q '^# End of manifest\.$'  "$MANIFEST" || fmt_errors+=("missing '# End of manifest.' terminator")
sha_count=$(grep -c '^SHA256 ' "$MANIFEST" || true)
if [ "$sha_count" -eq 0 ]; then
    fmt_errors+=("manifest contains zero SHA256 entries")
fi

if [ "${#fmt_errors[@]}" -eq 0 ]; then
    echo "      PASS — header + $sha_count SHA256 entries + terminator OK"
else
    echo "      FAIL:"
    for e in "${fmt_errors[@]}"; do
        echo "        - $e"
    done
    FAIL_COUNT=$((FAIL_COUNT + 1))
fi

# ---- check 2: signature ----
# The release subkey S1, by its full fingerprint: the manifest passes only with
# one good signature made by it. INTERGENOS_GPG_KEY_ID names another subkey (a
# throwaway key in a test); spaces and a trailing ! are accepted.
RELEASE_SUBKEY_FPR=D7AA641D81ACD690C5AD865E7276E14DD8886BFE
EXPECTED_SIGNER="${INTERGENOS_GPG_KEY_ID:-$RELEASE_SUBKEY_FPR}"
EXPECTED_SIGNER="${EXPECTED_SIGNER//[[:space:]]/}"
EXPECTED_SIGNER="${EXPECTED_SIGNER%!}"
EXPECTED_SIGNER="${EXPECTED_SIGNER^^}"
echo ""
echo "[2/3] signature verifies against embedded release-key"
# Verify using a clean ephemeral keyring loaded ONLY with the embedded key,
# matching what the install-time verifier will do (no operator-keychain
# pollution). Tmp dir is auto-cleaned on exit.
TMP_GNUPG=$(mktemp -d -t igos-mfst-XXXXXX)
trap 'rm -rf "$TMP_GNUPG"' EXIT
chmod 700 "$TMP_GNUPG"

# The status lines of the one verification below, kept only when that run
# completed successfully: check 2 reads its signers from them and check 3
# counts from them. A run that failed leaves them empty, whatever it printed.
status=""
status_complete=0
if ! gpg --homedir "$TMP_GNUPG" --no-default-keyring --batch --quiet --import "$KEY" 2>&1; then
    echo "      FAIL: could not import release-key from $KEY"
    FAIL_COUNT=$((FAIL_COUNT + 1))
elif verified=$(gpg --homedir "$TMP_GNUPG" --no-default-keyring --batch --status-fd 1 \
                    --verify "$SIG" "$MANIFEST" 2>"$TMP_GNUPG/verify.err"); then
    status="$verified"
    status_complete=1
    # A good signature by ANY signing subkey of the release key verifies under
    # the embedded key, so the signer is read from the signature itself: one
    # signature, good, made by the release subkey (not by the primary key).
    # Each good signature's signer as "<signing fingerprint> <its primary's>"
    # from its VALIDSIG line, counted only after its own GOODSIG.
    nsig=$(printf '%s\n' "$status" | awk '$1 == "[GNUPG:]" && $2 == "NEWSIG" {n++} END {print n + 0}')
    signers=$(printf '%s\n' "$status" | awk '
        $1 != "[GNUPG:]" { next }
        $2 == "NEWSIG" { good = 0; next }
        $2 ~ /^(GOODSIG|EXPSIG|EXPKEYSIG|REVKEYSIG|BADSIG|ERRSIG)$/ { good = ($2 == "GOODSIG"); next }
        $2 == "VALIDSIG" { if (good) print toupper($3), toupper($NF); good = 0 }')
    read_signers=$(printf '%s\n' "$signers" | awk 'NF {printf "%s%s", sep, $1; sep = ", "}')
    signer=$(printf '%s\n' "$signers" | awk 'NF {print $1; exit}')
    primary=$(printf '%s\n' "$signers" | awk 'NF {print $2; exit}')
    if [[ ! "$EXPECTED_SIGNER" =~ ^[0-9A-F]{40}$ ]]; then
        echo "      FAIL: INTERGENOS_GPG_KEY_ID is not a full fingerprint: '${INTERGENOS_GPG_KEY_ID:-}'"
        echo "        (expected the release subkey's 40 hex digits)"
        FAIL_COUNT=$((FAIL_COUNT + 1))
    elif [ "$nsig" -ne 1 ]; then
        echo "      FAIL: the signature file holds $nsig signatures (good ones by: ${read_signers:-none});"
        echo "        one, by the release subkey $EXPECTED_SIGNER, is required"
        FAIL_COUNT=$((FAIL_COUNT + 1))
    elif [ "$signer" != "$EXPECTED_SIGNER" ] || [ "$primary" = "$signer" ]; then
        echo "      FAIL: the signature was made by ${signer:-no key gpg could check}, not by the release subkey $EXPECTED_SIGNER"
        FAIL_COUNT=$((FAIL_COUNT + 1))
    else
        echo "      PASS — signature verifies under the embedded release-key, one signature, signed by the release subkey $signer (read from the signature)"
    fi
else
    verify_rc=$?
    echo "      FAIL: signature verification failed (gpg exit $verify_rc):"
    sed 's/^/        /' "$TMP_GNUPG/verify.err"
    FAIL_COUNT=$((FAIL_COUNT + 1))
fi

# ---- check 3: master cosignature (release-grade builds only) ----
echo ""
echo "[3/3] master cosignature presence"
if [ -n "${INTERGENOS_GPG_MASTER_KEY_ID:-}" ]; then
    # The variable names the master key by its long key id (16 hex digits) or
    # its full fingerprint (40, or 64 for a v5 or v6 key), in either case,
    # with or without spaces and a leading 0x. Anything else names no key.
    master_spec="${INTERGENOS_GPG_MASTER_KEY_ID//[[:space:]]/}"
    master_spec="${master_spec^^}"
    master_spec="${master_spec#0X}"
    # Whether a fingerprint is the key the variable names: a long key id is a
    # v4 fingerprint's last 16 hex digits and a v5 or v6 fingerprint's first 16.
    names_master() {
        case "${#master_spec}:${#1}" in
            16:64) [ "${1:0:16}" = "$master_spec" ] ;;
            16:*)  [ "${1: -16}" = "$master_spec" ] ;;
            *)     [ "$1" = "$master_spec" ] ;;
        esac
    }
    if ! [[ "$master_spec" =~ ^([0-9A-F]{16}|[0-9A-F]{40}|[0-9A-F]{64})$ ]]; then
        echo "      FAIL: INTERGENOS_GPG_MASTER_KEY_ID names no key: '$INTERGENOS_GPG_MASTER_KEY_ID'"
        echo "        (expected the master key's long key id, 16 hex digits, or its full fingerprint)"
        FAIL_COUNT=$((FAIL_COUNT + 1))
    elif [ "$status_complete" -ne 1 ]; then
        echo "      FAIL: INTERGENOS_GPG_MASTER_KEY_ID is set but the signature's verification did not succeed in check 2,"
        echo "        so no signature was counted"
        FAIL_COUNT=$((FAIL_COUNT + 1))
    else
        # Each good signature's signer, as "<signing key fingerprint> <its
        # primary key fingerprint>" from its VALIDSIG line in check 2's status
        # lines: the one verification, read only when it succeeded. A VALIDSIG
        # counts only after its own signature's GOODSIG (an expired signature,
        # or one by an expired or revoked key, does not), and NEWSIG starts
        # each signature afresh.
        signers=$(printf '%s\n' "$status" \
                  | awk '$1 != "[GNUPG:]" { next }
                         $2 == "NEWSIG" { good = 0; next }
                         $2 ~ /^(GOODSIG|EXPSIG|EXPKEYSIG|REVKEYSIG|BADSIG|ERRSIG)$/ { good = ($2 == "GOODSIG"); next }
                         $2 == "VALIDSIG" { if (good) print toupper($3), toupper(NF >= 12 ? $12 : $3); good = 0 }')
        # The master's own signature is one its primary key made. The release
        # signing keys are subkeys of the master, so a signature by one of them
        # names the master as its primary and is not the master's cosignature.
        master_fpr=""
        signer_list=""
        while read -r sfpr pfpr; do
            [ -n "$sfpr" ] || continue
            if [ "$sfpr" = "$pfpr" ]; then
                signer_list+="${signer_list:+, }$sfpr"
                if names_master "$sfpr"; then
                    master_fpr="$sfpr"
                fi
            else
                signer_list+="${signer_list:+, }$sfpr (a subkey of $pfpr)"
            fi
        done <<<"$signers"
        other_fprs=()
        if [ -n "$master_fpr" ]; then
            while read -r sfpr pfpr; do
                if [ -n "$sfpr" ] && [ "$sfpr" != "$master_fpr" ]; then
                    other_fprs+=("$sfpr")
                fi
            done <<<"$signers"
        fi
        if [ -z "$master_fpr" ]; then
            echo "      FAIL: no good signature by the master key $master_spec that INTERGENOS_GPG_MASTER_KEY_ID names"
            echo "        good signatures by: ${signer_list:-none}"
            FAIL_COUNT=$((FAIL_COUNT + 1))
        elif [ "${#other_fprs[@]}" -eq 0 ]; then
            echo "      FAIL: the master key $master_fpr is the only signer"
            echo "        (expected the master's signature and another key's, master + S1, for a release-grade build)"
            FAIL_COUNT=$((FAIL_COUNT + 1))
        else
            echo "      PASS — a good signature by the master key $master_fpr and by ${other_fprs[*]} (release-grade)"
        fi
    fi
else
    echo "      NOT RUN — INTERGENOS_GPG_MASTER_KEY_ID unset; routine S1-only signature"
    echo "        (set the env var to require master cosignature for release-grade builds)"
    NOT_RUN+=("[3/3] master cosignature presence — INTERGENOS_GPG_MASTER_KEY_ID unset; routine S1-only signature, its cosignature not checked")
fi

echo ""
echo "=== summary ==="
for check in "${NOT_RUN[@]}"; do
    echo "  NOT RUN: $check"
done
if [ "$FAIL_COUNT" -eq 0 ]; then
    if [ "${#NOT_RUN[@]}" -eq 0 ]; then
        echo "  ALL CHECKS PASS — manifest bundle is safe to embed in ISO."
    else
        echo "  $((3 - ${#NOT_RUN[@]})) OF 3 CHECKS RUN AND PASS; ${#NOT_RUN[@]} NOT RUN (named above) — the bundle passes the checks that ran."
    fi
    exit 0
else
    echo "  $FAIL_COUNT CHECK(S) FAILED — do NOT embed this manifest bundle."
    exit 1
fi
