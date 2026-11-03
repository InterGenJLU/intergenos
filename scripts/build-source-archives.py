#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""build-source-archives.py — Emit .igos.src.tar.gz source archives.

Delivers on the corresponding-source commitment in SOURCES.md §2 by
bundling every InterGenOS-built package's source artifacts into a
single archive named to match its binary counterpart:

    binary:  <name>-<version>-<release>.igos.tar.gz
    source:  <name>-<version>-<release>.igos.src.tar.gz

Per SOURCES.md §2 and the §3 layout, each source archive contains:
    1. EVERY declared upstream source (unmodified; each filename + sha256
       matches its entry in the package.yml source: list). A package that
       declares several inputs — a library plus the two companion tarballs it
       is built against, say — gets all of them, because the corresponding
       source of what was built is all of what it was built from. Bundling
       only the first entry would understate the build.
    2. A `<tarball>.sha256` hash file beside every bundled tarball
       (sha256sum -c compatible). The value emitted is VERIFIED at emission:
       the staged file is hashed and compared against the package.yml pin,
       and a mismatch refuses the archive — a hash file that disagrees with
       the bytes beside it is the lie this member exists to preclude.
       Pin-less inputs (`generated: true` first-party tarballs carry no pin)
       get the computed hash, so the archive stays self-verifying.
    2a. Every input the build reads from its sources directory that no
       `source:` or `patches:` entry declares, beside the upstream tarballs:
       each `build_artifacts:` entry (a dependency set vendored at release
       time, which the builder stages into /sources beside the tarballs) and
       each file or directory build.sh reads from /sources that the tree does
       not hold. No declaration pins them, so each carries the hash of the
       bytes taken from the sources directory in `<input>.sha256`; for a
       directory that member lists every file in it, sha256sum -c compatible,
       from the archive's top directory. An absent one refuses the archive,
       named: the build read it, so an archive without it is short an input.
    3. Every patch the InterGenOS build applies, under patches/: each entry
       package.yml declares under `patches:` — read by the tree's own patch
       parser, taken from build/patches/ or the recipe's own patches/, and
       VERIFIED against its declared sha256 (an absent or mismatched patch
       refuses the archive) — and the recipe's own patches/ directory
    4. The build script (packages/<t>/<p>/build.sh)
    5. The package metadata (packages/<t>/<p>/package.yml), and with it the
       rest of the recipe directory: every file the fingerprint counts as the
       recipe (igos-build/content_hash.py) — the units, configs and helpers
       build.sh reads and the files/ overlay the builder deploys — at its
       path in the directory
    6. Any sidecar artifacts the build composes into the final binary,
       listed via the optional `sources_extra:` field in package.yml
       (e.g., config/kernel/fragments/*.config for the kernel package), and
       every tree file build.sh reads outside the recipe directory, through
       /mnt/intergenos/ or IGOS_SOURCE_ROOT, at extras/<its tree path>
    7. README.SOURCES — the build-reproduction instructions SOURCES.md §3
       promises, rendered per-archive from the template below.

Packages with no upstream source (intergenos-keyring, intergenos-legal,
etc. with `source: []`) are skipped — they have no upstream corresponding
source obligation; their build.sh + package.yml are already in the
shipped repository's git tree.

NON-REDISTRIBUTABLE INPUTS. A source entry may declare
`redistributable: false` (parser.py Source.redistributable). Such an input
is fetched and used to build, but its bytes are never placed in a source
archive — republishing them is exactly what we have no right to do. This
generator refuses to bundle one and writes NON-REDISTRIBUTABLE.txt in its
place, naming the file, the vendor URL it came from, and its sha256, so the
corresponding-source archive states plainly what is absent and where the
vendor publishes it. Writing that note is not optional: the omission is
always STATED, never silent, because an unstated hole in a
corresponding-source archive is worse than a stated one. First user: the
NVIDIA CUDA toolkit runfile that compute/llama-cpp-cuda compiles against
(nvcc is not redistributable).

Usage:
    scripts/build-source-archives.py
    scripts/build-source-archives.py --package openssl
    scripts/build-source-archives.py --output-dir /tmp/sources

Exit non-zero on any per-package failure that isn't a clean skip.
"""

import argparse
import gzip
import hashlib
import importlib.util
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

try:
    import yaml
except ImportError:
    print("ERROR: PyYAML required (pip install pyyaml)", file=sys.stderr)
    sys.exit(2)

# The tree's own reader of a recipe's `patches:` block: the one the chroot's
# apply_package_patches runs (scripts/pkg-functions.sh) and the declared-patch
# gate reads. Taking the declared list from anywhere else would let the archive
# and the build disagree about which patches exist.
_patch_parser_spec = importlib.util.spec_from_file_location(
    "igos_patch_parser", Path(__file__).with_name("parse-package-yml-patches.py"))
_patch_parser = importlib.util.module_from_spec(_patch_parser_spec)
_patch_parser_spec.loader.exec_module(_patch_parser)

# The tree's own definition of what a recipe directory holds: the files the
# skip-built fingerprint hashes for it (igos-build/content_hash.py), with the
# same exclusion of editor, test and bytecode churn. The archive carries exactly
# that set, so what the fingerprint says the recipe is and what the archive
# publishes as the recipe cannot drift apart.
_content_hash_spec = importlib.util.spec_from_file_location(
    "igos_content_hash",
    Path(__file__).resolve().parent.parent / "igos-build" / "content_hash.py")
_content_hash = importlib.util.module_from_spec(_content_hash_spec)
_content_hash_spec.loader.exec_module(_content_hash)

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

# The top-level members this generator writes itself, which no input may shadow.
_GENERATED_NAMES = frozenset({"README.SOURCES", "NON-REDISTRIBUTABLE.txt", "patches", "extras",
                              "build.sh", "package.yml"})

# The prefixes a build.sh reads the repository tree through: the set the
# source-tree coverage gate recognizes (scripts/check-source-tree-coverage.py
# _ROOT_PREFIX), because ${IGOS_SOURCE_ROOT:-/mnt/intergenos}/x is the same read
# as /mnt/intergenos/x.
_TREE_READ_RE = re.compile(
    r"(?:/mnt/intergenos|\$\{IGOS_SOURCE_ROOT:-/mnt/intergenos\}"
    r"|\$\{IGOS_SOURCE_ROOT\}|\$IGOS_SOURCE_ROOT)/([A-Za-z0-9._/@+-]+)")
# And the ones it reads the build's /sources through: IGOS_PATCHES and
# IGOS_SOURCES both name it (scripts/chroot-build-*.sh, igos-build/builder.py),
# and build-intergenos.sh fills it from build/sources/ and then build/patches/,
# so a name found under build/patches/ is the tracked file the build read. The
# variable may be quoted on its own ("${IGOS_SOURCES}"/name): the same read.
_SOURCES_READ_RE = re.compile(
    r"(?:\$IGOS_PATCHES|\$\{IGOS_PATCHES(?::-[^}]*)?\}"
    r"|\$IGOS_SOURCES(?:_DIR)?|\$\{IGOS_SOURCES(?:_DIR)?(?::-[^}]*)?\}"
    r"|(?<![\w$/.-])/sources)\"?/([A-Za-z0-9._+@${}-]+)")
_VERSION_VARS = ("${PKG_VERSION}", "$PKG_VERSION", "${version}")


def substitute_url(url: str, name: str, version: str) -> str:
    """Resolve the ${name} and ${version} placeholders used in package.yml."""
    return url.replace("${name}", name).replace("${version}", version)


def upstream_tarball_name(src_entry: dict, name: str, version: str) -> str:
    """Derive the upstream tarball filename from a source: list entry.

    Honors the optional `filename:` field (with ${name}/${version}
    substitution) — that is the canonical stored name the builder caches the
    download under (and verify-sources checks the sha against), e.g. a github
    archive URL ending in `v${version}.tar.gz` is stored as
    `${name}-${version}.tar.gz`. Only when no `filename:` override is declared
    does the URL basename match the stored name.
    """
    if src_entry.get("filename"):
        return substitute_url(src_entry["filename"], name, version)
    url = substitute_url(src_entry["url"], name, version)
    return url.split("/")[-1]


def archive_basename(meta: dict) -> str:
    """The output filename this recipe claims.

    A dual-name twin (`ships_as:`) publishes its binary under the ship name and
    its corresponding-source archive must carry that same identity, because the
    correspondence gate matches archives against the staged binary's .PKGINFO
    name. That is why the ship name — not the recipe name — decides the file.

    It is also why two recipes can claim one filename: a twin shipping as `m4`
    and a plain recipe named `m4` resolve here to the same string. The caller
    is responsible for refusing that before anything is written; see
    check_output_collisions().
    """
    ship_name = meta.get("ships_as") or meta.get("name")
    version = str(meta.get("version", ""))
    release = meta.get("release", 1)
    return f"{ship_name}-{version}-{release}.igos.src.tar.gz"


def check_output_collisions(repo_root: Path) -> list[str]:
    """Recipes that would write one another's archive. Empty list = safe.

    Run over the WHOLE tree before any archive is emitted, and deliberately not
    narrowed by --package: a filename claimed by two recipes is a property of
    the tree, so generating "just one" out of a tree in that state would still
    produce an archive whose identity is decided by which recipe was asked for.

    Returns printable lines naming the contested filename and every recipe
    claiming it, so the message says what to change rather than only that
    something is wrong.
    """
    claims: dict[str, list[str]] = {}
    for pkg_yml in sorted(repo_root.glob("packages/*/*/package.yml")):
        try:
            with open(pkg_yml) as fh:
                meta = yaml.safe_load(fh) or {}
        except yaml.YAMLError:
            # Malformed YAML is reported by the main loop, which names the
            # recipe and fails the run. Nothing to add here.
            continue
        if not (meta.get("source") or []):
            # Emits nothing, so it claims nothing.
            continue
        rel = pkg_yml.parent.relative_to(repo_root).as_posix()
        claims.setdefault(archive_basename(meta), []).append(rel)

    lines = []
    for archive, recipes in sorted(claims.items()):
        if len(recipes) > 1:
            lines.append(f"{archive} is claimed by {len(recipes)} recipes:")
            for r in recipes:
                lines.append(f"    {r}")
    return lines


def _withheld_note(name: str, version: str, withheld: list[dict]) -> str:
    """Text placed in a source archive in place of inputs we may not republish.

    The point is that the archive never lies by omission: it names the file,
    says who publishes it, and gives the sha256 the build verified, so anyone
    reproducing the build can obtain exactly the bytes we used.
    """
    lines = [
        f"Corresponding source note for {name} {version}",
        "",
        "One or more inputs this package builds against are NOT included in",
        "this archive. They are proprietary vendor artifacts whose licenses do",
        "not grant us redistribution rights, so InterGenOS fetches them from",
        "the vendor at build time and does not republish them.",
        "",
        "Everything InterGenOS itself wrote — the build script, the package",
        "metadata, and any patches — is included, and each withheld input is",
        "identified below by its vendor URL and by the SHA-256 the build",
        "verified before using it. Fetching that URL and checking that hash",
        "reproduces exactly the bytes this package was built against.",
        "",
    ]
    for entry in withheld:
        lines.append(f"  file:   {upstream_tarball_name(entry, name, version)}")
        lines.append(f"  from:   {substitute_url(entry['url'], name, version)}")
        lines.append(f"  sha256: {entry.get('sha256', '(unpinned — declaration error)')}")
        lines.append("")
    return "\n".join(lines)


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _shown(path: Path, repo_root: Path) -> str:
    """A path as a message names it: repo-relative when it is inside the tree."""
    try:
        return path.relative_to(repo_root).as_posix()
    except ValueError:
        return str(path)


def declared_patches(pkg_dir: Path, meta: dict) -> tuple[list[tuple[str, str]], str | None]:
    """Every `patches:` entry as (file, sha256), in declared order, or a refusal.

    The list is the tree's own patch parser's reading of package.yml. The
    Python-tier builder reads the same block as YAML (igos-build/parser.py), so
    the two readings are compared and a disagreement refuses: a patch one of the
    build's two readers applies and the other cannot see would be left out of
    the archive with nothing to say so.
    """
    try:
        parsed = [(str(e.get("file") or ""), str(e.get("sha256") or ""))
                  for e in _patch_parser.parse_patches(str(pkg_dir / "package.yml"))]
    except Exception as exc:
        return [], f"package.yml's patches: block could not be read: {exc}"
    raw = meta.get("patches") or []
    as_yaml = [
        (str(e.get("file") or ""), str(e.get("sha256") or "")) if isinstance(e, dict)
        else (str(e), "")
        for e in (raw if isinstance(raw, list) else [raw])
    ]
    if parsed != as_yaml:
        return [], (
            "package.yml's patches: block reads differently to the build's two "
            f"readers: scripts/parse-package-yml-patches.py sees {parsed}, the "
            f"YAML the Python-tier builder loads holds {as_yaml}")
    return parsed, None


def declared_patch_sources(
    pkg_dir: Path,
    declared: list[tuple[str, str]],
    repo_root: Path,
    sources_dir: Path,
) -> tuple[dict[str, Path], list[str], list[str]]:
    """Map patches/<file> to the file it is staged from, for every entry.

    Returns (staged, from_sources_dir, refusals). A declared patch is taken from
    build/patches/ or the recipe's own patches/; with no copy in either, from the
    sources directory — the build's second home for it (build-intergenos.sh
    stages build/sources/ and then build/patches/ into /sources, the directory
    IGOS_PATCHES names, and verify-sources checks patches_dir then sources_dir).
    Every copy taken must hash to the declared sha256 — the check the build
    makes before it applies the patch — so the archive carries exactly the bytes
    that were applied. A tracked copy that differs, an entry found nowhere, or a
    declaration with no usable sha256 refuses the archive, each named: an
    archive short a patch it claims to carry is the defect this generator
    exists to prevent. Entries taken from the sources directory are returned by
    name so the status line states them.
    """
    staged: dict[str, Path] = {}
    from_sources_dir: list[str] = []
    refusals: list[str] = []
    for fname, pin in declared:
        if not fname or "/" in fname or fname in (".", ".."):
            refusals.append(f"patches: entry {fname!r} is not a file name")
            continue
        if not _SHA256_RE.match(pin):
            refusals.append(
                f"declared patch {fname} carries no valid sha256 ({pin!r}), so "
                "the bytes the build applied cannot be verified")
            continue
        homes = [repo_root / "build" / "patches" / fname, pkg_dir / "patches" / fname]
        present = [h for h in homes if h.is_file()]
        via_sources_dir = not present and (sources_dir / fname).is_file()
        if via_sources_dir:
            present = [sources_dir / fname]
        if not present:
            refusals.append(
                f"declared patch {fname} is in none of build/patches/, "
                f"{_shown(pkg_dir / 'patches', repo_root)}/ or {sources_dir}/")
            continue
        wrong = [(h, actual) for h in present
                 if (actual := _file_sha256(h)) != pin]
        if wrong:
            refusals.extend(
                f"declared patch {fname}: {_shown(h, repo_root)} hashes {actual} "
                f"but package.yml pins {pin}" for h, actual in wrong)
            continue
        staged[f"patches/{fname}"] = present[0]
        if via_sources_dir:
            from_sources_dir.append(fname)
    return staged, from_sources_dir, refusals


def recipe_sources(pkg_dir: Path, repo_root: Path) -> tuple[dict[str, Path], list[str]]:
    """Map every file of the recipe directory to its path, or refuse.

    The whole directory travels, not a chosen few of its files: the build reads
    whatever build.sh names from it (units, configs, helpers, the patches it
    applies itself) and the builder deploys its files/ overlay into the payload,
    so any file left behind is source the binary was built from. A symbolic link
    or a special file is refused rather than followed: an archive is published,
    and following a link could publish bytes from outside the tree.
    """
    refusals = []
    for root, dirs, files in os.walk(pkg_dir):
        for name in dirs + files:
            path = Path(root, name)
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode):
                refusals.append(f"{_shown(path, repo_root)} is a symbolic link")
            elif name in files and not stat.S_ISREG(mode):
                refusals.append(f"{_shown(path, repo_root)} is not a regular file")
    members = {Path(rel).as_posix(): path
               for rel, path in _content_hash.iter_tree_files(pkg_dir)}
    return members, refusals


