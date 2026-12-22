#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# firefox 153.9.0esr — Mozilla Firefox web browser
# Build options after BLFS 13.0, which carries 140.9.0esr.
#
# WARNING: This is a HUGE build (~15 SBU on 8-core, ~9 GB disk, needs 8 GB RAM)
# Ensure /dev/shm is mounted if building in chroot.
#
# Version selection: the Extended Support Release line, 153.
#   - The 140 line gets no more security fixes; 153 is the line Mozilla
#     repairs now, and thunderbird in this tier is on the same one.
#   - It asks for cbindgen 0.29.4 and nss 3.125.1, both in the core tier.
#   - 153 carries the changes that 140 needed patches for (Python 3.14,
#     glibc 2.43, FFmpeg 8, LLVM 22, ICU 78). One patch is left, our own:
#     the guard for the system AV1 library's symbols.

configure() {
    set -e -o pipefail
    # ICU: the system's (decided 2026-05-08). One shared library on the
    # system: a security rebuild of ICU reaches every program that uses it,
    # and ICU can be patched without rebuilding firefox.

    # Patches applied by builder PATCH phase (package.yml) with SHA256 validation.
    # Post-patch fixups only below.

    # Remove checksums from cargo crates for files the release archive does
    # not carry (.gitmodules), as the thunderbird recipe does.
    for crate in {minimal-lexical,cubeb-sys,wasi,glslopt,sfv}; do
        if [ -f third_party/rust/$crate/.cargo-checksum.json ]; then
            sed -e 's|,"[^"]*.gitmodules[^,]*[^,]||' \
                -e '$a\' \
                -i third_party/rust/$crate/.cargo-checksum.json
        fi
    done

    # Create mozconfig
    cat > mozconfig << "MOZEOF"
# If you have installed wireless-tools comment out this line:
ac_add_options --disable-necko-wifi

# Use system libraries for recommended dependencies
ac_add_options --with-system-av1
ac_add_options --with-system-icu
ac_add_options --with-system-libevent
ac_add_options --with-system-libvpx
ac_add_options --with-system-nspr
ac_add_options --with-system-nss
ac_add_options --with-system-webp

# Core build configuration
ac_add_options --prefix=/usr
ac_add_options --enable-application=browser

# The name this program's windows carry. The desktop finds a window's menu
# entry, and with it the icon in the dock, by this name. Without the line the
# build calls itself firefox-default, which no menu entry carries.
export MOZ_APP_REMOTINGNAME=firefox

ac_add_options --disable-crashreporter
ac_add_options --disable-updater
ac_add_options --disable-debug
ac_add_options --disable-debug-symbols
ac_add_options --disable-tests

# Default-browser-agent is a Windows-mostly service that probes/maintains
# Mozilla's default-browser usage telemetry. Off-switch confirmed in
# Firefox 75+ build options.
ac_add_options --disable-default-browser-agent

# NOTE: --enable-rust-simd intentionally OMITTED. encoding_rs's simd-accel
# feature requires nightly Rust (uses feature(core_intrinsics, portable_simd)).
# We ship stable Rust 1.95.0; build fails with E0599 in encoding_rs.
# Standard distro practice; encoding correct via scalar fallback paths.

ac_add_options --enable-strip
ac_add_options --enable-install-strip

# Official branding (cannot distribute the binary if you do this)
ac_add_options --enable-official-branding

ac_add_options --enable-system-ffi
ac_add_options --enable-system-pixman

ac_add_options --with-system-jpeg
ac_add_options --with-system-png
ac_add_options --with-system-zlib

# Disable sandboxed wasm libraries (seriously slows the build)
ac_add_options --without-wasm-sandboxed-libraries
MOZEOF
}

build() {
    set -e
    export MACH_BUILD_PYTHON_NATIVE_PACKAGE_SOURCE=none
    export MOZBUILD_STATE_PATH=$(pwd)/mozbuild

    # GCC detection handled system-wide by /etc/clang/clang.cfg
    # (--gcc-triple=x86_64-igos-linux-gnu)
    ./mach build
}

