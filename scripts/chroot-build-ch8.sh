#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
# InterGenOS Chapter 8 Build — Final System
# LFS 13.0 Systemd + nano from BLFS
#
# Runs INSIDE the chroot (launched via chroot-enter.sh).
# Builds LFS core packages with DESTDIR staging
# and Slackware-style package tracking.
#
# Each package is:
#   1. Extracted to /tmp/igos-build/<name>
#   2. Built using configure() / build() / check() from build.sh
#   3. Staged via DESTDIR into /tmp/igos-staging/<name>-<version>
#   4. Manifest + archive created
#   5. Deployed to the live filesystem
#   6. Post-install hooks run (if defined)
#
# Usage:
#   sudo bash /mnt/intergenos/scripts/chroot-enter.sh \
#        /mnt/intergenos/scripts/chroot-build-ch8.sh
#
# To resume after a failure, set IGOS_START_AT=<package-name>:
#   IGOS_START_AT=gcc-core sudo bash /mnt/intergenos/scripts/chroot-enter.sh \
#        /mnt/intergenos/scripts/chroot-build-ch8.sh
#
# To stop after a specific package (e.g., to surgically rebuild only one
# package without continuing through the rest of the phase), also set
# IGOS_STOP_AFTER=<package-name>. Both vars accept the same name forms
# (canonical name or pkg_dir name). Combine with --stop-after on the
# orchestrator to also prevent the next phase from running:
#   IGOS_START_AT=nss IGOS_STOP_AFTER=nss \\
#       sudo bash build-intergenos.sh ... --start-at core --stop-after core

set +h
set -e
set -o pipefail
umask 022

# ============================================================================
# Environment
# ============================================================================

IGOS_SOURCES=/sources
IGOS_PATCHES=/sources
IGOS_LOGS=/mnt/intergenos/build/logs
IGOS_JOBS=$(nproc)
IGOS_PACKAGES=/mnt/intergenos/packages/core
IGOS_START_AT="${IGOS_START_AT:-}"
IGOS_STOP_AFTER="${IGOS_STOP_AFTER:-}"
# An explicit driver argument survives chroot-enter.sh's clean environment.
IGOS_SKIP_BUILT=false
if [ "${1:-}" = --skip-built ]; then IGOS_SKIP_BUILT=true; fi

# Refuse a resume target absent from this driver's own package calls before
# creating logs, loading package helpers, or changing the package database.
if [ -n "$IGOS_START_AT" ]; then
    _resume_found=false
    while IFS='"' read -r _resume_call _resume_dir _resume_sep _resume_name _resume_rest; do
        if [ "$_resume_call" = 'run_package ' ] && \
                { [ "$_resume_dir" = "$IGOS_START_AT" ] || [ "$_resume_name" = "$IGOS_START_AT" ]; }; then
            _resume_found=true
            break
        fi
    done < "${BASH_SOURCE[0]}"
    if [ "$_resume_found" != true ]; then
        echo "error: unknown package resume target for ${0##*/}: $IGOS_START_AT" >&2
        exit 2
    fi
fi

export IGOS_SOURCES IGOS_PATCHES IGOS_LOGS IGOS_JOBS

mkdir -p "$IGOS_LOGS"

# Source the package tracking functions
source /mnt/intergenos/scripts/pkg-functions.sh

# Source the forensic-trace bash companion (no-op when verbose unset).
# shellcheck disable=SC1091
[ -f /mnt/intergenos/scripts/lib/trace.sh ] && source /mnt/intergenos/scripts/lib/trace.sh
if [ "${IGOS_TRACE_LIB_LOADED:-0}" = "1" ]; then
    trace_init "tier-ch8"
    _CH8_TIER_START_MS=$(date +%s%3N)
    trace_event tier_start tier=ch8 log_file="$IGOS_LOGS/ch8-build.log"
fi
_CH8_ACTIVE_PACKAGE=""
_ch8_trace_exit() {
    local rc=$?
    if [ "$rc" -ne 0 ] && [ -n "$_CH8_ACTIVE_PACKAGE" ]; then
        igos_progress_end "$_CH8_ACTIVE_PACKAGE" "$rc" ||
            printf 'warning: could not record package progress\n' >&2
        log "error: core package failed: $_CH8_ACTIVE_PACKAGE (exit $rc)" ||
            printf 'error: core package failed: %s (exit %s)\n' "$_CH8_ACTIVE_PACKAGE" "$rc" >&2
        log "    resume with the orchestrator: --start-at core --start-at-pkg $_CH8_ACTIVE_PACKAGE" ||
            printf 'warning: could not record package resume guidance\n' >&2
    fi
    if [ "${IGOS_TRACE_LIB_LOADED:-0}" = "1" ]; then
        trace_event tier_end tier=ch8 rc::=$rc duration_ms::=$(( $(date +%s%3N) - _CH8_TIER_START_MS )) ||
            printf 'warning: could not record tier completion\n' >&2
        trace_close || printf 'warning: could not close tier trace\n' >&2
    fi
    return "$rc"
}
trap _ch8_trace_exit EXIT

# ============================================================================
# Logging
# ============================================================================

# Shared build-output library — one house style across the shell pipeline.
# This tier's log() keeps its own sinks (tee to the tier log, trace mirror).
# shellcheck source=lib/logging.sh
[ -f /mnt/intergenos/scripts/lib/logging.sh ] && source /mnt/intergenos/scripts/lib/logging.sh

# The aggregated build stream — one stable path every tier appends its
# narration to, so a single `tail -f` follows a whole multi-tier build
# instead of being re-pointed at each tier handover. Resolved once, here,
# from the library so the location is decided in exactly one place. When
# the library is absent the variable stays empty and the tee below drops
# the argument, leaving this script logging exactly as it did before.
IGOS_BUILD_STREAM=""
command -v igos_build_stream_path >/dev/null 2>&1 && \
    IGOS_BUILD_STREAM="$(igos_build_stream_path)"

log() {
    echo "[$(igos_timestamp)] $*" | tee -a "$IGOS_LOGS/ch8-build.log" ${IGOS_BUILD_STREAM:+"$IGOS_BUILD_STREAM"}
    if [ "${IGOS_TRACE_LIB_LOADED:-0}" = "1" ]; then
        trace_event tier_narration tier=ch8 text="$*"
    fi
}

