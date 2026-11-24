#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
# fde-init.sh — InterGenOS FDE (Full Disk Encryption) initramfs entry point
#
# Loaded by kernel as initrd entry point ONLY on installed systems where
# the root filesystem is wrapped in LUKS2. Wired into the UKI via
# scripts/build-fde-initramfs.sh (Phase D activation; see note below) per
# D-005 Option A's UKI-bundles-FDE-initramfs composition with D-001
# (LUKS-at-install v1.0 ratified opt-in encryption).
#
# Scope: prompt user for LUKS passphrase, open cryptsetup mapping, mount
# the unlocked root, switch_root into it. ~50 lines per D-005's
# implementation-backlog text: "custom busybox + cryptsetup-static; ~50
# lines of init in the spirit of installer/init/init.sh; only built and
# installed for LUKS-enabled installs."
#
# Plain (non-LUKS) installs do NOT use this script. Per 2026-04-09
# ratification (narrowed by D-001/D-005), plain installs boot with
# kernel-builtin storage drivers + PARTUUID + rootwait; the UKI's only
# bundled cpio for those is microcode (intel-ucode.img).
#
# Phase D ACTIVATION DEPENDENCY CHAIN (this script is foundational; the
# below pieces are required for the script to actually run on a user
# system):
#   1. packages/core/cryptsetup-static (NEW PACKAGE — not yet in tree;
#      mirror the packages/core/busybox-static pattern but for
#      cryptsetup, statically linked against json-c + popt +
#      libdevmapper)
#   2. installer/init/build-fde-initramfs.sh (NEW PACKAGER — mirror
#      build-initramfs.sh but bundling cryptsetup-static + dm_crypt +
#      ext4 + storage drivers; fde-init.sh as /init)
#   3. packages/core/linux-kernel/hooks/post-install.sh (EXISTING — extend
#      to detect LUKS install via /etc/crypttab presence; pass the
#      FDE initramfs cpio to ukify --initrd= instead of the plain
#      install's empty/microcode-only initramfs)
#   4. Forge installer/backend/disks.py (EXISTING — wire LUKS opt-in path
#      per D-001's "Opt-in encryption checkbox in Forge" backlog;
#      passphrase capture + LUKS2 format + /etc/crypttab write)

# ---- PID 1 never ends ------------------------------------------------------
# This script is the initramfs's /init, PID 1. When PID 1 ends the kernel
# panics ("Attempted to kill init!") and nothing typed at the console can go on
# with the boot. So PID 1 runs nothing that can fail: it runs the unlock steps
# as a child of its own under `set -e` (unlock_and_mount, at the end of this
# file). A step the child cannot finish (stop_with), and any command in it that
# fails, ends the child, never PID 1. PID 1 then prints why and how to go on,
# starts a recovery shell as its own child, and when that shell ends runs the
# steps again. Every step first checks whether it is already done -- a volume
# opened by hand is used, never opened a second time; a root mounted by hand is
# used -- so the boot goes on from the step that stopped. PID 1's last act is
# switch_root, once busybox's run-init -n has checked the root it switches to.
CRYPT_NAME=cryptroot
# The child's notes to PID 1, in the initramfs's own /run: the step it is on,
# why it stopped and how to go on, and the console log level it found.
STATE=/run/fde-init
step() { printf '%s\n' "$1" > "$STATE.step"; }
stop_with() {
    printf '%s\n' "$@" > "$STATE.why"
    exit 1
}