def build_sh_reads(build_sh: Path, version: str) -> tuple[set[str], set[str]]:
    """(tree paths, /sources names) a build.sh reads, comments excluded.

    Tree paths are repo-relative, read through either root prefix. /sources
    names are file names read through IGOS_PATCHES or IGOS_SOURCES, with the
    recipe's version substituted for the version variables build.sh files use;
    a name still holding a variable cannot be resolved here.
    """
    tree: set[str] = set()
    names: set[str] = set()
    if not build_sh.is_file():
        return tree, names
    for raw in build_sh.read_text(encoding="utf-8", errors="replace").splitlines():
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        # Drop an inline trailing comment; a path in prose is not a read.
        code = re.split(r"\s+#\s", raw, maxsplit=1)[0]
        tree.update(m.group(1).rstrip("/.") for m in _TREE_READ_RE.finditer(code))
        for m in _SOURCES_READ_RE.finditer(code):
            name = m.group(1)
            for var in _VERSION_VARS:
                name = name.replace(var, version)
            names.add(name.rstrip("."))
    tree.discard("")
    names.discard("")
    return tree, names


def tree_read_sources(
    pkg_dir: Path,
    meta: dict,
    repo_root: Path,
    tree_reads: set[str],
) -> tuple[dict[str, Path], set[str], list[str]]:
    """Stage the tree files build.sh reads outside the recipe directory.

    Returns (extras, build_patches_names, refusals): each FILE read lands at
    extras/<its tree path>, where a sources_extra entry for it would put it;
    a read of build/patches/<file> is returned by name for patches/; a read of
    a tree DIRECTORY must be covered by a sources_extra entry for it or beneath
    it (the files of it the build reads are declared there), and is refused
    when it is not. A read that leaves the tree is refused. A path that does not
    exist is not an input the build had (that build fails on its own), and other
    build/ paths are build outputs and the download cache, not tree inputs.
    """
    pkg_rel = _shown(pkg_dir, repo_root)
    declared = [str(e).rstrip("/") for e in meta.get("sources_extra") or []]
    tree_root = repo_root.resolve()
    extras: dict[str, Path] = {}
    patch_names: set[str] = set()
    refusals: list[str] = []
    for rel in sorted(tree_reads):
        if rel == pkg_rel or rel.startswith(pkg_rel + "/"):
            continue                    # the recipe directory travels whole
        parts = rel.split("/")
        if any(part in ("", ".", "..") for part in parts):
            refusals.append(f"build.sh reads {rel!r}, which is not a plain tree path")
            continue
        if parts[0] == "build":
            if len(parts) == 3 and parts[1] == "patches":
                patch_names.add(parts[2])
            continue
        src = repo_root / rel
        if not src.exists():
            continue
        if not src.resolve().is_relative_to(tree_root):
            refusals.append(f"build.sh reads {rel}, which resolves outside the tree")
            continue
        if src.is_dir():
            if not any(e == rel or e.startswith(rel + "/") for e in declared):
                refusals.append(
                    f"build.sh reads the tree directory {rel}, which no "
                    "sources_extra entry covers — declare the files of it the "
                    "build reads")
            continue
        if rel not in declared:
            extras[f"extras/{rel}"] = src
    return extras, patch_names, refusals