# ============================================================================
# Build helper — sources per-package build.sh, runs phased functions
# ============================================================================

build_ch8_package() {
    local pkg_dir="$1"     # directory name under /packages/core/
    local name="$2"        # package name for display/tracking
    local version="$3"     # package version
    local tarball="$4"     # source tarball filename
    local description="$5" # one-line description for manifest

    local build_script="${IGOS_PACKAGES}/${pkg_dir}/build.sh"
    # Export the package template dir so pkg_stage's overlay_files() can deploy
    # this package's files/ tree into DESTDIR (2026-06-02 bash-driver files/
    # overlay fix). Re-set per package — no stale leak across iterations.
    export PKG_TEMPLATE_DIR="${IGOS_PACKAGES}/${pkg_dir}"
    local pkg_log="${IGOS_LOGS}/${name}-ch8-$(date '+%Y%m%d-%H%M%S').log"
    local workdir="/tmp/igos-build/${name}"

    # Verify build script exists
    if [ ! -f "$build_script" ]; then
        log "error: no build.sh found at $build_script"
        log "       This package needs a build script before it can be built."
        return 1
    fi

    log ">>> Chapter 8: ${name} ${version}"
    log "    log: ${pkg_log}"

    export PKG_VERSION="$version"

    if [ "${IGOS_TRACE_LIB_LOADED:-0}" = "1" ]; then
        trace_pkg_enter "$name" "$version" "ch8"
    fi

    # Verify source integrity before extraction
    local expected_sha256
    expected_sha256=$(get_package_sha256 "${IGOS_PACKAGES}/${pkg_dir}/package.yml")
    if ! verify_source_checksum "${IGOS_SOURCES}/${tarball}" "$expected_sha256"; then
        log "error: source integrity check failed for ${tarball} — aborting"
        [ "${IGOS_TRACE_LIB_LOADED:-0}" = "1" ] && trace_pkg_exit "$name" 1 0
        return 1
    fi

    # Clean and extract (helper in pkg-functions.sh handles .zip / .lz /
    # .tar.* via extension dispatch)
    rm -rf "$workdir"
    mkdir -pv "$workdir"
    extract_source "${tarball}" "$workdir" || {
        log "error: failed to extract ${tarball}"
        [ "${IGOS_TRACE_LIB_LOADED:-0}" = "1" ] && trace_pkg_exit "$name" 1 0
        return 1
    }
    cd "$workdir"

    local start=$(date +%s)
    local _pkg_start_ms _phase_start_ms _phase_dur_ms
    _pkg_start_ms=$(date +%s%3N)

    # Apply declared patches BEFORE sourcing build.sh (parity with
    # igos-build.py's styles/base.py:_patch_commands). Helper is sourced
    # from pkg-functions.sh. Without this step, declared patches in
    # package.yml are silently ignored — the gap that surfaced as the
    # mitkrb halt 2026-05-10.
    cd "$workdir"
    _phase_start_ms=$(date +%s%3N)
    if ! apply_package_patches "${IGOS_PACKAGES}/${pkg_dir}/package.yml" >> "$pkg_log" 2>&1; then
        log "  FAILED in patch-apply"
        tail -20 "$pkg_log" | while IFS= read -r l || [ -n "$l" ]; do log "    $l"; done
        _phase_dur_ms=$(( $(date +%s%3N) - _phase_start_ms ))
        if [ "${IGOS_TRACE_LIB_LOADED:-0}" = "1" ]; then
            trace_pkg_phase "$name" patch_apply 1 "$_phase_dur_ms"
            pkg_trace_finish ch8 "$name" "$version" "$pkg_log" "$build_script" "$_pkg_start_ms" 1 patch_apply
        fi
        return 1
    fi
    _phase_dur_ms=$(( $(date +%s%3N) - _phase_start_ms ))
    [ "${IGOS_TRACE_LIB_LOADED:-0}" = "1" ] && trace_pkg_phase "$name" patch_apply 0 "$_phase_dur_ms"

    # Clear any previously-defined functions
    unset -f configure build check do_install post_install

    # Scrub leaked lib32 -m32 env if the previous package died mid-install
    # (marker-keyed, loud when it fires — pkg-functions.sh, W1-a).
    lib32_env_scrub

    # Refresh env from /etc/profile.d/*.sh so packages installed earlier in
    # this phase (rust → /opt/rustc/bin via rustc.sh, etc.) are on PATH.
    source_profile_d

    # Source the package build script (defines configure/build/check/install)
    source "$build_script"

    # Reset CWD before each phase. Build functions may cd into subdirectories
    # (e.g., NSS's build() does "cd nss") and bash doesn't scope cd to
    # functions — it persists into the next call. Without resetting, later
    # phases start from the wrong directory.

    # --- CONFIGURE ---
    if declare -f configure > /dev/null 2>&1; then
        cd "$workdir"
        log "  [CONFIGURE] starting..."
        _phase_start_ms=$(date +%s%3N)
        pkg_run_phase configure "$pkg_log"
        local rc=$PKG_PHASE_RC
        _phase_dur_ms=$(( $(date +%s%3N) - _phase_start_ms ))
        [ "${IGOS_TRACE_LIB_LOADED:-0}" = "1" ] && trace_pkg_phase "$name" configure "$rc" "$_phase_dur_ms"
        if [ $rc -ne 0 ]; then
            log "  FAILED in configure (exit $rc)"
            tail -20 "$pkg_log" | while IFS= read -r l || [ -n "$l" ]; do log "    $l"; done
            pkg_trace_finish ch8 "$name" "$version" "$pkg_log" "$build_script" "$_pkg_start_ms" "$rc" configure
            return 1
        fi
        log "  [CONFIGURE] done"
    fi

    # --- BUILD ---
    if declare -f build > /dev/null 2>&1; then
        cd "$workdir"
        log "  [BUILD] starting..."
        _phase_start_ms=$(date +%s%3N)
        pkg_run_phase build "$pkg_log"
        local rc=$PKG_PHASE_RC
        _phase_dur_ms=$(( $(date +%s%3N) - _phase_start_ms ))
        [ "${IGOS_TRACE_LIB_LOADED:-0}" = "1" ] && trace_pkg_phase "$name" build "$rc" "$_phase_dur_ms"
        if [ $rc -ne 0 ]; then
            log "  FAILED in build (exit $rc)"
            tail -20 "$pkg_log" | while IFS= read -r l || [ -n "$l" ]; do log "    $l"; done
            pkg_trace_finish ch8 "$name" "$version" "$pkg_log" "$build_script" "$_pkg_start_ms" "$rc" build
            return 1
        fi
        log "  [BUILD] done"
    fi

    # --- CHECK (optional — failures logged but don't stop the build) ---
    if declare -f check > /dev/null 2>&1; then
        cd "$workdir"
        log "  [CHECK] starting..."
        _phase_start_ms=$(date +%s%3N)
        # NON-FATAL: pkg_run_phase captures the rc (errexit-protected + exit-safe);
        # a test-suite failure (e.g. m4's test-execute.sh, a known chroot-env
        # flake) is logged + trace-recorded but the build continues.
        pkg_run_phase check "$pkg_log"
        local c_rc=$PKG_PHASE_RC
        _phase_dur_ms=$(( $(date +%s%3N) - _phase_start_ms ))
        [ "${IGOS_TRACE_LIB_LOADED:-0}" = "1" ] && trace_pkg_phase "$name" check "$c_rc" "$_phase_dur_ms"
        if [ $c_rc -ne 0 ]; then
            log "  [CHECK] FAILED (exit $c_rc) — NON-FATAL (test-suite result; build continues; full output in log + trace)"
            tail -20 "$pkg_log" | while IFS= read -r l || [ -n "$l" ]; do log "    $l"; done
        fi
        log "  [CHECK] done (see log for results)"
    fi

    # Both configure gains and losses are fatal before installation.
    local PKG_CONFIGURE_DRIFT_REQUIRED=1
    if ! pkg_configure_drift transcript "$name" "$pkg_log"; then
        log "error: configure-drift transcript refused ${name}; full diagnostic above"
        return 1
    fi

    # --- INSTALL (via DESTDIR staging + package tracking) ---
    cd "$workdir"
    log "  [INSTALL] staging..."
    _phase_start_ms=$(date +%s%3N)
    # Bracketed (NOT `|| rc=$?`): a `||` operand suspends errexit through
    # pkg_install -> pkg_stage -> pkg_run_phase, defeating the do_install
    # subshell protection. set +e captures rc without aborting; set -e restores.
    local rc=0
    # Release honesty: pass the recipe's release so the text manifest carries a
    # PACKAGE RELEASE header. Without it the manifest states no release, and the
    # corpus-wide `pkm import` that pkg_install runs re-registers rows at the
    # schema default — the release=1 reset class. Empty (unparseable/absent) is
    # the fail-safe: no header, and the DB keeps what it already knows.
    local _pkg_release
    _pkg_release=$(get_package_release "${IGOS_PACKAGES}/${pkg_dir}/package.yml")
    set +e
    pkg_install "$name" "$version" "$description" "$_pkg_release"
    rc=$?
    set -e
    _phase_dur_ms=$(( $(date +%s%3N) - _phase_start_ms ))
    [ "${IGOS_TRACE_LIB_LOADED:-0}" = "1" ] && trace_pkg_phase "$name" install "$rc" "$_phase_dur_ms"
    if [ $rc -ne 0 ]; then
        log "  FAILED in install/staging (exit $rc)"
        pkg_trace_finish ch8 "$name" "$version" "$pkg_log" "$build_script" "$_pkg_start_ms" "$rc" install
        return 1
    fi

    # --- POST-INSTALL (runs on live system if defined) ---
    if declare -f post_install > /dev/null 2>&1; then
        cd "$workdir"
        log "  [POST-INSTALL] running live system hooks..."
        _phase_start_ms=$(date +%s%3N)
        # Errexit+exit-safe phase runner (mirrors the do_install handling
        # above): a failing post_install — e.g. systemd-sysusers on a missing
        # file — must HALT LOUDLY. Raw `post_install >> log` under set -e would
        # set-e-exit the driver silently (the 2026-06-02 openldap silent halt);
        # ignoring pi_rc would let a broken post_install ship. 2026-06-02 fix.
        # Capture the package's own file hashes BEFORE the hook runs, so a
        # file it rewrites in place is recorded as hook-managed content
        # rather than left looking like damage to every later check.
        pkg_hook_baseline "$name"
        pkg_run_phase post_install "$pkg_log"
        local pi_rc=$PKG_PHASE_RC
        _phase_dur_ms=$(( $(date +%s%3N) - _phase_start_ms ))
        [ "${IGOS_TRACE_LIB_LOADED:-0}" = "1" ] && trace_pkg_phase "$name" post_install "$pi_rc" "$_phase_dur_ms"
        if [ "$pi_rc" -ne 0 ]; then
            log "  FAILED in post_install (exit $pi_rc)"
            pkg_trace_finish ch8 "$name" "$version" "$pkg_log" "$build_script" "$_pkg_start_ms" "$pi_rc" post_install
            return 1
        fi
        pkg_record_hook_changes "$name"
        log "  [POST-INSTALL] done"
    fi

    local elapsed=$(( $(date +%s) - start ))
    log "  SUCCESS: ${name} ${version} (${elapsed}s)"
    log ""

    # Byte-level capture: full per-package output log + the input build script.
    # Same flush used by every failure path above (pkg_trace_finish) so success
    # and failure are captured identically — every byte, every exit path.
    pkg_trace_finish ch8 "$name" "$version" "$pkg_log" "$build_script" "$_pkg_start_ms" 0 all
    # Clean up build directory
    cd /
    rm -rf "$workdir"

    return 0
}

