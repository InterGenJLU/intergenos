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
extracts the repository paths it reads — written `/mnt/intergenos/<path>` or
through `${IGOS_SOURCE_ROOT:-/mnt/intergenos}/<path>`, which is the same read —
and the file names it reads from the build's /sources through IGOS_PATCHES or
IGOS_SOURCES, and fails when a recipe's published source archive does not carry
one. Without it, the next composed input is a silent understatement of the
published source — a re-survey is the only thing that would catch it, and
re-surveys do not happen on their own.

What is deliberately OUT of scope:
* Recipes with `source: []` — the documented skip class in
  scripts/build-source-archives.py: no source archive is published for them;
  their whole source lives in the public git tree.
* References under the recipe's OWN directory — build-source-archives.py
  carries the whole recipe directory, which the archive arm below holds it to.
* References under build/ (build outputs, not inputs) and paths that do not
  exist in the tree (a nonexistent build input fails the build loudly on its
  own; it cannot ship a silently understated archive). The patches build/
  holds that a recipe DECLARES, or that build.sh reads from /sources, are the
  exception, and the archive arms hold them.
* The bytes of a /sources input only the download cache holds (a generated
  vendor tarball, say): no tree copy exists to measure here, so the archive
  arm below holds the generator to a stand-in under each such name, and the
  real bytes are the publish's to carry (the generator refuses an absent one).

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
* the IGOS_SOURCE_ROOT form and the /sources reads — every tree file build.sh
  reads outside the recipe directory rides at extras/<its path>, a tree
  directory it reads holds at least the declared files of it there, and every
  tracked build/patches/ file it reads from /sources without declaring it rides
  in patches/, each with equal bytes.
* the cache-side inputs — every `build_artifacts:` entry and every file
  build.sh reads from /sources that no source: or patches: entry declares and
  the tree does not hold rides beside the upstream tarballs, a stand-in under
  its name here, with a .sha256 member naming the stand-in's hash; every
  /sources read whose name still holds a variable (a loop over companion
  tarballs, say) is named in UNRESOLVED_SOURCES_READS with what it resolves
  to, so a new one fails here until someone reads it.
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

# The root prefixes are the source-tree coverage gate's
# (scripts/check-source-tree-coverage.py _ROOT_PREFIX).
REF_RE = re.compile(
    r"(?:/mnt/intergenos|\$\{IGOS_SOURCE_ROOT:-/mnt/intergenos\}"
    r"|\$\{IGOS_SOURCE_ROOT\}|\$IGOS_SOURCE_ROOT)/([A-Za-z0-9._/@+-]+)")
SOURCES_RE = re.compile(
    r"(?:\$IGOS_PATCHES|\$\{IGOS_PATCHES(?::-[^}]*)?\}"
    r"|\$IGOS_SOURCES(?:_DIR)?|\$\{IGOS_SOURCES(?:_DIR)?(?::-[^}]*)?\}"
    r"|(?<![\w$/.-])/sources)\"?/([A-Za-z0-9._+@${}-]+)")

# Prefixes that are never corresponding-source inputs: build outputs and the
# chroot-side staging areas the orchestrator owns.
IGNORED_PREFIXES = ("build/",)

