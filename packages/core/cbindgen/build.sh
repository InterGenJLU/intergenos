#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# cbindgen 0.29.4 — C bindings generator for Rust
# BLFS 13.0 (which carries 0.29.2; Firefox and Thunderbird 153 ask for 0.29.4)

configure() {
    set -e
    # Extract vendored crate dependencies (built offline on host)
    tar xf "${IGOS_SOURCES}/cbindgen-${PKG_VERSION}-vendor.tar.xz" --strip-components=1
}

build() {
    set -e
    cargo build --release
}

check() {
    set -e
    cargo test --release || true
}

do_install() {
    set -e
    install -Dm755 target/release/cbindgen "${DESTDIR}/usr/bin/cbindgen"
}
