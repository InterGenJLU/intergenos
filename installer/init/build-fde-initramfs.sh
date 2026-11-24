#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
# build-fde-initramfs.sh — assemble the InterGenOS FDE (LUKS-on-root) initramfs.
#
# Sibling to build-initramfs.sh (live ISO initramfs). Produces the gzip-
# compressed cpio (newc format) that the linux-kernel post-install hook
# bundles into the UKI's .initrd section on installed systems where Forge
# wired LUKS at install per D-001 (LUKS-at-install v1.0 ratified opt-in)
# + D-005 Phase D activation (UKI parity Option A, signed by user MOK).
#
# Runs in two contexts:
#   - Build-time: scripts/chroot-build-bootloader.sh invokes inside the
#     chroot during phase_bootloader, staging output at
#     /usr/lib/intergen/fde-initramfs.cpio.gz inside the chroot root so
#     the squashfs ships a known-good cpio for the original kernel.
#   - Runtime: packages/core/linux-kernel/hooks/post-install.sh invokes
#     after pkm install/upgrade of linux-kernel, regenerating the cpio
#     against the new kernel's modules (covers pkm-upgrade KVER changes
#     where the build-time cpio's modules would be stale).
#
# Plain (non-LUKS) installs do not need this script. Per 2026-04-09
# ratification narrowed by D-001/D-005, plain installs boot with
# kernel-builtin storage drivers + PARTUUID + rootwait; the UKI's
# bundled cpio for those is intel-ucode.img only.
#
# Inputs (positional or env):
#   $1: kernel version (e.g., 6.18.10-igos)
#   $2 (optional): output path; defaults to /usr/lib/intergen/fde-initramfs.cpio.gz
#
# Required env-overridable inputs:
#   INIT_SCRIPT       — path to fde-init.sh (default: sibling fde-init.sh)
#   BUSYBOX           — path to statically-linked busybox
#                       (default: /usr/bin/busybox.static, from busybox-static package)
#   CRYPTSETUP_STATIC — path to statically-linked cryptsetup binary
#                       (default: /usr/lib/intergen/cryptsetup-static, from cryptsetup-static package)
#   MODULES_DIR       — kernel modules directory (default: /lib/modules/$KVER)

set -euo pipefail

KVER="${1:?usage: build-fde-initramfs.sh <KVER> [<output-cpio.gz>]}"
OUTPUT="${2:-/usr/lib/intergen/fde-initramfs.cpio.gz}"

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
INIT_SCRIPT="${INIT_SCRIPT:-$SCRIPT_DIR/fde-init.sh}"
BUSYBOX="${BUSYBOX:-/usr/bin/busybox.static}"
CRYPTSETUP_STATIC="${CRYPTSETUP_STATIC:-/usr/lib/intergen/cryptsetup-static}"
TPM2_TOOLS_DIR="${TPM2_TOOLS_DIR:-/usr/lib/intergen/tpm2-tools-static}"
FIDO2_TOOLS_DIR="${FIDO2_TOOLS_DIR:-/usr/lib/intergen/fido2-tools-static}"
MODULES_SRC="${MODULES_DIR:-/lib/modules/$KVER}"

[ -f "$INIT_SCRIPT" ] || { echo "ERROR: FDE init script not found: $INIT_SCRIPT" >&2; exit 1; }
[ -x "$BUSYBOX" ]    || { echo "ERROR: busybox-static not found: $BUSYBOX" >&2; exit 1; }
[ -x "$CRYPTSETUP_STATIC" ] || {
    echo "ERROR: cryptsetup-static not found: $CRYPTSETUP_STATIC" >&2
    echo "       The build-system coordinator's cryptsetup-static package" >&2
    echo "       must be installed in the chroot before this script can run." >&2
    exit 1
}
[ -d "$MODULES_SRC" ] || { echo "ERROR: kernel modules not found: $MODULES_SRC" >&2; exit 1; }

# D-001 EXPERIMENTAL unlock methods (operator Option A 2026-05-18T22:52Z):
# tpm2-tools-static + fido2-tools-static are SOFT dependencies. Plain
# passphrase-unlock installs do not need them, and a Phase-D-only
# environment may not yet have the build-system coordinator's S-B + S-C
# packages installed. Probe + log + skip; the runtime fde-init.sh has
# matching `command -v` checks that gracefully fall through to passphrase
# when the binaries are absent.
HAVE_TPM2_TOOLS="no"
HAVE_FIDO2_TOOLS="no"
if [ -d "$TPM2_TOOLS_DIR" ] && [ -x "$TPM2_TOOLS_DIR/tpm2_unseal" ]; then
    HAVE_TPM2_TOOLS="yes"