# ============================================================================
# Build Order — LFS 13.0 Chapter 8 (Systemd) + nano
#
# Format: build_ch8_package <pkg-dir> <name> <version> <tarball> <description>
#
# The pkg-dir maps to /packages/core/<pkg-dir>/build.sh
# Order matches LFS book exactly. Nano added after Vim.
# ============================================================================

log ""
log ">>> InterGenOS Chapter 8 build"
# Count the run_package CALL SITES, not every line starting with the
# word: the bare '^run_package' pattern also matched this script's own
# `run_package() {` definition line, so every tier has been reporting
# one more package than it builds (measured 2026-08-05: this script
# said 91/225/34 where the plans hold 90/224/33). The trailing quote
# is what tells a call from the definition — every call site passes a
# quoted first argument.
PKG_COUNT=$(grep -c '^run_package "' "$0" 2>/dev/null || echo "?")
# The total comes from the plan itself — the run_package call sites in
# this script — so adding a package cannot leave the counter stale. The
# tier name is the ORCHESTRATOR PHASE name, which is what a watcher
# correlates progress against.
igos_progress_init core "$PKG_COUNT"
log "    LFS 13.0 Systemd — ${PKG_COUNT} packages"
log "    start: $(date)"
log "    cores: ${IGOS_JOBS}"
log ""

