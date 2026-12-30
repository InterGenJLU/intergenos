#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
# publish-repo.sh — Publish binary repository to repo.intergenos.org
#
# E1.B.7 publish orchestrator. Wraps pkm.repo.generate_index() +
# sign_index() library functions and rsyncs to the remote repo.
#
# Usage:
#   scripts/publish-repo.sh --iso-sha256 /abs/release.iso.sha256 \
#       --wiki-switching-page /abs/wiki/src/start-here/switching.md
#   scripts/publish-repo.sh --dry-run --iso-sha256 /abs/release.iso.sha256 \
#       --wiki-switching-page /abs/wiki/src/start-here/switching.md
#   scripts/publish-repo.sh --archive-dir /path/to/ --gpg-key S2 \
#       --iso-sha256 /abs/release.iso.sha256 \
#       --wiki-switching-page /abs/wiki/src/start-here/switching.md
#
# Environment overrides:
#   PUBLISH_REMOTE_USER       (default: intergenos)
#   PUBLISH_REMOTE_HOST       (default: origin.intergenstudios.com)
#   PUBLISH_REMOTE_PORT       (default: 2200 — the VPS sshd port, not 22)
#   PUBLISH_REMOTE_PATH       (default: /home/intergenos/repo/x86_64)
#   PUBLISH_SOURCES_DIR       (default: build/sources-archives — where
#                              build-source-archives.py emits .igos.src.tar.gz
#                              corresponding-source archives for each package)
#   PUBLISH_PUBLIC_URL        (default: https://repo.intergenos.org/x86_64 — the
#                              address at which clients find PUBLISH_REMOTE_PATH)
#   PUBLISH_PUBLIC_WAIT       (default: 30 — seconds without a connection, or
#                              below 10 KB/s, after which a fetch from it fails)
#
# Prerequisites:
#   - Packages built and archived at /var/lib/igos/archives/
#   - SSH key auth to origin.intergenstudios.com configured
#   - NK#1 (or NK#2) release key available to GPG
#   - Source archives generated via scripts/build-source-archives.py
#     (the source-availability commitment in SOURCES.md §6d depends on
#     these landing in <host>/x86_64/current/sources/ alongside the binaries)
set -e -o pipefail

ORIGINAL_ARGS=("$@")
SCRIPT_PATH=$(readlink -f "$0")
REPO_ROOT="${IGOS_REPO_ROOT:-$(cd "$(dirname "$SCRIPT_PATH")/.." && pwd)}"

ARCHIVE_DIR="/var/lib/igos/archives"
SOURCES_DIR="${PUBLISH_SOURCES_DIR:-build/sources-archives}"
REMOTE_USER="${PUBLISH_REMOTE_USER:-intergenos}"
REMOTE_HOST="${PUBLISH_REMOTE_HOST:-origin.intergenstudios.com}"
REMOTE_PORT="${PUBLISH_REMOTE_PORT:-2200}"
REMOTE_PATH="${PUBLISH_REMOTE_PATH:-/home/intergenos/repo/x86_64}"
PUBLIC_URL="${PUBLISH_PUBLIC_URL:-https://repo.intergenos.org/x86_64}"
PUBLIC_WAIT="${PUBLISH_PUBLIC_WAIT:-30}"
GPG_KEY="NK1"
DRY_RUN=false
SKIP_SOURCES=false
SKIP_TRANSPARENCY=false
SKIP_SIGN=false
CHROOT_MANIFEST=""
ISO_SHA256_FILE=""
WIKI_SWITCHING_PAGE=""
SIGN_APPROVAL_FILE="${PUBLISH_SIGN_APPROVAL_FILE:-}"
SIGN_HOLD_TIMEOUT="${PUBLISH_SIGN_HOLD_TIMEOUT:-1800}"
CORRECTIVE_RECORD=""
CORRECTIVE_SERVED_INDEX=""
LIVE_INDEX_SHA=""
LIVE_INDEX_WAS_PRESENT=false

# Retention: how many archived snapshots to keep under _previous/ after a
# promote. The promote moves the outgoing current/ target into _previous/;
# without a prune those accumulate forever. Each generation costs roughly a
# full source tree (~24 G) once its hardlinks stop being shared, which is how
# a 150 G volume reached 78% used with only two live publishes on it
# (2026-07-24). 1 = keep exactly one rollback generation.
KEEP_PREVIOUS="${PUBLISH_KEEP_PREVIOUS:-1}"

# Capacity gate: refuse to start a publish that would land the remote below
# this free-space percentage. The scheduled cPanel backup refuses to run under
# its own MIN_FREE_SPACE (25% as configured), so a publish that silently eats
# past it converts into a failed-backup mail days later, far from its cause.
# Fail-closed by design; --accept-capacity-risk is the explicit override.
MIN_FREE_PCT="${PUBLISH_MIN_FREE_PCT:-25}"
ACCEPT_CAPACITY_RISK=false

# Transparency log substrate (L-024). Each publish appends a structured
# commit to this git repo containing the signed-index sha256, size, and
# signer fingerprint. Git provides the append-only property assuming the
# remote master branch is configured for force-push protection. The
# audit row L-024 proposed git-repo-as-append-only-log as the minimum
# viable implementation; Sigstore Rekor v2 integration is queued as
# v1.1 enhancement (second attestation target, not a replacement).
TRANSPARENCY_GIT_REMOTE="${PUBLISH_TRANSPARENCY_REMOTE:-git@github.com:InterGenJLU/intergenos-mirror-backup.git}"
TRANSPARENCY_LOCAL="${PUBLISH_TRANSPARENCY_LOCAL:-$HOME/.intergenos-transparency-log}"

# Release key fingerprints
declare -A GPG_KEY_FPS
GPG_KEY_FPS[NK1]="D7AA641D81ACD690C5AD865E7276E14DD8886BFE"
GPG_KEY_FPS[NK2]="81DD223F9BA9B3F2AFBFFC5AFA24B042975F775E"
GPG_KEY_FPS[S1]="D7AA641D81ACD690C5AD865E7276E14DD8886BFE"
GPG_KEY_FPS[S2]="81DD223F9BA9B3F2AFBFFC5AFA24B042975F775E"

usage() {
    cat <<EOF
Usage: $0 [--dry-run] [--archive-dir DIR] [--gpg-key NK1|NK2] [--skip-sources]
          --iso-sha256 FILE --wiki-switching-page FILE

  --dry-run        Show what would be uploaded; don't actually publish. Generates
                   the index locally for preview but SIGNS NOTHING and uploads
                   nothing — it never invokes the Nitrokey (no PIN/touch).
  --archive-dir    Override binary archive directory (default: $ARCHIVE_DIR).
  --gpg-key        Sign with NK1 (primary) or NK2 (backup). Default: NK1.
  --skip-sources   Skip source upload and the correspondence preflight.
                   The local sources directory must still exist, and the
                   written index must still carry at least one source hash.
                   The source read-back gate applies to every publish.
  --skip-transparency
                   Emergency override — publish without appending to the
                   transparency-log git repo. Use only when the log
                   substrate is genuinely unavailable; defaults to
                   fail-closed so every published index is recorded in
                   the append-only public log (L-024).
  --skip-sign      Resume an interrupted publish: skip index generation +
                   signing and REUSE the existing signed InterGenOS.db +
                   .sig in the archive dir (verified before upload). For
                   recovering from a post-sign failure (rsync, the check
                   of the new snapshot, promote) WITHOUT re-doing the
                   Nitrokey ceremony.
  --keep-previous N
                   Archived snapshots to retain under _previous/ after the
                   promote (default: $KEEP_PREVIOUS). Older ones are pruned.
                   0 disables retention entirely; the live current/ target is
                   never touched by the prune.
  --accept-capacity-risk
                   Proceed even when the projected post-publish free space
                   falls below ${MIN_FREE_PCT}% on the remote. Without this the
                   capacity preflight fails closed — publishing past the
                   backup threshold surfaces days later as a failed backup.
  --chroot-manifest FILE
                   REQUIRED for a signing publish. sha256sum output taken
                   inside the build chroot's archive dir — the corpus gate
                   proves every staged archive byte-identical to the built
                   corpus, both directions, before the index is generated
                   (decided 2026-08-21: staging derives from the evaluated
                   corpus; the persistent-staging overlay is retired). No
                   bypass exists. --skip-sign resumes reuse the already-
                   gated index and skip the re-check.
  --iso-sha256 FILE
                   The release image's sha256sum file. Required when a new
                   index is generated; the document-claims gate binds the
                   README download block to these exact release bytes.
  --wiki-switching-page FILE
                   The rendered-source Markdown page that names packages in
                   its switching guide. Required when a new index is
                   generated; every named package must exist in that index.
  --sign-approval-file FILE
                   Override the one-use signing approval path printed by the
                   signing hold. The path must be absolute and absent before
                   the hold. Default: a unique file under XDG_RUNTIME_DIR.
  --sign-hold-timeout SECONDS
                   Bounded wait for the explicit word "sign" (default:
                   $SIGN_HOLD_TIMEOUT). Timeout aborts before the key is used.
  --corrective-republish-record FILE
                   Admit a CORRECTIVE republish: staged archives that replace
                   served bytes at the SAME version-release. FILE is an
                   absolute path to record.json (schema 1) with record.json.asc
                   beside it, signed by the release key this publish signs
                   with. The publisher re-derives the same-version set with
                   the advancement gate's own rule and refuses unless the
                   record names exactly that set with the served and
                   replacement archive digests and the served index digest;
                   after index generation the generated rows must carry the
                   replacement digests; the record and its signature are
                   appended to the transparency-log entry. Refused together
                   with --skip-sign. Without this option the advancement gate
                   refuses exactly as before.
EOF
    exit 1
}

while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run)         DRY_RUN=true; shift ;;
        --archive-dir)     ARCHIVE_DIR="$2"; shift 2 ;;
        --gpg-key)         GPG_KEY="$2"; shift 2 ;;
        --skip-sources)    SKIP_SOURCES=true; shift ;;
        --skip-transparency) SKIP_TRANSPARENCY=true; shift ;;
        --skip-sign)       SKIP_SIGN=true; shift ;;
        --keep-previous)   KEEP_PREVIOUS="$2"; shift 2 ;;
        --accept-capacity-risk) ACCEPT_CAPACITY_RISK=true; shift ;;
        --chroot-manifest) CHROOT_MANIFEST="$2"; shift 2 ;;
        --iso-sha256)      ISO_SHA256_FILE="$2"; shift 2 ;;
        --wiki-switching-page) WIKI_SWITCHING_PAGE="$2"; shift 2 ;;
        --sign-approval-file) SIGN_APPROVAL_FILE="$2"; shift 2 ;;
        --sign-hold-timeout) SIGN_HOLD_TIMEOUT="$2"; shift 2 ;;
        --corrective-republish-record) CORRECTIVE_RECORD="$2"; shift 2 ;;
        -h|--help)         usage ;;
        *) echo "Unknown option: $1"; usage ;;
    esac
