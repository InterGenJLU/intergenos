# SPDX-License-Identifier: GPL-3.0-or-later
"""Check staged distribution metadata without importing the staged packages."""

import subprocess
import sys
from pathlib import Path

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/check-python-requirements.py"


@pytest.fixture
def site(tmp_path):
    version = f"python{sys.version_info.major}.{sys.version_info.minor}"
    path = tmp_path / "usr/lib" / version / "site-packages"
    path.mkdir(parents=True)
    return path


def package(site, name, version, *dependencies):
    info = site / f"{name.replace('-', '_')}-{version}.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n"
        + "".join(f"Requires-Dist: {dep}\n" for dep in dependencies)
        + "\n"
    )
    return info


def check(root):
    return subprocess.run(
        [sys.executable, "-I", "-B", str(SCRIPT), "--root", str(root)],
        text=True, capture_output=True, check=False,
    )


def test_the_same_pair_before_and_after_the_dependency_update(tmp_path, site):
    package(site, "server", "1", "url_lib>=1.25.1,<2")
    info = package(site, "url-lib", "1.24.2")
    bad = check(tmp_path)
    assert bad.returncode == 1, bad
    assert "server 1 has requirement" in bad.stdout
    assert "but you have url-lib 1.24.2" in bad.stdout

    (info / "METADATA").unlink()
    info.rmdir()
    package(site, "url-lib", "1.25.1")
    good = check(tmp_path)
    assert good.returncode == 0, good
    assert "2 distributions" in good.stdout


def test_the_host_and_vendored_packages_cannot_fill_a_gap(tmp_path, site):
    package(site, "consumer", "4", "packaging", "other", "unused; extra == 'cli'")
    vendor = site / "other_lib/_vendor"
    vendor.mkdir(parents=True)
    package(vendor, "other", "2")
    result = check(tmp_path)
    assert result.returncode == 1, result
    assert "requires packaging, which is not installed." in result.stdout
    assert "requires other, which is not installed." in result.stdout
    assert "unused" not in result.stdout


def test_only_active_markers_count_even_for_an_installed_dependency(tmp_path, site):
    package(site, "app", "1", "example>4; python_version < '2'", "example>=2")
    package(site, "example", "2")
    assert check(tmp_path).returncode == 0


def test_exceptions_stay_visible_and_do_not_cover_another_package(tmp_path, site):
    package(site, "unsloth_zoo", "2026.7.4", "protobuf")
    package(site, "unsloth", "2026.6.2", "protobuf")
    package(site, "diffusers", "0.39.0", "importlib_metadata")
    package(site, "xformers", "0.0.35", "torch>=2.10")
    package(site, "torch", "2.10.0a0+gitunknown")
    result = check(tmp_path)
    assert result.returncode == 0, result
    assert result.stdout.count("ALLOWED: ") == 4
    package(site, "another", "1", "protobuf")
    result = check(tmp_path)
    assert result.returncode == 1, result
    assert "another 1 requires protobuf" in result.stdout


@pytest.mark.parametrize("version, dependency", [
    ("2026.6.3", "protobuf"),
    ("2026.6.2", "protobuf>=6"),
])
def test_the_allowance_names_the_version_and_requirement(tmp_path, site, version, dependency):
    package(site, "unsloth", version, dependency)
    result = check(tmp_path)
    assert result.returncode == 1, result
    assert "ALLOWED" not in result.stdout


def test_absent_empty_damaged_or_duplicate_metadata_is_not_a_pass(tmp_path, site):
    for target in (tmp_path / "absent", tmp_path):
        result = check(target)
        assert result.returncode != 0 and "distribution" in result.stderr, result
    package(site, "example", "2")
    info = package(site, "example", "3")
    assert check(tmp_path).returncode != 0
    (info / "METADATA").write_text("Name: bad\nVersion: 1\nRequires-Dist: ??\n")
    assert check(tmp_path).returncode != 0
    (info / "METADATA").unlink()
    assert check(tmp_path).returncode != 0


def test_legacy_egg_dependencies_are_checked(tmp_path, site):
    info = site / "old.egg-info"
    info.mkdir()
    (info / "PKG-INFO").write_text("Name: old\nVersion: 3\n")
    (info / "requires.txt").write_text("needed\n[optional]\nextra-only\n")
    result = check(tmp_path)
    assert result.returncode == 1, result
    assert "old 3 requires needed" in result.stdout
    assert "extra-only" not in result.stdout


def test_unreadable_legacy_requirements_are_not_treated_as_empty(tmp_path, site):
    info = site / "old.egg-info"
    info.mkdir()
    (info / "PKG-INFO").write_text("Name: old\nVersion: 3\n")
    (info / "requires.txt").mkdir()
    result = check(tmp_path)
    assert result.returncode == 2 and "requires.txt" in result.stderr, result
