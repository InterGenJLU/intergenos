#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
# /init — InterGenOS live-boot dispatcher (custom 100-line initramfs entry point)
#
# Loaded by kernel as initrd entry point. Resolves the live-boot squashfs,
# sets up overlayfs root, dispatches to live GNOME desktop OR Forge installer
# based on `igos.mode=` kernel cmdline.
#
# Q-INIT resolved 2026-05-05/06: April-10 custom-init stands. UKI wraps this
# initramfs via systemd-stub + objcopy + sbsign (NK#1 PIV slot 9c).
#
# Q-PERSISTENCE resolved: off by default for v1.0.
# Q-DM-VERITY: planned for v1.x.
#
# Use of busybox-static for the userland inside this initramfs is intentional:
# minimal attack surface, no glibc dependency in the early-boot envelope.

# ---- PID 1 never ends ------------------------------------------------------
# This script is the initramfs's /init, PID 1. When PID 1 ends the kernel
# panics ("Attempted to kill init!") and nothing typed at the console can go on
# with the boot. So PID 1 runs nothing that can fail: it runs the boot steps as
# a child of its own under `set -e` (boot_live, at the end of this file). A step
# the child cannot finish (stop_with), a verity refusal (refuse), and any
# command in it that fails end the child, never PID 1. PID 1 then prints why:
#   - after a stop or a failed command, how to go on; it starts a recovery shell
#     as its own child, and when that shell ends runs the steps again. A medium
#     already mounted at /run/iso is used as it is; everything built on it --
#     the verity device, the live filesystem, the overlay root -- is taken down
#     and built again, so it is verified again and written once;
#   - after a verity refusal, that the boot stops here: the steps never run
#     again, so nothing on this medium is started. A shell is offered to look
#     around; when it ends, PID 1 prints the refusal again.
# PID 1's last act is switch_root, once busybox's run-init -n has checked the
# root it switches to.
# The child's notes to PID 1, in the initramfs's own /run: the step it is on,
# why it stopped and how to go on, or why the medium is refused.
STATE=/run/live-init
step() { printf '%s\n' "$1" > "$STATE.step"; }
stop_with() {
    printf '%s\n' "$@" > "$STATE.why"
    exit 1
}
refuse() {
    printf '%s\n' "$@" > "$STATE.refused"
    exit 1
}

info() {
    echo "[init] $*"
}

# ---- Mount essential virtual filesystems -----------------------------------
# Each mount is skipped when it is already there: the steps run again after a
# recovery shell.
setup_pseudo_filesystems() {
    step "mount /proc, /sys and /dev"
    mountpoint -q /proc || mount -t proc     -o nosuid,noexec,nodev proc     /proc
    mountpoint -q /sys  || mount -t sysfs    -o nosuid,noexec,nodev sysfs    /sys
    mountpoint -q /dev  || mount -t devtmpfs -o nosuid             devtmpfs  /dev
}

# ---- Parse cmdline ---------------------------------------------------------
# `igos.mode=` selects the userspace dispatch:
#   live         -> live GNOME desktop (intergenos autologin)
#   install-gui  -> auto-launch Forge GUI installer (skips GNOME shell)
#   install-tui  -> auto-launch Forge TUI declarative-builder on tty1
read_mode() {
    step "read the boot mode"
    MODE=$(awk -v RS=' ' '/^igos\.mode=/ {sub(/^igos\.mode=/, ""); print}' /proc/cmdline)
    [ -n "$MODE" ] || MODE=live
    case "$MODE" in
        live|install-gui|install-tui) ;;
        *) stop_with \
            "The kernel command line names igos.mode=$MODE; this medium boots igos.mode=live, install-gui or install-tui." \
            "To go on, restart the machine and pick one of the medium's boot entries, or, where the command line can be edited, set igos.mode= to one of the three." \
            "Typing exit runs the boot again from the start, and it stops here again: the command line does not change while the machine runs." ;;
    esac
    info "boot mode: $MODE"
}

# ---- Load required modules -------------------------------------------------
# These modules are present in the initramfs cpio (see
# installer/init/build-initramfs.sh — sibling file in this directory; invoked
# from scripts/chroot-build-bootloader.sh during phase_bootloader).
# squashfs: read-only root filesystem
# overlay:  writable upper layer over squashfs
# loop:     squashfs is loop-mounted off the ISO
load_modules() {
    step "load the live medium's modules"
    for mod in squashfs overlay loop isofs vfat; do
        modprobe "$mod" 2>/dev/null || info "module $mod not loadable (may be built-in)"
    done
}

# ---- Locate ISO live filesystem --------------------------------------------
# Strategy modeled on Debian-live / Ubuntu / Arch live discovery:
#   1. Fast path: try canonical label `IGOS_LIVE` via blkid.
#   2. Slow path: scan block devices for `/live/filesystem.squashfs` — the
#      authoritative artifact regardless of how the media is labeled.
# This survives user-renamed media (USB stick reformatted to a different
# label, etc.) and matches real-distro behavior. Retry loop accommodates
# slow USB enumeration on some firmware.
find_live_device() {
    # Fast path: canonical label
    local dev
    dev=$(blkid -L IGOS_LIVE 2>/dev/null)
    if [ -n "$dev" ]; then
        echo "$dev"
        return 0
    fi

    # Slow path: scan all block devices for /live/filesystem.squashfs
    local d tmpdir
    tmpdir=$(mktemp -d 2>/dev/null) || tmpdir=/tmp/scan-live
    mkdir -p "$tmpdir"
    for d in /dev/sd[a-z][0-9]* /dev/vd[a-z][0-9]* /dev/sr[0-9]* \
             /dev/nvme[0-9]n[0-9]p[0-9]* /dev/mmcblk[0-9]p[0-9]*; do
        [ -b "$d" ] || continue
        if mount -t auto -o ro "$d" "$tmpdir" 2>/dev/null; then
            if [ -f "$tmpdir/live/filesystem.squashfs" ]; then
                umount "$tmpdir" 2>/dev/null
                rmdir "$tmpdir" 2>/dev/null
                echo "$d"
                return 0
            fi
            umount "$tmpdir" 2>/dev/null
        fi
    done
    rmdir "$tmpdir" 2>/dev/null
    return 1
}

