#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# whitesur-icon-theme 2025-12-27 — macOS-inspired icon theme (3 brightness variants)
#
# Upstream: github.com/vinceliuice/WhiteSur-icon-theme
# License: GPL-3.0-or-later
#
# Installs three icon-theme directories at /usr/share/icons/:
#   * WhiteSur        (default)
#   * WhiteSur-light
#   * WhiteSur-dark   <-- referenced by the WhiteSur welcomer combo
#
# Build profile: shell installer install.sh -d <dest>. The installer's
# default invocation (no extra flags) selects the base theme + all three
# brightness variants — exactly what we want. The installer calls
# gtk-update-icon-cache mid-install, which would either fail in the
# chroot build env or pollute the build with cache binaries we don't
# want shipped; sed-strip those calls before invoking install.sh.

configure() {
    set -e
    # Neutralize gtk-update-icon-cache calls — defer caching to post_install.
    sed -i 's|gtk-update-icon-cache|true|g' install.sh
    # In the 22-pixel status folder 36 links, the phases of the moon, look for
    # weather-clear-night.svg. Upstream ships that drawing there only as
    # weather-clear-night-symbolic.svg, so the links get the name they look
    # for. A source that brings the name itself stops the build: this link is
    # then no longer wanted.
    if [ -e src/status/22/weather-clear-night.svg ]; then
        echo "FATAL: the source has src/status/22/weather-clear-night.svg itself; remove the link this recipe makes" >&2
        return 1
    fi
    ln -s weather-clear-night-symbolic.svg links/status/22/weather-clear-night.svg
}

build() {
    set -e
    :  # No build step.
}

do_install() {
    set -e
    local dead
    install -dm755 "${DESTDIR}/usr/share/icons"
    bash install.sh -d "${DESTDIR}/usr/share/icons"
    # `pkm verify` reports such a link as a problem on every machine.
    dead=$(find "${DESTDIR}/usr/share/icons" -xtype l)
    if [ -n "${dead}" ]; then
        printf 'FATAL: links that lead nowhere:\n%s\n' "${dead}" >&2
        return 1
    fi
}

post_install() {
    set -e
    for d in WhiteSur WhiteSur-light WhiteSur-dark ; do
        gtk-update-icon-cache -q "/usr/share/icons/${d}" 2>/dev/null || true
    done
}