# ---- Setup pseudo-filesystems ----------------------------------------------
# Each mount is skipped when it is already there: the steps run again after a
# recovery shell.
setup_pseudo_filesystems() {
    step "mount /proc, /sys and /dev"
    mountpoint -q /proc || mount -t proc     none /proc
    mountpoint -q /sys  || mount -t sysfs    none /sys
    mountpoint -q /dev  || mount -t devtmpfs none /dev
    save_console_level

    # ---- Input drivers for passphrase entry (Directive #1, GBC004.3) -----------
    # Make USB keyboards work at the passphrase prompt. usbhid is the USB-HID
    # transport (CONFIG_USB_HID=y) and hid_generic is the catch-all HID->input
    # driver, now built into the kernel (CONFIG_HID_GENERIC=y) so it is always
    # present. This modprobe is belt-and-suspenders: a no-op when built-in (or
    # absent), and on any future =m path it loads the bundled module synchronously
    # so the keyboard is ready BEFORE cryptsetup reads the passphrase — there is no
    # udev coldplug in this busybox initramfs to do it. Without working input a
    # USB-keyboard-only user is locked out of their own encrypted disk (the worst
    # boot-path failure). Built-in i8042/atkbd keyboards (laptops) work regardless.
    for kbd_mod in usbhid hid_generic; do
        modprobe "$kbd_mod" 2>/dev/null || true
    done
}

# ---- ANSI color + console-quiet helpers (Directive #1, GBC004.3) -----------
# The kernel VT console interprets ANSI SGR escapes (the same mechanism systemd
# uses for its colored status output). Guard on a tty so a serial / redirected
# console degrades cleanly to plain text.
if [ -t 1 ]; then
    C_BANNER=$(printf '\033[1;33m')   # bold yellow — the passphrase banner box
    C_FIELD=$(printf '\033[1;36m')    # bold cyan   — the ENTER LUKS PASSPHRASE line
    C_OFF=$(printf '\033[0m')
else
    C_BANNER=''; C_FIELD=''; C_OFF=''
fi

# Quiet the kernel console (level 1 = emergency only) around the passphrase
# prompt so asynchronous printk — USB enumeration of external keyboards /
# receivers, the slow Logitech HID++ negotiation, etc. — cannot interleave with
# and obscure the prompt. Root-caused on the A12 (GBC004.2, 2026-06-21): those
# interleaving messages were benign external-USB enumeration, not faults.
# cryptsetup writes its own prompt to /dev/tty, which printk loglevel does not
# affect, so the prompt itself still shows. Saved value restored after unlock
# (best-effort; switch_root resets it anyway).
# The level is saved once, by the first run of the steps, to a file PID 1 and
# every later run read.
save_console_level() {
    [ -e "$STATE.printk" ] || awk '{print $1}' /proc/sys/kernel/printk > "$STATE.printk" 2>/dev/null || true
}
quiet_console() { echo 1 > /proc/sys/kernel/printk 2>/dev/null || true; }
restore_console() {
    level=$(cat "$STATE.printk" 2>/dev/null) || level=""
    [ -n "$level" ] && echo "$level" > /proc/sys/kernel/printk 2>/dev/null || true
}

# ---- Locate the LUKS volume ------------------------------------------------
# Source-of-truth: /etc/crypttab (Forge writes this at install). Fallback:
# kernel cmdline `cryptdev=` (operator override during boot).
locate_volume() {
    step "find the encrypted volume"
    CRYPT_DEV=$(awk -v n="$CRYPT_NAME" '$1==n {print $2}' /etc/crypttab 2>/dev/null || true)

    if [ -z "$CRYPT_DEV" ]; then
        for arg in $(cat /proc/cmdline); do
            case "$arg" in
                cryptdev=*) CRYPT_DEV="${arg#cryptdev=}" ;;
            esac
        done
    fi

    if [ -z "$CRYPT_DEV" ]; then
        stop_with \
            "No encrypted volume is named: this initramfs has no /etc/crypttab line for $CRYPT_NAME and the kernel command line has no cryptdev=." \
            "To go on, open it by hand -- cryptsetup open <device> $CRYPT_NAME ('cat /proc/partitions' lists the devices) -- then type exit: the boot mounts it and continues." \
            "Typing exit without opening it looks for a named volume again."
    fi

    # Wait briefly + retry while storage enumerates (udev-less, so the node may not
    # exist yet AND the blkid scan may not see the partition on the first pass).
    i=0
    RESOLVED=""
    while [ "$i" -lt 30 ]; do
        RESOLVED=$(resolve_crypt_dev "$CRYPT_DEV" | head -1)
        [ -n "$RESOLVED" ] && [ -e "$RESOLVED" ] && break
        sleep 1
        i=$((i + 1))
    done
    if [ -z "$RESOLVED" ] || [ ! -e "$RESOLVED" ]; then
        stop_with \
            "The encrypted volume '$CRYPT_DEV' could not be resolved to a device node after 30s (cryptsetup luksUUID scan of /proc/partitions + busybox blkid + /dev/disk/by-* all empty)." \
            "To go on, find it with 'cat /proc/partitions' and 'blkid', open it by hand -- cryptsetup open <device> $CRYPT_NAME -- then type exit: the boot mounts it and continues." \
            "Typing exit without opening it looks for the volume again, for another 30s."
    fi
    CRYPT_DEV="$RESOLVED"
}

