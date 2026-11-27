# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""An application the desktop guide calls optional is not one the image ships.

WHY THIS TEST HAD TO EXIST. The desktop guide tells a reader which applications
arrive with the system and which are theirs to add. Those labels were prose,
written once and never compared against anything. Measured on an installed
R001.1 system on 2026-08-24, five applications the guide called "optional,
installed on demand" were present with install timestamps from the initial
deployment, and one of them was also listed as a default application earlier in
the same document — so the document contradicted both the machine and itself.

WHERE THE TRUTH LIVES. Not in this document and not in this test. Whether an
application is on the image is the ``iso_include`` field of its own recipe,
which the build reads when it decides what enters the squashfs, resolved through
the in-tree recipe parser so the "tier extra and compute default to excluded,
every other tier defaults to included" rule has exactly one implementation.
Whether it is installed by default is what the installer's own resolver installs
at the default groups from the archives that image carries
(scripts/preflight-install-set.py, default_install_sets), on every display-vendor
case its hardware gate reads. Measured at R001.4 on 2026-11-27, the guide called
five applications "installed by default" that ship on the image but that no
default installation carries, and this gate passed them because it read the
first field alone.

HOW THE GUIDE DECLARES A LABEL. A list item names its package in backticks, and
the sentence introducing the list carries one of three markers:

    These ship on the ISO and are installed by default:
    These ship on the ISO and install with the Extras group:
    The following are optional, installed on demand:

Every backticked package under such a sentence is judged against its recipe. A
list under neither marker is not judged, which keeps the gate to the claim it
can actually check.

The negative control at the bottom proves the comparison rejects a planted
mislabel, so a green run means the labels agree rather than that nothing was
found to compare.

Nothing here writes to the tree, reads the network, or needs privilege.
"""
from __future__ import annotations

import importlib
import importlib.util
import re
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_GUIDE = _REPO_ROOT / "docs" / "users" / "desktop-experience.md"

_DEFAULT_MARKER = "ship on the ISO and are installed by default"
_EXTRAS_MARKER = "ship on the ISO and install with the Extras group"
_OPTIONAL_MARKER = "optional, installed on demand"
_MARKERS = {_DEFAULT_MARKER: "default", _EXTRAS_MARKER: "extras",
            _OPTIONAL_MARKER: "optional"}
_WORDS = {"default": "installed by default",
          "extras": "on the image, installed with the Extras group",
          "optional": "optional, installed on demand",
          "elsewhere": "on the image, installed by no default and not by the Extras group"}

_ITEM = re.compile(r"^\s*-\s+\*\*[^*]+\*\*\s+\(`([a-z0-9][a-z0-9._+-]*)`\)")

sys.path.insert(0, str(_REPO_ROOT))
_parse_template = importlib.import_module("igos-build.parser").parse_template
_spec = importlib.util.spec_from_file_location(
    "_the_install_set_audit_for_the_guide",
    _REPO_ROOT / "scripts" / "preflight-install-set.py")
_audit = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = _audit
_spec.loader.exec_module(_audit)


@pytest.fixture(scope="module")
def default_set(tmp_path_factory):
    """The names a default installation carries on every display-vendor case."""
    sets = _audit.default_install_sets(
        _REPO_ROOT / "packages", tmp_path_factory.mktemp("guide") / "archives")
    return set.intersection(*sets.values())


def _declared_labels() -> dict[str, str]:
    """{package: 'default' | 'extras' | 'optional'} as the guide declares it."""
    labels: dict[str, str] = {}
    expecting: str | None = None
    for line in _GUIDE.read_text(encoding="utf-8").splitlines():
        marker = next((m for m in _MARKERS if m in line), None)
        if marker is not None:
            expecting = _MARKERS[marker]
            continue
        match = _ITEM.match(line)
        if match and expecting is not None:
            labels[match.group(1)] = expecting
            continue
        if not line.strip():
            continue
        if line.startswith("#"):
            expecting = None
    return labels


def _recipe_for(package: str) -> Path | None:
    for candidate in sorted(_REPO_ROOT.glob(f"packages/*/{package}/package.yml")):
        return candidate
    return None


def _what_it_is(package: str, default_set: set[str]) -> str:
    recipe = _recipe_for(package)
    assert recipe is not None, (
        f"the guide names a package `{package}` that has no recipe in this tree")
    if not _parse_template(recipe).iso_include:
        return "optional"
    if package in default_set:
        return "default"
    return "extras" if recipe.parent.parent.name == "extra" else "elsewhere"


def _mislabels(labels: dict[str, str], default_set: set[str]) -> list[str]:
    wrong = []
    for package, expected in sorted(labels.items()):
        actual = _what_it_is(package, default_set)
        if actual != expected:
            wrong.append(f"  `{package}` is documented as {_WORDS[expected]}, "
                         f"but it is {_WORDS[actual]}")
    return wrong


def test_the_guide_declares_labels_for_something():
    """Positive control: an empty declaration set would pass vacuously."""
    labels = _declared_labels()
    assert labels, (
        f"no labelled application was found in {_GUIDE.name}; the comparison "
        "below would have judged nothing")
    assert set(labels.values()) == {"default", "extras", "optional"}, (
        "the guide does not declare all three kinds of label, so the comparison "
        f"cannot show it distinguishes them: {labels}")


def test_every_labelled_application_matches_its_recipe(default_set):
    wrong = _mislabels(_declared_labels(), default_set)
    assert not wrong, (
        "\nThe desktop guide labels an application differently from what the "
        "image carries and what a default installation installs:\n"
        + "\n".join(wrong)
        + "\n\nCorrect the label, or change the recipe — but the two have to "
          "say the same thing, because a reader treats the guide as the answer.")


@pytest.mark.parametrize("package,label", [
    ("audacity", "optional"),   # on the image: calling it optional must fail
    ("audacity", "default"),    # on the image, installed by no default
    ("celluloid", "extras"),    # every default installation carries it
    ("hyperfine", "default"),   # not on the image at all
])
def test_the_comparison_rejects_a_planted_mislabel(package, label, default_set):
    """Negative control, one planted mislabel of each kind."""
    assert _mislabels({package: label}, default_set), (
        f"a planted label of `{package}` as {_WORDS[label]} was not refused")
