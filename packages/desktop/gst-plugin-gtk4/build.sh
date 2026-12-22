#!/bin/bash
# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# gst-plugin-gtk4 1.28.10 — GStreamer GTK4 video sink (gtk4paintablesink)
# from the gst-plugins-rs workspace. Rust cdylib plugin — built from
# pre-vendored Cargo crates for the offline chroot build.
#
# Why this package exists (decided 2026-08-21): GNOME Snapshot (the camera
# application) hard-requires the gtk4paintablesink GStreamer element and
# aborts at launch when it is absent. The C gstreamer 1.28.1 plugin sets
# ship it nowhere — the element lives only in gst-plugins-rs (Rust).

configure() {
    set -e
    # The vendor archive carries the source replacements emitted by cargo
    # vendor for this release's unchanged upstream Cargo.lock.
    tar xf "${IGOS_SOURCES}/gst-plugin-gtk4-${version}-vendor.tar.xz" \
        --strip-components=1
}

build() {
    set -e
    export PATH="/opt/rustc/bin:$PATH"
    # Feature set (decided 2026-08-21): the GNOME-Wayland zero-copy path
    # (waylandegl + dmabuf) plus both X11 GL transports; gtk_v4_20 matches
    # the shipped gtk4 4.20.x. dmabuf requires gtk_v4_14+ and gst-video
    # v1_24+ — both satisfied by this stack. --locked pins the workspace
    # Cargo.lock; --offline fail-closes on anything the vendor set lacks.
    cargo build --package gst-plugin-gtk4 --release --locked --offline \
        --no-default-features \
        --features "waylandegl,x11egl,x11glx,dmabuf,gtk_v4_20"
}

do_install() {
    set -e
    install -vDm755 target/release/libgstgtk4.so \
        "${DESTDIR}/usr/lib/gstreamer-1.0/libgstgtk4.so"
}
