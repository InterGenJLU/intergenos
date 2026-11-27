#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
#
# intergenos-basic-set meta-package — no source, no build.
#
# Installs one file: the README beside this script, which names the functions
# every installed system carries and the packages that provide each (the kept
# list). The dependency list in package.yml is what actually pulls the
# applications in.

PKG_DIR="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"

do_install() {
    set -e
    install -Dm644 "${PKG_DIR}/README" \
        "${DESTDIR}/usr/share/doc/intergenos-basic-set/README"
}
