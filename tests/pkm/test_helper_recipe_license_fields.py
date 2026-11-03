#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A download helper's recipe declares the two licenses its own files carry.

A helper package is the project's own script around a vendor's payload. Its
recipe's license is the helper's, the SPDX identifier of the file that writes the
acceptance record, and its payload_license is the payload's, the license that
file records when a person accepts it (igos_helper_write_acceptance). The
third-party notices, the package's license stub, its .PKGINFO and pkm's pause
before the download all read these two fields, so a recipe that labels the helper
with the payload's license, or leaves payload_license out, misstates both.

A helper package is one whose recipe lists /usr/bin/igos-install-<name> in
verify_paths; every acceptance writer in the tree belongs to one.
"""

import importlib
import re
import shlex
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
_parser = importlib.import_module("igos-build.parser")

WRITER = re.compile(r'^\s*igos_helper_write_acceptance\s+"\$ACCEPTANCE_FILE"(?:\s|$)')
SPDX = re.compile(r"SPDX-License-Identifier:\s*(\S+)")


def acceptance_writers(package_dir):
    """[(file, its SPDX identifier, the payload license it records)] in one package directory."""
    found = []
    for path in sorted(p for p in Path(package_dir).rglob("*") if p.is_file()):
        if path.name == "package.yml":
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        for index, line in enumerate(lines):
            if not WRITER.match(line):
                continue
            call = []
            for part in lines[index:]:
                call.append(part.rstrip())
                if not part.rstrip().endswith("\\"):
                    break
            # igos_helper_write_acceptance FILE HELPER VERSION LICENSE [KEY VALUE]...
            args = shlex.split(" ".join(piece.removesuffix("\\") for piece in call))
            spdx = SPDX.search(text)
            found.append((path, spdx.group(1) if spdx else None, args[4] if len(args) > 4 else None))
    return found


def helper_license_mismatches(packages_dir):
    """(the helper recipes found, the package directories holding a writer, [mismatch])."""
    packages_dir = Path(packages_dir)
    helpers, mismatches = set(), []
    writer_dirs = {path.parent.relative_to(packages_dir).parts[:2]
                   for path in packages_dir.rglob("*")
                   if path.is_file() and path.name != "package.yml"
                   and any(WRITER.match(line) for line in
                           path.read_text(encoding="utf-8", errors="replace").splitlines())}
    for yml in sorted(packages_dir.glob("*/*/package.yml")):
        pkg = _parser.parse_template(yml)
        verify_paths = yaml.safe_load(yml.read_text(encoding="utf-8")).get("verify_paths") or []
        if f"/usr/bin/igos-install-{pkg.name}" not in verify_paths:
            continue
        helpers.add(yml.parent.relative_to(packages_dir).parts[:2])
        recipe = yml.relative_to(packages_dir).as_posix()
        writers = acceptance_writers(yml.parent)
        if len(writers) != 1:
            mismatches.append(f"{recipe}: {len(writers)} acceptance writers, expected one")
            continue
        path, helper_license, recorded = writers[0]
        if pkg.license != helper_license:
            mismatches.append(f"{recipe}: license {pkg.license!r}, but "
                              f"{path.relative_to(packages_dir).as_posix()} is {helper_license!r}")
        if pkg.payload_license != recorded:
            mismatches.append(f"{recipe}: payload_license {pkg.payload_license!r}, but its "
                              f"acceptance record names {recorded!r}")
    return helpers, writer_dirs, mismatches


def test_every_helper_recipe_declares_the_licenses_its_files_carry():
    helpers, writer_dirs, mismatches = helper_license_mismatches(REPO / "packages")
    assert helpers, "no recipe lists an install helper in verify_paths; the check read nothing"
    assert writer_dirs <= helpers, (
        f"acceptance writers outside a helper recipe: {sorted(writer_dirs - helpers)}")
    assert mismatches == [], "\n".join(mismatches)


RECIPE = """\
name: {name}
version: "1.0"
release: 1
description: A fixture helper.
license: {license}
tier: extra
build_style: custom
source: []
verify_paths:
  - /usr/bin/igos-install-{name}
"""

WRITER_SCRIPT = """\
#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
igos_helper_write_acceptance "$ACCEPTANCE_FILE" \\
    {name} 1.0 'LicenseRef-Demo AND MIT'
"""


def test_the_check_names_each_recipe_that_misstates_a_license(tmp_path):
    for name, fields in (
        ("declared", "GPL-3.0-or-later\npayload_license: 'LicenseRef-Demo AND MIT'"),
        ("payload-as-helper", "LicenseRef-Demo AND MIT"),
        ("wrong-payload", "GPL-3.0-or-later\npayload_license: LicenseRef-Other"),
    ):
        recipe_dir = tmp_path / "extra" / name
        recipe_dir.mkdir(parents=True)
        (recipe_dir / "package.yml").write_text(RECIPE.format(name=name, license=fields))
        (recipe_dir / "build.sh").write_text(WRITER_SCRIPT.format(name=name))

    helpers, writer_dirs, mismatches = helper_license_mismatches(tmp_path)
    assert helpers == writer_dirs == {("extra", "declared"), ("extra", "payload-as-helper"),
                                      ("extra", "wrong-payload")}
    assert mismatches == [
        "extra/payload-as-helper/package.yml: license 'LicenseRef-Demo AND MIT', "
        "but extra/payload-as-helper/build.sh is 'GPL-3.0-or-later'",
        "extra/payload-as-helper/package.yml: payload_license None, "
        "but its acceptance record names 'LicenseRef-Demo AND MIT'",
        "extra/wrong-payload/package.yml: payload_license 'LicenseRef-Other', "
        "but its acceptance record names 'LicenseRef-Demo AND MIT'",
    ]