# ---- Mount ISO -------------------------------------------------------------
# A medium already mounted at /run/iso -- by an earlier run of these steps, or
# by hand in the recovery shell -- is used as it is: what it holds is verified
# below either way.
mount_medium() {
    step "find and mount the live medium"
    mkdir -p /run/iso /run/squashfs /run/overlay
    if mountpoint -q /run/iso; then
        info "a medium is already mounted at /run/iso; using it"
    else
        ISO_DEV=""
        for tries in 1 2 3 4 5 6 7 8 9 10; do
            ISO_DEV=$(find_live_device) && [ -n "$ISO_DEV" ] && break
            sleep 1
        done
        if [ -z "$ISO_DEV" ]; then
            stop_with \
                "The live medium was not found: after 10 tries a second apart, no device the scan reads (the partitions of sd, vd, nvme and mmcblk disks, and sr drives) holds /live/filesystem.squashfs." \
                "To go on, either mount the medium by hand -- mount -o ro <device> /run/iso ('cat /proc/partitions' lists the devices) -- then type exit: the boot verifies what it holds and continues;" \
                "or attach the medium and type exit alone: the boot looks for it again, 10 tries a second apart."
        fi
        info "ISO device: $ISO_DEV"
        if ! mount -o ro "$ISO_DEV" /run/iso; then
            stop_with \
                "mount $ISO_DEV at /run/iso failed (its message is above)." \
                "To go on, either mount the medium by hand -- mount -o ro <device> /run/iso -- then type exit: the boot verifies what it holds and continues;" \
                "or type exit alone: the boot looks for the medium and mounts it again."
        fi
    fi

    SQUASHFS_PATH=/run/iso/live/filesystem.squashfs
    if [ ! -f "$SQUASHFS_PATH" ]; then
        stop_with \
            "The medium mounted at /run/iso holds no $SQUASHFS_PATH." \
            "To go on, umount /run/iso, mount the live medium there by hand -- mount -o ro <device> /run/iso -- then type exit: the boot verifies what it holds and continues;" \
            "or umount /run/iso and type exit: the boot looks for the medium again." \
            "Typing exit alone checks the same medium again."
    fi
}