do_install() {
    set -e
    MACH_BUILD_PYTHON_NATIVE_PACKAGE_SOURCE=none \
        DESTDIR="$DESTDIR" ./mach install

    # Mozilla's policy file: what it turns off, the browser's own settings
    # cannot turn back on.
    #   DisableTelemetry           no telemetry is uploaded
    #   DisableFirefoxStudies      no studies
    #   DisableRemoteImprovements  no change to features or settings sent by
    #                              Mozilla between two updates (153 and later)
    # Under "Preferences" Firefox takes only settings whose names begin the
    # way its own list allows (allowedPrefixes in Policies.sys.mjs). It drops
    # any other name without a word a person would see, so a name such as
    # toolkit.telemetry.enabled does nothing here. The one setting we need
    # that the list refuses is locked in firefox.cfg, below.
    # The last of them: 153 asks Google for the plug-in that plays protected
    # video at the first start and every day, before it looks whether protected
    # video is turned on, and on Linux it is off. Without the question the
    # plug-in still comes, by Mozilla's own list, when a person turns it on.
    install -dm755 "${DESTDIR}/usr/lib/firefox/distribution"
    cat > "${DESTDIR}/usr/lib/firefox/distribution/policies.json" << 'POLICIES_EOF'
{
    "policies": {
        "DisableTelemetry": true,
        "DisableFirefoxStudies": true,
        "DisableRemoteImprovements": true,
        "DisablePocket": true,
        "DisableFeedbackCommands": true,
        "DontCheckDefaultBrowser": true,
        "DisableSystemAddonUpdate": true,
        "FirefoxHome": {
            "Pocket": false,
            "Snippets": false,
            "Highlights": false
        },
        "UserMessaging": {
            "ExtensionRecommendations": false,
            "FeatureRecommendations": false,
            "MoreFromMozilla": false,
            "SkipOnboarding": true,
            "UrlbarInterventions": false,
            "WhatsNew": false
        },
        "OverrideFirstRunPage": "",
        "OverridePostUpdatePage": "",
        "Preferences": {
            "datareporting.policy.dataSubmissionEnabled": { "Value": false, "Status": "locked" },
            "browser.discovery.enabled": { "Value": false, "Status": "locked" },
            "browser.crashReports.unsubmittedCheck.autoSubmit2": { "Value": false, "Status": "locked" },
            "browser.newtabpage.activity-stream.showSponsored": { "Value": false, "Status": "locked" },
            "browser.newtabpage.activity-stream.showSponsoredTopSites": { "Value": false, "Status": "locked" },
            "media.gmp-widevinecdm.allow-chromium-update": { "Value": false, "Status": "locked" }
        }
    }
}
POLICIES_EOF

    # The studies client (app.normandy) keeps asking Mozilla's server for
    # instructions at the first start and every six hours, even with studies
    # off, and no policy key stops it. Mozilla's own way to lock any setting
    # is a lock file beside the program, named by a file in defaults/pref.
    install -dm755 "${DESTDIR}/usr/lib/firefox/defaults/pref"
    cat > "${DESTDIR}/usr/lib/firefox/defaults/pref/autoconfig.js" << 'AUTOCONFIG_EOF'
// Read firefox.cfg beside the program: the settings locked there cannot be changed from the browser.
pref("general.config.filename", "firefox.cfg");
pref("general.config.obscure_value", 0);
AUTOCONFIG_EOF
    cat > "${DESTDIR}/usr/lib/firefox/firefox.cfg" << 'LOCKS_EOF'
// The first line of this file is not read by Firefox.
lockPref("app.normandy.enabled", false);
LOCKS_EOF

    # Menu integration ships IN THE ARCHIVE (owned payload) rather than
    # being written by a target-side hook: hook output lands after pkm
    # records the archive, so the desktop entry, 8 hicolor icons and the
    # pixmap arrived owned by nobody on every install. Everything here
    # copies material from the package's own staged payload; the icon-
    # cache/desktop-database refresh the old hook ended with is pkm's own
    # canonical per-package hook on the target.
    mkdir -pv "${DESTDIR}/usr/share/applications" "${DESTDIR}/usr/share/pixmaps"

    cat > "${DESTDIR}/usr/share/applications/firefox.desktop" << "DESKTOP_EOF"
[Desktop Entry]
Name=Firefox
Comment=Browse the World Wide Web
GenericName=Web Browser
Exec=firefox %u
Terminal=false
Type=Application
Icon=firefox
Categories=Network;WebBrowser;
MimeType=text/html;text/xml;application/xhtml+xml;application/xml;application/rss+xml;application/rdf+xml;image/gif;image/jpeg;image/png;x-scheme-handler/http;x-scheme-handler/https;x-scheme-handler/ftp;x-scheme-handler/chrome;video/webm;application/x-xpinstall;
StartupNotify=true
StartupWMClass=firefox
DESKTOP_EOF

    # hicolor icons from the upstream chrome bundle (matches BLFS)
    for s in 16 22 24 32 48 64 128 256; do
        if [ -f "${DESTDIR}/usr/lib/firefox/browser/chrome/icons/default/default${s}.png" ]; then
            install -Dm644 "${DESTDIR}/usr/lib/firefox/browser/chrome/icons/default/default${s}.png" \
                "${DESTDIR}/usr/share/icons/hicolor/${s}x${s}/apps/firefox.png"
        fi
    done

    # /usr/share/pixmaps/firefox.png — used by some menus that don't read hicolor
    if [ -f "${DESTDIR}/usr/lib/firefox/browser/chrome/icons/default/default48.png" ]; then
        install -Dm644 "${DESTDIR}/usr/lib/firefox/browser/chrome/icons/default/default48.png" \
            "${DESTDIR}/usr/share/pixmaps/firefox.png"
    fi
}

# do_test:
#   BLFS explicitly recommends NOT running Mozilla's test suite for distro
#   builds: it requires hours of additional time and many GB of disk for
#   marginal benefit. The configure step sets --disable-tests which removes
#   the relevant test binaries from the build graph entirely. Smoke testing
#   is performed at first-boot via the launcher (icon + desktop file).
#   See: BLFS xsoft/firefox.html "Testing Firefox" section.
check() {
    set -e
    return 0
}