# Resolve a UUID=/PARTUUID=/LABEL= reference to a concrete device node. This
# initramfs has NO udev, so /dev/disk/by-* is never populated, AND the only
# `blkid` here is the BUSYBOX applet — which does NOT implement util-linux's
# lookup flags (-U/-L) or `-o device`/`-s` output selectors, and does not
# reliably probe crypto_LUKS. The earlier `blkid -U <uuid>` resolver therefore
# returned nothing for the `UUID=<luks-uuid>` form Forge bakes into crypttab +
# the cryptdev= cmdline, so the wait below always FATAL'd (GBC004.3 A12).
#
# Resolve by SCANNING the block devices ourselves (enumerated from
# /proc/partitions — present without udev) and matching each one's identity:
#   UUID=    -> cryptsetup luksUUID (bundled + LUKS-authoritative; the cryptdev
#               UUID IS the LUKS header UUID, == blkid's crypto_LUKS UUID), then
#               a per-device busybox-blkid UUID parse for a non-LUKS fs UUID.
#   LABEL=/PARTUUID= -> per-device busybox-`blkid <dev>` tag parse.
# Each branch keeps the util-linux-blkid + /dev/disk/by-* fallbacks for any
# future udev/full-blkid context. A raw /dev/... path passes straight through.
# Prints the node on stdout, nothing if unresolved.
_blockdevs() { awk 'NR>2 && $4 != "" {print "/dev/" $4}' /proc/partitions 2>/dev/null; }
# Extract a tag (UUID/LABEL/PARTUUID) from busybox `blkid <dev>` KEY="val" output.
_blkid_tag() { blkid "$1" 2>/dev/null | sed -n "s/.*[[:space:]]$2=\"\\([^\"]*\\)\".*/\\1/p" | head -1; }
resolve_crypt_dev() {
    case "$1" in
        UUID=*)
            want="${1#UUID=}"
            # cryptsetup is the authoritative LUKS-UUID resolver (busybox blkid
            # cannot do it). The cryptdev UUID Forge bakes is the LUKS header UUID.
            for d in $(_blockdevs); do
                [ -b "$d" ] || continue
                got=$(cryptsetup luksUUID "$d" 2>/dev/null) && [ "$got" = "$want" ] && { printf '%s\n' "$d"; return 0; }
            done
            # Non-LUKS fs-UUID fallback (defensive) + future udev/util-linux paths.
            for d in $(_blockdevs); do
                [ "$(_blkid_tag "$d" UUID)" = "$want" ] && { printf '%s\n' "$d"; return 0; }
            done
            blkid -U "$want" 2>/dev/null && return 0
            [ -e "/dev/disk/by-uuid/$want" ] && printf '%s\n' "/dev/disk/by-uuid/$want"
            ;;
        LABEL=*)
            want="${1#LABEL=}"
            for d in $(_blockdevs); do
                [ "$(_blkid_tag "$d" LABEL)" = "$want" ] && { printf '%s\n' "$d"; return 0; }
            done
            blkid -L "$want" 2>/dev/null && return 0
            [ -e "/dev/disk/by-label/$want" ] && printf '%s\n' "/dev/disk/by-label/$want"
            ;;
        PARTUUID=*)
            want="${1#PARTUUID=}"
            for d in $(_blockdevs); do
                [ "$(_blkid_tag "$d" PARTUUID)" = "$want" ] && { printf '%s\n' "$d"; return 0; }
            done
            [ -e "/dev/disk/by-partuuid/$want" ] && printf '%s\n' "/dev/disk/by-partuuid/$want"
            ;;
        *)
            # Already a concrete path (e.g. /dev/sda2 from a raw cryptdev=).
            printf '%s\n' "$1"
            ;;
    esac
}