fi
if [ -d "$FIDO2_TOOLS_DIR" ] && [ -x "$FIDO2_TOOLS_DIR/fido2-assert" ]; then
    HAVE_FIDO2_TOOLS="yes"
fi

WORK=$(mktemp -d -t igos-fde-initramfs-XXXXXX)
trap 'rm -rf "$WORK"' EXIT

# ---- Initramfs root layout -------------------------------------------------
mkdir -p "$WORK"/{bin,sbin,etc,proc,sys,dev,run,newroot,lib/modules,usr/lib}

# /init — the FDE unlock dispatcher
cp "$INIT_SCRIPT" "$WORK/init"
chmod +x "$WORK/init"

# Busybox + applet symlinks. fde-init.sh's call surface: sh / mount / umount
# / switch_root / awk / blkid / sleep / modprobe / mkdir / cp / ln / echo
# / cat / printf / grep / sed / find / sha256sum (the live-init applet set,
# minus none — kept aligned for consistency with build-initramfs.sh), and
# run-init, whose dry run (-n) checks the root before switch_root empties this
# initramfs.
cp "$BUSYBOX" "$WORK/bin/busybox"
chmod +x "$WORK/bin/busybox"

APPLETS="sh mount umount mountpoint switch_root run-init awk blkid sleep modprobe mkdir rm head cp ln echo cat printf grep sed find sha256sum base64 wc tr"
for applet in $APPLETS; do
    ln -sf busybox "$WORK/bin/$applet"
done

# Mirror critical /sbin links for compatibility (build-initramfs.sh parity)
mkdir -p "$WORK/sbin"
for s in switch_root blkid modprobe; do
    ln -sf "/bin/$s" "$WORK/sbin/$s"
done

# cryptsetup binary — statically linked, ships at /sbin per LUKS convention.
# fde-init.sh invokes bare `cryptsetup`; PATH lookup hits /bin first then
# /sbin. Symlink /bin/cryptsetup -> /sbin/cryptsetup for belt-and-suspenders
# coverage of busybox shells that don't put /sbin on PATH.
cp "$CRYPTSETUP_STATIC" "$WORK/sbin/cryptsetup"
chmod +x "$WORK/sbin/cryptsetup"
ln -sf "/sbin/cryptsetup" "$WORK/bin/cryptsetup"

# ---- Bake /etc/crypttab so fde-init.sh can resolve the LUKS device (Gap B) --
# fde-init.sh's PRIMARY device-identity source is /etc/crypttab: it awk's field 2
# for the `cryptroot` mapping (a stable `UUID=<luks-uuid>` line Forge writes via
# config.generate_crypttab) and field 4 for the tpm2/fido2 EXPERIMENTAL options.
# There is no /etc on the not-yet-mounted encrypted root when the initramfs runs,
# so the crypttab must be BAKED into the cpio. This builder runs in the target
# context (build-time via chroot-build-bootloader.sh, runtime via the kernel
# post-install hook), where /etc/crypttab is present on a LUKS install. The
# kernel `cryptdev=` cmdline is fde-init.sh's fallback when this is absent (a
# plain install, or a build-time bake before the install wrote crypttab).
CRYPTTAB_SRC="${CRYPTTAB_SRC:-/etc/crypttab}"
if [ -f "$CRYPTTAB_SRC" ]; then
    cp "$CRYPTTAB_SRC" "$WORK/etc/crypttab"
    chmod 0600 "$WORK/etc/crypttab"
    echo "  Gap B: baked $CRYPTTAB_SRC into the FDE initramfs (device identity)"
else
    echo "  Gap B: $CRYPTTAB_SRC absent at build time — fde-init.sh will resolve"
    echo "         the LUKS device from the cryptdev= kernel cmdline instead"
fi

