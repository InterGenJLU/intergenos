#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# cups 2.4.20 — Common UNIX Printing System
# BLFS 13.0

configure() {
    set -e
    # BLFS required fixes
    sed -i 's#@CUPS_HTMLVIEW@#firefox#' desktop/cups.desktop.in

    # The IPP previous-node check is included in the upstream source.

    # Preserve the installed library choices and printing identities explicitly.
    ./configure --libdir=/usr/lib                  \
                --with-rundir=/run/cups            \
                --with-system-groups=lpadmin       \
                --with-cups-user=lp                \
                --with-cups-group=lp               \
                --enable-libusb                    \
                --enable-acl                       \
                --enable-dbus                      \
                --with-dbusdir=/etc/dbus-1          \
                --enable-pam                       \
                --with-tls=openssl                 \
                --with-dnssd=avahi                 \
                --with-ondemand=systemd            \
                --with-systemd=/usr/lib/systemd/system \
                --with-container=none              \
                --with-docdir=/usr/share/cups/doc-${version}

    # AppArmor and snapd have no independent configure switches. Verify their
    # detected choices, together with the requested optional library support.
    local feature
    for feature in LIBUSB LIBZ ACL_INIT DBUS LIBPAM OPENSSL DNSSD AVAHI SYSTEMD LIBAPPARMOR; do
        if ! grep -qx "#define HAVE_${feature} 1" config.h; then
            echo "CUPS configure did not enable required HAVE_${feature}" >&2
            return 1
        fi
    done
    if ! grep -qx '/\* #undef HAVE_LIBSNAPDGLIB \*/' config.h; then
        echo 'CUPS configure selected unexpected snapd support' >&2
        return 1
    fi
}

build() {
    set -e
    make -j${IGOS_JOBS}
}

check() {
    set -e
    # The blanket suite mask was retired here 2026-08-19: it accepted every
    # failure the suite can produce, including one never seen before, which
    # is the unverified-claim class the security posture exists to kill. The
    # suite still runs; its result is now governed by the tests: block in
    # package.yml and reported by pkg_run_tests, so an environmental failure
    # is an announced waiver rather than an invisible pass.
    #
    # Corrected 2026-08-21: the reason recorded in package.yml described a
    # cause the build log does not show. The unit tests do run; the scheduler
    # test plan refuses to run as root and is what makes the target exit
    # non-zero. The reason now states that, so the waiver names the failure it
    # is actually waiving. -k is kept deliberately: it lets every unit test run
    # to completion before the refusal, which is what puts their output in the
    # log.
    LC_ALL=C pkg_run_tests "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/package.yml" \
        make -k check
}

do_install() {
    set -e
    make DESTDIR="$DESTDIR" install

    install -v -d -m755 "${DESTDIR}/usr/share/doc"
    ln -svnf ../cups/doc-${version} "${DESTDIR}/usr/share/doc/cups-${version}"

    # Client config + PAM config ship as owned payload (hook-contract wave).
    # Byte/mode-identical to the files the retired post_install wrote (644).
    install -dm755 "${DESTDIR}/etc/cups" "${DESTDIR}/etc/pam.d"
    echo "ServerName /run/cups/cups.sock" > "${DESTDIR}/etc/cups/client.conf"
    chmod 644 "${DESTDIR}/etc/cups/client.conf"

    cat > "${DESTDIR}/etc/pam.d/cups" << "EOF"
# Begin /etc/pam.d/cups
auth    include system-auth
account include system-account
session include system-session
# End /etc/pam.d/cups
EOF
    chmod 644 "${DESTDIR}/etc/pam.d/cups"
}

# No post_install hook. Default enablement of every unit this package ships is
# decided in one place — intergenos-base-files'
# /usr/lib/systemd/system-preset/80-intergenos-enable.preset — and applied by the
# `systemctl preset-all` pass the image build and the installer both run. A
# `systemctl enable` here was a second voice for the same decision and the preset
# pass reverted it, so the tree stated one default and shipped another. Decided
# 2026-08-19: the preset files own this; recipes do not enable their own units.