def cache_side_inputs(
    meta: dict,
    name: str,
    version: str,
    sources_dir: Path,
    repo_root: Path,
    taken: set[str],
    sources_reads: set[str],
) -> tuple[dict[str, Path], list[str]]:
    """Map each input the build reads from the sources directory that nothing
    else carries to the path it is staged from, or refuse.

    Two kinds, both staged into /sources beside the upstream tarballs and read
    from there: every `build_artifacts:` entry (igos-build/parser.py registers
    the key; scripts/cargo-vendor-gen.sh and its siblings write the file), and
    every file or directory build.sh reads from /sources that the tree does not
    hold — a tracked build/patches/ copy rides in patches/ instead, and `taken`
    names what a source: or patches: entry already carries. A read whose name
    still holds a variable cannot be resolved here; the coverage test names
    every such read and what it resolves to. An input absent from the sources
    directory, or one that is a symbolic link, refuses the archive by name.
    """
    wanted: list[str] = []
    refusals: list[str] = []
    for i, entry in enumerate(meta.get("build_artifacts") or []):
        if not isinstance(entry, dict) or not entry.get("name"):
            refusals.append(f"build_artifacts[{i}] names no file")
            continue
        wanted.append(substitute_url(str(entry["name"]), name, version))
    for read in sorted(sources_reads):
        if "$" in read or (repo_root / "build" / "patches" / read).is_file():
            continue
        wanted.append(read)
    inputs: dict[str, Path] = {}
    for fname in wanted:
        if fname in taken or fname in inputs:
            continue
        if not fname or "/" in fname or "$" in fname or fname in (".", ".."):
            refusals.append(f"cache-side input {fname!r} is not a file name")
            continue
        path = sources_dir / fname
        if path.is_symlink():
            refusals.append(f"{path} is a symbolic link")
        elif path.is_file() or path.is_dir():
            inputs[fname] = path
        else:
            refusals.append(f"{fname}, which the build reads from the sources "
                            f"directory, is not in {sources_dir}/")
    return inputs, refusals


