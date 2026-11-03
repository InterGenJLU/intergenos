#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A recipe that declares payload_license ships the install helper the field routes to.

pkm reads payload_license from a package's .PKGINFO or the repository index and
sends `pkm install <name>` through the vendor-download flow (pkm/cli.py
_proprietary_install): a pause announcing a proprietary download under a vendor
license, then /usr/bin/igos-install-<name>. A package that declares the field but
ships no such helper is told it will download proprietary software and then fails
for the missing helper, and the third-party notices and the ISO SBOM describe it
as a download helper.

A recipe shows that its package ships the helper by listing
/usr/bin/igos-install-<name> in verify_paths, which the build checks against what
the package installs.
"""

import importlib
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
_parser = importlib.import_module("igos-build.parser")


def payload_license_without_helper(packages_dir):
    """[(recipe, payload_license)] for every recipe whose package ships no install helper."""
    packages_dir = Path(packages_dir)
    found = []
    for yml in sorted(packages_dir.glob("*/*/package.yml")):
        pkg = _parser.parse_template(yml)
        if not pkg.payload_license:
            continue
        verify_paths = yaml.safe_load(yml.read_text(encoding="utf-8")).get("verify_paths") or []
        if f"/usr/bin/igos-install-{pkg.name}" not in verify_paths:
            found.append((yml.relative_to(packages_dir).as_posix(), pkg.payload_license))
    return found


def test_every_payload_license_belongs_to_a_package_that_ships_its_helper():
    found = payload_license_without_helper(REPO / "packages")
    assert found == [], (
        "these recipes declare payload_license but ship no /usr/bin/igos-install-<name>, "
        "so pkm would route their install into the vendor-download flow: "
        + "; ".join(f"{recipe} ({value})" for recipe, value in found))


RECIPE = """\
name: {name}
version: "1.0"
release: 1
description: A fixture package.
license: GPL-3.0-or-later
tier: extra
build_style: custom
source: []
"""


def test_the_check_names_the_recipe_that_ships_no_helper(tmp_path):
    for name, extra in (
        ("ships-helper", "payload_license: LicenseRef-Demo\n"
                         "verify_paths:\n  - /usr/bin/igos-install-ships-helper\n"),
        ("ships-nothing", "payload_license: GPL-3.0-or-later\n"),
        ("no-field", ""),
    ):
        recipe_dir = tmp_path / "extra" / name
        recipe_dir.mkdir(parents=True)
        (recipe_dir / "package.yml").write_text(RECIPE.format(name=name) + extra)

    assert payload_license_without_helper(tmp_path) == [
        ("extra/ships-nothing/package.yml", "GPL-3.0-or-later")]