done

if ! [[ "$SIGN_HOLD_TIMEOUT" =~ ^[1-9][0-9]*$ ]]; then
    echo "ERROR: --sign-hold-timeout must be a positive whole number of seconds." >&2
    exit 1
fi
if [ -n "$SIGN_APPROVAL_FILE" ] && [[ "$SIGN_APPROVAL_FILE" != /* ]]; then
    echo "ERROR: --sign-approval-file must be an absolute path." >&2
    exit 1
fi
if [ -n "$CORRECTIVE_RECORD" ]; then
    if [ "$SKIP_SIGN" = true ]; then
        echo "ERROR: --corrective-republish-record cannot be combined with --skip-sign:" >&2
        echo "  a corrective republish must generate and sign its index in the same run." >&2
        exit 1
    fi
    if [[ "$CORRECTIVE_RECORD" != /* ]]; then
        echo "ERROR: --corrective-republish-record must be an absolute path." >&2
        exit 1
    fi
    if [ ! -f "$CORRECTIVE_RECORD" ] || [ ! -f "${CORRECTIVE_RECORD}.asc" ]; then
        echo "ERROR: --corrective-republish-record needs both $CORRECTIVE_RECORD and ${CORRECTIVE_RECORD}.asc." >&2
        exit 1
    fi
fi
if [ "$SKIP_SIGN" != true ]; then
    if [ -z "$ISO_SHA256_FILE" ] || [ -z "$WIKI_SWITCHING_PAGE" ]; then
        echo "ERROR: --iso-sha256 and --wiki-switching-page are required when generating a new index." >&2
        echo "  The publication-time document gate cannot verify omitted inputs." >&2
        exit 1
    fi
    if [[ "$ISO_SHA256_FILE" != /* ]] || [[ "$WIKI_SWITCHING_PAGE" != /* ]]; then
        echo "ERROR: --iso-sha256 and --wiki-switching-page must be absolute paths." >&2
        exit 1
    fi
fi

# The new snapshot is fetched from the public address before clients are
# switched to it. What that needs is checked here, before anything is signed.
if [[ "$PUBLIC_URL" != https://* ]]; then
    echo "ERROR: PUBLISH_PUBLIC_URL must be an https address: $PUBLIC_URL" >&2
    exit 1
fi
if ! [[ "$PUBLIC_WAIT" =~ ^[1-9][0-9]*$ ]]; then
    echo "ERROR: PUBLISH_PUBLIC_WAIT must be a positive whole number of seconds." >&2
    exit 1
fi
if ! command -v curl >/dev/null; then
    echo "ERROR: curl is missing; the new snapshot could not be checked before the switch." >&2
    exit 1
fi

# print_resume_command [option to add]
print_resume_command() {
    echo "  Reuse the same environment variables and start from $PWD."
    printf '  Resume command:'
    printf ' %q' "$SCRIPT_PATH" "${ORIGINAL_ARGS[@]}" "$@"
    printf '\n'
}

abort_before_sign() {
    local status="$1"
    shift
    echo "ERROR: $*" >&2
    echo "  The archive staging directory and generated index were left intact." >&2
    print_resume_command >&2
    exit "$status"
}

if [ ! -d "$ARCHIVE_DIR" ]; then
    echo "ERROR: Archive directory does not exist: $ARCHIVE_DIR" >&2
    exit 1
fi

GPG_FP="${GPG_KEY_FPS[$GPG_KEY]}"
if [ -z "$GPG_FP" ]; then
    echo "ERROR: Unknown GPG key: $GPG_KEY (valid: NK1, NK2)" >&2
    exit 1
fi

# MEASURED 2026-08-24: the previous form was
#   COUNT=$(ls "$ARCHIVE_DIR"/*.igos.tar.gz 2>/dev/null | wc -l)
# and under `set -e -o pipefail` a directory with no archives made `ls` fail,
# which failed the pipeline, which exited this script with code 2 having
# printed NOTHING AT ALL — not the banner, not the archive dir, not a reason.
# A publisher that dies silently on its most ordinary misconfiguration is the
# failure mode this project exists to remove. `find` reports an empty directory
# as zero rather than as an error, so the script reaches the check below and
# says what is wrong.
COUNT=$(find "$ARCHIVE_DIR" -maxdepth 1 -type f -name '*.igos.tar.gz' | wc -l)

echo "=== InterGenOS Repository Publish ==="
echo "Archive dir: $ARCHIVE_DIR"
echo "Packages:    $COUNT .igos.tar.gz files"
echo "GPG key:     $GPG_KEY ($GPG_FP)"
echo "Remote:      $REMOTE_USER@$REMOTE_HOST:$REMOTE_PATH"

# Publishing nothing is not publishing. An empty archive directory means the
# build did not land where this script was told to look, and continuing would
# regenerate an index over zero packages and offer to sign it.
if [ "$COUNT" -eq 0 ]; then
    echo "ERROR: no .igos.tar.gz archives found in $ARCHIVE_DIR." >&2
    echo "  There is nothing to publish. Point --archive-dir at the build's" >&2
    echo "  archive directory, or build the packages first." >&2
    exit 1
fi
echo ""

# Release-validation gate (fail-closed, no bypass): a signing publish is a
# RELEASE reaching users, and a release is not published until the
# installed-system gate tier has been run green against this candidate on a
# real installed machine. R001.1 reached users with its composition properties
# broken and every unit test green, because nothing required that tier to have
# run. A missing record is NOT VALIDATED — never validated by absence.
#
# --dry-run and --skip-sign are exempt for the same reason they are exempt from
# the corpus gate below: neither publishes new signed bytes to users.
if [ "$SKIP_SIGN" != true ] && [ "$DRY_RUN" != true ]; then
    RELVAL_REPO="${IGOS_REPO_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
    RELVAL_SCRIPT="$RELVAL_REPO/scripts/check-release-validation.py"
    RELVAL_RECIPE="$RELVAL_REPO/packages/ai/intergen/package.yml"
    echo "Running release-validation gate..."
    if [ ! -f "$RELVAL_SCRIPT" ]; then
        echo "ERROR: $RELVAL_SCRIPT is absent; the release-validation gate cannot run." >&2
        echo "  A publish that skipped it is indistinguishable from one that passed it." >&2
        exit 1
    fi
    if [ -z "${RELEASE_VALIDATION_RECORD:-}" ]; then
        echo "ERROR: RELEASE_VALIDATION_RECORD is not set." >&2
        echo "  This release candidate has no installed-system gate run recorded" >&2
        echo "  against it. Produce one on a real installed machine with" >&2
        echo "  scripts/run-installed-gates.py and point RELEASE_VALIDATION_RECORD" >&2
        echo "  at the record directory. A missing record is NOT VALIDATED." >&2
        exit 1
    fi
    RELVAL_RELEASE=$(sed -n 's/^release:[[:space:]]*\([0-9][0-9]*\).*/\1/p' "$RELVAL_RECIPE" | head -1)
    RELVAL_HASH=$(sed -n 's/^content_hash:[[:space:]]*\([0-9a-f][0-9a-f]*\).*/\1/p' "$RELVAL_RECIPE" | head -1)
    if [ -z "$RELVAL_RELEASE" ] || [ -z "$RELVAL_HASH" ]; then
        echo "ERROR: could not read the candidate identity from $RELVAL_RECIPE." >&2
        echo "  Without a candidate identity a record cannot be matched to anything." >&2
        exit 1
    fi
    if ! python3 "$RELVAL_SCRIPT" --record "$RELEASE_VALIDATION_RECORD" \
            --candidate-release "$RELVAL_RELEASE" \
            --candidate-content-hash "$RELVAL_HASH"; then
        echo "ERROR: release-validation gate refused (see above)." >&2
        echo "  Refusing to publish an unvalidated release to the mirror." >&2
        exit 1
    fi
    echo "Release-validation gate passed."
fi

# Preflight checks — fail-fast before expensive operations
echo "[preflight] Checking SSH connectivity..."
ssh -p "$REMOTE_PORT" -o BatchMode=yes -o ConnectTimeout=10 \
    "${REMOTE_USER}@${REMOTE_HOST}" true \
    || { echo "ERROR: SSH auth to ${REMOTE_USER}@${REMOTE_HOST}:${REMOTE_PORT} failed" >&2; exit 1; }
echo "  OK — SSH reachable"

# ---------------------------------------------------------------------------
# Remote snapshot layout — resolved ONCE, consumed by both the capacity
# preflight below and the --link-dest hardlink sources at upload time.
#
# Every published snapshot on the remote is a hardlink farm: current/, the
# archived generations under _previous/, and any staging dir left behind by an
# interrupted run all hold the same archive bytes. rsync accepts up to 20
# --link-dest directories and takes the first match, so feeding it every
# snapshot — not just current/ — means an archive already anywhere on that
# volume is hardlinked instead of re-sent.
#
# This is not a micro-optimisation. On 2026-07-24 the live current/sources
# held 5 archives while a _previous/ generation on the SAME disk held 1,229,
# and a current/-only --link-dest re-sent ~24 G that was already there.
# ---------------------------------------------------------------------------
echo "[preflight] Resolving remote snapshot layout..."
REMOTE_LAYOUT=$(ssh -p "$REMOTE_PORT" -o BatchMode=yes "${REMOTE_USER}@${REMOTE_HOST}" \
    bash -s -- "$REMOTE_PATH" <<'SSHEOF' || true
LIVE="$1"
if [ -L "$LIVE/current" ]; then readlink -f "$LIVE/current" 2>/dev/null || true; fi
for d in "$LIVE"/_previous/*/ "$LIVE"/_staging-*/; do
    [ -d "$d" ] && printf '%s\n' "${d%/}"
done 2>/dev/null || true
SSHEOF
)

# Deduplicate, preserving order: current/ first (most likely to match), then
# the archived + leftover snapshots. Cap at 20 (rsync's --link-dest limit).
LINK_DEST_CANDS=()
declare -A _seen_cand=()
while IFS= read -r _cand; do
    [ -n "$_cand" ] || continue
    [ -n "${_seen_cand[$_cand]:-}" ] && continue
    _seen_cand[$_cand]=1
    [ ${#LINK_DEST_CANDS[@]} -ge 20 ] && continue
    LINK_DEST_CANDS+=("$_cand")
done <<< "$REMOTE_LAYOUT"
echo "  OK — ${#LINK_DEST_CANDS[@]} snapshot(s) available as hardlink sources"

# ---------------------------------------------------------------------------
# Capacity preflight (fail-closed) — turns "check the disk first" from a
# runbook instruction a human may skip into a gate the tool enforces.
#
# Projection method: a local archive is assumed to hardlink (cost 0) when a
# file of the SAME BASENAME AND SIZE already exists in some snapshot; anything
# else is counted as a full transfer. This is an ESTIMATE — rsync matches on
# content under --checksum, so a same-name/same-size but byte-different
# archive is counted as free here when it will actually transfer. The
# estimate is therefore a LOWER bound on bytes moved, and it is stated as
# such rather than presented as exact. It reliably catches the failure mode
# that matters (a snapshot missing whole archives → full re-upload), which is
# what put the volume under its backup threshold.
# ---------------------------------------------------------------------------
echo "[preflight] Projecting post-publish remote capacity..."
_CAP_INV=$(mktemp); _CAP_DF=$(mktemp)
trap 'rm -f "$_CAP_INV" "$_CAP_DF"' EXIT
{
    ssh -p "$REMOTE_PORT" -o BatchMode=yes "${REMOTE_USER}@${REMOTE_HOST}" \
        bash -s -- "$REMOTE_PATH" "${LINK_DEST_CANDS[@]}" <<'SSHEOF' > "$_CAP_INV"
LIVE="$1"; shift
df -Pk "$LIVE" | tail -1 | awk '{print "DF\t" $2 "\t" $4}'
for d in "$@"; do
    [ -d "$d" ] && find "$d" -maxdepth 2 -type f -printf 'F\t%f\t%s\n' 2>/dev/null
done
SSHEOF
} || { echo "ERROR: capacity preflight could not read remote state" >&2; exit 1; }

_CAP_RC=0
python3 - "$_CAP_INV" "$ARCHIVE_DIR" "$SOURCES_DIR" "$MIN_FREE_PCT" "$SKIP_SOURCES" <<'PYEOF' || _CAP_RC=$?
import os, sys

inv_path, archive_dir, sources_dir, min_free_pct, skip_sources = sys.argv[1:6]
min_free_pct = float(min_free_pct)
skip_sources = (skip_sources == "true")

total_kb = avail_kb = 0
have = set()                      # (basename, size) already on the remote volume
with open(inv_path) as fh:
    for line in fh:
        parts = line.rstrip("\n").split("\t")
        if parts[0] == "DF" and len(parts) == 3:
            total_kb, avail_kb = int(parts[1]), int(parts[2])
        elif parts[0] == "F" and len(parts) == 3:
            have.add((parts[1], int(parts[2])))

if not total_kb:
    print("  ERROR: could not read remote df", file=sys.stderr)
    sys.exit(2)

def local_files():
    yield from (os.path.join(archive_dir, f) for f in os.listdir(archive_dir)
                if f.endswith(".igos.tar.gz"))
    if not skip_sources and os.path.isdir(sources_dir):
        yield from (os.path.join(sources_dir, f) for f in os.listdir(sources_dir)
                    if f.endswith(".igos.src.tar.gz"))

xfer = linked = 0
for path in local_files():
    try:
        size = os.path.getsize(path)
    except OSError:
        continue
    if (os.path.basename(path), size) in have:
        linked += size
    else:
        xfer += size

G = 1024 ** 3
avail_b = avail_kb * 1024
total_b = total_kb * 1024
post_b = avail_b - xfer
post_pct = (post_b / total_b) * 100 if total_b else 0.0

print(f"  hardlinkable: {linked/G:6.1f} G   projected transfer: {xfer/G:6.1f} G (lower bound)")
print(f"  remote free:  {avail_b/G:6.1f} G → {post_b/G:6.1f} G post-publish "
      f"({post_pct:.1f}% of {total_b/G:.0f} G)")

if post_b < 0:
    print("  PROJECTION: publish would EXHAUST the remote volume", file=sys.stderr)
    sys.exit(1)
if post_pct < min_free_pct:
    print(f"  PROJECTION: {post_pct:.1f}% free < {min_free_pct:.0f}% threshold",
          file=sys.stderr)
    sys.exit(1)
print(f"  OK — projected {post_pct:.1f}% free clears the {min_free_pct:.0f}% threshold")
PYEOF

if [ "$_CAP_RC" -ne 0 ]; then
    if [ "$ACCEPT_CAPACITY_RISK" = true ]; then
        echo "  OVERRIDE — --accept-capacity-risk set; proceeding past the capacity gate." >&2
    else
        echo "  HALT — projected free space lands below ${MIN_FREE_PCT}% (or could not be" >&2
        echo "         measured). Reclaim space (prune _previous/, remove stale _staging-*" >&2
        echo "         dirs) or re-run with --accept-capacity-risk to proceed anyway." >&2
        exit 1
    fi
fi
rm -f "$_CAP_INV" "$_CAP_DF"; trap - EXIT

# Preflight: monotonic version-release gate (fail-closed; turns the
# "did we remember to bump release" assumption into a checked gate).
# A staged package whose bytes DIFFER from the live current/ entry MUST be
# strictly newer in (version, release) than what is live — otherwise a client
# at the live (version,release) will never see it via `pkm upgrade` (the
# comparison is pkm.version.compare: version then release), so the fix is
# silently undeliverable; and a same-(version,release)-different-bytes publish
# is a provenance hazard. The remedy is to bump `release:` and rebuild. This
# gate enforces it with pkm's OWN compare(), so it matches client behavior
# exactly, instead of relying on the operator to remember. Runs BEFORE index
# generation + the signing ceremony so it fails fast and cheap. (Requires the
# index to carry `release` — fixed in pkm/repo.py _parse_pkginfo, the GBC003.3
# finding: previously the index dropped release, so NO same-version update could
# ever reach a client. --skip-sign reuses an already-vetted index → gate skipped.)
if [ "$SKIP_SIGN" != true ]; then
    echo "[preflight] Checking staged packages strictly advance vs live current/..."
    LIVE_INDEX_TMP=$(mktemp)
    if ssh -p "$REMOTE_PORT" -o BatchMode=yes -o ConnectTimeout=10 \
           "${REMOTE_USER}@${REMOTE_HOST}" "cat '${REMOTE_PATH}/current/InterGenOS.db'" \
           > "$LIVE_INDEX_TMP" 2>/dev/null && [ -s "$LIVE_INDEX_TMP" ]; then
        LIVE_INDEX_WAS_PRESENT=true
        LIVE_INDEX_SHA=$(sha256sum "$LIVE_INDEX_TMP" | awk '{print $1}')
        if [ -n "$CORRECTIVE_RECORD" ]; then
            # Corrective republish (decided 2026-09-14): the same-version set is
            # re-derived by scripts/check-corrective-record.py with this gate's
            # own rule and must equal the signed record exactly. The served
            # index is retained for the post-generation row binding below.
            CORRECTIVE_CHECK="$(dirname "$SCRIPT_PATH")/check-corrective-record.py"
            [ -f "$CORRECTIVE_CHECK" ] \
                || { rm -f "$LIVE_INDEX_TMP"; echo "ERROR: corrective-record gate is absent: $CORRECTIVE_CHECK" >&2; exit 1; }
            echo "  corrective republish requested: verifying the signed record against the staged set..."
            /usr/bin/python3 "$CORRECTIVE_CHECK" \
                --record "$CORRECTIVE_RECORD" \
                --served-index "$LIVE_INDEX_TMP" \
                --archive-dir "$ARCHIVE_DIR" \
                --fingerprint "$GPG_FP" \
                || { rm -f "$LIVE_INDEX_TMP"; echo "ERROR: the corrective-republish record does not authorize the staged set — nothing was signed or published" >&2; exit 1; }
            CORRECTIVE_SERVED_INDEX=$(mktemp)
            cp "$LIVE_INDEX_TMP" "$CORRECTIVE_SERVED_INDEX"
        else
        python3 - "$ARCHIVE_DIR" "$LIVE_INDEX_TMP" <<'PYGATE' || { rm -f "$LIVE_INDEX_TMP"; echo "ERROR: version-release gate failed — see the diagnostic above" >&2; exit 1; }
import sys, gzip, json, hashlib, tarfile, os
sys.path.insert(0, ".")
from pkm.version import compare, VersionParseError
archive_dir, live_index = sys.argv[1], sys.argv[2]
def cannot_check(detail):
    print(f"ERROR: cannot check staged package advancement: {detail}", file=sys.stderr)
    sys.exit(2)
try:
    with gzip.open(live_index, "rt", encoding="utf-8") as f:
        document = json.load(f)
    live = document.get("packages") if isinstance(document, dict) else None
    if not isinstance(live, dict):
        cannot_check("live index has no packages mapping")
except (OSError, ValueError) as error:
    cannot_check(f"live index is unreadable: {error}")
def pkginfo(tar_path):
    with tarfile.open(tar_path, "r:gz") as t:
        for cand in ("./.PKGINFO", ".PKGINFO"):
            try:
                m = t.getmember(cand)
            except KeyError:
                continue
            handle = t.extractfile(m) if m.isfile() else None
            if handle is None:
                raise ValueError(f"{tar_path}: .PKGINFO is not a readable file")
            kv = {}
            for line in handle.read().decode().splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    kv[k.strip()] = v.strip()
            return kv
    raise ValueError(f"{tar_path}: .PKGINFO is absent")
def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
problems = []
try:
    with os.scandir(archive_dir) as entries:
        archives = sorted(entry.path for entry in entries if entry.name.endswith(".igos.tar.gz"))
except OSError as error:
    cannot_check(f"archive directory is unreadable: {error}")
if not archives:
    print("  NOT RUN — no staged archives to compare")
    sys.exit(0)
compared = new = unchanged = 0
for arc in archives:
    try:
        info = pkginfo(arc)
    except (OSError, ValueError, tarfile.TarError) as error:
        cannot_check(f"{arc}: {error}")
    name, ver, rel = info.get("pkgname"), info.get("pkgver"), info.get("pkgrel")
    if not name or not ver:
        cannot_check(f"{arc}: pkgname or pkgver is absent")
    staged = {"version": ver, "release": rel}
    try:
        compare(staged, staged)
    except VersionParseError as error:
        cannot_check(f"{arc}: {error}")
    if name not in live:
        new += 1
        continue  # brand-new package — nothing live to advance past
    lv = live[name]
    if not isinstance(lv, dict):
        cannot_check(f"live entry for {name} is not a mapping")
    if lv.get("sha256") == sha256(arc):
        unchanged += 1
        continue  # unchanged bytes — no advancement required
    # bytes differ → must be strictly newer than the live (version, release)
    compared += 1
    livev = {"version": lv.get("version"), "release": lv.get("release", 1)}
    try:
        if compare(staged, livev) <= 0:
            problems.append(
                (name,
                 f"{ver}-{rel}",
                 f"{livev['version']}-{livev['release']}"))
    except VersionParseError as e:
        problems.append((name, f"{ver}-{rel}", f"UNPARSEABLE: {e}"))
if problems:
    print("ERROR: changed package(s) do NOT strictly advance version-release vs live current/:", file=sys.stderr)
    for n, staged_vr, live_vr in problems:
        print(f"  {n}: staged {staged_vr} is not newer than live {live_vr} (bytes changed)", file=sys.stderr)
    print("", file=sys.stderr)
    print("  A changed package MUST be strictly newer (version, then release) or clients at the", file=sys.stderr)
    print("  live version-release will never see it via `pkm upgrade`. Bump `release:` in each", file=sys.stderr)
    print("  package.yml, rebuild, re-stage, then re-publish.", file=sys.stderr)
    sys.exit(1)
print(f"  OK — {compared} changed package(s) strictly advance; "
      f"{new} new package(s) have readable identity; {unchanged} unchanged archive(s)")
PYGATE
        fi
    else
        if [ -n "$CORRECTIVE_RECORD" ]; then
            rm -f "$LIVE_INDEX_TMP"
            echo "ERROR: --corrective-republish-record given but no served index is reachable;" >&2
            echo "  a correction binds to served bytes and cannot be verified offline." >&2
            exit 1
        fi
        echo "  (no live current/ index reachable — first publish or offline; advance gate skipped)"
    fi
    rm -f "$LIVE_INDEX_TMP"
fi

# Preflight: binary↔source correspondence gate (fail-closed; decided
# 2026-08-04). Every staged binary archive must have its matching
# <name>-<version>-<release>.igos.src.tar.gz staged beside it, or the package's
# recipe must declare no upstream source (the pure-data class, derived from the
# packages tree at gate time with every exempted name printed). Refusal names
# every shortfall. Runs BEFORE index generation and the signing ceremony so a
# correspondence gap costs seconds, not a ceremony. --skip-sources is the same
# explicit operator escape hatch it is for the sources upload below — with it
# set, this snapshot is knowingly not SOURCES.md-compliant until republished.
if [ "$SKIP_SOURCES" != true ]; then
    echo "[preflight] Checking binary<->source archive correspondence..."
    python3 scripts/check-source-correspondence.py \
        --archive-dir "$ARCHIVE_DIR" \
        --sources-archive-dir "$SOURCES_DIR" \
        --packages-root packages \
        || { echo "ERROR: source-correspondence gate failed — generate the missing" >&2
             echo "       source archives (scripts/build-source-archives.py) and re-run" >&2
             exit 1; }
fi

# Corpus-correspondence gate (decided 2026-08-21, fail-closed, no bypass):
# the staging corpus must be byte-identical to the evaluated build corpus in
# BOTH directions before the index it feeds is generated and signed. Origin:
# the overlay-onto-persistent-staging model silently served pre-rebuild bytes
# for 796 of 842 published components after the first full-rebuild release.
# --skip-sign resumes reuse an index this gate already vetted, so the manifest
# is not re-required there; every signing publish must present one.
if [ "$SKIP_SIGN" != true ] && [ "$DRY_RUN" != true ]; then
    if [ -z "$CHROOT_MANIFEST" ]; then
        echo "ERROR: --chroot-manifest is required for a signing publish." >&2
        echo "  Generate it inside the build chroot's archive dir, e.g.:" >&2
        echo "  ssh <builder>@<build-vm> 'cd /mnt/igos/var/lib/igos/archives && sudo sha256sum *.igos.tar.gz' > /tmp/chroot-archives.sha256" >&2
        exit 1
    fi
    echo "[preflight] Checking staged corpus <-> built corpus byte correspondence..."
    python3 scripts/check-corpus-correspondence.py \
        --staging "$ARCHIVE_DIR" \
        --chroot-manifest "$CHROOT_MANIFEST" \
        || { echo "ERROR: corpus-correspondence gate failed — re-stage from the" >&2
             echo "       evaluated chroot and re-run. There is no bypass." >&2
             exit 1; }
fi

signing_hold() {
    local index_path="$1"
    local archive_count="$2"
    local index_sha index_abs live_now live_now_sha current_arg
    local approval_dir runtime_dir elapsed approval_rc

    index_sha=$(sha256sum "$index_path" | awk '{print $1}')
    index_abs=$(readlink -f "$index_path")
    live_now=$(mktemp)
    current_arg="-"
    if ssh -p "$REMOTE_PORT" -o BatchMode=yes -o ConnectTimeout=10 \
           "${REMOTE_USER}@${REMOTE_HOST}" "cat '${REMOTE_PATH}/current/InterGenOS.db'" \
           > "$live_now" 2>/dev/null && [ -s "$live_now" ]; then
        live_now_sha=$(sha256sum "$live_now" | awk '{print $1}')
        if [ "$LIVE_INDEX_WAS_PRESENT" != true ]; then
            rm -f "$live_now"
            abort_before_sign 1 "the served index appeared after the advancement preflight; restart against the new state"
        fi
        if [ "$live_now_sha" != "$LIVE_INDEX_SHA" ]; then
            rm -f "$live_now"
            abort_before_sign 1 "the served index changed after the advancement preflight; restart against the new state"
        fi
        current_arg="$live_now"
    elif [ "$LIVE_INDEX_WAS_PRESENT" = true ]; then
        rm -f "$live_now"
        abort_before_sign 1 "the served index became unreadable after the advancement preflight"
    fi

    echo ""
    echo "=== SIGNING HOLD ==="
    echo "  Index path: $index_abs"
    echo "  Index sha256: $index_sha"
    python3 - "$index_path" "$current_arg" "$archive_count" <<'PYBRIEF' || {
import gzip
import json
import sys

new_path, current_path, staged_count = sys.argv[1], sys.argv[2], int(sys.argv[3])
with gzip.open(new_path, "rt", encoding="utf-8") as handle:
    new_doc = json.load(handle)
new = new_doc.get("packages")
if not isinstance(new, dict):
    print("ERROR: generated index has no packages mapping", file=sys.stderr)
    raise SystemExit(2)
declared_count = new_doc.get("package_count")
if declared_count != len(new) or len(new) != staged_count:
    print(
        "ERROR: generated index count disagrees with its rows or staged archives: "
        f"declared={declared_count!r} rows={len(new)} staged={staged_count}",
        file=sys.stderr,
    )
    raise SystemExit(2)

current = {}
if current_path != "-":
    with gzip.open(current_path, "rt", encoding="utf-8") as handle:
        current_doc = json.load(handle)
    current = current_doc.get("packages")
    if not isinstance(current, dict):
        print("ERROR: served index has no packages mapping", file=sys.stderr)
        raise SystemExit(2)

def version_release(row):
    if row is None:
        return "absent"
    return f"{row.get('version', 'missing')}-{row.get('release', 1)}"

changed = []
for name in sorted(set(current) | set(new)):
    old_row, new_row = current.get(name), new.get(name)
    old_vr, new_vr = version_release(old_row), version_release(new_row)
    if old_vr != new_vr:
        changed.append((name, old_vr, new_vr))

print(f"  Archive rows indexed: {len(new)}")
print(f"  Release/version rows changed vs served index: {len(changed)}")
for name, old_vr, new_vr in changed:
    print(f"    {name}: {old_vr} -> {new_vr}")
PYBRIEF
        rm -f "$live_now"
        abort_before_sign 1 "the signing brief could not be derived from the generated and served indexes"
    }
    rm -f "$live_now"
    if [ -n "$CORRECTIVE_RECORD" ]; then
        echo "  CORRECTIVE REPUBLISH under signed record: $CORRECTIVE_RECORD"
        echo "    (same-version byte replacements named in the record; already verified twice this run)"
    fi
    echo "  Signing key fingerprint: $GPG_FP"
    echo "  Ceremony: exactly ONE PIN and ONE touch follow after approval."

    if [ -z "$SIGN_APPROVAL_FILE" ]; then
        runtime_dir="${XDG_RUNTIME_DIR:-/run/user/$(/usr/bin/id -u)}"
        SIGN_APPROVAL_FILE="${runtime_dir}/intergenos-publish-sign-${index_sha:0:16}-${BASHPID}.approval"
    fi
    approval_dir=$(dirname "$SIGN_APPROVAL_FILE")
    if [ ! -d "$approval_dir" ]; then
        abort_before_sign 1 "signing approval directory is absent: $approval_dir"
    fi
    if [ -e "$SIGN_APPROVAL_FILE" ] || [ -L "$SIGN_APPROVAL_FILE" ]; then
        abort_before_sign 1 "signing approval path already exists; remove it deliberately before retrying: $SIGN_APPROVAL_FILE"
    fi

    printf "  Approval path: %s\n" "$SIGN_APPROVAL_FILE"
    printf "  Approval command: /usr/bin/printf '%%s\\n' sign | /usr/bin/install -m 600 /dev/stdin %q\n" "$SIGN_APPROVAL_FILE"
    echo "  Waiting up to $SIGN_HOLD_TIMEOUT seconds. Any other content aborts before the key is used."

    elapsed=0
    while [ "$elapsed" -lt "$SIGN_HOLD_TIMEOUT" ]; do
        if [ -e "$SIGN_APPROVAL_FILE" ] || [ -L "$SIGN_APPROVAL_FILE" ]; then
            approval_rc=0
            /usr/bin/python3 - "$SIGN_APPROVAL_FILE" "$(/usr/bin/id -u)" <<'PYAPPROVAL' || approval_rc=$?
import os
import stat
import sys

path, expected_uid = sys.argv[1], int(sys.argv[2])
parent, name = os.path.dirname(path), os.path.basename(path)
flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
try:
    parent_fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY)
    fd = os.open(name, flags, dir_fd=parent_fd)
except OSError as exc:
    print(f"approval file could not be opened without following links: {exc}", file=sys.stderr)
    raise SystemExit(4)
try:
    opened = os.fstat(fd)
    named = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
    safe = (
        stat.S_ISREG(opened.st_mode)
        and (opened.st_dev, opened.st_ino) == (named.st_dev, named.st_ino)
        and opened.st_uid == expected_uid
        and stat.S_IMODE(opened.st_mode) == 0o600
        and opened.st_size <= 64
    )
    if not safe:
        print("approval file failed its regular-file, identity, owner, mode, or size check",
              file=sys.stderr)
        raise SystemExit(4)
    content = os.read(fd, 65)
    named = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
    if (opened.st_dev, opened.st_ino) != (named.st_dev, named.st_ino):
        print("approval path changed while it was being checked", file=sys.stderr)
        raise SystemExit(4)
    os.unlink(name, dir_fd=parent_fd)
finally:
    os.close(fd)
    os.close(parent_fd)
raise SystemExit(0 if content in (b"sign", b"sign\n") else 3)
PYAPPROVAL
            if [ "$approval_rc" -eq 0 ]; then
                echo "  Signing approval received; the one-use response was consumed."
                return 0
            fi
            if [ "$approval_rc" -eq 4 ]; then
                abort_before_sign 3 "the signing approval file was unsafe and was not consumed"
            fi
            abort_before_sign 3 "Signing was not approved: expected exactly one line containing 'sign'"
        fi
        /usr/bin/sleep 1
        elapsed=$((elapsed + 1))
        if [ $((elapsed % 60)) -eq 0 ]; then
            echo "  SIGNING HOLD: still waiting (${elapsed}/${SIGN_HOLD_TIMEOUT} seconds)."
        fi
    done
    abort_before_sign 3 "signing approval timed out after $SIGN_HOLD_TIMEOUT seconds"
}

INDEX_PATH="$ARCHIVE_DIR/InterGenOS.db"
SIG_PATH="${INDEX_PATH}.sig"

report_index_sources() {
    if [ "$SKIP_SOURCES" = true ]; then
        echo "Source upload skipped; index source coverage is still required."
    fi
    python3 - "$1" "$2" <<'PYSOURCES'
import gzip, json, sys
from pathlib import Path

with gzip.open(sys.argv[1], 'rt', encoding='utf-8') as handle:
    packages = json.load(handle)['packages']
without = sorted(name for name, entry in packages.items() if 'source_sha256' not in entry)
with_sources = len(packages) - len(without)
print(f'Source index read-back: {with_sources} with source_sha256; {len(without)} without', flush=True)
print('Packages without source_sha256: ' + (', '.join(without) or 'none'), flush=True)
sources = Path(sys.argv[2]).resolve()
if not sources.is_dir():
    print(f'ERROR: sources directory is missing or not a directory: {sources}', file=sys.stderr)
    sys.exit(1)
if not with_sources:
    print('ERROR: no indexed package carries source_sha256; refusing signing or publication.', file=sys.stderr)
    sys.exit(1)
PYSOURCES
}

if [ "$SKIP_SIGN" = true ]; then
    # Resume: reuse the existing signed index (post-sign failure recovery —
    # no re-ceremony). Verify both artifacts are present and the detached
    # signature validates (uses the public key from the keyring; no card).
    echo "[1-2/4] --skip-sign: reusing existing signed index..."
    [ -f "$INDEX_PATH" ] && [ -f "$SIG_PATH" ] \
        || { echo "ERROR: --skip-sign set but $INDEX_PATH or .sig missing" >&2; exit 1; }
    gpg --verify "$SIG_PATH" "$INDEX_PATH" >/dev/null 2>&1 \
        || { echo "ERROR: existing signature does not verify against the index" >&2; exit 1; }
    echo "  OK — existing index ($(stat -c%s "$INDEX_PATH") b) + signature verified"
    report_index_sources "$INDEX_PATH" "$SOURCES_DIR" || exit 1
else
    # Step 1: Generate InterGenOS.db index
    echo "[1/4] Generating InterGenOS.db..."
    # A --dry-run must not destroy signed state. generate_index() writes into
    # ARCHIVE_DIR — which is exactly where a signed InterGenOS.db + .sig may be
    # sitting awaiting a --skip-sign resume — and index generation is NOT
    # byte-stable, so a "preview" silently invalidates that signature and the
    # recovery path with it. Preserve the existing index across the preview and
    # restore it unconditionally (trap covers an interrupt mid-generation).
    # Found live 2026-07-24: a validating dry-run regenerated the index
    # 132791 → 132790 bytes and turned the staged signature BAD.
    _DR_SAVED_INDEX=""
    if [ "$DRY_RUN" = true ] && [ -f "$INDEX_PATH" ]; then
        _DR_SAVED_INDEX=$(mktemp)
        cp -p "$INDEX_PATH" "$_DR_SAVED_INDEX"
        trap 'cp -p -- "$_DR_SAVED_INDEX" "$INDEX_PATH" && rm -f -- "$_DR_SAVED_INDEX"' EXIT
    fi

    python3 - "$ARCHIVE_DIR" "$SOURCES_DIR" "$(dirname "$SCRIPT_PATH")/.." \
        "$(dirname "$SCRIPT_PATH")/generate-repodb.py" \
        "$REPO_ROOT/docs/governance/security-advisories.yml" <<'PYINDEX' || { echo "ERROR: Index generation failed" >&2; exit 1; }
import runpy
import sys
from pathlib import Path
code_root = Path(sys.argv[3]).resolve()
sys.path.insert(0, str(code_root))
from pkm.repo import generate_index
load_advisories = runpy.run_path(sys.argv[4])['load_security_advisories']
advisories = load_advisories(sys.argv[5], required=True)
path = generate_index(
    sys.argv[1], arch='x86_64', sources_dir=sys.argv[2],
    security_advisories=advisories,
)
print(f'Index written: {path}')
PYINDEX

    if [ ! -f "$INDEX_PATH" ]; then
        echo "ERROR: Index not found after generation: $INDEX_PATH" >&2
        exit 1
    fi
    echo "  OK — $(stat -c%s "$INDEX_PATH") bytes"
    report_index_sources "$INDEX_PATH" "$SOURCES_DIR" || exit 1

    # Publication-time document currency: bind release-facing prose to the
    # exact image checksum record and to the index that would be signed. This
    # runs after index generation (the mirror package set now exists) and
    # before the signing hold (a stale claim costs no ceremony). --skip-sign
    # reuses an index that already passed this gate with its signature.
    if [ -n "$CORRECTIVE_RECORD" ]; then
        echo "[pre-sign] Binding the generated index rows to the corrective-republish record..."
        /usr/bin/python3 "$(dirname "$SCRIPT_PATH")/check-corrective-record.py" \
            --record "$CORRECTIVE_RECORD" \
            --served-index "$CORRECTIVE_SERVED_INDEX" \
            --archive-dir "$ARCHIVE_DIR" \
            --fingerprint "$GPG_FP" \
            --generated-index "$INDEX_PATH" \
            || { echo "ERROR: the generated index does not carry the recorded replacement digests." >&2; exit 1; }
    fi

    DOC_CLAIMS_SCRIPT="$(dirname "$SCRIPT_PATH")/check-doc-claims.py"
    echo "[pre-sign] Checking public document claims against release artifacts..."
    [ -f "$DOC_CLAIMS_SCRIPT" ] \
        || { echo "ERROR: document-claims gate is absent: $DOC_CLAIMS_SCRIPT" >&2; exit 1; }
    /usr/bin/python3 "$DOC_CLAIMS_SCRIPT" \
        --tree "$REPO_ROOT" \
        --iso-sha256 "$ISO_SHA256_FILE" \
        --mirror-index "$INDEX_PATH" \
        --wiki-switching-page "$WIKI_SWITCHING_PAGE" \
        || { echo "ERROR: document-claims currency gate refused the publish." >&2; exit 1; }

    if [ -n "$_DR_SAVED_INDEX" ]; then
        cp -p "$_DR_SAVED_INDEX" "$INDEX_PATH"
        rm -f "$_DR_SAVED_INDEX"
        _DR_SAVED_INDEX=""
        trap - EXIT
        echo "  (dry-run: pre-existing signed index restored untouched)"
    fi

    # Step 2: PGP-sign the index — SKIPPED under --dry-run.
    # A dry run must NEVER invoke the Nitrokey; it signs nothing. (2026-06-17:
    # --dry-run previously fell through to sign_index here and produced a REAL
    # card signature — PIN + touch — despite "not publishing"; caught during the
    # GBC003.4 mirror republish. Generation above is local/cardless, so it stays.)
    if [ "$DRY_RUN" = true ]; then
        echo "[2/4] (dry-run) skipping index signing — a real publish signs with $GPG_KEY (Nitrokey PIN + touch)"
    else
        signing_hold "$INDEX_PATH" "$COUNT"
        echo "[pre-sign] Checking GPG key availability..."
        gpg --list-secret-keys "$GPG_FP" >/dev/null 2>&1 \
            || abort_before_sign 1 "GPG key $GPG_KEY ($GPG_FP) not available"
        echo "  OK — GPG key available"

        # Card hygiene: the OpenPGP/scdaemon path to the Nitrokey goes stale between
        # operations and throws "gpg: signing failed: Card error". Refresh scdaemon
        # immediately before signing so gpg opens a fresh card connection (operator-
        # confirmed necessity from the signing ceremonies; the PIV/sbsign bootloader
        # path doesn't hit this, only the gpg/OpenPGP path does).
        echo "[2/4] Signing InterGenOS.db..."
        gpgconf --kill scdaemon >/dev/null 2>&1 || true
        # Display hygiene: the gpg-agent must point at a live graphical session or it
        # cannot launch pinentry-gnome3, and the OpenPGP sign falls back to a terminal
        # pinentry -> "gpg: cannot open '/dev/tty'". That binding drifts when the agent
        # restarts or a non-GUI client connects between publishes (it is NOT tied to
        # foreground/background). Re-point the agent at the current session (idempotent),
        # then warn loudly if it still has no display so a failure is self-explanatory
        # instead of a cryptic tty error mid-ceremony. (2026-06-15; see the publish
        # runbook "Troubleshooting — cannot open /dev/tty".)
        gpg-connect-agent updatestartuptty /bye >/dev/null 2>&1 || true
        if ! gpg-connect-agent 'GETINFO std_session_env' /bye 2>/dev/null | grep -qi 'DISPLAY='; then
            echo "  WARN: gpg-agent has no DISPLAY binding — the GUI PIN prompt may not appear." >&2
            echo "        If signing fails with \"cannot open '/dev/tty'\", export your graphical" >&2
            echo "        session's DISPLAY + DBUS_SESSION_BUS_ADDRESS + XDG_RUNTIME_DIR, run" >&2
            echo "        'gpg-connect-agent updatestartuptty /bye', then re-run — or sign" >&2
            echo "        InterGenOS.db directly (subkey FINGERPRINT, not the NK1 alias) and" >&2
            echo "        resume with --skip-sign." >&2
        fi
        python3 - "$INDEX_PATH" "$GPG_FP" <<'PYSIGN' || { echo "ERROR: Index signing failed" >&2; exit 1; }
import sys
sys.path.insert(0, '.')
from pkm.repo import sign_index
path = sign_index(sys.argv[1], gpg_key_id=sys.argv[2])
print(f'Signature written: {path}')
PYSIGN

        echo "  OK — $(stat -c%s "$SIG_PATH") bytes"
    fi
fi

if [ "$DRY_RUN" = true ]; then
    if [ -n "$CORRECTIVE_SERVED_INDEX" ]; then rm -f "$CORRECTIVE_SERVED_INDEX"; fi
    echo ""
    echo "=== DRY RUN — not publishing ==="
    echo "Would rsync:"
    echo "  $ARCHIVE_DIR/*.igos.tar.gz  →  $REMOTE_HOST:staging/"
    echo "  $INDEX_PATH                 →  $REMOTE_HOST:staging/InterGenOS.db"
    echo "  $SIG_PATH                   →  $REMOTE_HOST:staging/InterGenOS.db.sig  (produced by the real publish's sign step — dry-run signs nothing)"
    if [ "$SKIP_SOURCES" = true ]; then
        echo "  (source archives intentionally omitted via --skip-sources)"
    else
        SRC_GLOB_DRY=( "$SOURCES_DIR"/*.igos.src.tar.gz )
        if [ -e "${SRC_GLOB_DRY[0]}" ]; then
            echo "  $SOURCES_DIR/*.igos.src.tar.gz  →  $REMOTE_HOST:staging/sources/  (${#SRC_GLOB_DRY[@]} archives)"
        else
            echo "  (NO source archives in $SOURCES_DIR/ — real publish would fail-closed)"
        fi
    fi
    echo "  (partial push: unchanged archives hardlink from current/ via"
    echo "   rsync --checksum --link-dest; only new/changed archives transfer.)"
    echo "  Then: compare the files on the mirror with the index, fetch samples from"
    echo "  $PUBLIC_URL, and only if all of it is right promote staging/ → live/"
    exit 0
fi

# Step 3: Rsync to timestamped staging directory on remote
# Timestamped staging prevents M2 race condition (concurrent invocations).
STAGING_DIR="_staging-$(date -u +%Y%m%dT%H%M%SZ)"
STAGING_PATH="${REMOTE_PATH}/${STAGING_DIR}"
# rsync native remote form (user@host:/abs/path) with an explicit ssh port —
# rsync has NO `ssh://` scheme; it would parse that as host="ssh".
STAGING_RSYNC="${REMOTE_USER}@${REMOTE_HOST}:${STAGING_PATH}"

echo "[3/4] Uploading to ${STAGING_DIR}..."
# The VPS rsync (3.1.3) predates --mkpath (added in rsync 3.2.3), so create the
# destination dirs over ssh first and rsync without --mkpath.
ssh -p "$REMOTE_PORT" "${REMOTE_USER}@${REMOTE_HOST}" \
    "mkdir -p '${STAGING_PATH}' '${STAGING_PATH}/sources' && chmod 755 '${STAGING_PATH}' '${STAGING_PATH}/sources'" \
    || { echo "ERROR: could not create remote staging dir ${STAGING_PATH}" >&2; exit 1; }

# Every upload is made readable for all clients, whatever the rights of the
# local files are.  The mirror's web server runs under an account that owns
# nothing there, so a file that only its owner may read is answered with 403:
# on 2026-12-29 a whole snapshot was, because the local files had been written
# under a closed umask and -a hands their rights on.  File times are left out:
# rsync links a file into the new snapshot only when rights AND times equal the
# old copy's, and a freshly staged archive always has a new time, so every
# unchanged archive was copied on the mirror's disk.  --checksum decides by
# content, and no client reads the time.
UPLOAD_OPTS=(--chmod=D755,F644 --no-times)

# Partial push (framework §11): seed the new staging from the CURRENT live tree
# so UNCHANGED archives hardlink in place of a re-upload — only new/changed
# package archives actually move over the wire. The index + signature always
# change (full regenerate + NK1 sign every publish — a whole-repo signed manifest
# cannot be partial), so those always transfer. --checksum makes the match
# content-based: a rebuilt-but-byte-identical archive has a fresh mtime that the
# default size+mtime quick-check would needlessly re-send. Hardlinks across
# staging dirs also avoid duplicating unchanged archives on the VPS disk. First
# publish (no current/ yet) → no --link-dest, full transfer. Channel-agnostic: a
# future dev channel reuses this verbatim with its own REMOTE_PATH/current.
# Hardlink sources = every snapshot resolved in the preflight (current/ first,
# then the _previous/ generations and any leftover staging dir), NOT just
# current/. rsync takes the first match across all --link-dest dirs, so an
# archive present anywhere on the remote volume costs nothing to "upload".
LINK_DEST_OPTS=()
CURRENT_TARGET="${LINK_DEST_CANDS[0]:-}"
if [ ${#LINK_DEST_CANDS[@]} -gt 0 ]; then
    LINK_DEST_OPTS=(--checksum)
    for _cand in "${LINK_DEST_CANDS[@]}"; do
        LINK_DEST_OPTS+=("--link-dest=${_cand}")
    done
    echo "  partial push: hardlinking unchanged archives from ${#LINK_DEST_CANDS[@]} snapshot(s)"
fi
# Release key rides every publish (decided 2026-08-19): clients fetch the
# signing key beside the packages they verify, so it is served at
# <repo>/x86_64/current/intergenos-release-key.asc. The promote is an atomic
# generation swap — anything not staged here vanishes from current/ at the
# next publish, which is exactly what happened before this line existed
# (the key 404'd at that path while /keys/ served it). Source of truth is
# the tracked docs/signing-key.asc; fail-closed on absence or emptiness —
# a publish that would drop the served key is refused.
RELEASE_KEY_SRC="docs/signing-key.asc"
[ -s "$RELEASE_KEY_SRC" ] \
    || { echo "ERROR: release key ${RELEASE_KEY_SRC} missing or empty — refusing to publish without the served key" >&2; exit 1; }
cp "$RELEASE_KEY_SRC" "$ARCHIVE_DIR/intergenos-release-key.asc"

rsync -av "${UPLOAD_OPTS[@]}" "${LINK_DEST_OPTS[@]}" -e "ssh -p ${REMOTE_PORT}" \
    "$ARCHIVE_DIR"/*.igos.tar.gz \
    "$ARCHIVE_DIR/intergenos-release-key.asc" \
    "$INDEX_PATH" \
    "$SIG_PATH" \
    "$STAGING_RSYNC/" \
    || { echo "ERROR: rsync to staging failed" >&2; exit 1; }
echo "  OK — packages + index + signature uploaded"

# Source archives — deliver against the SOURCES.md §6d corresponding-source
# commitment. Land them at <staging>/sources/ so they're reachable at
# repo.intergenos.org/x86_64/current/sources/ post-promote. Fail-closed
# if absent — publishing binaries without their corresponding source
# violates the SOURCES.md binding commitment. The --skip-sources flag
# is the operator escape hatch for known follow-on cases.
if [ "$SKIP_SOURCES" = true ]; then
    echo "  SKIP — --skip-sources flag set; source archives intentionally omitted."
    echo "         Re-run scripts/build-source-archives.py + publish again before"
    echo "         considering this snapshot SOURCES.md-compliant."
else
    SRC_GLOB=( "$SOURCES_DIR"/*.igos.src.tar.gz )
    if [ ! -e "${SRC_GLOB[0]}" ]; then
        echo "ERROR: no .igos.src.tar.gz in $SOURCES_DIR/" >&2
        echo "       publishing binaries without their corresponding-source archives" >&2
        echo "       violates the SOURCES.md §6d commitment. Run:" >&2
        echo "         scripts/build-source-archives.py" >&2
        echo "       to generate them, then re-run this publish. Override:" >&2
        echo "         scripts/publish-repo.sh --skip-sources  (emergency only)" >&2
        exit 1
    fi
    SRC_COUNT=${#SRC_GLOB[@]}
    echo "  uploading $SRC_COUNT source archives to ${STAGING_DIR}/sources/..."
    # Same partial-push for the corresponding-source archives, against the live
    # current/sources tree (CURRENT_TARGET resolved above for the binary rsync).
    # Same multi-snapshot hardlinking for the corresponding-source tree. This
    # is the leg that matters most: a current/sources gutted by an earlier
    # partial publish would otherwise force a full ~24 G re-upload of archives
    # still present in a _previous/ generation on the same volume.
    SRC_LINK_DEST_OPTS=()
    if [ ${#LINK_DEST_CANDS[@]} -gt 0 ]; then
        SRC_LINK_DEST_OPTS=(--checksum)
        for _cand in "${LINK_DEST_CANDS[@]}"; do
            SRC_LINK_DEST_OPTS+=("--link-dest=${_cand}/sources")
        done
    fi
    rsync -av "${UPLOAD_OPTS[@]}" "${SRC_LINK_DEST_OPTS[@]}" -e "ssh -p ${REMOTE_PORT}" \
        "${SRC_GLOB[@]}" \
        "$STAGING_RSYNC/sources/" \
        || { echo "ERROR: source archive rsync failed" >&2; exit 1; }
    echo "  OK — $SRC_COUNT source archives uploaded to sources/"
fi

# Before the switch: does the new snapshot reach a client?  Clients follow the
# link `current`; the snapshot is first put under a second link, current.new,
# which no client asks for.  On the mirror nothing in it may be closed to other
# accounts: the web server runs under one and answers 403 for such a file.
# Every package and every source archive that the signed index names has to be
# there with its checksum.
# From here the index, its signature, the key, one package and one source
# archive are fetched from the public address and compared with what was sent.
# Only then does the switch follow.  On 2026-12-29 the switch came first, and
# clients met a snapshot in which every file was closed.
look_failed() {
    local resume=()
    echo "ERROR: $*" >&2
    echo "  Not switched: clients keep the snapshot they had." >&2
    if [ -n "$CORRECTIVE_RECORD" ]; then
        echo "  A corrective republish is signed in the run that publishes it: start it again." >&2
    else
        echo "  Once the cause is cured, go on without a new signature." >&2
        [ "$SKIP_SIGN" = true ] || resume=(--skip-sign)
    fi
    print_resume_command "${resume[@]}" >&2
    exit 1
}

# Also runs when this script is stopped before the switch.
drop_next_link() {
    rm -f "$LOOK_NOTES"
    ssh -p "$REMOTE_PORT" -o BatchMode=yes -o ConnectTimeout=10 \
        "${REMOTE_USER}@${REMOTE_HOST}" bash -s -- "$REMOTE_PATH" "$STAGING_DIR" <<'SSHEOF' \
        || echo "  WARN: current.new may still be on the mirror; no client uses it, and the next publish replaces it." >&2
[ "$(readlink "$1/current.new")" != "$2" ] || rm -f "$1/current.new"
SSHEOF
}

# One line "checksum  name" for every file that clients will ask for because the
# signed index names it, in the form that sha256sum --check reads.
promised_files() {
    python3 - "$INDEX_PATH" "$SKIP_SOURCES" <<'PYPROMISED'
import gzip, json, re, sys

with gzip.open(sys.argv[1], 'rt', encoding='utf-8') as handle:
    packages = json.load(handle)['packages'].values()
promised = [(entry['sha256'], entry['filename']) for entry in packages]
if sys.argv[2] != 'true':
    promised += [(entry['source_sha256'], 'sources/' + entry['source_filename'])
                 for entry in packages if 'source_sha256' in entry]
for digest, name in promised:
    if not re.fullmatch('[0-9a-f]{64}', digest) \
            or not re.fullmatch(r'(sources/)?[^/\s\\-][^/\s\\]*', name):
        sys.exit(f'ERROR: the index names a file that cannot be compared: {digest!r} {name!r}')
if not promised or len({name for _, name in promised}) != len(promised):
    sys.exit('ERROR: the index names no package, or one file for two')
print('\n'.join(f'{digest}  {name}' for digest, name in promised))
PYPROMISED
}

# look_at <file that was sent> <its name in the snapshot>
# curl follows a redirect only when told to; -q keeps a personal configuration
# file from telling it.
look_at() {
    local url="${PUBLIC_URL}/current.new/$2" got status
    got=$(curl -q -sS --connect-timeout "$PUBLIC_WAIT" \
              --speed-limit 10240 --speed-time "$PUBLIC_WAIT" \
              -w '%{stderr}status %{http_code}\n' "$url" 2> "$LOOK_NOTES" | sha256sum) \
        || look_failed "$url could not be fetched: $(grep -v '^status ' "$LOOK_NOTES")"
    status=$(sed -n 's/^status //p' "$LOOK_NOTES")
    [ "$status" = 200 ] || look_failed "$url was answered with status $status, not 200"
    [ "$got" = "$(sha256sum < "$1")" ] || look_failed "$url arrived with other bytes than were sent"
    echo "  OK — $2 arrives as it was sent"
}

echo "[pre-switch] Checking ${STAGING_DIR} as a client sees it..."
LOOK_NOTES=$(mktemp)
trap drop_next_link EXIT
SAMPLES=$(ssh -p "$REMOTE_PORT" "${REMOTE_USER}@${REMOTE_HOST}" bash -s -- \
    "$REMOTE_PATH" "$STAGING_DIR" <<'SSHEOF'
set -e -o pipefail
LIVE="$1"
STAGING="$LIVE/$2"

CLOSED=$(find "$STAGING" ! \( -type f -perm -o=r \) ! \( -type d -perm -o=rx \))
if [ -n "$CLOSED" ]; then
    echo "ERROR: $(wc -l <<< "$CLOSED") file(s) or folder(s) on the mirror are closed to clients, among them:" >&2
    sed -n '1,3s/^/  /p' <<< "$CLOSED" >&2
    exit 1
fi
ln -sfn "$2" "$LIVE/current.new"

# The sample is the smallest archive that clients do not have yet, or the
# smallest of all when every one is a link to a file they have already.
archives() {
    find "$1" -maxdepth 1 -name "$2" -printf '%s %i %f\n' | sort
}
sample() {
    local new
    new=$(comm -13 <(archives "$LIVE/current/$1" "$2" 2>/dev/null) <(archives "$STAGING/$1" "$2"))
    [ -n "$new" ] || new=$(archives "$STAGING/$1" "$2")
    sort -n <<< "$new" | sed -n '1s/^[0-9]* [0-9]* //p'
}
echo "package $(sample . '*.igos.tar.gz')"
echo "source $(sample sources '*.igos.src.tar.gz')"
SSHEOF
) || look_failed "the new snapshot is not ready on the mirror"
SAMPLE_PACKAGE=$(sed -n 's/^package //p' <<< "$SAMPLES")
SAMPLE_SOURCE=$(sed -n 's/^source //p' <<< "$SAMPLES")
echo "  OK — every file and folder is open to clients"

# A run that goes on after a refusal uses the signed index again, but sends what
# the local folders hold by then. Clients would be offered a file that is not
# there, and get 404 for it. So the mirror reads every file the index names.
PROMISED=$(promised_files) \
    || look_failed "the signed index does not say which files clients will ask for"
echo "  comparing $(wc -l <<< "$PROMISED") files on the mirror with the signed index..."
if ! ssh -p "$REMOTE_PORT" -o ServerAliveInterval=30 "${REMOTE_USER}@${REMOTE_HOST}" \
        "cd '${STAGING_PATH}' && LC_ALL=C sha256sum --check --quiet --strict 2>&1" \
        <<< "$PROMISED" > "$LOOK_NOTES"; then
    sed -n '1,3s/^/  /p' "$LOOK_NOTES" >&2
    look_failed "the new snapshot does not hold every file that the signed index names, with its checksum"
fi
if [ "$SKIP_SOURCES" = true ]; then
    echo "  OK — every package of the signed index is there with its checksum"
    echo "  SKIP — the source archives it names were left out (--skip-sources)"
else
    echo "  OK — every package and source archive of the signed index is there with its checksum"
fi

look_at "$INDEX_PATH" InterGenOS.db
look_at "$SIG_PATH" InterGenOS.db.sig
look_at "$ARCHIVE_DIR/intergenos-release-key.asc" intergenos-release-key.asc
look_at "$ARCHIVE_DIR/$SAMPLE_PACKAGE" "$SAMPLE_PACKAGE"
if [ "$SKIP_SOURCES" = true ]; then
    echo "  SKIP — no source archive was uploaded (--skip-sources)"
else
    look_at "$SOURCES_DIR/$SAMPLE_SOURCE" "sources/$SAMPLE_SOURCE"
fi

# Step 4: Atomic promote — symlink swap (M1 fix, owner-picked option b)
# Since M2 already creates a per-invocation timestamped staging dir,
# the promote is a single atomic symlink rename: $LIVE/current → the new
# _staging-YYYYMMDDTHHMMSSZ/ directory. The mechanism is `ln -sfn` to a
# `.new` symlink + `mv -T` of the .new symlink over `current` (see step
# detail in the SSHEOF block lines 247-258 below). POSIX mv is atomic
# for symlinks within the same filesystem; clients reading via the
# `current/` symlink see EITHER the old target OR the new target —
# never a mixed state. This matches docs/mirror/design.md symlink-swap
# canonical promote shape. (Closes audit row L-017: prior comment at
# this site mis-described the mechanism as "directory swap" which did
# not match the actual implementation.)
echo "[4/4] Promoting ${STAGING_DIR} → live (atomic symlink swap)..."
ssh -p "$REMOTE_PORT" "${REMOTE_USER}@${REMOTE_HOST}" bash -s -- \
    "$REMOTE_PATH" "$STAGING_DIR" "$KEEP_PREVIOUS" << 'SSHEOF' || { echo "ERROR: atomic promote failed" >&2; exit 1; }
set -e -o pipefail
LIVE="$1"
STAGING_DIR="$2"
KEEP_PREVIOUS="$3"
STAGING="$LIVE/$STAGING_DIR"

if [ ! -d "$STAGING" ]; then
    echo "ERROR: staging directory not found on remote: $STAGING" >&2
    exit 1
fi

# Verify staging has the minimum required files
if [ ! -f "$STAGING/InterGenOS.db" ] || [ ! -f "$STAGING/InterGenOS.db.sig" ]; then
    echo "ERROR: staging directory missing index or signature" >&2
    exit 1
fi

# Atomic promote: symlink-swap pattern (rename-the-symlink-not-the-directory).
# The symlink always points at a valid target; no 404 window for clients.
# 1. current.new points at the new staging dir since the check above
# 2. Atomically rename current.new over current
# 3. Archive the now-unreferenced old snapshot (if any) — no rush, clients
#    are already fetching from the new staging dir through current/
# Only capture a PRE-EXISTING current symlink's target. Guard with -L:
# `readlink -f` on a NON-existent current (first publish) returns the
# (non-existent) path string with rc 0, which then — after the swap makes
# current a live symlink to a dir — passes the `[ -d "$PREVIOUS" ]` test and
# the archive step moves the just-created `current` into _previous/, leaving
# the mirror with NO current/ (the 2026-06-14 first-publish bug).
PREVIOUS=""
if [ -L "$LIVE/current" ]; then
    PREVIOUS=$(readlink -f "$LIVE/current" 2>/dev/null || echo "")
fi

if [ "$(readlink "$LIVE/current.new")" != "$STAGING_DIR" ]; then
    echo "ERROR: current.new no longer points at $STAGING_DIR; is another publish running?" >&2
    exit 1
fi
mv -T "$LIVE/current.new" "$LIVE/current"
echo "  current → ${STAGING_DIR}/ symlink swapped"

# Archive the prior snapshot now that clients are on the new one
if [ -n "$PREVIOUS" ] && [ -d "$PREVIOUS" ]; then
    ARCHIVE_TIMESTAMP=$(date -u +%Y%m%dT%H%M%SZ)
    mkdir -p "$LIVE/_previous"
    mv "$PREVIOUS" "$LIVE/_previous/${STAGING_DIR}-prev-${ARCHIVE_TIMESTAMP}"
    echo "  Archived previous snapshot → _previous/"
fi

# Retention prune. Without this, _previous/ grows by one full generation per
# publish and is never reclaimed: on 2026-07-24 a single stale generation held
# 26.1 G of unshared bytes and drove the volume under its backup threshold.
# Guards, in order: only ever inside $LIVE/_previous; only entries matching the
# archive naming shape; never the live current/ target; newest-N kept by the
# embedded timestamps (lexical sort is chronological for this name form).
if [ "$KEEP_PREVIOUS" -ge 0 ] 2>/dev/null && [ -d "$LIVE/_previous" ]; then
    CURRENT_REAL=$(readlink -f "$LIVE/current" 2>/dev/null || echo "")
    PRUNED=0
    mapfile -t GENERATIONS < <(find "$LIVE/_previous" -mindepth 1 -maxdepth 1 -type d \
        -name '_staging-*-prev-*' -printf '%f\n' 2>/dev/null | sort -r)
    IDX=0
    for GEN in "${GENERATIONS[@]}"; do
        IDX=$((IDX + 1))
        [ "$IDX" -le "$KEEP_PREVIOUS" ] && continue
        VICTIM="$LIVE/_previous/$GEN"
        # Refuse to touch anything the live symlink resolves to.
        if [ -n "$CURRENT_REAL" ] && [ "$(readlink -f "$VICTIM")" = "$CURRENT_REAL" ]; then
            echo "  SKIP prune: $GEN is the live current/ target" >&2
            continue
        fi
        rm -rf "$VICTIM"
        PRUNED=$((PRUNED + 1))
    done
    if [ "$PRUNED" -gt 0 ]; then
        echo "  Pruned $PRUNED superseded snapshot(s) from _previous/ (retention: $KEEP_PREVIOUS)"
    fi
fi

echo "Publish complete: $(date -u)"
echo "Packages: $(ls "$LIVE/$STAGING_DIR"/*.igos.tar.gz 2>/dev/null | wc -l)"
echo "Index size: $(stat -c%s "$LIVE/$STAGING_DIR/InterGenOS.db") bytes"
SSHEOF
trap - EXIT
rm -f "$LOOK_NOTES"
echo "  OK — promoted via current/ symlink swap"

# Step 5: Transparency log append (L-024)
# Push the signed index + signature to the InterGenOS transparency-log git
# repo with a structured commit message. Git provides the append-only
# property (master branch is force-push-protected on the remote); every
# clone of the repo gives an independent verifier the full publication
# history. Audit row L-024 explicitly proposed this shape ("publish each
# signed index's sha256 to public append-only log; git repo with
# co-maintainer pushes works; rekor is the proper tool"). Rekor v2
# integration is queued as v1.1 enhancement — adds a second attestation
# target alongside this git log, doesn't replace it.
echo "[5/5] Transparency log append..."
if [ "$SKIP_TRANSPARENCY" = true ]; then
    echo "  SKIP — --skip-transparency flag set; this publish is NOT in the"
    echo "         append-only transparency log. Re-publish with the flag"
    echo "         removed before considering the snapshot fully attested."
else
    if [ ! -d "$TRANSPARENCY_LOCAL/.git" ]; then
        echo "  cloning transparency-log repo to $TRANSPARENCY_LOCAL..."
        git clone --depth 100 "$TRANSPARENCY_GIT_REMOTE" "$TRANSPARENCY_LOCAL" \
            || { echo "ERROR: transparency-log clone failed ($TRANSPARENCY_GIT_REMOTE)" >&2; exit 1; }
    else
        git -C "$TRANSPARENCY_LOCAL" pull --ff-only origin master \
            || { echo "ERROR: transparency-log pull failed (likely diverged remote — investigate before next publish)" >&2; exit 1; }
    fi

    # Ensure a committer identity for this repo — a freshly-cloned transparency
    # repo inherits none, and the host's git identity is per-repo (not global),
    # so `git commit` would die "Author identity unknown". Pin it locally.
    git -C "$TRANSPARENCY_LOCAL" config user.name "InterGenJLU"
    git -C "$TRANSPARENCY_LOCAL" config user.email "InterGenJLU@users.noreply.github.com"

    LOG_DIR="$TRANSPARENCY_LOCAL/x86_64/current"
    mkdir -p "$LOG_DIR"
    cp "$INDEX_PATH" "$LOG_DIR/InterGenOS.db"
    cp "$SIG_PATH"   "$LOG_DIR/InterGenOS.db.sig"

    INDEX_SHA=$(sha256sum "$INDEX_PATH" | awk '{print $1}')
    SIG_SHA=$(sha256sum "$SIG_PATH" | awk '{print $1}')
    INDEX_SIZE=$(stat -c%s "$INDEX_PATH")
    SIG_SIZE=$(stat -c%s "$SIG_PATH")
    PREV_ENTRY=$(git -C "$TRANSPARENCY_LOCAL" log -1 --format=%H 2>/dev/null || echo INIT)

    # L-022 extension: also log the archive manifest + its detached
    # signature when present. The manifest is the per-package SHA-256
    # ledger emitted by the build pipeline + signed by sign-release.sh
    # (master + S1 multi-sig). Including it in the transparency-log
    # entry makes the DR mirror tamper-evident at the package layer,
    # not just the index layer — recovery from VPS loss can reconstruct
    # both "which packages existed" (manifest) and "what their canonical
    # bytes were" (index + per-archive sigs already covered via repo
    # archives themselves). Manifest inclusion is conditional because
    # the manifest is produced only during signed-release publishes,
    # not on incremental staging.
    MANIFEST_PATH="${ARCHIVE_DIR}/intergenos-archive-manifest.txt"
    MANIFEST_SIG_PATH="${MANIFEST_PATH}.sig"
    MANIFEST_LOG_LINES=""
    GIT_ADD_MANIFEST_ARGS=""
    if [ -f "$MANIFEST_PATH" ]; then
        cp "$MANIFEST_PATH" "$LOG_DIR/intergenos-archive-manifest.txt"
        MANIFEST_SHA=$(sha256sum "$MANIFEST_PATH" | awk '{print $1}')
        MANIFEST_SIZE=$(stat -c%s "$MANIFEST_PATH")
        MANIFEST_LOG_LINES="
x86_64/current/intergenos-archive-manifest.txt
  sha256 = ${MANIFEST_SHA}
  size   = ${MANIFEST_SIZE}
"
        GIT_ADD_MANIFEST_ARGS="x86_64/current/intergenos-archive-manifest.txt"
    fi
    if [ -f "$MANIFEST_SIG_PATH" ]; then
        cp "$MANIFEST_SIG_PATH" "$LOG_DIR/intergenos-archive-manifest.txt.sig"
        MANIFEST_SIG_SHA=$(sha256sum "$MANIFEST_SIG_PATH" | awk '{print $1}')
        MANIFEST_SIG_SIZE=$(stat -c%s "$MANIFEST_SIG_PATH")
        MANIFEST_LOG_LINES="${MANIFEST_LOG_LINES}
x86_64/current/intergenos-archive-manifest.txt.sig
  sha256 = ${MANIFEST_SIG_SHA}
  size   = ${MANIFEST_SIG_SIZE}
"
        GIT_ADD_MANIFEST_ARGS="${GIT_ADD_MANIFEST_ARGS} x86_64/current/intergenos-archive-manifest.txt.sig"
    fi

    CORRECTIVE_LOG_LINES=""
    GIT_ADD_CORRECTIVE_ARGS=""
    if [ -n "$CORRECTIVE_RECORD" ]; then
        # The signed corrective record and its signature ride the same entry
        # as the index they authorized, so the exception is public and
        # externally auditable beside the bytes it changed.
        CORRECTIVE_INCIDENT=$(/usr/bin/python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["incident"])' "$CORRECTIVE_RECORD")
        CORRECTIVE_LOG_NAME="corrective-republish-${CORRECTIVE_INCIDENT}.json"
        cp "$CORRECTIVE_RECORD" "$LOG_DIR/$CORRECTIVE_LOG_NAME"
        cp "${CORRECTIVE_RECORD}.asc" "$LOG_DIR/${CORRECTIVE_LOG_NAME}.asc"
        CORRECTIVE_SHA=$(sha256sum "$CORRECTIVE_RECORD" | awk '{print $1}')
        CORRECTIVE_SIG_SHA=$(sha256sum "${CORRECTIVE_RECORD}.asc" | awk '{print $1}')
        CORRECTIVE_LOG_LINES="
x86_64/current/${CORRECTIVE_LOG_NAME}
  sha256 = ${CORRECTIVE_SHA}
  size   = $(stat -c%s "$CORRECTIVE_RECORD")

x86_64/current/${CORRECTIVE_LOG_NAME}.asc
  sha256 = ${CORRECTIVE_SIG_SHA}
  size   = $(stat -c%s "${CORRECTIVE_RECORD}.asc")
corrective-republish  = ${CORRECTIVE_INCIDENT}
"
        GIT_ADD_CORRECTIVE_ARGS="x86_64/current/${CORRECTIVE_LOG_NAME} x86_64/current/${CORRECTIVE_LOG_NAME}.asc"
    fi

    COMMIT_MSG=$(cat <<EOFCM
publish: ${STAGING_DIR} InterGenOS.db transparency-log entry

x86_64/current/InterGenOS.db
  sha256 = ${INDEX_SHA}
  size   = ${INDEX_SIZE}

x86_64/current/InterGenOS.db.sig
  sha256 = ${SIG_SHA}
  size   = ${SIG_SIZE}
${MANIFEST_LOG_LINES}${CORRECTIVE_LOG_LINES}
signed-by-fingerprint = ${GPG_FP}
prev-entry            = ${PREV_ENTRY}
log-version           = 2
EOFCM
)
    git -C "$TRANSPARENCY_LOCAL" add x86_64/current/InterGenOS.db x86_64/current/InterGenOS.db.sig $GIT_ADD_MANIFEST_ARGS $GIT_ADD_CORRECTIVE_ARGS
    if git -C "$TRANSPARENCY_LOCAL" diff --cached --quiet; then
        echo "  WARN — transparency-log working tree showed no changes; skipping commit"
        echo "         (this snapshot may have been previously logged — investigate)"
    else
        git -C "$TRANSPARENCY_LOCAL" commit -m "$COMMIT_MSG" \
            || { echo "ERROR: transparency-log commit failed" >&2; exit 1; }
        git -C "$TRANSPARENCY_LOCAL" push origin master \
            || { echo "ERROR: transparency-log push failed (resolve + push manually before next publish)" >&2; exit 1; }
        NEW_ENTRY=$(git -C "$TRANSPARENCY_LOCAL" log -1 --format=%H)
        echo "  OK — logged at $TRANSPARENCY_GIT_REMOTE entry=${NEW_ENTRY} prev=${PREV_ENTRY}"
    fi
fi

if [ -n "$CORRECTIVE_SERVED_INDEX" ]; then rm -f "$CORRECTIVE_SERVED_INDEX"; fi
echo ""
echo "=== Publish Complete ==="
echo "Repository:    https://repo.intergenos.org/x86_64/current/"
echo "Index:         InterGenOS.db ($(stat -c%s "$INDEX_PATH") bytes)"
echo "Signature:     InterGenOS.db.sig ($(stat -c%s "$SIG_PATH") bytes)"
echo "Packages:      $COUNT published"
if [ "$SKIP_TRANSPARENCY" != true ]; then
    echo "Transparency:  $TRANSPARENCY_GIT_REMOTE master HEAD"
fi
