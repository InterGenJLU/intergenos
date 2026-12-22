#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""What the Firefox and Thunderbird recipes leave on the machine.

The tests run each recipe's real configure() and do_install() in a scratch
folder. The program itself is a stand-in: a small `mach` that lays down the
files an installed browser has. Everything the recipe adds to them is real: the
build options, the policy file, the lock file, the menu entry, the icons.

What these tests do NOT prove, and nothing without the built program can: that
the program obeys the files. That is read in the running program each time the
recipe moves to a new release.
"""
import json
import re
import subprocess
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
BROWSERS = ("firefox", "thunderbird")

# Where each source archive keeps its bundled crates, and the crates of the 153
# archives whose checksum lists the recipes correct. 140 had one more, lmdb-rkv.
CRATES_IN = {"firefox": "third_party/rust", "thunderbird": "comm/third_party/rust"}
CRATES = ("minimal-lexical", "cubeb-sys", "wasi", "glslopt", "sfv")
ICONS_IN = {"firefox": "browser/chrome/icons/default", "thunderbird": "chrome/icons/default"}

MACH = """#!/bin/bash
[ "$1" = install ] || exit 0
d="$DESTDIR/usr/lib/{name}"
mkdir -p "$DESTDIR/usr/bin" "$d/{icons}"
touch "$DESTDIR/usr/bin/{name}" "$d/{name}" "$d/libxul.so"
for s in 16 22 24 32 48 64 128 256; do touch "$d/{icons}/default$s.png"; done
"""


def recipe(name):
    return yaml.safe_load((REPO_ROOT / "packages/extra" / name / "package.yml").read_text(encoding="utf-8"))


def run(name, function, source, stage):
    return subprocess.run(
        ["bash", "-c", f'source "{REPO_ROOT}/packages/extra/{name}/build.sh"; {function}'],
        cwd=source, capture_output=True, text=True,
        env={"PATH": "/usr/bin:/bin", "LC_ALL": "C", "DESTDIR": str(stage),
             "PKG_VERSION": str(recipe(name)["version"])},
    )


@pytest.fixture
def source(tmp_path):
    """Makes the part of a 153 source folder that a recipe's steps touch."""
    def make(name):
        folder = tmp_path / name
        for crate in CRATES:
            (folder / CRATES_IN[name] / crate).mkdir(parents=True)
            (folder / CRATES_IN[name] / crate / ".cargo-checksum.json").write_text(
                '{"files":{"Cargo.toml":"00","lib/.gitmodules":"11","src/lib.rs":"22"},"package":"33"}')
        mach = folder / "mach"
        mach.write_text(MACH.format(name=name, icons=ICONS_IN[name]))
        mach.chmod(0o755)
        return folder
    return make


@pytest.fixture
def installed(source, tmp_path):
    """The files a recipe installs, as a folder."""
    def make(name):
        stage = tmp_path / f"{name}-stage"
        result = run(name, "do_install", source(name), stage)
        assert result.returncode == 0, f"{name}'s install step stops: {result.stderr.strip()[-400:]}"
        return stage
    return make


@pytest.mark.parametrize("name", BROWSERS)
def test_the_configure_step_finishes_on_the_crates_the_release_carries(name, source):
    folder = source(name)
    result = run(name, "configure", folder, folder)
    assert result.returncode == 0, f"{name}'s configure step stops: {result.stderr.strip()[-400:]}"
    for crate in CRATES:
        files = json.loads((folder / CRATES_IN[name] / crate / ".cargo-checksum.json").read_text())["files"]
        assert list(files) == ["Cargo.toml", "src/lib.rs"], (
            f"{crate}'s checksum list still names a file the archive does not carry: {files}")


@pytest.mark.parametrize("name", BROWSERS)
def test_every_path_the_recipe_promises_is_installed(name, installed):
    stage = installed(name)
    missing = [p for p in recipe(name)["verify_paths"] if not (stage / p.lstrip("/")).exists()]
    assert not missing, f"{name}'s recipe promises files it does not install: {missing}"


def test_both_browsers_are_on_one_release_line():
    versions = {name: str(recipe(name)["version"]) for name in BROWSERS}
    lines = {v.split(".")[0] for v in versions.values()}
    assert len(lines) == 1 and all(v.endswith("esr") for v in versions.values()), (
        f"Firefox and Thunderbird are not on one Extended Support line: {versions}")
