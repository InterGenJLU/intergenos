#!/bin/bash
# intel-ucode post-install hook — refresh the early-load microcode image and
# the UKI on the target system.
#
# Fires at RUNTIME after pkm deploys the intel-ucode package (Forge install
# and `pkm upgrade` alike). Before this hook existed, a standalone
# intel-ucode upgrade updated /lib/firmware/intel-ucode/ only: nothing
# regenerated /boot/intel-ucode.img and nothing rebuilt the UKI, so the new
# microcode never reached the boot path until the next kernel install.
# (Decided 2026-07-24.)
#
# The linux-kernel package's post-install hook already owns the full
# boot-chain rebuild (microcode cpio regeneration for both vendors, FDE
# initramfs, ukify, MOK signing, retention prune). The correct behavior
# here is to CHAIN to that hook, not to reimplement any part of it — one
# rebuild path, one place it can be wrong.
#
# pkm provides env: PKM_PACKAGE_NAME, PKM_PACKAGE_VERSION, PKM_PACKAGE_ROOT.
# The chained kernel hook logs the triggering package name from that env.
#
# Best-effort, with one exception: a boot image the chained kernel hook
# REFUSED TO SIGN (its status 77, mok-signing.sh's MOK_REFUSED_EXIT) is passed
# on as 77, so the package manager reports this install as not finished and
# marks the package degraded — the new microcode is on disk but not in the
# image this machine boots. It used to be a warning and exit 0, so a microcode
# update reported installed while the boot image kept the old microcode
# (found by a second read, 2026-10-17). A fire of the chained hook that left
# the boot path stale (its status 78, BOOT_PATH_STALE_EXIT) is passed on as 78
# for the same reason, with its own sentence. Any other failure of the chained
# hook is passed on as 1, which the package manager reports as a warning; every
# other path exits 0.

set -uo pipefail

# Same persistent log file as the kernel hook — boot-chain operations keep
# one place to look during boot-time troubleshooting.
LOGFILE="${INTEL_UCODE_HOOK_LOG:-/var/log/intergen-kernel-postinstall.log}"
mkdir -p "$(dirname "$LOGFILE")" 2>/dev/null || true

log() {
    local msg="[intel-ucode:post-install] $*"
    echo "$msg" >&2
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') $msg" >> "$LOGFILE" 2>/dev/null || true
}

# Overridable so the preflight tests can run this script against a stand-in;
# on a machine this is the path the kernel package installs, and the package
# manager starts this hook with an environment that names none of these.
KERNEL_HOOK="${KERNEL_HOOK:-/var/lib/pkm/hooks/linux-kernel/post-install}"
MICROCODE_HELPER=/usr/lib/intergen/build-microcode-cpio.sh
MOK_REFUSED_EXIT=77
BOOT_PATH_STALE_EXIT=78

if [ "${PKM_KERNEL_PENDING:-}" = "1" ]; then
    log "linux-kernel is still to come; leaving the boot image for that step."
    exit 0
fi

if [ -x "$KERNEL_HOOK" ]; then
    log "chaining to $KERNEL_HOOK (microcode cpio regeneration + UKI rebuild for the installed kernel)"
    "$KERNEL_HOOK"
    KERNEL_HOOK_RC=$?
    if [ "$KERNEL_HOOK_RC" -eq 0 ]; then
        log "boot-chain refresh complete"
        exit 0
    fi
    if [ "$KERNEL_HOOK_RC" -eq "$MOK_REFUSED_EXIT" ]; then
        log "REFUSED: the boot image was NOT rebuilt (the kernel hook refused to sign it; its reason is"
        log "  above), so the new microcode is not in the image this machine boots. To finish it with the"
        log "  signing key passphrase in hand (the one set at install, not the MOK enrollment password):"
        log "  sudo pkm reinstall intel-ucode"
        exit "$MOK_REFUSED_EXIT"
    fi
    if [ "$KERNEL_HOOK_RC" -eq "$BOOT_PATH_STALE_EXIT" ]; then
        log "NOT FINISHED: the boot image was not brought up to date (the kernel hook's reasons are above),"
        log "  so the image this machine boots may not carry the new microcode. Once what they name is put"
        log "  right, at the console:"
        log "  sudo pkm reinstall intel-ucode"
        exit "$BOOT_PATH_STALE_EXIT"
    fi
    log "WARNING: chained kernel hook exited $KERNEL_HOOK_RC — the boot path may still carry the prior microcode image; manual re-run: sudo $KERNEL_HOOK"
    exit 1
fi

# Fallback: the kernel hook is not present. The expected case is
# first-install package ordering (intel-ucode extracts before linux-kernel;
# the kernel's own hook fires later in the same install and performs the
# full rebuild). Refresh the early-load image so a populated /boot carries
# current microcode; the UKI is NOT rebuilt on this path, and the log says so.
#
# Precondition check before attempting: the helper hard-fails when firmware
# is present but its tool is not (intel-ucode/ without iucode_tool, or
# amd-ucode/ without cpio) — under dependency-derived first-install order
# the firmware routinely lands before the tooling, so that failure shape is
# by-design sequencing, not an error. Skip with an info line instead of
# attempting and warning; the kernel hook regenerates everything later in
# the same install. A helper failure WITH preconditions met still warns.
helper_preconditions_met() {
    if [ -d /lib/firmware/intel-ucode ] \
        && ! [ -x /usr/sbin/iucode_tool ] \
        && ! command -v iucode_tool >/dev/null 2>&1; then
        return 1
    fi
    if [ -d /lib/firmware/amd-ucode ] && ! command -v cpio >/dev/null 2>&1; then
        return 1
    fi
    return 0
}

if [ -x "$MICROCODE_HELPER" ] && ! helper_preconditions_met; then
    log "$KERNEL_HOOK absent and microcode tooling not yet deployed (first-install ordering) — skipping; the kernel hook performs the full rebuild later in this install"
elif [ -x "$MICROCODE_HELPER" ]; then
    log "$KERNEL_HOOK absent — regenerating microcode cpios via $MICROCODE_HELPER (UKI not rebuilt on this path)"
    if OUTPUT_DIR=/boot "$MICROCODE_HELPER" >/dev/null 2>&1; then
        log "microcode cpios refreshed at /boot"
    else
        log "WARNING: $MICROCODE_HELPER failed (exit $?) — existing /boot microcode images left as-is"
    fi
elif command -v iucode_tool >/dev/null 2>&1; then
    # Same full-pack invocation as the build-time path: no --scan-system,
    # the kernel selects the matching signature at boot.
    log "$KERNEL_HOOK and $MICROCODE_HELPER absent — writing /boot/intel-ucode.img directly (UKI not rebuilt on this path)"
    rm -f /boot/intel-ucode.img
    if iucode_tool /lib/firmware/intel-ucode/ --write-earlyfw=/boot/intel-ucode.img; then
        log "/boot/intel-ucode.img written"
    else
        log "WARNING: iucode_tool failed (exit $?) — /boot/intel-ucode.img not regenerated"
    fi
else
    log "no rebuild tooling present (kernel hook, microcode helper, iucode_tool all absent) — firmware files deployed, boot image untouched"
fi

exit 0
