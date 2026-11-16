#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# libde265 1.1.3 — Open source H.265/HEVC video decoder
# BLFS 13.0

configure() {
    set -e
    cmake -S . -B build                 \
          -DCMAKE_INSTALL_PREFIX=/usr   \
          -DCMAKE_INSTALL_LIBDIR=lib     \
          -DCMAKE_BUILD_TYPE=Release     \
          -DBUILD_SHARED_LIBS=ON         \
          -DENABLE_DECODER=ON            \
          -DENABLE_ENCODER=OFF           \
          -DENABLE_SHERLOCK265=OFF       \
          -DENABLE_INTERNAL_DEVELOPMENT_TOOLS=OFF \
          -DENABLE_SDL=OFF               \
          -DENABLE_SIMD=ON               \
          -DENABLE_AVX2=OFF              \
          -DENABLE_AVX512=OFF
}

build() {
    set -e
    cmake --build build -j${IGOS_JOBS}
}

do_install() {
    set -e
    DESTDIR="$DESTDIR" cmake --install build
}
