#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# ffmpeg-nonfree 1.0 — Opt-in installer for ffmpeg with FDK-AAC
# InterGenOS extra tier
#
# The default InterGenOS ffmpeg ships under a redistributable license
# (no --enable-nonfree, no FDK-AAC linkage). Users who want the
# patent-encumbered nonfree variant of ffmpeg install this helper.
# It rebuilds ffmpeg from source with --enable-nonfree --enable-libfdk-aac
# and installs to /opt/ffmpeg-nonfree/ so the system ffmpeg remains
# untouched.
#
# Patent posture: see docs/legal/PATENTS.md (P-003 / P-015 audit findings).
# EULA: see docs/legal/payload-licenses.md (LicenseRef-FDK-AAC) and the
# in-helper acceptance prompt below.

FFMPEG_NONFREE_DIR="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"

configure() { set -e; :; }
build()     { set -e; :; }

do_install() {
    set -e
    mkdir -pv "${DESTDIR}/usr/bin"
    # This package ships the project's helper. FFmpeg is a build input used
    # to check the patch series; its source tree is not installed here.
    install -Dm644 "${FFMPEG_NONFREE_DIR}/../../../LICENSE" \
        "${DESTDIR}/usr/share/licenses/ffmpeg-nonfree/LICENSE-BY-SPDX"
    local patch_source="${IGOS_PATCHES:?The build must supply its verified patch directory}"
    local patch_target="${DESTDIR}/usr/share/ffmpeg-nonfree/patches"
    python3 - "${FFMPEG_NONFREE_DIR}/package.yml" "$patch_source" "$patch_target" << 'PATCHEOF'
import hashlib
from pathlib import Path
import sys
import yaml

recipe, source, target = map(Path, sys.argv[1:])
patches = yaml.safe_load(recipe.read_text())["patches"]
verified = []
for entry in patches:
    name, expected = entry["file"], entry["sha256"]
    if Path(name).name != name:
        raise SystemExit("ERROR: FFmpeg patch verification failed: invalid filename")
    data = (source / name).read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise SystemExit(f"ERROR: FFmpeg patch verification failed: {name}")
    verified.append((name, expected, data))
target.mkdir(parents=True, exist_ok=True)
for name, expected, data in verified:
    path = target / name
    path.write_bytes(data)
    path.chmod(0o644)
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise SystemExit(f"ERROR: FFmpeg patch verification failed after staging: {name}")
manifest = target / "SHA256SUMS"
manifest.write_text("".join(f"{expected}  {name}\n" for name, expected, _ in verified))
manifest.chmod(0o644)
PATCHEOF
    cat > "${DESTDIR}/usr/bin/igos-install-ffmpeg-nonfree" << 'HELPEREOF'
#!/bin/bash
# InterGenOS ffmpeg-nonfree Installer
#
# Rebuilds ffmpeg with --enable-nonfree --enable-libfdk-aac (FDK-AAC
# encoder) and installs to /opt/ffmpeg-nonfree/. The system
# /usr/bin/ffmpeg is NOT touched; this installer adds
# /usr/local/bin/ffmpeg-nonfree as a wrapper to /opt/ffmpeg-nonfree/bin/ffmpeg.

set -e

# H-007: source the helper-lib API for footprint tracking.
source /usr/share/igos/helpers/helper-lib.sh
if ! declare -F igos_helper_write_acceptance >/dev/null; then
    echo "  This installer needs an updated install helper library." >&2
    echo "  Run 'sudo pkm upgrade intergenos-helper-lib' and try again." >&2
    exit 1
fi

ACCEPTANCE_DIR="/var/lib/intergen/legal"
ACCEPTANCE_FILE="$ACCEPTANCE_DIR/ffmpeg-nonfree-1.0-accepted.json"
FFMPEG_VERSION="8.0.3"
FFMPEG_URL="https://ffmpeg.org/releases/ffmpeg-${FFMPEG_VERSION}.tar.xz"
FFMPEG_SHA256="6136812ea6d4e68bdba27e33c2a94382711cdf4f8602ffef056ff792bd6f9818"
PREFIX="/opt/ffmpeg-nonfree"
FFMPEG_PATCH_DIR="/usr/share/ffmpeg-nonfree/patches"
FFMPEG_PATCH_LIST_SHA256="@FFMPEG_PATCH_LIST_SHA256@"

ffmpeg_apply_patches() {
    if ! printf '%s  %s\n' "$FFMPEG_PATCH_LIST_SHA256" "$FFMPEG_PATCH_DIR/SHA256SUMS" | sha256sum --check --strict - ||
       ! (cd "$FFMPEG_PATCH_DIR" && sha256sum --check --strict SHA256SUMS); then
        echo "ERROR: FFmpeg patch verification failed." >&2
        return 1
    fi
    while read -r digest filename; do
        if ! patch -Np1 -i "$FFMPEG_PATCH_DIR/$filename" --batch; then
            echo "ERROR: Could not apply FFmpeg patch: $filename" >&2
            return 1
        fi
    done < "$FFMPEG_PATCH_DIR/SHA256SUMS"
}

if [ "$(id -u)" -ne 0 ]; then
    echo "ERROR: Run via 'sudo pkm install ffmpeg-nonfree' instead."
    echo "Installing this way does not record the files with pkm;"
    echo "pkm files/verify/remove will not see the installed files."
    exit 1
fi

cat <<'BANNER'

  InterGenOS ffmpeg-nonfree Installer
  ====================================

  This helper builds and installs a variant of ffmpeg with PATENT-
  ENCUMBERED codecs that the default InterGenOS ffmpeg deliberately
  does NOT include:

    --enable-nonfree     (license-incompatible-with-redistribution mode)
    --enable-libfdk-aac  (Fraunhofer FDK AAC encoder/decoder)

  PATENT EXPOSURE
  ---------------
  FDK-AAC is patent-encumbered. The Fraunhofer FDK AAC license
  permits source and binary REDISTRIBUTION but does NOT grant patent
  licenses; users and redistributors in patent-enforcing jurisdictions
  must obtain those separately if their use case requires.

  The ffmpeg --enable-nonfree mode produces a binary that is NOT
  redistributable per FFmpeg's own documentation. Building this on
  your machine FOR YOUR OWN USE is generally low-risk personally;
  REDISTRIBUTING the resulting binary triggers the patent and
  license issues.

  WHAT THIS INSTALLER DOES
  ------------------------
  - Downloads ffmpeg-${FFMPEG_VERSION} from ffmpeg.org (sha256 verified)
  - Builds it with --enable-nonfree --enable-libfdk-aac
  - Installs to /opt/ffmpeg-nonfree/ (system /usr/bin/ffmpeg is untouched)
  - Installs /usr/local/bin/ffmpeg-nonfree as wrapper to the new binary
  - Records your acceptance at /var/lib/intergen/legal/ for audit

  Estimated time: 20-40 minutes on modern hardware.
  Estimated disk: ~500 MB build dir + ~150 MB install.

  REFERENCES
  ----------
  - https://www.ffmpeg.org/legal.html
  - https://github.com/mstorsjo/fdk-aac/blob/master/NOTICE
  - InterGenOS docs/legal/PATENTS.md
  - InterGenOS docs/legal/payload-licenses.md

BANNER

if [ -f "$ACCEPTANCE_FILE" ]; then
    echo "Acceptance already recorded at $ACCEPTANCE_FILE"
    echo "Proceeding to build."
else
    echo ""
    echo "  Do you accept the patent posture above and authorize"
    echo "  building ffmpeg-nonfree on this machine for your own use?"
    echo "  Type 'I ACCEPT' (exact match, capitals) to proceed:"
    echo ""
    read -r REPLY
    if [ "$REPLY" != "I ACCEPT" ]; then
        echo "Acceptance not given. Exiting."
        exit 10
    fi
    mkdir -p "$ACCEPTANCE_DIR"
    igos_helper_write_acceptance "$ACCEPTANCE_FILE" \
        ffmpeg-nonfree 1.0 'GPL-3.0-or-later AND FDK-AAC' \
        ffmpeg_version "${FFMPEG_VERSION}" ffmpeg_url_sha256 "${FFMPEG_SHA256}"
    echo "Acceptance recorded at $ACCEPTANCE_FILE"
fi

# H-007: initialize the manifest now that root + acceptance are confirmed.
# Must come before any record_* call.
igos_helper_init "ffmpeg-nonfree"

# Row F decision (2026-05-19): DELIBERATELY do NOT track the acceptance
# JSON in the manifest. The acceptance is a durable patent-posture
# consent record stored at /var/lib/intergen/legal/ (per docs/legal/
# PATENTS.md). `pkm remove ffmpeg-nonfree` should leave the file in
# place so a subsequent reinstall reads the existing acceptance and
# skips the patent-posture re-prompt (per the if-acceptance-exists
# branch above). Treating the consent record like a manifest-managed
# payload would silently void prior consent on every uninstall +
# force re-consent on every reinstall, which is user-hostile UX for
# what is by design a durable legal-trail artifact. The
# post_install_action below captures the consent event in pkm's
# operation log as transparency-log content without making the file
# itself manifest-managed.
igos_helper_record_post_install_action \
    "User accepted FDK-AAC patent posture (acceptance artifact at $ACCEPTANCE_FILE)"

TMPDIR=$(mktemp -d)
# BLOCKING-D fix (2026-05-19): register TMPDIR cleanup via the
# helper-lib's IGOS_HELPER_USER_CLEANUP env var instead of `trap EXIT`.
# Installing a native trap would collide with the one igos_helper_init
# installs for partial-manifest sidecar emission (bash trap-replace
# semantics; no native composition).
IGOS_HELPER_USER_CLEANUP="rm -rf $TMPDIR"

echo ""
echo "Downloading ffmpeg-${FFMPEG_VERSION}..."
cd "$TMPDIR"
wget -q --show-progress -O ffmpeg.tar.xz "$FFMPEG_URL"
echo "${FFMPEG_SHA256}  ffmpeg.tar.xz" | sha256sum -c -

echo ""
echo "Extracting and building..."
tar xf ffmpeg.tar.xz
cd "ffmpeg-${FFMPEG_VERSION}"
ffmpeg_apply_patches

# H-007: record the upstream ffmpeg version on the manifest.
igos_helper_set_version "$FFMPEG_VERSION"

./configure --prefix="$PREFIX"      \
            --enable-gpl            \
            --enable-version3       \
            --enable-nonfree        \
            --enable-libfdk-aac     \
            --enable-libx264        \
            --enable-libx265        \
            --enable-libmp3lame     \
            --enable-libvpx         \
            --enable-libopus        \
            --enable-openssl        \
            --disable-static        \
            --enable-shared

make -j"$(nproc)"
make install

# H-007: record every file + symlink under the install prefix so
# pkm files / verify / remove see the deposited ffmpeg-nonfree
# footprint. The find walk catches binaries, shared libraries,
# headers, pkg-config files, and man pages — everything make install
# placed under /opt/ffmpeg-nonfree/.
while IFS= read -r f; do
    igos_helper_record_file "$f"
done < <(find /opt/ffmpeg-nonfree -type f -o -type l 2>/dev/null)

# Wrapper at /usr/local/bin/ffmpeg-nonfree
mkdir -p /usr/local/bin
cat > /usr/local/bin/ffmpeg-nonfree <<WRAPPER
#!/bin/bash
exec ${PREFIX}/bin/ffmpeg "\$@"
WRAPPER
chmod 755 /usr/local/bin/ffmpeg-nonfree

# H-007: record the /usr/local/bin/ffmpeg-nonfree wrapper.
igos_helper_record_file /usr/local/bin/ffmpeg-nonfree

# H-007: record runtime deps so pkm reverse-dep tracking warns the
# user before glibc or any codec lib gets removed while
# ffmpeg-nonfree still links against it.
igos_helper_record_dep glibc
igos_helper_record_dep fdk-aac
igos_helper_record_dep x264
igos_helper_record_dep x265
igos_helper_record_dep lame
igos_helper_record_dep libvpx
igos_helper_record_dep opus
igos_helper_record_dep openssl
igos_helper_record_dep zlib

# H-007: finalize the manifest. Atomic mv ensures pkm sees either the
# complete manifest or nothing at all — never a half-finished
# intermediate state.
igos_helper_commit

cat <<DONE

  ffmpeg-nonfree installed.

  System ffmpeg (redistributable): /usr/bin/ffmpeg
  Nonfree variant (your build):    /usr/local/bin/ffmpeg-nonfree
  Library install prefix:          ${PREFIX}

  To use the nonfree variant, invoke as 'ffmpeg-nonfree' explicitly.

DONE
HELPEREOF
    local manifest_sha256
    manifest_sha256="$(sha256sum "$patch_target/SHA256SUMS")"
    manifest_sha256="${manifest_sha256%% *}"
    sed -i "s/@FFMPEG_PATCH_LIST_SHA256@/$manifest_sha256/" \
        "${DESTDIR}/usr/bin/igos-install-ffmpeg-nonfree"
    chmod 755 "${DESTDIR}/usr/bin/igos-install-ffmpeg-nonfree"
}
