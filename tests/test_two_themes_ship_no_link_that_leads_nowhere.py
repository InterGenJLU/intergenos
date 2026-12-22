# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The Nordic and WhiteSur packages hold no link that leads nowhere.

WHAT A PERSON MET. `pkm verify --all` on a fresh install reported both
packages as having problems: 84 links that lead nowhere. Seventy-two are the
moon's phases in WhiteSur's 22-pixel status folders, which look for
weather-clear-night.svg where upstream ships the drawing under another name.
Twelve sit in Nordic's kde folder, which shipped only because the recipe asked
for a folder the source does not have, hid the error and copied the whole
source instead.

Each recipe's own functions run here on a small stand-in for its source. The
packages built from the real sources are the proof beyond this file.
"""

import os
import subprocess
from pathlib import Path

import pytest

RECIPES = Path(__file__).resolve().parents[1] / "packages/desktop"
NORDIC_THEME = {"gtk-2.0", "gtk-3.0", "gtk-4.0", "gnome-shell", "cinnamon",
                "metacity-1", "xfwm4", "assets", "index.theme"}


def write(path, text="x\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def link(path, target):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.symlink_to(target)


def build(recipe, source, dest):
    """Each step in a shell of its own, as the builder runs it, up to the
    first that fails; the last one run."""
    for step in ("configure", "build", "do_install"):
        done = subprocess.run(
            ["/bin/bash", "-c", f'source "{RECIPES / recipe / "build.sh"}" && {step}'],
            cwd=source, env={"PATH": os.environ["PATH"], "DESTDIR": str(dest)},
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60, check=False)
        if done.returncode:
            break
    return done


def dead_links(folder):
    return sorted(p.name for p in folder.rglob("*") if p.is_symlink() and not p.exists())


@pytest.fixture
def nordic(tmp_path):
    source = tmp_path / "nordic"
    for name in NORDIC_THEME - {"index.theme"}:
        write(source / name / "part")
    link(source / "gtk-2.0/assets", "../assets")
    for name in ("index.theme", "LICENSE", "Gulpfile.js", "package.json", ".gitignore",
                 "Art/preview.jpg", "src/drawing.svg", "extras/wallpapers/nordic-wall.jpg"):
        write(source / name)
    link(source / "kde/folders/Places/16/mail-sent.svg", "../actions/mail-send.svg")
    return source


@pytest.fixture
def whitesur(tmp_path):
    source = tmp_path / "whitesur"
    write(source / "src/status/22/weather-clear-night-symbolic.svg", "the moon\n")
    for phase in ("000", "010", "350"):
        link(source / f"links/status/22/weather-clear-night-{phase}.svg", "weather-clear-night.svg")
    write(source / "install.sh", (
        'for theme in WhiteSur WhiteSur-light; do\n'
        '  mkdir -p "$2/$theme" && cp -r src/status links/status "$2/$theme" || exit 1\n'
        '  gtk-update-icon-cache "$2/$theme" || exit 1\ndone\n'))
    return source


def test_nordic_ships_the_theme_and_nothing_else_of_its_source(nordic, tmp_path):
    done = build("nordic-theme", nordic, tmp_path / "dest")
    assert done.returncode == 0, done.stderr
    shipped = tmp_path / "dest/usr/share/themes/Nordic"
    assert {p.name for p in shipped.iterdir()} == NORDIC_THEME | {"extras"}
    # A person can have set it as their background, by this path.
    assert (shipped / "extras/wallpapers/nordic-wall.jpg").is_file()
    assert (shipped / "gtk-2.0/assets/part").is_file()
    assert dead_links(tmp_path / "dest") == []


@pytest.mark.parametrize("gone", ["xfwm4", "gtk-4.0", "index.theme"])
def test_a_part_of_nordic_that_the_source_lost_stops_the_build(nordic, tmp_path, gone):
    (nordic / gone).rename(nordic / "renamed")
    done = build("nordic-theme", nordic, tmp_path / "dest")
    assert done.returncode != 0
    assert gone in done.stderr


def test_every_phase_of_the_moon_reaches_the_drawing(whitesur, tmp_path):
    done = build("whitesur-icon-theme", whitesur, tmp_path / "dest")
    assert done.returncode == 0, done.stderr
    assert dead_links(tmp_path / "dest") == []
    for theme in ("WhiteSur", "WhiteSur-light"):
        for phase in ("000", "010", "350"):
            icon = tmp_path / f"dest/usr/share/icons/{theme}/status/22/weather-clear-night-{phase}.svg"
            assert icon.read_text(encoding="utf-8") == "the moon\n"


@pytest.mark.parametrize("folder", ["src", "links"])
def test_a_source_that_brings_the_name_itself_stops_the_build(whitesur, tmp_path, folder):
    write(whitesur / folder / "status/22/weather-clear-night.svg", "upstream's own\n")
    done = build("whitesur-icon-theme", whitesur, tmp_path / "dest")
    assert done.returncode != 0
    assert "weather-clear-night.svg" in done.stderr
    assert not (tmp_path / "dest").exists()


@pytest.mark.parametrize("recipe, where", [
    ("nordic-theme", "gnome-shell/gone.svg"),
    ("whitesur-icon-theme", "links/status/22/gone.svg")])
def test_another_link_that_leads_nowhere_stops_the_build_and_is_named(request, tmp_path, recipe, where):
    source = request.getfixturevalue(recipe.split("-", maxsplit=1)[0])
    link(source / where, "nothing-here.svg")
    done = build(recipe, source, tmp_path / "dest")
    assert done.returncode != 0
    assert "links that lead nowhere" in done.stderr and "gone.svg" in done.stderr