# The /sources reads whose file name build.sh composes from a variable, so no
# scan can resolve it: each was read in its build.sh and resolves to entries the
# recipe declares under `source:`, which the archive carries as declared inputs.
_DECLARED = "resolves to declared source: entries"
UNRESOLVED_SOURCES_READS = {
    ("packages/ai/triton", "${a}.tar.xz"): f"the loop's three cuda_* archives; {_DECLARED}",
    ("packages/base/neovim", "${staged}"): f"the dependency map's tarballs; {_DECLARED}",
    ("packages/compute/llama-cpp-cuda", "${CUDA_RUN}"):
        f"the CUDA runfile, {_DECLARED} (redistributable: false, withheld and stated)",
    ("packages/compute/rocprofiler-sdk", "${tarball}.tar.gz"): f"the loop's eight submodule tarballs; {_DECLARED}",
    ("packages/core/cryptsetup-static", "${tarball}"): f"_extract_secondary's arguments; {_DECLARED}",
    ("packages/core/fido2-tools-static", "${tarball}"): f"_extract_secondary's arguments; {_DECLARED}",
    ("packages/core/linux-kernel", "${_file}"):
        "the patches that package.yml declares; each lies in build/patches and stands in source_tree",
    ("packages/core/linux-kernel", "linux-${pkg_ver}.tar.xz"):
        f"pkg_ver is set to ${{PKG_VERSION}} in build.sh; {_DECLARED}",
    ("packages/core/linux-kernel-pass2", "${_file}"):
        "the patches that package.yml declares; each lies in build/patches and stands in source_tree",
    ("packages/core/linux-kernel-pass2", "linux-${pkg_ver}.tar.xz"):
        f"pkg_ver is set to ${{PKG_VERSION}} in build.sh; {_DECLARED}",
    ("packages/core/tpm2-tools-static", "${tarball}"): f"_extract_secondary's arguments; {_DECLARED}",
    ("packages/extra/docker", "tini-${TINI_COMMIT}.tar.gz"): f"TINI_COMMIT is set in build.sh; {_DECLARED}",
    ("packages/extra/dxvk", "${tarball}"): f"the SUBMODULES table's tarballs; {_DECLARED}",
    ("packages/extra/edk2-ovmf", "$tarball"): f"extract_into's arguments; {_DECLARED}",
    ("packages/extra/ghc", "${pkg}-${ver}.tar.gz"): f"the _BOOT_DEPS tarballs; {_DECLARED}",
    ("packages/extra/ghc", "${pkg}.cabal"): f"the _BOOT_DEPS revised .cabal files; {_DECLARED}",
    ("packages/extra/handbrake", "${tarball}"): f"the CONTRIB_TARBALLS list; {_DECLARED}",
    ("packages/extra/lib32-nvidia", "${RUN_FILE}"): f"the NVIDIA .run, source[1]; {_DECLARED}",
    ("packages/extra/libreoffice", "$f"): f"the three companion tarballs; {_DECLARED}",
    ("packages/extra/nvidia", "${RUN_FILE}"): f"the NVIDIA .run, source[1]; {_DECLARED}",
    ("packages/extra/vkd3d-proton", "${tarball}"): f"the SUBMODULES table's tarballs; {_DECLARED}",
}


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


def _sources_reads(pkg_dir):
    """File names build.sh reads from /sources, comment lines excluded, the
    recipe's version substituted for the version variables build.sh files use."""
    version = str(_meta(pkg_dir).get("version", ""))
    names = set()
    for raw in (pkg_dir / "build.sh").read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        code = re.split(r"\s+#\s", raw, maxsplit=1)[0]
        for m in SOURCES_RE.finditer(code):
            name = m.group(1)
            for var in ("${PKG_VERSION}", "$PKG_VERSION", "${version}"):
                name = name.replace(var, version)
            names.add(name.rstrip("."))
    return names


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
    shell = PACKAGES / "desktop/gnome-shell"
    assert "assets/intergen-shell-theme/gnome-shell/greeter-background.png" in _tree_refs(shell), (
        "scanner does not see the ${IGOS_SOURCE_ROOT:-/mnt/intergenos}/ form in "
        f"{shell}/build.sh"
    )
    assert "bzip2-1.0.8-install_docs-1.patch" in _sources_reads(PACKAGES / "core/bzip2"), (
        "scanner does not see a $IGOS_PATCHES/ read in packages/core/bzip2/build.sh"
    )
    caddy = PACKAGES / "extra/caddy"
    assert f"caddy-{_meta(caddy)['version']}-vendor.tar.xz" in _cache_side(caddy, _meta(caddy)), (
        "scanner does not see caddy's vendor tarball read from /sources")
    bat = PACKAGES / "base/bat"
    assert f"bat-{_meta(bat)['version']}-vendor.tar.xz" in _cache_side(bat, _meta(bat)), (
        "scanner does not see bat's build_artifacts: entry")
    assert "libreoffice-externals" in _cache_side(
        PACKAGES / "extra/libreoffice", _meta(PACKAGES / "extra/libreoffice")), (
        "scanner does not see libreoffice's externals directory read from /sources")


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


def _source_names(meta):
    generator = _load("coverage_names_build_source_archives", GENERATOR)
    return {generator.upstream_tarball_name(e, meta.get("name"), str(meta.get("version", "")))
            for e in meta.get("source") or [] if isinstance(e, dict) and "url" in e}


def _cache_side(pkg_dir, meta):
    """The inputs a recipe's build reads from /sources that no source: or
    patches: entry declares and the tree does not hold: every build_artifacts:
    entry and every resolved /sources read of such a file."""
    name, version = str(meta.get("name")), str(meta.get("version", ""))
    taken = _source_names(meta) | {f for f, _ in _declared_patches(pkg_dir)}
    names = {str(e.get("name")).replace("${name}", name).replace("${version}", version)
             for e in meta.get("build_artifacts") or [] if isinstance(e, dict)}
    names |= {n for n in _sources_reads(pkg_dir)
              if "$" not in n and not (REPO_ROOT / "build/patches" / n).is_file()}
    return names - taken


