# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The default installation carries the basic set.

A person who installs at the installer's defaults (the groups Forge turns on;
the TUI turns on the same ones) must get every function of the kept list: a
web browser, email, video players, the desktop's own applications and the
command-line set. The kept list's one source is the basic-set recipe's README
(packages/desktop/intergenos-basic-set/README), read here by the function the
image build's install-set audit reads it with (scripts/preflight-install-set.py,
read_kept_list).

The cases stage one empty archive for each recipe the medium carries, by the
rule the image build partitions the recipes with (igos-build/parser.py's
parse_template and its iso_include; a ships_as name ships in place of its
same-named twin, as in scripts/derive-iso-exclusions.py), and ask the
installer's own resolver (installer/backend/packages.get_group_packages) for
the default set, once for each display-vendor case its hardware gate reads:
none of the three (a virtual machine's display), AMD, Intel and NVIDIA. There
is one case per kept function, so a miss names the function a person would
not have.
"""

import importlib.util
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGES = REPO_ROOT / "packages"
KEPT_LIST = PACKAGES / "desktop" / "intergenos-basic-set" / "README"
AUDIT = REPO_ROOT / "scripts" / "preflight-install-set.py"
PARSER = REPO_ROOT / "igos-build" / "parser.py"

#: The display-controller PCI vendors the hardware gate reads, and a machine
#: with none of them.
VENDOR_CASES = {
    "no listed display vendor": frozenset(),
    "AMD": frozenset({"1002"}),
    "Intel": frozenset({"8086"}),
    "NVIDIA": frozenset({"10de"}),
}


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


audit = _load("_the_install_set_audit", AUDIT)
recipe_parser = _load("_the_recipe_parser", PARSER)
P = audit.P  # installer.backend.packages, as the audit imports it

KEPT = audit.read_kept_list(KEPT_LIST)


def _on_the_medium(packages_dir):
    """{name: version} of every recipe the medium carries, by its ship name."""
    templates, declarers = [], {}
    for tier_dir in sorted(p for p in packages_dir.iterdir() if p.is_dir()):
        for pkg_dir in sorted(tier_dir.iterdir()):
            yml = pkg_dir / "package.yml"
            if not yml.is_file():
                continue
            pkg = recipe_parser.parse_template(yml)
            templates.append(pkg)
            if pkg.ships_as:
                declarers[pkg.ships_as] = pkg
    medium = {}
    for pkg in templates:
        declarer = declarers.get(pkg.name)
        if declarer is not None and declarer is not pkg:
            continue  # the ships_as declarer decides this name
        if pkg.iso_include:
            medium[pkg.ships_as or pkg.name] = pkg.version
    return medium


@pytest.fixture(scope="module")
def default_sets(tmp_path_factory):
    """{vendor case: the package names a default installation installs}."""
    archives = tmp_path_factory.mktemp("medium-archives")
    for name, version in sorted(_on_the_medium(PACKAGES).items()):
        (archives / f"{name}-{version}{P.SUFFIX}").touch(exist_ok=False)
    groups = audit.default_groups()
    return {
        case: {name for (name, _version, _path) in P.get_group_packages(
            groups, archives, PACKAGES, detected_vendors=set(vendors))}
        for case, vendors in VENDOR_CASES.items()
    }


def test_the_defaults_are_the_desktop_installation():
    assert audit.default_groups() == ["core", "base", "desktop-gnome"]


def test_the_tui_turns_on_the_groups_forge_turns_on():
    from installer.frontend import tui
    on = [name for name, _text, state in tui.PACKAGE_GROUP_CHOICES
          if state == "on"]
    assert sorted(on) == sorted(audit.default_groups())


def test_the_kept_list_names_only_packages_the_tree_builds():
    built = set(P._declared_versions(PACKAGES))
    unknown = sorted({name for _function, providers in KEPT
                      for name in providers} - built)
    assert not unknown, f"the kept list names no recipe of the tree: {unknown}"


@pytest.mark.parametrize("function,providers", KEPT,
                         ids=[function for function, _providers in KEPT])
def test_the_default_installation_carries(function, providers, default_sets):
    missing = [case for case, names in default_sets.items()
               if not names.intersection(providers)]
    assert not missing, (
        f"a default installation ({', '.join(audit.default_groups())}) "
        f"carries no package for {function!r} (any one of: "
        f"{' '.join(providers)}) on a machine with: {', '.join(missing)}")


def test_an_upgrading_system_is_brought_the_set(default_sets):
    """A system installed before the set existed gets it at its next upgrade.

    pkm upgrade installs every runtime dependency a package's new release
    adds that is not installed (pkm/cli.py, O-005), and the first-boot
    greeter, which every default installation carries, depends on the set.
    """
    welcome = recipe_parser.parse_template(
        PACKAGES / "desktop" / "intergen-welcome" / "package.yml")
    assert "intergenos-basic-set" in welcome.dependencies.runtime
    carried = [case for case, names in default_sets.items()
               if "intergen-welcome" in names]
    assert carried == list(VENDOR_CASES)