# ---- Verify + mount squashfs (dm-verity — the SOLE boot-trust path) --------
# The UKI signature (Secure Boot) covers init.sh + initramfs + cmdline only.
# /live/filesystem.squashfs lives outside the UKI; without independent
# verification, an attacker swapping the squashfs on the media yields a
# trusted-boot to malicious payload.
#
# dm-verity (sole path): the UKI's sealed cmdline carries
# `igos.verity.roothash=<HEX>`. scripts/build-squashfs.sh emits
# /live/filesystem.verity (a merkle hashtree) alongside the squashfs;
# veritysetup-static activates a dm-verity device pointing at the squashfs
# + hashtree, and the kernel verifies each 4 KiB block as it's read.
# Zero up-front cost; tampered block reads fail at the kernel level with
# EIO. (Replaced the prior 73-second whole-file sha256sum that dominated
# click-to-desktop latency — lever 4, 2026-05-28.)
#
# There is NO unauthenticated fallback (S3-F1, decided
# 2026-07-08): a missing roothash means this is not a release boot, and
# init REFUSES to mount an unverifiable squashfs (see the else-branch
# below). The ONLY sanctioned unverified route is the explicit
# `igos.dev.allow_unverified=1` dev marker on an editable cmdline — which
# a sealed, signed UKI is not. /live/filesystem.sha256 still ships, but
# purely as a user-facing media diagnostic; it is never a boot-trust input.
#
# Each run of the steps verifies afresh: whatever an earlier run, or a hand in
# the recovery shell, left at /newroot, /run/overlay or /run/squashfs is
# unmounted and the verity device closed first, so the live filesystem the boot
# goes on with is always the one verified in this run. /newroot goes first and
# lazily, with every mount under it: a run that stopped inside the moves left
# the medium, the live filesystem, /sys, /proc and /dev moved under it, where
# the overlay holds the live filesystem, which holds the verity device, whose
# loop device holds a file on the moved medium, so no one of them can be
# unmounted on its own. Detached, each is freed once nothing uses it.
#
# The refusals below end the boot for good (refuse): PID 1 never runs the steps
# again after one. A root hash that does not match the medium does not stop
# veritysetup open -- the kernel checks each block as it is read -- so it shows
# as the verified device failing to mount, and that is a refusal too.
verify_and_mount_squashfs() {
    step "verify and mount the live filesystem"
    if mountpoint -q /newroot && ! umount -l /newroot; then
        stop_with \
            "umount -l /newroot failed (its message is above): the boot takes down what an earlier run left there before it verifies the medium again." \
            "To go on, put right what its message above names (mountpoint /newroot; cat /proc/mounts), then type exit: the boot verifies the medium again and continues." \
            "Typing exit alone tries the umount again."
    fi
    for m in /run/overlay /run/squashfs; do
        if mountpoint -q "$m" && ! umount "$m"; then
            stop_with \
                "umount $m failed (its message is above): the boot takes down what an earlier run left there before it verifies the medium again." \
                "To go on, unmount what holds it by hand, then umount $m, then type exit: the boot verifies the medium again and continues." \
                "Typing exit alone tries the umount again."
        fi
    done
    if [ -e /dev/mapper/igos-root ] && ! veritysetup close igos-root; then
        stop_with \
            "veritysetup close igos-root failed (its message is above): the boot closes the verity device an earlier run opened before it verifies the medium again." \
            "To go on, end by hand what still uses it -- a mount of it, or a program left running from the recovery shell with it or a file under /newroot open -- then type exit: the boot verifies the medium again and continues." \
            "Typing exit alone tries to close it again."
    fi

    ROOT_HASH=$(awk -v RS=' ' '/^igos\.verity\.roothash=/ {sub(/^igos\.verity\.roothash=/, ""); print}' /proc/cmdline)

    if [ -n "$ROOT_HASH" ]; then
        # dm-verity primary path.
        VERITY_HASHTREE=/run/iso/live/filesystem.verity
        if [ ! -f "$VERITY_HASHTREE" ]; then
            refuse \
                "The medium holds no $VERITY_HASHTREE, the hash tree that verifies its live filesystem against the root hash on the kernel command line: it cannot be verified, so it is not started."
        fi
        # veritysetup-static is built --with-crypto_backend=kernel: it reaches the
        # kernel SHA-256 implementation through the AF_ALG socket family. Load the
        # AF_ALG hash interface before opening the verity device — without it,
        # veritysetup dies at "Cannot initialize crypto backend". No-op if the kernel
        # built these in (99-intergenos-overrides forces =y); loads the modules if a
        # future config flips them back to =m (modules bundled by build-initramfs.sh).
        modprobe af_alg     2>/dev/null || info "af_alg not loadable (may be built-in)"
        modprobe algif_hash 2>/dev/null || info "algif_hash not loadable (may be built-in)"
        info "activating dm-verity for squashfs (root hash: ${ROOT_HASH%????????????????????????????????????????????????????}…)"
        if ! veritysetup open \
                "$SQUASHFS_PATH" \
                igos-root \
                "$VERITY_HASHTREE" \
                "$ROOT_HASH"; then
            refuse \
                "veritysetup open could not set up the live filesystem against the root hash on the kernel command line (its message is above): it is not verified, so it is not started."
        fi
        info "dm-verity active at /dev/mapper/igos-root"
        if ! mount -t squashfs -o ro /dev/mapper/igos-root /run/squashfs; then
            refuse \
                "The verity device /dev/mapper/igos-root did not mount (the messages above say why): when the live filesystem does not match the root hash on the kernel command line, its blocks fail their check as they are read ('verity: ... is corrupted', an Input/output error), so it is not started."
        fi
    else
        # S3-F1 (decided 2026-07-08): there is NO unauthenticated
        # fallback. The old path verified the squashfs against
        # /live/filesystem.sha256 — a plain file on the SAME media as the squashfs
        # it protected, i.e. a reference the attacker who swaps the squashfs also
        # controls. That is verification theater, not verification. A release UKI
        # ALWAYS seals igos.verity.roothash= into its signed cmdline (build-iso.sh
        # gates on it), so its absence means this is not a release boot. The ONLY
        # sanctioned unverified route is the EXPLICIT dev marker below — addable
        # only where the cmdline is editable, which a sealed, signed UKI under
        # Secure Boot is not. (filesystem.sha256 still ships as a user-facing
        # media diagnostic; it is no longer a boot-trust input.)
        if grep -q 'igos\.dev\.allow_unverified=1' /proc/cmdline; then
            info "WARNING: igos.dev.allow_unverified=1 — mounting squashfs WITHOUT verification (dev/test only, NEVER a release path)"
            if ! mount -t squashfs -o ro,loop "$SQUASHFS_PATH" /run/squashfs; then
                stop_with \
                    "mount of $SQUASHFS_PATH at /run/squashfs failed (its message is above)." \
                    "To go on, put right what the mount needs (for example: modprobe squashfs; modprobe loop), then type exit: the boot mounts it again, unverified as this command line asks, and continues."
            fi
        else
            refuse \
                "The kernel command line has no igos.verity.roothash=, so the live filesystem cannot be verified, and this init starts no unverified one: it is not started." \
                "A release medium seals the root hash into its signed command line; only a development boot, on a command line that can be edited, starts it unverified, with igos.dev.allow_unverified=1."
        fi
    fi

    # ---- Announce which build this is (N-6) --------------------------------
    # The one moment a user watching the console can learn which candidate the
    # medium carries. BUILD_ID is stamped by build-squashfs Step 2.8.
    # The announcement is optional: a live filesystem with no os-release still boots.
    BUILD_ID=$(sed -n 's/^BUILD_ID="\?\([^"]*\)"\?$/\1/p' /run/squashfs/etc/os-release 2>/dev/null) || BUILD_ID=""
    if [ -n "$BUILD_ID" ]; then
        info "build: $BUILD_ID"
    fi
}