# ---- Read /etc/crypttab options field (field 4) ----------------------------
# D-001 EXPERIMENTAL wiring (operator Option A 2026-05-18T22:52Z):
# crypttab field 4 carries a comma-separated options list. The "tpm2"
# token enables the TPM2 sealed-key unlock attempt; "fido2" enables
# the FIDO2 hmac-secret unlock attempt. Both are EXPERIMENTAL per
# D-001 ratified scope. Default (no tokens) = passphrase only, same
# behavior as Phase D foundational artifact.
read_unlock_options() {
    step "read the unlock options"
    CRYPT_OPTS=$(awk -v n="$CRYPT_NAME" '$1==n {print $4}' /etc/crypttab 2>/dev/null || true)
    USE_TPM2="no"
    USE_FIDO2="no"
    case ",$CRYPT_OPTS," in
        *,tpm2,*)  USE_TPM2="yes" ;;
    esac
    case ",$CRYPT_OPTS," in
        *,fido2,*) USE_FIDO2="yes" ;;
    esac
    mkdir -p "$ESP_MOUNT"
}

# ---- Mount ESP for sealed-key metadata (TPM2 / FIDO2 paths only) -----------
# fde-init.sh classically does not touch the ESP — passphrase unlock has
# no metadata to read. EXPERIMENTAL unlock methods store small public-
# only metadata on ESP at /intergen/tpm2/ + /intergen/fido2/. The files
# are NOT secrets: a TPM2 sealed blob is useless without the TPM that
# sealed it; a FIDO2 credential+nonce is useless without the physical
# token. Mount ESP read-only at /esp, read metadata, leave mounted until
# switch_root (systemd will re-mount at /boot/efi via fstab post-handoff).
ESP_MOUNT=/esp

mount_esp_readonly() {
    # Strategy: try canonical label IGOS_ESP first (D-001/I-E sets this on
    # fresh installs via mkfs.fat -F32 -n IGOS_ESP). Fallback: scan FAT32
    # partitions for /intergen/ subdir (handles pre-label installs +
    # operator-renamed media).
    dev=$(blkid -L IGOS_ESP 2>/dev/null)
    if [ -n "$dev" ]; then
        if mount -t vfat -o ro "$dev" "$ESP_MOUNT" 2>/dev/null; then
            return 0
        fi
    fi
    for d in /dev/sd[a-z][0-9]* /dev/vd[a-z][0-9]* \
             /dev/nvme[0-9]n[0-9]p[0-9]* /dev/mmcblk[0-9]p[0-9]*; do
        [ -b "$d" ] || continue
        if mount -t vfat -o ro "$d" "$ESP_MOUNT" 2>/dev/null; then
            if [ -d "$ESP_MOUNT/intergen" ]; then
                return 0
            fi
            umount "$ESP_MOUNT" 2>/dev/null
        fi
    done
    return 1
}

