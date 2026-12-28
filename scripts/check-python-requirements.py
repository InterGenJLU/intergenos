#!/usr/bin/python3 -I
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check installed Python requirements in an InterGenOS root, without importing it.

Run with the same Python version and platform as the target. Read only the
system site-packages metadata. A missing or unreadable inventory exits 2.
An unexpected missing or conflicting requirement exits 1.
"""

import argparse
import stat
import sys
from importlib.metadata import Distribution
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version


# Match the entire requirement and installed version, including absence.
# These discrepancies also occur on R001.4. Report each one when present.
ALLOWED = {
    ("unsloth-zoo", "2026.7.4", "protobuf", None):
        "The protobuf recipe supplies the native library without Python metadata.",
    ("unsloth", "2026.6.2", "protobuf", None):
        "The protobuf recipe supplies the native library without Python metadata.",
    ("diffusers", "0.39.0", "importlib_metadata", None):
        "On Python 3.14 diffusers uses the standard library's importlib.metadata.",
    ("xformers", "0.0.35", "torch>=2.10", "2.10.0a0+gitunknown"):
        "The source build of PyTorch 2.10.0 reports this prerelease version.",
}


class StagedDistribution(Distribution):
    """Read metadata strictly. The default reader treats some I/O errors as absence."""

    def __init__(self, path):
        self.path = path

    def locate_file(self, path):
        return self.path.parent / path

    def read_text(self, filename):
        # A single-file egg-info stores the headers in the file itself.
        if not self.path.is_dir():
            if filename or self.path.suffix != ".egg-info":
                return None
        elif not filename:
            return None
        file = self.path / filename
        try:
            mode = file.lstat().st_mode
        except FileNotFoundError:
            return None
        if not stat.S_ISREG(mode):
            raise ValueError(f"expected a regular file at {file}")
        return file.read_text(encoding="utf-8")


def installed(root):
    """Read each distribution once. Never let a duplicate hide a bad version."""
    version = f"python{sys.version_info.major}.{sys.version_info.minor}"
    packages = {}
    for prefix in ("usr/lib", "usr/local/lib"):
        site = root / prefix / version / "site-packages"
        if not site.resolve().is_relative_to(root):
            raise ValueError(f"package path leaves the root: {site}")
        try:
            entries = sorted(site.iterdir())
        except FileNotFoundError:
            continue
        for path in entries:
            if path.suffix not in (".dist-info", ".egg-info"):
                continue
            try:
                if path.is_symlink():
                    raise ValueError("linked distribution metadata")
                dist = StagedDistribution(path)
                name = canonicalize_name(dist.name, validate=True)
                if name in packages:
                    raise ValueError(f"duplicate distribution {name}")
                requirements = [Requirement(value) for value in dist.requires or ()]
                packages[name] = (Version(dist.version), requirements)
            except (KeyError, TypeError, ValueError, OSError) as exc:
                raise ValueError(f"invalid distribution {path}: {exc}") from exc
    if not packages:
        raise ValueError(f"no installed {version} distributions found under {root}")
    return packages


def check(packages):
    allowed = failed = 0
    for name, (version, requirements) in sorted(packages.items()):
        for req in requirements:
            if req.marker and not req.marker.evaluate({"extra": ""}):
                continue
            dependency = canonicalize_name(req.name)
            if dependency not in packages:
                have = None
                issue = f"{name} {version} requires {dependency}, which is not installed."
            else:
                actual, _ = packages[dependency]
                if req.specifier.contains(actual, prereleases=True):
                    continue
                have = str(actual)
                issue = f"{name} {version} has requirement {req}, but you have {dependency} {actual}."
            reason = ALLOWED.get((name, str(version), str(req), have))
            if reason:
                print(f"ALLOWED: {issue} {reason}")
                allowed += 1
            else:
                print(f"ERROR: {issue}")
                failed += 1
    print(f"Checked {len(packages)} distributions, {allowed} allowed, {failed} unexpected.")
    return 1 if failed else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="installed or staged system root")
    args = parser.parse_args()
    try:
        return check(installed(args.root.resolve()))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
