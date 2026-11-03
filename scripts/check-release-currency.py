#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
r"""check-release-currency.py — no public text still states the previous release's facts.

WHY. A release moves its name, the kernel and whichever package versions it
carries, and the texts that state those facts are edited by hand. A sentence
missed there tells the reader to download the previous image or names a kernel
the release does not run, and nothing in the build notices. This gate derives
the facts of both releases from the tree and refuses a public text that still
carries the old ones.

THE CURRENT FACTS come from the tree, never from an argument:
  release   packages/core/intergenos-base-files/files/etc/igos-release, the one
            declaration the build reads (scripts/check-release-identity.py)
  kernel    version and release of packages/core/linux-kernel/package.yml; the
            build names the kernel <version>-igos-<release> (its build.sh)
  packages  name and version of every packages/<tier>/<name>/package.yml

THE PREDECESSOR FACTS are the same fields read by git at the previous release's
tag: the newest R<nnn>[.<n>] tag strictly older than the declared release. A
tree still declaring a release that is already tagged is scanned against the
tag before that one, and the total VERDICT line says so. The tag's README also
gives the previous image's facts: every 64-hex string, and the GiB size on a
line that holds one. The tree holds no record of the new image, so these are
only refused, and a hit is answered with "the new image's hash" or "size".

WHAT COUNTS AS A HIT, for the first three only where the fact differs between
the two releases:
  release   the name in either case, as in R001.4 or intergenos-r001.4.iso
  kernel    the old version alone, or the old <version>-igos-<release>
  packages  the recipe's name followed on the same line by its old version.
            A version alone is not a fact (1.2.0 names nothing), so an old
            version written under another spelling of the name is not seen.
  image     the old hash, or the old size followed by GiB

WHAT IS SCANNED: README.md and the other root *.md, docs/**/*.md, and when
given, every *.md under --wiki and every *.html under --site.

THE ALLOW-LIST (docs/release-currency-allow.txt, or --allow) holds the
statements that stay true after the release moves, such as a dated advisory or
a past section of the changelog. One entry per line:
  <file> | <regular expression> | <reason>
<file> is exact and relative to its root, with a wiki: or site: prefix for the
two optional roots; a trailing slash names a directory of dated records and
everything under it. A match of the expression must cover the hit, so an entry
for one dated sentence does not excuse a stale statement beside it on the same
line. A line with no reason, a pattern that does not compile, or a path that
does not exist in the tree stops the gate. A size the new image happens to share
takes an entry whose match covers the size alone and looks around it for the new
hash or release, so the entry lapses with that release:
  README.md | 9\.8 GiB(?= · sha256 .<new hash>) | the new image measures the same

Usage:
  scripts/check-release-currency.py <tree> [--wiki <dir>] [--site <dir>] [--allow <file>]

Exit codes:
  0  no public text carries a predecessor fact outside the allow-list
  1  at least one RED: file:line, the old value and the current one are printed
  2  usage error, or an input is absent or unreadable: no release tags to
     compare against, a malformed allow-list, a scan root that does not exist,
     a previous README that gives no image hash or size, or an instrument
     control that did not detect its known sample
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent

RELEASE_FILE = "packages/core/intergenos-base-files/files/etc/igos-release"
KERNEL_RECIPE = "packages/core/linux-kernel/package.yml"
DEFAULT_ALLOW = "docs/release-currency-allow.txt"
RECIPE_PATH_RE = re.compile(r"^packages/[^/]+/[^/]+/package\.yml$")
TOP_LEVEL = {key: re.compile(rf"^{key}:[ \t]*['\"]?([^'\"\s#]+)", re.M) for key in ("name", "version", "release")}
HASH_RE = re.compile(r"(?<![0-9A-Fa-f])[0-9a-f]{64}(?![0-9A-Fa-f])")
SIZE_RE = re.compile(r"(?<![0-9.])([0-9]+(?:\.[0-9]+)?)\s*GiB\b")
SHOWN = 150


class Refusal(Exception):
    """An input the gate cannot honestly answer without (exit 2)."""


def _identity_gate():
    spec = importlib.util.spec_from_file_location("check_release_identity", _HERE / "check-release-identity.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def git(tree: Path, *args: str, stdin: bytes | None = None) -> bytes:
    # A caller's hook environment must not redirect this read to another repository.
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    r = subprocess.run(["git", "-C", str(tree), *args], capture_output=True, input=stdin, env=env)
    if r.returncode != 0:
        raise Refusal(f"git {' '.join(args)} failed in {tree}: {r.stderr.decode('utf-8', 'replace').strip()}")
    return r.stdout


def release_key(name: str) -> tuple[int, int]:
    """R001 < R001.1 < R001.2 < R002: the release order, never the text order."""
    major, _, point = name[1:].partition(".")
    return int(major), int(point) if point else 0


def read_recipe(text: str, where: str) -> tuple[str, str, str]:
    """The name, version and release a recipe states as top-level keys."""
    found = []
    for key, pattern in TOP_LEVEL.items():
        m = pattern.search(text)
        if not m:
            raise Refusal(f"{where}: no top-level {key}:")
        found.append(m.group(1))
    return found[0], found[1], found[2]


def current_recipes(tree: Path) -> dict[str, tuple[str, str]]:
    recipes = {}
    for path in sorted((tree / "packages").glob("*/*/package.yml")):
        name, version, release = read_recipe(path.read_text(encoding="utf-8", errors="replace"), str(path))
        recipes[name] = (version, release)
    if not recipes:
        raise Refusal(f"no recipes under {tree / 'packages'}")
    return recipes


def recipes_at(tree: Path, ref: str) -> dict[str, tuple[str, str]]:
    listing = git(tree, "ls-tree", "-r", "--name-only", ref, "--", "packages").decode("utf-8", "replace").splitlines()
    paths = [p for p in listing if RECIPE_PATH_RE.match(p)]
    if not paths:
        raise Refusal(f"no recipes in the tree at {ref}")
    out = git(tree, "cat-file", "--batch", stdin="".join(f"{ref}:{p}\n" for p in paths).encode("utf-8"))
    recipes, pos = {}, 0
    for path in paths:
        eol = out.index(b"\n", pos)
        size = int(out[pos:eol].split()[2])
        text = out[eol + 1:eol + 1 + size].decode("utf-8", "replace")
        pos = eol + 1 + size + 1
        name, version, release = read_recipe(text, f"{ref}:{path}")
        recipes[name] = (version, release)
    return recipes


def predecessor_of(tree: Path, declared: str, grammar: re.Pattern) -> tuple[str, list[str]]:
    """The newest release tag strictly older than `declared`, and the tags at or past it."""
    tags = [t for t in git(tree, "tag", "--list").decode("utf-8", "replace").split() if grammar.match(t)]
    if not tags:
        raise Refusal("no release tags in this clone: fetch the tags, this gate compares against the previous release")
    older = sorted((t for t in tags if release_key(t) < release_key(declared)), key=release_key)
    if not older:
        raise Refusal(f"no release tag is older than the declared {declared}: there is no predecessor to compare against")
    return older[-1], sorted((t for t in tags if release_key(t) >= release_key(declared)), key=release_key)


def version_pattern(version: str) -> str:
    return rf"(?<![0-9.]){re.escape(version)}(?!\.?[0-9])"


class Fact:
    def __init__(self, kind: str, old: str, new: str, pattern: str, flags: int = 0):
        self.kind, self.old, self.new = kind, old, new
        self.pattern = re.compile(pattern, flags)

    def current_for(self, matched: str) -> str:
        """The current value, in the case the text wrote: r001.4 is answered with r001.5."""
        return self.new.lower() if matched.islower() and self.kind == "release" else self.new


def image_facts(readme: str, previous: str) -> list[Fact]:
    """The previous image's hash strings and size, from its README: the size is the one on a hash's line."""
    hashes, sizes = [], []
    for line in readme.split("\n"):
        found = HASH_RE.findall(line)
        hashes += [h for h in found if h not in hashes]
        if found:
            sizes += [n for n in SIZE_RE.findall(line) if n not in sizes]
    if not hashes:
        raise Refusal(f"{previous}:README.md gives no image hash to compare against")
    if not sizes:
        raise Refusal(f"{previous}:README.md gives no image size on a line with its hash")
    return ([Fact("image hash", h, "the new image's hash", rf"(?<![0-9A-Fa-f]){h}(?![0-9A-Fa-f])", re.I) for h in hashes]
            + [Fact("image size", f"{n} GiB", "the new image's size", rf"(?<![0-9.]){re.escape(n)}\s*GiB\b") for n in sizes])


def derive_facts(tree: Path, declared: str, previous: str) -> list[Fact]:
    """Every predecessor fact that differs from the tree, most specific first."""
    kernel = "linux-kernel"
    new, old = current_recipes(tree), recipes_at(tree, previous)
    if kernel not in new or kernel not in old:
        raise Refusal(f"no {kernel} recipe ({KERNEL_RECIPE}) in the tree or at {previous}")
    facts = [Fact("release", previous, declared, rf"(?<![A-Za-z0-9.]){re.escape(previous)}(?!\.?[0-9])", re.I)]
    old_full, new_full = (f"{v}-igos-{r}" for v, r in (old[kernel], new[kernel]))
    if old_full != new_full:
        facts.append(Fact("kernel", old_full, new_full, rf"(?<![0-9.]){re.escape(old_full)}(?![0-9])"))
    if old[kernel][0] != new[kernel][0]:
        facts.append(Fact("kernel", old[kernel][0], new[kernel][0], version_pattern(old[kernel][0])))
    for name in sorted(old):
        was = old[name][0]
        if name == kernel or was == old[kernel][0]:
            continue                # the kernel's version is scanned alone, above
        now = new[name][0] if name in new else "no recipe"
        if was != now:
            facts.append(Fact(f"package {name}", was, now,
                              rf"(?<![A-Za-z0-9_-]){re.escape(name)}(?![A-Za-z0-9_]|-[A-Za-z]).{{0,40}}?{version_pattern(was)}",
                              re.I))
    return facts + image_facts(git(tree, "show", f"{previous}:README.md").decode("utf-8", "replace"), previous)


def read_allow(path: Path, tree: Path) -> list[tuple[str, re.Pattern, str, int]]:
    if not path.is_file():
        raise Refusal(f"the allow-list {path} is absent")
    entries = []
    for number, raw in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        head = line.split(" | ", 1)
        rest = head[1].rsplit(" | ", 1) if len(head) == 2 else []
        if len(rest) != 2 or not head[0].strip() or not rest[1].strip():
            raise Refusal(f"{path}:{number}: an entry is <file> | <pattern> | <reason>, all three present: {line}")
        file, (pattern, reason) = head[0].strip(), rest
        try:
            compiled = re.compile(pattern.strip())
        except re.error as err:
            raise Refusal(f"{path}:{number}: the pattern does not compile: {err}") from err
        exists = (tree / file).is_dir() if file.endswith("/") else (tree / file).is_file()
        if ":" not in file and not exists:
            raise Refusal(f"{path}:{number}: {file} is not in the tree; a moved document moves its entry")
        entries.append((file, compiled, reason.strip(), number))
    return entries


def public_texts(tree: Path, wiki: str | None, site: str | None) -> list[tuple[str, Path]]:
    readme = tree / "README.md"
    if not readme.is_file():
        raise Refusal(f"{readme} is absent: this is not a source tree")
    texts = [(p.relative_to(tree).as_posix(), p) for p in sorted(tree.glob("*.md"))]
    texts += [(p.relative_to(tree).as_posix(), p) for p in sorted((tree / "docs").rglob("*.md")) if p.is_file()]
    for label, root, suffix in (("wiki", wiki, "*.md"), ("site", site, "*.html")):
        if root is None:
            continue
        base = Path(root).resolve()
        if not base.is_dir():
            raise Refusal(f"--{label} {root} is not a directory")
        found = [p for p in sorted(base.rglob(suffix))
                 if p.is_file() and ".git" not in p.relative_to(base).parts]
        if not found:
            raise Refusal(f"--{label} {root} holds no {suffix}: the scan would certify nothing")
        texts += [(f"{label}:{p.relative_to(base).as_posix()}", p) for p in found]
    return texts


def run_controls(tree: Path, facts: list[Fact], previous: str) -> list[str]:
    """Each pattern must detect its known sample before a zero from it means anything."""
    lines, kernel = [], "linux-kernel"
    readme = git(tree, "show", f"{previous}:README.md").decode("utf-8", "replace")
    for fact in facts:
        if fact.kind == "release":
            count = len(fact.pattern.findall(readme))
            if not count:
                raise Refusal(f"control: the release pattern found nothing in {previous}:README.md")
            if fact.pattern.search(fact.new) or fact.pattern.search(f"{fact.old}0"):
                raise Refusal(f"control: the release pattern for {fact.old} also matches {fact.new} or {fact.old}0")
            lines.append(f"CONTROL release {fact.old}: {count} in {previous}:README.md, not {fact.new}, not {fact.old}0")
        elif fact.kind == "kernel":
            if not fact.pattern.search(f"linux-{fact.old}.tar.xz") or fact.pattern.search(f"{fact.old}1"):
                raise Refusal(f"control: the kernel pattern for {fact.old} missed its sample or matched a longer version")
            lines.append(f"CONTROL kernel {fact.old}: found in linux-{fact.old}.tar.xz, not {fact.old}1")
        elif fact.kind == "image hash":
            if (not fact.pattern.search(f"sha256 `{fact.old}`") or fact.pattern.search(f"{fact.old}0")
                    or fact.pattern.search(f"0{fact.old}")):
                raise Refusal(f"control: the pattern for the image hash {fact.old} missed its sample or matched a longer string")
            lines.append(f"CONTROL image hash {fact.old}: read from {previous}:README.md, not inside a longer string")
        elif fact.kind == "image size":
            number = fact.old.split()[0]
            if (not fact.pattern.search(f"about {fact.old}, so") or fact.pattern.search(f"1{fact.old}")
                    or fact.pattern.search(f"{number}5 GiB")):
                raise Refusal(f"control: the pattern for the image size {fact.old} missed its sample or matched a longer number")
            lines.append(f"CONTROL image size {fact.old}: read from {previous}:README.md, not 1{fact.old}, not {number}5 GiB")
        else:
            name = fact.kind.split(" ", 1)[1]
            if not fact.pattern.search(f"### {name} ({fact.old})") or fact.pattern.search(f"### {name}x ({fact.old})"):
                raise Refusal(f"control: the pattern for {name} {fact.old} missed its sample or matched another name")
    packages = sum(f.kind.startswith("package") for f in facts)
    lines.append(f"CONTROL packages: {packages} name-and-version patterns each found their sample")
    return lines


def covering_entry(allow: list, label: str, line: str, start: int, end: int):
    """The first entry for this file with a match that covers the hit's span."""
    for entry in allow:
        names_this_file = label.startswith(entry[0]) if entry[0].endswith("/") else label == entry[0]
        if names_this_file and any(m.start() <= start and end <= m.end() for m in entry[1].finditer(line)):
            return entry
    return None


