# SPDX-License-Identifier: GPL-3.0-or-later
"""Every security fix the changelog names reaches a person who updates with `pkm upgrade --security-only`.

That option offers only the packages the repository index marks, and the index marks a package only when
docs/governance/security-advisories.yml lists it at the very version that is published. The file is kept by hand, so a fix that is
missing there is missing from the update, and nothing says so. Here the newest section of CHANGELOG.md is compared with that file.
"""
import re
from collections import namedtuple
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
FILE = "docs/governance/security-advisories.yml"
NUMBER = re.compile(r"CVE-\d{4}-\d{4,}|GHSA(?:-[0-9a-z]{4}){3}")
# A build step's own copy of a package. It is never published; the package it is a copy of is.
BUILD_COPY = re.compile(r"-(?:pass\d|tmp|bootstrap)$")
# Package names that stand in a security line for something else: ordinary words, a build tool.
OTHER_WORDS = {"at", "cbindgen", "file", "patch", "time", "which"}
# Built from the same source as a repaired package, but without the code the repair is in.
WITHOUT_THE_CODE = {"linux-headers": "the kernel's headers; no kernel code runs from them"}
Recipe = namedtuple("Recipe", "version numbers sources built_with")


def plain(word):
    return re.sub(r"[^a-z0-9+]", "", word.lower())


def published_recipes(root=ROOT):
    found = {}
    for path in sorted(root.glob("packages/*/*/package.yml")):
        text = path.read_text()
        recipe = yaml.load(text, getattr(yaml, "CSafeLoader", yaml.SafeLoader))
        dependencies = recipe.get("dependencies")
        found[recipe.get("ships_as") or recipe["name"]] = Recipe(
            str(recipe["version"]), set(NUMBER.findall(text)),
            {s.get("sha256") for s in (recipe.get("source") or [])[:1] if isinstance(s, dict)} - {None},
            set((dependencies.get("build") or []) if isinstance(dependencies, dict) else []))
    return {name: r for name, r in found.items() if not (BUILD_COPY.search(name) and BUILD_COPY.sub("", name) in found)}


def gaps(changelog, advisories, recipes):
    """What the newest changelog section names and the advisory file does not list, one sentence each."""
    newest = re.split(r"^## ", changelog, flags=re.M)[1]
    parts = re.split(r"^### ", newest, flags=re.M)
    security = "".join(s for s in parts if s.startswith("Security"))
    still_open = set(NUMBER.findall("".join(s for s in parts if s.startswith("Known limits"))))
    repaired = set(NUMBER.findall("".join(s for s in parts if not s.startswith("Known limits"))))
    lists = {key: set((entry or {}).get("cves") or []) for key, entry in advisories.items()}
    key = {name: f"{name}-{r.version}" for name, r in recipes.items()}
    listed = {name for name in recipes if lists.get(key[name])}
    out = []
    named = repaired
    for number in sorted(still_open & (repaired | {n for name in listed for n in lists[key[name]]})):
        out.append(f"{number} is named as still open, and as repaired too")
    for number in sorted(named - {n for name in listed for n in lists[key[name]]}):
        out.append(f"{number} is in the changelog, and no package at the version built here lists it")
    for name, recipe in recipes.items():
        for number in sorted(recipe.numbers & named - lists.get(key[name], set())):
            out.append(f"{key[name]} does not list {number}, which its recipe names")
    for line in re.findall(r"^- (.*(?:\n(?![-#\n]).*)*)", security, re.M):
        if NUMBER.search(line):
            continue
        words = {plain(w) for w in re.findall(r"[A-Za-z0-9][\w.+-]*[A-Za-z0-9+]", line)}
        spoken_of = {name for name in recipes if plain(name) in words} - OTHER_WORDS
        if not spoken_of:
            out.append(f"a security line names neither a number nor a package: {line[:80]}")
        out += [f"{key[name]} is not listed; a security line speaks of it: {line[:80]}" for name in sorted(spoken_of - listed)]
    for name in sorted(set(recipes) - listed - set(WITHOUT_THE_CODE)):
        kin = sorted(other for other in listed if recipes[other].sources & recipes[name].sources)
        if kin:
            out.append(f"{key[name]} is not listed; it is built from the source of {kin[0]}, which is")
        elif "go" in listed and "go" in recipes[name].built_with:
            out.append(f"{key[name]} is not listed; go is, and a program built with Go carries Go's code inside it")
    for entry in lists:
        if not any(entry.startswith(name + "-") for name in recipes):
            out.append(f"{entry} is listed, and there is no such package")
    return out


