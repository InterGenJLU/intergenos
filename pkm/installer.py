# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""pkm installer — Archive extraction and file deployment.

Implements supersede-aware install per RFC §4 (Supersedes Primitive +
Content-Hash Manifest). The install path:

  1. Read the package's staged manifest (SUPERSEDES header, file list, optional
     per-file sha256 hashes).
  2. Validate predecessors named in SUPERSEDES — warn on missing or
     already-superseded entries (RFC §11) but proceed.
  3. Deploy archive contents to the target filesystem.
  4. Open a SQLite transaction wrapping the DB-side updates: register the
     package, register its files, transfer file ownership from each
     predecessor, mark predecessors superseded, log the operation. Commit
     only after deploy succeeded — gate-3 retirement timing per RFC §4a.
  5. Write a text manifest reflecting the post-install ownership state, with
     SHA-256 hash columns per file.

If the staged manifest lacks per-file hashes (legacy archive built before
Phase 2 tracker write-through), the installer computes them by hashing files
from the staged tree before deploy. Per RFC v2 §2g and the §8 OQ4 resolution
(DS PASS-with-nits): every install produces hashes regardless of archive
generation, so the content-hash property has no NULL-checksum holes.
"""

import errno
import hashlib
import json
import os
import re
import sqlite3
import stat
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

# Forensic-trace shim — defensive import.
try:
    from . import _trace
    _TRACE_AVAILABLE = True
except ImportError:
    _trace = None
    _TRACE_AVAILABLE = False

from .database import (
    PackageDB,
    _sha256,
    _parse_manifest_line,
    _parse_manifest,
    unfinished_install_mark,
    is_unfinished_install,
    is_replacement_mark,
)
from . import journal, progress
from . import rootpaths
from .preflight import SAFETY_MARGIN_MULTIPLIER
from .repo import _read_package_meta, ArchiveReadError
from .hooks import (
    CANONICAL_HOOKS_PRE,
    archive_lifecycle_hook_path,
    NoteFold,
    format_note_fold_summary,
    run_canonical_hooks,
    run_archive_lifecycle_hook,
    format_hook_summary,
)
from .hookrecord import (
    fs_snapshot,
    walk_bound,
    format_bound_lines,
    format_walk_declaration,
    WalkInterrupted,
    diff_snapshots,
    claimable,
    format_record_summary,
    own_payload_states,
    split_own_changes,
    metadata_changes,
    comparable_meta,
    encode_meta,
    decode_meta,
    format_kept_line,
    format_by_rule_line,
    hook_managed_by_rule,
    KIND_FILE,
)
from .configprotect import (
    lay_down_with_the_line,
    prepare_config_protection,
    materialize_pkmnew_sidecars,
    ratchet_baselines,
    summary_lines,
)

# H-008: archive-bundled metadata files (provenance + key=value pkginfo) are
# read at install time for the DB metadata population, but must NOT be
# tracked as installed files on the target filesystem.
_ARCHIVE_METADATA_FILES = frozenset({".PKGINFO", "package.yml"})

# Archive-bundled metadata DIRECTORIES — same class, one level up. `.scripts/`
# holds the sealed lifecycle hooks that run_archive_lifecycle_hook fires out of
# the extracted staging dir; they are executed FROM staging and never belong on
# the target. Without this, every package carrying a sealed hook would deploy
# and register a `/.scripts/post_install.sh`, putting an unowned script at the
# filesystem root of every install — the exact class the seam exists to close,
# reintroduced by the seam itself.
_ARCHIVE_METADATA_DIRS = frozenset({".scripts"})
CHROOT = "/usr/sbin/chroot"


def _is_archive_metadata(rel: str) -> bool:
    """True when a staging-relative path is archive metadata, not payload.

    Takes the path with or without a trailing slash, so the same predicate
    answers for the directory entry and for the files beneath it.
    """
    stripped = rel.rstrip("/")
    if stripped in _ARCHIVE_METADATA_FILES:
        return True
    head = stripped.split("/", 1)[0]
    return head in _ARCHIVE_METADATA_DIRS


def _post_install_hook_cmd(root, hook):
    """Build the fixed command for a stable package post-install hook."""
    root = Path(root)
    hook = Path(hook)
    if str(root) == "/":
        return [str(hook)]
    hook_in_chroot = "/" + str(hook.relative_to(root))
    return [CHROOT, str(root), hook_in_chroot]


# Environment allowlist for install-helper subprocess execution (H-024).
# Default-deny per the security-only-alignment posture. Anything outside this
# set is dropped before exec to prevent inherited-variable attacks via e.g.
# LD_PRELOAD / LD_LIBRARY_PATH / LD_AUDIT (library injection), *_PROXY (MitM
# of helper-time upstream downloads), PYTHONPATH (Python-module hijack).
#
# SUDO_USER is the one identity-metadata entry allowed through: it is inert
# (a username string — NOT a library path, proxy URL, or module search path),
# so it is not an injection vector, and helpers need it to drop from root back
# to the invoking user for per-user work. Concretely, `code --install-extension`
# run as root is refused by VS Code's super-user guard, so the claude-code
# helper must drop to ${SUDO_USER} to install the extension into that user's
# profile; with SUDO_USER stripped the helper's drop-to-user branch never fired
# and the extension install failed on the first bare-metal run. SUDO_UID /
# SUDO_GID are deliberately excluded — no helper consumes them, and default-deny
# widens only for a demonstrated need. claude-code is currently the sole helper
# reading SUDO_USER; any helper needing per-user context relies on this same
# entry (there is ONE allowlist — do not fork a second).
#
# CLAUDE_CODE_INSTALL_CURRENT is the second and only other entry beyond the
# base set (decided 2026-09-14): the claude-code helper reads it to choose
# between its reviewed pin (absent or "0") and the registry's current release
# ("1"). It is inert — a one-character mode flag, not a path, a URL or a
# module search path — and it is the documented way to request the current
# release: `sudo CLAUDE_CODE_INSTALL_CURRENT=1 pkm install claude-code`.
# Without the entry that invocation silently installed the pin. The value is
# checked HERE, before any helper or hook starts (`helper_environment`): only
# "0" and "1" pass; anything else refuses the run with the variable and the
# value named, so a helper never has to reject a value itself.
CLAUDE_CODE_INSTALL_CURRENT_VAR = "CLAUDE_CODE_INSTALL_CURRENT"
CLAUDE_CODE_INSTALL_CURRENT_VALUES = ("0", "1")

HELPER_ENV_ALLOWLIST = frozenset({
    "PATH", "HOME", "USER", "LOGNAME",
    "LANG", "LC_ALL", "LC_CTYPE", "TERM",
    "TMPDIR", "SHELL",
    "SUDO_USER",
    CLAUDE_CODE_INSTALL_CURRENT_VAR,
})


# The machine owner's signing-key passphrase, by the name the installer hands it
# over under (installer/backend/mok.py) and the signing helper reads
# (scripts/mok-signing.sh MOK_PASS_ENV). A package's OWN post-install hook — the
# kernel's, which builds and signs the boot image, and the NVIDIA driver's —
# receives it when it is set; a download helper never does, so it is not on
# HELPER_ENV_ALLOWLIST. It used to reach neither: the per-package hook's
# environment is built from that list, so during an install the kernel's hook
# asked an empty room for the passphrase, waited out the two-minute prompt and
# refused to sign (measured on a real R001.3 install, 2026-10-16).
MOK_PASSPHRASE_VAR = "IGOS_MOK_PASSPHRASE"

# The exit status a signing hook uses when it REFUSED to sign: no passphrase, a
# wrong one, or no key on a machine that enforces Secure Boot. A package whose
# own post-install hook exits with it did not finish installing — the boot
# image or driver modules it exists to sign were not signed — so the install is
# reported as not finished and the package is marked degraded, instead of the
# warning every other hook failure gets. The same number is
# scripts/mok-signing.sh's MOK_REFUSED_EXIT; a test holds the two equal.
SIGNING_REFUSED_EXIT = 77

# The exit status the kernel's post-install hook uses when its fire left this
# machine's boot path stale: no boot image built for the kernel just installed,
# one built from parts that were not regenerated for it (the unlock initramfs of
# an encrypted install, the microcode images), the driver's modules not rebuilt
# for it, or the boot menu not moved to it. Not finished, like a refusal, and
# with its own sentence: the cause is not a refused signing, and the person's
# next step is what the hook's own output names.
BOOT_PATH_STALE_EXIT = 78

# The words install() reports when its database step fails after the files
# were deployed. It names the failure and leaves the next step to its caller,
# which knows what the person ran and what was there before; a caller with no
# outcome of its own to report reads the failure by these words.
DB_FAILED_AFTER_DEPLOY = "FAILED at DB transaction after deploy"
# The words install() reports when the commit that writes its row, before the
# first file, fails: it rolled back and nothing was placed, so the next step is
# the command the person ran, again.
DB_FAILED_BEFORE_DEPLOY = "FAILED at the DB transaction before the deploy, so nothing was placed"


class HelperEnvironmentError(ValueError):
    """The inherited environment carries a value a helper must not receive."""


def helper_environment(source=None):
    """Return the environment a helper, EULA helper or per-package hook runs
    with: the process environment stripped to HELPER_ENV_ALLOWLIST (H-024).

    Raises HelperEnvironmentError when CLAUDE_CODE_INSTALL_CURRENT is present
    with a value other than "0" or "1". The check runs before the subprocess
    is built, so a refused value never reaches a helper.
    """
    if source is None:
        source = os.environ
    env = {k: v for k, v in source.items() if k in HELPER_ENV_ALLOWLIST}
    mode = env.get(CLAUDE_CODE_INSTALL_CURRENT_VAR)
    if mode is not None and mode not in CLAUDE_CODE_INSTALL_CURRENT_VALUES:
        raise HelperEnvironmentError(
            f"{CLAUDE_CODE_INSTALL_CURRENT_VAR} is set to {mode!r}; the only "
            f"accepted values are \"0\" (the reviewed release) and \"1\" (the "
            f"registry's current release). Nothing was run. Unset it or set "
            f"it to 0 or 1 and try again"
        )
    return env


# H-007: install-helper manifest schema for footprint tracking.
#
# Helpers write /var/lib/igos/helpers/<name>.manifest as JSON via the
# /usr/share/igos/helpers/helper-lib.sh API (packages/core/intergenos-
# helper-lib). pkm reads the manifest on helper success and threads the
# file list through PackageDB.add_files / add_depends so pkm
# files/verify/remove work for helper-installed packages.
#
# See docs/architecture/helper-manifest-spec-v1.md for the contract.
HELPER_MANIFEST_DIR = Path("/var/lib/igos/helpers")
HELPER_MANIFEST_SCHEMA_VERSION = 1

# Where the proprietary-download install-helper binaries live on the installed
# system (one per app: /usr/bin/igos-install-<name>). build.sh for each helper
# package installs it here.
HELPER_BIN_DIR = Path("/usr/bin")
APT_DOWNLOAD_HELPERS = frozenset({
    "vscode", "chrome", "edge", "brave", "signal", "spotify", "steam", "chatgpt",
})


def helper_supports_version_queries(path):
    """Check the installed helper's declared API before passing new arguments.

    Older helpers ignored arguments and started an installation, so executing
    one to discover this capability would already be too late.
    """
    try:
        return "# pkm-apt-helper-api: 1" in Path(path).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return False


def is_download_helper(name, root=None):
    """True if <name> is a proprietary-download helper package.

    Detection is the on-disk presence of its install-helper binary
    /usr/bin/igos-install-<name>. The installed DB has no payload_license
    column, so the helper binary — laid down by the helper package, which
    ships in the default install set — is the reliable signal that <name> is
    a "run this to download the real proprietary app" package rather than a
    normally-installed one.

    `root` names which filesystem is being asked. It defaults to the running
    system, which is what every caller before the install-root option meant.
    Asking the LIVE machine about a package being installed into another root
    would answer for the wrong filesystem — the live machine's helper set has
    nothing to do with the target's.
    """
    base = HELPER_BIN_DIR if root is None else Path(root) / "usr" / "bin"
    return (base / f"igos-install-{name}").is_file()


def payload_installed(name, root=None):
    """True if the REAL proprietary app for <name> has actually been
    downloaded and installed.

    The signal is the helper footprint manifest /var/lib/igos/helpers/
    <name>.manifest, which helper-lib.sh writes only on a successful
    download + EULA acceptance. The helper merely shipping by default does
    NOT create it — so this is what separates "the app is installed" from
    "only the helper that can install it is present." (PRIME DIRECTIVE: the
    system must never report the app as installed when it is not.)

    `root` names which filesystem is being asked; see is_download_helper.
    """
    base = HELPER_MANIFEST_DIR if root is None else rootpaths.helper_manifest_dir(root)
    return (Path(base) / f"{name}.manifest").is_file()


# Where a download-helper records that a human read the vendor license and
# typed the exact acceptance phrase. The helper owns these files; pkm only
# reads them. The name carries the acceptance schema the helper wrote against
# (`<package>-<schema>-accepted.json`), so the presence test globs the schema
# rather than pinning one — a helper that revises its acceptance record to
# schema 2.0 must not silently look un-accepted.
ACCEPTANCE_RECORD_DIR = Path("/var/lib/intergen/legal")


def acceptance_record_exists(name, record_dir=None):
    """True if this machine already holds an acceptance record for <name>.

    Read by the non-interactive gate on proprietary-payload installs. The rule
    that gate enforces is "pkm never accepts a vendor license on the user's
    behalf" — and a recorded acceptance IS the user having accepted, on this
    machine, at a time the record itself carries. Refusing anyway meant the
    only way to update an already-accepted payload without a human at the
    keyboard was to run the helper directly, which is the path that leaves the
    package database describing the previous payload.

    A machine with no record still refuses exactly as before: this function
    returns False and the caller stops.
    """
    directory = Path(record_dir) if record_dir is not None else ACCEPTANCE_RECORD_DIR
    try:
        return any(directory.glob(f"{name}-*-accepted.json"))
    except OSError:
        # An unreadable record directory is not evidence of acceptance.
        return False


# pkm 2b item 4: an install helper exits with this code when the user DECLINES
# the vendor EULA (the "I ACCEPT" prompt), as distinct from exit 1 = a genuine
# failure (download error, signature mismatch, etc.). A decline is a user
# choice, not an error; pkm surfaces it as a clean cancellation (exit 0) rather
# than an ERROR. All bundled igos-install-<app> helpers honor this convention.
HELPER_DECLINE_RC = 10

# EULA install-helper hybrid-model (decided 2026-05-28).
#
# Packages that bundle proprietary userspace under a EULA (the first
# instance is nvidia for the NVIDIA proprietary userspace) declare
# `eula_helper: <name>` in their package.yml. parser.py reads it,
# tracker.py emits it into .PKGINFO as `eula_helper=<name>`, and
# pkm.installer.install (below) checks for a system-wide acceptance
# marker BEFORE the package install proceeds. Missing marker -> the
# helper at EULA_HELPER_DIR/<name> is run; on accept the helper writes
# the marker + verbatim transcript and exits 0. On decline or fetch
# failure the helper exits non-zero and pkm.installer aborts the
# install with a clear message.
#
# Marker convention: /var/lib/intergen/eula/<helper-name-suffix>.accepted
# where the suffix is derived from the helper name (e.g. helper
# `nvidia-eula` -> marker `nvidia-userspace.accepted`). The helper
# owns its marker filename; pkm just checks the helper's exit code +
# delegates "is this accepted?" to the helper itself (the helper has
# the canonical knowledge of what marker it writes).
EULA_HELPER_DIR = Path("/usr/lib/intergen/eula-helpers")

# Path-prefix allowlist: files in the helper manifest MUST live under
# one of these directories. The allowlist defends against a buggy or
# malicious helper that claims ownership of system-critical paths
# outside its territory (e.g. /etc/passwd, /boot/vmlinuz). Allowlist
# violation refuses the wire-up + warns but does NOT remove the
# deposited files — operator triages.
HELPER_PATH_ALLOWLIST_PREFIXES = ("/usr/", "/opt/", "/etc/", "/var/lib/")

# Reasonable upper bound on manifest entries (files + symlinks combined)
# to defend against a runaway helper recording millions of paths.
HELPER_MANIFEST_MAX_ENTRIES = 10000

# Merged-/usr root aliases. On a merged-usr system these top-level dirs are
# symlinks INTO /usr (e.g. /lib -> usr/lib, /sbin -> usr/sbin), so a file
# deposited under one is really under /usr and squarely within the allowlist
# — but a helper records the alias path it copied to. _normalize_merged_usr_root
# rewrites the LEADING root component (only) to its canonical /usr/... target
# before the allowlist check + before the manifest reader hands paths to the
# DB, so the alias is accepted (never a widening of the 4 accepted prefixes —
# /lib normalizes INTO /usr) and pkm files/verify/remove track the real on-disk
# path. Resolving only the top-level root — never a deeper component — keeps a
# legitimately-symlinked install subdir from being over-canonicalized, and uses
# the LIVE symlink target so distro layout variance (/sbin -> usr/bin vs
# usr/sbin) is handled without hardcoding. Surfaced by Steam's lib/udev/rules.d
# payload: /lib/udev/... was refused though /lib -> usr/lib.
_MERGED_USR_ROOT_NAMES = ("lib", "lib64", "bin", "sbin")


def _normalize_merged_usr_root(path):
    """Rewrite a leading merged-usr root alias to its canonical /usr/... target.

    Returns ``path`` unchanged unless it is absolute, its first component is a
    known merged-usr root name, and that root is a live symlink — in which case
    only the root component is resolved and re-prefixed.
    """
    if not isinstance(path, str) or not path.startswith("/"):
        return path
    parts = path.split("/", 2)  # ["", "<root>", "<rest>"]
    if len(parts) < 3 or parts[1] not in _MERGED_USR_ROOT_NAMES:
        return path
    root = "/" + parts[1]
    try:
        if os.path.islink(root):
            target = os.path.normpath(os.path.join("/", os.readlink(root)))
            return target + "/" + parts[2]
    except OSError:
        pass
    return path


def _has_traversal_segment(path):
    """True when a path string carries a ``..`` segment.

    A ``..`` segment can prefix-satisfy the allowlist while resolving outside
    it (``/usr/../root/x`` startswith ``/usr/`` but lands in ``/root``) — and
    every downstream consumer (DB, verify, remove, the ELF re-audit's
    realpath) would then operate on a laundered location. A first-party
    helper never legitimately records one, so the reader refuses loudly
    (verify, don't normalize)."""
    return isinstance(path, str) and ".." in path.split("/")


def _read_partial_manifest_summary(name):
    """Return summary dict for the helper's partial-manifest sidecar.

    H-007 Decision D, 2026-05-19: when a helper crashes between
    igos_helper_init + igos_helper_commit, the EXIT trap installed by
    init writes a `<name>.manifest.partial` JSON sidecar at
    HELPER_MANIFEST_DIR. _run_helper surfaces the orphan file list to
    the user in the install-failed error message via this helper.

    Returns None when no sidecar exists or it cannot be parsed.
    On success returns: {"path": Path, "count": int, "sample": [str],
    "version_installed": str}.
    """
    partial_path = HELPER_MANIFEST_DIR / f"{name}.manifest.partial"
    if not partial_path.is_file():
        return None
    try:
        with open(str(partial_path), "r", encoding="utf-8") as f:
            partial = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(partial, dict):
        return None
    files = partial.get("files", [])
    if not isinstance(files, list):
        files = []
    symlink_paths = []
    for s in (partial.get("symlinks", []) or []):
        if isinstance(s, dict) and isinstance(s.get("path"), str):
            symlink_paths.append(s["path"])
    paths = list(files) + symlink_paths
    return {
        "path": partial_path,
        "count": len(paths),
        "sample": paths[:10],
        "version_installed": partial.get("version_installed", ""),
    }


def _helper_manifest_path(name, root=None):
    """Where the footprint manifest for `name` lives on the filesystem asked.

    The same path _read_helper_manifest reads, named once so the reattach path
    can write the stamp back without re-deriving it.
    """
    base = HELPER_MANIFEST_DIR if root is None else Path(
        rootpaths.helper_manifest_dir(root))
    return base / f"{name}.manifest"


def _read_helper_manifest(name, root=None):
    """Read + validate the helper manifest produced by helper-lib.sh.

    `root` names the filesystem being asked (see payload_installed); None is
    the running system, which is what every caller before the install-root
    option meant.

    H-007. Returns (manifest_dict, None) on success or
    (None, error_message) on absent/malformed/disallowed manifest.
    Phase A grace-period semantics: a missing manifest is NOT an
    error from pkm's perspective — _run_helper falls back to the
    legacy "register only add_installed + log_operation" behavior
    and warns once on the operation log. Phase B flips the missing-
    manifest case to a hard failure once all bundled helpers have
    migrated to the helper-lib API.
    """
    base = HELPER_MANIFEST_DIR if root is None else Path(rootpaths.helper_manifest_dir(root))
    manifest_path = base / f"{name}.manifest"
    if not manifest_path.is_file():
        return None, f"no manifest at {manifest_path}"

    try:
        with open(str(manifest_path), "r", encoding="utf-8") as f:
            manifest = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        return None, f"manifest unreadable: {e}"

    # Schema-version envelope + required fields.
    if not isinstance(manifest, dict):
        return None, "manifest root is not a JSON object"
    if manifest.get("version") != HELPER_MANIFEST_SCHEMA_VERSION:
        return None, (
            f"unsupported schema version {manifest.get('version')!r}; "
            f"expected {HELPER_MANIFEST_SCHEMA_VERSION}"
        )
    if not isinstance(manifest.get("name"), str) or not manifest["name"]:
        return None, "missing or non-string `name` field"
    if not isinstance(manifest.get("files", []), list):
        return None, "`files` is not a list"
    if not isinstance(manifest.get("symlinks", []), list):
        return None, "`symlinks` is not a list"
    if not isinstance(manifest.get("depends", []), list):
        return None, "`depends` is not a list"

    files = manifest.get("files", [])
    symlinks = manifest.get("symlinks", [])

    # Normalize merged-/usr root aliases to canonical /usr/... paths BEFORE the
    # DoS cap, the allowlist check, the ELF re-audit, and the caller's DB
    # ingestion all read these lists — so the alias is accepted and every
    # downstream consumer sees the real on-disk path (see
    # _normalize_merged_usr_root). Rewritten in place on the manifest dict.
    files = [_normalize_merged_usr_root(p) for p in files]
    for _s in symlinks:
        if isinstance(_s, dict) and isinstance(_s.get("path"), str):
            _s["path"] = _normalize_merged_usr_root(_s["path"])
    manifest["files"] = files
    manifest["symlinks"] = symlinks

    # DoS cap: combined files + symlinks count.
    total_entries = len(files) + len(symlinks)
    if total_entries > HELPER_MANIFEST_MAX_ENTRIES:
        return None, (
            f"manifest entry count {total_entries} exceeds DoS cap "
            f"{HELPER_MANIFEST_MAX_ENTRIES}"
        )

    # Path-prefix allowlist: every tracked path must live under one of
    # the accepted prefixes. Collect violations (up to 5 for the
    # operator-facing error) and bail on first failure.
    bad_paths = []
    for path in files:
        if (not isinstance(path, str)) or _has_traversal_segment(path) or (
            not any(path.startswith(p) for p in HELPER_PATH_ALLOWLIST_PREFIXES)
        ):
            bad_paths.append(path)
            if len(bad_paths) >= 5:
                break
    for entry in symlinks:
        if not isinstance(entry, dict) or "path" not in entry:
            return None, f"symlink entry malformed: {entry!r}"
        link = entry.get("path", "")
        if not isinstance(link, str) or _has_traversal_segment(link) or not any(
            link.startswith(p) for p in HELPER_PATH_ALLOWLIST_PREFIXES
        ):
            bad_paths.append(link)
            if len(bad_paths) >= 5:
                break
    if bad_paths:
        return None, (
            "path(s) outside helper-manifest allowlist or carrying `..` "
            "traversal segments (accepts only "
            f"{', '.join(HELPER_PATH_ALLOWLIST_PREFIXES)}): {bad_paths!r}"
        )

    # ELF word-size re-audit at wire-up time (RT-1 deposit gate, second
    # look). The helper library audits each file as it is RECORDED, but a
    # record-then-swap (or a dangling link whose target appeared after the
    # record) would ship un-audited width — so every tracked path is
    # re-read HERE, after the helper exited and before pkm wires it up.
    # Manifests without the field (pre-field helpers) default to the
    # tree-wide 64-bit contract; "mixed" waives the width check by
    # explicit declaration. A mismatch refuses the wire-up (files stay on
    # disk for debugging — the same posture as an allowlist violation).
    elf_class = manifest.get("elf_class", "64")
    if elf_class not in ("64", "32", "mixed"):
        return None, f"invalid elf_class {elf_class!r} (valid: 64, 32, mixed)"
    if elf_class != "mixed":
        want = 2 if elf_class == "64" else 1
        elf_bad = []
        for path in files:
            if not isinstance(path, str):
                continue
            try:
                with open(os.path.realpath(path), "rb") as fh:
                    head = fh.read(5)
            except OSError:
                continue  # absent/unreadable at wire-up: not a width violation
            if head[:4] == b"\x7fELF" and head[4] != want:
                found = "32" if head[4] == 1 else "64"
                elf_bad.append(f"{path} ({found}-bit)")
                if len(elf_bad) >= 5:
                    break
        if elf_bad:
            return None, (
                f"ELF word-size mismatch vs the helper's elf_class={elf_class} "
                f"contract at wire-up time: {', '.join(elf_bad)}"
            )

    return manifest, None


def _unlink_existing_file_or_link(target):
    """Unlink ``target`` iff it is an existing REGULAR file or SYMBOLIC LINK
    (never a directory), so the regular-file member written next lands as a
    fresh file AT ``target``.

    Two defects share this one remedy.

    ETXTBSY: opening a currently-executing binary for writing raises OSError
    ETXTBSY, so the old inode is removed first (the running process keeps its
    own reference to it).

    A link at the member's path: tarfile writes a regular-file member with
    open(path, "wb"), which FOLLOWS a symlink standing at that path, so the
    member's bytes went into whatever file the link named. Measured on a build
    root 2026-10-13: one package's archive carried a regular file at
    usr/bin/typer, another installed package owned a link there into its own
    tree, and the deploy rewrote that package's /usr/lib/erlang/bin/typer with
    the first package's script. Unlinking removes the link itself; the file it
    names is never opened.

    Directories keep tarfile's own semantics (a directory member over an
    existing directory or a directory link is the UsrMerge case). A regular
    file that vanishes or cannot be removed is tolerated as before: the
    extract that follows writes it in place or reports its own error. A link
    that cannot be removed is NOT tolerated — the member would be written
    through it — so the OSError propagates and the extract stops;
    _safe_extract_tar reports it. Only a link removed concurrently between the
    lstat and the unlink is tolerated, because nothing stands at the path then.
    """
    try:
        st = os.lstat(target)
    except OSError:
        return
    if stat.S_ISLNK(st.st_mode):
        try:
            os.unlink(target)
        except FileNotFoundError:
            pass
        return
    if stat.S_ISREG(st.st_mode):
        try:
            os.unlink(target)
        except OSError:
            pass


def _usrmerge_remaps(check_root):
    """The UsrMerge prefix remaps a deploy onto ``check_root`` applies.

    Detect UsrMerge symlinks so archive members can be remapped from <dir>/*
    to <symlink-target>/*. Only top-level dirs that are CONVENTIONALLY
    remapped under FHS UsrMerge are considered. If the check-root's /<entry>
    doesn't exist or isn't a symlink, no remap happens for that prefix.
    Returns {entry: target}, e.g. {"lib": "usr/lib"}. Applied to member paths
    by _member_target_path only.
    """
    remaps = {}
    for entry in ("lib", "lib64", "bin", "sbin"):
        link = Path(check_root) / entry
        if link.is_symlink():
            target = os.readlink(str(link))
            # Conventional UsrMerge targets are relative (e.g., "usr/lib").
            # Absolute targets would point outside dest at extraction time;
            # only accept relative for safety.
            if not target.startswith("/"):
                # Strip trailing slash if any; normalize.
                remaps[entry] = target.rstrip("/")
    return remaps


def _member_target_path(name, remaps):
    """The path, relative to the root, at which the extract lands the archive
    member ``name``; None for a top-level entry that ``remaps`` (from
    _usrmerge_remaps) replaces, which the deploy drops so the target keeps
    its link.

    One definition for every reader of where a member lands: the pre-check
    that reads an archive's headers (_archive_kinds), both extracts
    (_safe_extract_tar renames each member to this path before tarfile writes
    anything, and tests its exclusions on it), and install()'s directory and
    ownership passes. The extract accepts one member under several spellings
    — ./usr/bin/../bin/y, ./usr//bin/./y, /usr/bin/y, and ./bin/../bin/y
    where /bin links to usr/bin — and each lands at, and is compared at, one
    path: usr/bin/y. Measured 2026-10-13: the header read kept the spelling
    as written, found no owner for usr/bin/../bin/y, and an upgrade removed
    the installed release before install() refused against usr/bin/y.

    Leading slashes go, as tarfile's data filter drops them; `.` and `..`
    segments and repeated slashes are resolved as written
    (os.path.normpath); then a top-level prefix the target links elsewhere
    is replaced by the link's target. Resolving first means usr/../bin/y
    still meets the remap. A path that climbs out of the root keeps its
    leading `..` (_climbs_out), and the extract refuses it.
    """
    rel = os.path.normpath(name.lstrip("/"))
    for prefix, redirect in remaps.items():
        if rel == prefix:
            return None
        if rel.startswith(prefix + "/"):
            return os.path.normpath(redirect + rel[len(prefix):])
    return rel


# What the command line asks before files that no package's record owns are
# replaced: a callable taking (package name, root-relative paths) and
# returning True to go on. None, the default, is every caller with no person
# to ask. A fresh install still names the files and goes on. A replacement
# needs an answer before removal, or an explicit --yes.
_UNOWNED_FILES_QUESTION = None
_REPLACEMENT_ASSUME_YES = False


def set_unowned_files_question(question, *, assume_yes=False):
    """Set, or with None clear, what is asked before an install replaces
    files that no package's record owns."""
    global _UNOWNED_FILES_QUESTION, _REPLACEMENT_ASSUME_YES
    _UNOWNED_FILES_QUESTION = question
    _REPLACEMENT_ASSUME_YES = assume_yes


def files_no_record_owns(db, root, file_list, not_placed=(), besides=None,
                         *, link_targets=None, replacing=None):
    """The files of ``file_list`` that are on the disk already and that no
    installed package's record owns: what this install would lay its own
    files over without anybody having been told.

    Directories are not counted (a directory that exists is entered, never
    replaced), nor are the paths this install does not place (``not_placed``:
    a protected configuration file stays as the person left it), nor the
    compiled caches under __pycache__, which pkm clears before every deploy
    and the interpreter rewrites. A symbolic link already carrying the
    incoming target is unchanged. During replacement the outgoing text
    manifest can also establish ownership of a link.
    """
    root = Path(root)
    skip = {str(entry).strip("/") for entry in not_placed}
    manifest_paths = None
    found = []
    for entry in file_list:
        rel = entry.strip("/")
        if entry.endswith("/") or not rel or rel in skip:
            continue
        if "/__pycache__/" in f"/{rel}" and rel.endswith(".pyc"):
            continue
        target = root / rel
        if not os.path.lexists(target):
            continue
        if os.path.islink(target):
            # Compare link text, never the object a chain of links reaches.
            if link_targets is not None and link_targets.get(rel) == os.readlink(target):
                continue
            if replacing:
                # Removal also honors the outgoing text manifest, including
                # links to directories absent from the database file rows.
                if manifest_paths is None:
                    from .remover import PackageRemover
                    row = db.get_installed(replacing) or {}
                    manifest_paths = PackageRemover(db, root)._manifest_recorded_paths(
                        replacing, row.get("version"))
                if rel in manifest_paths:
                    continue
        elif os.path.isdir(target):
            continue
        if _a_package_owns(db, rel, besides=besides):
            continue
        found.append(rel)
    return found


def unowned_files_line(name, paths):
    """The ONE line that says it, the same wherever it is printed, so a log
    of many installs can be counted by it."""
    count = len(paths)
    return (f"pkm: installing {name} replaces {count:,} "
            f"file{'' if count == 1 else 's'} already on the disk that no "
            f"package's record owns (the first: /{paths[0]}).")


def kept_files_answer(name, paths, undone):
    """What a no to the question says, the same for an install, a reinstall,
    an upgrade and a second try: what stays, and the way on."""
    files = "file" if len(paths) == 1 else "files"
    return (f"You kept your {files}, so {name} was not {undone}. Nothing was "
            f"changed. To go on, move the {files} away and run the same "
            f"command again.")


def _a_package_owns(db, rel, besides=None):
    """True when an installed package's record names this root-relative
    path, as a file or as a directory. The row of ``besides`` does not
    count: a stopped install's own row, written with its file list before
    its first file and marked unfinished, names what that install placed
    and is no other package's claim on it."""
    return db.conn.execute(
        "SELECT 1 FROM files WHERE path IN (?, ?) AND package_id NOT IN "
        "(SELECT id FROM installed WHERE name = ?) LIMIT 1",
        (rel, rel + "/", besides)).fetchone() is not None


def _a_stopped_install_of(db, root, name):
    """True when the record standing under ``root`` is a stopped install of
    ``name`` (pkm/journal.py)."""
    record = journal.standing(db, root)
    return (bool(record) and not record.get("unreadable")
            and record.get("operation") == journal.INSTALL
            and record.get("package") == name)


def take_out_stopped_install(db, root, record):
    """Remove what a stopped install placed (pkm/journal.py).

    Every file its record names goes, unless it was on the disk before that
    install began or an installed package's record owns it; then the
    directories the install made, deepest first, where they are empty. A path
    that climbs out of the root is never touched. Returns (removed, left):
    the files removed, and the files the record names that stay.

    The record stands in the root's tree, so under a root other than / every
    name it holds is first proven to stay inside the root
    (rootpaths.inside): a name that climbs above the root, or that a link on
    its way leads out of it, raises LeavesTheRoot before anything is removed.
    """
    root = Path(root)
    name = record.get("package")
    for entry in record.get("files", []):
        if entry.strip("/"):
            rootpaths.inside(root, root / entry.strip("/"), follow_the_last=False)
    before = {entry.strip("/") for entry in record.get("pre_existing", [])}
    removed = left = 0
    directories = []
    for entry in record.get("files", []):
        rel = entry.strip("/")
        if not rel or _climbs_out(rel):
            continue
        if entry.endswith("/"):
            directories.append(rel)
            continue
        target = root / rel
        if not os.path.lexists(target):
            continue
        if rel in before or _a_package_owns(db, rel, besides=name):
            left += 1
            continue
        try:
            os.remove(target)
            removed += 1
        except OSError:
            left += 1
    for rel in sorted(directories, key=lambda d: d.count("/"), reverse=True):
        if rel in before or _a_package_owns(db, rel, besides=name):
            continue
        try:
            os.rmdir(root / rel)
        except OSError:
            pass    # it holds something else, or is gone already
    # The row the stopped run wrote before its first file, marked unfinished
    # (install()), is what it placed too: it goes with the files, so the
    # package reads as not installed, as the record's statement says. A row
    # that carries a replacement's mark is the build being replaced: it stays.
    row = db.get_installed(name)
    if (row and is_unfinished_install(row.get("degraded"))
            and not is_replacement_mark(row.get("degraded"))):
        db.remove_installed(name)
    return removed, left


def _climbs_out(rel):
    """True for a path from _member_target_path that lands above the root."""
    return rel == ".." or rel.startswith("../")


class _ArchiveRefused(ValueError):
    """An archive the extract refuses before writing anything, raised by the
    header read; the message names why."""


def _member_landings(members, remaps):
    """Each archive member as the extract lands it, read from the headers, in
    archive order: (member, path, kind, link). ``path`` is the one
    _member_target_path gives, or None for a member that lands nowhere (a
    top-level entry the remaps replace, the root entry, a path that climbs
    out, a hard link to an absolute path, which the data filter refuses).
    ``kind`` is "file", "link", "dir", "other" (a special file, which the
    data filter refuses), or "unresolved" for a hard link that names no
    member before it; ``link`` is a link's target as the archive writes it.

    A hard-link entry lands as what it names among the members before it,
    as tarfile resolves it: a regular file as a regular file, another hard
    link as what that one names, a directory as a directory, and a symbolic
    link as THAT LINK at the entry's own path. Measured on this Python
    (3.14.3) 2026-10-13: os.link follows the named link, so where it names a
    directory the link fails and tarfile falls back to extracting a copy of
    the named link — then chmods the entry's path, which follows the new
    link and re-modes the directory it names — and where it names a regular
    file the entry became a second name for that file. The extract now
    writes such an entry as the link itself (_safe_extract_tar's member
    filter), so the landing no longer depends on what the link names, and
    the header read keyed it as a regular file before. A hard link that
    names nothing made tarfile raise KeyError mid-extract.
    """
    landings = []
    seen = {}
    for member in members:
        rel = _member_target_path(member.name, remaps)
        if rel is None or rel == "." or _climbs_out(rel):
            landings.append((member, None, None, None))
            continue
        link = None
        if member.issym():
            kind, link = "link", member.linkname
        elif member.isdir():
            kind = "dir"
        elif member.islnk():
            if member.linkname.startswith("/"):
                landings.append((member, None, None, None))
                continue
            named = _member_target_path(member.linkname, remaps)
            kind, link = seen.get(named, ("unresolved", None))
        elif member.isfile():
            kind = "file"
        else:
            kind = "other"
        seen[rel] = (kind, link)
        landings.append((member, rel, kind, link))
    return landings


def _hard_link_naming_nothing(landings):
    """Why the extract refuses an archive with a hard-link entry that names
    no member before it, or None (see _member_landings: tarfile raised
    KeyError for it mid-extract). tar writes a hard link only after the
    file it names, so a pkm-built archive never carries one; the extract and
    the pre-check both refuse it, naming the entry and what it names."""
    unresolved = [(rel, member.linkname) for member, rel, kind, _ in landings
                  if kind == "unresolved"]
    if not unresolved:
        return None
    rel, named = unresolved[0]
    return (
        f"{len(unresolved)} of its hard-link entries name no member the "
        f"archive carries before them, so the extract cannot land them "
        f"(first: {_member_display_path(rel)}, a hard link to {named})"
    )


def _beneath_a_shipped_link(landings):
    """Why the extract refuses an archive with a member that lands beneath a
    symbolic link the same archive ships, or None when it has none.

    A member beneath such a link is written THROUGH it: an archive carrying
    usr/lib64 -> lib and then usr/lib64/y puts y at usr/lib/y, a path no
    member names. The header read cannot follow a link that does not exist
    yet, so it would key usr/lib64/y while the staged tree holds usr/lib/y
    (measured 2026-10-13: the pre-check found no owner, and an upgrade would
    have removed the installed release before install() refused). A
    pkm-built archive never carries such a member — tar archives a link to a
    directory as the link and does not descend into it — so the extract and
    the pre-check both refuse it, naming the member and the link. Only the
    archive's own links count, a hard-link entry naming one of them among
    them (_member_landings); the target's links are the deploy's business.
    Paths are the ones _member_target_path gives, whatever the order of the
    members.
    """
    landed = [rel for _, rel, _, _ in landings if rel is not None]
    links = {rel for _, rel, kind, _ in landings if kind == "link"}
    beneath = []
    for rel in landed if links else ():
        parts = rel.split("/")
        for i in range(1, len(parts)):
            if "/".join(parts[:i]) in links:
                beneath.append((rel, "/".join(parts[:i])))
                break
    if not beneath:
        return None
    count = len(beneath)
    path, link = beneath[0]
    return (
        f"{count} of its members would land beneath "
        f"a symbolic link the same archive ships and be written through it "
        f"to a path the archive does not name (first: "
        f"{_member_display_path(path)} beneath the link "
        f"{_member_display_path(link)})"
    )


def _symlink_target(rel, link, root_level, remaps):
    """Apply the deployment rewrites before tarfile filters a symbolic link."""
    if link.startswith("/"):
        return os.path.relpath(link.lstrip("/") or ".", os.path.dirname(rel) or ".")
    if root_level and link:
        return _member_target_path(link, remaps) or link
    return link


def _archive_kinds(archive_path, root, name, *, link_targets=None):
    """An archive's non-directory entries as they will land on ``root``, read
    from its headers without extracting or writing anything, and the
    predecessors its staged manifest declares it supersedes.

    Returns ({path: "file" | "link"}, [predecessor, ...]). Each path is the
    one the extract lands the member at (_member_target_path), so it
    compares with the rows install() records from its staged tree; a member
    that climbs out of the root lands nowhere and the extract refuses it.
    Archive metadata is left out as it is there. A hard-link entry counts as
    what it lands as (_member_landings): a regular file, a link where it
    names a link, and nothing where it names a directory. The manifest read
    is the one install() reads: the first, in sorted order, of
    var/lib/igos/packages/<name>-*.

    Raises _ArchiveRefused for an archive the extract refuses outright: one
    with a hard link that names nothing (_hard_link_naming_nothing) or a
    member beneath a link it ships (_beneath_a_shipped_link).
    """
    remaps = _usrmerge_remaps(root)
    manifest_dir = "var/lib/igos/packages/"
    kinds = {}
    manifests = {}
    with tarfile.open(str(archive_path), "r:gz") as tf:
        landings = _member_landings(tf.getmembers(), remaps)
        refused = (_hard_link_naming_nothing(landings)
                   or _beneath_a_shipped_link(landings))
        if refused:
            raise _ArchiveRefused(refused)
        for member, rel, kind, link in landings:
            if rel is None or kind == "dir" or _is_archive_metadata(rel):
                continue
            kinds[rel] = "link" if kind == "link" else "file"
            if link_targets is not None:
                if kind == "link":
                    root_level = "/" not in _member_target_path(member.name, {})
                    # tarfile.data_filter normalizes the rewritten target.
                    link_targets[rel] = os.path.normpath(
                        _symlink_target(rel, link, root_level, remaps))
                else:
                    link_targets.pop(rel, None)
            leaf = rel[len(manifest_dir):]
            if (member.isfile() and rel.startswith(manifest_dir)
                    and "/" not in leaf and leaf.startswith(f"{name}-")):
                manifests[rel] = member
        supersedes = []
        if manifests:
            fh = tf.extractfile(manifests[sorted(manifests)[0]])
            text = fh.read().decode("utf-8", "replace") if fh else ""
            for line in text.splitlines():
                if line.startswith("SUPERSEDES:"):
                    value = line.split(":", 1)[1]
                    supersedes = [s.strip() for s in value.split(",") if s.strip()]
                    break
    return kinds, supersedes


def _archive_recorded_directory(db, rel):
    """Was this directory in an active archive before this install?"""
    return db.conn.execute(
        "SELECT 1 FROM files f JOIN installed i ON i.id = f.package_id "
        "WHERE f.path = ? AND f.is_dir = 1 AND f.is_generated = 0 "
        "AND (f.source IS NULL OR f.source = 'archive') "
        "AND i.install_method = 'archive' AND i.superseded_by IS NULL LIMIT 1",
        (rel,)).fetchone() is not None


def _prepare_directory(root, rel, mode, recorded):
    """Set the directory's mode before the first file can appear inside it.

    Walk from the install root with directory descriptors. A link is never
    a directory whose permissions the package can change. The deploy has
    already remapped the system's top-level links and filtered this name.
    """
    flags = os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(root, os.O_PATH | os.O_DIRECTORY)
    try:
        # Preserve an existing in-root parent link, just as tarfile does.
        # Open the resolved components without following any further links.
        parent, leaf = os.path.split(rel)
        resolved = (root / parent).resolve()
        if not resolved.is_relative_to(root):
            raise OSError("directory parent outside the install root")
        for part in resolved.relative_to(root).parts:
            try:
                child = os.open(part, os.O_PATH | flags, dir_fd=fd)
            except FileNotFoundError:
                # An archive may omit an intermediate directory altogether.
                os.mkdir(part, 0o755, dir_fd=fd)
                child = os.open(part, os.O_PATH | flags, dir_fd=fd)
            os.close(fd)
            fd = child
        try:
            os.mkdir(leaf, mode & 0o755, dir_fd=fd)
        except FileExistsError:
            # Only the same directory, still at the old default, may be
            # tightened. Any other existing mode belongs to the machine.
            before = recorded.get(rel)
            if before is None or mode == 0o755:
                return
        else:
            # The creation mask can be more restrictive than the package.
            # Retain that restriction when setting sticky or setgid.
            before = os.stat(leaf, dir_fd=fd, follow_symlinks=False)
            mode &= before.st_mode | stat.S_ISVTX | stat.S_ISGID
            if stat.S_IMODE(before.st_mode) == mode:
                return
        directory = os.open(leaf, os.O_RDONLY | flags, dir_fd=fd)
        try:
            current = os.fstat(directory)
            if (not os.path.samestat(before, current)
                    or before.st_mode != current.st_mode):
                raise OSError("directory changed during install")
            os.fchmod(directory, mode)
            actual = stat.S_IMODE(os.fstat(directory).st_mode)
            if actual != mode:
                raise OSError(f"expected {mode:04o}, found {actual:04o}")
        finally:
            os.close(directory)
    except OSError as error:
        raise OSError(f"cannot set directory mode for /{rel}: {error}") from error
    finally:
        os.close(fd)


def _safe_extract_tar(archive_path, dest, exclude_paths=None, usrmerge_root=None,
                      reporter=None, counted_as="unpacked", recorded_dirs=None):
    """Extract a .tar.gz archive to dest using the PEP 706 'data' filter
    with two pkm-specific relaxations applied via a member-rewriting wrapper.

    H-022: path-traversal hardening for archive extraction.
    Replaces the legacy subprocess `tar -xzf` invocation which had no built-in
    protection against `../` members, absolute-path members, or escape-via-
    symlink. The 'data' filter (PEP 706, available since Python 3.12 and
    default in 3.14+) blocks:
      - members with absolute paths (after leading-slash strip)
      - members whose resolved path escapes dest
      - hard/symbolic links targeting outside dest
      - device/character/block/fifo special files
      - setuid/setgid/sticky bits (caller restores selectively where the
        original archive metadata indicates the bit is intentional)
      - uid/gid/uname/gname (set to None — matches the legacy
        --no-same-owner GNU tar flag)
      - non-rw group/other permissions on regular files (matches the
        legacy --no-same-permissions GNU tar flag)

    Pkm-specific relaxations (added 2026-05-26 after install attempt #10
    surfaced 27 packages failing extraction in two classes):

    1. Absolute-path symlinks are REWRITTEN to relative-equivalent BEFORE
       the data_filter sees them. Many packages ship symlinks like
       `./var/lib/dbus/machine-id -> /etc/machine-id` (absolute target).
       The data_filter rejects these as path-traversal attempts because at
       extraction time the symlink would resolve to the LIVE system's
       /etc/machine-id, not the target's. But semantically, when the target
       is BOOTED (becomes /), the absolute target resolves to the target's
       own /etc/machine-id — correct behavior. Rewriting to relative form
       (e.g., `../../../etc/machine-id`) preserves the runtime semantics
       (same resolved path when booted) while satisfying data_filter
       (the symlink resolves WITHIN dest). 24-of-27 install attempt #10
       failures had this exact shape.

    2. Top-level dirs colliding with target symlinks are REMAPPED to the
       symlink's target prefix. Packages can ship `./lib/*` as a real dir
       when they were built against a chroot that had /lib as a real dir;
       on a target with `/lib -> usr/lib` (the UsrMerge convention bash's
       archive establishes), extracting `./lib/foo.so` would overwrite the
       /lib symlink with a real dir + drop foo.so in it. The
       previously-extracted /usr/lib contents become invisible. Solution:
       transparently remap `./lib/*` → `./usr/lib/*` (and same for lib64,
       bin, sbin) so the file lands at the symlinked location. 3-of-27
       install attempt #10 failures had this shape.

    Both relaxations PRESERVE the original H-022 invariant: after rewrite,
    every member's resolved path still falls WITHIN dest, so data_filter's
    other checks (device files, setuid, group perms, etc.) continue to
    protect the extraction. The relaxations are NOT a security regression;
    they correct two cases where PEP 706 'data' was too conservative for
    OS-distribution packaging workloads (it's tuned for "untrusted download
    from internet", not "our own build pipeline's signed binary archives").

    Fail-closed: any FilterError still aborts extraction and returns
    (False, message). The on-disk state at failure may be partially-
    extracted; the caller is responsible for cleanup (typically the staging
    tmpdir which gets rmtree'd in the finally clause of install()).

    Args:
        archive_path: Path to .tar.gz archive.
        dest: Path to extraction root (must exist).
        exclude_paths: Optional iterable of archive-relative member names
            to skip. Used by the deploy-extract path to drop .PKGINFO +
            package.yml (H-008 archive-metadata files) and Q4
            config-protected /etc/* paths.
        reporter: Optional; with one, a long extract shows its count while
            it runs (pkm.progress.CountProgress): the entries read from the
            archive while its list is read, then how many of them are
            written, against the archive's own total, with a bar on a
            terminal. An extract that ends inside the heartbeat's wait
            (pkm.progress.HEARTBEAT_AFTER) prints nothing: the caller's
            declaration line is its whole report.
        counted_as: The word the written entries are counted under
            ("unpacked" for the staging tree, "written into place" for the
            deploy).
        recorded_dirs: Previous archive directories eligible for tightening,
            by path and stat result. None for staging, where the installer
            must be able to inspect the whole tree.

    Returns:
        (success: bool, message: str). On success, message is empty. On
        FilterError, message names the offending member; on other
        tar/OS errors, message includes the underlying error text.
    """
    exclude_set = frozenset(exclude_paths or ())
    # UsrMerge detection: when usrmerge_root is provided (caller is the
    # staging extract, which extracts to a tmpdir but needs to remap based
    # on the INSTALL target's symlinks), use it. Otherwise (e.g., the
    # deploy extract that goes straight to self.root), dest IS the target
    # — use it.
    usrmerge_check_root = Path(usrmerge_root) if usrmerge_root is not None else Path(dest)
    usrmerge_remaps = _usrmerge_remaps(usrmerge_check_root)
    # What each hard-link entry names, read from the headers before anything
    # is written (_member_landings): the filter writes an entry that names a
    # symbolic link as that link and one that names a directory as a
    # directory, as the header read counts them.
    hard_link_landings = {}
    # The two counts of a long extract (see `reporter` above); each is None
    # for a caller with no reporter and once it has been closed.
    listing = writing = None

    def _count(label, total=None):
        if reporter is None:
            return None
        from . import progress as _progress
        meter = _progress.CountProgress(
            label, total=total,
            stream=getattr(reporter, "stream", None),
            level=getattr(reporter, "level", None),
            quiet_for=_progress.HEARTBEAT_AFTER)
        # No heartbeat of its own: the count moves at every entry, and a
        # repeated line could say nothing more about one very large entry.
        return meter

    def counted_members(members):
        # Count headers, not calls to the filter. tarfile can filter a
        # directory again when restoring its attributes after extraction.
        for member in members:
            yield member
            if writing is not None:
                writing.advance(1)

    def member_filter(member, path):
        # The path this member lands at, BEFORE anything else reads its name:
        # the exclusion test below, the rename, the link handling and the
        # data filter all see this one path (_member_target_path), and so do
        # the header read and install()'s later passes. Real archives are
        # built `tar -C <dest> -czf <archive> .` (pkg-functions.sh
        # pkg_archive), so every member is stored `./`-prefixed
        # (`./.PKGINFO`, `./etc/foo.conf`) while exclude_set holds bare paths
        # (_ARCHIVE_METADATA_FILES + the config-protect paths install() reads
        # from its staged tree). A raw `member.name in exclude_set` test
        # MISSED every real-archive member — leaking .PKGINFO/package.yml onto
        # the root (work-plan 1.20) and clobbering the exact user-edited /etc
        # files the Q4 config-protection plan meant to --exclude — and
        # stripping only './' still missed ./etc//foo.conf, which lands at
        # etc/foo.conf (measured 2026-10-13: the edited file was overwritten).
        _rel = _member_target_path(member.name, usrmerge_remaps)
        if _rel is None:
            return None  # a top-level entry the target links elsewhere; it keeps its link
        if _climbs_out(_rel):
            # Refused whatever the destination: from / the data filter would
            # read ../x as /x, and through a link the archive itself ships a
            # path that climbs out as written can resolve back inside.
            raise tarfile.OutsideDestinationError(member, os.path.join(path, _rel))
        if _rel in exclude_set:
            return None
        # An excluded DIRECTORY excludes its subtree. exclude_set holds exact
        # names, which is right for .PKGINFO and for config-protect paths, but
        # `.scripts/post_install.sh` would sail past an exact-name test and land
        # on the root — the same leak class the './'-stripping above closed, one
        # directory level up.
        #
        # Driven off exclude_set rather than off a module constant, and that
        # distinction is load-bearing: this filter serves BOTH the staging
        # extract and the deploy extract. Staging is exactly where pkm reads
        # .PKGINFO and fires .scripts/<event>.sh from, so a filter that dropped
        # metadata unconditionally would silently stop every sealed hook from
        # ever running. The caller says what to drop; only the deploy call drops
        # metadata.
        _parts = _rel.split("/")
        for _i in range(1, len(_parts)):
            if "/".join(_parts[:_i]) in exclude_set:
                return None

        # Relaxation #2: UsrMerge top-level-dir remap, carried by _rel. The
        # member is renamed to it BEFORE the absolute-symlink rewrite so the
        # rewritten member.name is consistent throughout the rest of the
        # filter, and tarfile writes the member at exactly the path every
        # other reader names.
        #
        # Both member.name AND member.linkname need remapping. The name
        # tells tar where to WRITE the entry; linkname tells tar what
        # path the entry POINTS AT (for hardlinks and relative symlinks).
        # gdk-pixbuf-pass2 surfaced the case: a hardlink at
        # `usr/lib/gdk-pixbuf-2.0/.../foo.so` pointing at
        # `lib/gdk-pixbuf-2.0/.../foo.so` (the real-file member). If we
        # only remap the real file's name (lib/* -> usr/lib/*) and not
        # the hardlink's linkname, tar's hardlink-resolution looks up
        # the pre-remap path "lib/..." and raises KeyError.
        _is_root_level = "/" not in _member_target_path(member.name, {})
        member.name = _rel

        # A hard-link entry that names the archive's own symbolic link IS
        # that link at the entry's path, and one that names a directory is a
        # directory (_member_landings). Left a hard link, tarfile's os.link
        # follows the named link: for a link to a directory it falls back to
        # a copy of the link and then chmods the entry's path THROUGH it,
        # re-moding the directory the link names; for a link to a file the
        # entry becomes a second name for that file. Written as the link
        # itself it takes the link's own target text, and every check below
        # (the root-level remap, the absolute-target rewrite, the data
        # filter) reads it at the entry's own path.
        if member.islnk():
            _kind, _link = hard_link_landings.get(id(member), (None, None))
            if _kind == "link":
                member.type = tarfile.SYMTYPE
                member.linkname = _link
            elif _kind == "dir":
                member.type = tarfile.DIRTYPE
                member.linkname = ""

        # Hardlinks + same-tree relative symlinks: remap linkname too.
        # Absolute symlink targets become relative to the deployed parent.
        #
        # The two kinds do NOT get the same treatment, because their
        # linknames are not the same kind of path.
        #
        # A hardlink's linkname names another MEMBER OF THE ARCHIVE, from
        # the archive root, at whatever depth the hardlink sits — that is
        # the gdk-pixbuf-pass2 case the comment above describes, and tar
        # raises KeyError if the linkname is not remapped along with the
        # member it names. So hardlinks are remapped at any depth.
        #
        # A symlink's relative linkname is resolved against the directory
        # the SYMLINK ITSELF sits in. Only at the root are that directory
        # and the archive root the same, so only there does a root-relative
        # remap say anything true about the link. Applied deeper it rewrites
        # a target that was already correct into one that is not: measured
        # 2026-09-20, the GPU compiler package's `opt/rocm/llvm -> lib/llvm`
        # (its own sibling, /opt/rocm/lib/llvm) was installed as
        # `-> usr/lib/llvm`, meaning /opt/rocm/usr/lib/llvm, which does not
        # exist. The link was created and the install verified, so nothing
        # objected; the broken target surfaced only when a person followed
        # it. The depth is read from the member's path BEFORE the remap (the
        # same function with no remaps, above the rename) — remapping turns a
        # one-segment name into two.
        if member.issym():
            member.linkname = _symlink_target(
                member.name, member.linkname, _is_root_level, usrmerge_remaps)
        elif member.linkname and not member.linkname.startswith("/"):
            remapped_link = _member_target_path(member.linkname, usrmerge_remaps)
            if remapped_link is not None:
                member.linkname = remapped_link

        result = tarfile.data_filter(member, path)
        # Unlink-before-write. data_filter has now confirmed this member
        # resolves WITHIN dest, so it is safe to touch the on-disk target. If a
        # REGULAR FILE or a SYMBOLIC LINK already stands there, unlink it first
        # so extractall creates a FRESH regular file at the member's own path
        # instead of open()-ing what is there for writing.
        #
        # A regular file: overwriting a currently-RUNNING binary in place
        # raises OSError ETXTBSY ("Text file busy") — the redeploy-over-a-
        # live-binary case that stranded the llama-cpp r2 deploy (2026-07-07).
        # Unlinking a running executable is safe: the kernel keeps the old inode
        # alive for the running process while the new content lands at a new
        # inode. Every mainstream package manager unlinks first for this reason.
        #
        # A link: open(path, "wb") follows it, so the member's bytes would be
        # written into the file the link names — another package's file, as
        # measured on a build root 2026-10-13 — or would create a file at the
        # path a dangling link names. Removing the link first means a member is
        # only ever written at its own path.
        #
        # Directories keep tarfile's own handling (the UsrMerge directory
        # links depend on it). A link MEMBER needs nothing here: tarfile
        # already unlinks whatever stands at a link member's path before it
        # creates the link.
        if result is not None and result.isreg():
            _unlink_existing_file_or_link(os.path.join(path, result.name))
        return result

    try:
        with tarfile.open(str(archive_path), "r:gz") as tf:
            # Capture the member objects BEFORE extractall so the correction
            # pass below sees the same (filter-remapped) names extractall used.
            # Reading the list is a pass over the whole archive, and on a
            # large one it is long: with a reporter it is counted as it goes.
            listing = _count("read from the archive")
            if listing is not None:
                for _ in tf:
                    listing.advance(1)
                listing.close(listing.DONE)
                listing = None
            members = tf.getmembers()
            landings = _member_landings(members, usrmerge_remaps)
            refused = (_hard_link_naming_nothing(landings)
                       or _beneath_a_shipped_link(landings))
            if refused:
                return False, (
                    f"Archive refused before anything was extracted: "
                    f"{refused}. A member is only ever written at its own path."
                )
            hard_link_landings.update(
                (id(m), (kind, link)) for m, _, kind, link in landings
                if m.islnk())
            if recorded_dirs is not None:
                # tarfile's data filter deliberately clears directory modes.
                # Use its accepted names and exclusions, keeping the original
                # permissions separately. Files can precede their parents.
                modes = {}
                for member, rel, kind, _ in landings:
                    if kind != "dir":
                        continue
                    directory = member.replace(deep=False)
                    directory.type = tarfile.DIRTYPE
                    directory.linkname = ""
                    if member_filter(directory, str(dest)) is None:
                        continue
                    prior = modes.get(rel, 0o755)
                    access = prior & member.mode & 0o755
                    flags = (prior | member.mode) & (stat.S_ISVTX | stat.S_ISGID)
                    modes[rel] = access | flags
                root = Path(dest).resolve(strict=True)
                for rel in sorted(modes, key=lambda path: path.count("/")):
                    _prepare_directory(root, rel, modes[rel], recorded_dirs)
            writing = _count(counted_as, total=len(members))
            tf.extractall(path=str(dest), members=counted_members(members),
                          filter=member_filter)
            _restore_symlink_target_modes(members, dest)
            if writing is not None:
                writing.close(writing.DONE)
                writing = None
        return True, ""
    except tarfile.FilterError as e:
        offending_member = getattr(e, "member", None)
        offending = offending_member.name if offending_member is not None else "<unknown>"
        return False, (
            f"Archive contains unsafe member ({offending}): {e}. "
            "Refusing to extract — archive may be malicious or corrupt."
        )
    except (tarfile.TarError, OSError) as e:
        return False, f"Failed to extract archive: {e}"
    finally:
        # A count still open here was stopped: by a refusal, an error, or an
        # interrupt on its way out. Its line is closed before anything else
        # is printed.
        for _open in (listing, writing):
            if _open is not None:
                _open.close("stopped")


def _purge_stale_bytecode(root, file_list):
    """Delete cached bytecode for every Python module in ``file_list``.

    CPython keeps a module's compiled form at
    ``<dir>/__pycache__/<stem>.<tag>.pyc``. It normally invalidates that
    cache by comparing the source's recorded modification time and size —
    but a deployed file's timestamp comes from the archive, not from the
    moment it landed, so a replaced module can present the same (mtime,
    size) pair the stale cache was built against and the interpreter loads
    the OLD code with nothing to indicate it did. That was measured on a
    installed system 2026-08-06: an upgraded package executed pre-upgrade code
    twelve seconds after its own deploy.

    Removing the compiled copy makes the question moot: with no cache entry
    the interpreter must read the source that is actually on disk. This is
    the one mechanism that does not depend on getting cache invalidation
    right, which is why it is the one chosen.

    Nothing here is allowed to fail an install. A cache file that cannot be
    removed is reported, not fatal: the package's own files are correct, the
    condition worth surfacing is that a stale compiled copy of one of them
    may still be executed.

    Args:
        root: install root (Path or str) the file_list paths are relative to.
        file_list: tracked entries, POSIX-relative, '/'-suffixed for dirs.

    Returns:
        list[str] — absolute paths of the cache files actually removed.
    """
    removed = []
    problems = []
    root = Path(root)
    seen_dirs = set()
    leads_out = set()
    for entry in file_list:
        if entry.endswith("/") or not entry.endswith(".py"):
            continue
        rel = entry.lstrip("/")
        try:
            src = root / rel
        except (TypeError, ValueError):
            continue
        cache_dir = src.parent / "__pycache__"
        # One directory listing per __pycache__, however many modules of the
        # package live in it.
        key = str(cache_dir)
        stem = src.stem
        if key not in seen_dirs:
            seen_dirs.add(key)
            try:
                rootpaths.inside(root, cache_dir)
            except rootpaths.LeavesTheRoot:
                # A link leads this cache out of the root: it is not the
                # package's to empty, nothing in it is removed, and the
                # warning below names it.
                leads_out.add(key)
                problems.append(f"{cache_dir}: a link leads it out of the "
                                f"install root, so nothing in it was removed")
                continue
            if not cache_dir.is_dir():
                continue
        elif key in leads_out or not cache_dir.is_dir():
            continue
        # Every tag CPython may have written for this module: the plain
        # `<stem>.cpython-NNN.pyc` and the optimized `.opt-N` variants. A
        # glob on the stem covers all of them without this code needing to
        # know which interpreter or optimization level wrote them.
        try:
            candidates = list(cache_dir.glob(f"{stem}.*.pyc"))
        except OSError as e:
            problems.append(f"{cache_dir}: {e}")
            continue
        for pyc in candidates:
            try:
                pyc.unlink()
                removed.append(str(pyc))
            except FileNotFoundError:
                pass          # already gone — the desired state
            except OSError as e:
                problems.append(f"{pyc}: {e}")
    if problems:
        print(
            f"  WARNING: {len(problems)} stale Python bytecode file(s) could "
            f"not be removed after deploy; an old compiled copy may still be "
            f"executed until they are: " + "; ".join(problems[:5]),
            file=sys.stderr,
        )
    return removed


def _shipped_bytecode_sources(file_list):
    """The Python sources an archive ships a compiled copy of.

    A compiled copy is ``<dir>/__pycache__/<stem>.<tag>.pyc`` or its
    ``.opt-N`` variant; the source it belongs to is ``<dir>/<stem>.py``.
    Returns the set of those source paths, relative like ``file_list``.
    """
    sources = set()
    for entry in file_list:
        if entry.endswith("/") or not entry.endswith(".pyc"):
            continue
        rel = entry.lstrip("/")
        parent, _, name = rel.rpartition("/")
        cache_dir, _, cache_name = parent.rpartition("/")
        if cache_name != "__pycache__":
            continue
        base = name[: -len(".pyc")]
        head, _, last = base.rpartition(".")
        if last.startswith("opt-") and last[4:].isdigit():
            base = head
        stem, _, tag = base.rpartition(".")
        if not stem or not tag:
            continue
        sources.add(f"{cache_dir}/{stem}.py" if cache_dir else f"{stem}.py")
    return sources


def _stamp_deployed_python_sources(root, file_list, skip=()):
    """Give each Python source this deploy wrote the deploy time as its
    modification time.

    CPython accepts a cached compiled copy while the source's recorded
    modification time (whole seconds) and size still match. The purge above
    drops the replaced module's copy from its directory's __pycache__, but an
    interpreter can keep its cache elsewhere: PYTHONPYCACHEPREFIX or
    ``-X pycache_prefix`` move every compiled file into a separate tree that
    no deploy can know. A deployed file's time comes out of the archive, so a
    new build that kept the old size and time left such an interpreter running
    the code the upgrade had just replaced — measured 2026-09-29 with a real
    interpreter: the upgraded module still answered with its old code. A time
    no cached copy was built against makes every such copy miss, wherever it
    lives. The purge stays: in __pycache__ it removes the stale copy whatever
    the times say, including after two deploys inside one second.

    A source whose archive ships its own compiled copy keeps the archive's
    time. That copy is checked against it, and a new time would make it stale:
    the first import able to write the directory — pkm runs as root — would
    rewrite a file pkm tracks and verifies by content. Under a cache prefix
    that shipped copy is never read, so such a module still runs its old code
    there when a new build keeps its size and whole-second time; closing that
    needs the build to change.

    Only regular files are touched and a symbolic link is never followed; the
    content is not changed. Paths in ``skip`` (config-protected files the
    deploy did not write) are left alone. Nothing here fails an install: a
    time that cannot be set is reported, like a purge that cannot remove.

    Args:
        root: install root (Path or str) the file_list paths are relative to.
        file_list: tracked entries, POSIX-relative, '/'-suffixed for dirs.
        skip: relative paths the deploy excluded.

    Returns:
        list[str] — the relative paths given the deploy time.
    """
    root = Path(root)
    real_root = os.path.realpath(root)
    shipped = _shipped_bytecode_sources(file_list)
    excluded = {p.lstrip("/") for p in skip}
    deployed_at = time.time_ns()
    stamped = []
    problems = []
    for entry in file_list:
        if entry.endswith("/") or not entry.endswith(".py"):
            continue
        rel = entry.lstrip("/")
        if rel in shipped or rel in excluded:
            continue
        path = root / rel
        try:
            st = os.lstat(path)
        except FileNotFoundError:
            continue
        except OSError as e:
            problems.append(f"{path}: {e}")
            continue
        if not stat.S_ISREG(st.st_mode):
            continue
        if os.path.commonpath([real_root, os.path.realpath(path)]) != real_root:
            problems.append(f"{path}: resolves outside the install root")
            continue
        try:
            os.utime(path, ns=(st.st_atime_ns, deployed_at),
                     follow_symlinks=False)
            stamped.append(rel)
        except OSError as e:
            problems.append(f"{path}: {e}")
    if problems:
        print(
            f"  WARNING: {len(problems)} deployed Python source(s) kept the "
            f"archive's modification time; an interpreter with a bytecode "
            f"cache prefix may run a stale compiled copy of them: "
            + "; ".join(problems[:5]),
            file=sys.stderr,
        )
    return stamped


# The id at and above which an account is an ORDINARY one rather than a system
# account. It is the same line igos-build/builder.py's _force_root_ownership
# draws when it forces root:root on staged content, and the UID_MIN/GID_MIN the
# shipped login.defs sets. An archive member recording an owner at or above it
# is the building account's ownership leaking into the package, never a service
# account a recipe meant to ship.
_ORDINARY_ID_MIN = 1000


def _member_display_path(name):
    """The absolute path a message should name for an archive member.

    Archive members are recorded with a leading `./`, so the plain
    f"/{name.lstrip('/')}" this block used to write produced `/./usr/bin` in
    every warning — a path no one can paste into a command. Normalising first
    gives the path as it exists on the target.
    """
    return "/" + os.path.normpath(name).lstrip("./").lstrip("/")


def _staged_kinds(staging):
    """Every non-directory entry of a staged archive tree, as {path: kind}.

    ``kind`` is "link" for a symbolic link, whatever it names (a link to a
    directory included), and "file" for any other entry that is not a
    directory. Paths are relative to the staging root, as in the install's
    file list, and archive metadata is left out as it is there.
    """
    kinds = {}
    for here, dirs, files in os.walk(staging):
        for entry in dirs + files:
            full = os.path.join(here, entry)
            rel = os.path.relpath(full, staging)
            if _is_archive_metadata(rel):
                continue
            mode = os.lstat(full).st_mode
            if stat.S_ISLNK(mode):
                kinds[rel] = "link"
            elif not stat.S_ISDIR(mode):
                kinds[rel] = "file"
    return kinds


_KIND_WORDS = {"file": "a regular file", "link": "a symbolic link"}


def _kind_change_refusal(name, kind_changes, shown=10):
    """The refusal for an archive that would change the kind of a file another
    installed package owns: each such path with its owner (the first
    ``shown`` of them, then the count of the rest)."""
    count = len(kind_changes)
    lines = [
        f"  {_member_display_path(path)} is {_KIND_WORDS[existing]} owned by "
        f"{owner}; {name} ships {_KIND_WORDS[member]} there"
        for path, owner, member, existing in kind_changes[:shown]
    ]
    if count > shown:
        rest = count - shown
        lines.append(f"  and {rest} more path{'s' if rest != 1 else ''}")
    return (
        f"Refusing to install {name}: {count} of its paths would put a "
        f"different kind of file where another installed package owns one, "
        f"and that package would lose its file. Nothing was changed.\n"
        + "\n".join(lines)
    )


def _co_ownership_lines(co_owned):
    """One line per other package that already owns paths this install ships
    as the same kind of file: the owner, the count and the first path."""
    return [
        f"co-owned with {owner}: {len(paths):,} path"
        f"{'s' if len(paths) != 1 else ''}, the same kind of file in both "
        f"packages (first: {_member_display_path(paths[0])})"
        for owner, paths in sorted(co_owned.items())
    ]


def _read_target_ids(root):
    """name→id maps from the INSTALL TARGET's passwd/group databases (PI-Z11).

    Ownership restore must resolve archive uname/gname against the system
    being installed (self.root), never the host running pkm — a Forge install
    runs from the live ISO whose ids need not match the target's. Malformed
    lines are skipped; a missing file yields an empty table (every lookup
    then misses and the caller warns loudly per member).
    """
    users, groups = {}, {}
    for rel, table in (("etc/passwd", users), ("etc/group", groups)):
        try:
            text = (Path(root) / rel).read_text(encoding="utf-8",
                                                errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            parts = line.split(":")
            if len(parts) >= 3 and parts[0]:
                try:
                    table[parts[0]] = int(parts[2])
                except ValueError:
                    continue
    return users, groups


def _restore_symlink_target_modes(members, dest):
    """Undo CPython tarfile's symlink-follow chmod clobber.

    tarfile.extractall() applies os.chmod() to symlink members, and on Linux
    os.chmod() has no lchmod equivalent so it FOLLOWS the link. A relative
    symlink such as `sysinit.target.wants/cryptsetup.target -> ../cryptsetup.target`
    therefore chmods the REAL cryptsetup.target to the symlink's data_filter-
    clamped mode (0o777 & ~0o022 = 0o755) — silently making any unit file that
    is the target of an enable-symlink executable on every install. On the
    GBC002.6 install this turned exactly the 3 .target units with a
    sysinit.target.wants/ symlink (cryptsetup, imports, integritysetup) into
    0755, which systemd then warns about as "marked executable" (GBC003 G3-8B).

    Fix: after extraction, re-assert the intended mode (the mode the data
    filter assigned to that file's OWN member) on every real file that is the
    target of an in-archive relative symlink. Surgical — only files actually
    pointed at by a shipped symlink are touched; everything else is left exactly
    as extracted.

    `members` are the post-extractall member objects (each name already the
    path _member_target_path gives, set by member_filter); `dest` is the
    extraction root.
    """
    dest = Path(dest)
    try:
        dest_real = dest.resolve()
    except OSError:
        return

    # Dest-relative paths that some in-archive relative symlink points AT.
    targets = set()
    for m in members:
        if not m.issym():
            continue
        link = m.linkname or ""
        if not link or link.startswith("/"):
            continue  # absolute links are rewritten relative earlier; skip residual
        resolved = os.path.normpath(
            os.path.join(os.path.dirname(m.name), link)
        ).lstrip("/")
        if resolved and not resolved.startswith(".."):
            targets.add(resolved)
    if not targets:
        return

    for m in members:
        if not m.isfile():
            continue
        name = m.name.lstrip("/")
        if name not in targets:
            continue
        deployed = dest / name
        # Containment: the resolved deployed path must stay within dest.
        try:
            deployed.resolve().relative_to(dest_real)
        except (ValueError, OSError):
            continue
        if not deployed.exists() or deployed.is_symlink():
            continue
        try:
            intended = tarfile.data_filter(m, str(dest)).mode
        except Exception:  # noqa: BLE001 — fall back to the raw archive mode
            intended = m.mode & 0o7777
        try:
            os.chmod(deployed, intended)
        except OSError:
            continue


def deliberate_install_command(name, archive_path, root="/"):
    """The command that installs one local archive deliberately under loose
    trust, as pkm's own messages print it.

    It names the package, because `pkm install` requires one: the messages
    that printed `pkm install --archive PATH --archive-trust loose` printed a
    command that exits 2 (measured by a second reader, 2026-09-22). It names
    the install root whenever that is not "/", because the same command
    without it installs into the running system instead of the root the
    person was working on. Each part is quoted for a POSIX shell, so a path
    with a space in it stays one argument.
    """
    # A held copy (hold_named_archive) is pkm's own and is gone when the
    # command ends; the command a person can run names the file they named.
    archive_path = recorded_archive_path(archive_path)
    words = ["pkm"]
    if str(root) != "/":
        words += ["--root", str(root)]
    words += ["install", str(name), "--archive", str(archive_path),
              "--archive-trust", "loose"]
    return " ".join(shlex.quote(w) for w in words)


def _name_header_disagreement(filename, meta):
    """A sentence naming both builds when an archive's filename and its sealed
    header disagree; None when they agree or there is no header to compare.

    The filename is read against the header's own name and version, so a
    version whose upstream tail looks like a release is not mis-split. A
    release-less filename agrees with any header release: it asserts none.
    """
    header_name = (meta or {}).get("name")
    header_version = (meta or {}).get("version")
    if not header_name or not header_version:
        return None          # an archive from before headers: nothing to compare
    from .archive_names import parse_archive_filename
    header_version = str(header_version)
    header_release = meta.get("release")
    parsed = parse_archive_filename(filename, {header_name: header_version})
    if (parsed is not None and parsed.name == header_name
            and parsed.version == header_version
            and (parsed.release is None or parsed.release == header_release)):
        return None
    if parsed is None:
        said = "does not name a package archive"
    else:
        said = f"says {parsed.name} {parsed.version}" + (
            f" release {parsed.release}" if parsed.release is not None else "")
    rel = f" release {header_release}" if header_release is not None else ""
    return (f"its filename {said}, but its sealed header says "
            f"{header_name} {header_version}{rel}.")


def _archive_build(name, path, tail):
    """The (version, release) a candidate archive holds, or None to pass it over.

    Read from the archive's sealed header. None, with a line on stderr,
    when the header names a different package. When the header cannot be
    read at all the filename's tail is the only reading there is; it is
    used, and said, so the choice is visible and install() still refuses
    the unreadable file.
    """
    try:
        meta = _read_package_meta(path)
    except ArchiveReadError as e:
        print(f"  WARNING: {path.name}: its header could not be read "
              f"({e}); it is ordered by its filename, and it cannot be "
              f"installed as it is.", file=sys.stderr)
        return (tail, None)
    if meta and meta.get("version"):
        header_name = meta.get("name")
        if header_name and header_name != name:
            print(f"  WARNING: {path.name} was not considered for {name}: "
                  f"its sealed header says it holds {header_name}.",
                  file=sys.stderr)
            return None
        return (str(meta["version"]), meta.get("release"))
    return (tail, None)


# WHERE AN ARCHIVE IS UNPACKED BEFORE IT IS INSTALLED. pkm unpacks a package
# whole, checks what it unpacked, and only then puts its files in place. It
# unpacked in the system's temporary directory, which on a default
# installation is a memory-backed filesystem half the size of the machine's
# memory: smaller than the larger packages. Their install ended in "No space
# left on device", and an upgrade of one removed the installed build and then
# could unpack neither the new build nor the copy kept to restore the old one.
# The staging place is on disk: var/cache/pkm/staging under the install root,
# or the directory a person named with --staging-dir. pkm installs what it
# unpacked there, so the place has to be a directory nobody else can change;
# one that is not is never used. An account that is not root and has no such
# directory under the root (a dry run, a test) unpacks in the system's
# temporary directory, as before.
_NAMED_STAGING_DIR = None


class StagingRefused(Exception):
    """The staging place cannot be used; the message is written for the person."""


def set_staging_dir(path):
    """Fix the directory named with --staging-dir for this invocation.

    None restores the default, the staging directory under the install root.
    """
    global _NAMED_STAGING_DIR
    _NAMED_STAGING_DIR = Path(path) if path is not None else None


def _named_staging_place():
    """The directory named with --staging-dir, checked from the top down.

    It, and every directory above it, must belong to root or to the account
    running pkm and be writable by nobody else (a directory above it may be
    shared where it is sticky, as /tmp is): anyone who could rename one of
    them could put other files where pkm unpacked a package, between the
    unpacking and the install.
    """
    place = Path(os.path.realpath(_NAMED_STAGING_DIR))
    for step in (place, *place.parents):
        try:
            found = os.lstat(step)
        except OSError as error:
            raise StagingRefused(
                f"pkm cannot unpack in {_NAMED_STAGING_DIR}: {step}: "
                f"{error.strerror or error}. Nothing was changed.") from error
        shared = stat.S_IMODE(found.st_mode) & 0o022
        if step != place and found.st_mode & stat.S_ISVTX:
            shared = 0
        if (not stat.S_ISDIR(found.st_mode) or shared
                or found.st_uid not in (0, os.geteuid())):
            raise StagingRefused(
                f"pkm does not unpack in {_NAMED_STAGING_DIR}: {step} is not a "
                f"directory that only root or the account running pkm can "
                f"change, so a package unpacked there could be replaced before "
                f"it is installed. Nothing was changed. Name a directory that "
                f"only root can write to.")
    return place


def staging_place(root="/"):
    """The directory archives are unpacked in for this invocation, as a Path.

    Makes the default place (mode 0700) where it is absent. Raises
    StagingRefused, with the reason, where the place is not a directory that
    only this account can change.
    """
    if _NAMED_STAGING_DIR is not None:
        return _named_staging_place()
    place = rootpaths.staging_dir(root)
    reason = "it is not a directory that only this account can change"
    try:
        os.makedirs(place, mode=0o700, exist_ok=True)
        made = os.lstat(place)
        if (stat.S_ISDIR(made.st_mode) and made.st_uid == os.geteuid()
                and not stat.S_IMODE(made.st_mode) & 0o022):
            return place
    except OSError as error:
        reason = error.strerror or str(error)
    if os.geteuid() != 0:
        return Path(tempfile.gettempdir())
    raise StagingRefused(
        f"pkm does not unpack in {place}: {reason}. Nothing was changed. Make "
        f"it a directory only root can write to, or name another with "
        f"--staging-dir DIR.")


def empty_the_staging_place(root="/"):
    """Remove what a stopped pkm left unpacked in this root's own staging
    directory. Returns (entries removed, the bytes their removal returned to
    the filesystem: each file's blocks once, a file with hard links one file).

    pkm removes each staging tree when its work ends, so whatever stands
    here when a command begins was left by a process that was stopped, and
    on disk it stays until something removes it: a package's whole unpacked
    size at each stop. THE CALLER HOLDS pkm's EXCLUSIVE LOCK FOR THIS ROOT,
    so no other pkm is unpacking here.

    Only the root's own directory is emptied, and only where it is the
    directory staging_place accepts: this account's own, writable by nobody
    else. A directory a person named with --staging-dir may be shared with
    another root's pkm, and is left as it is.

    Under a root other than /, the place is first proven to stay inside the
    root (rootpaths.inside): where a link in the root's tree leads it out,
    LeavesTheRoot is raised and nothing is removed.
    """
    place = rootpaths.inside(root, rootpaths.staging_dir(root))
    try:
        made = os.lstat(place)
        if not (stat.S_ISDIR(made.st_mode) and made.st_uid == os.geteuid()
                and not stat.S_IMODE(made.st_mode) & 0o022):
            return 0, 0
        entries = list(os.scandir(place))
    except OSError:
        return 0, 0
    removed = held = 0
    for entry in entries:
        try:
            # What the removal returns: each file's inode once, in its blocks,
            # and only one whose links are all in what is removed.
            if entry.is_dir(follow_symlinks=False):
                size = bytes_a_removal_frees(
                    os.path.join(top, name)
                    for top, _dirs, names in os.walk(entry.path) for name in names)
                shutil.rmtree(entry.path)
            else:
                size = bytes_a_removal_frees([entry.path])
                os.unlink(entry.path)
        except OSError:
            continue
        removed += 1
        held += size
    return removed, held


def _free_bytes(path):
    """The bytes free on the filesystem that holds PATH."""
    return shutil.disk_usage(str(path)).free


def _device(path):
    """The filesystem that holds PATH."""
    return os.stat(str(path)).st_dev


def _block_size(path):
    """The unit the filesystem that holds PATH gives space in, the unit its
    free count is kept in: a file takes a whole number of them."""
    found = os.statvfs(str(path))
    return found.f_frsize or found.f_bsize


def _entry_sizes(archive_path):
    """The size of each entry ARCHIVE unpacks, from one read of its member
    list (nothing is extracted): a file's size, 0 for a directory or a link.
    Archive metadata is left out, as the extract leaves it out.

    The header's size is not used: the build writes it as the sum of the
    files' sizes, and what the files take is counted in blocks.
    """
    with tarfile.open(str(archive_path), "r:gz") as tf:
        return [member.size if member.isfile() else 0 for member in tf
                if not _is_archive_metadata(member.name.removeprefix("./"))]


def _each_inode_once(paths):
    """The regular files among PATHS, each inode once, by (st_dev, st_ino):
    an iterable of (its lstat, how many of PATHS are links to it). A file
    with hard links is one file; a path that is no regular file (a symbolic
    link is not followed) or that cannot be read is left out."""
    found = {}
    for path in dict.fromkeys(os.path.normpath(str(p)) for p in paths):
        try:
            st = os.lstat(path)
        except OSError:
            continue
        if not stat.S_ISREG(st.st_mode):
            continue
        key = (st.st_dev, st.st_ino)
        if key in found:
            found[key][1] += 1
        else:
            found[key] = [st, 1]
    return found.values()


def bytes_a_removal_frees(paths):
    """What removing PATHS returns to the filesystem: the blocks it gave each
    regular file's inode, once, and only for an inode whose links are all
    among PATHS (st_nlink); a file a link elsewhere keeps stays on the disk."""
    return sum(st.st_blocks * 512 for st, links in _each_inode_once(paths)
               if links >= st.st_nlink)


def unpacked_size(sizes, block):
    """The bytes entries of SIZES take on a filesystem that gives space in
    BLOCK-byte units: each its size rounded up to whole blocks, and at least
    one block, so the margin on top also covers the entry each takes in its
    directory."""
    return sum(max(-(-size // block), 1) * block for size in sizes)


def staging_space_refusal(name, archive_path, root="/", freed=0,
                          unpack_only=False):
    """None where there is room to install ARCHIVE; else what to tell the person.

    An install holds the package twice for a while: unpacked in the staging
    place, and as its files under the root. Both are measured, against what is
    free where each lands: each entry in the whole blocks of the filesystem it
    lands on (the staging place and the root each by its own block size), and
    the margin the download check uses. ``freed`` is what a removal that comes
    before the install will free under the root, counted the same way.
    ``unpack_only`` measures the unpacking alone, for a check that unpacks and
    installs nothing. An archive that cannot be read is no refusal here: the
    checks that read it refuse it in their own words.
    """
    from .output import human_size as size
    try:
        place = staging_place(root)
        sizes = _entry_sizes(archive_path)
    except StagingRefused as refused:
        return str(refused)
    except (ArchiveReadError, tarfile.TarError, OSError, EOFError):
        return None
    unpacked = unpacked_size(sizes, _block_size(place))
    files = 0 if unpack_only else unpacked_size(sizes, _block_size(root))
    # What a removal before the install frees comes off after the margin:
    # once the removal is done, install() asks for all of it and a tenth.
    freed = 0 if unpack_only else int(freed or 0)
    less = f", less the {size(freed)} its removal frees" if freed else ""
    way_out = ("Free that much there, or unpack on another disk with "
               "--staging-dir DIR.")
    if _device(place) == _device(root):
        need = max(int((unpacked + files) * SAFETY_MARGIN_MULTIPLIER) - freed, 0)
        free = _free_bytes(place)
        if free >= need:
            return None
        if free < int(files * SAFETY_MARGIN_MULTIPLIER) - freed:
            # Unpacking elsewhere would not be enough: the files themselves
            # do not fit, so the other disk is not offered as the way out.
            way_out = "Free that much there and try again."
        if unpack_only:
            return (f"{name} needs {size(need)} free to unpack in {place} and "
                    f"{size(free)} is free there, {size(need - free)} short. "
                    f"{way_out}")
        return (f"{name} needs {size(need)} of free disk space "
                f"({size(unpacked)} to unpack in {place}, {size(files)} for "
                f"its files and a margin{less}) and {size(free)} is free "
                f"there, {size(need - free)} short. {way_out}")
    need = int(unpacked * SAFETY_MARGIN_MULTIPLIER)
    free = _free_bytes(place)
    if free < need:
        return (f"{name} needs {size(need)} free to unpack in {place} and "
                f"{size(free)} is free there, {size(need - free)} short. "
                f"{way_out}")
    need = max(int(files * SAFETY_MARGIN_MULTIPLIER) - freed, 0)
    free = _free_bytes(root)
    if free < need:
        return (f"{name} needs {size(need)} free under {root} for its files "
                f"({size(files)} and a margin{less}) and {size(free)} is free "
                f"there, {size(need - free)} short. Free that much there.")
    return None


def archive_preflight(name, archive_path, expected_sha256=None,
                      name_header_mismatch="refuse", named_on_command_line=False,
                      root="/", check_payload=False):
    """Read an archive's identity and integrity before transaction mutation.

    The installer repeats these checks before deployment. Explicit command
    paths can also validate the payload in temporary staging before a removal;
    this runs the existing extraction checks without writing into the target.
    Trust policy remains the caller's decision, with its accepted digest passed
    here so a changed archive is refused before the old package is removed.
    """
    archive_path = Path(archive_path)
    try:
        if expected_sha256:
            actual = _sha256(str(archive_path))
            if actual != expected_sha256:
                return {}, (
                    f"Archive integrity check FAILED at install time for "
                    f"{name}: expected sha256 {expected_sha256[:16]}..., "
                    f"got {actual[:16]}.... Cached file may have been "
                    f"swapped between download/verify and install. "
                    f"Re-fetch and verify the archive before retrying.")
        meta = _read_package_meta(archive_path) or {}
    except (ArchiveReadError, OSError) as error:
        return {}, (
            f"Cannot read package archive for {name}: {error}. The archive "
            f"may be corrupt or truncated — re-fetch with `pkm install {name}`.")
    if meta.get("name") and meta["name"] != name:
        return {}, (
            f"Refusing to install {name}: the sealed header names "
            f"{meta['name']}. An archive installs only the package it was built as.")
    # The package's text manifest and its helper footprint manifest are named
    # by the header's name and version (rootpaths.manifest_file): one that is
    # not a filename joins to a path elsewhere, so it is refused here, before
    # anything changes, and no row of it is written.
    header = f"the sealed header (.PKGINFO) of {archive_path.name}"
    identity = meta.get("name") or name
    try:
        if meta.get("version"):
            rootpaths.manifest_file(rootpaths.manifest_dir(root),
                                    f"{identity}-{meta['version']}", header)
        rootpaths.manifest_file(rootpaths.helper_manifest_dir(root),
                                f"{identity}.manifest", header)
    except rootpaths.NotAFilename as refused:
        return {}, f"Refusing to install {name}: {refused}"
    disagreement = _name_header_disagreement(archive_path.name, meta)
    if disagreement and name_header_mismatch != "report":
        remedy = "Rename the file to what its header states"
        if named_on_command_line:
            remedy += (f", or install it deliberately with `"
                       f"{deliberate_install_command(name, archive_path, root)}`")
        return {}, (f"Refusing to install {archive_path.name}: {disagreement} "
                    f"Nothing was changed. {remedy}.")
    if check_payload:
        refusal = staging_space_refusal(name, archive_path, root=root,
                                        unpack_only=True)
        if refusal:
            return {}, refusal
        try:
            place = staging_place(root)
        except StagingRefused as refused:
            return {}, str(refused)
        with tempfile.TemporaryDirectory(prefix=f"pkm-preflight-{name}-",
                                         dir=place) as staging:
            ok, error = _safe_extract_tar(archive_path, staging, usrmerge_root=root)
            if not ok:
                return {}, error
    return meta, None


# AN ARCHIVE A PERSON NAMED IS OPENED ONCE AND HELD. `pkm install NAME
# --archive FILE` and `pkm upgrade NAME --archive FILE` take a file from
# wherever the person keeps it, a directory their account (and anything
# running as it) can change. Every check pkm made of it -- the hash the trust
# gate compares with the signed index, the sealed header, the payload -- and
# every use after them -- the EULA helper the package ships, the staging
# extract, the deploy, the special-bit pass -- opened the PATH again, so what
# landed was whatever the path named at that moment, not what was verified: a
# link, another file renamed over it, the same file rewritten, or a parent
# directory swapped after the last hash put other bytes on the machine as
# root. The file is now opened once, without following a link, and must be a
# regular file; its bytes are copied from that one descriptor into a new
# directory only this account can write, hashed as they are read, and the
# copy is hashed again before anything uses it. The open that reads it comes
# last: the path is first opened with O_PATH, which reads nothing and runs
# nothing a FIFO or a device does when it is opened (a writer waiting on a
# FIFO is not let go, a driver's open is not called), and only a regular file
# owned by the account that asked for the command, or by root, is then opened
# for reading -- the same inode, through /proc/self/fd/N, checked to be the
# file the first descriptor holds. Every check and every use after that
# reads the copy, through the descriptor pkm holds on that directory
# (/proc/self/fd/N/<the file's name>), so no directory above it -- the
# temporary directory and its parents -- is ever walked again. The copy is
# removed when the command ends.

class NamedArchiveRefused(ValueError):
    """An archive a person named that pkm does not hold, with the reason in
    pkm's words. Nothing has been changed when it is raised."""


# Each held copy by its path, while the command that made it runs.
_HELD = {}


class HeldArchive:
    """A private copy of an archive a person named, made by
    hold_named_archive: `path` is the copy every check and use reads,
    `named` the path the person gave (for the words and the record only),
    `sha256` and `size` what was read from the one descriptor."""

    def __init__(self, path, named, sha256, size, directory, directory_fd):
        self.path = Path(path)
        self.named = str(named)
        self.sha256 = sha256
        self.size = size
        self.directory = directory
        self._directory_fd = directory_fd

    def release(self):
        """Remove the copy and its directory, and let the descriptor go."""
        _HELD.pop(str(self.path), None)
        _remove_private_copy(self.directory, self._directory_fd,
                             self.path.name, self.named)


def _remove_private_copy(directory, directory_fd, leaf, named):
    """Remove a held copy and the directory pkm made for it, said on stderr
    when that fails. The directory is removed by name only while that name
    still reaches the directory the descriptor holds."""
    try:
        if directory_fd is None:
            os.rmdir(directory)
            return
        try:
            os.unlink(leaf, dir_fd=directory_fd)
        except FileNotFoundError:
            pass
        held = os.fstat(directory_fd)
        try:
            now = os.lstat(directory)
        except FileNotFoundError:
            now = None
        if now is not None and (now.st_dev, now.st_ino) == (held.st_dev, held.st_ino):
            os.rmdir(directory)
        else:
            print(f"  WARNING: the directory pkm made for the private copy of "
                  f"{named} was moved from {directory}; the copy in it is "
                  f"removed, the empty directory is left.", file=sys.stderr)
    except OSError as e:
        print(f"  WARNING: the private copy of {named} could not be removed "
              f"({e}); {directory} can be deleted.", file=sys.stderr)
    finally:
        if directory_fd is not None:
            os.close(directory_fd)


def release_held_archives():
    """Release every copy hold_named_archive made in this command."""
    for held in list(_HELD.values()):
        held.release()


def recorded_archive_path(archive_path):
    """The archive path a row records and a person is shown: for a held copy,
    the file the person named (the copy's /proc path means nothing outside
    this process); otherwise the path as given."""
    held = _HELD.get(str(archive_path))
    return held.named if held is not None else str(archive_path)


def _hash_held_copy(path):
    """SHA-256 of the copy at `path`, opened without following a link and
    read only when it is a regular file; None otherwise."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        sha = hashlib.sha256()
        while True:
            chunk = os.read(fd, 1 << 20)
            if not chunk:
                return sha.hexdigest()
            sha.update(chunk)
    finally:
        os.close(fd)


def _named_archive_caller_uid(named):
    """The account that asked for this command, which must own an archive it
    names (root's own file is also accepted): pkexec's PKEXEC_UID, else
    sudo's SUDO_UID, else the account pkm runs as. A set value that is not an
    account number is refused, never guessed past."""
    for variable in ("PKEXEC_UID", "SUDO_UID"):
        value = os.environ.get(variable)
        if value is None:
            continue
        if value.isascii() and value.isdigit():
            return int(value)
        raise NamedArchiveRefused(
            f"cannot tell which account named {named}: {variable}={value!r} "
            f"is not an account number. Nothing was changed.")
    return os.getuid()


def _why_proc_fd_failed(error):
    """The words for a path under /proc/self/fd that could not be reached.
    /proc is named only for ENOENT, which is what a /proc that is not mounted
    gives; any other error (EACCES: an account that cannot read the file) is
    stated by its own name, so the words point at the cause."""
    name = errno.errorcode.get(error.errno, str(error.errno))
    if error.errno == errno.ENOENT:
        return f"{error.strerror or error}, {name}; is /proc mounted?"
    return f"{error.strerror or error}, {name}"


def _open_named_archive(named):
    """Open the file a person named for reading, having first judged it on a
    descriptor that reads nothing.

    O_PATH|O_NOFOLLOW opens the name itself -- a link is held as the link --
    and runs no open-time effect, so a FIFO's waiting writer is not let go
    and no device's driver is called. That descriptor's fstat must show a
    regular file owned by the account that asked for the command or by root.
    Only then is the same inode opened for reading, through
    /proc/self/fd/<the first descriptor>, and its fstat must name the same
    device and inode. Returns the reading descriptor; raises
    NamedArchiveRefused with the reason."""
    try:
        handle = os.open(named, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError as e:
        raise NamedArchiveRefused(
            f"cannot read archive {named}: {e.strerror or e}. Nothing was "
            f"changed.") from e
    try:
        held = os.fstat(handle)
        if stat.S_ISLNK(held.st_mode):
            raise NamedArchiveRefused(
                f"{named} is a symbolic link. pkm installs only a file it "
                f"opens itself, never the file a link names; name the file "
                f"itself. Nothing was changed.")
        if not stat.S_ISREG(held.st_mode):
            raise NamedArchiveRefused(
                f"{named} is not a regular file; an archive is installed only "
                f"from one. Nothing was changed.")
        caller = _named_archive_caller_uid(named)
        if held.st_uid not in (caller, 0):
            raise NamedArchiveRefused(
                f"{named} belongs to another account (uid {held.st_uid}); pkm "
                f"installs an archive named on the command line only when it "
                f"belongs to the account that asked (uid {caller}) or to root. "
                f"Copy it to a file of your own and name that. Nothing was "
                f"changed.")
        try:
            fd = os.open(f"/proc/self/fd/{handle}",
                         os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        except OSError as e:
            raise NamedArchiveRefused(
                f"pkm opens {named} for reading through /proc/self/fd, which "
                f"does not reach it here ({_why_proc_fd_failed(e)}). Nothing "
                f"was changed.") from e
        opened = os.fstat(fd)
        if (opened.st_dev, opened.st_ino) != (held.st_dev, held.st_ino):
            os.close(fd)
            raise NamedArchiveRefused(
                f"the file pkm opened for reading is not the {named} it "
                f"checked. Nothing was changed.")
        return fd
    finally:
        os.close(handle)


def hold_named_archive(named, root="/"):
    """Open the archive a person named ONCE and hold a private copy of it.

    The path is judged before it is opened for reading (_open_named_archive):
    a link, a FIFO, a device or any other non-regular file, and a file of
    another account, are refused without being opened to read, so nothing a
    FIFO or a device does when opened is run. Its bytes are read from the one
    reading descriptor, hashed as they are read and written, mode 0600, under
    the same file name into a new directory (mode 0700) whose descriptor pkm
    holds; the directory is checked on that descriptor to be the one pkm made
    (this account's, mode 0700, empty). The copy's path is
    /proc/self/fd/<that descriptor>/<name>, read back to reach the very file
    written, and the copy is hashed again through it, so the hash returned is
    the hash of the bytes every later check and use reads. Returns a
    HeldArchive; raises NamedArchiveRefused with the reason, having removed
    anything it made.
    """
    named = str(named)
    fd = _open_named_archive(named)
    directory = directory_fd = None
    leaf = os.path.basename(named)
    try:
        place = staging_place(root)
        needed, free = os.fstat(fd).st_size, _free_bytes(place)
        if free < needed:
            from .output import human_size
            raise NamedArchiveRefused(
                f"pkm keeps a private copy of {named} while it checks and "
                f"installs it, and there is no room for it: the copy needs "
                f"{human_size(needed)} in {place} and {human_size(free)} is "
                f"free there, {human_size(needed - free)} short. Nothing was "
                f"changed. Free that much there, or name another directory "
                f"with --staging-dir DIR.")
        directory = tempfile.mkdtemp(prefix="pkm-named-archive-", dir=place)
        directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY
                               | os.O_NOFOLLOW | os.O_CLOEXEC)
        made = os.fstat(directory_fd)
        if (made.st_uid != os.geteuid() or stat.S_IMODE(made.st_mode) != 0o700
                or os.listdir(directory_fd)):
            raise NamedArchiveRefused(
                f"the directory pkm made for a private copy of {named} "
                f"({directory}) is not the one it made. Nothing was changed.")
        sha = hashlib.sha256()
        size = 0
        out = os.open(leaf, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                      | os.O_CLOEXEC, 0o600, dir_fd=directory_fd)
        try:
            while True:
                chunk = os.read(fd, 1 << 20)
                if not chunk:
                    break
                sha.update(chunk)
                size += len(chunk)
                view = memoryview(chunk)
                while view:
                    view = view[os.write(out, view):]
            written = os.fstat(out)
        finally:
            os.close(out)
        digest = sha.hexdigest()
        path = f"/proc/self/fd/{directory_fd}/{leaf}"
        try:
            reached = os.stat(path)
        except OSError as e:
            raise NamedArchiveRefused(
                f"pkm reads a private copy of {named} through /proc/self/fd, "
                f"which does not reach it here ({_why_proc_fd_failed(e)}). "
                f"Nothing was changed.") from e
        if (reached.st_dev, reached.st_ino) != (written.st_dev, written.st_ino):
            raise NamedArchiveRefused(
                f"the private copy of {named} that pkm reads through "
                f"/proc/self/fd is not the file it wrote. Nothing was changed.")
        if _hash_held_copy(path) != digest:
            raise NamedArchiveRefused(
                f"the private copy of {named} does not hold the bytes read "
                f"from it. Nothing was changed.")
    except NamedArchiveRefused:
        if directory:
            _remove_private_copy(directory, directory_fd, leaf, named)
        raise
    except StagingRefused as refused:
        raise NamedArchiveRefused(str(refused)) from refused
    except OSError as e:
        where = f" in {os.path.dirname(directory)}" if directory else ""
        if directory:
            _remove_private_copy(directory, directory_fd, leaf, named)
        raise NamedArchiveRefused(
            f"cannot copy archive {named} for checking{where}: "
            f"{e.strerror or e}. Nothing was changed.") from e
    finally:
        os.close(fd)
    held = HeldArchive(path, named, digest, size, directory, directory_fd)
    _HELD[str(held.path)] = held
    return held


class PackageInstaller:
    """Install packages from pre-built archives."""

    def __init__(self, db: PackageDB, root="/"):
        self.db = db
        self.root = Path(root)
        # Set only by pkm's upgrade queue, never by the caller's environment.
        self._kernel_pending = False
        # ONE INSTALL SESSION IS ONE LEDGER OF WHAT THE HOOKS HAVE ALREADY
        # SAID. A system install is this one object installing every package
        # in one process, and that is the only scope at which a hook's
        # repeated NOTE output can be recognised as a repeat: measured on the
        # R001.2-03 install trace, 139 of the 184 NOTE lines were the same
        # hook saying the same thing in a LATER package operation, and none
        # of them were a run repeating itself. The ledger folds those to one
        # shown block plus a count; note_fold_summary() below says what it
        # folded, and the unfiltered stderr is in the install trace either
        # way.
        self.note_fold = NoteFold()
        self._approved_replacement = {}

    def note_fold_summary(self):
        """What this install session folded, or "" when nothing repeated.

        The caller that owns the session prints this when the session ends —
        `installer/backend/packages.py` after its install loop, `pkm install`
        after its queue — so a folded install can never read as a quiet one.
        """
        return format_note_fold_summary(self.note_fold)

    def install(self, name, archive_path=None, queue=None, expected_sha256=None,
                install_reason="manual", reporter=None, sidecars_out=None,
                name_header_mismatch="refuse", named_on_command_line=False,
                replacing=False, room_measured=False):
        """Install a package from its .igos.tar.gz archive.

        Args:
            name: Package name.
            replacing: True from the step that replaces an installed package
                (pkm upgrade, pkm reinstall, an upgrade's rollback): the
                installed row of `name` is the one being replaced, and the
                commit that writes this install's row deletes it.
            archive_path: Path to archive, or None to search ARCHIVE_DIR.
            queue: Optional iterable of package names representing the full
                   install queue this install is part of. When provided,
                   the installer enforces the install-order invariant: a
                   package P that declares supersedes:[Q] must install
                   AFTER Q if Q is also in the queue. Forge passes this
                   from `installer/backend/packages.py`. Ad-hoc invocations
                   (`pkm install foo-pass2` from the CLI) leave it None
                   and fall back to a warn-and-proceed posture.
            expected_sha256: When provided, re-verify the archive sha256
                   inside install() AFTER path validation but BEFORE any
                   tar extract (L-021 TOCTOU defense). Caller computed
                   the hash at download/verify time; we re-compute here
                   so a local attacker who swaps the cached archive
                   between caller's verify and our extract fails the
                   second hash check. Mismatch → fail-closed return.
                   None means no expected hash (legacy / archive-trust=
                   loose path); install proceeds without the gate.
            name_header_mismatch: what an archive whose FILENAME and sealed
                   header name different builds does to this install —
                   'refuse' (the default, for every caller) returns False
                   naming both; 'report' names both and installs what the
                   header states. Only `pkm install --archive ...
                   --archive-trust loose` asks for 'report'.
            named_on_command_line: True only when a person named this
                   archive on pkm's command line (`pkm install NAME --archive
                   PATH`). Only then does the refusal above offer the
                   loose-trust install command. Every other caller -- the
                   repository download inside `pkm install`, reinstall,
                   upgrade, the proprietary-helper install, the graphical
                   installer -- gets the refusal and the rename advice,
                   because loose trust skips the repository verification
                   those paths rely on.
            install_reason: Q9 install_reason field — 'manual' (user-
                   requested install) or 'dependency' (dep-resolution-
                   pulled). Default 'manual'. cmd_install threads
                   'dependency' for each non-target dep in the resolved
                   queue; explicit single-package invocations stay
                   'manual'. `pkm autoremove` removes only 'dependency'
                   rows with no live reverse-deps.

        Returns:
            (success: bool, message: str)
        """
        existing = self.db.get_installed(name)
        # This package's own stopped install (pkm/journal.py) left its row,
        # marked unfinished, beside the record that names what it placed:
        # the same install run again finishes it (below), so that row is not
        # an installed package to refuse.
        finishing = bool(
            existing and not replacing
            and is_unfinished_install(existing.get("degraded"))
            and _a_stopped_install_of(self.db, self.root, name))
        if (existing and not existing.get("superseded_by") and not replacing
                and not finishing):
            # ROUTING BY RELEASE, not a bare "already installed, use
            # reinstall". That line stated something true and gave advice that
            # was reasonable in general — and it is the line that invited a
            # silent downgrade, because it never said which side was newer.
            # The caller (cmd_install) has the resolved index entry and
            # produces the full comparison; this message is the floor for
            # every other caller, and it at least names what IS installed,
            # with its release.
            from . import txn as _txn
            return False, (
                f"{_txn.describe_subject(name, existing)} is already "
                f"installed. `pkm install` does not replace an installed "
                f"package. Use `pkm upgrade {name}` to move it forward, or "
                f"`pkm reinstall {name}` to re-deploy the resolved build — "
                f"which refuses by default if that build is OLDER than this "
                f"one."
            )
        if existing and existing.get("superseded_by"):
            return False, (
                f"{name} {existing['version']} was superseded by "
                f"{existing['superseded_by']} on {existing.get('superseded_at')}. "
                f"To revert, run 'pkm reinstall {name}' explicitly — this will "
                f"un-retire {name} and is not recommended without a clear reason."
            )

        # A TRANSACTION THAT DID NOT REACH ITS COMMIT (pkm/journal.py).
        # Another package's stands until it is dealt with: nothing is laid on
        # top of a state pkm has just described as unfinished. This package's
        # own stopped install is finished by this one, and from the state
        # before it: what the stopped run placed is taken back out first.
        #
        # One record stands with nothing stopped: this process's own, handed
        # over by the removal of the build this install replaces (an upgrade,
        # a reinstall). It stays as it is until this install writes its own.
        stopped = journal.standing(self.db, self.root)
        if stopped is not None and stopped.get("package") != name:
            return False, "\n".join(journal.statement(stopped, self.root))
        replaced_build = (stopped or {}).get("replacing")
        if journal.is_own(stopped) and replaced_build and not stopped.get("files"):
            stopped = None

        resolved_locally = False
        if not archive_path:
            archive_path = self._find_archive(name)
            resolved_locally = archive_path is not None
        if not archive_path:
            helper = self._find_helper(name)
            if helper:
                return False, (
                    f"No local archive for '{name}', but an install helper exists.\n"
                    f"         Run: pkm install-helper {name}"
                )
            return False, (f"No archive found for '{name}' in "
                           f"{rootpaths.archive_dir(self.root)}")

        archive_path = Path(archive_path)
        if not archive_path.exists():
            return False, f"Archive not found: {archive_path}"

        # S5-1 fail-closed chokepoint (security-review 2026-07-01): an archive pkm
        # resolved ITSELF from ARCHIVE_DIR (caller passed archive_path=None) must
        # carry a verification reference (expected_sha256, which the CLI threads
        # from the signed index). Without one it is an unverified local file —
        # refuse rather than extract it as root. A caller-PROVIDED archive_path is
        # the caller's own trust decision (Forge's install-integrity manifest, an
        # explicit `pkm install --archive`), so this guards ONLY the implicit
        # local-resolution path — the exact seam where the integrity gate was
        # previously skippable by which code path reached install().
        if resolved_locally and not expected_sha256:
            return False, (
                f"refusing to install '{name}' from the local archive "
                f"{archive_path.name}: no signed-index verification reference. "
                f"Run `pkm sync` then retry, or install a local archive "
                f"deliberately with "
                f"`{deliberate_install_command(name, archive_path, self.root)}`."
            )

        early_pkginfo, refusal = archive_preflight(
            name, archive_path, expected_sha256=expected_sha256,
            name_header_mismatch=name_header_mismatch,
            named_on_command_line=named_on_command_line, root=self.root)
        if refusal:
            if stopped is not None:
                return False, f"{refusal} Nothing was changed. The install is still stopped."
            return False, refusal
        # The room, before a license is asked for or anything is unpacked;
        # not again where the caller measured it while the build this install
        # replaces still stood (room_measured): after that removal a refusal
        # can only leave the package removed.
        refusal = None if room_measured else staging_space_refusal(
            name, archive_path, root=self.root)
        if refusal:
            return False, f"{refusal} Nothing of {name} was installed."
        disagreement = _name_header_disagreement(archive_path.name, early_pkginfo)
        if disagreement:
            line = (f"{disagreement} Installing the build the header "
                    f"states, as --archive-trust loose allows.")
            if reporter:
                reporter.warn(line)
            else:
                print(f"  WARNING: {line}", file=sys.stderr)
        eula_helper_name = early_pkginfo.get("eula_helper")
        if eula_helper_name:
            # PI-Z6: pass the archive so the gate can fall back to the copy
            # of the helper that ships INSIDE the package being gated — on a
            # first install (fresh Forge target, or `pkm install nvidia` on a
            # box that never had it) the helper cannot already be on the
            # filesystem, which made the gate unrunnable-by-construction.
            eula_ok, eula_msg = self._run_eula_helper(
                name, eula_helper_name, archive_path=archive_path)
            if not eula_ok:
                return False, eula_msg

        try:
            staging = Path(tempfile.mkdtemp(prefix=f"pkm-{name}-",
                                            dir=staging_place(self.root)))
        except StagingRefused as refused:
            return False, str(refused)
        except OSError as error:
            return False, (
                f"{name} was not unpacked: pkm could not make its staging "
                f"directory: {error.strerror or error}. Nothing of {name} was "
                f"installed.")
        try:
            # H-022: extract archive to staging via Python
            # tarfile + PEP 706 'data' filter. Path-traversal, absolute-path,
            # escape-via-symlink, and device-file members are rejected; the
            # filter also strips uid/gid/uname/gname and setuid/setgid/sticky
            # bits (the latter are selectively restored further down based on
            # original archive metadata). Fail-closed: any FilterError aborts
            # the install with a message naming the offending member.
            # Pass usrmerge_root=self.root so the filter remaps top-level
            # dirs (lib, lib64, bin, sbin) based on the install TARGET's
            # symlinks, not the empty staging tmpdir's. Without this, the
            # staging tree would carry the unremapped layout and the
            # downstream file_list / hash map / deploy step would all
            # see paths that don't match what actually lands on disk.
            # Say what is happening. On a multi-gigabyte package this extract
            # runs for a long time with no other output between the download
            # line and the completion line, and silence that long is
            # indistinguishable from a hang (pkm/progress.py states the rule;
            # this path did not follow it).
            if reporter:
                reporter.phase("Extract", f"unpacking {name}")
            ok, err = _safe_extract_tar(
                archive_path, staging, usrmerge_root=self.root,
                reporter=reporter,
            )
            if not ok:
                return False, err

            # Read staged manifest (if present): SUPERSEDES + file list + hashes.
            supersedes_decl, manifest_files, manifest_hashes = self._read_staged_manifest(staging, name)

            # H-008: read canonical .PKGINFO key=value for tier/description/
            # license/build_date population at add_installed below. Falls back
            # to empty dict for archives built before .PKGINFO ratification.
            # The EULA gate above already read .PKGINFO from this archive;
            # reuse the result rather than re-running the tar extract.
            pkginfo = early_pkginfo or _read_package_meta(archive_path) or {}

            # Build canonical file list from the staged tree itself; the
            # manifest's file list is a transparency artifact, not the
            # authoritative ownership record. Skip archive-level metadata
            # files (.PKGINFO + package.yml) — they're provenance/metadata,
            # not installed-system payload.
            file_list = []
            for root, dirs, files in os.walk(staging):
                for d in sorted(dirs):
                    rel = os.path.relpath(os.path.join(root, d), staging)
                    if _is_archive_metadata(rel):
                        continue
                    if not os.path.islink(os.path.join(root, d)):
                        file_list.append(rel + "/")
                for f in sorted(files):
                    rel = os.path.relpath(os.path.join(root, f), staging)
                    if _is_archive_metadata(rel):
                        continue
                    file_list.append(rel)

            # Predecessor validation. Missing or already-superseded predecessors
            # surface a warning but do not block install (RFC §11).
            predecessors_to_supersede = self._validate_predecessors(
                name, supersedes_decl or [], queue
            )
            if predecessors_to_supersede is None:
                return False, (
                    f"install-order invariant violated: {name} declares "
                    f"supersedes for a predecessor that is later in the install "
                    f"queue. Reorder the queue so the predecessor installs first."
                )

            # A PATH ANOTHER PACKAGE OWNS, checked before anything is written.
            # Measured on a build root 2026-10-13: an archive carried a regular
            # file at usr/bin/typer where another installed package owned a
            # link, nothing compared the two, and that package's file was
            # rewritten. A different KIND of file at a path another active
            # package owns is refused here, naming the path and the owner. The
            # same kind at a shared path is co-ownership as designed (the
            # second-pass and bootstrap twins ship their package's paths), and
            # each co-owner is named with its count below, never silently.
            staged_kinds = _staged_kinds(staging)
            kind_changes, co_owned = self._paths_other_packages_own(
                name, staged_kinds,
                exempt={p["name"] for p in predecessors_to_supersede},
            )
            if kind_changes:
                return False, _kind_change_refusal(name, kind_changes)
            co_owned_lines = _co_ownership_lines(co_owned)

            # Compute or carry forward content hashes.
            # Primary path: hashes embedded in the staged manifest (Phase 2).
            # Fallback path: hash from the staged tree (legacy archive — RFC v2 §2g).
            hashes_for_db = self._build_hash_map(staging, file_list, manifest_hashes)

            # Safety check on root-level symlinks (e.g., UsrMerge /lib ->
            # usr/lib) — historically rejected installs with top-level
            # `lib/` real-dir entries colliding with the symlink. Now
            # handled at extraction time by _safe_extract_tar's
            # usrmerge_remaps (the member-filter rewrites e.g. `./lib/foo`
            # to `./usr/lib/foo` before tar writes it), so the staging
            # tree never has the colliding top-level dir. Defense-in-depth
            # assertion: if we DO see a top-level dir colliding with a
            # root symlink despite the remap, something failed silently
            # (e.g., the symlink target was absolute and we skipped the
            # remap for safety) — fail-closed so the symptom is loud.
            dangerous = []
            for entry in ("lib", "lib64", "bin", "sbin"):
                staged = staging / entry
                root_path = self.root / entry
                if staged.is_dir() and not staged.is_symlink() and root_path.is_symlink():
                    dangerous.append(entry)
            if dangerous:
                return False, (
                    f"DANGEROUS: Archive contains top-level dirs that would "
                    f"collide with root symlinks despite UsrMerge remap: "
                    f"{' '.join(dangerous)}. Check _safe_extract_tar's "
                    f"usrmerge_remaps detection — the target's "
                    f"/{dangerous[0]} symlink target may be absolute "
                    f"(remap only handles relative targets for safety)."
                )

            # Q4 (O-006 + O-021) config protection: classify each archive
            # /etc/* path against the recorded baseline + live content. Three
            # buckets: first-install (no live; deploys normally), unedited
            # (live matches baseline → deploys; baseline ratchets after
            # COMMIT), user-edited (live diverged → exclude from tar deploy,
            # write .pkmnew sidecar after deploy, baseline NOT ratcheted so
            # subsequent upgrades continue to detect the edit). Runs against
            # the staging tree before the tar deploy so we know what to
            # --exclude up front.
            config_plan = prepare_config_protection(
                staging, file_list, self.root, self.db,
            )

            # FILES NO RECORD OWNS, said before the first of them is
            # replaced. An install laid its files over whatever stood at
            # their paths without a word: what a stopped install had left,
            # or a file a person had put there. Where a person is at the
            # command line the question names them first, so that a no is
            # possible; the one line that every caller prints counts them
            # behind the yes, and where nobody is asked.
            # The old row still owns the files removal kept, including
            # generated files. A stopped new install's list, by contrast,
            # names files it may never have placed.
            old_row = is_replacement_mark((existing or {}).get("degraded"))
            # A retry will take out the interrupted attempt's files. Only
            # those absent before that attempt are its own. Ask about the
            # others while the partial payload and its row are still intact.
            retry_files = set()
            if stopped is not None:
                retry_files = set(journal.file_entries(stopped))
                retry_files.difference_update(stopped.get("pre_existing", ()))
            # The staged kind map includes links to directories, even when
            # the file list used for registration has no row for them.
            unowned = files_no_record_owns(
                self.db, self.root, sorted(staged_kinds),
                link_targets={path: os.readlink(staging / path)
                              for path, kind in staged_kinds.items() if kind == "link"},
                not_placed=(_ARCHIVE_METADATA_FILES | _ARCHIVE_METADATA_DIRS
                            | set(config_plan["protect"]) | retry_files),
                besides=None if old_row else name)
            if replacing and old_row:
                # Never ask after removal. A prior yes covers only the paths
                # shown for this archive, not a new arrival during unpack.
                allowed = self._approved_replacement.pop((name, archive_path), ())
                for path in unowned:
                    if path not in allowed:
                        return False, (
                            f"Cannot install {name}: /{path} was not among "
                            f"the files approved for replacement.")
            elif unowned:
                if (_UNOWNED_FILES_QUESTION is not None
                        and not _UNOWNED_FILES_QUESTION(name, unowned)):
                    return False, kept_files_answer(name, unowned, "installed")
                # One physical line, never wrapped: a build's or an
                # installer's log is counted by it.
                print(unowned_files_line(name, unowned),
                      file=(reporter.err_stream if reporter else sys.stderr),
                      flush=True)

            # No cleanup until the archive is verified and accepted.
            # Keep the record until journal.begin replaces it atomically.
            if stopped is not None:
                try:
                    taken, _ = take_out_stopped_install(self.db, self.root, stopped)
                except rootpaths.LeavesTheRoot as refused:
                    return False, str(refused)
                # Classify configuration against what will actually remain
                # on disk after removing the partial files.
                if any(path.startswith("etc/") for path in retry_files):
                    config_plan = prepare_config_protection(
                        staging, file_list, self.root, self.db)
                if reporter:
                    placed = (f"had placed {taken:,} files; they are taken out "
                              f"and" if taken else "had placed nothing;")
                    reporter.phase(
                        "Repair",
                        f"the stopped install of {journal.subject(stopped)} "
                        f"{placed} {name} is being installed afresh")

            _deploy_remaps = _usrmerge_remaps(self.root)
            _pre_existing_dirs = set()
            recorded_dirs = {}
            target_root = self.root.resolve()
            try:
                with tarfile.open(str(archive_path)) as _tf:
                    for _m in _tf:
                        if not _m.isdir():
                            continue
                        _rel = _member_target_path(_m.name, _deploy_remaps)
                        if _rel is None or _climbs_out(_rel):
                            continue
                        try:
                            _p = (self.root / _rel).resolve()
                            actual = _p.relative_to(target_root)
                        except (ValueError, OSError):
                            continue
                        if _p.exists():
                            _pre_existing_dirs.add(_rel)
                            # Read the old record before add_installed replaces
                            # it. The incoming file list cannot establish prior
                            # ownership. Never apply a claim through a link.
                            if (_rel != "." and actual.as_posix() == _rel
                                    and _m.mode & 0o3755 != 0o755
                                    and _archive_recorded_directory(self.db, _rel)):
                                before = _p.lstat()
                                if (stat.S_ISDIR(before.st_mode)
                                        and stat.S_IMODE(before.st_mode) == 0o755):
                                    recorded_dirs[_rel] = before
            except (OSError, tarfile.TarError, sqlite3.Error) as e:
                return False, (
                    f"cannot read the archive's directory members for {name}: "
                    f"{e}"
                )

            # The version is the archive's own statement when it carries one
            # (every archive from the project's build tool does); the file
            # name is the fallback for an archive built before .PKGINFO. The
            # release was already read from .PKGINFO (PKM-A02 below) while the
            # version still came from the name, so an archive saved under a
            # release-qualified name — the rollback cache's own shape,
            # widget-1.0-3.igos.tar.gz — registered version "1.0-3" beside
            # release 3, a row no later comparison could order.
            version = self._version_from_archive(name, archive_path.name)
            if pkginfo.get("version"):
                version = str(pkginfo["version"])

            # THE RECORD of this transaction, written and on the disk before
            # the row's commit below, and so before the first file is placed
            # or removed (pkm/journal.py). A record that cannot be written
            # (another package's record stands, a committed transaction's
            # leftover among them, or the disk refuses) ends the install here,
            # with no row written: nothing reads the package as installed. If
            # the row's commit rolls back, what stood before this record is
            # put back (journal.restore). From here to the database commit
            # after the files a stop leaves it standing, and the next pkm
            # command says what was stopped and how to end it. It names the
            # files this install places and which of them the disk held
            # already, so taking a stopped install back out removes what it
            # placed and nothing that was there before.
            try:
                _record_release = int(pkginfo.get("release", 1))
            except (TypeError, ValueError):
                _record_release = 1
            _record_before = journal.read(self.root)
            try:
                journal.begin(
                    self.root, journal.INSTALL, name,
                    str(pkginfo.get("version")
                        or self._version_from_archive(name, archive_path.name)),
                    file_list, release=_record_release,
                    pre_existing=[rel for rel in file_list
                                  if os.path.lexists(self.root / rel)],
                    replacing=replaced_build,
                )
            except journal.TransactionStands as stands:
                return False, str(stands)

            # The row first. add_installed + add_files + the unfinished mark +
            # mark_superseded + transfer_file_ownership + log_operation ride
            # one BEGIN/COMMIT, and that commit comes BEFORE the first change
            # to the filesystem (the bytecode purge, then the deploy): from
            # then on a stop anywhere (a Ctrl-C, a kill, a crash, a power
            # loss) finds the row and its file list on disk carrying the
            # unfinished mark, never files that nothing records. Each check
            # that can refuse has run by now, so a refusal leaves no row. If
            # this transaction fails it rolls back and nothing has been placed.
            # An upgrade or a reinstall (replacing=True) swaps the rows here:
            # add_installed's INSERT OR REPLACE deletes the old row, whose
            # payload the step's removal took off disk under its own mark.
            self.db.conn.execute("BEGIN")
            try:
                # H-008: populate tier/description/license/build_date from
                # archive .PKGINFO. pkm._parse_pkginfo returned an empty dict
                # for pre-H-008 archives so this stays backward-compatible.
                # PKM-A02: capture the package release from .PKGINFO. Without
                # this, every install recorded release=1 (the add_installed
                # default), so a same-version release bump on the mirror showed
                # as a phantom upgrade against a perpetual local "release 1"
                # (23 phantom upgrades on a real install once the index started
                # carrying release). _parse_pkginfo already parsed pkgrel into
                # pkginfo["release"]; coerce defensively here — a malformed
                # release falls back to 1 rather than failing the install, since
                # the build-side .PKGINFO gate is the authoritative guard.
                try:
                    _release = int(pkginfo.get("release", 1))
                except (TypeError, ValueError):
                    _release = 1
                pkg_id = self.db.add_installed(
                    name=name, version=version, release=_release,
                    install_method="archive",
                    archive_path=recorded_archive_path(archive_path),
                    tier=pkginfo.get("tier"),
                    description=pkginfo.get("description"),
                    license_=pkginfo.get("license"),
                    # _parse_pkginfo renames the on-disk `builddate` key
                    # to `build_date` (pkm/repo.py:593-595). Look up the
                    # post-rename key.
                    build_date=pkginfo.get("build_date"),
                    # Q9: caller threads 'manual' (user-requested) or
                    # 'dependency' (dep-resolution-pulled) per the
                    # install_reason kwarg on PackageInstaller.install.
                    install_reason=install_reason,
                    # 3.0-F28: persist the declared activation semantics so the
                    # post-transaction reboot banner + restart classification
                    # read it back off the installed row. Absent key => 0.
                    reboot_required=1 if pkginfo.get("reboot_required") else 0,
                    commit=False,
                    # Declared per the add_installed destructive contract: a
                    # reinstall or upgrade of an installed name cascades its
                    # files and depends away here, and both are re-added
                    # immediately below inside this same transaction.
                    replace_existing=True,
                )
                self.db.add_files(pkg_id, file_list, hashes=hashes_for_db, commit=False)
                # Until its last post-install step has ended this install is
                # unfinished, and the row says so from the moment it exists:
                # the mark rides this transaction, so it reaches the disk in
                # the same commit as the row, before the first file. The end
                # of the last step below clears it; a step that fails in a
                # way pkm already marks writes its own reason in its place.
                unfinished = unfinished_install_mark(
                    version, _release,
                    datetime.now(timezone.utc).isoformat(timespec="seconds"))
                self.db.mark_unfinished_install(pkg_id, unfinished)

                # H-004: persist runtime deps so `pkm depends` works + `pkm
                # remove` reverse-dep safety check has data to trip on. Deps
                # come from .PKGINFO depend=X lines (per-entry, repeated).
                runtime_deps = pkginfo.get("depends", [])
                if runtime_deps:
                    self.db.add_depends(
                        pkg_id,
                        [(d, "runtime") for d in runtime_deps],
                        commit=False,
                    )

                superseded_names = []
                for pred in predecessors_to_supersede:
                    overlap = self._paths_owned_by(pred["name"], file_list)
                    if overlap:
                        self.db.transfer_file_ownership(
                            pred["name"], pkg_id, overlap, hashes=hashes_for_db
                        )
                    self.db.mark_superseded(pred["name"], name)
                    superseded_names.append(pred["name"])

                self.db.log_operation(
                    "install", name, new_version=version, method="archive",
                    commit=False,
                )
                self.db.conn.execute("COMMIT")
            except Exception as e:
                self.db.conn.execute("ROLLBACK")
                journal.restore(self.root, _record_before)
                return False, (
                    f"Install of {name} {version} {DB_FAILED_BEFORE_DEPLOY}. "
                    f"Error: {e}"
                )

            # Deploy to target filesystem. This is the gate-3 line: if the
            # extract succeeds, the supersede transaction below records the
            # ownership transfer; if it fails, no DB changes happen and
            # predecessors keep their records.
            #
            # H-022: tarfile + PEP 706 'data' filter (path-traversal /
            # absolute-path / escape-via-symlink hardening). The exclude
            # set covers (a) H-008 archive-metadata files which are
            # provenance only and not deployed to the target, and (b) Q4
            # config-protected /etc/* paths the user has diverged from
            # baseline (handled via .pkmnew sidecars after deploy).
            #
            # The deploy prepares directory permissions separately because
            # the data filter clears them. tarfile.makedir catches
            # FileExistsError silently so an existing directory-symlink
            # (e.g. /lib → /usr/lib for usr-merge) is preserved and
            # subsequent file members traverse through it (matches
            # --keep-directory-symlink). The top-level usr-merge collision
            # safety check above remains the strict-fail line for
            # archive-vs-host filesystem-shape mismatches.
            deploy_excludes = (
                _ARCHIVE_METADATA_FILES | _ARCHIVE_METADATA_DIRS
                | set(config_plan["protect"])
            )

            # Drop stale compiled bytecode for every Python module this
            # deploy is about to replace — BEFORE the archive lands.
            #
            # An upgrade that replaces a .py file leaves the __pycache__
            # entry compiled from the PREVIOUS source sitting beside it, and
            # a subsequent invocation can execute that old bytecode instead
            # of the code that was just installed. Measured on an installed
            # system 2026-08-06: pkm's own upgrade deployed at 11:45:17 and
            # the next invocation twelve seconds later ran a code path that
            # had been removed from the source on disk, with the recompile
            # not happening until 11:48.
            #
            # This is a silent-failure class defect and not a cosmetic one: a
            # security fix that is installed but not EXECUTED is a fix the
            # user has been told they have and does not. Deleting the
            # compiled copy is safe under every condition — CPython
            # regenerates it on the next import, an unwritable cache
            # directory simply means it was never ours to manage, and no
            # package records or installed source files are touched.
            #
            # ORDER IS LOAD-BEARING. This call used to sit AFTER the extract,
            # where it deleted the compiled files the archive had just
            # deployed — the package's own, recorded, checksummed .pyc files.
            # Every install of a Python package then failed `pkm verify` with
            # each of those files reported missing: thousands of entries on a
            # fresh installation, on every machine (measured on two installs
            # 2026-09-02). Purging first removes only what the previous
            # version left behind; the archive then lays down its own
            # compiled files and they stay.
            _purge_stale_bytecode(self.root, file_list)


            # The second long part, and the one that writes to the live
            # filesystem — named for the same reason as the extract above.
            if reporter:
                reporter.phase("Deploy", f"writing {name} into place")
            ok, err = _safe_extract_tar(
                archive_path, self.root, exclude_paths=deploy_excludes,
                reporter=reporter, counted_as="written into place",
                recorded_dirs=recorded_dirs,
            )
            if ok:
                ok, err = lay_down_with_the_line(config_plan["with_the_line"])
            if not ok:
                if journal.stopped_install(self.db, self.root) == name:
                    record = journal.standing(self.db, self.root)
                    return False, (f"Failed to deploy: {err}.\n"
                                   + "\n".join(journal.statement(record, self.root)))
                return False, (
                    f"Failed to deploy: {err}. The row and its file list stay "
                    f"marked unfinished; a reinstall finishes it.")

            # A cached compiled copy of a module this deploy replaced can live
            # where the purge above never looks (a bytecode cache prefix); the
            # deploy time on each Python source it wrote, other than one the
            # archive ships a compiled copy of, makes every such copy miss.
            # ORDER IS LOAD-BEARING: after the extract, which writes the
            # archive's time, and before the hook's snapshot below, which would
            # otherwise read this change as a write of the hook's own.
            _stamp_deployed_python_sources(
                self.root, file_list, skip=config_plan["protect"],
            )

            # Restore setuid/setgid/sticky bits that hardened-tar dropped.
            try:
                with tarfile.open(str(archive_path)) as tf:
                    _special_members = tf.getmembers()
            except (OSError, tarfile.TarError) as e:
                # Can't read the archive to learn which bits to restore. The
                # deploy extract above already read it, so this is unexpected —
                # fail closed rather than silently skip privilege-bit restore.
                return False, (
                    f"setuid restore: cannot re-read archive for {name}: {e}"
                )
            # PI-Z11 (2026-07-06, Zephyrus): the extract filter deploys every
            # file root:root, and this loop used to restore ONLY the s-bits —
            # so a member the archive records as e.g. `wall 2755 root:tty`
            # landed setgid-ROOT on the installed system (a privilege-surface
            # regression; installer-side twin of the L29 archiver chown bug).
            # Restore non-root ownership recorded in the archive, resolving
            # names against the INSTALL TARGET's passwd/group databases
            # (never the host's). Ordering is load-bearing: the kernel clears
            # setuid/setgid on ANY chown of a regular file, so ownership is
            # restored FIRST and the mode is (re)applied after. A name the
            # target cannot resolve is warned LOUDLY and left root:root — the
            # packages whose own post-install hooks create their users (at,
            # fcron, dbus: the already-ledgered hook-chown class) own that
            # window; failing the whole install here would deadlock them.
            #
            # Narrowed 2026-09-20 after an archive's directory ownership was
            # applied to a running system's real /usr and /usr/bin: the restore
            # covers FILE members owned by SYSTEM accounts only. Directory
            # members and ordinary-account owners are reported and left alone —
            # both cases are commented where they are handled below.
            _ids = None  # lazy: (users{name:uid}, groups{name:gid})
            for member in _special_members:
                if not (member.isfile() or member.isdir()):
                    continue
                special = member.mode & (stat.S_ISUID | stat.S_ISGID | stat.S_ISVTX)
                uname = (member.uname or "").strip()
                gname = (member.gname or "").strip()
                wants_owner = (uname not in ("", "root")) or (gname not in ("", "root"))
                if not special and not wants_owner:
                    continue
                _rel = _member_target_path(member.name, _deploy_remaps)
                if _rel is None or _climbs_out(_rel):
                    continue  # the deploy dropped this entry
                deployed = (self.root / _rel).resolve()
                try:
                    deployed.relative_to(self.root.resolve())
                except ValueError:
                    continue  # path escapes install root
                if not deployed.exists():
                    continue
                if wants_owner and member.isdir():
                    # A DIRECTORY THE TARGET ALREADY HAD IS NEVER RE-OWNED.
                    #
                    # Measured on a running installation 2026-09-20: an archive
                    # carrying the directory entries `usr/` and `usr/bin/`
                    # recorded as an ordinary account was installed, and this
                    # loop chowned the machine's REAL /usr and /usr/bin to that
                    # account — the check was only `deployed.exists()`, which
                    # is true for every directory a running system already has.
                    # An unprivileged account could then write to /usr/bin, and
                    # sshd refused its authorized-keys command with "bad
                    # ownership or modes for directory /usr/bin" on every
                    # authentication until the owner was restored by hand.
                    #
                    # That was answered by refusing EVERY directory, which was
                    # the right narrowing to make at the time and the wrong
                    # rule to keep: it drew a line by member type where the
                    # file rule draws it by what the ownership IS and whose
                    # the object is. The line is now the same one, in two
                    # parts. A directory the target already had belongs to the
                    # target, whoever the archive says owns it. A directory
                    # THIS deploy created is the package's own, and its
                    # recorded ownership is applied when it resolves to a
                    # system account — exactly the test a file member passes.
                    # An ordinary account is refused for a directory as it is
                    # for a file, below.
                    #
                    # This changes nothing about what the tree ships today:
                    # every chown to a service account under packages/ runs in
                    # post_install on the live system, after the account
                    # exists — the enumerated set is /var/spool/atjobs,
                    # /var/spool/atspool, /var/spool/exim, /var/spool/fcron,
                    # /var/lib/openldap, /etc/openldap/slapd.d, /var/lib/gdm
                    # and the service directories of the optional servers —
                    # and the builder's staging chokepoint
                    # (igos-build/builder.py, _force_root_ownership) forces
                    # root:root on anything staged with an id at or above
                    # _ORDINARY_ID_MIN. The rule is what an archive would meet
                    # if one ever did stage a service-owned directory of its
                    # own making.
                    if _rel in _pre_existing_dirs:
                        if _ids is None:
                            _ids = _read_target_ids(self.root)
                        here = deployed.stat()
                        recorded = (
                            0 if uname in ("", "root") else _ids[0].get(uname),
                            0 if gname in ("", "root") else _ids[1].get(gname))
                        # The same system account on both sides is nothing
                        # to tell: every upgrade of CUPS warned about
                        # /etc/cups. An archive that names an ordinary
                        # account is always told, whoever owns it here.
                        if (recorded != (here.st_uid, here.st_gid)
                                or any(i is not None and i >= _ORDINARY_ID_MIN
                                       for i in recorded)):
                            print(
                                f"  WARNING: archive records the DIRECTORY "
                                f"{_member_display_path(member.name)} as "
                                f"{uname or 'root'}:{gname or 'root'}, but that "
                                f"directory already existed on the target — its "
                                f"ownership belongs to the machine and is left as "
                                f"it is. A package that needs a service-owned "
                                f"directory of its own sets that in its "
                                f"post-install hook.",
                                file=sys.stderr,
                            )
                        wants_owner = False
                if wants_owner:
                    if _ids is None:
                        _ids = _read_target_ids(self.root)
                    uid = _ids[0].get(uname, 0) if uname not in ("", "root") else 0
                    gid = _ids[1].get(gname, 0) if gname not in ("", "root") else 0
                    unresolved = [
                        n for n, table in ((uname, _ids[0]), (gname, _ids[1]))
                        if n not in ("", "root") and n not in table
                    ]
                    if unresolved:
                        print(
                            f"  WARNING: archive records "
                            f"{_member_display_path(member.name)} as "
                            f"{uname or 'root'}:{gname or 'root'} but the "
                            f"target does not define {', '.join(unresolved)} "
                            f"— left root-owned; the owning package's hook "
                            f"must correct it.",
                            file=sys.stderr,
                        )
                    elif uid >= _ORDINARY_ID_MIN or gid >= _ORDINARY_ID_MIN:
                        # AN ORDINARY ACCOUNT NEVER RECEIVES A DEPLOYED FILE,
                        # AND NEVER A DEPLOYED DIRECTORY EITHER. The same line
                        # the builder's staging chokepoint draws: an id at or
                        # above _ORDINARY_ID_MIN in an archive is the
                        # build-user leak class, never a service account.
                        # Applying it hands a path in a system location to a
                        # person who can then rewrite what lives there — which
                        # is what a directory grants for everything inside it.
                        if special & (stat.S_ISUID | stat.S_ISGID):
                            return False, (
                                f"{_member_display_path(member.name)} in {name} carries "
                                f"setuid/setgid and records the owner "
                                f"{uname or 'root'}:{gname or 'root'}, which "
                                f"resolves to an ordinary account "
                                f"({uid}:{gid}) on the target. A privileged "
                                f"program, or a directory that passes its "
                                f"group on to what is created inside it, "
                                f"owned by an ordinary account is an "
                                f"escalation primitive — install refused."
                            )
                        print(
                            f"  WARNING: archive records "
                            f"{_member_display_path(member.name)} as "
                            f"{uname or 'root'}:{gname or 'root'}, which "
                            f"resolves to an ordinary account ({uid}:{gid}) "
                            f"on the target — left root-owned. A shipped "
                            f"package records only system accounts here; an "
                            f"ordinary id means the archive carried the "
                            f"building account's ownership.",
                            file=sys.stderr,
                        )
                    else:
                        try:
                            os.chown(str(deployed), uid, gid)
                        except OSError as e:
                            if special & (stat.S_ISUID | stat.S_ISGID):
                                return False, (
                                    f"Failed to restore ownership "
                                    f"{uname}:{gname} on "
                                    f"{_member_display_path(member.name)} for {name}: "
                                    f"{e}. Refusing to leave a privileged "
                                    f"file wrongly owned — install aborted."
                                )
                            print(
                                f"  WARNING: could not restore ownership "
                                f"{uname}:{gname} on "
                                f"{_member_display_path(member.name)} for {name}: {e}",
                                file=sys.stderr,
                            )
                if not member.isfile() or not special:
                    # Ownership-only member (or a dir): the chown above (if
                    # any) cleared no file s-bits worth re-applying here.
                    continue
                try:
                    deployed.chmod(member.mode)
                except OSError as e:
                    if _TRACE_AVAILABLE:
                        try:
                            _trace.trace_event(
                                "pkm_setuid_restore_failed",
                                pkg=name, member=member.name, err=str(e),
                            )
                        except Exception:
                            pass
                    # PKM-A24: a setuid/setgid bit that could NOT be restored is
                    # a security-relevant MASKED failure — the privileged binary
                    # lands non-setuid SILENTLY. Fail closed for the privilege
                    # bits (the old code WARN-and-continued). A sticky-only
                    # failure (e.g. on a dir) is not a privilege surface, so it
                    # stays a warning.
                    if member.mode & (stat.S_ISUID | stat.S_ISGID):
                        return False, (
                            f"Failed to restore the setuid/setgid bit on "
                            f"{_member_display_path(member.name)} for "
                            f"{name}: {e}. "
                            f"Refusing to leave a privileged binary non-setuid "
                            f"silently — install aborted."
                        )
                    print(
                        f"  WARNING: could not restore sticky bit on "
                        f"{_member_display_path(member.name)} for {name}: {e}",
                        file=sys.stderr,
                    )

            # Q4 ratchet: for unedited /etc/* paths that deployed normally,
            # advance the recorded baseline to the new stock so subsequent
            # upgrades treat new stock as the comparison surface. After the
            # deploy, because a baseline names content that is on disk: a
            # stop before this commit leaves the old baseline and the row
            # still marked unfinished, and the reinstall that finishes it
            # ratchets then.
            self.db.conn.execute("BEGIN")
            try:
                ratchet_baselines(
                    self.db, config_plan["update_baselines"], commit=False,
                )
                self.db.conn.execute("COMMIT")
            except Exception as e:
                self.db.conn.execute("ROLLBACK")
                return False, (
                    f"Install of {name} {version} {DB_FAILED_AFTER_DEPLOY}. "
                    f"The configuration baselines were not advanced; the row "
                    f"stays marked unfinished. Error: {e}"
                )
            # THE COMMIT IS ON THE DISK: the transaction's record goes, and
            # only now. Removed before the commit, a stop between the two
            # would leave placed files with no row and nothing saying so. A
            # record that cannot be removed is a leftover the row disproves
            # (journal.standing), so it does not fail a committed install.
            try:
                journal.clear(self.root)
            except OSError:
                pass

            # Q4 materialize: copy each staging→<live>.pkmnew for the
            # protected paths. Runs AFTER the DB commit because (a) it is
            # purely filesystem-side and not transactional, (b) an orphan
            # .pkmnew written when the DB transaction subsequently rolled
            # back would mislead the user; placing it after COMMIT means
            # the sidecar only exists when the package row really landed.
            pkmnew_written = materialize_pkmnew_sidecars(
                config_plan["pkmnew_writes"],
            )
            # Hand the caller the sidecar paths as DATA, not as prose buried
            # in the return message. The upgrade loop discards that message
            # on success, which is exactly how sidecars written during a
            # upgrade round were never printed on any of the four systems that
            # reported it: they existed, the install knew about them, and
            # nothing the user saw said so. A list the caller owns cannot be
            # discarded by accident the way a substring of a message can.
            if sidecars_out is not None:
                try:
                    sidecars_out.extend(pkmnew_written)
                except Exception:
                    pass

            # Generate text manifest reflecting the supersede outcome, then
            # record its sha256 on the row. Without that stamp the row's
            # manifest_sha256 stays NULL, which import_manifests reads as
            # "provenance unproven" and re-registers on its first pass — so
            # every installed package took a needless re-register from the
            # moment it was installed.
            manifest_sha256 = self._write_manifest(
                name, version, file_list,
                hashes=hashes_for_db,
                supersedes=superseded_names,
                # S-3: the archive's own description, so a later re-register
                # cannot overwrite the row's real description with a
                # placeholder this writer invented.
                description=pkginfo.get("description"),
                # Release honesty: emit exactly what the committed row records
                # (from .PKGINFO pkgrel above), read back rather than re-derived,
                # so the manifest and the DB cannot disagree. A header-less
                # manifest is what let a later corpus-wide `pkm import` re-register
                # this row at the schema default and erase the true release.
                release=(self.db.get_installed(name) or {}).get("release"),
            )
            self.db.set_manifest_sha256(name, manifest_sha256)

            # D-005 Phase A: fire per-package post-install runtime hook if
            # shipped. Hook lives at <root>/var/lib/pkm/hooks/<name>/post-install
            # (executable). Used by linux-kernel to rebuild + sign the UKI on
            # every install/upgrade per D-005 Option A. Pre-Q2-framework path;
            # kept for backward compatibility with linux-kernel's existing wiring.
            # Its status is kept: a hook that refused to sign, or that left the
            # boot path stale, leaves this install not finished
            # (SIGNING_REFUSED_EXIT and BOOT_PATH_STALE_EXIT, reported below).
            with progress.package_question():
                post_install_rc = self._run_post_install_hook(name, version)

            # Q2 hook framework (approved 2026-05-19) +
            # canonical pre/post split (2026-05-27 sysusers migration).
            # Order:
            #   1. canonical_pre — sysusers + tmpfiles. Mirrors Arch's
            #      systemd-sysusers.hook / systemd-tmpfiles.hook pacman
            #      hooks. Creates users + runtime dirs declared by the
            #      package's own sysusers.d/tmpfiles.d files so the
            #      archive lifecycle hook can chown to them without
            #      pre-creating them in build.sh useradd/groupadd (which
            #      ran on the BUILD VM at the wrong layer).
            #   2. archive_lifecycle — per-package .scripts/post_install.sh
            #      (opt-in, bespoke packages). Now safe to chown to the
            #      sysusers-declared user because step 1 created it.
            #   3. canonical_post — depmod/ldconfig/glib-compile-schemas/
            #      apparmor-reload/icon-cache/etc. Fired AFTER per-package
            #      lifecycle so any files written by step 2 are seen.
            canonical_pre_result = run_canonical_hooks(
                self.root, file_list, name, version, "install",
                hooks=CANONICAL_HOOKS_PRE, note_fold=self.note_fold,
            )
            # D-9 (hook-output recording): a sealed lifecycle hook writes
            # files that no manifest declares, and an unrecorded write is an
            # unowned file — `pkm provides` denies it, `pkm remove` strands
            # it, and the squashfs ownership gate refuses the image or ships
            # it unaccounted. Bracket the hook with a filesystem snapshot so
            # what it wrote is measured rather than predicted. Only an archive
            # that SHIPS the hook takes the two walks, and they are bounded
            # (pkm.hookrecord.walk_bound): computed once here from the files
            # table, which already holds this package's own rows, they stay on
            # the filesystems that hold installed packages' files and out of
            # this install's own staging directory, and both walks cover the
            # same ground. A person watching is told before the first walk
            # what is being walked and how much of it there is, and each walk
            # shows its count and a bar while it runs (pkm/progress.py), so
            # the deploy line no longer stands over a silent wait.
            hook_present = archive_lifecycle_hook_path(
                staging, "post_install",
            ) is not None
            try:
                walk = (
                    walk_bound(self.root, self.db.all_owned_paths(),
                               exclude=(staging,))
                    if hook_present else None
                )
                if hook_present and reporter:
                    reporter.done(format_walk_declaration(name, walk))
                snap_before = (
                    self._hook_walk(walk, reporter) if hook_present else None
                )
            except KeyboardInterrupt:
                raise WalkInterrupted(
                    self._walk_stopped_line(name, script_ran=False),
                    name) from None
            # What each of the package's own payload paths IS at the same
            # moment (a file's sha256, a link's target): the snapshot's ctime
            # says that a path was touched, and these decide whether its
            # bytes were rewritten or only its metadata moved.
            own_before = (
                self._own_payload_states(name) if hook_present else None
            )
            with progress.package_question():
                archive_hook_result = run_archive_lifecycle_hook(
                    staging, "post_install", name, version, self.root,
                )
            record_messages = []
            generated_paths = []
            own_modified = []
            if hook_present:
                (generated_paths, own_modified,
                 record_messages) = self._record_hook_outputs(
                    name, snap_before, own_before, walk=walk,
                    reporter=reporter,
                )
                # What the bound left out, each path named once for both
                # walks, whether or not the hook wrote anything.
                record_messages = record_messages + format_bound_lines(walk)
            # The module tables depmod writes are hook-managed BY RULE for a
            # package whose payload ships them, with a hook of its own or
            # without one (pkm.hookrecord, DEPMOD_TABLES): the next module any
            # package adds rewrites them, and a byte check on them reported
            # the kernel that ships them as modified.
            by_rule, rule_messages = self._record_hook_managed_by_rule(
                name, file_list,
            )
            record_messages = record_messages + rule_messages
            canonical_result = run_canonical_hooks(
                self.root, file_list, name, version, "install",
                note_fold=self.note_fold,
            )
            hook_summary = format_hook_summary(
                canonical_pre_result, archive_hook_result, canonical_result,
            )
            if record_messages:
                hook_summary = (
                    (hook_summary + "\n") if hook_summary else ""
                ) + "\n".join(record_messages)

            # The text manifest is the transparency mirror of the rows, and
            # `pkm import` rebuilds those rows FROM it — add_installed's
            # INSERT OR REPLACE cascades the old file rows away first. A
            # generated path recorded in the database but absent from the
            # manifest therefore survives exactly until the next corpus-wide
            # import, which runs after every bash-tier package build. Re-emit
            # the manifest from the committed rows so the two agree, and
            # re-stamp its hash so provenance still matches the bytes.
            #
            # The re-emit also fires when the hook only REWROTE the package's
            # own payload and created nothing (D-9b). Those paths are already
            # in file_list, so the file set does not change — what changes is
            # that the manifest now STATES their classification in
            # HOOK-MANAGED headers. Without the re-emit the reclassification
            # existed only in the SQLite row, and a from-scratch import, which
            # has no row to carry it from, registered the file as ordinary
            # owned content for the metadata-sync gate to byte-compare against
            # the pre-hook archive bytes.
            #
            # The tables hook-managed by rule are stated the same way, so the
            # manifest says what the rows say.
            if generated_paths or own_modified or by_rule:
                manifest_sha256 = self._write_manifest(
                    name, version,
                    file_list + generated_paths,
                    hashes=self.db.get_file_checksums(name),
                    supersedes=superseded_names,
                    description=pkginfo.get("description"),
                    release=(self.db.get_installed(name) or {}).get("release"),
                    generated=generated_paths + own_modified + by_rule,
                )
                self.db.set_manifest_sha256(name, manifest_sha256)

            # PKM-E post-install reconcile: hooks (and the legacy UKI
            # signing hook above) may rewrite files AFTER their archive
            # hashes were recorded in add_files — re-record this package's
            # non-config file hashes from the live tree so `verify` checks
            # reality, not the pre-hook archive bytes. Scoped to the
            # just-deployed file list: those files came from a verified
            # archive this transaction, so re-recording them is safe; an
            # unscoped reconcile would re-bless unrelated files.
            self.db.reconcile_checksums_from_live(paths=file_list)

            file_count = len([f for f in file_list if not f.endswith("/")])
            extra = ""
            if superseded_names:
                extra = f" — superseded {', '.join(superseded_names)}"

            # Transparency layer (opt-in): list the deployed files WITH their
            # target paths (≤50 inline, else a per-dir breakdown + a pointer
            # to the full list), then the hook/config-merge summary. None
            # keeps the legacy silent (ok, msg) contract for Forge + tests.
            if reporter:
                reporter.file_list(
                    file_list, action="Deploy", pkg=name, root=self.root,
                )

            critical_hook_ids = (
                canonical_pre_result.critical_failures
                + archive_hook_result.critical_failures
                + canonical_result.critical_failures
            )
            # A package's own post-install hook that REFUSED to sign: the boot
            # image or driver modules it exists to sign were not signed, so the
            # install did not finish. This used to be a warning, and the
            # NVIDIA driver install reported success while the boot image
            # carrying its cmdline was refused — the machine rebooted into an
            # output that stayed dark (measured 2026-10-16). A hook that left
            # the boot path stale did not finish either, for its own reason.
            signing_refused = post_install_rc == SIGNING_REFUSED_EXIT
            if signing_refused:
                critical_hook_ids = critical_hook_ids + [
                    f"{name} post-install (refused to sign)"]
            boot_path_stale = post_install_rc == BOOT_PATH_STALE_EXIT
            if boot_path_stale:
                critical_hook_ids = critical_hook_ids + [
                    f"{name} post-install (left the boot path stale)"]
            if critical_hook_ids:
                # Critical hook failure surfaces install as failed-with-rollback-
                # required. Deploy + DB commit already happened; the caller
                # (cmd_install / cmd_upgrade) decides whether to invoke the Q1
                # rollback flow. Hook summary is included so the user can see
                # which hook failed and why before deciding.
                # PKM-A25: the package IS fully registered (DB+FS) — returning
                # False alone made it masquerade as a generic failure while
                # `pkm list`/`verify` showed it as a normal install. Record a
                # DURABLE degraded marker on the installed row so the degraded
                # state is visible until a successful reinstall clears it.
                self.db.mark_degraded(name, ", ".join(critical_hook_ids))
                if reporter and hook_summary:
                    for line in hook_summary.splitlines():
                        reporter.info(line)
                # The sidecars were written BEFORE the hooks ran, so they
                # exist whether or not a critical hook then failed — and
                # this early return used to skip the block that names them,
                # which is how a degraded install swallowed its own pending
                # config-merge work. A user whose install went wrong needs
                # that list MORE than one whose install went right, not
                # less.
                degraded_pkmnew = summary_lines(pkmnew_written)
                if reporter and degraded_pkmnew:
                    for line in degraded_pkmnew.splitlines():
                        reporter.info(line)
                if reporter:
                    for line in co_owned_lines:
                        reporter.info(line)
                # The next step is the caller's: it knows whether anything was
                # rolled back and which command finishes this package (cli.py
                # _unfinished_advice). A refusal alone keeps its caution here: a
                # refusing signer writes no boot image, so the machine still
                # boots the signed one it had and a reboot does not take this
                # package into use. A stale boot path keeps the same caution:
                # the next boot may start the previous kernel, or a new image
                # whose parts were not brought up to date for this one.
                caution = (" It refused to sign, so do not reboot for it yet."
                           if signing_refused and len(critical_hook_ids) == 1
                           else " It left the boot path stale, so do not reboot "
                                "for it yet."
                           if boot_path_stale and len(critical_hook_ids) == 1
                           else "")
                return False, (
                    f"Installed {name} {self._installed_vr(name, version)} "
                    f"({file_count} files){extra}, "
                    f"but critical post-install hook(s) FAILED: "
                    f"{', '.join(critical_hook_ids)}. Live system state may "
                    f"diverge from package metadata. Package marked DEGRADED "
                    f"(see `pkm list`/`pkm verify`).{caution}\n"
                    f"{hook_summary}"
                    + (f"\n{degraded_pkmnew}" if degraded_pkmnew else "")
                    + "".join(f"\n{line}" for line in co_owned_lines)
                )

            # The last step has ended. Only now does the row stop saying that
            # this install is unfinished.
            self.db.clear_unfinished_install(name, unfinished)

            msg = (f"Installed {name} {self._installed_vr(name, version)} "
                   f"({file_count} files){extra}")
            if hook_summary:
                msg = msg + "\n" + hook_summary
            # The co-owners, in the message a caller without a reporter keeps
            # (the system installer records it per package) and on the
            # reporter below.
            for line in co_owned_lines:
                msg = msg + "\n" + line
            # PKM-A25: the systemd daemon-reload hook is intentionally
            # non-critical (a stale unit cache is recoverable, not broken
            # state), but a SILENT failure means systemd keeps running stale
            # unit definitions. If it failed, emit a SPECIFIC remediation so the
            # user knows the exact fix instead of guessing from a generic warn.
            daemon_reload_failed = any(
                "systemd-daemon-reload" in r.cosmetic_failures
                for r in (canonical_pre_result, archive_hook_result,
                          canonical_result)
            )
            daemon_reload_hint = None
            if daemon_reload_failed:
                daemon_reload_hint = (
                    "  NOTE: `systemctl daemon-reload` did not run — systemd is "
                    "still using the OLD unit definitions for this package. Run "
                    "`sudo systemctl daemon-reload` so the new/updated units "
                    "take effect."
                )
                msg = msg + "\n" + daemon_reload_hint
            # Q4: surface .pkmnew sidecars in the success message so the
            # operator sees pending config-merge work without scrolling
            # back through per-package output.
            pkmnew_summary = summary_lines(pkmnew_written)
            if pkmnew_summary:
                msg = msg + "\n" + pkmnew_summary

            if reporter:
                if hook_summary:
                    for line in hook_summary.splitlines():
                        reporter.info(line)
                for line in co_owned_lines:
                    reporter.info(line)
                if daemon_reload_hint:
                    reporter.warn(daemon_reload_hint.strip())  # PKM-A25
                if pkmnew_summary:
                    for line in pkmnew_summary.splitlines():
                        reporter.info(line)
                # RELEASE-BEARING COMPLETION LINE. The old line printed the
                # version alone, so `forge 1.0.0` read identically whether it
                # had just replaced release 133 with 110 or the reverse. The
                # release is read back off the row that was just written,
                # which is the authority for what is now installed — not the
                # archive metadata, which the ingestion may have adjusted.
                _row = self.db.get_installed(name) or {}
                _vr = f"{version}-{_row.get('release', 1)}"
                _payload = _row.get("payload_version")
                if _payload:
                    _vr += f" (payload {_payload})"
                reporter.installed(name, f"{_vr}{extra}")
                reporter.blank()
            return True, msg

        finally:
            shutil.rmtree(staging, ignore_errors=True)

    def _installed_vr(self, name, version):
        """``<version>-<release>`` for the row just written, or the bare version.

        The completion LINE has been release-bearing since the transaction
        lines were; these MESSAGES still said "Installed intergen 0.1.0", and
        the degraded-install message is the one a user needs most — it is what
        they read when a critical hook failed and they have to decide what is
        actually on the machine.

        Read back off the installed row rather than off the archive metadata,
        which the ingestion may have adjusted, and the same helper the
        transaction lines use so the two cannot drift. A row that cannot be
        read falls back to the bare version: saying less is right, inventing a
        release is not.
        """
        from . import txn as _txn
        row = self.db.get_installed(name)
        if not row:
            return version
        return _txn.format_vr(row)

    def _run_post_install_hook(self, name, version):
        """Fire per-package post-install runtime hook if shipped.

        Pkm-runtime hook surface for packages that need to do work on the
        live system after deploy (UKI rebuild per D-005, cache regeneration,
        depmod, etc.). Hook lives at
        <root>/var/lib/pkm/hooks/<name>/post-install (executable).

        Environment provided to the hook:
            PKM_PACKAGE_NAME      — package name
            PKM_PACKAGE_VERSION   — package version
            PKM_PACKAGE_ROOT      — install root (e.g. "/" or a chroot)
                                    — from the HOOK's perspective. When pkm
                                    chroots before running the hook, this
                                    is "/" because the hook now sees the
                                    target as its own root.

        Chroot-aware execution: when self.root != "/" (Forge install or
        any other chroot-target deploy), the hook is executed under
        chroot(self.root). Without this, hooks that reference filesystem-
        rooted paths like /boot/vmlinuz-*, /boot/efi/EFI/Linux/,
        /etc/kernel/cmdline, /var/log/* resolve to the HOST install
        (live ISO + workstation) rather than the target install — the
        linux-kernel:post-install hook then silently fails to write the
        UKI to the target's ESP because /boot/efi inside the host context
        isn't a mountpoint for the target's /dev/sda1.
        Surfaced 2026-05-26 install #18 first-boot: no UKI on ESP, GRUB
        chainload only, missing initramfs, "@" symbol console artifact
        in the early-boot window before systemd-vconsole-setup runs.

        The fix mirrors the chroot-context guards we land in canonical
        hooks (pkm/hooks.py:_apparmor_parser_cmd, _systemctl_daemon_reload_cmd)
        but in the opposite direction: canonical hooks SKIP for chroot;
        per-package hooks RUN UNDER CHROOT for chroot. That's because
        canonical hooks touch the running kernel's LSM/init (which the
        target doesn't have yet), but per-package hooks like UKI rebuild
        operate on the TARGET filesystem and want target-rooted paths.

        Failure is non-fatal: log + continue. The deploy + DB transaction
        already committed; the hook is a side-channel that can be re-run
        manually if it fails. The two exceptions are a hook that REFUSED to
        sign (exit SIGNING_REFUSED_EXIT) and one that left the boot path stale
        (exit BOOT_PATH_STALE_EXIT): the caller reports either install as not
        finished.

        Returns the hook's exit status, or None when no hook ran.
        """
        hook = self.root / "var" / "lib" / "pkm" / "hooks" / name / "post-install"
        if not hook.is_file() or not os.access(str(hook), os.X_OK):
            return None
        # H-024 (same vulnerability class as _run_helper): strip env to
        # HELPER_ENV_ALLOWLIST. Hook executes as the install process; inherited
        # LD_PRELOAD / *_PROXY / PYTHONPATH would let an attacker who can set
        # parent-env vars compromise hook execution.
        try:
            env = helper_environment()
        except HelperEnvironmentError as e:
            print(
                f"  WARNING: post-install hook for {name} not run: {e} "
                f"Re-run manually once the variable is corrected: {hook}",
                file=sys.stderr,
            )
            return None
        # The signing passphrase, when whatever started pkm holds one (the
        # system installer, for the length of its package phase). Only this
        # hook path receives it; see MOK_PASSPHRASE_VAR.
        passphrase = os.environ.get(MOK_PASSPHRASE_VAR)
        if passphrase:
            env[MOK_PASSPHRASE_VAR] = passphrase
        # A person at the terminal has time to return with the signing key.
        # Do not inherit a caller's arbitrary timeout or send it to helpers.
        if sys.stdin.isatty():
            env["MOK_ASK_TIMEOUT"] = "900"
        if self._kernel_pending:
            env["PKM_KERNEL_PENDING"] = "1"
        env["PKM_PACKAGE_NAME"] = name
        env["PKM_PACKAGE_VERSION"] = version

        if str(self.root) == "/":
            # Live-system install: run hook directly. PKM_PACKAGE_ROOT="/"
            # is the natural value the hook would compute itself.
            env["PKM_PACKAGE_ROOT"] = "/"
        else:
            # Chroot install: execute hook under chroot(self.root) so all
            # filesystem-rooted paths inside the hook (/boot, /boot/efi,
            # /etc, /var, /usr) resolve to the target instead of the host.
            # The bind-mounts of /dev /proc /sys are set up upstream by
            # the install pipeline at PHASE_VIRTUAL_FS
            # (installer/backend/hooks.py:mount_virtual_fs), so chroot
            # has everything it needs. PKM_PACKAGE_ROOT="/" because inside
            # the chroot, the target IS the root.
            env["PKM_PACKAGE_ROOT"] = "/"
        cmd = _post_install_hook_cmd(self.root, hook)

        try:
            if _TRACE_AVAILABLE:
                _trace.trace_event(
                    "pkm_hook_fire", pkg=name, hook="post_install",
                    script_path=str(hook), argv=cmd,
                )
                # Use traced_run to capture argv + rc + stdout + stderr.
                result = _trace.traced_run(
                    cmd, env=env, phase="pkm_post_install",
                    intent=f"post_install hook for {name}", pkg=name,
                    stream_output=True,
                )
                _trace.trace_event(
                    "pkm_hook_done", pkg=name, hook="post_install",
                    rc=result.returncode,
                )
            else:
                result = subprocess.run(cmd, env=env)  # trace-coverage: allow — _trace shim unavailable fallback
            if result.returncode == SIGNING_REFUSED_EXIT:
                print(
                    f"  ERROR: {name} REFUSED TO SIGN, so its install is not "
                    f"finished; its own lines above say why.",
                    file=sys.stderr,
                )
            elif result.returncode == BOOT_PATH_STALE_EXIT:
                print(
                    f"  ERROR: post-install hook for {name} LEFT THE BOOT PATH "
                    f"STALE (exit {result.returncode}); its own output above "
                    f"says what was not brought up to date and how to finish. "
                    f"This install is not finished.",
                    file=sys.stderr,
                )
            elif result.returncode != 0:
                print(
                    f"  WARNING: post-install hook for {name} exited "
                    f"{result.returncode}; install proceeds (hook is "
                    f"non-fatal). Re-run manually: {hook}",
                    file=sys.stderr,
                )
            return result.returncode
        except (OSError, subprocess.SubprocessError) as e:
            if _TRACE_AVAILABLE:
                try:
                    _trace.trace_event(
                        "pkm_hook_failed", pkg=name, hook="post_install",
                        err=str(e),
                    )
                except Exception:
                    pass
            print(
                f"  WARNING: post-install hook for {name} could not "
                f"execute: {e}; install proceeds (hook is non-fatal).",
                file=sys.stderr,
            )
            return None

    # ------------------------------------------------------------------
    # Helpers — manifest reading + predecessor validation + hash building
    # ------------------------------------------------------------------

    def _read_staged_manifest(self, staging, name):
        """Read SUPERSEDES + file list + per-file hashes from the staged manifest.

        Returns (supersedes_list_or_None, file_list, hashes_dict).
        Tolerates absent manifest, missing SUPERSEDES line, and absent
        sha256 columns (legacy format) — the install path falls back
        gracefully in each case.
        """
        manifest_dir = staging / "var" / "lib" / "igos" / "packages"
        if not manifest_dir.exists():
            return None, [], {}
        candidates = sorted(manifest_dir.glob(f"{name}-*"))
        if not candidates:
            return None, [], {}
        try:
            content = candidates[0].read_text()
        except (OSError, UnicodeDecodeError):
            return None, [], {}

        supersedes = None
        files = []
        hashes = {}
        in_files = False
        for line in content.splitlines():
            if line.startswith("SUPERSEDES:"):
                value = line.split(":", 1)[1].strip()
                parsed = [s.strip() for s in value.split(",") if s.strip()]
                supersedes = parsed if parsed else None
            elif line.strip() == "FILE LIST:":
                in_files = True
            elif in_files and line.strip():
                # _parse_manifest_line handles paths with whitespace correctly
                # (anchors hash suffix at end-of-line via regex).
                path, h = _parse_manifest_line(line)
                files.append(path)
                if h is not None:
                    hashes[path.rstrip("/")] = h
        return supersedes, files, hashes

    def _validate_predecessors(self, name, supersedes_decl, queue):
        """Validate each predecessor named in supersedes_decl.

        Returns:
            list of installed-record dicts for predecessors to supersede, OR
            None if the install-order invariant was violated (predecessor
            named appears LATER than this package in the install queue —
            manifest inversion would result, regardless of whether the
            predecessor is currently installed from a prior batch).

        Missing-predecessor and already-superseded predecessor cases
        surface warnings on stderr and are skipped (RFC §11).
        """
        predecessors = []
        queue_list = list(queue) if queue is not None else None

        for pred_name in supersedes_decl:
            if (
                queue_list is not None
                and name in queue_list
                and pred_name in queue_list
            ):
                my_pos = queue_list.index(name)
                pred_pos = queue_list.index(pred_name)
                if pred_pos > my_pos:
                    return None

            pred = self.db.get_installed(pred_name)
            if pred is None:
                if queue_list is not None and pred_name in queue_list:
                    print(
                        f"  WARNING: {pred_name} is earlier in install queue "
                        f"than {name} but is not yet registered. Proceeding "
                        f"with missing-supersedee semantics for this entry.",
                        file=sys.stderr,
                    )
                else:
                    print(
                        f"  WARNING: {name} declares supersedes:[{pred_name}] but "
                        f"{pred_name} is not installed. Proceeding as a standard "
                        f"install (no ownership transfer).",
                        file=sys.stderr,
                    )
                continue
            if pred.get("superseded_by"):
                print(
                    f"  WARNING: {name} declares supersedes:[{pred_name}] but "
                    f"{pred_name} was already superseded by "
                    f"{pred['superseded_by']}. Skipping ownership transfer "
                    f"for this predecessor.",
                    file=sys.stderr,
                )
                continue
            predecessors.append(pred)
        return predecessors

    def _build_hash_map(self, staging, file_list, manifest_hashes):
        """Return a dict {path: sha256_hex} for every regular file in file_list.

        Primary source: the per-file hashes carried in the staged manifest
        (Phase 2 tracker write-through).
        Fallback source: hash the staged tree directly (RFC v2 §2g — applies
        to legacy archives produced before Phase 2). Either way, every
        regular file ends up with a hash recorded in pkm SQLite, closing
        the NULL-checksum hole.
        """
        hashes = {}
        for entry in file_list:
            if entry.endswith("/"):
                continue  # directories don't carry hashes
            normalized = entry.rstrip("/")
            existing = manifest_hashes.get(normalized)
            if existing:
                hashes[normalized] = existing
                continue
            staged_file = staging / normalized
            if not staged_file.is_file() or staged_file.is_symlink():
                continue
            try:
                hashes[normalized] = _sha256(str(staged_file))
            except (OSError, PermissionError):
                # Best-effort — failed-to-read leaves checksum NULL for this
                # path, surfaced later by `pkm verify --strict`.
                pass
        return hashes

    def refusal_before_replacing(self, name, archive_path, replacing):
        """install()'s cross-package refusal, for a caller that removes the
        installed release BEFORE it installs the new one.

        `pkm upgrade` and `pkm reinstall` remove ``replacing`` first and then
        call install(), so install()'s own check would refuse only after the
        remove had changed the system. This reads the archive's member list
        (its headers; nothing is extracted or written), maps it onto the
        target as the deploy does, and returns install()'s refusal message,
        or None when the archive changes the kind of no other package's file.
        ``replacing`` and the active predecessors the archive declares it
        supersedes are not compared, as in install(). install() still runs
        its own check afterwards and stays the authority. An archive the
        extract refuses outright for a member beneath a link it ships is
        refused here too, before the remove. Ask about unowned files here,
        while the installed package still has all its files and its row.
        """
        self._approved_replacement.clear()
        # The index can give the correct checksum for an archive of a
        # different package. Check the same path and package name install()
        # will use, while a refusal still leaves the old build intact.
        _, refusal = archive_preflight(replacing, archive_path, root=self.root)
        if refusal:
            return refusal
        link_targets = {}
        try:
            kinds, supersedes = _archive_kinds(
                archive_path, self.root, name, link_targets=link_targets)
        except _ArchiveRefused as refused:
            return f"Refusing to install {name}: {refused}. Nothing was changed."
        exempt = {replacing}
        for pred in supersedes:
            row = self.db.get_installed(pred)
            if row and not row.get("superseded_by"):
                exempt.add(pred)
        kind_changes, _ = self._paths_other_packages_own(name, kinds, exempt)
        if kind_changes:
            return _kind_change_refusal(name, kind_changes)
        # The room, while the installed release still stands: an install that
        # cannot be unpacked must not cost the person the build they have.
        owned = self.db.get_files(replacing)
        refusal = staging_space_refusal(
            name, archive_path, root=self.root,
            freed=self._installed_bytes(replacing, owned))
        if refusal:
            return refusal
        # Skip the paths we just read without another disk and database
        # lookup per file. Other packages' claims still count as usual.
        known = {f["path"].strip("/") for f in owned}
        unowned = files_no_record_owns(
            self.db, self.root, (path for path in kinds if path not in known),
            link_targets=link_targets, replacing=replacing)
        if any(path.startswith("etc/") for path in unowned):
            # Only a collision under /etc needs the incoming bytes to
            # distinguish a replacement from a protected configuration.
            try:
                with tempfile.TemporaryDirectory(
                        prefix="pkm-preflight-", dir=staging_place(self.root)) as staging:
                    ok, error = _safe_extract_tar(
                        archive_path, staging, usrmerge_root=self.root)
                    if not ok:
                        return error
                    plan = prepare_config_protection(staging, unowned, self.root, self.db)
            except (StagingRefused, OSError) as error:
                return f"Cannot check configuration files for {name}: {error}"
            protected = set(plan["protect"])
            unowned = [path for path in unowned if path not in protected]
        if not unowned:
            return None
        if not _REPLACEMENT_ASSUME_YES:
            if _UNOWNED_FILES_QUESTION is None:
                return (f"Confirm at a terminal before replacing files no "
                        f"package owns (first: /{unowned[0]}).")
            if not _UNOWNED_FILES_QUESTION(name, unowned):
                return kept_files_answer(name, unowned, "replaced")
        print(unowned_files_line(name, unowned), file=sys.stderr, flush=True)
        self._approved_replacement[name, Path(archive_path)] = frozenset(unowned)
        return None

    def _installed_bytes(self, name, files=None):
        """What removing NAME frees under the root: the blocks the filesystem
        gave the files recorded for it, each file's inode once (a file with
        hard links is one file), and only a file whose links are all NAME's
        own recorded paths (one a link outside the package keeps stays)."""
        if files is None:
            files = self.db.get_files(name)
        return bytes_a_removal_frees(
            os.path.join(str(self.root), row["path"].lstrip("/"))
            for row in files)

    def _paths_other_packages_own(self, name, kinds, exempt=()):
        """Compare an archive's paths with what OTHER installed packages own,
        before anything is written. ``kinds`` is {path: "file" | "link"} for
        the archive's non-directory entries as they will land on the target
        (_staged_kinds of the staged tree, or _archive_kinds of the archive's
        headers).

        Returns ``(kind_changes, co_owned)``. ``kind_changes`` lists, as
        ``(path, owner, member_kind, existing_kind)``, every path where the
        archive carries a different KIND of file from the one standing on the
        target and owned by another active package: a regular file where that
        package keeps a link, or a link where it keeps a regular file. One of
        the two would lose its file. ``co_owned`` maps each other owner to the
        paths shared with it as the same kind of file, which is co-ownership
        as designed: the second-pass and bootstrap builds of a package ship
        the same paths as the package itself, and the post-install reconcile
        re-records every owning row.

        Not compared: the package's own rows (an upgrade or reinstall), the
        predecessors in ``exempt`` (a declared supersede moves their
        ownership in this same transaction), superseded packages, directory
        rows, and configuration files under etc/, which have their own
        protection. A path whose existing object is a directory is left to the
        deploy's directory handling.
        """
        candidates = [p for p in sorted(kinds) if not p.startswith("etc/")]
        owners = {}
        for i in range(0, len(candidates), 500):
            chunk = candidates[i:i + 500]
            marks = ",".join("?" * len(chunk))
            for path, owner in self.db.conn.execute(
                    f"SELECT f.path, i.name FROM files f "
                    f"JOIN installed i ON f.package_id = i.id "
                    f"WHERE i.superseded_by IS NULL AND f.is_dir = 0 "
                    f"AND i.name != ? AND f.path IN ({marks})",
                    [name, *chunk]):
                if owner not in exempt:
                    owners.setdefault(path, set()).add(owner)
        kind_changes = []
        co_owned = {}
        for path in sorted(owners):
            try:
                existing = os.lstat(self.root / path)
            except FileNotFoundError:
                existing_kind = None
            else:
                if stat.S_ISDIR(existing.st_mode):
                    continue
                existing_kind = "link" if stat.S_ISLNK(existing.st_mode) else "file"
            member_kind = kinds[path]
            for owner in sorted(owners[path]):
                if existing_kind is not None and existing_kind != member_kind:
                    kind_changes.append((path, owner, member_kind, existing_kind))
                else:
                    co_owned.setdefault(owner, []).append(path)
        return kind_changes, co_owned

    def _paths_owned_by(self, predecessor_name, file_list):
        """Return the subset of file_list paths currently owned by predecessor.

        Used during atomic supersede to scope the file-ownership transfer to
        only the paths the successor actually overwrote (per RFC §3b — the
        successor's manifest must not annex predecessor paths the successor
        didn't touch).
        """
        pred = self.db.get_installed(predecessor_name)
        if not pred:
            return []
        rows = self.db.conn.execute(
            "SELECT path FROM files WHERE package_id = ?",
            (pred["id"],),
        ).fetchall()
        owned = {r[0] for r in rows}
        overlap = []
        for entry in file_list:
            if entry.endswith("/"):
                continue
            normalized = entry.rstrip("/")
            if normalized in owned:
                overlap.append(normalized)
        return overlap

    # ------------------------------------------------------------------
    # Helpers — archive discovery + version parsing
    # ------------------------------------------------------------------

    def _find_archive(self, name):
        """Return the newest ARCHIVE_DIR archive whose package name is EXACTLY `name`.

        S5-2 (security-review 2026-07-01): the prior matcher used
        `f.name.startswith(f"{name}-")` over a reverse-SORTED listing, which was
        wrong two ways — (a) it matched a DIFFERENT package by name prefix
        (`bash` -> `bash-completion-2.11`, `go` -> `go-md2man-2.0.5`), and (b) it
        returned the lexically-greatest filename, so a planted
        `bash-9.9.9.igos.tar.gz` shadowed the real `bash-5.2.37`. A candidate is
        kept ONLY when the token after `<name>-` begins a version (an ASCII
        digit) — so a name that is a prefix of a longer package name never
        matches — and the newest is chosen by pkm's own version.compare, never a
        lexical sort.

        NEWEST BY THE BUILD, NOT BY THE STRING (decided 2026-09-22). Since that
        date an archive name carries its release,
        `<name>-<version>-<release>.igos.tar.gz`, and this function used to
        compare the joined `<version>-<release>` text with a fixed release of 0.
        That weighs the hyphen against the next character of the other version,
        so — measured by a second reader — demo-10.0-2 beat demo-10.0p1-1,
        1.9.17-3 beat 1.9.17p2-1 and 140.9.0-4 beat 140.9.0esr-1: an older
        upstream version chosen over a newer one, the security release a
        p-suffix usually is among them. Each candidate is now ordered by the
        (version, release) pair its own sealed header states — the fields the
        index and the database also use — with the release as the tie-break,
        exactly as version.compare defines it. A candidate with no header is an
        archive from before headers, named without a release; its tail is its
        version. The cost is one read of each candidate's header, which for this
        project's archives means decompressing each candidate of this name once.

        A candidate whose header names another package is never chosen. A
        candidate whose header cannot be read is ordered by its filename as
        before, and named on stderr: if it is still the newest it is returned,
        and install() then refuses it loudly as an unreadable archive, rather
        than this function quietly handing back an older build in its place.
        Two candidates holding the same build prefer the one whose filename
        states that build exactly.

        The directory searched is the INSTALL ROOT's archive directory, not the
        running system's: resolving a package for a target out of the live
        machine's archives would install whatever that machine happens to hold.
        With the default root the path is unchanged.
        """
        archive_dir = rootpaths.archive_dir(self.root)
        if not archive_dir.exists():
            return None
        from .version import compare as _vcompare, VersionParseError
        from .archive_names import SUFFIX, archive_filename
        prefix = f"{name}-"
        best = None
        best_build = None
        for f in sorted(archive_dir.iterdir()):
            n = f.name
            if not (n.startswith(prefix) and n.endswith(SUFFIX)):
                continue
            tail = n[len(prefix):-len(SUFFIX)]
            # Exact-name guard: a real version starts with an ASCII digit, so
            # `bash` cannot match `bash-completion-*` (the character after
            # `bash-` is a letter). This is the S5-2 name/version-confusion close.
            if not tail or tail[0] not in "0123456789":
                continue
            build = _archive_build(name, f, tail)
            if build is None:
                continue
            if best is None:
                best, best_build = f, build
                continue
            try:
                order = _vcompare(build, best_build)
            except VersionParseError:
                # An unorderable candidate never wins by fallback; keep the
                # already-validated best. (A malformed planted name cannot
                # displace a real version.)
                order = -1
            if order == 0:
                exact = archive_filename(name, build[0], build[1])
                best_exact = archive_filename(name, best_build[0], best_build[1])
                order = 1 if (n == exact and best.name != best_exact) else -1
            if order > 0:
                best, best_build = f, build
        return best

    def _version_from_archive(self, name, archive_name):
        """Extract version from an archive filename.

        The fallback for an archive with no .PKGINFO. Since 2026-09-22 a
        built archive is named <name>-<version>-<release>.igos.tar.gz, so what
        this returns may carry the release tail; the caller prefers the
        .PKGINFO's own version whenever the archive states one, which every
        archive from the project's build tool does.
        """
        stem = archive_name.replace(".igos.tar.gz", "")
        if stem.startswith(f"{name}-"):
            return stem[len(f"{name}-"):]
        return "unknown"

    def _find_helper(self, name):
        """Check if an install helper script exists for this package.

        Proprietary software (Chrome, VS Code, Claude Code) can't be
        pre-built into archives. Instead, helper scripts handle the
        download and installation. pkm runs them transparently so the
        user doesn't need to remember separate commands.
        """
        helper = Path(f"/usr/bin/igos-install-{name}")
        if helper.exists() and os.access(str(helper), os.X_OK):
            return helper
        return None

    def _find_eula_helper(self, helper_name):
        """Locate an EULA install-helper by name under EULA_HELPER_DIR.

        Hybrid-model wiring (2026-05-28). Packages declaring
        `eula_helper: <name>` in their package.yml carry the helper
        name through .PKGINFO; pkm.installer.install resolves the
        name to an executable path under
        /usr/lib/intergen/eula-helpers/<name> (the package's build.sh
        is responsible for installing the helper there + making it
        executable).

        Returns the Path if the helper exists + is executable; None
        otherwise. None means the EULA gate cannot fire — the caller
        treats that as a hard install-failure since the package's own
        metadata says EULA acceptance is required.
        """
        helper = EULA_HELPER_DIR / helper_name
        if helper.is_file() and os.access(str(helper), os.X_OK):
            return helper
        return None

    def _extract_eula_helper_from_archive(self, archive_path, helper_name):
        """First-install fallback (PI-Z6): pull the EULA helper out of the
        archive being gated.

        The helper ships inside the very package it gates (nvidia's build.sh
        installs it under /usr/lib/intergen/eula-helpers/), so on a machine
        that never had the package there is no filesystem copy for
        _find_eula_helper to resolve — the gate was unrunnable-by-construction
        on every first install (caught on the first NVIDIA-hardware Forge
        install, Zephyrus 2026-07-06). The archive is the same
        signature-verified artifact the install is about to deploy, so running
        its bundled helper crosses no trust boundary the install itself does
        not already cross.

        Extracts the whole eula-helpers/ subtree (the helper reads sidecar
        files like banner.txt relative to its own path) into a private
        tempdir via the same PEP 706 'data' filter as every other pkm
        extraction. Returns (tempdir, helper_path); the CALLER removes
        tempdir. Returns (None, None) if the archive carries no such helper.
        """
        subtree = "usr/lib/intergen/eula-helpers/"
        try:
            tmpdir = tempfile.mkdtemp(prefix=f"pkm-eula-{helper_name}-",
                                      dir=staging_place(self.root))
        except (StagingRefused, OSError) as error:
            print(
                f"  WARNING: could not unpack EULA helper '{helper_name}' "
                f"from {archive_path.name}: {error}",
                file=sys.stderr,
            )
            return None, None
        try:
            with tarfile.open(str(archive_path)) as tf:
                members = [
                    m for m in tf.getmembers()
                    if m.name.lstrip("./").startswith(subtree)
                ]
                if not members:
                    shutil.rmtree(tmpdir, ignore_errors=True)
                    return None, None
                tf.extractall(path=tmpdir, members=members, filter="data")
        except (OSError, tarfile.TarError) as e:
            shutil.rmtree(tmpdir, ignore_errors=True)
            print(
                f"  WARNING: could not extract EULA helper "
                f"'{helper_name}' from {archive_path.name}: {e}",
                file=sys.stderr,
            )
            return None, None
        helper = Path(tmpdir) / subtree / helper_name
        if not helper.is_file():
            shutil.rmtree(tmpdir, ignore_errors=True)
            return None, None
        helper.chmod(0o755)
        return tmpdir, helper

    def _run_eula_helper(self, package_name, helper_name, archive_path=None):
        """Run the EULA install-helper for package_name.

        Hybrid-model gate (decided 2026-05-28). Fires from
        PackageInstaller.install BEFORE any staging extract or
        filesystem deploy, so a declined EULA aborts the install with
        no on-disk side effects.

        Subprocess env is stripped to HELPER_ENV_ALLOWLIST (same H-024
        defense the regular install-helper path applies). The helper
        inherits stdin / stdout / stderr unchanged so the prompt_toolkit
        pager renders correctly + the user sees the banner + license
        text + ACCEPT/DECLINE buttons.

        Helper exit-code contract (matches the documented contract in
        packages/extra/nvidia/eula-helper/nvidia-eula.py):

          0 - marker present OR newly accepted; proceed with install.
          1 - user declined the EULA in the pager.
          2 - could not read the EULA text bundled with the package
              (missing/empty sidecar - corrupted install media; PI-Z15
              superseded the old live-fetch design).
          3 - could not write the marker / transcript (filesystem error).
          4 - interactive TTY required (helper invoked from cron /
              scripted install / non-interactive shell).

        Any non-zero code surfaces a clear plain-English message to
        the caller (cmd_install) which prints it to stderr + exits 1.

        Returns (True, "") on success; (False, error_message) on any
        failure path.
        """
        helper_tmpdir = None
        helper_path = self._find_eula_helper(helper_name)
        if helper_path is None and archive_path is not None:
            # First-install fallback (PI-Z6): the helper ships inside the
            # package being gated, so on a fresh system it cannot already be
            # on disk — run the copy bundled in the signature-verified
            # archive itself.
            helper_tmpdir, helper_path = \
                self._extract_eula_helper_from_archive(archive_path, helper_name)
        if helper_path is None:
            return False, (
                f"EULA gate for '{package_name}' refused: the package "
                f"declares eula_helper={helper_name!r} but no executable "
                f"helper exists at {EULA_HELPER_DIR / helper_name} and the "
                f"package archive carries none under "
                f"usr/lib/intergen/eula-helpers/. This points at a broken "
                f"or tampered package. Re-fetch the package, or remove the "
                f"eula_helper declaration if it was set in error."
            )

        try:
            env = helper_environment()
        except HelperEnvironmentError as e:
            if helper_tmpdir is not None:
                shutil.rmtree(helper_tmpdir, ignore_errors=True)
            return False, (
                f"EULA gate for '{package_name}' refused before the helper "
                f"ran: {e}"
            )
        env["PKM_PACKAGE_NAME"] = package_name
        env["PKM_EULA_HELPER_NAME"] = helper_name

        try:
            result = subprocess.run([str(helper_path)], env=env)  # trace-coverage: allow — EULA helper is interactive (banner + prompt UI); tracing would capture stdout/stderr + break the user-facing accept/decline flow
        except (OSError, subprocess.SubprocessError) as e:
            return False, (
                f"EULA helper '{helper_name}' could not be executed: {e}. "
                f"Cannot proceed with install of '{package_name}' without "
                f"running the EULA gate."
            )
        finally:
            if helper_tmpdir is not None:
                shutil.rmtree(helper_tmpdir, ignore_errors=True)

        if result.returncode == 0:
            return True, ""

        # Map documented exit codes to operator-facing messages. The
        # helper itself prints diagnostics to stdout/stderr (banner,
        # decline-message, fetch-failure details, etc.); these
        # messages are pkm's summary of why the install is aborting.
        rc = result.returncode
        if rc == 1:
            msg = (
                f"EULA for '{package_name}' was declined. The package "
                f"install is aborted; no files were deployed."
            )
        elif rc == 2:
            msg = (
                f"EULA helper '{helper_name}' could not obtain the EULA "
                f"text to present. The text ships bundled with the package "
                f"itself, so this usually means an incomplete or corrupted "
                f"archive; see the helper's stderr above for the exact "
                f"error. The package install is aborted."
            )
        elif rc == 3:
            msg = (
                f"EULA helper '{helper_name}' could not write the "
                f"acceptance marker (filesystem error). The package "
                f"install is aborted; re-run as root after the underlying "
                f"issue is resolved."
            )
        elif rc == 4:
            msg = (
                f"EULA helper '{helper_name}' requires an interactive "
                f"TTY to drive the ACCEPT/DECLINE buttons. The package "
                f"install is aborted; re-run from an interactive shell."
            )
        else:
            msg = (
                f"EULA helper '{helper_name}' exited with unexpected code "
                f"{rc}. The package install is aborted; see the helper's "
                f"output above for diagnostics."
            )
        return False, msg

    def query_helper_version(self, name, installed_version):
        """Ask a capable helper for a version from authenticated vendor data."""
        helper = self._find_helper(name)
        if name not in APT_DOWNLOAD_HELPERS or not helper or not helper_supports_version_queries(helper):
            return None, (
                f"'{name}' needs an updated installer package and intergenos-helper-lib "
                "before its vendor version can be checked."
            )
        if not isinstance(installed_version, str) or not installed_version:
            return None, f"'{name}' has no recorded payload version to compare."
        try:
            env = helper_environment()
            env["PKM_HELPER_INVOCATION"] = "1"
            result = subprocess.run(  # trace-coverage: allow — a read-only question; its errors reach the person and its answer is checked below
                [str(helper), "--check-upgrade", installed_version], env=env,
                capture_output=True, text=True, timeout=180,
            )
            if result.stderr:
                print(result.stderr, end="", file=sys.stderr)
            if result.returncode:
                return None, f"'{name}' vendor metadata could not be verified (exit {result.returncode})."
            value = json.loads(result.stdout)
            if (not isinstance(value, dict) or set(value) != {"version", "comparison"}
                    or type(value["comparison"]) is not int or value["comparison"] not in (-1, 0, 1)
                    or not isinstance(value["version"], str)
                    or not re.fullmatch(r"[0-9][A-Za-z0-9.:+~\-]*", value["version"])):
                return None, f"'{name}' installer returned an invalid vendor-version result."
            return value, ""
        except (HelperEnvironmentError, OSError, subprocess.TimeoutExpired, ValueError) as error:
            return None, f"'{name}' vendor version could not be checked: {error}"

    def _run_helper(self, name, helper_path, target_version=None):
        """Run an install helper script with transparent output.

        The user sees exactly what the helper is doing — no hidden steps.
        Subprocess env is stripped to HELPER_ENV_ALLOWLIST (H-024) so
        inherited variables like LD_PRELOAD / LD_LIBRARY_PATH / *_PROXY
        / PYTHONPATH cannot redirect the helper's execution or downloads.

        H-007: on helper success, read the manifest that the helper-lib
        igos_helper_commit wrote at /var/lib/igos/helpers/<name>.manifest
        and thread its files[] + symlinks[] + depends[] through
        PackageDB.add_files / add_depends so pkm files/verify/remove
        work for helper-installed packages. Phase A grace period: a
        missing manifest WARNs but does not fail the install (legacy
        helpers that have not yet migrated to the helper-lib API still
        function, just without footprint tracking). Phase B (next
        commit cluster) flips missing-manifest to a hard failure once
        all bundled helpers have migrated.
        """
        if self.db.get_installed(name) is None:
            return False, (
                f"Install helper '{name}' was not run: its package is not "
                f"registered. Install the package first: sudo pkm install {name}"
            ), False

        if target_version is not None:
            if (name not in APT_DOWNLOAD_HELPERS or not helper_supports_version_queries(helper_path)
                    or not isinstance(target_version, str)
                    or not re.fullmatch(r"[0-9][A-Za-z0-9.:+~\-]*", target_version)):
                return False, "Installer cannot select the requested payload version; update its package and intergenos-helper-lib.", False

        # The environment is checked BEFORE the banner: a refused value is
        # reported as the install's failure and the helper never starts.
        try:
            helper_env = helper_environment()
        except HelperEnvironmentError as e:
            return False, f"Install helper '{name}' not run: {e}", False

        print(f"  No local archive for '{name}' — using install helper")
        print(f"  Running: {helper_path}")
        print(f"  {'-' * 50}")
        # Flush our buffered banner BEFORE the helper runs. The helper inherits
        # stdio and writes straight to the terminal fd; without this flush our
        # print() buffer drains only at process exit, so the banner lands AFTER
        # the helper's own output — making the order read backwards.
        sys.stdout.flush()

        # Tell the helper it is running UNDER pkm. A helper run any other way
        # deposits files that pkm never ingests, so helper-lib prints an
        # advisory saying so — and stays quiet here, where the advisory would
        # be false. The variable is not in HELPER_ENV_ALLOWLIST, so a value
        # inherited from the caller's environment cannot reach a helper
        # through this path and silence the advisory for a direct run.
        helper_env["PKM_HELPER_INVOCATION"] = "1"

        # Interactive-helper fix (2026-06-14): run the helper with INHERITED
        # stdio — NOT _trace.traced_run, which captures stdout/stderr into
        # pipes. Install helpers are interactive (the vscode helper prints the
        # license + prompts "Type 'I ACCEPT'" and blocks on `read`); capturing
        # their output made that prompt INVISIBLE while the helper blocked on
        # stdin forever. That is the operator's ~1h vscode "hang": pkm had
        # swallowed the prompt the user was supposed to answer. The EULA-helper
        # path (_run_eula_helper above) already inherits stdio for exactly this
        # reason. We still record the invocation + outcome as trace events; only
        # the live stdio stays attached to the user's terminal.
        if _TRACE_AVAILABLE:
            try:
                _trace.trace_event(
                    "pkm_helper_invoke", pkg=name, helper_path=str(helper_path),
                )
            except Exception:
                pass
        command = [str(helper_path)]
        if target_version is not None:
            command += ["--install-version", target_version]
        result = subprocess.run(command, env=helper_env)  # trace-coverage: allow — interactive helper (license prompt + stdin read); capturing would deadlock the accept/decline flow
        if _TRACE_AVAILABLE:
            try:
                _trace.trace_event(
                    "pkm_helper_done", pkg=name, rc=result.returncode,
                )
            except Exception:
                pass

        print(f"  {'-' * 50}")

        if result.returncode == HELPER_DECLINE_RC:
            # Item 4: the user declined the vendor EULA. Not a failure — a
            # choice. Return declined=True so the caller cancels cleanly
            # (exit 0), and nothing is recorded as installed.
            return False, "the vendor license was not accepted", True

        if result.returncode != 0:
            # Decision D (2026-05-19): if the helper crashed between
            # igos_helper_init + igos_helper_commit, the EXIT trap
            # wrote a `<name>.manifest.partial` sidecar. Surface the
            # orphan-file list so the user knows what was deposited
            # but never tracked.
            summary = _read_partial_manifest_summary(name)
            if summary is not None:
                return False, (
                    f"Install helper '{name}' aborted with exit "
                    f"{result.returncode} after depositing "
                    f"{summary['count']} file(s) on disk that pkm has "
                    f"NOT tracked. Partial manifest sidecar at "
                    f"{summary['path']}.\n"
                    f"  Recorded paths (first 10): {summary['sample']}\n"
                    f"  Remove the orphans manually or fix the helper "
                    f"+ re-run (a successful re-run supersedes the "
                    f"partial state)."
                ), False
            return False, f"Install helper failed (exit {result.returncode})", False

        # H-007 Phase B: read + validate the manifest the helper-lib
        # wrote. Phase A's WARN-continue grace period is now closed —
        # all bundled extra-tier helpers (chrome, vscode, edge, brave,
        # discord, spotify, claude-code) source
        # /usr/share/igos/helpers/helper-lib.sh and call the API. A
        # missing or invalid manifest indicates either a third-party
        # helper that has not migrated, a helper script that aborted
        # before igos_helper_commit, or a tampered manifest — all of
        # which warrant fail-closed handling so the user does not end
        # up with on-disk files pkm cannot track or remove.
        # Decision D defensive cleanup: if a stale partial sidecar
        # exists alongside a successful run, the helper-lib commit
        # path already tried to unlink it -- but a permission edge
        # case could leave it behind. Clean up best-effort so pkm
        # verify doesn't keep surfacing a phantom partial-state warning.
        stale_partial = HELPER_MANIFEST_DIR / f"{name}.manifest.partial"
        if stale_partial.is_file():
            try:
                stale_partial.unlink()
            except OSError:
                pass

        manifest, err = _read_helper_manifest(name)
        if manifest is None:
            return False, (
                f"Install helper '{name}' did not write a trackable "
                f"manifest ({err}). Refusing to register the package "
                f"without file tracking — pkm files/verify/remove "
                f"would be broken for this install. If you authored a "
                f"third-party helper, source "
                f"/usr/share/igos/helpers/helper-lib.sh and call "
                f"igos_helper_init + record_file + commit (see "
                f"docs/architecture/helper-manifest-spec-v1.md). The "
                f"helper-deposited files remain on disk; remove them "
                f"manually if you want a clean slate before re-running."
            ), False

        return self._register_helper_footprint(name, manifest, helper_path)

    def reattach_helper_payload(self, name):
        """Re-record a download helper's application on a freshly installed row.

        The upgrade of a download-helper package removes the package record
        and the archive's own files but leaves the application the helper
        fetched on disk, together with the helper's footprint manifest (see
        PackageRemover.remove, keep_helper_payload). Once the new archive is
        installed this reads that manifest and records the application on
        the new row exactly as a fresh helper run would: file rows labelled
        as the helper's, the recorded dependencies, install_method 'helper',
        the payload version, and the text manifest. Nothing is downloaded and
        nothing on disk changes.

        Returns (ok, message).
        """
        manifest, err = _read_helper_manifest(
            name, root=None if str(self.root) == "/" else str(self.root))
        if manifest is None:
            return False, (
                f"the footprint manifest for {name} could not be read "
                f"({err}). The application's files are still on disk but "
                f"are no longer recorded — run `sudo pkm install {name}` "
                f"to record them again."
            )
        helper_path = self.root / "usr" / "bin" / f"igos-install-{name}"
        ok, msg, _declined = self._register_helper_footprint(
            name, manifest, helper_path, verb="Re-recorded", reattach=True)
        if ok:
            self._restamp_helper_manifest_release(name)
        return ok, msg

    def _restamp_helper_manifest_release(self, name):
        """Bring the footprint manifest's release stamp up to what is recorded.

        The stamp is what the NEXT reattach reads. Leaving it at the release
        that downloaded the payload is what made the recorded release fall back
        on every upgrade, so once the row carries the archive's release the
        manifest is brought forward to the same number. Nothing else in the
        manifest is touched: the build date still records when the payload was
        fetched, and the two are meant to disagree after an upgrade.

        A manifest that cannot be rewritten is not fatal — the row is already
        correct, and the next reattach reads the row, not the stamp — so this
        reports rather than fails.
        """
        row = self.db.get_installed(name)
        if row is None:
            return
        try:
            release = int(row["release"] or 1)
        except (TypeError, ValueError, KeyError):
            return
        path = _helper_manifest_path(
            name, root=None if str(self.root) == "/" else str(self.root))
        try:
            with open(str(path), "r", encoding="utf-8") as f:
                stored = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            print(f"  note: the footprint manifest for {name} could not be "
                  f"read to bring its release stamp forward to {release} "
                  f"({e}). The package record itself is correct.")
            return
        if not isinstance(stored, dict):
            return
        if stored.get("release_installed") == release:
            return
        stored["release_installed"] = release
        tmp = path.with_suffix(path.suffix + ".new")
        try:
            with open(str(tmp), "w", encoding="utf-8") as f:
                json.dump(stored, f, indent=2)
                f.write("\n")
            os.replace(str(tmp), str(path))
        except OSError as e:
            try:
                os.unlink(str(tmp))
            except OSError:
                pass
            print(f"  note: the footprint manifest for {name} could not be "
                  f"brought forward to release {release} ({e}). The package "
                  f"record itself is correct.")

    def _register_helper_footprint(self, name, manifest, helper_path,
                                   verb="Installed", reattach=False):
        """Record a validated helper footprint manifest on the package row.

        Shared by the helper run (a fresh download) and by the upgrade path
        (the application kept across a package upgrade). Returns the
        (ok, message, declined) triple _run_helper returns.
        """
        # Manifest present + validated: wire files + depends through the
        # DB inside a single BEGIN/COMMIT so the install record stays
        # atomic with the file/depend rows.
        # PKM-A26: the installer used to fabricate an opaque "latest" sentinel
        # here (`or "latest"`), which defeats is_upgradable (the proprietary
        # app could NEVER be detected as upgradable) and lies about what is
        # installed. Require the helper to report a version
        # (igos_helper_set_version always writes at least "unknown"); fail
        # closed only if it reported genuinely nothing.
        version = (manifest.get("version_installed") or "").strip()
        if not version:
            return False, (
                f"Install helper '{name}' did not report an installed version. "
                f"Refusing to register a package with no version — pkm could "
                f"not track its upgrades. The helper must call "
                f"igos_helper_set_version with the upstream version."
            ), False
        existing = self.db.get_installed(name)
        if existing is None:
            return False, (
                f"Cannot record helper '{name}': its package is not registered. "
                f"Install the package first: sudo pkm install {name}"
            ), False
        package_version = existing["version"]
        # PKM-A26: thread release on the helper path too (parity with the
        # archive path's A02 fix).
        #
        # Two callers reach this with very different claims on the release.
        #
        # A FRESH HELPER RUN has just downloaded and just written the manifest,
        # so `release_installed` is this second's answer and is recorded as
        # written. When the manifest carries no stamp it says nothing at all,
        # and the release the archive install recorded must survive (measured
        # 2026-09-03: cuda-toolkit r5 was rewritten to r1 here, and `pkm list
        # upgradable` then offered a phantom 13.3.1-1 -> 13.3.1-5).
        #
        # A REATTACH after an upgrade has run no helper and downloaded nothing.
        # The manifest is the one the LAST download wrote, so its stamp is stale
        # by construction, while the row was written moments ago from the new
        # archive's .PKGINFO. The archive being installed is the authority on
        # its own release, so the reattach takes the row's value and ignores the
        # stamp. Measured 2026-09-17 on an installed machine: cuda-toolkit was upgraded
        # from the release-7 archive and the machine recorded release 6 — the
        # stamp 4891ebfe taught the helper to write — after which pkm re-planned
        # 13.3.1-6 -> 13.3.1-7 from that same archive every time it was offered.
        #
        # Either way the recorded release never moves backwards on a merge.
        stamped = None
        if "release_installed" in manifest:
            try:
                stamped = int(manifest["release_installed"])
            except (TypeError, ValueError):
                stamped = None
        prior_release = None
        prior = existing
        if prior is not None:
            try:
                prior_release = int(prior["release"] or 1)
            except (TypeError, ValueError, KeyError):
                prior_release = None
        if reattach:
            release = prior_release if prior_release is not None else (
                stamped if stamped is not None else 1)
        else:
            release = stamped if stamped is not None else (
                prior_release if prior_release is not None else 1)
            if prior_release is not None:
                release = max(release, prior_release)
        manifest_files = manifest.get("files", [])
        manifest_symlinks = manifest.get("symlinks", [])
        manifest_depends = manifest.get("depends", [])
        action_log = manifest.get("post_install_actions_log", [])

        # Combine files[] + symlink-path-only into a single tracking list.
        # POSIX unlink semantics mean os.remove() on a symlink unlinks the
        # symlink itself, not the target — so pkm/remover.py's iteration
        # of db.get_files(name) cleanly handles both. Targets of symlinks
        # are NOT auto-deleted on remove (the helper's record_file calls
        # cover any target files that should also be tracked).
        all_paths = list(manifest_files) + [
            s.get("path", "") for s in manifest_symlinks
        ]
        # PackageDB stores POSIX-relative paths (no leading slash). The
        # add_files signature expects "usr/bin/foo" not "/usr/bin/foo";
        # PackageRemover reconstructs absolute paths via self.root / path
        # (rebased on install-root per H-011 closure at aff8b729).
        rel_paths = [p.lstrip("/") for p in all_paths]

        # Content hashes for the helper-deposited payload, read from the live
        # tree because a helper install has no archive and no staging tree to
        # hash from. Without them add_files recorded a NULL checksum for every
        # path (it only auto-hashes when it can reach the file, and did so
        # without a reference either way), so `pkm verify` on a
        # helper-installed package could confirm existence and nothing more —
        # a post-install change to a proprietary app's binaries was
        # undetectable. Symlinks and unreadable paths are skipped; verify
        # already treats an absent hash as unverifiable and says so.
        helper_hashes = {}
        for rel in rel_paths:
            abs_path = str(self.root / rel)
            try:
                if os.path.isfile(abs_path) and not os.path.islink(abs_path):
                    helper_hashes[rel] = _sha256(abs_path)
            except (OSError, PermissionError):
                continue

        self.db.conn.execute("BEGIN")
        try:
            # The archive install established the package identity. Attach the
            # application to that row without replacing its id or version.
            pkg_id = existing["id"]
            self.db.update_helper_merge(
                pkg_id, name, package_version, release, commit=False,
                payload_version=version,
            )
            # Ingestion REPLACES the payload footprint rather than adding to
            # it. Before this, a second helper run for the same package left
            # the previous payload's rows in place beside the new ones: paths
            # the new build dropped stayed recorded with their old checksums
            # (`pkm verify` then reported a correct install as damaged, one
            # entry per dropped file), and every path present in both builds
            # gained a duplicate row because the files table has no
            # UNIQUE(package_id, path) for INSERT OR REPLACE to resolve
            # against. Archive-deposited rows for paths the payload does not
            # claim survive — the stub's helper binary and vendor keyring are
            # owned by the same package and are not part of what a payload
            # fetch replaces.
            self.db.replace_helper_footprint(
                pkg_id, rel_paths, commit=False,
            )
            if rel_paths:
                self.db.add_files(pkg_id, rel_paths, hashes=helper_hashes,
                                  commit=False, source="helper")
            if manifest_depends:
                dep_tuples = [(d, "runtime") for d in manifest_depends if isinstance(d, str)]
                if dep_tuples:
                    self.db.add_depends(pkg_id, dep_tuples, commit=False)
            self.db.log_operation(
                "install", name, new_version=package_version, method="helper",
            )
            self.db.conn.commit()
        except Exception:
            self.db.conn.rollback()
            raise

        # Text manifest for the helper payload. Every other install path
        # writes one; this path did not, so a helper-installed package was
        # absent from /var/lib/igos/packages entirely — nothing for an
        # operator to read, nothing for the manifest-consuming tooling to
        # see, and no provenance record.
        #
        # The file list is read back from the committed rows rather than
        # taken from `rel_paths`, because of the merge case above: a unified
        # `pkm install <app>` first installs the app's infra archive and then
        # merges the helper footprint into that SAME row, so the row owns
        # both sets while rel_paths holds only the helper's half. Writing
        # rel_paths would produce a manifest that understates what the
        # package owns, and the next `pkm import` would then re-register the
        # row from that understatement and drop the infra files' ownership.
        # The rows are the authoritative record; the manifest mirrors them.
        helper_entries = [
            f["path"] + "/" if f["is_dir"] else f["path"]
            for f in self.db.get_files(name)
        ]
        helper_manifest_sha256 = self._write_manifest(
            name, package_version, helper_entries,
            hashes=self.db.get_file_checksums(name),
            release=release,
            payload_version=version,
        )
        self.db.set_manifest_sha256(name, helper_manifest_sha256)

        # A package has exactly ONE current text manifest. The file is named
        # <name>-<version>, so a payload upgrade writes a new file and used to
        # leave the previous build's file beside it. Two manifests for one
        # package is not a harmless leftover: `pkm import` re-registers from
        # every file it finds in that directory, in filename order, so which
        # build the row ends up claiming depends on how the two version
        # strings happen to sort. Drop the superseded ones now that the new
        # file is written and its hash recorded.
        superseded = self._remove_superseded_manifests(name, package_version)
        if superseded:
            print(f"  Superseded manifest(s) removed: {', '.join(superseded)}")

        # post_install_actions_log entries are transparency artifacts
        # only in v1.0 (per H-007 design Q3): printed to the user +
        # logged via the operation history; never replayed on remove.
        # Teardown for helper-installed side effects (icon caches, mime
        # databases, etc.) is a future audit row's surface.
        if action_log:
            print(f"  Helper recorded {len(action_log)} post-install action(s):")
            for action in action_log:
                print(f"    - {action}")

        summary = (
            f"{verb} {name} {package_version}-{release} (payload {version}) via helper "
            f"({helper_path.name}) — {len(rel_paths)} files tracked"
        )
        if manifest_depends:
            summary += f", {len(manifest_depends)} dep(s) recorded"
        return True, summary, False

    # ------------------------------------------------------------------
    # Helpers — text manifest write-out
    # ------------------------------------------------------------------

    def _own_payload_states(self, name):
        """pkm.hookrecord.own_payload_states over this package's own rows."""
        return own_payload_states(
            self.root, [entry["path"] for entry in self.db.get_files(name)])

    def _hook_walk(self, walk, reporter, total=None,
                   label="before the script"):
        """One walk of the hook recorder (pkm.hookrecord.fs_snapshot) over
        this install's root, inside `walk` (a pkm.hookrecord.WalkBound).

        With a reporter, the walk shows its count while it runs
        (pkm.progress.CountProgress, the download's reporter counting
        entries), with a bar against `total` when one is given. Else its only
        total is the entries in use on the walked filesystems, which counts
        trees the walk leaves out (a home directory on the root's filesystem)
        and so is only an upper bound: that walk shows its count alone, as a
        bar against it stood empty until the walk ended. Without one
        (a test) it prints nothing, as every install
        step does for such a caller."""
        meter = None
        if reporter is not None:
            from . import progress as _progress
            meter = _progress.CountProgress(
                label,
                total=total if total is not None else walk.in_use,
                stream=getattr(reporter, "stream", None),
                level=getattr(reporter, "level", None),
                upper_bound=total is None,
            )
        try:
            # Started inside the guard: an interrupt that arrives as the bar
            # first draws still closes it, so nothing draws after pkm's own
            # line and that line starts on a line of its own.
            if meter is not None:
                meter.start()
            snap = fs_snapshot(self.root, bound=walk, progress=meter)
        except BaseException:
            if meter is not None:
                meter.close("stopped")
            raise
        if meter is not None:
            meter.close(meter.DONE)
        return snap

    def _walk_stopped_line(self, name, script_ran):
        """What a Ctrl-C during a hook recorder's walk leaves, in one line.

        The walks run after the install's database transaction committed, so
        the package is deployed and registered, its configuration sidecars
        and text manifest written, its own post-install hook and the system
        user and tmpfiles step run. What has not run is named: the
        post-install script (or, after it ran, the recording of what it
        wrote, which therefore belongs to no package), and the system
        updates after it (the library cache, module tables, schema and icon
        caches). pkm's interrupt path leaves that state as it is."""
        if journal.stopped_install(self.db, self.root) == name:
            record = journal.standing(self.db, self.root)
            return "\n".join(journal.statement(record, self.root))
        row = self.db.get_installed(name) or {}
        vr = (f"{row['version']}-{row.get('release', 1)}"
              if row.get("version") else "")
        what = f"{name} {vr}".strip()
        if script_ran:
            return (f"Stopped by Ctrl-C while recording what {name}'s "
                    f"post-install script wrote: {what} is installed and the "
                    f"script ran, but what it wrote belongs to no package and "
                    f"the system updates after it did not run.")
        return (f"Stopped by Ctrl-C before {name}'s post-install script ran: "
                f"{what} is installed, but its post-install script and the "
                f"system updates after it did not run.")

    def _record_hook_outputs(self, name, snap_before, own_before, walk=None,
                             reporter=None):
        """Register what a package's archive lifecycle hook just wrote (D-9).

        Args:
            name: the package the hook belongs to.
            snap_before: the pkm.hookrecord.fs_snapshot taken immediately
                before the hook ran.
            own_before: the pkm.hookrecord.own_payload_states of the
                package's own rows taken at the same moment.
            walk: the pkm.hookrecord.WalkBound snap_before was taken in; the
                walk after the hook is taken in the same one.
            reporter: the install's reporter: the walk after the hook shows
                its count and a bar against the count of the walk before it
                (walk.entries).

        Returns (generated_paths, own_modified, messages): the paths
        registered to the package as hook-generated, in pkm's storage form
        (directories with a trailing slash); the package's OWN payload paths
        whose bytes the hook rewrote in place (D-9b); and the transcript
        lines describing what happened.

        The two path lists are returned separately because the caller must
        re-emit the text manifest for EITHER. A hook that only rewrites its
        own payload creates nothing — docbook-xml, the class's first live
        member, is exactly that shape — so a caller keying the re-emit on
        created paths alone left the reclassification recorded in SQLite and
        nowhere else, and the next from-scratch import could not recover it.

        Failure is DURABLE, not a transcript line. The install transaction has
        already committed by the time a hook runs, so a recording failure
        cannot roll anything back — and a warning printed once scrolls away
        while the unowned files stay on disk forever. Marking the package
        degraded records the condition where `pkm list` and `pkm verify` both
        surface it until a successful reinstall clears it, which is the same
        mechanism a failed critical hook already uses (PKM-A25).
        """
        try:
            snap_after = self._hook_walk(
                walk, reporter,
                total=walk.entries if walk is not None else None,
                label="after the script")
        except KeyboardInterrupt:
            raise WalkInterrupted(
                self._walk_stopped_line(name, script_ran=True),
                name) from None
        created_files, created_dirs, modified = diff_snapshots(
            snap_before, snap_after,
        )
        if not (created_files or created_dirs or modified):
            return [], [], []

        owned = self.db.all_owned_paths()
        claim_files, foreign = claimable(created_files, owned)
        claim_dirs, _ = claimable(created_dirs, owned)
        # Directories first so a `pkm remove` walking the rows in order
        # removes contents before their containers.
        generated_paths = claim_dirs + claim_files

        # D-9b (hook-modified own payload): a MODIFIED path that THIS
        # package's own payload owns is the hook rewriting its own deployed
        # file — a catalog/index the recipe installs pristine and its
        # post_install regenerates in place (docbook-xml's catalog.xml, the
        # class's first live member). The row's recorded checksum is the
        # pre-hook archive hash and can never match again, so verify would
        # report designed behavior as damage forever. Reclassify exactly the
        # own-payload subset to the generated content class (existence-
        # checked, named bucket — the same D-9 treatment hook-CREATED files
        # get). Paths owned by OTHER packages keep hookrecord's original
        # rule verbatim: reported, never absorbed.
        #
        # "Modified" is the snapshot's (size, ctime) diff, and ctime moves on
        # a chmod, a chown, a touch, an extended attribute (a file capability)
        # or a new hard link exactly as on a rewrite. Read as a rewrite, a
        # post_install that only ran `chmod 0700` on its own binary turned the
        # byte check off for that binary for good, and verify said ok over
        # whatever it held from then on. So the BYTES decide: only an own
        # path whose bytes (a link's target, its kind) differ from
        # own_before is reclassified; one whose bytes are the deploy's keeps
        # its content check and its recorded hash, and the transcript names
        # it and what changed. One that could not be read on a side is
        # neither, and is named too.
        own_paths = {f["path"] for f in self.db.get_files(name)}
        own_touched = sorted(
            p for p in modified if p.rstrip("/") in own_paths)
        other_modified = sorted(
            p for p in modified if p.rstrip("/") not in own_paths)
        own_modified, own_kept, own_undetermined = split_own_changes(
            own_before, own_payload_states(self.root, own_touched),
            own_touched)

        messages = format_record_summary(
            generated_paths, foreign, other_modified, own_modified,
            own_kept=own_kept, own_undetermined=own_undetermined)
        if not generated_paths and not own_modified:
            return [], [], messages

        pkg = self.db.get_installed(name)
        if pkg is None:
            # The row this transaction committed is gone. Nothing can be
            # attributed, and pretending otherwise would be the silent
            # failure this whole seam exists to remove.
            return [], [], messages + [
                f"  hook[record] CRITICAL: {name} is not registered — "
                f"{len(generated_paths)} hook-generated path(s) could not be "
                f"recorded and are UNOWNED on disk"
            ]
        try:
            if generated_paths:
                self.db.record_generated_files(pkg["id"], generated_paths)
            if own_modified:
                self.db.mark_files_generated(pkg["id"], own_modified)
        except (sqlite3.Error, OSError) as e:
            self.db.mark_degraded(name, f"hook-output recording failed: {e}")
            return [], [], messages + [
                f"  hook[record] CRITICAL: could not record "
                f"{len(generated_paths)} hook-generated path(s) — they are "
                f"UNOWNED on disk; package marked DEGRADED: {e}"
            ]
        return generated_paths, own_modified, messages

    def _record_hook_managed_by_rule(self, name, file_list):
        """Record the package's own paths that are hook-managed by rule.

        file_list: the package's payload entries as deployed (directories
            with a trailing slash). The paths among them that
            pkm.hookrecord.hook_managed_by_rule names (the module tables
            depmod writes) are marked hook-managed on the package's own rows,
            whether or not a hook ran or changed them.

        Returns (paths, messages): the paths marked, in the stored form, and
        the transcript line naming them. A failure is durable, as in
        _record_hook_outputs: the package is marked degraded and the line
        says so.
        """
        by_rule = hook_managed_by_rule(file_list)
        if not by_rule:
            return [], []
        pkg = self.db.get_installed(name)
        if pkg is None:
            return [], [
                f"  hook[record] CRITICAL: {name} is not registered — "
                f"{len(by_rule)} module table(s) could not be recorded as "
                f"hook-managed"
            ]
        try:
            self.db.mark_files_generated(pkg["id"], by_rule)
        except (sqlite3.Error, OSError) as e:
            self.db.mark_degraded(
                name, f"hook-managed rule recording failed: {e}")
            return [], [
                f"  hook[record] CRITICAL: could not record {len(by_rule)} "
                f"module table(s) as hook-managed; package marked DEGRADED: "
                f"{e}"
            ]
        return by_rule, [format_by_rule_line(by_rule)]

    # ------------------------------------------------------------------
    # Source-build lane: recording what a recipe's post_install changed
    # ------------------------------------------------------------------

    def hook_baseline(self, name):
        """Record the package's OWN regular file state before a hook.

        The archive install path learns which files a hook touched by taking a
        filesystem snapshot immediately before running it. The source-build
        lane runs the recipe's post_install from its driver, after the manifest
        is written and after `pkm import` has registered the rows, so it has no
        such observation and its rows recorded the pre-hook bytes with nothing
        marking them. This is the first half of giving that lane the same
        evidence: the state to compare against, captured before the hook runs.

        SCOPED TO THIS PACKAGE'S OWN ROWS on purpose. A whole-root snapshot
        would also see files other packages own, and a hook that writes one of
        those must keep the reported-never-absorbed treatment — the ownership
        boundary is what stops this mechanism from being a way to silence
        another package's byte check.

        Returns {path: "sha256:ctime_ns:owner_sha256:<meta>"} for existing
        readable regular files, <meta> being pkm.hookrecord.encode_meta's
        mode, owner, modification time, link count, inode and extended
        attributes. The bytes are what record_hook_changes decides by; the
        rest is there so that a file whose bytes did not change can be named
        with what did. The owner's recorded checksum ('-' when unavailable)
        is still written, and no longer decides anything. Missing or
        unreadable paths are OMITTED rather than recorded as None:
        absent-then-present and unreadable-then-readable are not evidence that
        a hook rewrote content, and inventing a value for either would
        manufacture a change the machine never observed.
        """
        baseline = {}
        checksums = self.db.get_file_checksums(name)
        states = own_payload_states(
            self.root,
            [entry["path"] for entry in self.db.get_files(name)
             if not entry["is_dir"]],
            prune=())
        for path, (kind, checksum, meta) in states.items():
            if kind != KIND_FILE or checksum is None:
                continue
            expected = checksums.get(path)
            if not isinstance(expected, str) or not re.fullmatch(
                    r"[0-9a-f]{64}", expected):
                expected = "-"
            baseline[path] = (f"{checksum}:{meta[7]}:{expected}:"
                              f"{encode_meta(meta)}")
        return baseline

    def record_hook_changes(self, name, baseline):
        """Reclassify this package's own payload files its hook rewrote.

        The second half. Compares the live content of the package's own files
        against `baseline` — captured by hook_baseline before the recipe's
        post_install ran — and treats a path whose BYTES changed across that
        window as hook-managed content, the same rule the archive install
        path's recorder follows. A file whose bytes are unchanged keeps its
        content check whatever else the hook did to it: a chmod, a chown, a
        touch, an extended attribute such as a file capability, a new hard
        link or the same bytes written into a new file each move ctime, and
        reading that as a rewrite turned the byte check off for the file for
        good. Such a file is named, with what changed, one line each.

        The one exception is decided by rule, not by this window: the module
        tables depmod writes (pkm.hookrecord.DEPMOD_TABLES) among the
        package's own rows, in the baseline or not, are recorded as
        hook-managed content whether or not their bytes changed, because the
        next module any package adds rewrites them. They are named in one
        line.

        A path is considered ONLY if it is in the baseline AND owned by this
        package. Divergence is never inferred from the recorded checksum: a
        file that simply disagrees with its manifest hash may be damaged, and
        reclassifying that would stop the byte check on exactly the file most
        in need of it. The window is the evidence.

        The manifest is then re-emitted through the ordinary writer so it
        STATES the class, because the row alone cannot survive a from-scratch
        import — which is the whole reason the source lane's rows arrived
        unmarked on the shipped image.

        Returns (changed_paths, messages).
        """
        pkg = self.db.get_installed(name)
        if pkg is None:
            return [], [f"  hook[record] {name} is not registered — nothing "
                        f"to record"]

        owned = {e["path"] for e in self.db.get_files(name) if not e["is_dir"]}
        by_rule = hook_managed_by_rule(owned)
        live = own_payload_states(
            self.root, [p for p in sorted(baseline) if p in owned], prune=())
        changed = []
        kept = []
        for path, before in sorted(baseline.items()):
            if path not in owned:
                # The rows moved under us between the two halves. Say so
                # rather than acting on a path this package no longer owns.
                continue
            kind, after, meta = live.get(path, (None, None, None))
            if kind != KIND_FILE or after is None:
                continue
            # The CLI transports this token verbatim: a legacy hash-only
            # baseline, the sha256:ctime:owner form, or that form with the
            # metadata hook_baseline writes now.
            if not isinstance(before, str) or not re.fullmatch(
                    r"[0-9a-f]{64}(?::[0-9]+:(?:[0-9a-f]{64}|-)"
                    r"(?::[0-9]+:[0-9]+:[0-9]+:-?[0-9]+:[0-9]+:[0-9]+:"
                    r"(?:[0-9a-f]+|-))?)?", before):
                raise ValueError(f"invalid hook baseline state for {path}")
            if path in by_rule:
                # Decided by its class, not by this window.
                continue
            before_hash, *before_state = before.split(":")
            if after != before_hash:
                changed.append(path)
                continue
            if not before_state:
                # A hash-only baseline holds no state to compare beyond the
                # bytes, which are unchanged.
                continue
            # The bytes are the ones the baseline read, so the content check
            # stays as recorded whatever moved; name what did.
            moved = meta[7] != int(before_state[0])
            if len(before_state) == 9:
                try:
                    changes = metadata_changes(
                        decode_meta(before_state[2:], before_state[0]),
                        comparable_meta(meta))
                except ValueError as e:
                    raise ValueError(
                        f"invalid hook baseline state for {path}: {e}")
                if changes or moved:
                    kept.append((path, KIND_FILE, changes))
            elif moved:
                kept.append((path, KIND_FILE, [
                    "the change time (this baseline records no other "
                    "metadata)"]))

        messages = [format_kept_line(*entry) for entry in kept]
        if by_rule:
            messages.append(format_by_rule_line(by_rule))
        if not changed and not by_rule:
            return [], messages

        if changed:
            messages += [
                f"  hook[record] {name}: post_install rewrote "
                f"{len(changed)} of its own payload file(s) — recorded as "
                f"hook-managed content (existence-checked)"
            ] + [f"    {p}" for p in changed]

        try:
            self.db.mark_files_generated(pkg["id"], changed + by_rule)
        except (sqlite3.Error, OSError) as e:
            self.db.mark_degraded(
                name, f"hook-change recording failed: {e}")
            return [], messages + [
                f"  hook[record] CRITICAL: could not record "
                f"{len(changed) + len(by_rule)} hook-managed path(s) for "
                f"{name}; package marked DEGRADED: {e}"
            ]

        # Re-emit from the committed rows so the manifest mirrors exactly what
        # the database owns, and re-stamp its provenance so a later import
        # treats the new bytes as the record it was built from rather than as
        # a package needing re-registration.
        file_list = [
            e["path"] + ("/" if e["is_dir"] else "")
            for e in self.db.get_files(name)
        ]
        already = self.db.get_generated_paths(name)
        manifest_sha256 = self._write_manifest(
            name, pkg["version"], file_list,
            hashes=self.db.get_file_checksums(name),
            release=pkg.get("release"),
            description=pkg.get("description"),
            generated=sorted(set(changed) | set(already) | set(by_rule)),
            payload_version=pkg.get("payload_version"),
        )
        self.db.set_manifest_sha256(name, manifest_sha256)
        return changed, messages

    def _remove_superseded_manifests(self, name, keep_version):
        """Delete this package's older text manifests, keeping <name>-<version>.

        Ownership is decided by READING each candidate, not by its filename:
        the file is claimed only when its own PACKAGE NAME header parses back
        to exactly this package. A filename-prefix rule would delete
        `vscode-insiders-1.0` while installing `vscode`, because that name
        also begins with "vscode-".

        Returns the filenames removed, in sorted order. A file that cannot be
        read or unlinked is left alone and omitted from the return — losing a
        stale manifest is not worth failing an otherwise complete install, and
        the next successful run tries again.
        """
        manifest_dir = self.root / "var" / "lib" / "igos" / "packages"
        if not manifest_dir.is_dir():
            return []
        keep = f"{name}-{keep_version}"
        removed = []
        for candidate in sorted(manifest_dir.iterdir()):
            if not candidate.is_file() or candidate.name == keep:
                continue
            if not candidate.name.startswith(f"{name}-"):
                continue
            try:
                meta = _parse_manifest(
                    candidate.read_text(encoding="utf-8", errors="replace")
                )
            except OSError:
                continue
            if not meta or meta.get("name") != name:
                continue
            try:
                candidate.unlink()
            except OSError:
                continue
            removed.append(candidate.name)
        return removed

    def _write_manifest(self, name, version, file_list, hashes=None,
                        supersedes=None, release=None, description=None,
                        generated=None, payload_version=None):
        """Write a text manifest alongside the SQLite entry.

        The text manifest is a transparency artifact — pkm SQLite's
        files.checksum is the authoritative source. The manifest mirrors
        the post-install ownership state including any SUPERSEDES header
        and per-file sha256 columns.

        release: the release recorded on the installed row. Emitted as a
            PACKAGE RELEASE header so a later `pkm import` re-registering from
            these bytes carries the true release instead of falling to the
            schema default. None (caller does not know it) omits the header —
            the legacy-tolerant shape _parse_manifest already accepts.
        description: the package's real description, normally the archive
            .PKGINFO's. The manifest used to state a fixed placeholder here,
            and `pkm import` parses this line back into installed.description
            — so a re-register overwrote the true description with the
            placeholder. Passing the real text makes the two paths agree.
            None keeps the placeholder, which stays honest about knowing
            nothing rather than inventing something.
        payload_version: the application build fetched by a helper, separate
            from the package version so an import can preserve both identities.
        generated: paths whose live content this package's own sealed hook
            created or rewrote (D-9). Emitted as HOOK-MANAGED headers so a
            later `pkm import` can restore the classification on a database
            that has never seen this package — a source-built chroot registers
            every package for the first time, and until the manifest could
            state this, those rows imported unflagged and the ISO
            metadata-sync gate byte-compared them against pre-hook bytes.
            Only paths present in file_list are emitted: the import refuses a
            header for an undeclared path, so writing one would emit a claim
            the reader is required to reject.

        Returns the sha256 of the manifest bytes just written, so the caller
        can record it on the installed row (Component A provenance).
        """
        manifest_dir = self.root / "var" / "lib" / "igos" / "packages"
        manifest_path = rootpaths.manifest_file(
            manifest_dir, f"{name}-{version}",
            f"the package {name!r} version {version!r} this install records")
        manifest_dir.mkdir(parents=True, exist_ok=True)

        # What the package's regular files hold, each inode once: a file
        # with hard links is one file, and a symbolic link is not followed.
        total_size = sum(st.st_size for st, _links in _each_inode_once(
            str(self.root / f) for f in file_list if not f.endswith("/")))
        if total_size > 1024 * 1024:
            human_size = f"{total_size / 1024 / 1024:.1f}M"
        else:
            human_size = f"{total_size / 1024:.0f}K"

        from datetime import datetime, timezone
        lines = [
            f"PACKAGE NAME: {name}-{version}",
            f"PACKAGE VERSION: {version}",
        ]
        if release is not None:
            lines.append(f"PACKAGE RELEASE: {release}")
        if payload_version:
            lines.append(f"PAYLOAD VERSION: {payload_version}")
        lines += [
            f"UNCOMPRESSED SIZE: {human_size} ({total_size} bytes)",
            f"BUILD DATE: {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}",
            f"BUILD SYSTEM: InterGenOS pkm",
        ]
        if supersedes:
            lines.append(f"SUPERSEDES: {', '.join(supersedes)}")
        if generated:
            declared = {f.rstrip("/") for f in file_list}
            for path in sorted({p.rstrip("/") for p in generated}):
                if path in declared:
                    lines.append(f"HOOK-MANAGED: {path}")
        lines.extend([
            "DESCRIPTION:",
            f"{name}: {description or '(installed via pkm)'}",
            "",
            "FILE LIST:",
        ])
        for entry in file_list:
            if entry.endswith("/"):
                lines.append(entry)
            else:
                normalized = entry.rstrip("/")
                h = (hashes or {}).get(normalized)
                lines.append(f"{entry} sha256:{h}" if h else entry)

        manifest_path.write_text("\n".join(lines) + "\n")
        return _sha256(str(manifest_path))
