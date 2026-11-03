#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The notices and the license policy name the download helpers by what they do.

Each download helper's recipe declares the license of the payload it fetches at
install time (payload_license), and scripts/generate-third-party-notices.py
writes every helper with that license into the table in the coverage summary of
THIRD-PARTY-NOTICES.md. Most of those payloads are under their vendor's own
terms, but not every one: a payload_license with no LicenseRef term is an
SPDX license the accept list knows (AGPL-3.0-only for one helper,
GPL-3.0-or-later AND FDK-AAC for another). A label, a heading or a sentence
that calls the helpers' payloads proprietary, or their licenses EULAs, is
contradicted by the table it describes. So while any recipe fetches such a
payload, the label over the table, the notices' opening sentence about
payload_license, and the policy's lines about the helper set name no license
class, and the label reads as the generator writes it.
"""

import importlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
_parser = importlib.import_module("igos-build.parser")

GENERATOR = REPO / "scripts" / "generate-third-party-notices.py"
NOTICES = REPO / "THIRD-PARTY-NOTICES.md"
POLICY = REPO / "docs" / "governance" / "license-policy.md"
TABLE_HEADER = "| Helper | Helper license | Payload license (user-accepted) |"
LABEL = "**Helpers that fetch a payload at install time:**"
HEADINGS = {"the heading ## 6.": "## 6. Helper-payload policy",
            "the heading ### 7.3": "### 7.3 Download helpers (P-006)"}
LICENSE_REF = re.compile(r"LicenseRef-[A-Za-z0-9.-]*[A-Za-z0-9]")
# The words that name a payload's license class.
LICENSE_CLASS = re.compile(r"\b(?:proprietary|closed-source|EULAs?)\b", re.IGNORECASE)


def free_payloads(packages_dir):
    """{recipe name: payload_license} for each payload_license with no LicenseRef term."""
    found = {}
    for yml in sorted(Path(packages_dir).glob("*/*/package.yml")):
        recipe = _parser.parse_template(yml)
        if recipe.payload_license and not LICENSE_REF.search(recipe.payload_license):
            found[recipe.name] = recipe.payload_license
    return found


def flat(text):
    return " ".join(text.split())


def label_over_the_table(text):
    """The line above the helper table, blank lines skipped."""
    lines = text.splitlines()
    assert lines.count(TABLE_HEADER) == 1, "the notices hold no helper table, or more than one"
    above = [line for line in lines[:lines.index(TABLE_HEADER)] if line.strip()]
    return above[-1]


def paragraph_naming(text, word):
    """The one paragraph before the first second-level heading that names word."""
    head = text.split("\n## ", 1)[0]
    found = [flat(p) for p in head.split("\n\n") if word in p]
    assert len(found) == 1, f"{len(found)} opening paragraphs name {word}"
    return found[0]


def policy_lines_about_the_helper_set(text):
    """{place: text} for each line of the policy that describes the helper set."""
    lines = text.splitlines()
    places = {}
    for prefix in ("## 6. ", "### 7.3 "):
        heading = [line for line in lines if line.startswith(prefix)]
        assert len(heading) == 1, f"{len(heading)} headings start with {prefix!r}"
        places[f"the heading {prefix.strip()}"] = heading[0]
    six = text.split(places["the heading ## 6."], 1)[1].lstrip("\n")
    places["section 6's opening sentence"] = flat(six.split("\n\n", 1)[0]).split(". ", 1)[0]
    bullet = six.split("- **The payload's license is declared separately.**", 1)
    assert len(bullet) == 2, "section 6 has no bullet on the payload's license"
    places["section 6's payload-license bullet"] = flat(bullet[1].split("\n- ", 1)[0])
    items = re.findall(r"^\d+\. ☐ .*?(?=^\d+\. ☐ |^\s*$)", text, re.MULTILINE | re.DOTALL)
    checklist = [flat(item) for item in items if "payload_license" in item]
    assert len(checklist) == 1, f"{len(checklist)} checklist items name payload_license"
    places["the checklist's helper item"] = checklist[0]
    pattern = re.search(r"([\w-]+) helper-payload pattern", flat(text))
    assert pattern, "the policy never names the helper-payload pattern"
    places["the word before 'helper-payload pattern'"] = pattern.group(1)
    return places


def test_some_recipe_fetches_a_payload_under_an_spdx_license():
    found = free_payloads(REPO / "packages")
    assert found, "every payload_license names a LicenseRef; the checks below read nothing"


def test_the_label_over_the_helper_table_names_no_license_class():
    label = label_over_the_table(NOTICES.read_text(encoding="utf-8"))
    assert not LICENSE_CLASS.search(label), (
        f"THIRD-PARTY-NOTICES.md labels the helper table {label!r}, but the payloads of "
        f"{sorted(free_payloads(REPO / 'packages'))} are under an SPDX license")
    assert label == LABEL


def test_the_generator_writes_the_label_over_a_table_with_both_kinds(tmp_path):
    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    shutil.copy2(GENERATOR, root / "scripts" / GENERATOR.name)
    for name, payload in (("demo-vendor", "LicenseRef-Demo-EULA"), ("demo-free", "AGPL-3.0-only")):
        recipe_dir = root / "packages" / "extra" / name
        recipe_dir.mkdir(parents=True)
        (recipe_dir / "package.yml").write_text(
            f"name: {name}\nversion: \"1.0\"\nrelease: 1\ndescription: A fixture helper.\n"
            f"license: GPL-3.0-or-later\npayload_license: {payload}\ntier: extra\n")
    run = subprocess.run([sys.executable, str(root / "scripts" / GENERATOR.name)],
                         capture_output=True, text=True, cwd=root)
    assert run.returncode == 0, run.stderr
    text = (root / "THIRD-PARTY-NOTICES.md").read_text(encoding="utf-8")
    assert "| demo-free | `GPL-3.0-or-later` | `AGPL-3.0-only` |" in text
    assert label_over_the_table(text) == LABEL


def test_the_notices_opening_names_no_license_class_for_the_payloads():
    sentence = paragraph_naming(NOTICES.read_text(encoding="utf-8"), "`payload_license:`")
    assert not LICENSE_CLASS.search(sentence), (
        f"the notices' opening says the payloads are {LICENSE_CLASS.findall(sentence)}: {sentence!r}")


def test_the_policys_lines_about_the_helper_set_name_no_license_class():
    places = policy_lines_about_the_helper_set(POLICY.read_text(encoding="utf-8"))
    found = {place: LICENSE_CLASS.findall(line) for place, line in places.items()
             if LICENSE_CLASS.search(line)}
    assert found == {}, f"docs/governance/license-policy.md names a license class for every helper: {found}"
    assert {place: places[place] for place in HEADINGS} == HEADINGS


def test_the_check_reads_each_place_and_catches_a_license_class():
    text = ("### 4.4 Project-incompatible\n\n- **Proprietary EULAs** for components on the ISO."
            " The closed-source\n  helper-payload pattern (see § 6) is the only path.\n\n"
            "## 6. Helper-payload policy (proprietary downstream)\n\n"
            "Some helper packages exist to install proprietary software on\nuser demand. More.\n\n"
            "- **The payload's license is declared separately.** Each names\n  the upstream EULA.\n"
            "- **The next bullet.** Text.\n\n### 7.3 Proprietary-payload helpers (P-006)\n\n"
            "3. ☐ An item.\n4. ☐ For helper packages with proprietary payloads: the\n"
            "   `payload_license:` field is set.\n5. ☐ Another item.\n")
    places = policy_lines_about_the_helper_set(text)
    assert {place: bool(LICENSE_CLASS.search(line)) for place, line in places.items()} == {
        "the heading ## 6.": True, "the heading ### 7.3": True,
        "section 6's opening sentence": True, "section 6's payload-license bullet": True,
        "the checklist's helper item": True, "the word before 'helper-payload pattern'": True}
    assert not LICENSE_CLASS.search(LABEL)
    assert LICENSE_CLASS.search("**Helpers with proprietary payloads:**")