# Initialize package database
pkg_init

SKIP=true
if [ -z "$IGOS_START_AT" ]; then
    SKIP=false
fi

run_package() {
    local pkg_dir="$1"
    local name="$2"

    if $SKIP; then
        if [ "$name" = "$IGOS_START_AT" ] || [ "$pkg_dir" = "$IGOS_START_AT" ]; then
            SKIP=false
            log ">>> Resuming build at: $name"
        else
            igos_progress_skip "$name" "resuming from $IGOS_START_AT"
            log "  Skipping: $name (resuming from $IGOS_START_AT)"
            return 0
        fi
    fi

    # Bash manifests have no TEMPLATE_HASH. Recipe changes advance release
    # (the bump tool / check-pinned-recipe-bumps.py), so currency is the
    # archive's version-release key, shared with the preflight, never the DB.
    if [ "${IGOS_SKIP_BUILT:-false}" = true ] && \
            [ "$name" != "$IGOS_START_AT" ] && [ "$pkg_dir" != "$IGOS_START_AT" ]; then
        if [ "${_IGOS_BUILD_STATES_READY:-false}" != true ]; then
            local rows directory ship version state
            rows=$(python3 /mnt/intergenos/scripts/bash-tier-build-state.py \
                --packages-dir "$IGOS_PACKAGES" --archives-dir "$IGOS_PKG_ARCHIVES")
            declare -gA _IGOS_BUILD_STATES=() _IGOS_BUILD_MANIFESTS=()
            while IFS=$'\t' read -r directory ship version state; do
                [ -n "$directory" ] || continue
                _IGOS_BUILD_STATES["$directory"]="$state"
                _IGOS_BUILD_MANIFESTS["$directory"]="$ship-$version"
            done <<< "$rows"
            _IGOS_BUILD_STATES_READY=true
        fi
        local state="${_IGOS_BUILD_STATES[$pkg_dir]:-}"
        if [ -z "$state" ]; then
            log "error: no recipe currency record for $pkg_dir"
            return 2
        fi
        if [[ "$state" == 'skipped ('* ]] && \
                [ ! -f "$IGOS_PKG_DB/${_IGOS_BUILD_MANIFESTS[$pkg_dir]}" ]; then
            state="rebuild: installed manifest missing (${_IGOS_BUILD_MANIFESTS[$pkg_dir]})"
        fi
        log "  $name: $state"
        if [[ "$state" == 'skipped ('* ]]; then
            # the record's state already reads 'skipped (<reason>)'; hand the
            # progress line the reason alone, or it reads 'skipped (skipped (...))'
            local reason="${state#skipped (}"; reason="${reason%)}"
            igos_progress_skip "$name" "$reason"
            if [ -n "$IGOS_STOP_AFTER" ] && { [ "$name" = "$IGOS_STOP_AFTER" ] || [ "$pkg_dir" = "$IGOS_STOP_AFTER" ]; }; then
                log ">>> Stopping after: $name (IGOS_STOP_AFTER)"
                exit 0
            fi
            return 0
        fi
    elif [ "${IGOS_SKIP_BUILT:-false}" = true ]; then
        log "  $name: rebuild (explicit restart at $IGOS_START_AT)"
    else
        log "  $name: rebuild (skip-built disabled)"
    fi

    # Two-statement form (NOT `build_ch8_package "$@" || { ... }`).
    # FIX-THIS-ASAP 2026-05-24: the `||` shape suspends errexit through
    # the entire build_ch8_package body recursively, masking any
    # mid-function failure in pkg_install / pkg_stage / do_install /
    # do_post_install whose post-failure tail returns 0. apparmor lived
    # exactly this defect on 2026-05-23 — built with 44-entry manifest
    # missing libapparmor.so + apparmor_parser; systemd-pass2 broke 3h
    # later. Linux-firmware lived the same defect on 2026-05-24 — 252-
    # byte archive, 4218 files missing. Two-statement form keeps errexit
    # honored end-to-end so this class of silent partial-install halts
    # the build cleanly at the point of failure.
    igos_progress_begin "$name"
    _CH8_ACTIVE_PACKAGE="$name"
    build_ch8_package "$@"
    local bcp_rc=$?
    if [ "$bcp_rc" -ne 0 ]; then exit "$bcp_rc"; fi
    _CH8_ACTIVE_PACKAGE=""
    igos_progress_end "$name" "$bcp_rc"

    if [ -n "$IGOS_STOP_AFTER" ] && { [ "$name" = "$IGOS_STOP_AFTER" ] || [ "$pkg_dir" = "$IGOS_STOP_AFTER" ]; }; then
        log ""
        log ">>> Stopping after: $name (IGOS_STOP_AFTER)"
        log ""
        exit 0
    fi
}

