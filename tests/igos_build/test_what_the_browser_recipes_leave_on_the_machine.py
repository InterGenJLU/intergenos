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


# Under "Preferences" a policy file may lock only settings whose names begin the
# way Firefox's own list allows (allowedPrefixes in
# browser/components/enterprisepolicies/Policies.sys.mjs). Firefox drops every
# other name and says so only in its error console. These three of the list are the
# ones our file uses.
ACCEPTED_BY_FIREFOX = ("browser.", "datareporting.policy.", "media.")


def refused_by_firefox(settings):
    return [s for s in settings if not s.startswith(ACCEPTED_BY_FIREFOX)]


def policies(stage, name):
    return json.loads((stage / "usr/lib" / name / "distribution/policies.json").read_text())["policies"]


def test_firefox_accepts_every_setting_its_policy_file_locks(installed):
    settings = policies(installed("firefox"), "firefox")["Preferences"]
    refused = refused_by_firefox(settings)
    assert not refused, f"the policy file names {len(refused)} settings that Firefox drops unread: {refused}"
    unlocked = [s for s, rule in settings.items() if rule.get("Status") != "locked"]
    assert settings and not unlocked, f"these settings are named without being locked: {unlocked}"


def test_the_check_on_names_refuses_what_firefox_refuses():
    """The control: names that Firefox was seen to refuse, and one it takes."""
    names = ["app.normandy.enabled", "app.shield.optoutstudies.enabled", "toolkit.telemetry.enabled",
             "browser.discovery.enabled"]
    assert refused_by_firefox(names) == names[:3]


def test_firefox_reports_nothing_and_takes_no_changes_between_updates(installed):
    keys = policies(installed("firefox"), "firefox")
    wanted = ("DisableTelemetry", "DisableFirefoxStudies", "DisableRemoteImprovements")
    missing = [k for k in wanted if keys.get(k) is not True]
    assert not missing, f"Firefox's policy file does not set {missing}"


def test_firefox_asks_no_plug_in_server_before_protected_video_is_turned_on(installed):
    """153 asks Google for the protected-video plug-in at its first start, before
    it looks whether protected video is on. On Linux it is off until the person
    turns it on, and the plug-in then comes by Mozilla's own list."""
    settings = policies(installed("firefox"), "firefox")["Preferences"]
    assert settings.get("media.gmp-widevinecdm.allow-chromium-update") == {"Value": False, "Status": "locked"}, (
        "Firefox asks update.googleapis.com at its first start, with nothing done")


def test_firefox_locks_its_studies_client_off(installed):
    program = installed("firefox") / "usr/lib/firefox"
    pointer = program / "defaults/pref/autoconfig.js"
    assert pointer.exists(), "nothing tells Firefox to read a lock file, so its studies client is not locked off"
    text = pointer.read_text()
    named = re.search(r'^pref\("general\.config\.filename", "([^"/]+)"\);$', text, re.M)
    assert named, f"{pointer.name} names no lock file: {text}"
    assert re.search(r'^pref\("general\.config\.obscure_value", 0\);$', text, re.M), (
        "without obscure_value 0 Firefox reads the lock file as shifted text")
    first, *rest = (program / named.group(1)).read_text().splitlines()
    assert first.startswith("//"), f"Firefox skips the first line of a lock file; this one says: {first}"
    assert 'lockPref("app.normandy.enabled", false);' in rest, f"the lock file locks something else: {rest}"


def test_thunderbird_reports_nothing(installed):
    """DisableTelemetry locks off the two settings that Thunderbird's built-in
    services add-on asks before it starts an outside error-reporting service."""
    stage = installed("thunderbird")
    assert (stage / "usr/lib/thunderbird/distribution/policies.json").exists(), (
        "Thunderbird has no policy file, so its services add-on reports to an outside service at every start")
    assert policies(stage, "thunderbird").get("DisableTelemetry") is True


def test_the_description_names_only_files_the_package_installs(installed):
    stage = installed("firefox")
    named = re.findall(r"/usr/lib/firefox/[\w./-]*\w", recipe("firefox")["description"])
    missing = [p for p in named if not (stage / p.lstrip("/")).is_file()]
    assert len(named) == 2 and not missing, f"the description names {named}; not installed: {missing}"


def windows_name(folder):
    """The name the build gives the program's windows. A mozconfig is a shell
    file; without this setting the build adds "-default" to the program's name."""
    result = subprocess.run(
        ["bash", "-c", 'ac_add_options() { :; }; . ./mozconfig; printf %s "${MOZ_APP_REMOTINGNAME-}"'],
        cwd=folder, capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
    assert result.returncode == 0, result.stderr
    return result.stdout or f"{folder.name}-default"


@pytest.mark.parametrize("name", BROWSERS)
def test_the_windows_carry_the_name_of_the_menu_entry(name, source, installed, tmp_path):
    """The desktop gives a window the icon of the menu entry whose file name, or
    whose StartupWMClass, is the window's own name. With no such entry the dock
    shows a blank stand-in icon beside the program's own."""
    (tmp_path / "configured").mkdir()
    folder = source(name).rename(tmp_path / "configured" / name)
    assert run(name, "configure", folder, folder).returncode == 0
    window = windows_name(folder)
    entries = installed(name) / "usr/share/applications"
    found = {p.stem for p in entries.glob("*.desktop")}
    for entry in entries.glob("*.desktop"):
        found |= set(re.findall(r"^StartupWMClass=(.+)$", entry.read_text(), re.M))
    assert window in found, f"{name}'s windows call themselves {window}; the menu entries answer to {sorted(found)}"
