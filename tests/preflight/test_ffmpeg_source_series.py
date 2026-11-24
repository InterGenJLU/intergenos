# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Exercise the packaged nonfree source pins and patch verification boundary."""

import hashlib
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml


REPO = Path(__file__).resolve().parents[2]
BUILD = REPO / "packages/extra/ffmpeg-nonfree/build.sh"


def _stage(tmp_path):
    stage = tmp_path / "stage"
    result = subprocess.run(
        ["/bin/bash", "-c", 'set -e; source "$1"; do_install', "bash", str(BUILD)],
        env=dict(os.environ, DESTDIR=str(stage), IGOS_PATCHES=str(REPO / "build/patches")),
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return stage


def test_nonfree_source_matches_desktop():
    recipe = yaml.safe_load((REPO / "packages/desktop/ffmpeg/package.yml").read_text())
    text = BUILD.read_text()
    version = re.search(r'^FFMPEG_VERSION="([^"]+)"$', text, re.M).group(1)
    digest = re.search(r'^FFMPEG_SHA256="([^"]+)"$', text, re.M).group(1)
    assert version == recipe["version"]
    assert digest == recipe["source"][0]["sha256"]


def test_installed_patch_bytes_and_order_match_desktop(tmp_path):
    recipe = yaml.safe_load((REPO / "packages/desktop/ffmpeg/package.yml").read_text())
    stage = _stage(tmp_path)
    bundle = stage / "usr/share/ffmpeg-nonfree/patches"
    rows = [line.split() for line in (bundle / "SHA256SUMS").read_text().splitlines()]
    assert rows == [[row["sha256"], row["file"]] for row in recipe["patches"]]
    for digest, filename in rows:
        data = (bundle / filename).read_bytes()
        assert hashlib.sha256(data).hexdigest() == digest
        assert data == (REPO / "build/patches" / filename).read_bytes()


@pytest.mark.parametrize("failure", [None, "digest", "manifest", "context"])
def test_installed_patch_function_refuses_bad_inputs(tmp_path, failure):
    stage = _stage(tmp_path)
    helper = (stage / "usr/bin/igos-install-ffmpeg-nonfree").read_text()
    match = re.search(r'^ffmpeg_apply_patches\(\) \{\n.*?^\}', helper, re.M | re.S)
    assert match, "The installed helper must verify and apply the pinned series"
    bundle = tmp_path / "fixture-patches"
    bundle.mkdir()
    patch = bundle / "fixture.patch"
    patch.write_text("--- a/example.txt\n+++ b/example.txt\n@@ -1 +1 @@\n-before\n+after\n")
    digest = hashlib.sha256(patch.read_bytes()).hexdigest()
    (bundle / "SHA256SUMS").write_text(f"{digest}  fixture.patch\n")
    list_digest = hashlib.sha256((bundle / "SHA256SUMS").read_bytes()).hexdigest()
    if failure == "digest":
        patch.write_text(patch.read_text().replace("+after", "+altered"))
    if failure == "manifest":
        patch.write_text(patch.read_text().replace("+after", "+altered"))
        digest = hashlib.sha256(patch.read_bytes()).hexdigest()
        (bundle / "SHA256SUMS").write_text(f"{digest}  fixture.patch\n")
    source = tmp_path / "source"
    source.mkdir()
    target = source / "example.txt"
    original = "different\n" if failure == "context" else "before\n"
    target.write_text(original)
    script = "set -e\n" + match.group() + "\nffmpeg_apply_patches\n"
    result = subprocess.run(
        ["/bin/bash", "-c", script], cwd=source,
        env=dict(os.environ, FFMPEG_PATCH_DIR=str(bundle), FFMPEG_PATCH_LIST_SHA256=list_digest),
        capture_output=True, text=True, timeout=10,
    )
    if failure:
        assert result.returncode != 0
        assert target.read_text() == original
        assert ("FFmpeg patch verification failed" in result.stderr or
                "Could not apply FFmpeg patch" in result.stderr)
    else:
        assert result.returncode == 0, result.stdout + result.stderr
        assert target.read_text() == "after\n"


def test_nonfree_declares_the_desktop_source_and_patch_order():
    desktop = yaml.safe_load((REPO / "packages/desktop/ffmpeg/package.yml").read_text())
    helper = yaml.safe_load((REPO / "packages/extra/ffmpeg-nonfree/package.yml").read_text())
    assert helper["patches"] == desktop["patches"]
    for field in ("url", "sha256"):
        expected = desktop["source"][0][field].replace("${version}", desktop["version"])
        actual = helper["source"][0][field].replace("${version}", helper["version"])
        assert actual == expected
    assert not (BUILD.parent / "ffmpeg-patches.sha256").exists()


def test_staging_refuses_a_changed_declared_patch(tmp_path):
    recipe = yaml.safe_load((REPO / "packages/desktop/ffmpeg/package.yml").read_text())
    patches = tmp_path / "patches"
    patches.mkdir()
    for row in recipe["patches"]:
        shutil.copyfile(REPO / "build/patches" / row["file"], patches / row["file"])
    changed = patches / recipe["patches"][0]["file"]
    changed.write_bytes(changed.read_bytes() + b"changed\n")
    stage = tmp_path / "stage"
    result = subprocess.run(
        ["/bin/bash", "-c", 'set -e; source "$1"; do_install', "bash", str(BUILD)],
        env=dict(os.environ, DESTDIR=str(stage), IGOS_PATCHES=str(patches)),
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode != 0
    assert "FFmpeg patch verification failed" in result.stderr
    assert not (stage / "usr/bin/igos-install-ffmpeg-nonfree").exists()