# ============================================================================
# Minimal OS identity stub
# ============================================================================
# systemd 259's meson configure (src/boot/meson.build:112) reads $ID from
# /etc/os-release or /usr/lib/os-release for sd-boot resource paths. The
# full os-release lands in chroot-config-ch9.sh during phase_config, but
# that's after phase_core (Ch 8). Stage a minimal version here so systemd
# can configure successfully. chroot-config-ch9.sh overwrites this with
# the full content later.
#
# This stub carries NO version fields, deliberately (decided 2026-08-19).
# It used to state VERSION_ID and a versioned PRETTY_NAME, which made it a
# third hand-maintained copy of the release identity that nothing compared
# against the one authored copy in packages/core/intergenos-base-files —
# a string that can only go stale. Nothing in the build reads either field
# (swept across scripts/, packages/, igos-build/ and pkm/); $ID is what
# systemd's configure needs, and the real identity arrives in Chapter 9.
if [ ! -f /etc/os-release ]; then
    log "  Staging minimal /etc/os-release (full version overwritten in Ch 9)"
    mkdir -p /etc
    cat > /etc/os-release <<'OSRELEASE_EOF'
NAME="InterGenOS"
ID=intergenos
ID_LIKE=lfs
PRETTY_NAME="InterGenOS (Chapter 8 build stub)"
OSRELEASE_EOF
fi

# ============================================================================
# 8.3 — 8.5: Man-pages, Iana-Etc, Glibc
# ============================================================================

# --- The Chapter 8 test account ------------------------------------------------
# Eleven Chapter 8 check() functions run their suite as the unprivileged `tester`
# user (gcc, sed, coreutils, bash, findutils, gawk, make, vim, util-linux x2,
# procps-ng). chroot-build.sh creates the account with the essential files and
# this driver removes it at its own end (the 8.85 cleanup below), so a resume
# that re-enters Chapter 8 over a populated chroot (`--start-at core` on the
# lineage substrate) finds no tester: every such check dies at
# `chown: invalid user: 'tester'` and the driver's informational check policy
# reports it as a non-fatal failure — the suites silently never run. Measured on
# the R001.3 resume of 2026-10-12 (gcc and sed lost before the build was
# stopped). Recreate the account here, exactly as chroot-build.sh does, when it
# is absent; a from-scratch build finds it present and changes nothing.
if ! grep -q '^tester:' /etc/passwd; then
    log "  tester account absent (a resume over a populated chroot) — recreating it as chroot-build.sh does"
    echo "tester:x:101:101::/home/tester:/bin/bash" >> /etc/passwd
    grep -q '^tester:' /etc/group || echo "tester:x:101:" >> /etc/group
    install -o tester -d /home/tester
fi
id tester >/dev/null 2>&1 || { log "error: the tester account is unusable after its creation — the Chapter 8 check() suites cannot run"; exit 1; }

run_package "man-pages" "man-pages" "6.17" \
    "man-pages-6.17.tar.xz" \
    "Linux man pages"

run_package "iana-etc" "iana-etc" "20260202" \
    "iana-etc-20260202.tar.gz" \
    "Network services and protocols data"

run_package "glibc-core" "glibc" "2.43" \
    "glibc-2.43.tar.xz" \
    "GNU C Library"

# Multilib-LFS 13.0 §8.5.3 inserts the 32-bit glibc pass inside the glibc
# build section — same position here as its own package (GE arc, D-W0-1).
# MUST run before gcc-core (8.31): the multilib gcc build needs the 32-bit
# startfiles, gnu/*-32.h headers, and /lib/ld-linux.so.2 present.
run_package "lib32-glibc" "lib32-glibc" "2.43" \
    "glibc-2.43.tar.xz" \
    "GNU C Library (32-bit multilib runtime)"

# ============================================================================
# 8.6 — 8.11: Compression + file type
# ============================================================================

run_package "zlib" "zlib" "1.3.2" \
    "zlib-1.3.2.tar.gz" \
    "Compression library"

run_package "bzip2" "bzip2" "1.0.8" \
    "bzip2-1.0.8.tar.gz" \
    "Block-sorting file compressor"

run_package "xz" "xz" "5.8.2" \
    "xz-5.8.2.tar.xz" \
    "XZ Utils compression"

run_package "lzip" "lzip" "1.26" \
    "lzip-1.26.tar.gz" \
    "Lossless data compressor (LZMA) — companion to xz/bzip2; required for .tar.lz extraction"

run_package "lz4" "lz4" "1.10.0" \
    "lz4-1.10.0.tar.gz" \
    "Fast lossless compression"

run_package "zstd" "zstd" "1.5.7" \
    "zstd-1.5.7.tar.gz" \
    "Zstandard real-time compression"

run_package "file" "file" "5.46" \
    "file-5.46.tar.gz" \
    "File type determination"

# ============================================================================
# 8.12 — 8.16: Text/pattern libraries + tools
# ============================================================================

run_package "readline" "readline" "8.3" \
    "readline-8.3.tar.gz" \
    "Command line editing library"

run_package "pcre2" "pcre2" "10.47" \
    "pcre2-10.47.tar.bz2" \
    "Perl-compatible regular expressions"

run_package "m4-core" "m4" "1.4.21" \
    "m4-1.4.21.tar.xz" \
    "GNU macro processor"

run_package "bc" "bc" "7.0.3" \
    "bc-7.0.3.tar.xz" \
    "Arbitrary precision calculator"

run_package "flex" "flex" "2.6.4" \
    "flex-2.6.4.tar.gz" \
    "Lexical analyzer generator"

# ============================================================================
# 8.17 — 8.20: Test infrastructure
# ============================================================================

run_package "tcl" "tcl" "8.6.17" \
    "tcl8.6.17-src.tar.gz" \
    "Tool Command Language"

run_package "expect" "expect" "5.45.4" \
    "expect5.45.4.tar.gz" \
    "Tool for automating interactive programs"

run_package "dejagnu" "dejagnu" "1.6.3" \
    "dejagnu-1.6.3.tar.gz" \
    "Testing framework"

run_package "pkgconf" "pkgconf" "2.5.1" \
    "pkgconf-2.5.1.tar.xz" \
    "Package compiler and linker metadata toolkit"

# ============================================================================
# 8.21 — 8.30: Core toolchain + security
# ============================================================================

run_package "binutils-core" "binutils" "2.46.0" \
    "binutils-2.46.0.tar.xz" \
    "GNU binary utilities"

run_package "gmp" "gmp" "6.3.0" \
    "gmp-6.3.0.tar.xz" \
    "GNU multiple precision arithmetic library"

run_package "mpfr" "mpfr" "4.2.2" \
    "mpfr-4.2.2.tar.xz" \
    "Multiple precision floating-point library"

