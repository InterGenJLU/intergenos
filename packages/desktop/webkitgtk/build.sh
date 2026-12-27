#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# webkitgtk 2.54.1 — Web content engine for GTK (GTK-4 version)
# BLFS 13.0

configure() {
    set -e
    # GTK before 4.22 scales the cursor image in place, so the image must be a copy,
    # as on the project's release branch webkitglib/2.54.
    local view=Source/WebKit/UIProcess/API/gtk/WebKitWebViewBase.cpp
    grep -qF 'auto& platformImage = nativeImage->platformImage();' "$view"
    sed -i 's/auto& platformImage = nativeImage->platformImage();/auto platformImage = nativeImage->platformImage();/' "$view"
    mkdir -vp build
    cd        build

    cmake -D CMAKE_BUILD_TYPE=Release         \
          -D CMAKE_INSTALL_PREFIX=/usr        \
          -D CMAKE_POLICY_VERSION_MINIMUM=3.5 \
          -D CMAKE_SKIP_INSTALL_RPATH=ON      \
          -D PORT=GTK                         \
          -D LIB_INSTALL_DIR=/usr/lib         \
          -D USE_LIBBACKTRACE=OFF             \
          -D USE_LIBHYPHEN=OFF                \
          -D ENABLE_GAMEPAD=OFF               \
          -D ENABLE_MINIBROWSER=ON            \
          -D ENABLE_DOCUMENTATION=OFF         \
          -D USE_WOFF2=OFF                    \
          -D USE_GTK4=ON                      \
          -D ENABLE_BUBBLEWRAP_SANDBOX=ON     \
          -D USE_SYSPROF_CAPTURE=NO           \
          -D ENABLE_SPEECH_SYNTHESIS=OFF      \
          -W no-dev -G Ninja ..
}

build() {
    set -e
    cd build
    # Limit parallelism — WebCore unified sources each use ~2GB RAM.
    # 16 parallel jobs on 32GB RAM triggers OOM killer.
    local jobs=${IGOS_JOBS}
    [ "$jobs" -gt 8 ] && jobs=8
    ninja -j${jobs}
}

do_install() {
    set -e
    cd build
    DESTDIR="$DESTDIR" ninja install
}