# D-001 EXPERIMENTAL TPM2 unlock — bundle tpm2-tools-static if present.
# fde-init.sh's try_tpm2_unlock invokes bare `tpm2_load` + `tpm2_unseal`
# via PATH; placing the binaries at /sbin keeps the convention with
# cryptsetup and stays out of /bin (which is busybox applets). Skipped
# silently if the build-system coordinator's S-B output is absent — runtime falls through to
# passphrase per fde-init.sh's `command -v` check.
if [ "$HAVE_TPM2_TOOLS" = "yes" ]; then
    echo "  D-001/I-D: bundling tpm2-tools-static (EXPERIMENTAL TPM2 unlock)"
    # tpm2-tools 5.x ships as a multicall binary: one real `tpm2` executable
    # plus tpm2_<verb> symlinks. Mirror the on-disk layout (1 real binary +
    # 4 symlinks) inside the initramfs to avoid 5x duplication of the
    # ~10MB binary. cp WITHOUT -P/-d follows symlinks, so a naive per-verb
    # cp loop would produce 5 full copies — preserve the multicall layout
    # explicitly.
    if [ -x "$TPM2_TOOLS_DIR/tpm2" ]; then
        cp "$TPM2_TOOLS_DIR/tpm2" "$WORK/sbin/tpm2"
        chmod +x "$WORK/sbin/tpm2"
        ln -sf "/sbin/tpm2" "$WORK/bin/tpm2"
        for verb in tpm2_createprimary tpm2_create tpm2_load tpm2_unseal tpm2_flushcontext; do
            ln -sf tpm2 "$WORK/sbin/$verb"
            ln -sf "/sbin/$verb" "$WORK/bin/$verb"
        done
    else
        echo "  WARNING: $TPM2_TOOLS_DIR/tpm2 multicall binary missing — TPM2 unlock NOT bundled"
        HAVE_TPM2_TOOLS="no"
    fi
else
    echo "  D-001/I-D: tpm2-tools-static absent at $TPM2_TOOLS_DIR — TPM2 unlock NOT bundled (LUKS installs fall through to passphrase)"
fi

# D-001 EXPERIMENTAL FIDO2 unlock — bundle fido2-tools-static if present.
if [ "$HAVE_FIDO2_TOOLS" = "yes" ]; then
    echo "  D-001/I-D: bundling fido2-tools-static (EXPERIMENTAL FIDO2 unlock)"
    for tool in fido2-token fido2-cred fido2-assert; do
        if [ -x "$FIDO2_TOOLS_DIR/$tool" ]; then
            cp "$FIDO2_TOOLS_DIR/$tool" "$WORK/sbin/$tool"
            chmod +x "$WORK/sbin/$tool"
            ln -sf "/sbin/$tool" "$WORK/bin/$tool"
        fi
    done
else
    echo "  D-001/I-D: fido2-tools-static absent at $FIDO2_TOOLS_DIR — FIDO2 unlock NOT bundled (LUKS installs fall through to passphrase)"
fi

# NOTE: xxd-bundling (previously here) was REMOVED. The earlier code
# assumed fido2-assert hmac-secret output was hex-encoded and used
# `xxd -r -p` to decode. Per windows-docs-coordinator 2026-05-19T01:35:56Z
# FDE self-audit + verbatim libfido2 man-page re-fetch: the output is
# actually base64 (line 6 of 7-line output, no prefix). fde-init.sh's
# try_fido2_unlock now uses base64 (busybox applet, added to APPLETS
# above) instead of xxd. xxd is no longer needed in the FDE initramfs.