run_package "mpc" "mpc" "1.3.1" \
    "mpc-1.3.1.tar.gz" \
    "Multiple precision complex arithmetic library"

run_package "attr" "attr" "2.5.2" \
    "attr-2.5.2.tar.gz" \
    "Extended attribute utilities"

run_package "acl" "acl" "2.3.2" \
    "acl-2.3.2.tar.xz" \
    "Access control list utilities"

run_package "libcap" "libcap" "2.77" \
    "libcap-2.77.tar.xz" \
    "POSIX capabilities library"

run_package "libxcrypt" "libxcrypt" "4.5.2" \
    "libxcrypt-4.5.2.tar.xz" \
    "Password hashing library"

run_package "shadow" "shadow" "4.19.3" \
    "shadow-4.19.3.tar.xz" \
    "Password and user account utilities"

run_package "gcc-core" "gcc" "15.2.0" \
    "gcc-15.2.0.tar.xz" \
    "GNU Compiler Collection"

# ============================================================================
# 8.31 — 8.43: Core system utilities
# ============================================================================

run_package "ncurses-core" "ncurses" "6.6-20261010" \
    "ncurses-6.6-20261010.tgz" \
    "Terminal-independent screen handling library"

run_package "sed-core" "sed" "4.10" \
    "sed-4.10.tar.xz" \
    "Stream editor"

run_package "psmisc" "psmisc" "23.7" \
    "psmisc-23.7.tar.xz" \
    "Process management utilities"

run_package "gettext" "gettext" "1.0" \
    "gettext-1.0.tar.xz" \
    "Internationalization utilities"

run_package "bison-core" "bison" "3.8.2" \
    "bison-3.8.2.tar.xz" \
    "Parser generator"

run_package "grep-core" "grep" "3.12" \
    "grep-3.12.tar.xz" \
    "Pattern matching utility"

run_package "bash" "bash" "5.3" \
    "bash-5.3.tar.gz" \
    "GNU Bourne-Again Shell"

run_package "libtool" "libtool" "2.5.4" \
    "libtool-2.5.4.tar.xz" \
    "Generic library support script"

run_package "gdbm" "gdbm" "1.26" \
    "gdbm-1.26.tar.gz" \
    "GNU database manager"

run_package "gperf" "gperf" "3.3" \
    "gperf-3.3.tar.gz" \
    "Perfect hash function generator"

run_package "expat" "expat" "2.7.4" \
    "expat-2.7.4.tar.xz" \
    "XML parsing library"

run_package "inetutils" "inetutils" "2.8" \
    "inetutils-2.8.tar.gz" \
    "Network utilities"

run_package "less" "less" "692" \
    "less-692.tar.gz" \
    "Text file viewer"

# ============================================================================
# 8.44 — 8.47: Perl ecosystem
# ============================================================================

run_package "perl-core" "perl" "5.42.0" \
    "perl-5.42.0.tar.xz" \
    "Practical Extraction and Report Language"

run_package "xml-parser" "xml-parser" "2.47" \
    "XML-Parser-2.47.tar.gz" \
    "Perl XML parser module"

run_package "intltool" "intltool" "0.51.0" \
    "intltool-0.51.0.tar.gz" \
    "Internationalization tool"

run_package "autoconf" "autoconf" "2.72" \
    "autoconf-2.72.tar.xz" \
    "Automatic configure script builder"

run_package "automake" "automake" "1.18.1" \
    "automake-1.18.1.tar.xz" \
    "Automatic Makefile generator"

# ============================================================================
# 8.49 — 8.52: Crypto + ELF + FFI + SQLite
# ============================================================================

run_package "openssl" "openssl" "3.6.1" \
    "openssl-3.6.1.tar.gz" \
    "Cryptography and SSL/TLS toolkit"

run_package "elfutils" "elfutils" "0.194" \
    "elfutils-0.194.tar.bz2" \
    "ELF object file access library"

run_package "libffi" "libffi" "3.5.2" \
    "libffi-3.5.2.tar.gz" \
    "Foreign function interface library"

run_package "sqlite" "sqlite" "3510200" \
    "sqlite-autoconf-3510200.tar.gz" \
    "Self-contained SQL database engine"

# mpdecimal: system libmpdec for python's _decimal (--with-system-libmpdec).
# MUST precede python (no LFS/BLFS chapter yet; post-burn sweep).
run_package "mpdecimal" "mpdecimal" "4.0.1" \
    "mpdecimal-4.0.1.tar.gz" \
    "Decimal floating-point arithmetic library (libmpdec)"

# ============================================================================
# 8.53 — 8.59: Python ecosystem + build tools
# ============================================================================

run_package "python" "python" "3.14.3" \
    "Python-3.14.3.tar.xz" \
    "Python programming language"

run_package "flit-core" "flit-core" "3.12.0" \
    "flit_core-3.12.0.tar.gz" \
    "Python build backend (minimal)"

run_package "packaging" "packaging" "26.0" \
    "packaging-26.0.tar.gz" \
    "Python packaging utilities"

run_package "wheel" "wheel" "0.46.3" \
    "wheel-0.46.3.tar.gz" \
    "Python wheel format support"

run_package "setuptools" "setuptools" "82.0.0" \
    "setuptools-82.0.0.tar.gz" \
    "Python package build system"

run_package "pyyaml" "pyyaml" "6.0.3" \
    "pyyaml-6.0.3.tar.gz" \
    "YAML parser for Python (required by igos-build)"

run_package "ninja" "ninja" "1.13.2" \
    "ninja-1.13.2.tar.gz" \
    "Small build system with a focus on speed"

run_package "meson" "meson" "1.10.1" \
    "meson-1.10.1.tar.gz" \
    "High-productivity build system"

# ============================================================================
# 8.60 — 8.73: System utilities + coreutils
# ============================================================================

# bash-completion (moved from tier:desktop to tier:core 2026-05-11): provides
# the pkg-config + completion-dir infrastructure that kmod, p11-kit, glib2,
# and systemd's configure-time probes look for. Without it, those packages
# silently skip installing their completion files.
run_package "bash-completion" "bash-completion" "2.17.0" \
    "bash-completion-2.17.0.tar.xz" \
    "Programmable tab-completion for Bash"

