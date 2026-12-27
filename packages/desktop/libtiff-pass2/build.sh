#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# libtiff 4.7.2 — Pass 2 rebuild with libwebp support
# BLFS 13.0
#
# Pass 1 builds libtiff without libwebp because libwebp depends on
# libtiff (circular dependency). After libwebp is installed, this
# pass rebuilds libtiff with WebP format support.

configure() {
    set -e
    cmake -B build                     \
          -DCMAKE_INSTALL_PREFIX=/usr  \
          -DCMAKE_BUILD_TYPE=Release   \
          -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
          -DBUILD_SHARED_LIBS=ON       \
          -DCMAKE_DISABLE_FIND_PACKAGE_Deflate=ON
}

build() {
    set -e
    cmake --build build -j${IGOS_JOBS}
}

do_install() {
    set -e
    DESTDIR="$DESTDIR" cmake --install build
}
