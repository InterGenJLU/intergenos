#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# libmtp 1.1.23 — MTP media device access library
# Not in BLFS — standard autotools

configure() {
    set -e
    ./configure --prefix=/usr       \
                --disable-static    \
                --with-udev=/usr/lib/udev \
                --disable-doxygen \
                --disable-mtpz
    if ! grep -Fxq "/* #undef USE_MTPZ */" config.h; then
        echo "MTPZ support must be disabled in the generated configuration" >&2
        return 1
    fi
}

build() {
    set -e
    make -j${IGOS_JOBS}
}

do_install() {
    set -e
    make DESTDIR="$DESTDIR" install
}

post_install() {
    set -e
    udevadm control --reload 2>/dev/null || true
    udevadm trigger 2>/dev/null || true
}
