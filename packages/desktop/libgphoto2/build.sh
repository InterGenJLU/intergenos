#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# libgphoto2 2.5.34 — Digital camera access library
# Not in BLFS — standard autotools
#
# Cameras are not offered at plug-in by default. The desktop's camera monitor
# opens any USB device udev tags with ID_GPHOTO2 the moment it is plugged in,
# so this package installs no file in a udev rules or hwdb directory that sets
# it: do_install refuses a payload that does (refuse_active_udev_setter). The
# one rule that turns PTP cameras on ships inactive, cut from the generator this
# build installs (ptp_class_rules): to turn it on, copy
# /usr/share/libgphoto2/udev/60-libgphoto2-ptp.rules into /etc/udev/rules.d and
# run udevadm control --reload; to turn it off, remove the copy and reload.

configure() {
    set -e
    ./configure --prefix=/usr \
                --disable-static \
                --without-jpeg \
                --with-gdlib=no
}

build() {
    set -e
    make -j${IGOS_JOBS}
}

# refuse_active_udev_setter <root> <property>: refuses, naming each file, when the
# payload under <root> sets <property> in a directory udev reads rules from
# (udev(7): /usr/lib, /usr/local/lib, /run and /etc udev/rules.d; /lib for a
# split root) or hwdb files from (hwdb(7): /usr/lib and /etc udev/hwdb.d), or in a
# compiled hwdb. A rules assignment is ENV{<property>} with =, := or +=; a match
# (==) or a negation (!=) is not one; a hwdb property is an indented
# <property>= line. A symbolic link is read where it points inside <root>; one
# that cannot be read there is refused.
refuse_active_udev_setter() {
    local root="$1" p="$2" d f t hits=0
    local re="ENV\\{$p\\}[[:space:]]*(=([^=]|\$)|:=|\\+=)|^[[:space:]]+$p="
    for d in usr/lib/udev/rules.d usr/local/lib/udev/rules.d run/udev/rules.d \
             etc/udev/rules.d lib/udev/rules.d usr/lib/udev/hwdb.d etc/udev/hwdb.d \
             lib/udev/hwdb.d; do
        [ -d "$root/$d" ] || continue
        while IFS= read -r -d '' f; do
            t="$f"
            if [ -L "$f" ]; then
                t=$(readlink "$f")
                case "$t" in /*) t="$root$t" ;; *) t="$(dirname "$f")/$t" ;; esac
                if [ ! -f "$t" ]; then
                    echo "refused: $f is a link udev would follow out of this payload" >&2
                    hits=$((hits + 1)); continue
                fi
            fi
            if grep -Eq "$re" "$t"; then
                echo "refused: $f sets $p in an active udev directory" >&2
                hits=$((hits + 1))
            fi
        done < <(find "$root/$d" \( -type f -o -type l \) -print0)
    done
    for f in etc/udev/hwdb.bin usr/lib/udev/hwdb.bin lib/udev/hwdb.bin; do
        if [ -f "$root/$f" ] && grep -aqF "$p" "$root/$f"; then
            echo "refused: $root/$f is a compiled hwdb that names $p" >&2
            hits=$((hits + 1))
        fi
    done
    [ "$hits" -eq 0 ]
}

# ptp_class_rules <generator output> <out file>: writes the generator's own lines
# for the PTP interface class alone: its udev 201 rules file up to and including
# its first LABEL="libgphoto2_usb_end" line, then its last two lines (a blank and
# LABEL="libgphoto2_rules_end"); the scsi-generic lines between, which tag older
# non-PTP devices, are left out. Refuses unless exactly one kept line names
# ID_GPHOTO2 and it is the interface-class line below, so a changed generator
# stops the build instead of changing what ships.
ptp_class_rules() {
    local in="$1" out="$2" n k
    local want='ENV{ID_USB_INTERFACES}=="*:060101:*", ENV{ID_GPHOTO2}="1", ENV{GPHOTO2_DRIVER}="PTP", GOTO="libgphoto2_usb_end"'
    n=$(wc -l < "$in")
    k=$(grep -n -m1 -Fx 'LABEL="libgphoto2_usb_end"' "$in" | cut -d: -f1)
    if [ -z "$k" ] || [ "$n" -lt $((k + 2)) ]; then
        echo "ptp_class_rules: no usb_end label before the end of $in" >&2; return 1
    fi
    if [ -n "$(sed -n "$((n - 1))p" "$in")" ] \
       || [ "$(sed -n "${n}p" "$in")" != 'LABEL="libgphoto2_rules_end"' ]; then
        echo "ptp_class_rules: $in does not end with its rules_end label" >&2; return 1
    fi
    { sed -n "1,${k}p" "$in"; sed -n "$((n - 1)),${n}p" "$in"; } > "$out"
    if [ "$(grep -c 'ID_GPHOTO2' "$out")" != 1 ] || ! grep -qFx "$want" "$out"; then
        echo "ptp_class_rules: the kept lines do not tag the PTP interface class alone" >&2; return 1
    fi
}

do_install() {
    set -e
    make DESTDIR="$DESTDIR" install
    local camlibs iolibs gen="$DESTDIR/usr/lib/libgphoto2/print-camera-list"
    camlibs=$(echo "$DESTDIR"/usr/lib/libgphoto2/[0-9]*/)
    iolibs=$(echo "$DESTDIR"/usr/lib/libgphoto2_port/[0-9]*/)
    if [ ! -x "$gen" ] || [ ! -d "$camlibs" ] || [ ! -d "$iolibs" ]; then
        echo "the staged generator, camlib or port driver directory is missing or not one directory" >&2
        return 1
    fi
    LD_LIBRARY_PATH="$DESTDIR/usr/lib" CAMLIBS="$camlibs" IOLIBS="$iolibs" \
        "$gen" udev-rules version 201 > print-camera-list-udev-201.out
    install -d -m755 "$DESTDIR/usr/share/libgphoto2/udev"
    ptp_class_rules print-camera-list-udev-201.out \
        "$DESTDIR/usr/share/libgphoto2/udev/60-libgphoto2-ptp.rules"
    chmod 644 "$DESTDIR/usr/share/libgphoto2/udev/60-libgphoto2-ptp.rules"
    refuse_active_udev_setter "$DESTDIR" ID_GPHOTO2
}

post_install() {
    set -e
    udevadm control --reload 2>/dev/null || true
    udevadm trigger 2>/dev/null || true
}
