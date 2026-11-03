#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""GIMP is built without its check for newer versions.

GIMP can ask gimp.org whether a newer version exists, at start and from its
About dialog. Whether that code is compiled in is GIMP's build option
`check-update` (yes, no, platform-default). The recipe passed nothing, so the
platform default decided: on Linux GIMP 3.2.4 resolves it to no
(meson.build:1407-1421), and the installed binary carries none of the gated
dialog strings. That was a choice made by GIMP's default, not by this project.

The recipe now states the choice itself with `-D check-update=no`: pkm is how
this system updates GIMP, and a later change of GIMP's platform default cannot
turn the lookup on. meson prints the resolved value in every build log
("Check updates at startup: false", meson.build:2239), which is where a build
shows it.

This test reads the meson invocation the recipe runs - its code, not its
comments - and holds it to that option.
"""
import pathlib
import re
import shlex

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
BUILD_SH = REPO_ROOT / "packages/extra/gimp/build.sh"


def meson_setup_words():
    """The words of the `meson setup` command in configure(), with comment
    lines dropped and backslash continuations joined, as a shell reads it."""
    text = BUILD_SH.read_text(encoding="utf-8")
    body = re.search(r"^configure\(\) \{\n(.*?)^\}", text, re.S | re.M)
    assert body, "packages/extra/gimp/build.sh has no configure() function"
    code = "\n".join(
        line for line in body.group(1).splitlines()
        if not line.strip().startswith("#")
    )
    code = code.replace("\\\n", " ")
    commands = [line for line in code.splitlines() if line.split()[:2] == ["meson", "setup"]]
    assert len(commands) == 1, (
        f"configure() runs {len(commands)} meson setup commands; this test "
        "reads exactly one"
    )
    return shlex.split(commands[0])


def build_options(words):
    """The -D options of a meson command, as a name -> value mapping."""
    options = {}
    for i, word in enumerate(words):
        if word == "-D" and i + 1 < len(words):
            name, _, value = words[i + 1].partition("=")
            options[name] = value
        elif word.startswith("-D") and len(word) > 2:
            name, _, value = word[2:].partition("=")
            options[name] = value
    return options


def test_the_recipe_builds_gimp_without_its_version_check():
    options = build_options(meson_setup_words())
    assert options.get("check-update") == "no", (
        "the GIMP recipe does not pass -D check-update=no to meson, so whether "
        "GIMP asks gimp.org for a newer version is left to GIMP's platform "
        f"default (the -D options it passes: {options})"
    )