def _directory_refusal(path: Path) -> str | None:
    """Why a directory input cannot be carried as it is, or None.

    Checked before anything is copied: a symbolic link is refused rather than
    followed (an archive is published, and a link could publish bytes from
    outside the sources directory), a special file rather than read (a pipe
    would block the copy), and an empty directory as an input with nothing in it.
    """
    found = False
    for root, dirs, files in os.walk(path):
        for entry in dirs + files:
            full = Path(root, entry)
            mode = full.lstat().st_mode
            if stat.S_ISLNK(mode):
                return f"{full} is a symbolic link"
            if entry in files and not stat.S_ISREG(mode):
                return f"{full} is not a regular file"
            found = found or entry in files
    return None if found else f"{path} holds no file"


def _directory_manifest(path: Path, arcname: str) -> str:
    """sha256sum -c text over every file under path, one line per file.

    Each line names the file as `<arcname>/<its path in the directory>`, so the
    check runs from the archive's top directory.
    """
    lines = sorted(
        (Path(root, f).relative_to(path).as_posix(), Path(root, f))
        for root, _, files in os.walk(path) for f in files)
    return "".join(f"{_file_sha256(full)}  {arcname}/{rel}\n" for rel, full in lines)


def _readme_sources(
    name: str,
    version: str,
    release,
    bundled: list[str],
    has_patches: bool,
    has_extras: bool,
    has_withheld: bool,
    recipe_entries: list[str] = (),
    cache_inputs: list[str] = (),
    cache_dirs: frozenset[str] = frozenset(),
) -> str:
    """Render README.SOURCES for one archive.

    The prose is the ratified compliance text (decided 2026-08-04); only the
    <...> placeholders are filled per archive — the package identity and the
    member list. The class lines (patches/, extras/, NON-REDISTRIBUTABLE.txt,
    the cache-side inputs) appear only when the member is present, so CONTENTS
    lists what the archive actually holds rather than what an archive may hold,
    and the sentences naming the cache-side inputs appear only with them.
    """
    nvr = f"{name} {version}-{release}"
    binary = f"{name}-{version}-{release}.igos.tar.gz"
    # This archive's own published filename, which the signed index records as
    # `source_filename` and the VERIFYING section below tells a reader to hash.
    source = f"{name}-{version}-{release}.igos.src.tar.gz"

    # CONTENTS column: member names padded to one deterministic width so the
    # annotations align regardless of filename length.
    members: list[tuple[str, list[str]]] = []
    first = True
    for fname in bundled:
        if first:
            members.append((fname, [
                "every source input package.yml declares",
                "(one per declared entry, not only the first)",
            ]))
            members.append((f"{fname}.sha256", [
                "the SHA256 recorded for that input, one file",
                "per tarball, sha256sum -c compatible",
            ]))
            first = False
        else:
            members.append((fname, []))
            members.append((f"{fname}.sha256", []))
    for i, fname in enumerate(cache_inputs):
        shown = f"{fname}/" if fname in cache_dirs else fname
        members.append((shown, [
            "an input the build reads from its sources",
            "directory that no source: entry declares (a",
            "build_artifacts: entry or a file build.sh reads)",
        ] if i == 0 else []))
        members.append((f"{fname}.sha256", [
            "the SHA256 of those bytes as carried here (no",
            "declaration pins them), sha256sum -c compatible",
        ] + (["from this directory; a directory input's lists",
              "every file in it"] if cache_dirs else []) if i == 0 else []))
    if has_patches:
        members.append(("patches/", [
            "every patch the build applies: each",
            "package.yml patches: entry, at its declared",
            "SHA256, and those build.sh applies itself",
        ]))
    members.append(("build.sh", ["the build script — the recipe's phases as run"]))
    members.append(("package.yml", [
        "package metadata: version, declared source",
        "inputs with their SHA256 pins, dependencies,",
        "and installed-file declarations",
    ]))
    for i, entry in enumerate(recipe_entries):
        members.append((entry, [
            "the rest of the recipe directory, as the",
            "tree carries it: what build.sh reads and",
            "the files/ overlay the builder deploys",
        ] if i == 0 else []))
    if has_extras:
        members.append(("extras/", ["sidecar inputs the build composes in"]))
    if has_withheld:
        members.append(("NON-REDISTRIBUTABLE.txt", [
            "a declared input cannot be republished: this",
            "names the file, the vendor URL, and the",
            "SHA256 the build verified",
        ]))
    members.append(("README.SOURCES", ["this file"]))

    width = max(len(m) for m, _ in members) + 3
    contents_lines = []
    for member, notes in members:
        if notes:
            contents_lines.append(f"  {member:<{width}}{notes[0]}")
            contents_lines.extend(f"  {'':<{width}}{note}" for note in notes[1:])
        else:
            contents_lines.append(f"  {member}")
    contents = "\n".join(contents_lines)
    verify_cache = (
        "\n  3. Each cache-side input here can be checked the same way, with\n"
        "     `sha256sum -c <input>.sha256` run from this directory; the value\n"
        "     is the SHA256 of the bytes the build read, as no declaration pins it."
        if cache_inputs else "")
    stage_inputs = ("the upstream tarball(s) and the cache-side input(s)"
                    if cache_inputs else "the upstream tarball(s)")

    return f"""InterGenOS corresponding source — {nvr}

This archive is the complete corresponding source for the binary package
{binary} as distributed at
https://repo.intergenos.org/.

CONTENTS
{contents}

VERIFYING THIS ARCHIVE
  1. This archive's own SHA256 is recorded in the signed package index
     (InterGenOS.db, signature InterGenOS.db.sig) alongside the binary
     archive's hash — one signature covers both. The index entry for this
     package carries the two fields `source_filename` (this archive's
     published name) and `source_sha256` (the SHA256 of its bytes):
         gunzip -c InterGenOS.db | jq -r '.packages."{name}".source_sha256'
         sha256sum {source}
  2. Each upstream tarball here can be checked with
     `sha256sum -c <upstream-tarball>.sha256`; the same value is pinned in
     package.yml's source entry.{verify_cache}

REPRODUCING THE BINARY
  The binary was produced by the InterGenOS build system from exactly these
  inputs, inside the InterGenOS build environment:
  1. Obtain the InterGenOS source tree at the release this package was cut
     from: https://github.com/InterGenJLU/intergenos — it provides the
     build orchestrator and the build-environment definitions.
  2. Stage {stage_inputs} from this archive into build/sources/.
  3. Build the package with the tree's builder — the build.sh and
     package.yml in this archive are the recipe the tree carries at that
     release. Python-tier packages:
         python3 igos-build.py --build --tracked --only {name} \\
             --sources-dir <sources-path>
     Bash-tier (core/base) packages build through the tree's
     scripts/chroot-build-<tier>.sh driver, which runs the same build.sh.
  4. The toolchain that compiled the shipped binary is itself distributed
     as InterGenOS packages under this same corresponding-source policy;
     building inside the InterGenOS build chroot (docs/operations/ in the
     source tree) reproduces the shipped configuration.
"""