# ---- TPM2 unlock attempt (EXPERIMENTAL) ------------------------------------
# Reads ESP-side sealed-key blob {primary.ctx, secret.pub, secret.priv},
# runs tpm2_load + tpm2_unseal against the system's TPM2 device with
# PCR0+PCR7 policy (firmware + Secure Boot state). Emits the unsealed
# secret on stdout via process substitution, piped to cryptsetup-static
# --key-file=-. Falls through on ANY failure (no chip, broken seal,
# wrong PCRs from firmware update, missing tools, etc.) — never gates
# the boot.
try_tpm2_unlock() {
    [ "$USE_TPM2" = "yes" ] || return 1
    # Load TPM2 modules — bundled in I-D extension to build-fde-initramfs.sh.
    # Failures are non-fatal (modprobe may report missing module on a host
    # without TPM hardware or on initramfs predating I-D — the /dev/tpmrm0
    # check below catches the absence either way).
    for mod in tpm tpm_tis tpm_crb; do
        modprobe "$mod" 2>/dev/null || true
    done
    [ -c /dev/tpmrm0 ] || {
        echo "[fde-init][EXPERIMENTAL TPM2] /dev/tpmrm0 not present — skipping"
        return 1
    }
    if ! command -v tpm2_unseal >/dev/null 2>&1; then
        echo "[fde-init][EXPERIMENTAL TPM2] tpm2-tools-static not in initramfs — skipping"
        return 1
    fi
    if ! mount_esp_readonly; then
        echo "[fde-init][EXPERIMENTAL TPM2] could not mount ESP — skipping"
        return 1
    fi
    tpm2_dir="$ESP_MOUNT/intergen/tpm2"
    for f in primary.ctx secret.pub secret.priv; do
        if [ ! -f "$tpm2_dir/$f" ]; then
            echo "[fde-init][EXPERIMENTAL TPM2] missing $tpm2_dir/$f — skipping"
            return 1
        fi
    done

    echo "[fde-init][EXPERIMENTAL TPM2] attempting unlock via sealed key (PCR0+PCR7)"
    # tpm2_load needs a context output for the loaded object; tpm2_unseal
    # then reads from that loaded object and emits the unsealed bytes.
    if ! tpm2_load -C "$tpm2_dir/primary.ctx" \
                   -u "$tpm2_dir/secret.pub" \
                   -r "$tpm2_dir/secret.priv" \
                   -c /tmp/sealed.ctx >/dev/null 2>&1; then
        echo "[fde-init][EXPERIMENTAL TPM2] tpm2_load failed — falling through"
        return 1
    fi
    # tpm2_unseal needs PCR-policy auth since the seal was created with
    # --policy=<pcr_policy> at install time (disks.py:_tpm2_seal_random_key
    # tpm2_create --policy={PCR_POLICY}). Without -p pcr:..., tpm2_unseal
    # returns policy-check failure on PCR-bound objects regardless of
    # whether the live PCRs actually match. Per tpm2-tools man page
    # canonical PCR-policy unseal example: `tpm2_unseal -c seal.ctx -p
    # pcr:sha256:0,1,2,3` — the -p arg satisfies the policy directly
    # without needing a separate tpm2_startauthsession at unseal time.
    #
    # PCR set MUST match install-time TPM2_SEAL_PCRS constant in
    # installer/backend/disks.py:120 ("sha256:0,7" = PCR0 firmware +
    # PCR7 Secure Boot state).
    if tpm2_unseal -c /tmp/sealed.ctx -p "pcr:sha256:0,7" \
            | cryptsetup open --key-file=- "$CRYPT_DEV" "$CRYPT_NAME" 2>/dev/null; then
        echo "[fde-init][EXPERIMENTAL TPM2] unlock succeeded"
        rm -f /tmp/sealed.ctx 2>/dev/null || true
        return 0
    fi
    echo "[fde-init][EXPERIMENTAL TPM2] tpm2_unseal | cryptsetup failed (PCR drift? broken seal?) — falling through"
    rm -f /tmp/sealed.ctx 2>/dev/null || true
    return 1
}

