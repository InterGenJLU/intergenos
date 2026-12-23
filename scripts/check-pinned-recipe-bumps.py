#!/usr/bin/env python3
"""Fail-closed gate: a recipe whose package changed must carry a new version or release.

WHY. pkm offers an update only when the version or the release is newer than the
installed one. A recipe that changes at the same version and release reaches fresh
installs and no machine that has the package already, and nothing says so.

WHO ASKS WHAT. `bump-changed-releases.py` owns `release:` and `content_hash:` for the
packages `_is_trackable()` accepts, and the pre-push release checker (gate 9b) enforces
it. It never enumerates the others: a package that pins a sha256 upstream source,
declares no `source_tree:` and ships no file of ours beyond build.sh and package.yml.
Those are 993 of the tree's 1,195 recipes. Of a package it does track it reads build.sh,
the files beside it, the source trees and five keys of package.yml, and nothing else.
This gate asks about everything of the first kind. Of the second it asks about the
patches and all of package.yml, those five keys too: the machine takes them as lines of
text and stops at the first one in column zero. In 31 of the recipes it tracks that line
stands inside the list, an item or a comment, so a flag or a patch could change from
there on at the old release, and neither check named it.

WHAT COUNTS AS A CHANGE between the two ends of the push range:

  * build.sh, or any other file in the recipe's directory;
  * package.yml, read as data, so a comment does not count. Every key counts except the
    few in NOT_IN_THE_PACKAGE, so a key added to the schema tomorrow counts too;
  * a file under build/patches that the recipe names, in package.yml or in build.sh.

It read build.sh alone until 2026-12-22. Measured from the last release's commit to
9601e5e54: nine published packages had changed at an unchanged version and release. The
gate named four. The five others had gained a patch, four of them for a security fix.

THE TWO NUMBERS AND THE PATCHES are read at both ends as the builder reads them, by
igos-build/parser.py: a release in quotes is its number, a version with a type tag is that
version, a patch's name alone is its entry without a checksum, and no list of patches is
an empty one. A recipe the base does not have is new and passes. One that the base has and
nobody can read there is refused by name, for nothing can say whether its number advanced.

THE BOUNDARY IT DOES NOT CROSS: it VERIFIES, it never bumps.

The trackability predicate is IMPORTED rather than restated, so the two can never
disagree about who watches what. A second copy would drift, and the drift would be silent.
"""

import argparse
import collections
import importlib.util
import subprocess
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "igos-build"))

PATCHES = "build/patches/"
# Keys of package.yml that put nothing into the package: the two numbers this gate asks
# about, the release machine's own record, and what only a check of the build, the
# notices file, the source archive or the installation medium reads.
NOT_IN_THE_PACKAGE = frozenset({
    "version", "release", "content_hash",
    "tests", "validation", "verify_paths", "silent_loss_accepted", "elf_class_exempt",
    "homepage", "sources_extra", "iso_include",
})


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args],
                          check=True, capture_output=True, text=True).stdout


def _load_bump_module(repo):
    """Import bump-changed-releases.py from the tree under test.

    Imported by path because the filename carries hyphens. Anchored to the tree being
    evaluated so the predicate matches the code actually being pushed, not whatever
    happens to sit in the checkout this gate was launched from.
    """
    path = Path(repo) / "scripts" / "bump-changed-releases.py"
    spec = importlib.util.spec_from_file_location("_bump_changed_releases", path)
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(Path(repo) / "igos-build"))
    spec.loader.exec_module(mod)
    return mod


def _at(repo, sha, path):
    """The file's text at that commit, None when the commit has no such file. A file that is
    there and cannot be shown ends the run: it is not a new one."""
    if not _git(repo, "ls-tree", "--name-only", sha, "--", path):
        return None
    return _git(repo, "show", f"{sha}:{path}")


