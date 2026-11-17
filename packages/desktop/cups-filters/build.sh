#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# cups-filters 2.0.1 — CUPS print filters
# BLFS 13.0

configure() {
    set -e
    # Fix for GCC 15 — function pointer type mismatch
    sed -i '/proc_func)()/s/()/(FILE*, FILE*, void*)/' filter/foomatic-rip/process.h

    # foomatic-rip is not built: it passes a PPD's FoomaticRIPCommandLine
    # to the shell (CVE-2024-47177, no released upstream fix), and no PPD,
    # filter rule or driver the system ships names it.
    ./configure --prefix=/usr \
                --disable-static \
                --disable-foomatic
}

build() {
    set -e
    make -j${IGOS_JOBS}
}

do_install() {
    set -e
    make DESTDIR="$DESTDIR" install
}
