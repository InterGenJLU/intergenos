#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# nordic-theme 2.2.0 — Nordic GTK + gnome-shell theme (Nord palette)
#
# Upstream: github.com/EliverLara/Nordic v2.2.0
# License: GPL-3.0-or-later
#
# Installs one theme directory at /usr/share/themes/Nordic/ providing
# both GTK styles (gtk-2.0, gtk-3.0, gtk-4.0) AND a gnome-shell theme
# in a single bundle — exactly what the welcomer's Nordic combo expects
# (gtk_theme=Nordic + shell_theme=Nordic, same name for both).
#
# Source provenance: upstream ships pre-built CSS — no SCSS compilation
# needed. The release tarball's top-level dir is the theme bundle ready
# for drop-in install.

configure() {
    set -e
    :
}

build() {
    set -e
    :
}

do_install() {
    set -e
    local theme="${DESTDIR}/usr/share/themes/Nordic" dead
    install -dm755 "${theme}"
    # The parts of the theme, each by name: one that a later source renames
    # or drops stops the build here. The rest of the source does not ship:
    # kde/ (KDE does not look for it here, and twelve of its links lead
    # nowhere), the previews, the drawings' sources and upstream's own build
    # files. The license text ships in /usr/share/licenses.
    cp -a \
        gtk-2.0 \
        gtk-3.0 \
        gtk-4.0 \
        gnome-shell \
        cinnamon \
        metacity-1 \
        xfwm4 \
        assets \
        index.theme \
        "${theme}/"
    # The one drawing outside them that a person can have chosen by its path,
    # as a desktop background: it stays where it was.
    install -Dm644 extras/wallpapers/nordic-wall.jpg \
        "${theme}/extras/wallpapers/nordic-wall.jpg"
    # `pkm verify` reports such a link as a problem on every machine.
    dead=$(find "${theme}" -xtype l)
    if [ -n "${dead}" ]; then
        printf 'FATAL: links that lead nowhere:\n%s\n' "${dead}" >&2
        return 1
    fi
}

post_install() {
    set -e
    :
}