# libudev.so.1 — fido2-tools-static binaries are mostly-static (static
# libfido2.a + libcbor.a + libcrypto.a + libssl.a + libz.a) but link
# libudev DYNAMICALLY because libudev only ships as a .so (systemd meson
# static-libudev option is off by default in our packages/core/systemd
# build). Every shipping distro pairs static libfido2 + dynamic libudev
# for FIDO2 tools; matches Alpine APKBUILD + Fedora .spec + Arch PKGBUILD
# upstream precedent. (NOTE: those distros use runtime initramfs
# generators we do NOT — dracut/mkinitcpio RATIFIED-AGAINST. We mirror
# only their LINKING pattern, not their build framework.) Bundle
# libudev.so.1 + its transitive deps so the runtime loader resolves them
# inside the FDE initramfs envelope.
if [ "$HAVE_FIDO2_TOOLS" = "yes" ] || [ "$HAVE_TPM2_TOOLS" = "yes" ]; then
    mkdir -p "$WORK/usr/lib" "$WORK/lib64"
    # Both fido2-tools-static AND tpm2-tools-static are mostly-static (per
    # D-001 D-OPTION-A 2026-05-23). FIDO2 binaries link libudev/libc/ld-linux
    # dynamically; TPM2 multicall binary additionally links the libcurl chain
    # (libcurl + libnghttp2 + libidn2 + libunistring + libssh2 + libpsl) plus
    # libssl + libcrypto + libz + libzstd via the multicall design that
    # bundles all ~70 verbs in one executable (tpm2_getekcertificate + FAPI
    # tools are unconditional even though we don't use them — empirically
    # verified --disable-fapi did NOT drop the curl chain). The ldd loop
    # below catches the full set for both binary families.
    for libudev_path in /usr/lib/libudev.so.1 /usr/lib/x86_64-linux-gnu/libudev.so.1 /lib/x86_64-linux-gnu/libudev.so.1; do
        if [ -e "$libudev_path" ]; then
            cp -L "$libudev_path" "$WORK/usr/lib/libudev.so.1"
            chmod 755 "$WORK/usr/lib/libudev.so.1"
            echo "  D-001/I-D: bundled libudev.so.1 from $libudev_path (fido2-tools-static dynamic dep)"
            break
        fi
    done
    if [ ! -e "$WORK/usr/lib/libudev.so.1" ]; then
        echo "  WARNING: libudev.so.1 not present in chroot — fido2-tools-static binaries will FAIL with 'libudev.so.1: cannot open shared object' at boot. systemd package provides it; verify chroot-build-ch8.sh:656 ran successfully."
    fi
    # ld-linux — fido2 binaries' ELF interpreter. The kernel reads the
    # interpreter path from the binary's PT_INTERP segment at execve()
    # time and fails if it's missing. Static binaries (busybox-static,
    # cryptsetup-static, tpm2-tools-static) don't need this; mostly-static
    # fido2-tools do. Glibc ships ld-linux at /usr/lib/ld-linux-x86-64.so.2
    # with /lib64 symlinks; copy to both paths so PT_INTERP resolves
    # regardless of which path the binary was linked with.
    for ld_path in /lib64/ld-linux-x86-64.so.2 /usr/lib/ld-linux-x86-64.so.2 /lib/ld-linux-x86-64.so.2; do
        if [ -e "$ld_path" ]; then
            cp -L "$ld_path" "$WORK/lib64/ld-linux-x86-64.so.2"
            chmod 755 "$WORK/lib64/ld-linux-x86-64.so.2"
            # /usr/lib symlink for binaries linked against the /usr/lib path
            ln -sf /lib64/ld-linux-x86-64.so.2 "$WORK/usr/lib/ld-linux-x86-64.so.2"
            echo "  D-001/I-D: bundled ld-linux-x86-64.so.2 from $ld_path (mostly-static binary PT_INTERP)"
            break
        fi
    done
    if [ ! -e "$WORK/lib64/ld-linux-x86-64.so.2" ]; then
        echo "  WARNING: ld-linux-x86-64.so.2 not found — mostly-static fido2 binaries will FAIL execve()."
    fi
    # libc.so.6 — fido2 binaries link glibc dynamically by default (static
    # link of glibc requires -static at build time, which the libfido2 cmake
    # doesn't honor for tools). Bundle libc.so.6 + nss/resolv shims that
    # glibc reaches for at startup.
    for libc_path in /lib64/libc.so.6 /usr/lib/libc.so.6 /usr/lib/x86_64-linux-gnu/libc.so.6; do
        if [ -e "$libc_path" ]; then
            cp -L "$libc_path" "$WORK/usr/lib/libc.so.6"
            chmod 755 "$WORK/usr/lib/libc.so.6"
            ln -sf /usr/lib/libc.so.6 "$WORK/lib64/libc.so.6"
            echo "  D-001/I-D: bundled libc.so.6 from $libc_path (mostly-static glibc dep)"
            break
        fi
    done
    # Capture any remaining transitive .so deps via ldd-on-the-bundled-binary
    # after the libudev + ld-linux + libc bundling above. Catches future-
    # systemd-adds-deps cases without changing the script. Iterates BOTH
    # fido2 binaries AND the tpm2 multicall binary — tpm2's libcurl chain
    # gets bundled here (~10 .so files when TPM2 unlock is enrolled).
    BUNDLE_BINARIES=""
    if [ "$HAVE_FIDO2_TOOLS" = "yes" ]; then
        BUNDLE_BINARIES="$BUNDLE_BINARIES fido2-cred fido2-assert fido2-token"
    fi
    if [ "$HAVE_TPM2_TOOLS" = "yes" ]; then
        BUNDLE_BINARIES="$BUNDLE_BINARIES tpm2"
    fi
    for bin_name in $BUNDLE_BINARIES; do
        [ -x "$WORK/sbin/$bin_name" ] || continue
        ldd "$WORK/sbin/$bin_name" 2>/dev/null | awk '/=>/ && $3 ~ /^\/.*\.so/ { print $3 }' | while read -r so; do
            so_name="$(basename "$so")"
            [ -e "$WORK/usr/lib/$so_name" ] && continue
            case "$so_name" in
                linux-vdso*|ld-linux*) continue ;;
            esac
            cp -L "$so" "$WORK/usr/lib/$so_name"
            chmod 755 "$WORK/usr/lib/$so_name"
            echo "  D-001/I-D: bundled $so_name (transitive dep of $bin_name)"
        done
    done