def build_source_archive(
    pkg_dir: Path,
    meta: dict,
    sources_dir: Path,
    output_dir: Path,
    repo_root: Path,
) -> tuple[str, str]:
    """Build a single .igos.src.tar.gz. Returns ("ok"|"skip"|"fail", message)."""
    name = meta.get("name")
    # A dual-name twin (ships_as:) publishes its binary under the ship name, so
    # its corresponding-source archive must carry the same identity — the
    # correspondence gate matches the staged .PKGINFO name, never the recipe
    # dir. The recipe name still governs upstream tarball lookup below: the
    # builder caches downloads under ${name} substituted from the RECIPE.
    ship_name = meta.get("ships_as") or name
    version = str(meta.get("version", ""))
    release = meta.get("release", 1)
    src_field = meta.get("source", []) or []

    if not src_field:
        return ("skip", "no upstream source (pure-data package)")

    # Every entry is inspected, so a malformed one is named by its index rather
    # than hiding behind whichever entry happened to be read.
    for i, entry in enumerate(src_field):
        if not isinstance(entry, dict):
            return ("fail", f"source[{i}] is not a mapping (got {type(entry).__name__})")
        if "url" not in entry:
            return ("fail", f"source[{i}] has no url key")

    # Inputs the vendor's terms do not let us republish. They are fetched and
    # built against, never bundled here; the omission is stated instead, in
    # NON-REDISTRIBUTABLE.txt. Both lists are taken across EVERY declared entry:
    # the exclusion is a property of the entry's declaration, not of its index.
    withheld = [e for e in src_field if e.get("redistributable", True) is False]
    to_bundle = [e for e in src_field if e.get("redistributable", True) is not False]

    # Two entries resolving to one stored filename would silently overwrite each
    # other in the staging directory, and the archive would claim to carry both
    # while carrying one. Refuse instead: a corresponding-source archive that
    # quietly drops an input is the defect this generator exists to prevent.
    staged: dict[str, int] = {}
    for i, entry in enumerate(to_bundle):
        fname = upstream_tarball_name(entry, name, version)
        if fname in staged:
            return ("fail",
                    f"two source entries resolve to the same stored filename "
                    f"{fname!r} (entries {staged[fname]} and {i} of the "
                    f"republishable set) — give one an explicit filename:")
        staged[fname] = i

    # Emit nothing rather than emit an archive that is short a declared input we
    # DO have the right to publish. Every absent file is named, so the message
    # says what to fetch instead of only that something was wrong.
    absent = sorted(f for f in staged if not (sources_dir / f).exists())
    if absent:
        return ("skip",
                f"upstream tarball(s) not in {sources_dir.name}/: "
                f"{', '.join(absent)}")

    archive_name = archive_basename(meta)
    archive_path = output_dir / archive_name

    # Verify every republishable input's bytes BEFORE anything is emitted. The
    # .sha256 member states "these are the bytes"; emitting it unverified would
    # let a corrupted or stale staging copy ship under a hash that contradicts
    # it. A pinned entry must hash to its pin (mismatch = refusal naming both
    # values); a pin-less entry (generated: true first-party tarballs carry no
    # pin) gets its computed hash, so the archive stays self-verifying.
    emitted_sha: dict[str, str] = {}
    for fname, idx in sorted(staged.items()):
        actual = _file_sha256(sources_dir / fname)
        pin = to_bundle[idx].get("sha256")
        if pin and pin != actual:
            return ("fail",
                    f"{fname}: staged bytes hash {actual} but package.yml "
                    f"pins {pin} — refusing to publish a corresponding-source "
                    f"archive whose input contradicts its declared hash")
        emitted_sha[fname] = actual

    # Every patch package.yml declares, verified before anything is written, for
    # the same reason the upstream inputs are: the build applies them, so an
    # archive without them is not the source of the binary.
    declared, unreadable = declared_patches(pkg_dir, meta)
    if unreadable:
        return ("fail", unreadable)
    patch_members, patches_from_sources, refusals = declared_patch_sources(
        pkg_dir, declared, repo_root, sources_dir)
    if refusals:
        return ("fail", "; ".join(refusals))

    # The recipe directory, whole, at the archive's top level (build.sh,
    # package.yml and patches/ where they have always been), with the declared
    # patches merged into patches/. One member path may come from one set of
    # bytes only, and the names this generator writes itself stay its own.
    tree_members, refusals = recipe_sources(pkg_dir, repo_root)
    if refusals:
        return ("fail", "; ".join(refusals))
    for arcname, src in patch_members.items():
        if arcname in tree_members and _file_sha256(tree_members[arcname]) != _file_sha256(src):
            return ("fail", f"{arcname} would be staged from two different files: "
                            f"{_shown(tree_members[arcname], repo_root)} and {_shown(src, repo_root)}")
        tree_members.setdefault(arcname, src)
    # What build.sh itself reads from the tree: files outside the recipe
    # directory (either root prefix) into extras/, and the tracked patches it
    # applies from /sources without declaring them into patches/.
    tree_reads, sources_names = build_sh_reads(pkg_dir / "build.sh", version)
    read_extras, read_patch_names, refusals = tree_read_sources(
        pkg_dir, meta, repo_root, tree_reads)
    if refusals:
        return ("fail", "; ".join(refusals))
    declared_files = {f for f, _ in declared}
    # What the build reads from the sources directory that no declaration
    # carries: the build_artifacts: entries and the cache-side files build.sh
    # names, each beside the upstream tarballs with the hash of its bytes.
    cache_inputs, refusals = cache_side_inputs(
        meta, name, version, sources_dir, repo_root,
        set(staged) | declared_files, sources_names)
    for fname, path in sorted(cache_inputs.items()):
        if fname in _GENERATED_NAMES or fname.endswith(".sha256"):
            refusals.append(f"cache-side input {fname} would collide with a member "
                            f"this generator writes")
        elif path.is_dir() and (why := _directory_refusal(path)):
            refusals.append(why)
    if refusals:
        return ("fail", "; ".join(refusals))
    for name in sorted((sources_names | read_patch_names) - declared_files - set(staged)):
        tracked = repo_root / "build" / "patches" / name
        if "/" in name or not tracked.is_file():
            continue                    # not a tracked file the build read
        arcname = f"patches/{name}"
        if arcname in tree_members and _file_sha256(tree_members[arcname]) != _file_sha256(tracked):
            return ("fail", f"{arcname} would be staged from two different files: "
                            f"{_shown(tree_members[arcname], repo_root)} and {_shown(tracked, repo_root)}")
        tree_members.setdefault(arcname, tracked)
    generated = {"README.SOURCES", "NON-REDISTRIBUTABLE.txt"}
    generated.update(staged)
    generated.update(f"{f}.sha256" for f in staged)
    generated.update(cache_inputs)
    generated.update(f"{f}.sha256" for f in cache_inputs)
    clashing = sorted(a for a in tree_members
                      if a in generated or a.split("/", 1)[0] in {"extras", *cache_inputs})
    if clashing:
        return ("fail", f"recipe file(s) {', '.join(clashing)} would collide with a "
                        f"member this generator writes (an upstream or cache-side "
                        f"input, its .sha256, README.SOURCES, NON-REDISTRIBUTABLE.txt "
                        f"or extras/)")

    with tempfile.TemporaryDirectory() as tmp:
        # SOURCES.md §3 names the archive's top directory
        # <name>-<version>-<release>/ — the layout promise, matched here.
        stage = Path(tmp) / f"{ship_name}-{version}-{release}"
        stage.mkdir()

        for fname in sorted(staged):
            shutil.copy(sources_dir / fname, stage / fname)
            (stage / f"{fname}.sha256").write_text(
                f"{emitted_sha[fname]}  {fname}\n", encoding="utf-8")

        # No declaration pins these, so each hash is taken from the copy the
        # archive carries: the .sha256 member describes the bytes beside it.
        for fname, path in sorted(cache_inputs.items()):
            if path.is_dir():
                shutil.copytree(path, stage / fname)
                manifest = _directory_manifest(stage / fname, fname)
            else:
                shutil.copy(path, stage / fname)
                manifest = f"{_file_sha256(stage / fname)}  {fname}\n"
            (stage / f"{fname}.sha256").write_text(manifest, encoding="utf-8")

        if withheld:
            (stage / "NON-REDISTRIBUTABLE.txt").write_text(
                _withheld_note(ship_name, version, withheld), encoding="utf-8")

        for arcname, src in sorted(tree_members.items()):
            (stage / arcname).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, stage / arcname)

        extras_field = meta.get("sources_extra", []) or []
        for extra in extras_field:
            extra_src = repo_root / extra
            if not extra_src.exists():
                return ("fail", f"sources_extra entry not found: {extra}")
            if ".." in Path(extra).parts or not extra_src.resolve().is_relative_to(
                    repo_root.resolve()):
                return ("fail", f"sources_extra entry {extra} resolves outside the tree")
            extra_dst = stage / "extras" / extra
            extra_dst.parent.mkdir(parents=True, exist_ok=True)
            if extra_src.is_file():
                shutil.copy(extra_src, extra_dst)
            else:
                shutil.copytree(extra_src, extra_dst, dirs_exist_ok=True)
        for arcname, src in sorted(read_extras.items()):
            (stage / arcname).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, stage / arcname)

        (stage / "README.SOURCES").write_text(
            _readme_sources(
                ship_name, version, release,
                bundled=sorted(staged),
                has_patches=(stage / "patches").is_dir(),
                recipe_entries=sorted(
                    {a.split("/", 1)[0] + ("/" if "/" in a else "") for a in tree_members}
                    - {"build.sh", "package.yml", "patches/"}),
                has_extras=bool(extras_field) or bool(read_extras),
                has_withheld=bool(withheld),
                cache_inputs=sorted(cache_inputs),
                cache_dirs=frozenset(f for f, p in cache_inputs.items() if p.is_dir()),
            ),
            encoding="utf-8")

        write_deterministic_archive(archive_path, stage)

    # The counts are in the line so a publish log shows completeness per package
    # instead of only that something was written.
    detail = f"{len(staged)} of {len(src_field)} declared source(s)"
    if withheld:
        detail += f", {len(withheld)} withheld and stated"
    if declared:
        detail += f", {len(declared)} declared patch(es)"
    if patches_from_sources:
        detail += (f", {len(patches_from_sources)} taken from {sources_dir.name}/: "
                   f"{', '.join(patches_from_sources)}")
    if cache_inputs:
        detail += (f", {len(cache_inputs)} cache-side input(s): "
                   f"{', '.join(sorted(cache_inputs))}")
    return ("ok",
            f"{archive_name} ({archive_path.stat().st_size} bytes, {detail})")