# ---- FIDO2 unlock attempt (EXPERIMENTAL) -----------------------------------
# Reads ESP-side {cred_id, stored_nonce}, waits up to 30s for a USB
# FIDO2 token to enumerate, runs fido2-assert with hmac-secret extension
# using the stored nonce. The HMAC output is the LUKS keyslot key
# (added at install time by D-001/I-E fido2_enroll_token). Operator
# must TOUCH the token within the assertion timeout (token vendor's
# user-presence timer; typically 30-60s). Falls through on any failure.
try_fido2_unlock() {
    [ "$USE_FIDO2" = "yes" ] || return 1
    # Load USB-HID modules — bundled in I-D extension to
    # build-fde-initramfs.sh. Without these, FIDO2 USB tokens don't
    # enumerate as /dev/hidraw* devices.
    for mod in usbhid hid_generic; do
        modprobe "$mod" 2>/dev/null || true
    done
    if ! command -v fido2-assert >/dev/null 2>&1; then
        echo "[fde-init][EXPERIMENTAL FIDO2] fido2-tools-static not in initramfs — skipping"
        return 1
    fi
    if ! mount_esp_readonly; then
        echo "[fde-init][EXPERIMENTAL FIDO2] could not mount ESP — skipping"
        return 1
    fi
    fido2_dir="$ESP_MOUNT/intergen/fido2"
    for f in cred_id stored_nonce; do
        if [ ! -f "$fido2_dir/$f" ]; then
            echo "[fde-init][EXPERIMENTAL FIDO2] missing $fido2_dir/$f — skipping"
            return 1
        fi
    done

    echo "[fde-init][EXPERIMENTAL FIDO2] attempting unlock — plug your security token + touch when it blinks"
    # Wait up to 30s for a FIDO2 token /dev/hidraw* to appear (the
    # libfido2 enumerate path watches for HID class FIDO devices).
    i=0
    token_dev=""
    while [ "$i" -lt 30 ]; do
        token_dev=$(fido2-token -L 2>/dev/null | head -1 | awk '{print $1}')
        [ -n "$token_dev" ] && break
        sleep 1
        i=$((i + 1))
    done
    if [ -z "$token_dev" ]; then
        echo "[fde-init][EXPERIMENTAL FIDO2] no FIDO2 token detected within 30s — falling through"
        return 1
    fi

    # fido2-assert hmac-secret call. Per libfido2 fido2-assert(1) man page
    # (Yubico/libfido2 main man/fido2-assert.1), input format with -h /
    # --hmac-secret is 4 stdin lines:
    #   1. client data hash (base64 blob)
    #   2. relying party id (UTF-8 string)
    #   3. credential id (base64 blob)
    #   4. hmac salt (base64 blob)
    # Output format is 7 lines, NO field prefixes, all base64 (except
    # line 2 = RP id UTF-8). Line 6 (1-indexed) is the hmac secret
    # (base64 blob).
    #
    # Earlier implementation had THREE defects: missing --hmac-secret
    # flag (extension never invoked); stdin was raw nonce file (single
    # line, wrong shape); output parsed via `awk /^hmac-secret/` +
    # `xxd -r -p` (no such prefix exists + output is base64 not hex).
    # Result: FIDO2 unlock fell through silently at every boot. Fixed
    # per windows-docs-coordinator 2026-05-19T01:35:56Z FDE self-audit
    # + verbatim libfido2 man-page re-fetch.
    cdh_b64=$(head -c 32 /dev/urandom | base64 | tr -d '\n')
    cred_id_b64=$(base64 -w 0 < "$fido2_dir/cred_id")
    nonce_b64=$(base64 -w 0 < "$fido2_dir/stored_nonce")
    if [ -z "$cdh_b64" ] || [ -z "$cred_id_b64" ] || [ -z "$nonce_b64" ]; then
        echo "[fde-init][EXPERIMENTAL FIDO2] failed to build fido2-assert stdin (empty cdh/cred_id/nonce) — falling through"
        return 1
    fi

    fido2_out=$(printf '%s\n%s\n%s\n%s\n' \
            "$cdh_b64" "intergenos" "$cred_id_b64" "$nonce_b64" \
        | fido2-assert -G --hmac-secret -h "$token_dev" 2>/dev/null) || {
        echo "[fde-init][EXPERIMENTAL FIDO2] fido2-assert returned non-zero (token-not-touched? wrong token? firmware changed?) — falling through"
        return 1
    }

    # Output line 6 (0-indexed via sed: line 6) = base64 hmac secret.
    # Defensive: verify output has at least 6 lines + that line 6 is
    # non-empty before piping to base64 -d → cryptsetup.
    hmac_b64=$(printf '%s\n' "$fido2_out" | sed -n '6p')
    if [ -z "$hmac_b64" ]; then
        line_count=$(printf '%s\n' "$fido2_out" | wc -l)
        echo "[fde-init][EXPERIMENTAL FIDO2] fido2-assert output line 6 empty (got $line_count lines; expected >=6 with --hmac-secret) — falling through"
        return 1
    fi

    # base64 -d + cryptsetup open in a single pipeline so cryptsetup
    # never sees an empty stream (which would be a non-failure no-op
    # before triggering the passphrase fallback).
    if printf '%s' "$hmac_b64" | base64 -d 2>/dev/null \
            | cryptsetup open --key-file=- "$CRYPT_DEV" "$CRYPT_NAME" 2>/dev/null; then
        echo "[fde-init][EXPERIMENTAL FIDO2] unlock succeeded"
        return 0
    fi
    echo "[fde-init][EXPERIMENTAL FIDO2] base64 decode or cryptsetup open failed (wrong token? slot mismatch?) — falling through"
    return 1
}

