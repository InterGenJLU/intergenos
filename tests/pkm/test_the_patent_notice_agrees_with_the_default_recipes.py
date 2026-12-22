#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The patent notice says one thing about the FDK-AAC library and the default image.

The recipes put the library on the default image: PipeWire and gst-plugins-bad
need it to build and to run, and the default ffmpeg does not take it. Section
4.1 of docs/legal/PATENTS.md says so. Section 2 named the library as the
example of what the default installation leaves out, so a redistributor who
read both sections found two answers. Here each sentence of the project's pages
that names the library beside the default image is read against the recipes, and
sections 2 and 4.1 are read against each other.
"""

import importlib
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
_parser = importlib.import_module("igos-build.parser")

NOTICE = REPO / "docs" / "legal" / "PATENTS.md"
PAGES = (NOTICE, REPO / "README.md", REPO / "docs" / "governance" / "license-policy.md",
         REPO / "docs" / "legal" / "payload-licenses.md")
# The library by its name; a configure flag that holds the name is not the library.
LIBRARY = re.compile(r"(?<![-\w])(?:lib)?fdk[- ]aac\b", re.IGNORECASE)
DEFAULT_IMAGE = re.compile(
    r"\bdefault (?:image|iso|install(?:ation)?|medium)\b", re.IGNORECASE)
LEFT_OUT = re.compile(
    r"\b(?:(?:do|does|is|are) not (?:ship|include|contain|carry|hold|shipped|included|on|in|part of)"
    r"|(?:don't|doesn't|isn't) (?:ship|include|contain|carry|hold|shipped|included|on|in|part of)"
    r"|never ships?|without|exclud\w+|omit\w*|leaves? out|left out|absent|missing)\b",
    re.IGNORECASE)
# How the pages write the two packages of the image that link the library.
WRITTEN = {"pipewire": "PipeWire", "gst-plugins-bad": "gst-plugins-bad"}


def recipe(name):
    found = sorted((REPO / "packages").glob(f"*/{name}/package.yml"))
    assert len(found) == 1, f"{len(found)} recipes are named {name}"
    return _parser.parse_template(found[0])


def sentences(text):
    """Each sentence of a page's paragraphs, list items and table rows, without emphasis marks."""
    parts = re.split(r"\n\s*\n|\n(?=\s*(?:[-*]|\d+\.)\s)|\n(?=\|)", text)
    lines = [" ".join(part.replace("**", "").split()) for part in parts]
    return [one for line in lines for one in re.split(r"(?<=[.!?]) (?=[A-Z`])", line) if one]


def sentences_that_leave_the_library_out(text):
    return [one for one in sentences(text) if LIBRARY.search(one) and DEFAULT_IMAGE.search(one)
            and LEFT_OUT.search(one)]


def section(text, heading):
    """The text under one heading of the notice, up to the next heading of its level or above."""
    level = heading.split(" ", 1)[0]
    assert text.count(f"\n{heading}") == 1, f"the notice holds no heading {heading!r}, or more than one"
    under = text.split(f"\n{heading}", 1)[1]
    return re.split(rf"\n#{{1,{len(level)}}} ", under, maxsplit=1)[0]


def test_the_recipes_put_the_library_on_the_default_image():
    assert recipe("fdk-aac").iso_include is True
    for name in WRITTEN:
        taker = recipe(name)
        assert taker.iso_include is True
        for kind in ("build", "runtime"):
            assert "fdk-aac" in getattr(taker.dependencies, kind), f"{name} names no fdk-aac at {kind}"
    ffmpeg = recipe("ffmpeg")
    assert ffmpeg.iso_include is True
    assert not any("fdk-aac" in names for names in vars(ffmpeg.dependencies).values() if names)


def test_no_page_says_the_default_image_leaves_the_library_out():
    found = {str(page.relative_to(REPO)): said for page in PAGES
             if (said := sentences_that_leave_the_library_out(page.read_text(encoding="utf-8")))}
    assert found == {}, f"the default image ships the library, and these sentences say it does not: {found}"


def test_sections_2_and_4_1_say_the_same_of_the_library():
    text = NOTICE.read_text(encoding="utf-8")
    for heading in ("## 2. The project's stance", "### 4.1 AAC encoding"):
        said = [one for one in sentences(section(text, heading))
                if LIBRARY.search(one) and DEFAULT_IMAGE.search(one) and "ships" in one]
        assert said, f"{heading!r} does not say that the default image ships the library"
        under = " ".join(sentences(section(text, heading)))
        for written in WRITTEN.values():
            assert written in under, f"{heading!r} does not name {written}, which links the library"
        assert re.search(r"default ffmpeg (?:build|binary) does not link it", under, re.IGNORECASE), (
            f"{heading!r} does not say that the default ffmpeg does not link the library")
    assert "§ 4.1" in " ".join(one for one in sentences(section(text, "## 2. The project's stance")))


def test_the_check_reads_each_way_to_leave_the_library_out_and_no_true_sentence():
    leaves_out = (
        "We **do not** ship components in the default install that are known to require patent "
        "licensing for ordinary distribution (FDK-AAC is the canonical example, see § 4.1).",
        "The default image does not include the FDK-AAC library.",
        "FDK-AAC is not shipped on the default ISO.",
        "FDK-AAC is not part of the default installation.",
        "The default ISO omits FDK-AAC.",
        "The default install excludes libfdk-aac.",
        "`libfdk-aac` is left out of the default image.",
        "The default image never ships FDK-AAC.",
        "The default medium comes without the FDK AAC codec library.",
        "FDK-AAC isn't on the default image.",
        "- Codecs:\n  the default ISO doesn't contain\n  FDK-AAC.",
    )
    for text in leaves_out:
        assert sentences_that_leave_the_library_out(text), text
    true = (
        "The default image ships the FDK-AAC library for PipeWire and gst-plugins-bad. "
        "The default FFmpeg build does not link it.",
        "ffmpeg is configured **without** `--enable-libfdk-aac` in the default ISO.",
        "Fedora and Debian explicitly omit FDK-AAC from their main repositories.",
        "The default ISO ships the FDK-AAC library, and an FFmpeg built with H.264 but not with FDK-AAC.",
        "HandBrake is not on the default installation medium. Its build disables `fdk-aac`.",
    )
    for text in true:
        assert not sentences_that_leave_the_library_out(text), text
