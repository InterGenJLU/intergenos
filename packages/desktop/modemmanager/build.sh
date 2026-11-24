#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# modemmanager 1.24.2 — Mobile broadband modem management daemon
# BLFS 13.0

MM_RECIPE_DIR="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"

install_activation_policy() {
    install -Dm644 "$MM_RECIPE_DIR/files/usr/lib/systemd/system/ModemManager.service.d/10-dbus-activation.conf" \
        "$DESTDIR/usr/lib/systemd/system/ModemManager.service.d/10-dbus-activation.conf"
}

configure() {
    set -e
    mkdir -p build
    cd    build

    meson setup ..            \
          --prefix=/usr       \
          --libdir=/usr/lib   \
          --buildtype=release \
          -Dgtk_doc=false \
          -Dman=false \
          -Dtests=false \
          -Dbash_completion=false \
          -Dqrtr=false
}

build() {
    set -e
    cd build
    ninja
}

do_install() {
    set -e
    cd build
    DESTDIR="$DESTDIR" ninja install
    install_activation_policy
}

# post_install: remove the second copy of the activation drop-in that 1.24.2-3
# left at the filesystem root.
#
# The builder copies a recipe's files/ tree into the package at each entry's
# path relative to files/, and 1.24.2-3 kept the drop-in at the top of files/,
# so that release shipped it twice: at its unit's drop-in directory and as
# /10-dbus-activation.conf. An upgrade removes the earlier release's files, but
# pkm never removes a path of a single segment, so that copy stays at the root
# of every machine that installed 1.24.2-3, recorded by no package.
#
# The copy is removed only when every one of these holds; otherwise it stays,
# and the hook says which check kept it:
#   - it is a regular file, not a link or a directory;
#   - its sha256 equals the drop-in this package ships, read at its unit path;
#   - the package database records it for no package. pkm runs this hook inside
#     its upgrade, after the earlier release's rows were removed and committed
#     but while those commits are still in pkm.db-wal, so the database is read
#     with SQLite's read-only open (mode=ro), which reads that log; a read of
#     pkm.db alone would still name 1.24.2-3. `pkm provides` cannot answer here:
#     it waits on the lock the running pkm holds for the whole upgrade;
#   - no text manifest under var/lib/igos/packages lists it.
#
# The root comes from PKM_PACKAGE_ROOT: pkm runs lifecycle hooks on the host and
# names there the root it installed into. With no PKM_PACKAGE_ROOT (the build
# chroot, the installer's own hook phase) the root is "/". A system that never
# had 1.24.2-3 has no copy, and the hook says nothing there.
post_install() {
    local root="${PKM_PACKAGE_ROOT:-/}"
    root="${root%/}"
    local rel="10-dbus-activation.conf"
    local stray="${root}/${rel}"
    local dropin="${root}/usr/lib/systemd/system/ModemManager.service.d/10-dbus-activation.conf"
    local db="${root}/var/lib/igos/pkm.db"
    local manifests="${root}/var/lib/igos/packages"
    local kept="modemmanager: left ${stray} in place:"
    local have want owner listed rc

    [ -e "$stray" ] || [ -L "$stray" ] || return 0
    if [ -L "$stray" ] || [ ! -f "$stray" ]; then
        echo "$kept it is not a regular file, so it is not the copy modemmanager 1.24.2-3 left"
        return 0
    fi
    if [ ! -f "$dropin" ]; then
        echo "$kept the drop-in this package ships is not at ${dropin} to compare it with"
        return 0
    fi
    have=$(sha256sum < "$stray") || have=""
    want=$(sha256sum < "$dropin") || want=""
    have="${have%% *}"
    want="${want%% *}"
    if [ -z "$have" ] || [ -z "$want" ]; then
        echo "$kept it, or the drop-in at ${dropin}, could not be read to compare them"
        return 0
    fi
    if [ "$have" != "$want" ]; then
        echo "$kept its sha256 ${have} differs from the drop-in this package ships (${want}), so it is not the copy modemmanager 1.24.2-3 left"
        return 0
    fi
    if [ ! -f "$db" ]; then
        echo "$kept there is no package database at ${db} to ask whether a package records it"
        return 0
    fi
    rc=0
    owner=$(python3 -I -B - "$db" "$rel" 2>&1 <<'PY'
import sqlite3
import sys
from pathlib import Path

db, rel = sys.argv[1], sys.argv[2]
try:
    conn = sqlite3.connect(Path(db).as_uri() + "?mode=ro", uri=True)
    rows = conn.execute(
        "SELECT i.name, i.version FROM files f"
        " JOIN installed i ON f.package_id = i.id WHERE f.path = ?",
        (rel,)).fetchall()
except sqlite3.Error as exc:
    print(f"the read-only open or its query failed: {exc}")
    sys.exit(3)
print(" ".join(f"{name}-{version}" for name, version in rows))
PY
) || rc=$?
    if [ "$rc" -ne 0 ]; then
        echo "$kept the package database at ${db} could not be read (${owner}), so whether a package records it is unknown"
        return 0
    fi
    if [ -n "$owner" ]; then
        echo "$kept the package database records it for ${owner}"
        return 0
    fi
    if [ ! -d "$manifests" ]; then
        echo "$kept there are no text manifests at ${manifests} to ask whether a package lists it"
        return 0
    fi
    rc=0
    listed=$(grep -rlE -- '^10-dbus-activation\.conf( sha256:[0-9a-f]+)?$' "$manifests") || rc=$?
    if [ "$rc" -eq 0 ]; then
        echo "$kept the text manifest ${listed//$'\n'/, } lists it"
        return 0
    fi
    if [ "$rc" -ne 1 ]; then
        echo "$kept the text manifests at ${manifests} could not be read"
        return 0
    fi
    if ! rm -f -- "$stray"; then
        echo "modemmanager: could not remove ${stray}, the copy of the D-Bus activation drop-in that modemmanager 1.24.2-3 left at the filesystem root; it can be removed by hand" >&2
        return 2
    fi
    echo "modemmanager: removed ${stray}, the second copy of the D-Bus activation drop-in that modemmanager 1.24.2-3 left at the filesystem root: its sha256 ${have} equals the drop-in at ${dropin}, and neither the package database nor a text manifest records it"
}
