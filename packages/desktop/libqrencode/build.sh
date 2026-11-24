#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# libqrencode 4.1.1 — QR code encoding library
# BLFS 13.0

configure() {
    set -e
    # libqrencode 4.1.1's CMakeLists.txt sets cmake_minimum_required to a
    # version <3.5; CMake 4.x removed compat for that range. The official
    # workaround per CMake's own error message is to set the policy
    # version explicitly. Tracked as candidate for framework-level
    # auto-injection if more packages hit the same compat removal.
    # Keep the static archive position-independent for shared-object consumers.
    # Upstream selects one library form per configuration. Build the utility
    # with the static form so its runtime requirements stay unchanged.
    local form shared tools
    for form in static shared; do
        shared=OFF
        tools=ON
        if [[ "$form" == shared ]]; then
            shared=ON
            tools=OFF
        fi
        cmake -B "build-$form"                  \
          -DCMAKE_POLICY_VERSION_MINIMUM=3.5    \
          -DCMAKE_INSTALL_PREFIX=/usr           \
          -DCMAKE_BUILD_TYPE=Release            \
          -DCMAKE_POSITION_INDEPENDENT_CODE=ON  \
          -DBUILD_SHARED_LIBS="$shared"         \
          -DWITH_TOOLS="$tools"
    done
}

build() {
    set -e
    cmake --build build-static -j${IGOS_JOBS}
    cmake --build build-shared -j${IGOS_JOBS}
}

do_install() {
    set -e
    DESTDIR="$DESTDIR" cmake --install build-shared
    DESTDIR="$DESTDIR" cmake --install build-static
}