fi

# ---- Every command /init runs must exist in this initramfs (fail-closed) ----
# fde-init.sh runs its unlock steps under `set -e` in a child of PID 1, so a
# command word with no executable here stops the boot at a recovery shell
# before the encrypted root is unlocked, and one PID 1 runs itself (the shell,
# switch_root) ends PID 1 and the kernel panics ("Attempted to kill init!");
# the R001.3 live medium did exactly that on a chmod call. The gate reads the staged /init and resolves every
# command word inside $WORK: the applet links against this busybox's own
# applet list, the copied binaries, and the shell builtins as this busybox's
# shell reports them. It refuses the build here, before anything is packed.
#
# fde-init.sh probes for the experimental unlock tools (command -v) and falls
# through to the passphrase without them, so the programs of a set this build
# did not bundle (the two blocks above) are declared optional; the programs
# of a bundled set must resolve like every other command.
#
# The gate is installed beside this script in /usr/lib/intergen, the copy the
# build, the installer and the kernel hook run, and is scripts/ in the source
# tree.
GATE_HOME="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"
GATE_DEFAULT="$GATE_HOME/check-initramfs-commands.py"
[ -f "$GATE_DEFAULT" ] || GATE_DEFAULT="$GATE_HOME/../../scripts/check-initramfs-commands.py"
INITRAMFS_COMMAND_GATE="${INITRAMFS_COMMAND_GATE:-$GATE_DEFAULT}"
[ -f "$INITRAMFS_COMMAND_GATE" ] || {
    echo "ERROR: the initramfs command gate is missing: $INITRAMFS_COMMAND_GATE (the kernel package installs it beside this script, as $GATE_HOME/check-initramfs-commands.py)" >&2
    exit 1
}
GATE_OPTIONAL=()
if [ "$HAVE_TPM2_TOOLS" != "yes" ]; then
    for name in tpm2 tpm2_createprimary tpm2_create tpm2_load tpm2_unseal tpm2_flushcontext; do
        GATE_OPTIONAL+=(--optional "$name")
    done
fi
if [ "$HAVE_FIDO2_TOOLS" != "yes" ]; then
    for name in fido2-token fido2-cred fido2-assert; do
        GATE_OPTIONAL+=(--optional "$name")
    done
fi
python3 -I "$INITRAMFS_COMMAND_GATE" --root "$WORK" "${GATE_OPTIONAL[@]}" || {
    echo "ERROR: the initramfs command gate refused this initramfs (its lines above); nothing was packed" >&2
    exit 1
}

# ---- Kernel modules — required for LUKS unlock + ext4 root mount ----------
# Modules and their transitive dependencies must be physically present in
# the cpio (initramfs has no module-loader fallback to disk).
#
# REQUIRED set:
#   dm_crypt     — LUKS unlock via device-mapper (the load-bearing module)
#   dm_mod       — device-mapper core (dm_crypt depends on it; listed
#                  explicitly so build-time hardening catches absence
#                  even if dep resolution is gimped)
#   ext4         — root filesystem driver (post-unlock root is ext4)
#   sd_mod       — SCSI/SATA disks (laptops, real hardware)
#   virtio_blk   — virtio block (VM testing path)
#   virtio_pci   — virtio PCI bus (companion to virtio_blk)
#   ahci         — SATA controller most modern hardware uses
#   nvme         — NVMe SSDs (most modern laptops, incl. the HP test fleet)
#   usb_storage  — USB block-device LUKS targets (rare but supported)
REQUIRED_MODULES="dm_crypt dm_mod ext4 sd_mod virtio_blk virtio_pci ahci nvme usb_storage"

