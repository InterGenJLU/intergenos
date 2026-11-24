#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# bash-completion 2.17.0 — Programmable tab-completion for Bash
# BLFS 13.0

configure() {
    set -e
    # The loader goes to /etc/profile.d, which /etc/profile and /etc/bashrc
    # read; with the default sysconfdir it lands under /usr/etc, which
    # nothing reads, and no shell loads a completion.
    ./configure --prefix=/usr --sysconfdir=/etc
}

build() {
    set -e
    make -j${IGOS_JOBS}
}

do_install() {
    set -e
    make DESTDIR="$DESTDIR" install
}