# ---- Unlock attempt chain: TPM2 → FIDO2 → passphrase ----------------------
# D-001 EXPERIMENTAL unlock methods run BEFORE the interactive
# passphrase prompt so successful TPM2/FIDO2 unlocks skip the prompt
# entirely. ANY failure of an EXPERIMENTAL method falls through to the
# next one; passphrase is always the final fallback. Passphrase remains
# the only NON-experimental path + the only path that requires no
# extra hardware/software state on the system.
unlock_volume() {
    read_unlock_options
    step "unlock the encrypted volume"
    echo ""
    echo "  InterGenOS — encrypted root unlock"
    echo ""

    UNLOCKED="no"
    if try_tpm2_unlock; then
        UNLOCKED="yes"
    elif try_fido2_unlock; then
        UNLOCKED="yes"
    fi

    # Unmount ESP if we mounted it (TPM2 / FIDO2 paths). systemd will
    # re-mount it at /boot/efi post-switch_root via fstab.
    if mountpoint -q "$ESP_MOUNT" 2>/dev/null; then
        umount "$ESP_MOUNT" 2>/dev/null || true
    fi

    if [ "$UNLOCKED" = "no" ]; then
        # Quiet the kernel console + print an unmistakable colored banner so the
        # passphrase prompt is obvious and not buried under USB-enumeration printk
        # (Directive #1). cryptsetup writes its own prompt to /dev/tty, which the
        # printk loglevel does not affect, so the prompt itself still shows.
        quiet_console
        echo ""
        printf '%s#############################################%s\n' "$C_BANNER" "$C_OFF"
        printf '%s####        %sENTER LUKS PASSPHRASE%s%s        ####%s\n' \
            "$C_BANNER" "$C_FIELD" "$C_OFF" "$C_BANNER" "$C_OFF"
        printf '%s#############################################%s\n' "$C_BANNER" "$C_OFF"
        echo ""
        echo "  Unlock the encrypted root to continue booting InterGenOS."
        echo ""

        # cryptsetup open prompts on /dev/tty by default; passphrase entry is
        # interactive. --tries 1 makes each start of cryptsetup one passphrase
        # entry (its default is 3), so the 3 attempts here are 3 entries; then
        # the recovery shell.
        attempts=0
        until cryptsetup open --tries 1 "$CRYPT_DEV" "$CRYPT_NAME"; do
            rc=$?
            attempts=$((attempts + 1))
            if [ "$attempts" -ge 3 ]; then
                restore_console
                stop_with \
                    "The volume did not open after 3 passphrase attempts (cryptsetup exited $rc the last time; its messages are above)." \
                    "To go on, either open it by hand -- cryptsetup open $CRYPT_DEV $CRYPT_NAME -- then type exit: the boot mounts it and continues;" \
                    "or type exit alone: you are asked for the passphrase again, 3 more attempts."
            fi
            echo "[fde-init] The volume did not open (cryptsetup exited $rc; its message is above). Attempt $((attempts + 1)) of 3."
        done
        restore_console
    fi
}

