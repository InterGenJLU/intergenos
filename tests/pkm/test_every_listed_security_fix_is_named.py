# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""`pkm upgrade --security-only` names every fix the advisory list carries.

WHAT A PERSON MET. The index generator split each advisory key at its last
hyphen to find the package and the version. A version that holds a hyphen
itself, as ImageMagick 7.1.2-36 does, was split in the wrong place: the
generator looked for a package named imagemagick-7.1.2, found none and went on
without a word. The published index did not mark the fix, and
`pkm upgrade --security-only` answered that no security update was waiting.

Typed as it is written here, without --all, the command was refused, and the
refusal advised taking every update.
"""

import gzip
import io
import json
import os
import re
import sys
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from pkm import cli
from pkm.database import PackageDB
from pkm.repo import generate_index

ROOT = Path(__file__).resolve().parents[2]


def archive(folder, name, version, release=1):
    body = f"pkgname = {name}\npkgver = {version}\npkgrel = {release}\n".encode()
    with tarfile.open(folder / f"{name}-{version}-{release}.igos.tar.gz", "w:gz") as tar:
        info = tarfile.TarInfo(".PKGINFO")
        info.size = len(body)
        tar.addfile(info, io.BytesIO(body))


def packages_of(index):
    with gzip.open(index, "rt") as handle:
        return json.load(handle)["packages"]


def recipes_with_a_hyphen_in_their_version():
    found = {}
    for recipe in ROOT.glob("packages/*/*/package.yml"):
        head = recipe.read_text(encoding="utf-8")
        name = re.search(r"^name:\s*[\"']?([^\"'\s#]+)", head, re.M)
        version = re.search(r"^version:\s*[\"']?([^\"'\s#]+)", head, re.M)
        if name and version and "-" in version.group(1):
            found[name.group(1)] = version.group(1)
    return found


def test_a_fix_whose_version_holds_a_hyphen_is_marked(tmp_path):
    archive(tmp_path, "imagemagick", "7.1.2-36", 2)
    archive(tmp_path, "curl", "8.23.0")
    archive(tmp_path, "zlib", "1.3.2")
    packages = packages_of(generate_index(tmp_path, security_advisories={
        "imagemagick-7.1.2-36": {"cves": ["CVE-2026-123273"]},
        "curl-8.23.0": {"cves": ["CVE-2026-92392"]}}))
    assert packages["imagemagick"]["security"] is True
    assert packages["imagemagick"]["cves"] == ["CVE-2026-123273"]
    assert packages["curl"]["cves"] == ["CVE-2026-92392"]
    assert "security" not in packages["zlib"]


def test_every_recipe_whose_version_holds_a_hyphen_can_be_listed(tmp_path):
    recipes = recipes_with_a_hyphen_in_their_version()
    assert "imagemagick" in recipes, "the tree's own case is gone: choose another"
    for name, version in recipes.items():
        archive(tmp_path, name, version)
    packages = packages_of(generate_index(tmp_path, security_advisories={
        f"{name}-{version}": {"cves": ["CVE-2026-1"]}
        for name, version in recipes.items()}))
    assert {n for n, p in packages.items() if p.get("security")} == set(recipes)


def test_a_key_that_two_packages_spell_marks_both(tmp_path):
    archive(tmp_path, "demo", "1-2")
    archive(tmp_path, "demo-1", "2", 3)
    packages = packages_of(generate_index(
        tmp_path, security_advisories={"demo-1-2": {"cves": ["CVE-2026-1"]}}))
    assert all(p["security"] for p in packages.values()) and len(packages) == 2


@pytest.mark.parametrize("key", ["imagemagik-7.1.2-36", "imagemagick-7.1.2-13",
                                 "imagemagick", "imagemagick-7.1.2-36-2"])
def test_an_entry_that_matches_no_package_is_named(tmp_path, capsys, key):
    archive(tmp_path, "imagemagick", "7.1.2-36", 2)
    packages = packages_of(generate_index(
        tmp_path, security_advisories={key: {"cves": ["CVE-2026-1", "CVE-2026-2"]}}))
    assert "security" not in packages["imagemagick"]
    said, = capsys.readouterr().err.splitlines()
    assert f"advisory {key} (2 CVE(s)) matches no package" in said


def test_nothing_is_said_when_every_entry_matches(tmp_path, capsys):
    archive(tmp_path, "imagemagick", "7.1.2-36", 2)
    generate_index(tmp_path, security_advisories={
        "imagemagick-7.1.2-36": {"cves": ["CVE-2026-1"]}, "zlib-1.0": {"cves": []}})
    assert capsys.readouterr().err == ""


def test_the_security_only_queue_holds_each_waiting_fix(tmp_path):
    installed = {"imagemagick": "7.1.2-13", "ncurses": "6.5-20250809",
                 "curl": "8.22.0", "zlib": "1.3.1"}
    offered = {"imagemagick": "7.1.2-36", "ncurses": "6.6-20261010",
               "curl": "8.23.0", "zlib": "1.3.2"}
    for name, version in offered.items():
        archive(tmp_path, name, version)
    packages = packages_of(generate_index(tmp_path, security_advisories={
        f"{name}-{offered[name]}": {"cves": ["CVE-2026-1"]}
        for name in ("imagemagick", "ncurses", "curl")}))
    queue, held = cli._repository_upgrade_candidates(
        SimpleNamespace(
            list_held=lambda: [],
            list_installed=lambda: [
                {"name": n, "version": v, "release": 1} for n, v in installed.items()]),
        SimpleNamespace(get_package=packages.get),
        SimpleNamespace(packages=[], upgrade_security_only=True))
    assert sorted(old["name"] for old, _new in queue) == ["curl", "imagemagick", "ncurses"]
    assert held == []


@pytest.fixture
def typed(tmp_path, monkeypatch, capsys):
    """Type `pkm upgrade ...` where every installed package has a newer build
    and FIXES names the ones that are security fixes; the exit and the words."""
    names = ("curl", "imagemagick", "pkm", "zlib")
    database = tmp_path / "pkm.db"
    db = PackageDB(str(database))
    for name in names:
        db.add_installed(name, "1.0", release=1, tier="core")
    db.close()

    def run(*words, fixes=("curl", "imagemagick")):
        offered = {name: {"name": name, "version": "2.0", "release": 1,
                          "security": name in fixes} for name in names}
        monkeypatch.setattr(sys, "argv", ["pkm", "--db", str(database), "upgrade", *words])
        monkeypatch.setattr(os, "geteuid", lambda: 1000)
        monkeypatch.delenv(cli._SELF_UPGRADE_CONTINUATION_ENV, raising=False)
        monkeypatch.setattr(cli, "RepoManager", lambda *a, **k: SimpleNamespace(
            has_synced_index=lambda: True, get_package=offered.get))
        code = 0
        try:
            cli.main()
        except SystemExit as stopped:
            code = stopped.code or 0
        said = capsys.readouterr()
        return code, " ".join((said.out + said.err).split())
    return run


def test_security_fixes_only_is_a_request_of_its_own(typed):
    code, said = typed("--security-only", "--dry-run")
    assert code == 0, said
    plan = said[said.index("Upgrade plan"):]
    assert "curl" in plan and "imagemagick" in plan
    assert "zlib" not in plan and "pkm 1.0" not in plan


def test_a_bare_upgrade_is_still_refused_and_names_every_way_to_ask(typed):
    code, said = typed("--dry-run")
    assert code == 1
    assert "refuses to mass-modify the system" in said
    assert "--all" in said and "--security-only" in said


def test_pkm_goes_first_when_it_is_one_of_the_fixes(typed):
    code, said = typed("--security-only", "--dry-run", fixes=("curl", "pkm"))
    assert code == 0, said
    assert "pkm is in this queue: it upgrades FIRST" in said


def test_a_name_still_narrows_the_fixes(typed):
    code, said = typed("curl", "--security-only", "--dry-run")
    assert code == 0, said
    assert "imagemagick" not in said[said.index("Upgrade plan"):]


def test_a_local_archive_is_still_refused_beside_it(typed, tmp_path):
    code, said = typed("--archive", str(tmp_path / "x.igos.tar.gz"), "--security-only",
                       "--dry-run")
    assert code == 1 and "Upgrade plan" not in said
