#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# gh 2.95.0 — GitHub's official command-line tool (MIT)
# Upstream: https://github.com/cli/cli
#
# Build profile: custom. gh's Makefile delegates `bin/gh` to
# `script/build.go` (a tiny Go build wrapper); it ultimately runs a plain
# `go build ./cmd/gh` with version/date stamped into
# internal/build.{Version,Date} via -ldflags. We drive `make bin/gh
# manpages completions` then `make install`, matching upstream's own
# packaging path with one declared patch and no other downstream change
# (Fedora/Debian flags are a trap, build-rules §2.8): package.yml's patch sets
# the telemetry default to disabled, and check() proves it on the built
# binary. Entrypoint package is ./cmd/gh; ./cmd/gen-docs generates the man
# pages offline.
#
# Go-vendor pattern (established Go-package precedent — lego/lazygit/caddy/
# etcd at the extra tier): the build chroot is OFFLINE, so the ~hundreds of
# Go module deps are pre-vendored into a reproducible gh-2.95.0-vendor.tar.xz
# (generated host-side via `go mod vendor`, packed with --sort=name
# --owner=0 --group=0 --numeric-owner --mtime=@SOURCE_DATE_EPOCH, same
# discipline as cargo-vendor-gen.sh). configure() unpacks vendor/ + go.mod +
# go.sum at the source root; build() runs with GOFLAGS=-mod=vendor so the
# module-cache lookup short-circuits to vendor/ and never reaches
# proxy.golang.org. CGO is not required (gh is pure-Go).
#
# GOTOOLCHAIN=local: gh's go.mod declares `toolchain go1.26.4`, and a go
# older than that line would otherwise try to FETCH that toolchain over the
# network. Pinning to local makes the build use the in-tree go
# (packages/core/go) and never fetch one; the in-tree go satisfies the
# `go 1.26.0` floor. GH_VERSION is set so script/build.go's version() does
# not fall back to `git describe` (the chroot has no .git tree).

BUILD_DIR="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"

configure() {
    set -e
    # Unpack the pre-vendored Go module deps into the source tree
    # (wrapper dir gh-2.95.0/ holds vendor/ + go.mod + go.sum).
    if [ -f "${IGOS_SOURCES}/gh-${PKG_VERSION}-vendor.tar.xz" ]; then
        tar -xJf "${IGOS_SOURCES}/gh-${PKG_VERSION}-vendor.tar.xz" \
            --strip-components=1
    else
        echo "ERROR: gh-${PKG_VERSION}-vendor.tar.xz not found in IGOS_SOURCES"
        echo "Run: go mod vendor for gh-${PKG_VERSION} prior to build"
        exit 1
    fi
}

build() {
    set -e
    export GOTOOLCHAIN=local
    export CGO_ENABLED=0
    export GOFLAGS="-mod=vendor -buildvcs=false"
    export GH_VERSION="${PKG_VERSION}"

    # Build the binary, the man pages, and the shell completions. The
    # Makefile rules invoke script/build.go (go build ./cmd/gh) and
    # ./cmd/gen-docs — all offline against vendor/.
    make bin/gh
    make manpages
    make completions
}

check() {
    set -e
    # `go test ./...` reaches GitHub's live API in the integration suites and
    # is not chroot-friendly; the binary's identity is verified by the
    # pre-squashfs verify_paths audit + `gh --version` at first use.
    #
    # What this phase does prove is the property the declared patch exists
    # for, on the binary just built: run with an empty home and no telemetry
    # variable, gh reads its telemetry setting as disabled, and a command run
    # with every event sampled builds no telemetry service, so it writes no
    # device identifier and starts no sender. The endpoint is pinned to a
    # closed local port, so nothing could leave even if a sender started.
    local home got
    home="$(mktemp -d)"
    gh_empty_home() {
        env -i PATH="$PATH" HOME="$home" XDG_CONFIG_HOME="$home/.config" \
            XDG_STATE_HOME="$home/.local/state" XDG_DATA_HOME="$home/.local/share" \
            XDG_CACHE_HOME="$home/.cache" GH_NO_UPDATE_NOTIFIER=1 \
            GH_TELEMETRY_SAMPLE_RATE=100 GH_TELEMETRY_ENDPOINT_URL=http://127.0.0.1:9 \
            ./bin/gh "$@"
    }
    got="$(gh_empty_home config get telemetry)"
    if [ "$got" != "disabled" ]; then
        echo "ERROR: the built gh reads telemetry as '$got' with an empty home; package.yml's patch sets it to disabled"
        rm -rf "$home"
        return 1
    fi
    gh_empty_home config get git_protocol >/dev/null
    if [ -e "$home/.local/state/gh/device-id" ]; then
        echo "ERROR: the built gh wrote a telemetry device identifier with telemetry off"
        rm -rf "$home"
        return 1
    fi
    rm -rf "$home"
    echo "check: the built gh reads telemetry as disabled with an empty home and writes no device identifier"
}

do_install() {
    set -e
    # Drive upstream's own install rule (prefix=/usr lands /usr/bin/gh,
    # /usr/share/man/man1/gh*.1, and the bash/fish/zsh completions).
    make install prefix=/usr DESTDIR="$DESTDIR"

    # Install LICENSE for runtime inspection.
    install -Dm644 LICENSE "$DESTDIR/usr/share/licenses/gh/LICENSE"
}