def _stand_in(rel, fname):
    return f"cache-side stand-in {rel} {fname}\n".encode()


@pytest.fixture(scope="module")
def archives():
    """{recipe: (status, message, {member path under the top directory: sha256})}
    for every recipe with a published archive, emitted by the real generator."""
    generator = _load("coverage_build_source_archives", GENERATOR)
    emitted = {}
    with tempfile.TemporaryDirectory() as td:
        for pkg_dir in _iter_recipes():
            meta = _meta(pkg_dir)
            if not (meta.get("source") or []):
                continue
            rel = pkg_dir.relative_to(REPO_ROOT).as_posix()
            # A sources directory of the recipe's own, so a stand-in one recipe
            # needs never serves another's.
            sources = pathlib.Path(td) / "sources" / rel
            sources.mkdir(parents=True)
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
            for fname in _cache_side(pkg_dir, meta):
                (sources / fname).write_bytes(_stand_in(rel, fname))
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


def test_every_tree_file_build_sh_reads_rides_in_the_archive(archives):
    """The IGOS_SOURCE_ROOT form and the /sources reads, held to the archive."""
    findings = []
    checked = 0
    for rel, (status, msg, members) in sorted(archives.items()):
        if status != "ok":
            continue
        pkg_dir = REPO_ROOT / rel
        for ref in sorted(_tree_refs(pkg_dir)):
            if ref == rel or ref.startswith(rel + "/"):
                continue                # the recipe directory arm holds these
            checked += 1
            path = REPO_ROOT / ref
            if path.is_file() and members.get(f"extras/{ref}") != _sha256(path):
                findings.append(f"{rel}/build.sh reads {ref}")
            elif path.is_dir() and not any(m.startswith(f"extras/{ref}/") for m in members):
                findings.append(f"{rel}/build.sh reads the directory {ref}")
        declared = {f for f, _ in _declared_patches(pkg_dir)}
        for name in sorted(_sources_reads(pkg_dir) - declared):
            tracked = REPO_ROOT / "build/patches" / name
            if "/" in name or not tracked.is_file():
                continue
            checked += 1
            if members.get(f"patches/{name}") != _sha256(tracked):
                findings.append(f"{rel}/build.sh applies build/patches/{name} from /sources")
    assert checked, "no build.sh read was checked: the instrument is blind"
    assert not findings, (
        "Tree files build.sh reads that its published source archive does not "
        "carry:\n  " + "\n  ".join(findings))


def test_every_cache_side_input_rides_in_the_archive(archives):
    """The build_artifacts: entries and the cache-side /sources reads: each
    beside the upstream tarballs with the bytes the sources directory holds,
    and a .sha256 member naming their hash."""
    findings = []
    checked = 0
    for rel, (status, msg, members) in sorted(archives.items()):
        if status != "ok":
            continue                    # accounted for by the declared-patch arms
        pkg_dir = REPO_ROOT / rel
        for fname in sorted(_cache_side(pkg_dir, _meta(pkg_dir))):
            checked += 1
            digest = hashlib.sha256(_stand_in(rel, fname)).hexdigest()
            if members.get(fname) != digest:
                findings.append(f"{rel}: {fname} is not carried")
            elif members.get(f"{fname}.sha256") != hashlib.sha256(
                    f"{digest}  {fname}\n".encode()).hexdigest():
                findings.append(f"{rel}: {fname}.sha256 does not name its hash")
    assert checked, "no cache-side input was checked: the instrument is blind"
    assert not findings, (
        "Inputs the build reads from /sources that its published source archive "
        "does not carry:\n  " + "\n  ".join(findings))


def test_every_sources_read_the_scan_cannot_resolve_is_classified():
    """A /sources read whose name still holds a variable is invisible to the
    archive arm, so each is named in UNRESOLVED_SOURCES_READS with what it
    resolves to: a new one fails here until it is read, and a row whose read
    is gone fails too, so the table never vouches for a read that is not there."""
    found = set()
    for pkg_dir in _iter_recipes():
        meta = _meta(pkg_dir)
        if not (meta.get("source") or []):
            continue
        rel = pkg_dir.relative_to(REPO_ROOT).as_posix()
        found |= {(rel, n) for n in _sources_reads(pkg_dir) if "$" in n}
    assert found, "no unresolved read was found: the instrument is blind"
    unclassified = sorted(found - set(UNRESOLVED_SOURCES_READS))
    stale = sorted(set(UNRESOLVED_SOURCES_READS) - found)
    assert not unclassified and not stale, (
        f"unclassified /sources reads (read each build.sh and name what it "
        f"resolves to): {unclassified}; rows with no such read: {stale}")
