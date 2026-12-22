#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The nss recipe installs the files its release builds, and no others.

nss's makefiles have no install step of their own, so the recipe's do_install()
names every file it copies out of the build's `dist` folder. Upstream stopped
building the static library libcrmf.a in 3.124. A recipe that still names it
stops at its install step, after the whole library has been compiled.

These tests run the recipe's real do_install() over a stand-in `dist` folder
that holds the kinds of file a 3.126 build leaves there.

The version of nss is written in three more places than its own recipe: the
32-bit recipe, and one line for each of the two in the script that builds the
core packages. The last test holds all four to one version, because a line left
behind would build the old release without a word.

What these tests do NOT prove: that nss compiles. Only its build does.
"""
import re
import subprocess
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
NSS = REPO_ROOT / "packages/core/nss"
LIB32_NSS = REPO_ROOT / "packages/core/lib32-nss"
DRIVER = REPO_ROOT / "scripts/chroot-build-core-extra.sh"

# What `dist` holds after a 3.126 build, by kind: shared libraries, the check
# files made beside them, the three programs, and the two header folders.
LIBRARIES = ("libnss3.so", "libssl3.so", "libsoftokn3.so")
CHECK_FILES = ("libsoftokn3.chk",)
PROGRAMS = ("certutil", "nss-config", "pk12util")


def recipe(folder):
    return yaml.safe_load((folder / "package.yml").read_text(encoding="utf-8"))


@pytest.fixture
def built(tmp_path):
    """A source folder as the build leaves it, and an empty staging folder."""
    source = tmp_path / "source"
    out = source / "dist/Linux6.18_x86_64_cc_glibc_PTH_64_OPT.OBJ"
    (out / "lib").mkdir(parents=True)
    (out / "bin").mkdir()
    for name in LIBRARIES + CHECK_FILES:
        (out / "lib" / name).write_bytes(b"stand-in")
    for name in PROGRAMS:
        (out / "bin" / name).write_bytes(b"stand-in")
    for kind in ("public", "private"):
        headers = source / "dist" / kind / "nss"
        headers.mkdir(parents=True)
        (headers / f"{kind}.h").write_text("/* stand-in */\n")
    template = source / "nss/pkg/pkg-config"
    template.mkdir(parents=True)
    (template / "nss.pc.in").write_text("Version: %NSS_VERSION%\n")
    return source, tmp_path / "stage"


def install(source, stage):
    return subprocess.run(
        ["bash", "-c", f'source "{NSS}/build.sh"; do_install'],
        cwd=source, capture_output=True, text=True,
        env={"PATH": "/usr/bin:/bin", "DESTDIR": str(stage),
             "PKG_VERSION": str(recipe(NSS)["version"]), "LC_ALL": "C"},
    )


def test_the_install_step_finishes_on_what_the_release_builds(built):
    source, stage = built
    result = install(source, stage)
    assert result.returncode == 0, (
        "nss's install step stops on the files a 3.126 build leaves: "
        f"{result.stderr.strip()[-400:]}"
    )


def test_every_path_the_recipe_promises_is_installed(built):
    source, stage = built
    install(source, stage)
    missing = [p for p in recipe(NSS)["verify_paths"]
               if not (stage / p.lstrip("/")).exists()]
    assert not missing, f"nss's recipe promises files its release does not build: {missing}"


def test_nss_is_one_version_everywhere_it_is_built():
    text = DRIVER.read_text(encoding="utf-8")
    versions = {
        "packages/core/nss/package.yml": str(recipe(NSS)["version"]),
        "packages/core/lib32-nss/package.yml": str(recipe(LIB32_NSS)["version"]),
    }
    for name in ("nss", "lib32-nss"):
        lines = re.findall(
            rf'^run_package "{name}" "{name}" "([^"]+)" \\\n\s*"nss-([^"]+)\.tar\.gz"',
            text, re.M)
        assert len(lines) == 1, f"{DRIVER.name} builds {name} on {len(lines)} lines, not 1"
        versions[f"{DRIVER.name}, the version of {name}"] = lines[0][0]
        versions[f"{DRIVER.name}, the archive of {name}"] = lines[0][1]
    for folder in (NSS, LIB32_NSS):
        url = recipe(folder)["source"][0]["url"]
        tag = re.search(r"/NSS_([0-9_]+)_RTM/", url)
        assert tag, f"{folder.name}'s address does not name a release: {url}"
        versions[f"{folder.name}'s address"] = tag.group(1).replace("_", ".")
    assert len(set(versions.values())) == 1, f"nss is pinned at different versions: {versions}"