def write_deterministic_archive(archive_path: Path, stage: Path) -> None:
    """Write stage/ to archive_path as a BYTE-REPRODUCIBLE .tar.gz.

    Identical inputs must yield identical bytes. The mirror publish hardlinks
    unchanged archives instead of re-uploading them (rsync --checksum
    --link-dest), so a nondeterministic writer silently forces a full
    re-upload of the entire corresponding-source corpus on every publish —
    ~24 G of wire and disk for content that never changed.

    Four independent sources of nondeterminism are pinned here; each one alone
    is enough to change every byte downstream of it:

      1. The gzip header carries a timestamp and the origin filename.
         -> GzipFile(mtime=epoch, filename="").
      2. ``tarfile.add(recursive=True)`` walks in ``os.listdir`` order, which
         is filesystem order, not sorted. -> explicit sorted walk.
      3. Member mtimes. ``shutil.copy`` does NOT preserve mtime, so every
         staged file was stamped "now" on each run. -> pinned to the epoch.
      4. uid/gid/uname/gname of whoever ran the build. -> normalised to root.

    ``SOURCE_DATE_EPOCH`` is honoured (the same knob build-iso.sh uses);
    it defaults to 0 rather than the current time, because defaulting to
    "now" is exactly the bug.
    """
    epoch = int(os.environ.get("SOURCE_DATE_EPOCH", "0"))

    def normalise(info: tarfile.TarInfo) -> tarfile.TarInfo:
        info.mtime = epoch
        info.uid = info.gid = 0
        info.uname = info.gname = "root"
        if info.isdir():
            info.mode = 0o755
        else:
            # Preserve only the executable bit; drop per-host umask variation.
            info.mode = 0o755 if info.mode & 0o100 else 0o644
        return info

    members = [stage]
    for root, dirs, files in os.walk(stage):
        dirs.sort()
        root_path = Path(root)
        members.extend(root_path / d for d in dirs)
        members.extend(root_path / f for f in sorted(files))
    # Sort the flattened list so ordering does not depend on walk mechanics.
    members = sorted(set(members), key=str)

    with open(archive_path, "wb") as raw:
        with gzip.GzipFile(
            filename="", mode="wb", compresslevel=9, fileobj=raw, mtime=epoch
        ) as gz:
            # Pin the tar format explicitly — tarfile's default has changed
            # across Python versions, and the format is part of the bytes.
            with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar:
                for member in members:
                    if member == stage:
                        arcname = stage.name
                    else:
                        arcname = str(Path(stage.name) / member.relative_to(stage))
                    tar.add(member, arcname=arcname, recursive=False, filter=normalise)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--repo-root",
        default=".",
        help="Repo root (default: cwd)",
    )
    parser.add_argument(
        "--sources-dir",
        default="build/sources",
        help="Upstream tarball directory (default: build/sources)",
    )
    parser.add_argument(
        "--output-dir",
        default="build/sources-archives",
        help="Output directory for .igos.src.tar.gz (default: build/sources-archives)",
    )
    parser.add_argument(
        "--package",
        help="Restrict to a single package by name (default: all)",
    )
    args = parser.parse_args()

    repo = Path(args.repo_root).resolve()
    sources = repo / args.sources_dir
    output = repo / args.output_dir
    output.mkdir(parents=True, exist_ok=True)

    if not sources.is_dir():
        print(f"ERROR: sources directory does not exist: {sources}", file=sys.stderr)
        return 2

    # Before anything is written. Two recipes resolving to one filename means
    # the archive that survives a full run is chosen by directory order, and a
    # corresponding-source archive chosen that way can describe a recipe other
    # than the one its name claims. Refuse the whole run rather than emit a
    # set with one archive silently decided.
    collisions = check_output_collisions(repo)
    if collisions:
        print("REFUSING: two or more recipes claim the same output archive.",
              file=sys.stderr)
        for line in collisions:
            print(f"  {line}", file=sys.stderr)
        print("Nothing was written. Give each recipe an archive identity of "
              "its own — a twin's `ships_as:` name is the published one, so "
              "the recipe that is not published is the one to rename.",
              file=sys.stderr)
        return 1

    ok = skip = fail = 0
    for pkg_yml in sorted(repo.glob("packages/*/*/package.yml")):
        pkg_dir = pkg_yml.parent
        try:
            with open(pkg_yml) as f:
                meta = yaml.safe_load(f) or {}
        except yaml.YAMLError as e:
            print(f"FAIL {pkg_dir}: invalid YAML: {e}", file=sys.stderr)
            fail += 1
            continue

        if args.package and meta.get("name") != args.package:
            continue

        status, msg = build_source_archive(pkg_dir, meta, sources, output, repo)
        label = f"{meta.get('name', '?')}-{meta.get('version', '?')}"
        if status == "ok":
            print(f"OK   {label}: {msg}")
            ok += 1
        elif status == "skip":
            print(f"SKIP {label}: {msg}")
            skip += 1
        else:
            print(f"FAIL {label}: {msg}", file=sys.stderr)
            fail += 1

    print(
        f"\nSummary: {ok} emitted, {skip} skipped, {fail} failed → {output}",
        file=sys.stderr,
    )
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