def _data(text):
    return yaml.load(text or "{}", getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {}


def _what_enters_the_package(data, patches):
    """The recipe's keys that count, its patches as the builder takes them: file and checksum, in order."""
    kept = {key: value for key, value in data.items() if key not in NOT_IN_THE_PACKAGE}
    return {**kept, "patches": [(patch.file, patch.sha256 or None) for patch in patches]}


def _patches_named(yml_text, script, names):
    """Which of these files under build/patches the recipe names: in package.yml as data,
    in build.sh on a line that is not a comment."""
    data = _data(yml_text)
    entries = {e.get("file") if isinstance(e, dict) else e for e in data.get("patches") or []}
    entries |= {e.removeprefix(PATCHES) for e in data.get("sources_extra") or []}
    code = "\n".join(line for line in script.splitlines() if not line.lstrip().startswith("#"))
    return [name for name in names if name in entries or name in code]


def _exempt(repo, base, head, path):
    """NO-GATE honored the same way every other pre-push gate honors it: if any commit in
    the range that touched this file declares it, the file is exempt for this push."""
    log = _git(repo, "log", "--format=%B%x00", f"{base}..{head}", "--", path)
    return any(body.lstrip().startswith("NO-GATE:") or "\nNO-GATE:" in body
               for body in log.split("\x00"))


def check(repo, base, head, worktree):
    """Violations across base..head. `worktree` is a checkout AT head, used to parse
    recipes with the real parser (parse_template needs files on disk)."""
    bump = _load_bump_module(worktree)
    from parser import _parse_patches, parse_template  # noqa: E402  (resolved via igos-build on sys.path)

    changed = _git(repo, "diff", "--no-renames", "--name-only", "-z", f"{base}..{head}",
                   "--", "packages", PATCHES).split("\0")[:-1]
    patches = [path[len(PATCHES):] for path in changed if path.startswith(PATCHES)]
    beside = collections.defaultdict(list)
    for path in changed:
        if path.startswith("packages/") and path.count("/") > 2:
            beside["/".join(path.split("/")[:3])].append(path)

    violations = []
    for yml_path in sorted(Path(worktree).glob("packages/*/*/package.yml")):
        pkg_dir = yml_path.parent.relative_to(worktree).as_posix()
        yml_rel = f"{pkg_dir}/package.yml"
        yml_head = yml_path.read_text()
        build_sh = yml_path.with_name("build.sh")
        script = build_sh.read_text(errors="replace") if build_sh.is_file() else ""
        spoken_of = [name for name in patches if name in yml_head or name in script]
        if not beside[pkg_dir] and not spoken_of:
            continue

        try:
            pkg = parse_template(yml_path)
        except Exception as e:                       # noqa: BLE001
            # Fail CLOSED: a recipe this gate could not parse has been checked by
            # nothing, and reporting it as clean is exactly the silent pass the gate
            # exists to remove.
            violations.append(f"{pkg_dir}: refused — package.yml could not be parsed "
                              f"({e}); a recipe that cannot be read is never reported "
                              f"as in sync")
            continue

        yml_base = _at(repo, base, yml_rel)
        if yml_base is None:
            continue  # a new recipe: no machine has its package yet
        try:
            data = _data(yml_base)
            old_ver, old_rel = str(data["version"]), int(data["release"])
            old = _what_enters_the_package(data, _parse_patches(data.get("patches") or [], yml_rel))
        except Exception as e:                       # noqa: BLE001
            if not _exempt(repo, base, head, yml_rel):
                violations.append(f"{pkg_dir}: refused — package.yml cannot be read at the base "
                                  f"({type(e).__name__}: {' '.join(str(e).split())}); nothing can "
                                  f"say whether its version or release advanced. The commit that "
                                  f"mends it may say NO-GATE: <reason>")
            continue
        if pkg.version != old_ver or pkg.release > old_rel:
            continue

        tracked = bump._is_trackable(pkg)
        applied = [PATCHES + name for name in _patches_named(yml_head, script, spoken_of)]
        parts = []
        for path in beside[pkg_dir] + applied:
            if path == yml_rel:
                new = _what_enters_the_package(_data(yml_head), pkg.patches)
                keys = [key for key in sorted(old.keys() | new.keys()) if old.get(key) != new.get(key)]
                part = f"package.yml ({', '.join(keys)})" if keys else None
            elif path.startswith(PATCHES):
                part = path
            else:  # the machine reads the files in the directory of a package it tracks
                part = None if tracked else path[len(pkg_dir) + 1:]
            if part and not _exempt(repo, base, head, path):
                parts.append(part)
        if parts:
            more = f" and {len(parts) - 4} more" if len(parts) > 5 else ""
            violations.append(
                f"{pkg_dir}: {', '.join(parts[:4] if more else parts)}{more} changed but "
                f"(version,release) did not advance — version {old_ver!r}->{pkg.version!r}, "
                f"release {old_rel}->{pkg.release}.")
    return violations


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--base", required=True)
    ap.add_argument("--head", required=True)
    ap.add_argument("--worktree", required=True,
                    help="a checkout at --head used to parse recipes")
    args = ap.parse_args()
    violations = check(args.repo, args.base, args.head, args.worktree)
    if violations:
        print("pinned-recipe bump gate: FAIL")
        for v in violations:
            print(f"  {v}")
        print("  A package that bump-changed-releases.py names too gets its release from it. "
              "It does not see every change listed here: when it refuses the same push and "
              "points at another package, one that bundles the recipe, bumping that one "
              "leaves these as they are.")
        print("  Where it names nothing, hand-bump release: (and write the matching "
              "`# rNN:` note at the chain head in the same commit), or NO-GATE: <reason>.")
        return 1
    print("pinned-recipe bump gate: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