# D-001 EXPERIMENTAL unlock modules (operator Option A 2026-05-18T22:52Z).
# TPM2 path needs tpm (core) + tpm_tis (TIS/MMIO interface, most modern
# hardware) + tpm_crb (CRB interface, alternate). FIDO2 path needs
# usbhid + hid_generic for the USB FIDO2 token to appear as /dev/hidraw*.
# Added unconditionally to REQUIRED_MODULES — the fixed-point closure
# (audit E-005 fix) absorbs absent modules silently (modinfo returns
# "(builtin)" or empty path, BFS walk skips). If the kernel build set
# these as built-in (CONFIG_TCG_TIS=y etc.), no .ko copy; if =m, they
# get bundled. Either way, fde-init.sh's runtime modprobe + /dev/tpmrm0
# / /dev/hidraw* check handle the dynamic state.
REQUIRED_MODULES="$REQUIRED_MODULES tpm tpm_tis tpm_crb usbhid hid_generic vfat fat"

MOD_DEST="$WORK/lib/modules/$KVER"
mkdir -p "$MOD_DEST"

# Fixed-point dependency closure. Improvement on build-initramfs.sh's
# 1-level walk (audit row E-005): dm_crypt pulls in crypto modules
# transitively (crc32c, sha256, aes, xts via the kernel crypto API);
# 1-level resolution would miss them and the kernel would refuse to
# initialize dm-crypt at boot with "unknown symbol" errors. Use a
# breadth-first walk: enqueue REQUIRED_MODULES, pop, resolve direct deps,
# enqueue any unseen, repeat until queue empty. Modules already built-in
# (modinfo returns "(builtin)" or empty path) are skipped — kernel
# already has them; explicit copy would no-op.
declare -A SEEN
queue=()
for mod in $REQUIRED_MODULES; do
    queue+=("$mod")
done

while [ "${#queue[@]}" -gt 0 ]; do
    mod="${queue[0]}"
    queue=("${queue[@]:1}")
    [ -n "${SEEN[$mod]:-}" ] && continue
    SEEN[$mod]=1

    modpath=$(modinfo -k "$KVER" -F filename "$mod" 2>/dev/null || true)
    if [ -z "$modpath" ] || [ "$modpath" = "(builtin)" ] || [ ! -f "$modpath" ]; then
        # Built-in or absent — modprobe inside initramfs treats as noop.
        # Common for crypto primitives compiled =y in the universal-
        # baseline kernel config.
        continue
    fi

    rel=${modpath#"$MODULES_SRC/"}
    mkdir -p "$MOD_DEST/$(dirname "$rel")"
    cp -p "$modpath" "$MOD_DEST/$rel"

    # Enqueue dependencies (recursive via the BFS queue)
    deps=$(modinfo -k "$KVER" -F depends "$mod" 2>/dev/null | tr ',' ' ' || true)
    for dep in $deps; do
        [ -z "$dep" ] && continue
        [ -n "${SEEN[$dep]:-}" ] || queue+=("$dep")
    done
done

# Module dependency map (so modprobe inside the initramfs can resolve)
depmod -b "$WORK" -a "$KVER" 2>&1 | grep -v "^$" || true

# ---- Build the cpio archive ------------------------------------------------
mkdir -p "$(dirname "$OUTPUT")"
cd "$WORK"
find . -print0 \
    | cpio --null --create --format=newc 2>/dev/null \
    | gzip -9 > "$OUTPUT"

cd - > /dev/null

echo "Built FDE initramfs: $OUTPUT"
echo "  Size:    $(stat -c%s "$OUTPUT" | numfmt --to=iec)"
echo "  SHA-256: $(sha256sum "$OUTPUT" | awk '{print $1}')"
echo ""
echo "Next: packages/core/linux-kernel/hooks/post-install.sh detects /etc/crypttab + bundles this initramfs into the UKI via --initrd=$OUTPUT alongside intel-ucode.img."