# ---- Set up overlayfs root -------------------------------------------------
# A fresh tmpfs upper layer each run (verify_and_mount_squashfs took down any
# earlier one), so the scaffold below is written into it once.
setup_overlay() {
    step "set up the overlay root"
    mount -t tmpfs tmpfs /run/overlay
    mkdir -p /run/overlay/upper /run/overlay/work
    mkdir -p /newroot
    if ! mount -t overlay overlay \
            -o lowerdir=/run/squashfs,upperdir=/run/overlay/upper,workdir=/run/overlay/work \
            /newroot; then
        stop_with \
            "mount of the overlay root at /newroot failed (its message is above)." \
            "To go on, put right what the mount needs (for example: modprobe overlay), then type exit: the boot verifies the medium again, builds the root again and continues."
    fi
}

# ---- Mode-specific overlay setup -------------------------------------------
# These writes land in the overlayfs upper layer (tmpfs), not the squashfs
# itself (read-only). systemd in /newroot reads them as if they were always
# there. Lets us correct squashfs gaps without rebuilding the squashfs.
#
# The squashfs is built from the chroot root, which is an INSTALLED-SYSTEM
# layout — full set of multi-user.target.wants/ symlinks (mariadb, httpd,
# caddy, influxdb, etcd, valkey, lighttpd, ...) plus the systemd-firstboot
# machinery for first-boot-of-installed-system flow. Both are wrong context
# for a live ISO: the persistent services fail because the live filesystem
# lacks their users / config / mount namespaces, and systemd-firstboot fires
# the interactive user-creation prompt because the squashfs has no
# /etc/machine-id. These overlay writes patch the live ISO into something
# minimally usable WITHOUT modifying the squashfs (which is shared with
# install modes + ends up on the installed target post-install). Proper
# live.target architecture is a v1.0 design arc.
#
# All three live-ISO modes share a minimal base scaffold (machine-id,
# hostname, firstboot masks, noisy-server masks). Without these, ANY
# live-ISO boot of the shared squashfs would: (a) trigger
# systemd-firstboot interactively because the squashfs ships /etc/
# machine-id == "uninitialized" — fatal on install-tui because the
# prompt competes with forge-tui.service for tty1 — and (b) fire the
# server-class Wave 1b daemons (mariadb, httpd, ...) which fail in
# tight Restart= loops and drown the boot console.
#
# Live + install-gui then add the GDM-class scaffold on top (intergenos,
# automatic GDM login, graphical.target default, tty2 root autologin,
# dconf screen-lock disable). install-tui doesn't need any of that —
# forge-tui.service claims tty1 directly under multi-user.target.
# write_scaffold holds the writes below, to the end of the boot-mode marker; its
# body keeps the column it had when these writes ran at the top level.
write_scaffold() {
step "write the $MODE scaffold into the overlay root"
info "$MODE mode: writing shared base scaffold (machine-id, firstboot/noisy-service masks)"

# Generate a valid 32-hex-char machine-id. Writing literal "uninitialized"
# TRIGGERS systemd's ConditionFirstBoot=yes path (which fires
# systemd-firstboot interactive); a real ID suppresses it. This ID is
# per-boot (regenerated each live session) since the overlay is tmpfs.
#
# Kernel's UUID source produces a 36-char string of form
# xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx; sed strips the dashes leaving
# the required 32 hex chars. busybox-static in this initramfs has
# `cat` and `sed` but not `tr` or `head`, hence this form rather than
# the `tr -dc ... | head -c 32 < /dev/urandom` idiom that's common in
# full-userland live-init scripts.
# NB: the moves into /newroot come last (move_mounts), so /proc here is still
# the initramfs's own. (While the moves came first, this read had to go through
# /newroot/proc: the host /proc path failed open and left machine-id empty.)
cat /proc/sys/kernel/random/uuid | sed 's/-//g' > /newroot/etc/machine-id

# Pre-set hostname so any downstream firstboot machinery has no field
# left to prompt for.
echo "intergenos-live" > /newroot/etc/hostname

# Belt-and-suspenders: explicitly mask the firstboot services even
# though a valid machine-id should suppress them. Symlink to /dev/null
# is systemd's "never start this unit" idiom.
ln -sf /dev/null /newroot/etc/systemd/system/systemd-firstboot.service
ln -sf /dev/null /newroot/etc/systemd/system/systemd-homed-firstboot.service

# Mask the Wave 1b databases + webservers that auto-start at
# multi-user.target.wants/. In live context they fail noisily with
# USER / NAMESPACE errors (the live filesystem has no per-service users,
# no /var/log/<svc>/, no Restart=no policy, etc.) and systemd's Restart=
# spins them in tight loops, drowning the console. Mask each in the
# overlay so the live boot stays quiet. Installed systems get these
# back because the masks live only in the tmpfs overlay.
for svc in mariadb httpd caddy influxdb etcd valkey lighttpd nginx apache postgresql memcached \
           haproxy transmission-daemon atopgpu apparmor systemd-pcrlock-secureboot-policy; do
    ln -sf /dev/null "/newroot/etc/systemd/system/${svc}.service"
done
# NOTE on the last 5 masks: in a normal installed boot, apparmor +
# pcrlock-secureboot-policy are part of our security posture and MUST
# run. They're masked here only because: apparmor's profile-load fails
# against the live squashfs (profile paths the overlay can't satisfy);
# pcrlock fails against the virtual TPM that test VMs (swtpm) provide.
# haproxy, transmission-daemon, and atopgpu are server-class daemons
# that shouldn't be running in a try-it-out live session anyway.
# All masks are tmpfs-overlay only — installed targets boot the
# underlying squashfs without these overlay symlinks, so the secure
# default re-engages on install.

if [ "$MODE" = "live" ] || [ "$MODE" = "install-gui" ]; then
    info "$MODE mode: writing live-class scaffold (intergenos+GDM autologin+graphical.target)"

    # ---- Liveuser creation -------------------------------------------------
    # busybox-static initramfs lacks `useradd`, so we hand-write the standard
    # /etc/{passwd,group,shadow,gshadow} entries. Per-boot ephemeral (overlay
    # is tmpfs); the underlying squashfs stays clean of the intergenos account,
    # so installed systems get no leftover ghost user.
    #
    # UID/GID 1000 — first human-user range. LFS base layout reserves
    # < 1000 for system accounts, so 1000 is free in our squashfs.
    echo 'intergenos:x:1000:1000:Live User:/home/intergenos:/bin/bash' >> /newroot/etc/passwd
    echo 'intergenos:x:1000:' >> /newroot/etc/group
    # D-007 — Live user has password `intergenos` (matches username).
    # SHA-512 crypt hash pre-computed with a fixed salt for reproducibility;
    # plaintext is "intergenos" (the project default by requirement
    # D-007). The crypt hash is no less secret
    # than the plaintext — anyone with the live ISO has access to
    # /etc/shadow — but ships in the standard format PAM expects.
    # User is sudo-capable via wheel group membership below.
    # SSH host keys are NOT pre-shipped (D-007); first-boot keygen via
    # sshd.service generates them; SSH-as-root is rejected at sshd_config.d
    # drop-in level.
    # lastchg=19800 (~2024-03) ensures PAM doesn't treat the account as
    # expired the moment GDM tries to switch into it.
    echo 'intergenos:$6$intergenos-live-$3gWlwq1iWriNpH7iHxdNMrm5jV5FDPrF5qA9hQ57lmnbWR6ClXunbubhDGOEJxIt9As3EpNWMPdyQpNUVGaZu0:19800:0:99999:7:::' >> /newroot/etc/shadow
    echo 'intergenos:!::' >> /newroot/etc/gshadow

    # Capability groups. LFS base ships each line with empty member list
    # (trailing colon); appending bare `intergenos` after the `:` produces a
    # valid first-member entry.
    for grp in wheel audio video input plugdev render dialout lp users cdrom; do
        sed -i "/^${grp}:/s/\$/intergenos/" /newroot/etc/group
    done

    # The account-specific bus policy belongs to this live overlay, alongside
    # the account itself. The installed Forge package carries no such policy.
    mkdir -p /newroot/etc/dbus-1/system.d
    cat > /newroot/etc/dbus-1/system.d/org.intergenos.ForgeInstaller1.Live.conf <<'FORGE_LIVE_POLICY'
<!DOCTYPE busconfig PUBLIC
 "-//freedesktop//DTD D-BUS Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <policy user="intergenos">
    <allow send_destination="org.intergenos.ForgeInstaller1"
           send_interface="org.intergenos.ForgeInstaller1"/>
    <allow receive_sender="org.intergenos.ForgeInstaller1"/>
  </policy>
</busconfig>
FORGE_LIVE_POLICY
    chmod 644 /newroot/etc/dbus-1/system.d/org.intergenos.ForgeInstaller1.Live.conf

    # The account's polkit rule belongs here too: the installer backend asks
    # polkit on every acting call, and this rule (shipped inert by the forge
    # package) grants the live account at its own session. Absent, the
    # install asks for an administrator's password instead.
    FORGE_LIVE_RULE=/newroot/usr/share/intergenos/forge/49-intergenos-forge-live-install.rules
    if [ -f "$FORGE_LIVE_RULE" ]; then
        mkdir -p /newroot/etc/polkit-1/rules.d
        cp "$FORGE_LIVE_RULE" /newroot/etc/polkit-1/rules.d/49-intergenos-forge-live-install.rules
        chmod 644 /newroot/etc/polkit-1/rules.d/49-intergenos-forge-live-install.rules
    else
        info "no Forge live polkit rule at $FORGE_LIVE_RULE; the installer will ask for a password"
    fi

    # Home dir + tmpfiles-driven ownership (busybox-static may lack chown;
    # delegating to systemd-tmpfiles at sysinit.target sidesteps the
    # dependency).
    mkdir -p /newroot/home/intergenos
    cp -a /newroot/etc/skel/. /newroot/home/intergenos/ 2>/dev/null || true
    cat > /newroot/etc/tmpfiles.d/intergenos-home.conf <<'TMPFILES'
d /home/intergenos 0755 intergenos intergenos - -
Z /home/intergenos - intergenos intergenos - -
TMPFILES

    # ---- Re-show the "Install InterGenOS" launcher in the live session -----
    # The forge package ships /usr/share/applications/forge-gui.desktop with
    # NoDisplay=true so it stays hidden on INSTALLED systems (the shared
    # squashfs ends up on disk post-install, where an installer launcher is
    # meaningless — operator branding §C). A live "Try InterGenOS" session DOES
    # want click-to-install, so drop a user-level override that shadows the
    # system entry per the XDG desktop-entry spec (same basename in a
    # higher-priority data dir wins). This write lands in the overlay tmpfs
    # (per-boot, evaporates on next boot); installed systems boot with no
    # igos.mode, never reach this block, and keep the launcher hidden.
    mkdir -p /newroot/home/intergenos/.local/share/applications
    cat > /newroot/home/intergenos/.local/share/applications/forge-gui.desktop <<'FORGESHOW'
[Desktop Entry]
Type=Application
Name=Install InterGenOS
Comment=Install InterGenOS to disk
Exec=/usr/bin/forge-gui-launch
Icon=intergenos
Categories=System;Settings;X-InterGenOS;
OnlyShowIn=GNOME;
StartupNotify=true
StartupWMClass=org.intergenos.forge
NoDisplay=false
FORGESHOW

    # ---- GDM autologin to intergenos ------------------------------------------
    # /etc/gdm/custom.conf is GDM's runtime config. AutomaticLogin lands at
    # the GNOME session for the named user immediately, no greeter.
    mkdir -p /newroot/etc/gdm
    cat > /newroot/etc/gdm/custom.conf <<'GDMCONF'
[daemon]
AutomaticLoginEnable=true
AutomaticLogin=intergenos
# Wayland-only ratified 2026-05-18 (D-014 closure 2026-05-22 +
# VISION:212): InterGenOS explicitly enables Wayland and does not fall
# back to X11. Provides consistent first-login experience across hardware
# regardless of GDM's GPU-detection auto-fallback heuristic.
WaylandEnable=true

[security]

[xdmcp]

[chooser]

[debug]
GDMCONF

    # display-manager.service -> gdm.service. The 90-gdm.preset shipped by
    # the gdm package handles this for installed systems via
    # systemctl preset-all; live overlay re-creates the symlink for belt-
    # and-suspenders.
    ln -sf /usr/lib/systemd/system/gdm.service \
           /newroot/etc/systemd/system/display-manager.service

    # ---- Default target = graphical ----------------------------------------
    # graphical.target pulls in display-manager.service -> gdm -> Wayland.
    ln -sf /usr/lib/systemd/system/graphical.target \
           /newroot/etc/systemd/system/default.target

    # ---- TTY2 emergency-shell fallback (D-007 compliant) -------------------
    # GDM claims tty1 for its Wayland greeter/session. Enable getty@tty2 so
    # the operator can Ctrl-Alt-F2 if GDM hangs (bare-metal first boot, GPU
    # driver gap, etc.) and log in as `intergenos:intergenos`. No
    # autologin override — D-007 forbids root-autologin (and the live ISO's
    # root account is locked anyway per core/shadow's D-007 fix).
    mkdir -p /newroot/etc/systemd/system/getty.target.wants
    ln -sf /usr/lib/systemd/system/getty@.service \
           /newroot/etc/systemd/system/getty.target.wants/getty@tty2.service

    # Root password expiry refresh removed per D-007 — root is locked on
    # all lanes (no password, no console login as root); there is no
    # password-expiry state to refresh.

    # ---- Screen-lock disable for live session ------------------------------
    # intergenos's /etc/shadow entry is `*` (password disabled by design); the
    # default GNOME idle screen-lock would lock the live session out with no
    # recovery path. Override via a system-wide dconf keyfile compiled to the
    # `local` db, with a oneshot systemd unit that runs `dconf update` before
    # the display manager starts. Per-intergenos semantics are preserved because
    # this overlay-write only happens in the live-mode if-block; installed
    # systems boot through the no-MODE path and keep the secure default
    # (lock-enabled=true).
    mkdir -p /newroot/etc/dconf/db/local.d
    cat > /newroot/etc/dconf/db/local.d/00-live-screensaver <<'DCONF_LIVE'
[org/gnome/desktop/screensaver]
lock-enabled=false
idle-activation-enabled=false

[org/gnome/desktop/session]
idle-delay=uint32 0
DCONF_LIVE

    mkdir -p /newroot/etc/dconf/profile
    cat > /newroot/etc/dconf/profile/user <<'DCONF_PROFILE'
user-db:user
system-db:local
DCONF_PROFILE

    # GBC001.5 (2026-06-05): dropped `Before=display-manager.service`. It was
    # gating GDM on a ~8.6s `dconf update` (the cost was reading dconf + glib +
    # the keyfiles through the slow xz squashfs — see the zstd switch in
    # build-squashfs.sh). The live screensaver-disable keyfile is overlay-
    # written per-boot so the compile must still happen at boot, but it does
    # NOT need to block the display manager: it stays WantedBy=display-manager
    # (so it runs) without Before= (so it runs CONCURRENTLY with GDM). GNOME
    # watches the dconf db, so the lock-disable applies live within a second or
    # two — well inside GNOME's multi-minute idle-lock window, and the user is
    # actively clicking through Forge in install-gui mode anyway.
    cat > /newroot/etc/systemd/system/igos-live-dconf-compile.service <<'DCONF_SVC'
[Unit]
Description=Compile dconf databases for InterGenOS live session
DefaultDependencies=no
After=local-fs.target
ConditionPathExists=/etc/dconf/db/local.d

[Service]
Type=oneshot
ExecStart=/usr/bin/dconf update
RemainAfterExit=yes

[Install]
WantedBy=display-manager.service
DCONF_SVC

    mkdir -p /newroot/etc/systemd/system/display-manager.service.wants
    ln -sf /etc/systemd/system/igos-live-dconf-compile.service \
           /newroot/etc/systemd/system/display-manager.service.wants/igos-live-dconf-compile.service
fi

# ---- install-gui mode: Forge GUI autostart for intergenos --------------------
# Live + install-gui share the same intergenos+GDM scaffold above (Wayland
# session under graphical.target). What differs is what auto-starts in
# that session: live mode wants intergen-welcome; install-gui mode wants
# Forge GUI to fire instead.
#
# Two overlay writes for install-gui:
#   1. /home/intergenos/.config/autostart/forge-gui.desktop — XDG autostart
#      entry that fires `/usr/bin/forge-gui-launch` at session start.
#      The launcher starts the GUI as intergenos; the GUI sends the
#      install to the root backend over the system bus, which acts only
#      on this medium and asks polkit on every acting call. The live
#      scaffold above copies the forge package's inert rule into this
#      overlay's /etc/polkit-1/rules.d/, so polkit grants intergenos at
#      its own local, active session without a password.
#   2. /home/intergenos/.config/autostart/intergen-welcome.desktop with
#      `Hidden=true` — per the XDG Autostart spec, a user-level autostart
#      entry shadows the system-wide one at /etc/xdg/autostart/. Setting
#      Hidden=true prevents the entry from firing. Replaces the prior
#      `ln -sf /dev/null /etc/xdg/autostart/intergen-welcome.desktop`
#      technique, which produced `gnome-session-service: Desktop file ...
#      couldn't be parsed` warnings on every install-gui boot (gnome-
#      session reads /dev/null, parses nothing, fails). Hidden=true is
#      spec-compliant and emits no warning. Confirmed in xdg-autostart
#      spec: "If the .desktop file has Hidden set to true, the file MUST
#      be ignored. Otherwise, the entries in Hidden are honored."
if [ "$MODE" = "install-gui" ]; then
    info "install-gui mode: Forge GUI autostart + welcomer shadow"

    # Minimal autostart entry. NoDisplay + OnlyShowIn dropped 2026-05-16 because
    # cycle-4 install-GUI smoke test confirmed: autostart never fired with those
    # filters. Now plain Type=Application + Exec= so any XDG-autostart consumer
    # honors it. Sh-wrapper writes a marker file at /tmp/forge-autostart-fired
    # so post-mortem can distinguish "autostart never fired" from "forge-gui-launch
    # crashed early". Also written system-wide under /etc/xdg/autostart for
    # belt-and-suspenders coverage.
    mkdir -p /newroot/home/intergenos/.config/autostart
    cat > /newroot/home/intergenos/.config/autostart/forge-gui.desktop <<'FORGEGUI'
[Desktop Entry]
Type=Application
Name=InterGenOS Forge Installer
Exec=sh -c 'touch /tmp/forge-autostart-fired; exec /usr/bin/forge-gui-launch'
Terminal=false
FORGEGUI

    # System-wide copy — fires regardless of XDG_CONFIG_HOME or user-vs-system
    # autostart-dir preference of the session manager.
    mkdir -p /newroot/etc/xdg/autostart
    cp /newroot/home/intergenos/.config/autostart/forge-gui.desktop \
       /newroot/etc/xdg/autostart/forge-gui.desktop

    # Shadow the system-wide welcomer autostart with a Hidden=true user-
    # level entry. This session only (overlay tmpfs evaporates on next
    # boot); installed systems unaffected.
    cat > /newroot/home/intergenos/.config/autostart/intergen-welcome.desktop <<'WELCOMEHIDE'
[Desktop Entry]
Type=Application
Name=InterGenOS Welcome (shadowed in install-gui mode)
Exec=true
Hidden=true
WELCOMEHIDE

    # PI-2: disable the intergen-firstboot extension for the installer session.
    # Its first-login ECG animation overlays via Main.layoutManager.addTopChrome,
    # which renders in the shell CHROME layer — ABOVE even a fullscreen window —
    # so it intrudes over the fullscreen Forge GUI. The installer session has no
    # use for the first-login animation. disabled-extensions wins over the
    # 91-gschema enabled-extensions list; compiled by igos-live-dconf-compile.
    # service already wired in the live/install-gui block above (profile +
    # system-db:local + dconf update). install-gui only; installed systems
    # (no-MODE path) keep the firstboot animation.
    mkdir -p /newroot/etc/dconf/db/local.d
    cat > /newroot/etc/dconf/db/local.d/01-install-gui-extensions <<'DCONF_INSTGUI'
[org/gnome/shell]
disabled-extensions=['intergen-firstboot@intergenos.org']
DCONF_INSTGUI
fi

# ---- install-tui mode: mask GDM so forge-tui owns tty1 ---------------------
# forge-tui.service has Conflicts=getty@tty1.service but NOT
# Conflicts=gdm.service. In install-tui mode the squashfs's enabled GDM
# starts on tty1 BEFORE forge-tui gets a chance (gdm.service has earlier
# target dependency satisfaction than forge-tui's multi-user.target).
# Net: cycle-4 install-tui smoke test landed at GDM's "Username:" prompt
# on tty1, with forge-tui never running.
#
# Fix: in install-tui mode, mask gdm.service via overlay symlink to
# /dev/null so systemd refuses to start it. Live + install-gui still
# need GDM, so this is mode-gated.
if [ "$MODE" = "install-tui" ]; then
    info "install-tui mode: masking gdm.service so forge-tui owns tty1"
    mkdir -p /newroot/etc/systemd/system
    ln -sf /dev/null /newroot/etc/systemd/system/gdm.service
fi

# ---- Hand off mode to userspace --------------------------------------------
# Diagnostic-only marker. Not a routing input — see comment below. Useful for
# post-mortem of install or live-session failures (`cat /run/intergenos/boot-mode`
# tells you which kernel cmdline mode the system actually came up in).
mkdir -p /newroot/run/intergenos
echo "$MODE" > /newroot/run/intergenos/boot-mode
}