run_package "kmod" "kmod" "34.2" \
    "kmod-34.2.tar.xz" \
    "Kernel module utilities"

run_package "coreutils-core" "coreutils" "9.10" \
    "coreutils-9.10.tar.xz" \
    "GNU core utilities"

run_package "diffutils-core" "diffutils" "3.12" \
    "diffutils-3.12.tar.xz" \
    "File comparison utilities"

run_package "gawk-core" "gawk" "5.3.2" \
    "gawk-5.3.2.tar.xz" \
    "Pattern scanning and processing language"

run_package "findutils-core" "findutils" "4.10.0" \
    "findutils-4.10.0.tar.xz" \
    "File finding utilities"

run_package "groff" "groff" "1.23.0" \
    "groff-1.23.0.tar.gz" \
    "Document formatting system"

# FreeType (minimal) + unifont MUST build immediately before grub: grub's
# configure only enables build-time grub-mkfont (and thus compiles unicode.pf2)
# when FreeType is present, and only builds the font when unifont.pcf is present.
# Without them grub ships fontless and the gfxterm boot menu renders missing-glyph
# "?"/"@" TOFU blocks (install attempt #21 — a repeated regression). The full
# freetype2 (HarfBuzz/PNG/Brotli) is rebuilt later in the desktop tier and
# replaces this minimal copy. zlib/meson/ninja (this freetype's only needs) are
# already built above.
run_package "freetype-grub" "freetype-grub" "2.14.1" \
    "freetype-2.14.1.tar.xz" \
    "FreeType (minimal, enables GRUB build-time grub-mkfont)"

run_package "unifont" "unifont" "17.0.03" \
    "unifont-17.0.03.pcf.gz" \
    "GNU Unifont (unifont.pcf source for GRUB unicode.pf2)"

run_package "grub" "grub" "2.14" \
    "grub-2.14.tar.xz" \
    "GRand Unified Bootloader"

run_package "gzip-core" "gzip" "1.15" \
    "gzip-1.15.tar.xz" \
    "GNU compression utility"

run_package "iproute2" "iproute2" "6.18.0" \
    "iproute2-6.18.0.tar.xz" \
    "Networking and traffic control utilities"

run_package "kbd" "kbd" "2.9.0" \
    "kbd-2.9.0.tar.xz" \
    "Keyboard mapping utilities"

run_package "libpipeline" "libpipeline" "1.5.8" \
    "libpipeline-1.5.8.tar.gz" \
    "Pipeline manipulation library"

run_package "make-core" "make" "4.4.1" \
    "make-4.4.1.tar.gz" \
    "GNU build automation tool"

run_package "patch-core" "patch" "2.8" \
    "patch-2.8.tar.xz" \
    "File patching utility"

run_package "tar-core" "tar" "1.35" \
    "tar-1.35.tar.xz" \
    "Tape archiver"

run_package "texinfo-core" "texinfo" "7.2" \
    "texinfo-7.2.tar.xz" \
    "Documentation system"

# ============================================================================
# 8.75 — 8.76: Editors (LFS vim + InterGenOS nano)
# ============================================================================

run_package "vim" "vim" "9.2.1355" \
    "vim-9.2.1355.tar.gz" \
    "Vi IMproved text editor"

run_package "nano" "nano" "8.7.1" \
    "nano-8.7.1.tar.xz" \
    "Small, friendly text editor"

# ============================================================================
# 8.76 — 8.79: Python support + systemd + D-Bus
# ============================================================================

run_package "markupsafe" "markupsafe" "3.0.3" \
    "markupsafe-3.0.3.tar.gz" \
    "XML/HTML markup safe string library"

run_package "jinja2" "jinja2" "3.1.6" \
    "jinja2-3.1.6.tar.gz" \
    "Template engine for Python"

run_package "pyelftools" "pyelftools" "0.32" \
    "pyelftools-0.32.tar.gz" \
    "Pure-Python ELF + DWARF parser (build-time dep for systemd sd-boot)"

run_package "systemd" "systemd" "259.11" \
    "systemd-259.11.tar.gz" \
    "System and service manager"

run_package "dbus" "dbus" "1.16.2" \
    "dbus-1.16.2.tar.xz" \
    "Message bus system"

# ============================================================================
# 8.80 — 8.83: Final system utilities
# ============================================================================

run_package "man-db" "man-db" "2.13.1" \
    "man-db-2.13.1.tar.xz" \
    "Man page viewer and database"

run_package "procps-ng" "procps-ng" "4.0.6" \
    "procps-ng-4.0.6.tar.xz" \
    "Process monitoring utilities"

run_package "util-linux-core" "util-linux" "2.41.3" \
    "util-linux-2.41.3.tar.xz" \
    "System utilities"

run_package "e2fsprogs" "e2fsprogs" "1.47.3" \
    "e2fsprogs-1.47.3.tar.gz" \
    "Ext2/3/4 filesystem utilities"

# ============================================================================
# 8.84 — 8.86: Stripping and Cleanup
# ============================================================================

# --- 8.85: Stripping debug symbols — NOT DONE HERE, AND NOT DONE LATER ---
# Debug symbols are retained. They are useful for debugging segfaults and
# tracing issues during the later tier builds, and nothing downstream removes
# them. Swept 2026-08-21 across scripts/ and igos-build/: no debug-symbol
# stripping step exists in create-image.sh, in build-squashfs.sh, or anywhere
# else the pipeline runs, and none appears anywhere in this repository's
# history from its initial import forward. This note previously promised that
# create-image.sh would strip at image-packaging time; no such step is present,
# so the promise is removed rather than left describing behaviour the tree does
# not have.
#
# Decided 2026-08-21 — the posture that replaces it: strip at package-build
# time and keep the separated debug data as its own downloadable debug package
# on the mirror, so a user who needs symbols installs them and an image that
# does not need them does not carry them. That is a corpus-wide change to how
# every package is built, so it lands as a planned corpus rebuild and proves
# itself on the next from-scratch build, not as an edit to this driver. Until
# it lands, the shipped binaries carry their debug symbols — a known and
# deliberate state, recorded here so it is not mistaken for an oversight.
log "  8.85: Stripping — NOT PERFORMED (debug symbols retained; see the note above)"

