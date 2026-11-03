#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""gh ships with its usage telemetry off.

WHAT WENT WRONG, measured on an installed system running gh 2.95.0 r1. With an
empty configuration, `gh config get telemetry` printed `enabled`, and with
GH_TELEMETRY=log a single `gh config get` printed the event gh would otherwise
have sent to GitHub: the command, its flags, a device identifier kept in the
state directory, the OS, the architecture, the version and the detected agent.
Upstream turns telemetry on unless the person opts out.

The default comes from one definition, the telemetry entry of gh's
configuration options table (internal/config/config.go, DefaultValue). The
recipe declares a patch that sets it to "disabled"; the person's own
`gh config set telemetry enabled` still turns it on.

These tests hold the declaration to what it claims and the patch body to the
change it is named for, and they fire the recipe's check() phase - the build's
proof on the binary it has just built - against stand-in binaries, so that a
check() that stopped refusing would fail here rather than pass a build with
telemetry on.

What these tests do NOT prove, and nothing in this suite can: that the gh the
build produces behaves this way. The build's own check() phase proves that on
the real binary at every build.
"""
import hashlib
import os
import pathlib
import subprocess
import sys
import textwrap

import pytest
import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
PARSER = REPO_ROOT / "scripts/parse-package-yml-patches.py"
PATCH_DIR = REPO_ROOT / "build/patches"
RECIPE = REPO_ROOT / "packages/extra/gh"
PATCH = "gh-2.95.0-telemetry_default_disabled-1.patch"


def declared(recipe_dir):
    """The patch set as the SHARED parser reads it, so this test cannot agree
    with a declaration the build would read differently."""
    result = subprocess.run(
        [sys.executable, str(PARSER), str(recipe_dir / "package.yml")],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, (
        f"the shared patch parser failed on {recipe_dir.name}: {result.stderr}"
    )
    out = {}
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        name, _, sha = line.partition("|")
        out[name.strip()] = sha.strip()
    return out


def hunks_for(body, path):
    """The added and removed lines of every hunk the patch makes to `path`,
    with the hunk's context lines, as one list of (marker, text) per hunk."""
    hunks, current, in_file = [], None, False
    for line in body.splitlines():
        if line.startswith("--- "):
            in_file = False
            continue
        if line.startswith("+++ "):
            in_file = line[4:].strip() == f"b/{path}"
            continue
        if not in_file:
            continue
        if line.startswith("@@"):
            current = []
            hunks.append(current)
        elif current is not None and line[:1] in (" ", "+", "-"):
            current.append((line[0], line[1:]))
    return hunks


def test_recipe_declares_the_patch_and_the_hash_matches():
    """A declaration whose hash does not match the file refuses at build time;
    catch it here instead. The expected hash is computed from the file rather
    than written down, so this test states a relationship, not a constant."""
    entries = declared(RECIPE)
    assert PATCH in entries, (
        f"gh does not declare {PATCH}. Nothing else applies it: the declaration "
        "in package.yml is what the builder reads, and without it gh ships with "
        "telemetry on."
    )
    path = PATCH_DIR / PATCH
    assert path.is_file(), (
        f"gh declares {PATCH}, which is not in build/patches/. The declared-patch "
        "mechanism reads from there, so the build would refuse."
    )
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    assert actual == entries[PATCH], (
        f"gh declares {PATCH} with a sha256 that does not match the file on disk; "
        "the build refuses on this mismatch."
    )


def test_the_patch_rides_in_the_corresponding_source():
    """build-source-archives.py does not bundle build/patches on its own, so a
    canonical-directory patch must be declared in sources_extra or the published
    source would rebuild a gh with telemetry on."""
    meta = yaml.safe_load((RECIPE / "package.yml").read_text(encoding="utf-8"))
    extras = meta.get("sources_extra") or []
    assert f"build/patches/{PATCH}" in extras, (
        f"gh applies {PATCH} but does not list it in sources_extra, so the "
        "published corresponding source would not carry it."
    )


