#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# Bash 5.3
# LFS 13.0 Section 8.37

# NON_INTERACTIVE_LOGIN_SHELLS (config-top.h): a login shell started with -c
# (argv[0] beginning with '-') reads /etc/profile and the login profile, as
# one started with --login does. The desktop session relaunches itself that
# way, so what /etc/profile.d adds reaches the apps started from it.
# DEFAULT_PATH_VALUE (config-top.h): the PATH a shell sets when its
# environment has none. Upstream's ends in '.', so such a shell would run a
# program from its working directory by name; this is the PATH
# /etc/environment gives every login session (intergenos-default-settings).
configure() {
    set -e
    ./configure --prefix=/usr             \
        --without-bash-malloc             \
        --with-installed-readline         \
        --docdir=/usr/share/doc/bash-5.3  \
        CPPFLAGS="-DNON_INTERACTIVE_LOGIN_SHELLS -DDEFAULT_PATH_VALUE='\"/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin\"'"
}

build() {
    set -e
    make -j${IGOS_JOBS}
}

check() {
    set -e
    chown -R tester .
    LC_ALL=C.UTF-8 su -s /usr/bin/expect tester << "EOF"
set timeout -1
spawn make tests
expect eof
lassign [wait] _ _ _ value
exit $value
EOF
}

do_install() {
    set -e
    make DESTDIR="$DESTDIR" install

    # /bin/sh and /usr/bin/sh symlinks → bash. Every #!/bin/sh script
    # on the system (grub-mkconfig, package post-install hooks, sysadmin
    # scripts) depends on these existing. On the build chroot these
    # are created by chroot-setup / temp-tools setup directly in $IGOS
    # and never packaged — same class shape as the /lib64 dynamic-
    # linker gap fixed at 0abd0de3. Surfaced 2026-05-26 install attempt
    # #9: grub-mkconfig died with "/bin/sh: bad interpreter: No such
    # file or directory" because /bin/sh didn't exist on the fresh
    # pkm-install target. Bash is the right semantic home (it IS the
    # shell that /bin/sh resolves to on this system; the symlink
    # belongs with the binary it points at).
    install -dm755 "${DESTDIR}/bin" "${DESTDIR}/usr/bin"
    ln -sfv bash "${DESTDIR}/bin/sh"
    ln -sfv bash "${DESTDIR}/usr/bin/sh"
}

# No post_install needed — the new bash is deployed to /usr/bin/bash
# by pkg_deploy and will be used automatically by subsequent packages.
# In an interactive build, you would run: exec /usr/bin/bash --login
