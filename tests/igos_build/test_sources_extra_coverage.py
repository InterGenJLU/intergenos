#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Every tree file a build consumes must ride in its corresponding source.

The kernel taught the class (test_kernel_sources_extra.py): its published
source archive carried everything EXCEPT the config fragments that decide what
the kernel is. A 2026-08-11 survey of every build.sh found the same shape in
21 more recipes — payload members installed straight from the repository tree
(kernel lifecycle helpers, forge's trace library, openssh's unit file) and
build-behavior inputs that determine the built bytes without becoming payload
(the lib32 environment/cross/toolchain files).

This test is that survey, made standing. It walks every packages/*/*/build.sh,
extracts `/mnt/intergenos/<path>` references that resolve to real repository
paths, and fails when a recipe with a published source archive consumes one it
does not declare in `sources_extra:`. Without it, the next composed input is a
silent understatement of the published source — a re-survey is the only thing
that would catch it, and re-surveys do not happen on their own.

What is deliberately OUT of scope:
* Recipes with `source: []` — the documented skip class in
  scripts/build-source-archives.py: no source archive is published for them;
  their whole source lives in the public git tree.
* References under the recipe's OWN directory — build-source-archives.py
  carries the whole recipe directory, which the archive arm below holds it to.
* References under build/ (build outputs, not inputs) and paths that do not
  exist in the tree (a nonexistent build input fails the build loudly on its
  own; it cannot ship a silently understated archive). The patches a recipe
  DECLARES from build/patches/ are the exception, and the next tests hold them.

The archive itself is the second instrument. Every recipe with a published
archive is emitted by the real generator into a scratch directory, from
stand-in upstream tarballs (an empty file under each declared source's stored
name, its pin dropped: the pins are proven by the generator's own tests, and
this file measures only what the generator takes from the TREE), and each
archive's members are read back:

* build/patches declarations — every entry a recipe declares under
  `patches:`, as the tree's own parser (scripts/parse-package-yml-patches.py)
  reads it, rides in patches/ with its declared sha256; an archive is refused
  only for a declared patch the tree holds no copy of, and the refusal names it.
* recipe-local files — every file of the recipe directory the fingerprint
  counts as the recipe (igos-build/content_hash.py iter_tree_files) rides at
  its path with equal bytes, and no file the fingerprint skips as churn is one
  build.sh names.