# ---- Check the root, then move mounts into newroot -------------------------
# switch_root empties this initramfs before it starts the root's init, so an
# init it cannot start would end PID 1 with nothing left to recover with.
# run-init -n is the same busybox code as switch_root, run as a dry run in a
# child: the same checks, and that /sbin/init inside the root has its execute
# permission. It does not start the init: one that has the bit and still cannot
# be executed (an empty or truncated file, a missing interpreter) passes, and
# switch_root then ends PID 1.
check_root_init() {
    step "check the root's /sbin/init"
    if ! run-init -n /newroot /sbin/init; then
        stop_with \
            "/newroot holds no /sbin/init that can run (run-init's message is above), and switching to it would end the boot." \
            "To go on, restart the machine from another medium: the root is built afresh from this verified medium at every run, so a change made under /newroot is not kept." \
            "Typing exit checks the same root again."
    fi
}

# Preserve our virtual + ISO mounts so userspace can find them. The moves come
# last, after every write into /newroot: a step that stops before them leaves
# /newroot with nothing moved into it; a stop inside them leaves mounts moved
# under /newroot, which the next run's take-down detaches with it.
# The squashfs is built with -e proc -e sys -e dev -e run -e tmp (those are
# runtime pseudo-fs paths, intentionally excluded from the static image),
# so we must create the mount-point directories in /newroot's upper layer
# (overlayfs upperdir is tmpfs, writable) before mount --move can target them.
move_mounts() {
    step "move /run/iso, /run/squashfs, /sys, /proc and /dev into the root"
    mkdir -p /newroot/run/iso /newroot/run/squashfs \
             /newroot/sys /newroot/proc /newroot/dev /newroot/tmp
    mountpoint -q /newroot/run/iso      || mount --move /run/iso       /newroot/run/iso
    mountpoint -q /newroot/run/squashfs || mount --move /run/squashfs  /newroot/run/squashfs
    mountpoint -q /newroot/sys          || mount --move /sys           /newroot/sys
    mountpoint -q /newroot/proc         || mount --move /proc          /newroot/proc
    mountpoint -q /newroot/dev          || mount --move /dev           /newroot/dev
}

