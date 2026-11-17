#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# ImageMagick 7.1.2-36 — Image processing and conversion suite
# BLFS 13.0

configure() {
    set -e
    # The security policy is upstream's limited variant, installed as
    # /etc/ImageMagick-7/policy.xml (sysconfdir/ImageMagick-7). It refuses to
    # read PDF, PostScript, SVG, MVG, TXT and XPS files (writing them is
    # allowed), turns off the MSL scripting, URL and video modules, refuses
    # pipes, indirect reads of a file named after an at sign, and paths under
    # /etc, and limits the memory, disk, time, size and frame count of one
    # image. Editing that file allows a refused format again.
    # Each delegate is named on or off. configure turns a delegate on when its
    # library is found, so an unnamed one would follow the build root's contents.
    # On: the libraries declared in package.yml. Off: every other delegate.
    ./configure --prefix=/usr          \
                --sysconfdir=/etc      \
                --enable-hdri          \
                --with-modules         \
                --with-perl=no         \
                --disable-static       \
                --with-security-policy=limited \
                --with-bzlib           \
                --with-fontconfig      \
                --with-freetype        \
                --with-jpeg            \
                --with-jxl             \
                --with-lcms            \
                --with-lzma            \
                --with-openjp2         \
                --with-png             \
                --with-tiff            \
                --with-webp            \
                --with-x               \
                --with-xml             \
                --with-zlib            \
                --without-autotrace    \
                --without-djvu         \
                --without-dmr          \
                --without-dps          \
                --without-fftw         \
                --without-flif         \
                --without-fpx          \
                --without-gslib        \
                --without-gvc          \
                --without-heic         \
                --without-jbig         \
                --without-lqr          \
                --without-openexr      \
                --without-pango        \
                --without-raqm         \
                --without-raw          \
                --without-rsvg         \
                --without-uhdr         \
                --without-wmf          \
                --without-zip          \
                --without-zstd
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
    make DESTDIR="$DESTDIR" \
         DOCUMENTATION_PATH=/usr/share/doc/imagemagick-7.1.2 \
         install
}