def test_the_patch_sets_the_telemetry_default_to_disabled():
    """Names are not evidence. The hunk must change the DefaultValue of the
    telemetry entry - and only that entry - from enabled to disabled."""
    body = (PATCH_DIR / PATCH).read_text(encoding="utf-8")
    hunks = hunks_for(body, "internal/config/config.go")
    assert len(hunks) == 1, (
        f"the patch makes {len(hunks)} hunks to internal/config/config.go; the "
        "change it is named for is one"
    )
    hunk = hunks[0]
    context = [text for marker, text in hunk if marker == " "]
    removed = [text.strip() for marker, text in hunk if marker == "-"]
    added = [text.strip() for marker, text in hunk if marker == "+"]
    assert any(text.strip() == "Key:           telemetryKey," for text in context), (
        "the config.go hunk is not anchored on the telemetry entry of the "
        "options table, so it would change some other setting's default"
    )
    assert removed == ['DefaultValue:  "enabled",'], removed
    assert added == ['DefaultValue:  "disabled",'], added


def test_the_help_topic_says_what_this_build_does():
    """`gh help telemetry` said "gh collects telemetry"; with the default off
    that sentence would tell the person something this build does not do."""
    body = (PATCH_DIR / PATCH).read_text(encoding="utf-8")
    hunks = hunks_for(body, "pkg/cmd/root/help_topic.go")
    assert len(hunks) == 1, hunks
    removed = " ".join(text for marker, text in hunks[0] if marker == "-")
    added = " ".join(text for marker, text in hunks[0] if marker == "+")
    assert "gh collects telemetry to help us understand" in removed
    assert "ships with telemetry turned off" in added
    assert "gh config set telemetry enabled" in added, (
        "the help topic must still tell the person how to turn telemetry on"
    )


STAND_IN = textwrap.dedent("""\
    #!/bin/sh
    # A stand-in for the built gh: it answers the two commands check() runs.
    if [ "$1 $2 $3" = "config get telemetry" ]; then
        echo "{telemetry}"
        exit 0
    fi
    if [ "$1 $2 $3" = "config get git_protocol" ]; then
        if [ "{writes_device_id}" = "yes" ]; then
            mkdir -p "$XDG_STATE_HOME/gh" && printf 'id' > "$XDG_STATE_HOME/gh/device-id"
        fi
        echo https
        exit 0
    fi
    echo "unexpected arguments: $*" >&2
    exit 2
""")


def fire_check(tmp_path, telemetry, writes_device_id):
    """Run the recipe's own check() from its own build.sh, in a source root
    whose bin/gh is a stand-in that behaves as told."""
    root = tmp_path / "src"
    (root / "bin").mkdir(parents=True)
    gh = root / "bin" / "gh"
    gh.write_text(STAND_IN.format(telemetry=telemetry, writes_device_id=writes_device_id))
    gh.chmod(0o755)
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "TMPDIR": str(tmp_path)}
    return subprocess.run(
        ["bash", "-c", 'source "$1" && check', "check", str(RECIPE / "build.sh")],
        cwd=root, env=env, capture_output=True, text=True,
    )


@pytest.mark.parametrize(
    "telemetry,writes_device_id,passes",
    [
        ("disabled", "no", True),
        ("enabled", "no", False),
        ("log", "no", False),
        ("disabled", "yes", False),
    ],
    ids=["off-and-silent-passes", "on-refused", "log-refused", "device-id-refused"],
)
def test_check_refuses_a_gh_that_would_record_usage(tmp_path, telemetry, writes_device_id, passes):
    """check() is the build's proof on the real binary; it must refuse a binary
    that reads telemetry as anything but disabled, or that writes a device
    identifier, and pass only the one that does neither."""
    result = fire_check(tmp_path, telemetry, writes_device_id)
    if passes:
        assert result.returncode == 0, result.stdout + result.stderr
        assert "reads telemetry as disabled" in result.stdout
    else:
        assert result.returncode != 0, (
            f"check() passed a gh that reads telemetry as {telemetry!r} and "
            f"writes a device identifier: {writes_device_id}\n{result.stdout}{result.stderr}"
        )
        assert "ERROR:" in result.stdout