def scan(texts: list[tuple[str, Path]], facts: list[Fact], allow: list):
    """Per file, one row per line, fact and outcome: (line number, fact, matched text, entry or None, line)."""
    rows = []
    for label, path in texts:
        file_rows = []
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").split("\n"), 1):
            remaining = line
            for fact in facts:
                outcomes = {}
                for m in list(fact.pattern.finditer(remaining)):
                    # A span is one fact's: the kernel's full name is not also its bare version.
                    remaining = remaining[:m.start()] + "\0" * (m.end() - m.start()) + remaining[m.end():]
                    outcomes.setdefault(covering_entry(allow, label, line, m.start(), m.end()), m.group(0))
                file_rows += [(number, fact, matched, entry, line) for entry, matched in outcomes.items()]
        rows.append((label, file_rows))
    return rows


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Refuse a public text that still carries the previous release's facts.")
    ap.add_argument("tree")
    ap.add_argument("--wiki", help="a wiki source directory: its *.md are scanned too")
    ap.add_argument("--site", help="a site directory: its *.html are scanned too")
    ap.add_argument("--allow", help=f"the allow-list (default <tree>/{DEFAULT_ALLOW})")
    args = ap.parse_args(argv)
    tree = Path(args.tree).resolve()
    try:
        identity = _identity_gate()
        etc = tree / Path(RELEASE_FILE).parent
        if not (etc / "igos-release").is_file():
            raise Refusal(f"{RELEASE_FILE} is absent from {tree}")
        declared, bad = identity.read_declared(etc)
        if declared is None:
            raise Refusal("; ".join(str(b) for b in bad))
        sha = git(tree, "rev-parse", "--short=9", "HEAD").decode().strip()
        changed = len(git(tree, "status", "--porcelain").splitlines())
        sha += f" with {changed} uncommitted paths" if changed else ""
        previous, at_or_past = predecessor_of(tree, declared, identity.RELEASE_RE)
        facts = derive_facts(tree, declared, previous)
        allow = read_allow(Path(args.allow) if args.allow else tree / DEFAULT_ALLOW, tree)
        texts = public_texts(tree, args.wiki, args.site)
        controls = run_controls(tree, facts, previous)
        scanned = scan(texts, facts, allow)
    except (Refusal, OSError, ValueError) as err:
        print(f"VERDICT: REFUSED — {err}")
        return 2

    identity_note = f"declared {declared} ({RELEASE_FILE}), scanned against {previous}"
    if declared in at_or_past:
        past = git(tree, "rev-list", "--count", f"{declared}..HEAD").decode().strip()
        identity_note += f"; {declared} is already tagged and this tree is {past} commits past it, so {previous} is its predecessor"
    print(f"tree {tree} at {sha}: {identity_note}")
    for fact in facts:
        print(f"FACT {fact.kind}: {fact.old} -> {fact.new}")
    for line in controls:
        print(line)

    used, red, allowed = set(), 0, 0
    verdicts = []
    for label, file_rows in scanned:
        file_red = 0
        for number, fact, matched, entry, line in file_rows:
            if entry is None:
                file_red += 1
                print(f"RED     {label}:{number} {fact.kind}: {matched} -> {fact.current_for(matched)} | {line.strip()[:SHOWN]}")
            else:
                allowed += 1
                used.add(entry[3])
                print(f"ALLOWED {label}:{number} {fact.kind}: {matched} ({entry[2]})")
        red += file_red
        file_allowed = len(file_rows) - file_red
        verdicts.append(f"VERDICT {label}: {'RED' if file_red else 'GREEN'} — {file_red} red, {file_allowed} allowed")
    print("\n".join(verdicts))
    for entry in allow:
        if entry[3] not in used:
            print(f"NOTE allow-list entry not used by this run: {entry[0]} ({entry[1].pattern})")
    print(f"VERDICT: {'RED' if red else 'GREEN'} — {red} red, {allowed} allowed, over {len(texts)} files at {sha}; {identity_note}")
    return 1 if red else 0


if __name__ == "__main__":
    sys.exit(main())
