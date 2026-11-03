#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The license policy points to the generated helper table instead of listing helpers.

Each download helper's recipe declares its own license and its payload_license,
and scripts/generate-third-party-notices.py writes every helper with both values
into the table in the coverage summary of THIRD-PARTY-NOTICES.md. A list of
helpers or of their payload licenses written by hand into
docs/governance/license-policy.md is a second copy that falls behind the recipes
as helpers are added; it named 7 of the 15. So the policy names no payload
license a recipe declares, and its link to the generated table reaches that table.
"""

import importlib
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
_parser = importlib.import_module("igos-build.parser")

POLICY = REPO / "docs" / "governance" / "license-policy.md"
TABLE_LINK = "../../THIRD-PARTY-NOTICES.md#coverage-summary"
TABLE_HEADER = "| Helper | Helper license | Payload license (user-accepted) |"
LICENSE_REF = re.compile(r"LicenseRef-[A-Za-z0-9.-]*[A-Za-z0-9]")


def payload_license_refs(packages_dir):
    """The LicenseRef- identifiers named by any recipe's payload_license."""
    refs = set()
    for yml in sorted(Path(packages_dir).glob("*/*/package.yml")):
        refs.update(LICENSE_REF.findall(_parser.parse_template(yml).payload_license or ""))
    return refs


def hand_listed(text, refs):
    """[(line number, identifier)] for each payload license the text names."""
    return [(number, ref)
            for number, line in enumerate(text.splitlines(), 1)
            for ref in LICENSE_REF.findall(line) if ref in refs]


def anchor(heading):
    """The anchor a Markdown renderer gives a heading line."""
    text = heading.lstrip("#").strip().lower()
    return re.sub(r"[^a-z0-9 -]", "", text).replace(" ", "-")


def section(lines, name):
    """The lines under the one heading whose anchor is name, up to the next heading of its level or above."""
    starts = [i for i, line in enumerate(lines) if line.startswith("#") and anchor(line) == name]
    assert len(starts) == 1, f"{len(starts)} headings have the anchor {name!r}"
    level = len(lines[starts[0]]) - len(lines[starts[0]].lstrip("#"))
    body = []
    for line in lines[starts[0] + 1:]:
        if line.startswith("#") and len(line) - len(line.lstrip("#")) <= level:
            break
        body.append(line)
    return body


def test_the_policy_names_no_payload_license_a_recipe_declares():
    refs = payload_license_refs(REPO / "packages")
    assert refs, "no recipe's payload_license names a LicenseRef; the check read nothing"
    found = hand_listed(POLICY.read_text(encoding="utf-8"), refs)
    assert found == [], (
        "docs/governance/license-policy.md lists payload licenses by hand instead of "
        "pointing to the generated table: " + ", ".join(f"line {n} {ref}" for n, ref in found))


def test_the_policys_link_reaches_the_generated_helper_table():
    assert TABLE_LINK in POLICY.read_text(encoding="utf-8"), (
        f"docs/governance/license-policy.md does not link to {TABLE_LINK}")
    target, _, name = TABLE_LINK.partition("#")
    notices = (POLICY.parent / target).resolve()
    assert notices == REPO / "THIRD-PARTY-NOTICES.md"
    assert TABLE_HEADER in section(notices.read_text(encoding="utf-8").splitlines(), name)


RECIPE = """\
name: {name}
version: "1.0"
release: 1
description: A fixture helper.
license: GPL-3.0-or-later
tier: extra
build_style: custom
source: []
payload_license: {payload}
"""


def test_the_check_names_each_line_that_lists_a_payload_license(tmp_path):
    for name, payload in (("one", "LicenseRef-Demo-ToS"),
                          ("two", "'Apache-2.0 AND LicenseRef-Demo.EULA'")):
        recipe_dir = tmp_path / "extra" / name
        recipe_dir.mkdir(parents=True)
        (recipe_dir / "package.yml").write_text(RECIPE.format(name=name, payload=payload))

    refs = payload_license_refs(tmp_path)
    assert refs == {"LicenseRef-Demo-ToS", "LicenseRef-Demo.EULA"}
    text = ("- `LicenseRef-Demo-ToS`\n"
            "A helper's payload is under LicenseRef-Demo.EULA.\n"
            "| other | `LicenseRef-Unrelated` |\n")
    assert hand_listed(text, refs) == [(1, "LicenseRef-Demo-ToS"), (2, "LicenseRef-Demo.EULA")]


def test_the_anchor_bounds_its_section():
    lines = ["# Notices", "## Coverage summary", "| a |", "### Detail", "| b |",
             "## Package entries", "| c |"]
    assert section(lines, "coverage-summary") == ["| a |", "### Detail", "| b |"]
