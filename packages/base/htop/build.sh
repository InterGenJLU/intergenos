#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# htop 3.5.3 — Interactive process viewer
# BLFS 13.0

configure() {
    set -e
    # Keep the library selections used by the shipped build.
    ./configure --prefix=/usr \
        --without-libunwind \
        --disable-sensors \
        --enable-capabilities \
        --enable-delayacct
}

build() {
    set -e
    make -j${IGOS_JOBS}
}

check() {
    set -e
    pkg_run_tests "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/package.yml" \
        make check
}

do_install() {
    set -e
    make DESTDIR="$DESTDIR" install
}
