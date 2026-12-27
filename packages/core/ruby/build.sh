#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# ruby 4.0.9 — Ruby programming language
# BLFS 13.0

# Configure looks for dot and doxygen before it reads --enable-install-capi,
# which is off here: no C API documents are built or shipped. The two empty
# answers keep the result the same whether or not the build root has the tools.
configure() {
    set -e
    ./configure --prefix=/usr      \
                --enable-shared    \
                --disable-rpath    \
                --without-valgrind \
                --without-baseruby \
                ac_cv_func_qsort_r=no \
                ac_cv_prog_DOT= ac_cv_prog_DOXYGEN=
}

build() {
    set -e
    make -j${IGOS_JOBS}
}

do_install() {
    set -e
    make DESTDIR="$DESTDIR" install
}