def test_every_security_fix_in_the_newest_section_is_listed():
    found = gaps((ROOT / "CHANGELOG.md").read_text(), yaml.safe_load((ROOT / FILE).read_text()) or {}, published_recipes())
    assert not found, f"{len(found)} missing from {FILE}:\n" + "\n".join(found)


LOG = "# Changelog\n\n## [Unreleased]\n\n### Security\n\n{}\n\n### Fixed\n\n- Something else.\n\n## [R0]\n\n### Security\n\n- Old CVE-2001-0001.\n"
SHELF = {
    "alpha": Recipe("1.2", set(), {"a"}, set()),
    "lib32-alpha": Recipe("1.2", set(), {"a"}, set()),
    "beta-tool": Recipe("7.1-36", {"CVE-2026-1111"}, {"b"}, set()),
    "go": Recipe("1.9", set(), {"g"}, set()),
    "gamma": Recipe("3", set(), {"c"}, {"go"}),
    "file": Recipe("5", set(), {"f"}, set()),
}


@pytest.mark.parametrize("line, entries, said", [
    ("- Update Beta-Tool for CVE-2026-1111.", {}, "CVE-2026-1111 is in the changelog"),
    ("- Update Beta-Tool for CVE-2026-1111.", {"beta-tool-7.1-35": ["CVE-2026-1111"]}, "CVE-2026-1111 is in the changelog"),
    ("- Update Beta-Tool for CVE-2026-1111.", {"gamma-3": ["CVE-2026-1111"]}, "beta-tool-7.1-36 does not list CVE-2026-1111"),
    ("- Update Alpha with upstream's security fixes.", {}, "alpha-1.2 is not listed; a security line speaks of it"),
    ("- Update Alpha for CVE-2026-2222.", {"alpha-1.2": ["CVE-2026-2222"]}, "lib32-alpha-1.2 is not listed; it is built from the source of alpha"),
    ("- Update Go for CVE-2026-3333.", {"go-1.9": ["CVE-2026-3333"]}, "gamma-3 is not listed; go is"),
    ("- Repair a file.", {}, "a security line names neither a number nor a package"),
    ("- Update Alpha for CVE-2026-2222.", {"alpah-1.2": ["CVE-2026-2222"]}, "alpah-1.2 is listed, and there is no such package"),
    ("- Update Alpha with upstream's security fixes.", {"alpha-1.2": []}, "alpha-1.2 is not listed; a security line speaks of it"),
])
def test_the_comparison_sees_each_kind_of_gap(line, entries, said):
    found = gaps(LOG.format(line), {key: {"cves": cves} for key, cves in entries.items()}, SHELF)
    assert any(said in sentence for sentence in found), found


@pytest.mark.parametrize("entries, said", [
    ({}, []), ({"alpha-1.2": ["CVE-2026-7777"], "lib32-alpha-1.2": ["CVE-2026-7777"]}, ["CVE-2026-7777 is named as still open, and as repaired too"])])
def test_a_hole_that_is_still_open_is_no_repair(entries, said):
    log = LOG.format("- Update Beta-Tool for CVE-2026-1111.").replace("### Fixed", "### Known limits\n\n- CVE-2026-7777 has no repair yet.\n\n### Fixed")
    listed = {"beta-tool-7.1-36": {"cves": ["CVE-2026-1111"]}, **{key: {"cves": cves} for key, cves in entries.items()}}
    assert gaps(log, listed, SHELF) == said


def test_the_comparison_is_content_with_a_whole_list():
    entries = {"alpha-1.2": ["CVE-2026-2222"], "lib32-alpha-1.2": ["CVE-2026-2222"], "beta-tool-7.1-36": ["CVE-2026-1111"],
               "beta-tool-7.0-1": ["CVE-2025-9999"], "alpha-2.0": ["CVE-2026-4444"]}
    log = LOG.format("- Update Alpha for CVE-2026-2222.\n- Update Beta-Tool for CVE-2026-1111, and a file.")
    assert gaps(log, {key: {"cves": cves} for key, cves in entries.items()}, SHELF) == []