# ---- The steps, and PID 1 ---------------------------------------------------
boot_live() {
    setup_pseudo_filesystems
    read_mode
    load_modules
    mount_medium
    verify_and_mount_squashfs
    setup_overlay
    write_scaffold
    check_root_init
    move_mounts
}

# PID 1 runs no `set -e` of its own and nothing here can end it: the steps run
# in a child; when it stops, PID 1 prints its lines (or, for a command that
# failed, the step and the status) and runs a shell as its child. After a stop
# or a failed command the steps run again when that shell ends; after a verity
# refusal they never do.
while :; do
    rm -f "$STATE.why" "$STATE.refused"
    ( set -e; boot_live )
    rc=$?
    [ "$rc" -eq 0 ] && break
    if [ -s "$STATE.refused" ]; then
        while :; do
            while IFS= read -r line; do
                echo "[init] $line"
            done < "$STATE.refused"
            echo "[init] The boot stops here: nothing on this medium is started, and typing exit does not change that. The shell below is for a look around (cat /proc/cmdline; ls /run/iso/live); to leave, power the machine off."
            /bin/sh
            sleep 1
        done
    fi
    if [ -s "$STATE.why" ]; then
        while IFS= read -r line; do
            echo "[init] $line"
        done < "$STATE.why"
    else
        failed_step=$(cat "$STATE.step" 2>/dev/null) || failed_step="(not recorded)"
        echo "[init] The step '$failed_step' stopped: a command in it failed with status $rc (its message is above)."
        echo "[init] To go on, put right what that command needed, then type exit: the boot runs its steps again from the start (the root under /newroot is built afresh, so a change made inside it is not kept) and continues."
    fi
    echo "[init] Recovery shell: when you type exit, the boot goes on as the lines above say."
    /bin/sh
    sleep 1
done

# ---- Switch root and exec PID 1 --------------------------------------------
# Mode dispatch happens at two layers, both upstream of switch_root:
#   live + install-gui: this script's overlay-write block above installs the
#     intergenos+GDM+autologin scaffold (and, for install-gui only, an XDG
#     autostart for `forge --mode gui`). graphical.target is the default in
#     the squashfs payload, so systemd reaches GDM and the intergenos session
#     fires whichever autostart wins.
#   install-tui: this script skips the live-class scaffold. The squashfs
#     payload contains `forge-tui.service` (shipped by `packages/desktop/forge`)
#     gated by `ConditionKernelCommandLine=igos.mode=install-tui`; the unit
#     fires on tty1 once multi-user.target is reached.
info "switching root to /newroot, PID 1 = systemd"
exec switch_root /newroot /sbin/init
