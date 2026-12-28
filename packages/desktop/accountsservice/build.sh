#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# accountsservice 23.13.9 — D-Bus interface for user account management
# BLFS 13.0

configure() {
    set -e
    # BLFS: rename tests/dbusmock so build system doesn't fail without dbusmock
    mv tests/dbusmock{,-tests}

    # BLFS: fix test script for renamed directory and Python 3.12+
    sed -e '/accounts_service\.py/s/dbusmock/dbusmock-tests/' \
        -e 's/assertEquals/assertEqual/'                      \
        -i tests/test-libaccountsservice.py

    # BLFS: fix locale test
    sed -i '/^SIMULATED_SYSTEM_LOCALE/s/en_IE.UTF-8/en_HK.iso88591/' tests/test-daemon.py

    # The generate-version.sh script derives version from directory name
    # (accountsservice-X.Y.Z), but our builder extracts to src/ with
    # --strip-components=1. Replace script with one that echoes the version.
    echo "#!/bin/sh" > generate-version.sh
    echo "echo ${PKG_VERSION}" >> generate-version.sh

    mkdir -p build
    cd    build

    # Match the installer, sudo and polkit so Settings recognizes and grants the same administrator role.
    meson setup ..            \
          --prefix=/usr       \
          --libdir=/usr/lib   \
          --buildtype=release \
          -Dadmin_group=wheel
}

build() {
    # pipefail: grep | sed pipe — without pipefail, grep failure
    # would be masked by sed succeeding on empty input
    set -e -o pipefail
    cd build

    # BLFS: fix mocklibc for GCC 14+
    grep 'print_indent'     ../subprojects/mocklibc-1.0/src/netgroup.c \
         | sed 's/ {/;/' >> ../subprojects/mocklibc-1.0/src/netgroup.h
    sed -i '1i#include <stdio.h>'                                      \
        ../subprojects/mocklibc-1.0/src/netgroup.h

    ninja
}

do_install() {
    set -e
    cd build
    DESTDIR="$DESTDIR" ninja install
}

post_install() {
    set -e
    glib-compile-schemas /usr/share/glib-2.0/schemas 2>/dev/null || true
}