# ---- Mount the unlocked root + handoff -------------------------------------
mount_root() {
    step "mount the unlocked root"
    mkdir -p /newroot
    if ! mountpoint -q /newroot; then
        if ! mount "/dev/mapper/$CRYPT_NAME" /newroot; then
            stop_with \
                "mount /dev/mapper/$CRYPT_NAME -> /newroot failed (its message is above)." \
                "To go on, either mount it by hand at /newroot (for example read-only: mount -o ro /dev/mapper/$CRYPT_NAME /newroot), then type exit: the boot continues from it;" \
                "or type exit alone: the mount is tried again."
        fi
    fi

    # switch_root empties this initramfs before it starts the root's init, so
    # an init it cannot start would end PID 1 with nothing left to recover with.
    # run-init -n is the same busybox code as switch_root, run as a dry run in
    # a child: the same checks, and that /sbin/init inside the root has its
    # execute permission. It does not start the init: one that has the bit and
    # still cannot be executed (an empty or truncated file, a missing
    # interpreter) passes, and switch_root then ends PID 1.
    step "check the root's /sbin/init"
    if ! run-init -n /newroot /sbin/init; then
        stop_with \
            "/newroot holds no /sbin/init that can run (run-init's message is above): it may not be this system's root volume, and switching to it would end the boot." \
            "To go on: umount /newroot, cryptsetup close $CRYPT_NAME, open the right volume -- cryptsetup open <device> $CRYPT_NAME -- then type exit: the boot mounts it and continues." \
            "Typing exit alone checks /newroot again."
    fi

    step "move /proc, /sys and /dev into the root"
    mountpoint -q /newroot/proc || mount --move /proc /newroot/proc
    mountpoint -q /newroot/sys  || mount --move /sys  /newroot/sys
    mountpoint -q /newroot/dev  || mount --move /dev  /newroot/dev
}

# ---- The steps, and PID 1 ---------------------------------------------------
# A volume already open under $CRYPT_NAME (opened by hand in a recovery shell,
# or by an earlier run of these steps) is used as it is.
unlock_and_mount() {
    setup_pseudo_filesystems
    if cryptsetup status "$CRYPT_NAME" >/dev/null 2>&1; then
        echo "[fde-init] /dev/mapper/$CRYPT_NAME is already open; using it."
    else
        locate_volume
        unlock_volume
    fi
    mount_root
}

# PID 1 runs no `set -e` of its own and nothing here can end it: the steps run
# in a child; when it stops, PID 1 prints its lines (or, for a command that
# failed, the step and the status), runs the recovery shell as its child, and
# runs the steps again when the shell ends.
while :; do
    rm -f "$STATE.why"
    ( set -e; unlock_and_mount )
    rc=$?
    [ "$rc" -eq 0 ] && break
    restore_console
    if [ -s "$STATE.why" ]; then
        while IFS= read -r line; do
            echo "[fde-init] $line"
        done < "$STATE.why"
    else
        failed_step=$(cat "$STATE.step" 2>/dev/null) || failed_step="(not recorded)"
        echo "[fde-init] The step '$failed_step' stopped: a command in it failed with status $rc (its message is above)."
        echo "[fde-init] To go on, finish that step by hand if it needs it, then type exit: the boot runs the step again and continues from it."
    fi
    echo "[fde-init] Recovery shell: when you type exit, the boot goes on as the lines above say."
    /bin/sh
    sleep 1
done

# Handoff to systemd (or whatever /sbin/init resolves to on the rootfs)
exec switch_root /newroot /sbin/init