# ============================================================================
# 8.86: Cleanup
# ============================================================================

log ">>> 8.86: Cleaning up"

# Remove temp files
rm -rf /tmp/{*,.*} 2>/dev/null || true

# Remove libtool .la files
find /usr/lib /usr/libexec -name \*.la -delete 2>/dev/null

# NOTE: LFS removes x86_64-lfs-linux-gnu* cross-compiler remnants here.
# InterGenOS uses x86_64-igos-linux-gnu for BOTH the cross-compiler and
# the final system, so there's nothing to remove — the triplet-named
# directories (e.g., /usr/libexec/gcc/x86_64-igos-linux-gnu/) contain
# the LIVE compiler, not remnants. Deleting them bricks GCC.
#
# If x86_64-pc-linux-gnu files exist, that indicates a build that used
# the wrong triplet somewhere.
PC_REMNANTS=$(find /usr -depth -name "$(uname -m)-pc-linux-gnu*" 2>/dev/null)
if [ -n "$PC_REMNANTS" ]; then
    log "warning: found x86_64-pc-linux-gnu files — triplet misconfiguration"
    log "  These should be x86_64-igos-linux-gnu. Investigate before continuing."
    echo "$PC_REMNANTS" | while IFS= read -r f; do log "    $f"; done
fi

# Remove tester user
userdel -r tester 2>/dev/null || true

# --- Temp-toolchain residue sweep -------------------------------------------
# The chapter 5-7 temporary toolchain installs files onto this live root, and a
# final package's DESTDIR deploy overlays its own files without deleting
# anything. So every path a final recipe deliberately drops keeps the temporary
# toolchain's copy: core/python removes idlelib + /usr/bin/idle3* from its
# DESTDIR (Python is built without tkinter, so IDLE cannot run) and the
# chapter-7 Python's copies stay; the final GCC ships its GDB pretty-printers
# under /usr/share/gdb/auto-load/ and the chapter-6 libstdc++ loader stays at
# /usr/lib/libstdc++.so.*-gdb.py.
#
# That residue is unowned content in the shipping tree. build-squashfs Step
# 4.85 fails closed on unowned files and stopped the 2026-08-15 from-scratch
# build with 166 findings, 163 of them this class (the temporary-Python paths
# plus the libstdc++ pretty-printer loader), all removed by hand. A
# from-scratch build rebuilds them every run, so the sweep runs here — the
# first point where every final core package's manifest exists to prove
# ownership, and long before the mint pays for the discovery.
#
# The sweep removes only paths that match a declared, reasoned pattern AND
# that no installed package's manifest records; it refuses to remove anything
# when it cannot read an ownership set. A non-zero exit stops the build.
log ">>> 8.87: Temp-toolchain residue sweep"
RESIDUE_SWEEP="/mnt/intergenos/scripts/ch8-residue-sweep.py"
RESIDUE_PATTERNS="/mnt/intergenos/config/ch8-residue-patterns.txt"
if [ -f "$RESIDUE_SWEEP" ] && [ -f "$RESIDUE_PATTERNS" ] \
        && command -v python3 >/dev/null 2>&1; then
    # No pipe on this invocation, deliberately: the driver's own tee captures
    # the sweep's stdout, and a `python3 … | sed` form would report the
    # PIPELINE's status. That is the same class of masked failure the
    # toolchain driver's phase calls carried.
    if ! python3 "$RESIDUE_SWEEP" \
            --root / \
            --package-db "${IGOS_PKG_DB:-/var/lib/igos/packages}" \
            --patterns "$RESIDUE_PATTERNS" \
            --record "${IGOS_LOGS}/ch8-residue-removed.txt"; then
        log "  error: temp-toolchain residue sweep failed — refusing to continue"
        exit 1
    fi
else
    log "  error: ch8-residue-sweep.py, its patterns file, or python3 is"
    log "         missing after Ch8 — the temp-toolchain residue cannot be"
    log "         proven cleared"
    exit 1
fi

log "  Cleanup complete"

# ============================================================================
# 8.88: PI-12 .PKGINFO backfill (post-python)
# ============================================================================
# The recipe-less core packages built BEFORE core/python (above) were archived
# while python3 was absent from this chroot, so pkg_archive's python3-guarded
# gen-pkginfo emit was skipped and those archives carry no .PKGINFO. python3
# now exists — stamp the MISSING ones (core tier; an archive whose only recipe
# is toolchain-tier is forced to core, since the staged archive is the FINAL
# core build — that held for glibc/m4/ncurses until their toolchain recipes
# were renamed to -tmp on 2026-08-25) so every staged archive is self-
# describing before the build-squashfs Step 4.7 sweep. inject-pkginfo stays a
# pure post-build loud detector; THIS is the in-build closure. Fail-loud.
log ">>> 8.88: PI-12 .PKGINFO backfill (post-python)"
BACKFILL="/mnt/intergenos/scripts/backfill-pkginfo.py"
if [ -f "$BACKFILL" ] && command -v python3 >/dev/null 2>&1; then
    if ! python3 "$BACKFILL" --archive-dir "${IGOS_PKG_ARCHIVES:-/var/lib/igos/archives}" \
        --repo-root /mnt/intergenos; then
        log "  error: .PKGINFO backfill failed — refusing to continue (PI-12)"
        exit 1
    fi
    log "  .PKGINFO backfill complete"
else
    log "  error: backfill-pkginfo.py or python3 missing after Ch8 — cannot close PI-12"
    exit 1
fi

# ============================================================================
# Summary
# ============================================================================

TOTAL_PACKAGES=$(ls /var/lib/igos/packages/ 2>/dev/null | wc -l)

log ""
log ">>> Chapter 8 build complete"
log "    Packages tracked: ${TOTAL_PACKAGES}"
log "    Archives: /var/lib/igos/archives/"
log "    Manifests: /var/lib/igos/packages/"
log "    finish: $(date)"
log ""
log "    Next: Chapter 9 (System Configuration)"
log "          Chapter 10 (Bootloader + Kernel)"
