#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# ImageMagick 7.1.2-36 — Image processing and conversion suite
# BLFS 13.0

configure() {
    set -e
    # The security policy is upstream's limited variant, installed as
    # /etc/ImageMagick-7/policy.xml (sysconfdir/ImageMagick-7), with one rule
    # from upstream's secure variant that do_install adds: no delegate
    # program is started. ImageMagick refuses to read PDF, PostScript, SVG,
    # MVG, TXT and XPS files, and because Ghostscript, Inkscape and the other
    # delegate programs are never started, EPS and the rest of the PostScript
    # family, Adobe Illustrator files, EPDF, PDFA, pocketmod and SVGZ are not
    # read either. Raster conversion, resizing, text with a named font and
    # standard input and output still work. The MSL scripting, URL and video
    # modules are off; pipes, indirect reads of a file named after an at
    # sign, and paths under /etc are refused; one image keeps at most 768 MiB
    # and 32 megapixels in memory before the rest goes to disk, and is limited
    # to 2 GiB of disk, 240 seconds, 16,000 pixels a side and fewer than 64
    # frames. Editing that file allows a refused format or program again.
    # Each delegate is named on or off. configure turns a delegate on when its
    # library is found, so an unnamed one would follow the build root's contents.
    # On: the libraries declared in package.yml. Off: every other delegate.
    # The last line answers the search for a Ghostscript program with none,
    # so the result is the same whether or not the build root has one.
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
                --without-zstd         \
                ac_cv_path_PSDelegate=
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

    # The shipped policy is upstream's limited file plus one rule taken
    # verbatim from upstream's secure file (config/policy-secure.xml), which
    # refuses every delegate program. The limited file carries that rule
    # commented out; the rule goes on the line after the commented copy.
    # Both sides of the edit are checked, so a changed upstream file stops
    # the build instead of shipping a policy nobody has read.
    local policy="$DESTDIR/etc/ImageMagick-7/policy.xml"
    local commented='  <!-- <policy domain="delegate" rights="none" pattern="*"/> -->'
    local rule='  <policy domain="delegate" rights="none" pattern="*"/>'
    local lines
    if [ ! -f "$policy" ]; then
        echo "ERROR: $policy was not staged." >&2
        exit 1
    fi
    if [ "$(grep -cxF -e "$commented" "$policy")" != "1" ] ||
       [ "$(grep -cxF -e "$rule" "$policy")" != "0" ]; then
        echo "ERROR: $policy is not the limited file this recipe expects:" >&2
        echo "       its commented delegate rule must appear once and the" >&2
        echo "       rule itself not at all." >&2
        exit 1
    fi
    lines=$(wc -l < "$policy")
    awk -v after="$commented" -v rule="$rule" \
        '{ print } $0 == after { print rule }' "$policy" > "$policy.new"
    cat "$policy.new" > "$policy"
    rm -f "$policy.new"
    if [ "$(grep -cxF -e "$rule" "$policy")" != "1" ] ||
       [ "$(wc -l < "$policy")" != "$((lines + 1))" ]; then
        echo "ERROR: the delegate rule was not added exactly once to $policy." >&2
        exit 1
    fi
    echo "[posture] staged policy: upstream's limited file plus the rule that starts no delegate program"
}