"""
import hashlib
import importlib.util
import pathlib
import re
import tarfile
import tempfile

import pytest
import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
PACKAGES = REPO_ROOT / "packages"
GENERATOR = REPO_ROOT / "scripts/build-source-archives.py"
PATCH_PARSER = REPO_ROOT / "scripts/parse-package-yml-patches.py"

REF_RE = re.compile(r"/mnt/intergenos/([A-Za-z0-9._/@+-]+)")

# Prefixes that are never corresponding-source inputs: build outputs and the
# chroot-side staging areas the orchestrator owns.
IGNORED_PREFIXES = ("build/",)


def _iter_recipes():
    for tier_dir in sorted(PACKAGES.iterdir()):
        if not tier_dir.is_dir():
            continue
        for pkg_dir in sorted(tier_dir.iterdir()):
            if (pkg_dir / "package.yml").exists() and (pkg_dir / "build.sh").exists():
                yield pkg_dir


def _meta(pkg_dir):
    return yaml.safe_load((pkg_dir / "package.yml").read_text()) or {}


def _tree_refs(pkg_dir):
    """Repo-relative paths build.sh references under /mnt/intergenos/,
    comment lines excluded, resolved against the real tree."""
    refs = set()
    for raw in (pkg_dir / "build.sh").read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        # Drop an inline trailing comment; a path in prose is not a consumption.
        code = re.split(r"\s+#\s", raw, maxsplit=1)[0]
        for m in REF_RE.finditer(code):
            rel = m.group(1).rstrip("/.")
            if not rel or rel.startswith(IGNORED_PREFIXES):
                continue
            if (REPO_ROOT / rel).exists():
                refs.add(rel)
    return refs


def _covered(rel, declared, pkg_rel):
    if rel.startswith(pkg_rel + "/") or rel == pkg_rel:
        return True                     # recipe-local: travels with the recipe
    if rel in declared:
        return True                     # exact declaration
    if (REPO_ROOT / rel).is_dir():
        # A directory reference is covered when at least one declared entry
        # lives beneath it (per-member completeness is the consuming recipe's
        # own specific test to hold, as the kernel fragments do).
        return any(e.startswith(rel + "/") for e in declared)
    return False


def test_every_consumed_tree_path_is_declared():
    findings = []
    for pkg_dir in _iter_recipes():
        meta = _meta(pkg_dir)
        if not (meta.get("source") or []):
            continue                    # documented skip class: no archive published
        declared = set(meta.get("sources_extra") or [])
        pkg_rel = str(pkg_dir.relative_to(REPO_ROOT))
        for rel in sorted(_tree_refs(pkg_dir)):
            if not _covered(rel, declared, pkg_rel):
                findings.append(f"{pkg_rel}/build.sh consumes {rel!r} (undeclared)")
    assert not findings, (
        "Recipes consume repository-tree inputs their published source archive "
        "will not carry — declare each in the recipe's `sources_extra:` (or, for "
        "a genuine non-input, justify its exclusion in this test):\n  "
        + "\n  ".join(findings)
    )


def test_every_declared_sources_extra_path_exists_repo_wide():
    """The kernel-specific existence check, generalized: a typo'd declaration
    refuses the archive at publish time — the worst moment. Caught here."""
    missing = []
    for pkg_dir in _iter_recipes():
        for entry in (_meta(pkg_dir).get("sources_extra") or []):
            if any(c in entry for c in "*?["):
                missing.append(f"{pkg_dir.name}: glob in entry {entry!r}")
            elif not (REPO_ROOT / entry).exists():
                missing.append(f"{pkg_dir.name}: nonexistent entry {entry!r}")
    assert not missing, "\n".join(missing)


def test_the_scanner_sees_a_known_consumption():
    """Positive control: the instrument must find the kernel's fragment-dir
    reference — an empty scan result must mean coverage, never blindness."""
    kernel = PACKAGES / "core/linux-kernel"
    refs = _tree_refs(kernel)
    assert any(r.startswith("config/kernel") for r in refs), (
        f"scanner found no config/kernel reference in {kernel}/build.sh — "
        "the instrument is blind, every other pass in this file is void"
    )


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _declared_patches(pkg_dir):
    parser = _load("coverage_patch_parser", PATCH_PARSER)
    return [(str(e.get("file") or ""), str(e.get("sha256") or ""))
            for e in parser.parse_patches(str(pkg_dir / "package.yml"))]


@pytest.fixture(scope="module")
def archives():
    """{recipe: (status, message, {member path under the top directory: sha256})}
    for every recipe with a published archive, emitted by the real generator."""
    generator = _load("coverage_build_source_archives", GENERATOR)
    emitted = {}
    with tempfile.TemporaryDirectory() as td:
        sources = pathlib.Path(td) / "sources"
        sources.mkdir()
        for pkg_dir in _iter_recipes():
            meta = _meta(pkg_dir)
            if not (meta.get("source") or []):
                continue
            stand_in = dict(meta)
            stand_in["source"] = [
                {k: v for k, v in e.items() if k != "sha256"} if isinstance(e, dict) else e
                for e in meta["source"]
            ]
            for entry in stand_in["source"]:
                if isinstance(entry, dict) and "url" in entry \
                        and entry.get("redistributable", True) is not False:
                    (sources / generator.upstream_tarball_name(
                        entry, meta.get("name"), str(meta.get("version", "")))).touch()
            rel = pkg_dir.relative_to(REPO_ROOT).as_posix()
            out = pathlib.Path(td) / "out" / rel
            out.mkdir(parents=True)
            status, msg = generator.build_source_archive(
                pkg_dir, stand_in, sources, out, REPO_ROOT)
            members = {}
            if status == "ok":
                (archive,) = out.iterdir()
                with tarfile.open(archive, "r:gz") as tf:
                    for m in tf.getmembers():
                        if m.isfile():
                            members[m.name.split("/", 1)[1]] = hashlib.sha256(
                                tf.extractfile(m).read()).hexdigest()
            emitted[rel] = (status, msg, members)
    return emitted


def _untracked(pkg_dir, fname):
    """True when the tree holds no copy of a declared patch."""
    return not ((REPO_ROOT / "build/patches" / fname).is_file()
                or (pkg_dir / "patches" / fname).is_file())


def test_every_declared_patch_rides_in_the_archive(archives):
    """build/patches declarations: each declared entry is in patches/ with the
    bytes its declaration pins — or, when the tree holds no copy at all, the
    archive is refused and the refusal names the file."""
    findings = []
    checked = 0
    for rel, (status, msg, members) in sorted(archives.items()):
        pkg_dir = REPO_ROOT / rel
        for fname, pin in _declared_patches(pkg_dir):
            checked += 1
            if status != "ok":
                if not (_untracked(pkg_dir, fname) and fname in msg):
                    findings.append(f"{rel}: refused, and not for {fname}: {msg}")
                continue
            carried = members.get(f"patches/{fname}")
            if carried != pin:
                findings.append(f"{rel}: {fname} "
                                + ("is absent" if carried is None else f"carries {carried}, pinned {pin}"))
    assert checked, "no declared patch was checked: the instrument is blind"
    assert not findings, (
        "Recipes apply declared patches their published source archive does not "
        "carry as declared:\n  " + "\n  ".join(findings))


def test_only_a_patch_the_tree_lacks_refuses_an_archive(archives):
    """Every archive is emitted except one whose declared patch has no tracked
    copy; a refusal for any other reason is a defect of the generator or the tree."""
    unexpected = []
    for rel, (status, msg, _) in sorted(archives.items()):
        if status == "ok":
            continue
        pkg_dir = REPO_ROOT / rel
        lacking = [f for f, _ in _declared_patches(pkg_dir) if _untracked(pkg_dir, f)]
        if not lacking:
            unexpected.append(f"{rel}: {status}: {msg}")
    assert not unexpected, "\n".join(unexpected)


def test_every_recipe_file_rides_in_the_archive(archives):
    """Recipe-local files: the whole directory, each file at its path, equal bytes."""
    content_hash = _load("coverage_content_hash", REPO_ROOT / "igos-build/content_hash.py")
    findings = []
    checked = 0
    for rel, (status, msg, members) in sorted(archives.items()):
        if status != "ok":
            continue                    # accounted for by the declared-patch arms
        pkg_dir = REPO_ROOT / rel
        for name, path in content_hash.iter_tree_files(pkg_dir):
            checked += 1
            if members.get(pathlib.Path(name).as_posix()) != _sha256(path):
                findings.append(f"{rel}/{name}")
        build_sh = (pkg_dir / "build.sh").read_text() if (pkg_dir / "build.sh").is_file() else ""
        carried = {name for name, _ in content_hash.iter_tree_files(pkg_dir)}
        for path in sorted(p for p in pkg_dir.rglob("*") if p.is_file()):
            name = path.relative_to(pkg_dir).as_posix()
            if name not in carried and path.name in build_sh:
                findings.append(f"{rel}/{name} (skipped as churn, yet build.sh names it)")
    assert checked, "no recipe file was checked: the instrument is blind"
    assert not findings, (
        "Recipe files the published source archive does not carry as the tree "
        "holds them:\n  " + "\n  ".join(findings))
