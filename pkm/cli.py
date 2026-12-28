# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""pkm CLI — Natural-language command interface for InterGenOS package management."""

import argparse
import contextlib
import functools
import json
import os
import re
import shlex
import sqlite3
import sys
import time
from pathlib import Path

try:
    import fcntl
    _HAS_FLOCK = True
except ImportError:
    fcntl = None
    _HAS_FLOCK = False

from . import __version__
from . import journal
from . import preflight as preflight_module
from . import progress
from . import rootpaths
from . import stop
from . import txn
from .archive_names import candidate_filenames
from .configprotect import summary_lines as configprotect_summary_lines
from .database import PackageDB, _sha256, is_unfinished_install, is_replacement_mark
from .installer import (
    PackageInstaller, is_download_helper, payload_installed, APT_DOWNLOAD_HELPERS,
    acceptance_record_exists, deliberate_install_command, archive_preflight,
    DB_FAILED_AFTER_DEPLOY, DB_FAILED_BEFORE_DEPLOY, NamedArchiveRefused,
    hold_named_archive,
    release_held_archives, set_staging_dir, take_out_stopped_install,
    empty_the_staging_place, set_unowned_files_question,
)
from .remover import PackageRemover, ancestor_chain, prune_empty_unowned_dirs
from .hookrecord import WalkInterrupted
from .verifier import PackageVerifier
from .repo import RepoManager, ArchiveReadError, IndexFormatError, _read_package_meta
from .output import (
    Reporter, QUIET, NORMAL, VERBOSE,
    set_process_level, emit, emit_info, emit_note, emit_done, emit_warn, emit_error,
)

# How many names `pkm list upgradable` prints when the repository index has no
# entry for them. Short enough that a reader takes them in; beyond it the count
# leads and the rest are summarised, so the answer never becomes a wall.
UNCOMPARABLE_NAMES_SHOWN = 10

# Build-stage intermediate packages: the install set ships these (they're
# depended on in the recipe graph) but they are deliberately NOT published to the
# mirror. Mirrors scripts/inject-pkginfo.py's INTERMEDIATE marker — keep in sync.
# `pkm update` must NOT dump them on the user as "not in any repository": they're
# plumbing the user never chose and can't act on, and listing the wall of them
# buries genuine orphan signal (and reads as broken/novice output).
_BUILD_INTERMEDIATE_RE = re.compile(r"-(pass[123]|tmp|bootstrap)(-|$)")

# Forensic-trace shim — defensive import. When IGOS_BUILD_DEBUG_VERBOSE /
# FORGE_DEBUG_VERBOSE is unset, every _trace call short-circuits at its
# gate. pkm runs in two contexts (build-time hand-off from pkg-functions.sh
# AND installed-system operator-typed); both inherit env-vars from the
# parent so the shared-runid contract works in either.
try:
    from . import _trace
    _TRACE_AVAILABLE = True
except ImportError:
    _trace = None
    _TRACE_AVAILABLE = False


# H-023: serialize concurrent pkm mutations via fcntl.flock on /var/lock/pkm.lock.
# Mutating subcommands acquire LOCK_EX | LOCK_NB at top of dispatch; second
# concurrent mutator gets immediate failure with a hint, not a silent wait
# (security-aligned posture: prefer fail-loud over queue-and-hope).
PKM_LOCK_PATH = Path("/var/lock/pkm.lock")

# How long a wait runs before it gives up and refuses. Ten minutes is longer than
# any single pkm transaction observed on this fleet and short enough that a
# forgotten terminal does not sit there for an afternoon.
PKM_LOCK_WAIT_TIMEOUT_DEFAULT = 600

# How often a wait says what it is waiting for. Silence while waiting is
# indistinguishable from a hang.
PKM_LOCK_WAIT_REPORT_EVERY = 5


# The install root THIS invocation acts on. None means the running system, which
# is what every pkm invocation before `--root` existed meant and still means.
# Process-level rather than threaded through forty call sites because it is a
# property of the invocation, not of any one call: pkm resolves it once from
# argv, before the database is opened, and nothing changes it afterwards.
_INSTALL_ROOT = None


def set_install_root(root):
    """Fix the install root for this invocation. Called once, from main()."""
    global _INSTALL_ROOT
    _INSTALL_ROOT = Path(root) if root is not None else None


def install_root():
    """The install root for this invocation, or "/" when none was named."""
    return _INSTALL_ROOT if _INSTALL_ROOT is not None else rootpaths.DEFAULT_ROOT


def repo_manager():
    """A RepoManager for this invocation's install root.

    Constructed with NO root argument when none was named, so the call is
    byte-for-byte the one pkm has always made — which matters beyond tidiness:
    a caller that substitutes RepoManager keeps working, and nothing that
    predates the install-root option has to learn a new signature.
    """
    root = install_root()
    if str(root) == "/":
        return RepoManager()
    return RepoManager(root=root)


def package_installer(db):
    """A PackageInstaller over `db`, rooted where the database is rooted.

    Same rule as repo_manager(): no extra argument when the root is "/". The
    decision is made from the INVOCATION's root rather than from db.root,
    because that is what actually determines it — the database was opened
    against the same root a moment earlier — and because db.root on a
    substituted database object is whatever that object returns.
    """
    root = install_root()
    if str(root) == "/":
        return PackageInstaller(db)
    return PackageInstaller(db, root=str(root))


def helper_is_present(name):
    """Is `name` a proprietary-download helper package, on the root in play?

    Wrapped for the same reason as repo_manager(): with no install root named
    the underlying call is made exactly as it always was, one positional
    argument, so nothing that substitutes it has to learn a new signature.
    """
    root = install_root()
    if str(root) == "/":
        return is_download_helper(name)
    return is_download_helper(name, root=root)


def helper_payload_present(name):
    """Has the real proprietary app for `name` been installed on the root in play?"""
    root = install_root()
    if str(root) == "/":
        return payload_installed(name)
    return payload_installed(name, root=root)


def repo_pkg_cache():
    """The downloaded-package cache for the root this invocation acts on.

    With no install root named, this is repo.REPO_PKG_CACHE — read from the
    module at call time, so the declared default stays the single place the
    live path is stated.
    """
    root = install_root()
    if str(root) == "/":
        from . import repo as _repo
        return _repo.REPO_PKG_CACHE
    return rootpaths.repo_cache_dir(root) / "packages"


def repo_rollback_dir():
    """The pre-upgrade rollback archive cache for this invocation's root.

    Same default-root rule as repo_pkg_cache().
    """
    root = install_root()
    if str(root) == "/":
        from . import repo as _repo
        return _repo.REPO_ROLLBACK_DIR
    return rootpaths.repo_cache_dir(root) / "rollback"


# Subcommands PROVEN to work against a root that is not the running system's.
# The set is an allowlist and the default is refusal, deliberately: a command
# whose behaviour under an alternate root has not been read and reasoned about
# is a command that might do half its work in the target and half on the live
# machine, and half-applying is the failure mode `--root` exists to remove.
# Adding a name here means someone has traced what that command touches.
#
# What each member touches, and why it is honourable:
#   install   — deploys into the root, records in the root's database and text
#               manifests; canonical hooks already adapt or skip per root
#               (pkm/hooks.py), and a package hook that cannot run under the
#               root is refused before deploy by refuse_unrunnable_package_hook.
#   remove    — PackageRemover takes its root from the database's.
#   verify    — hashes the root's files against the root's database.
#   import    — reads the root's text manifests into the root's database.
#   list / search / info / files / provides / depends / history
#             — SELECTs against the root's database, or the synced index in the
#               root's cache.
#   update    — writes the index into the root's cache. The signature is still
#               checked against the RUNNING system's keyring (rootpaths).
#   cache     — operates on the root's cache directory.
#   vacuum    — maintenance on the root's database file.
#   hold / unhold / mark
#             — rows in the root's database, nothing on disk.
PKM_ROOT_CAPABLE_COMMANDS = frozenset({
    "install", "remove", "verify", "import",
    "list", "search", "info", "files", "provides", "depends", "history",
    "update", "cache", "vacuum",
    "hold", "unhold", "mark",
})

# `pkm verify <name>` for a package that is NOT INSTALLED. Its own code, so a
# caller can tell an absent package from a corrupt one (1), from one whose
# files could not be read (3), and from a usage error (2) — the full table and
# the reason for the number are in cmd_verify.
VERIFY_EXIT_NOT_INSTALLED = 4

# Why each refused command is refused, in the words the operator is shown. A
# command absent from this map still refuses — the map only makes the reason
# specific where a specific reason is known.
PKM_ROOT_REFUSAL_REASONS = {
    "install-helper":
        "it downloads a vendor's own installer and runs it against the "
        "running system, which has no meaning for another root",
    "reinstall":
        "it composes a remove and an install through the repository path, "
        "which has not been traced under an alternate root",
    "upgrade":
        "it can restart services on the running system as part of the "
        "transaction, and the root it would upgrade is not the system those "
        "services belong to",
    "restart-services":
        "it asks the running system's service manager to restart units; a "
        "target root has no running service manager",
    "autoremove":
        "its removal set is computed from the running system's dependency "
        "state, which has not been traced under an alternate root",
    "iso-prep":
        "it already takes the tree it operates on from the database it is "
        "given, and rooting it as well has not been traced",
    "refresh-baseline":
        "it re-hashes configuration files as the running system's baseline",
    "hook-baseline":
        "it records a baseline of the running system's files",
    "record-hook-changes":
        "it compares the running system's files against a baseline",
    "check-updates":
        "it reports what the running system could upgrade, for that system's "
        "desktop notifier",
}


def refuse_unrooted_command(command, root):
    """Refuse a subcommand that cannot be honoured under `root`.

    Returns None when the command is honourable, or (exit_code, message) when
    it is not. Returning rather than exiting keeps the decision testable
    without running the program, and keeps the refusal ahead of every side
    effect: main() calls this before it opens a database or takes a lock.
    """
    if command in PKM_ROOT_CAPABLE_COMMANDS:
        return None
    reason = PKM_ROOT_REFUSAL_REASONS.get(
        command,
        "it has not been traced against a root other than the running "
        "system's, and pkm refuses what it cannot prove it can honour",
    )
    message = (
        f"pkm: '{command}' cannot be run against the install root {root} "
        f"because {reason}.\n"
        f"     Nothing was changed. Run it without --root to act on this "
        f"system, or use one of: "
        f"{', '.join(sorted(PKM_ROOT_CAPABLE_COMMANDS))}."
    )
    return (1, message)


def _hook_interpreter(hook_path):
    """The interpreter a hook's shebang names, or None when it has none."""
    try:
        with open(str(hook_path), "rb") as fh:
            first = fh.readline(256)
    except OSError:
        return None
    if not first.startswith(b"#!"):
        return None
    text = first[2:].decode("utf-8", "replace").strip()
    if not text:
        return None
    # `#!/usr/bin/env sh` names env as the program that must exist.
    return text.split()[0]


def refuse_unrunnable_package_hook(name, root):
    """Refuse a package whose post-install hook cannot run under `root`.

    pkm executes a per-package post-install hook under ``chroot(root)`` when the
    root is not "/", and treats a failure to execute it as a non-fatal warning.
    That is right where Forge uses it — the install pipeline has already
    bind-mounted /dev, /proc and /sys into a fully populated target, so the hook
    genuinely runs. It is wrong for a bare directory: the chroot exec fails
    because the interpreter named by the hook's shebang does not exist inside
    the root, the warning scrolls past, and the install reports success with the
    package's own post-install step never having happened.

    So the condition is checked HERE, before anything is deployed, and the
    install is refused rather than half-applied. Returns None when there is no
    hook or the hook can run, and (exit_code, message) when it cannot.
    """
    root = Path(root)
    if str(root) == "/":
        return None
    hook = rootpaths.package_hooks_dir(root) / name / "post-install"
    if not hook.is_file():
        return None
    interpreter = _hook_interpreter(hook)
    if interpreter is None:
        # No shebang: the kernel would run it with the caller's shell, which
        # inside the chroot is again a program that has to exist there. There
        # is nothing specific to name, so this reports the hook itself.
        message = (
            f"pkm: {name} ships a post-install hook at {hook} that names no "
            f"interpreter, so pkm cannot tell whether it can run inside "
            f"{root}.\n"
            f"     Nothing was installed."
        )
        return (1, message)
    candidate = root / interpreter.lstrip("/")
    if candidate.exists():
        return None
    message = (
        f"pkm: {name} ships a post-install hook that runs under {interpreter}, "
        f"and {interpreter} does not exist inside the install root {root}.\n"
        f"     pkm runs a package's post-install hook inside the root it "
        f"installs into, so this hook could not run and the install would "
        f"report success with the package's own post-install step skipped.\n"
        f"     Nothing was installed. Populate {candidate} — a root that can "
        f"run the package's hook — and run this again."
    )
    return (1, message)


def resolve_lock_path():
    """Where the mutation lock lives for THIS invocation.

    /var/lock/pkm.lock is the answer on an installed system and the default here.
    IGOS_PKM_LOCK overrides it, for the same reason IGOS_PKM_DB overrides the
    database path: without an override, driving two concurrent mutations against
    a scratch prefix still contends on the MACHINE-WIDE lock, so a test of the
    serialization would take a real system lock on whatever machine ran it. The
    override is read at each call rather than captured at import, because a test
    sets it after this module is already imported.
    """
    override = os.environ.get("IGOS_PKM_LOCK")
    if override:
        return Path(override)
    # With no override, the lock belongs to the root being acted on. Two pkm
    # runs against two different roots are genuinely independent transactions,
    # and a single machine-wide lock would have made one wait on the other for
    # no reason — while a shared lock across roots would still not have
    # protected anything, because the state they contend for is per-root.
    return rootpaths.lock_path(install_root())


def _flock_holder_pids(lock_path):
    """The pids holding an flock on `lock_path`, read from /proc/locks.

    Named rather than counted: a person told to wait deserves to know what they
    are waiting for. /proc/locks is the kernel's own record, so this reports what
    actually holds the lock instead of guessing from process names — and unlike
    `fuser` or `lsof` it needs no external tool present on the system. Returns an
    empty list when the file cannot be read or the lock is gone, and the caller
    treats that as "unknown holder" rather than "no holder".
    """
    try:
        st = os.stat(str(lock_path))
    except OSError:
        return []
    want_inode = st.st_ino
    major, minor = os.major(st.st_dev), os.minor(st.st_dev)
    pids = []
    try:
        with open("/proc/locks", "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                parts = line.split()
                # 1: FLOCK  ADVISORY  WRITE 12345 fd:00:1234567 0 EOF
                if len(parts) < 6 or parts[1] != "FLOCK":
                    continue
                where = parts[5]
                bits = where.split(":")
                if len(bits) != 3:
                    continue
                try:
                    if (int(bits[0], 16) != major or int(bits[1], 16) != minor
                            or int(bits[2]) != want_inode):
                        continue
                    pids.append(int(parts[4]))
                except ValueError:
                    continue
    except OSError:
        return []
    return pids


def _describe_holders(lock_path):
    """A short human phrase naming who holds the lock, or None if unknown."""
    pids = _flock_holder_pids(lock_path)
    if not pids:
        return None
    described = []
    for pid in pids:
        try:
            with open(f"/proc/{pid}/comm", "r", encoding="utf-8") as fh:
                described.append(f"pid {pid} ({fh.read().strip()})")
        except OSError:
            described.append(f"pid {pid}")
    return ", ".join(described)
# The commands that place or remove a package's files. While the record of an
# install or a removal that did not reach its commit stands (pkm/journal.py),
# these do nothing but end it; every other command says the record and goes on.
PKM_TRANSACTION_COMMANDS = frozenset({
    "install", "install-helper", "remove", "reinstall", "upgrade",
    "autoremove", "iso-prep",
})

# pkm's exit status when a command is refused because such a record stands
# (the "try again once this is dealt with" status of sysexits.h).
STOPPED_TRANSACTION_EXIT = 75

PKM_MUTATING_COMMANDS = frozenset({
    "install", "install-helper", "remove", "reinstall", "update", "upgrade", "import",
    "restart-services",
    # Q9: hold/unhold/mark mutate DB state; autoremove mutates filesystem +
    # DB. All four go through the flock gate.
    "hold", "unhold", "mark", "autoremove",
    # O-013: cache subcommand mutates /var/cache/pkm/packages/.
    "cache",
    # PKM-A23: these mutate but were in NEITHER set, so a non-root run skipped
    # the clean "must be run as root" advisory below and instead blew up with a
    # raw PermissionError further down. refresh-baseline commits config_files
    # UPDATEs; iso-prep removes packages (FS + DB).
    "refresh-baseline", "iso-prep",
    # 085: record-hook-changes marks file rows hook-managed and re-emits the
    # package's text manifest, so it mutates both halves of the record.
    "record-hook-changes",
    # 086: vacuum rewrites the whole database file. It changes no record and
    # no installed file, but it is emphatically a write, and it must not be
    # able to run beside an install that is mid-transaction.
    "vacuum",
})

# B7/S-D 2 (USA-1 walk closure): commands that legitimately initialize the DB
# on first run. Every other command operates on existing DB state and surfaces
# a clear FileNotFoundError diagnostic when the DB doesn't exist, rather than
# auto-creating an empty DB that would silently pass-by-vacuity (`pkm verify
# --all` on a never-populated DB returning EXIT_OK with 0 packages is the
# masked-diagnostic class the audit named).
PKM_DB_INIT_COMMANDS = frozenset({"install", "install-helper", "import"})

# The same question, answered differently for a named install root. On the
# running system "the database does not exist" is a DIAGNOSTIC — pkm has never
# installed anything here, and auto-creating an empty one would mask that. For
# a target root the reading is inverted: an install root legitimately starts
# with nothing in it, which is the whole reason to point pkm at one, so a
# root-capable command that needs a database creates the ROOT's database rather
# than refusing to begin.
#
# MEASURED, not assumed: `pkm --root <empty dir> update` refused on exactly
# this, because update reads the database to report what is upgradable and is
# not in the set above. Under a root that refusal has nothing to diagnose.
def creates_database(command, root):
    """Whether `command` may create the database for `root`."""
    if str(root) != "/":
        return command in PKM_ROOT_CAPABLE_COMMANDS
    return command in PKM_DB_INIT_COMMANDS

# Pure-read subcommands that issue only SELECTs. These open the DB read-only
# (database.py read_only=True -> immutable open) so a regular user can inspect
# their own installed system without root. Without this, every read command
# hit "attempt to write a readonly database" on the root-owned
# /var/lib/igos/pkm.db (the normal open path runs `PRAGMA journal_mode = WAL`,
# a write). Conservative allowlist: a command NOT listed keeps the read-write
# open, so no mutating path (install/remove/iso-prep/verify/cache/...) is ever
# accidentally opened immutable. Prime Directive: read your own machine
# without sudo.
PKM_READONLY_COMMANDS = frozenset({
    "list", "search", "info", "files", "provides", "depends", "history",
    # PKM-A23: pure-read DB access (SELECTs only) but were in NEITHER set, so
    # the default read-WRITE open hit "attempt to write a readonly database" on
    # the root-owned pkm.db for a non-root user. verify checks files against the
    # DB; check-updates only SELECTs installed (it writes a separate JSON, which
    # fails cleanly on its own if the dir isn't writable). Both let a normal
    # user read their own system without sudo (Prime Directive). With these +
    # the two mutating adds, EVERY dispatch command is in exactly one set.
    "verify", "check-updates",
    # 085: hook-baseline only SELECTs the package's own rows and hashes those
    # files; the baseline it writes is an ordinary file outside the database,
    # the same shape check-updates already has.
    "hook-baseline",
})


def _is_dry_run_invocation(args):
    """True when this invocation is a plan-only PREVIEW (`--dry-run`).

    The notifier's top-bar click launches `pkm upgrade --all --dry-run`
    UNPRIVILEGED; iso-prep and autoremove have the same preview flag. A dry-run
    computes and prints a plan and modifies NOTHING, so it is treated as
    strictly read-only: exempt from the root gate and the mutation lock, and it
    opens the DB read-only. A NAMED real mutation (no --dry-run) is unaffected
    and refuses under non-root exactly as before."""
    return bool(
        getattr(args, "upgrade_dry_run", False)
        # `pkm remove --dry-run` unlinks nothing and writes nothing; a person
        # is entitled to ask what a removal would take off their own machine
        # without sudo, which is the same rule the upgrade preview follows.
        or getattr(args, "remove_dry_run", False)
        or getattr(args, "autoremove_dry_run", False)
        or getattr(args, "iso_prep_dry_run", False)
        # `pkm vacuum --dry-run` reads two PRAGMAs and one file size and
        # prints what a rebuild would return. Refusing that to a normal user
        # would be the same user-control failure the upgrade preview
        # already had fixed: a person is entitled to ask how their own
        # machine is doing without sudo.
        or getattr(args, "vacuum_dry_run", False)
    )


def report_concurrent_read_failure(command, err):
    """Report a read that met a concurrent write, in pkm's own words, and exit.

    WHAT SQLITE SAYS AND WHY PKM DOES NOT REPEAT IT. A page rewritten beneath an
    open reader raises `sqlite3.DatabaseError: database disk image is
    malformed`. Measured on an installed machine on 2026-09-20, that is exactly
    what `pkm verify --all --detail` died of at 512 of 875 packages while a
    `pkm reinstall` ran beside it — and `PRAGMA integrity_check` on the same
    file said `ok` immediately afterwards. The database was never malformed;
    the reader's VIEW of it was. Printing SQLite's word for it sends a person to
    repair something that is not broken, which is worse than saying nothing.

    So the word is not repeated, the traceback is not shown, and the exit status
    is non-zero because the command genuinely did not answer the question it was
    asked.
    """
    lock_path = resolve_lock_path()
    emit_error(
        f"the package database changed while `pkm {command}` was reading it, "
        f"so this command could not finish and has reported nothing. That "
        f"happens when another pkm operation writes to the database during a "
        f"read. Nothing is wrong with the database itself — `pkm verify` and "
        f"SQLite's own integrity check will both say so. Wait for the other "
        f"operation to finish and run this again; `fuser {lock_path}` or "
        f"`lsof {lock_path}` names what is holding it."
    )
    if _TRACE_AVAILABLE:
        try:
            _trace.trace_event(
                "pkm_read_concurrent_write",
                command=command, error=type(err).__name__,
            )
        except Exception:
            pass
    sys.exit(1)


def _run_with_database(open_database, handler, args):
    """Open the database, run `handler` against it, close it.

    Separate from the dispatch so the read path can put BOTH the open and the
    handler inside one concurrent-write guard, and still close what it opened.
    """
    db = open_database()
    try:
        return handler(db, args)
    finally:
        db.close()


def run_read_handler(command, handler, db, args):
    """Run a read command's handler with the concurrent-write guard around it.

    One place, so every read command is covered by construction rather than by
    each handler remembering. A DatabaseError raised anywhere under a read is
    the concurrent-write case; any other exception is left alone, because a
    guard that swallowed everything would hide real faults behind a message
    about locking.
    """
    try:
        return handler(db, args)
    except sqlite3.DatabaseError as err:
        report_concurrent_read_failure(command, err)


@contextlib.contextmanager
def _pkm_command_lock(command, dry_run=False, wait=None, wait_timeout=None):
    """Hold the pkm lock for the whole of a subcommand — exclusively for a
    writer, shared for a reader.

    An fcntl.flock on resolve_lock_path(), taken before the handler runs and
    released after it returns. The kernel arbitrates it, so there is no
    check-then-act window, and a process that dies loses the lock by
    construction rather than by cleanup.

    No-op for read-only commands, for a dry-run preview, and on a platform
    without fcntl (a test run on Windows; production pkm runs only on Linux).

    ON CONTENTION, `wait` decides, and None means "decide from the caller":
    True at a terminal, False otherwise. A person who has just been told another
    operation is in progress almost always wants to wait for it; a script or a
    systemd unit almost never does, and a unit that hangs on a lock is worse
    than one that fails. --wait and --no-wait set it explicitly.

    A wait is bounded by `wait_timeout` seconds (default
    PKM_LOCK_WAIT_TIMEOUT_DEFAULT) and says what it is waiting for every
    PKM_LOCK_WAIT_REPORT_EVERY seconds, naming the holding process — silence
    while waiting is indistinguishable from a hang. Expiry refuses with the same
    text an immediate refusal uses, because the outcome is the same: this
    invocation did not get the lock and changed nothing.
    """
    # WHO TAKES WHAT.
    #
    # A mutating command takes the lock EXCLUSIVELY, as it always has.
    #
    # A read command takes it SHARED. Until 2026-09-20 a read entered nothing
    # here and then opened the database with `file:...?immutable=1` — a promise
    # to SQLite that the file will not change while it is open, which nothing
    # enforced. Both ways of breaking that promise were measured on an installed
    # machine: a reader beside a writer answered 1 row where the truth was 5002
    # (and `PRAGMA integrity_check` said `ok`), and a page rewritten under a
    # reader crashed `pkm verify --all --detail` at 512 of 875 packages with
    # `sqlite3.DatabaseError: database disk image is malformed` — on a database
    # that was not malformed. A shared lock lets any number of readers run
    # together and none of them run beside a writer, which is exactly what the
    # immutable open was already assuming.
    #
    # A --dry-run PREVIEW IS A READ, and takes the shared lock through this
    # same gate. It was left lock-free when the reader lock landed — recorded
    # there as a known gap rather than an oversight — and the gap was real:
    # a preview reads the same database every read command reads, so the
    # half-written page that answered a reader 1 row where the truth was
    # 5002, and the rewritten page that crashed a read with "database disk
    # image is malformed", could both be handed to a preview. The
    # notifier's top-bar click runs one.
    #
    # It takes the READER'S lock even when the command it previews is a
    # mutating one, because a preview is what that command WOULD do and
    # changes nothing: an exclusive lock would shut out every other reader
    # for the length of a plan, and it would have to open the lock file for
    # writing, which the unprivileged account running the preview may not do
    # (the reader path below explains why a reader never creates or
    # truncates that file).
    if not _HAS_FLOCK:
        yield
        return
    mutating = command in PKM_MUTATING_COMMANDS and not dry_run
    reading = (command in PKM_READONLY_COMMANDS) or dry_run
    if not (mutating or reading):
        yield
        return
    lock_path = resolve_lock_path()
    if reading:
        # A READER NEVER CREATES AND NEVER TRUNCATES THE LOCK FILE. /run/lock,
        # which /var/lock resolves to, is root-owned 0755 and emptied at every
        # boot, so an unprivileged reader cannot make anything there — opening
        # for writing would fail for precisely the users this lock protects.
        # The file is shipped instead, by the package's own tmpfiles entry
        # (packages/core/pkm/pkm.tmpfiles), the same route the cache
        # directories already take.
        try:
            fd = open(str(lock_path), "r")
        except OSError as e:
            # Unlocked is an acceptable outcome for a read. SILENTLY unlocked
            # is not — that is the masked failure this change exists to remove.
            # But WHICH silence, measured rather than assumed: warning whenever
            # the file is absent fired on every read against a scratch install
            # root, where there is no /var/lock at all and no second pkm to
            # race. A warning that fires mostly when nothing is wrong teaches
            # people to skip warnings.
            #
            # So the two cases are separated the same way the writer path above
            # already separates them. NO LOCK DIRECTORY means this root has no
            # lock infrastructure — an install root, a chroot, a scratch prefix
            # — and nothing else is operating on it; the writer treats that as
            # lock-free by construction and so does the reader, quietly. A lock
            # directory that EXISTS while the file cannot be opened is a
            # running system that should have the file and does not, which is
            # worth a line.
            if lock_path.parent.is_dir():
                emit_warn(
                    f"could not open the pkm lock file {lock_path} ({e}), so "
                    f"this read is NOT serialized against a concurrent pkm "
                    f"operation and may report state that is already out of "
                    f"date. The file is created at boot by the pkm package; a "
                    f"machine that has not rebooted since pkm was installed "
                    f"will not have it yet."
                )
            yield
            return
        yield from _hold_pkm_lock(
            fd, command, lock_path, fcntl.LOCK_SH, wait, wait_timeout)
        return
    # Chroot-install robustness: /var/lock is conventionally a symlink to
    # /run/lock on systemd systems.
    #
    # WHAT ACTUALLY REACHES THE ESCAPE BELOW, measured 2026-08-24 rather than
    # assumed from this comment: NOT the dangling symlink. The symlink branch
    # resolves the link and creates its TARGET, so that case takes the lock
    # normally and skips nothing. The escape is reached only when even the
    # resolved target cannot be made — a component of the path that is a regular
    # file, or a parent nothing may write to. The comment used to imply the
    # chroot case ran unlocked; it does not, and tests/pkm/test_chroot_lock_
    # fallback.py pins both directions. At chroot-install time (golden-builder
    # invoking `pkm import` after each package deploy via
    # scripts/pkg-functions.sh:688), /run is not mounted, so the symlink
    # dangles. Python's Path.mkdir(exist_ok=True) checks isdir() on
    # FileExistsError; for a dangling symlink isdir() returns False, so
    # the exception re-raises despite exist_ok=True. Resolve the symlink
    # target first and mkdir THAT path. If even that fails (truly broken
    # filesystem), skip locking entirely — pkm-install during chroot build
    # has no concurrent pkm processes to serialize against. The H-023
    # invariant (serialize concurrent mutations) still holds at runtime
    # on the installed system where /var/lock resolves cleanly.
    #
    # 2026-05-23: pre-fix behavior caused EVERY chroot-install pkm-import
    # to fail with sys.exit(1), leaving pkm's SQLite DB EMPTY for all
    # ~700 installed packages — the same "phantom-installed" class the
    # comment at scripts/pkg-functions.sh:680-686 specifically warns
    # about ("Discovered when /usr/bin/ping triaged as an orphan binary").
    try:
        lock_dir = lock_path.parent
        if lock_dir.is_symlink():
            target = lock_dir.readlink()
            if not target.is_absolute():
                target = lock_dir.parent / target
            target.mkdir(parents=True, exist_ok=True)
        else:
            lock_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        emit_warn(
            f"the lock directory {lock_path.parent} cannot be created ({e}), so "
            f"this pkm operation is running WITHOUT the mutation lock and "
            f"concurrent pkm operations are NOT serialized while that is true — "
            f"which is safe only where nothing else runs pkm at the same time, "
            f"the chroot-install context this path exists for."
        )
        if _TRACE_AVAILABLE:
            try:
                _trace.trace_event(
                    "pkm_lock_chroot_fallback",
                    command=command, reason=str(e),
                    lock_path=str(lock_path),
                )
            except Exception:
                pass
        yield
        return
    fd = open(str(lock_path), "w")
    yield from _hold_pkm_lock(
        fd, command, lock_path, fcntl.LOCK_EX, wait, wait_timeout)


def _hold_pkm_lock(fd, command, lock_path, lock_op, wait, wait_timeout):
    """Acquire `lock_op` on `fd`, yield once, then release.

    One body for both kinds of lock, so an exclusive writer and a shared
    reader cannot drift into describing contention differently. `lock_op`
    is fcntl.LOCK_EX for a mutating command and fcntl.LOCK_SH for a read;
    everything else here — the wait-or-refuse policy, the bounded wait, the
    progress lines that name the holder, the release that only unlocks what
    it acquired — is the behaviour the mutation lock already had.
    """
    if wait is None:
        # Decided from the caller, not from a default: see the docstring.
        try:
            wait = bool(sys.stdin.isatty())
        except (AttributeError, ValueError, OSError):
            wait = False
    if wait_timeout is None:
        wait_timeout = PKM_LOCK_WAIT_TIMEOUT_DEFAULT

    acquired = False

    def _refuse(waited=None):
        """The one place contention is refused, so a wait that expires and an
        immediate refusal cannot drift into saying different things."""
        fd.close()
        if _TRACE_AVAILABLE:
            try:
                _trace.trace_event(
                    "pkm_lock_contention",
                    command=command, lock_path=str(lock_path),
                    waited_seconds=(round(waited, 1) if waited is not None else 0),
                )
            except Exception:
                pass
        held_by = _describe_holders(lock_path)
        by = f", held by {held_by}" if held_by else ""
        if waited is not None:
            emit_error(
                f"gave up after waiting {int(waited)}s: another pkm operation is "
                f"in progress (lock held on {lock_path}{by}). Nothing was "
                f"changed. Re-run when it has finished, or raise "
                f"--wait-timeout."
            )
        else:
            emit_error(
                f"another pkm operation is in progress (lock held on "
                f"{lock_path}{by}). Wait for it to complete, re-run with --wait, "
                f"or check for stale pkm processes (`fuser {lock_path}` or "
                f"`lsof {lock_path}`)."
            )
        sys.exit(1)

    try:
        try:
            fcntl.flock(fd.fileno(), lock_op | fcntl.LOCK_NB)
            acquired = True
            if _TRACE_AVAILABLE:
                try:
                    _trace.trace_event("pkm_lock_acquired",
                                       command=command, lock_path=str(lock_path))
                except Exception:
                    pass
        except (BlockingIOError, OSError):
            if not wait:
                _refuse()
            # WAITING. Polled rather than a blocking flock, deliberately: a
            # blocking acquisition cannot be bounded by a timeout and cannot say
            # anything while it blocks, and a wait that prints nothing is
            # indistinguishable from a hang.
            started = time.monotonic()
            reported = 0.0
            held_by = _describe_holders(lock_path)
            by = f" ({held_by})" if held_by else ""
            emit_warn(
                f"waiting for another pkm operation to finish{by}; "
                f"lock {lock_path}. Up to {int(wait_timeout)}s, then this "
                f"invocation gives up without changing anything. "
                f"--no-wait refuses immediately instead."
            )
            if _TRACE_AVAILABLE:
                try:
                    _trace.trace_event("pkm_lock_waiting",
                                       command=command, lock_path=str(lock_path),
                                       timeout_seconds=int(wait_timeout))
                except Exception:
                    pass
            while True:
                try:
                    fcntl.flock(fd.fileno(), lock_op | fcntl.LOCK_NB)
                    acquired = True
                    break
                except (BlockingIOError, OSError):
                    pass
                waited = time.monotonic() - started
                if waited >= wait_timeout:
                    _refuse(waited=waited)
                if waited - reported >= PKM_LOCK_WAIT_REPORT_EVERY:
                    reported = waited
                    held_by = _describe_holders(lock_path)
                    by = f" ({held_by})" if held_by else ""
                    emit_warn(
                        f"still waiting{by} — {int(waited)}s of "
                        f"{int(wait_timeout)}s")
                time.sleep(0.2)
            if _TRACE_AVAILABLE:
                try:
                    _trace.trace_event(
                        "pkm_lock_acquired", command=command,
                        lock_path=str(lock_path),
                        waited_seconds=round(time.monotonic() - started, 1))
                except Exception:
                    pass
            emit_warn(f"the other pkm operation finished after "
                      f"{int(time.monotonic() - started)}s; continuing.")
        yield
    finally:
        # Only unlock+close a lock we actually acquired. On the contention
        # path fd is already closed and sys.exit(1) raises SystemExit into
        # this finally; unlocking the closed fd raised ValueError ("I/O
        # operation on closed file") — NOT an OSError, so it escaped the
        # old `except OSError` and clobbered the clean error with a
        # traceback. Guard on `acquired` and catch ValueError too.
        if acquired:
            try:
                fcntl.flock(fd.fileno(), fcntl.LOCK_UN)
                if _TRACE_AVAILABLE:
                    try:
                        _trace.trace_event("pkm_lock_released",
                                           command=command, lock_path=str(lock_path))
                    except Exception:
                        pass
            except (OSError, ValueError):
                pass
            try:
                fd.close()
            except (OSError, ValueError):
                pass


class _VersionAction(argparse.Action):
    """`pkm --version` names the release, not the version alone.

    The version on its own cannot tell two builds apart: an upgrade from release
    73 to release 83 left `pkm 0.2.0` printing the same six characters before
    and after (measured 2026-09-17 on an installed machine), while the package
    database and the text manifest both carried the release. The release is read
    from the database when this option is actually used, so no other command
    pays for it, and a database that cannot be read falls back to the bare
    version rather than failing the option.
    """

    def __call__(self, parser, namespace, values, option_string=None):
        # argparse's own version action writes to stdout; parser.exit(message=)
        # would write to stderr and break every caller that reads the answer.
        print(f"pkm {_installed_version_string()}")
        parser.exit()


def _installed_version_string():
    """`<version>-<release>` for the installed pkm, or the bare version.

    Read directly and read-only: this runs before any command has opened the
    database, it must work for a user who cannot write it, and a missing or
    unreadable database is a reason to say less, never to fail.
    """
    try:
        from .database import DB_PATH, open_read_only, release_suffix_verdict
        if journal.read(install_root()) is not None:
            db = PackageDB(str(DB_PATH), root=str(install_root()), read_only=True)
            try:
                if journal.stopped_install(db, install_root()) == "pkm":
                    return f"{__version__} (stopped install of pkm; not installed)"
            finally:
                db.close()
        # The same read-only open every read command uses: the write-ahead
        # log is read where it can be, so the release a `pkm upgrade pkm`
        # committed a moment ago is the one printed.
        conn, _mode = open_read_only(DB_PATH)
        try:
            cur = conn.execute("SELECT * FROM installed WHERE name = 'pkm'")
            found = cur.fetchone()
            row = dict(zip([d[0] for d in cur.description], found)) \
                if found else None
        finally:
            conn.close()
    except Exception:
        return __version__
    if not row or not row.get("version"):
        return __version__
    version, release = row["version"], row.get("release")
    # Read through the rule the read-write open repairs by, in memory: release
    # 73 recorded '<version>-<release>' from a release-carrying file name, and
    # this line would otherwise print the release twice.
    try:
        stem, _why, _unreadable = release_suffix_verdict(
            "pkm", version, release, row.get("archive_path"))
    except Exception:
        stem = None
    if stem is not None:
        version = stem
    if release in (None, ""):
        return str(version)
    return f"{version}-{release}"


def build_parser():
    """Build pkm's argument parser.

    Extracted from main() so the command line can be inspected without
    running a command. A test that has to call main() to find out whether a
    flag exists is a test that runs the program to ask it a question about
    itself.
    """
    parser = argparse.ArgumentParser(
        prog="pkm",
        description="InterGenOS Package Manager",
    )
    parser.add_argument("--version", action=_VersionAction, nargs=0,
                        help="show the installed version and release, then exit")
    parser.add_argument("--db", help="Database path override")

    # The install root. Every piece of pkm's own state derives from it — the
    # database, the text manifests, the archive directory, the helper
    # manifests, the lock, the repository cache, the available-updates file,
    # the per-package hook directory and the pre-transaction handler directory
    # (pkm/rootpaths.py holds the single table). Two things deliberately do
    # NOT: the repository configuration and the verification keyring are read
    # from the RUNNING system, because a target being bootstrapped has no
    # keyring to verify against and a target that has one would otherwise be
    # choosing which signatures pkm believes while pkm installs into it. The
    # help text says so, because that is exactly the assumption a reader makes.
    parser.add_argument(
        "--root", metavar="DIR",
        help="Install into DIR instead of this system: the packages, the "
             "package database, the manifests, the archives, the lock and the "
             "cache all live under DIR. Repository configuration and the "
             "signature keys used to verify what is installed are still read "
             "from this system. A subcommand that cannot be honoured under "
             "another root refuses rather than doing part of its work.")

    # Where archives are unpacked before they are installed (staging_place in
    # pkm/installer.py). The default is on disk under the install root; this
    # names another directory, for a machine whose own disk lacks the room.
    parser.add_argument(
        "--staging-dir", metavar="DIR",
        help="Unpack packages in DIR before installing them, instead of "
             "var/cache/pkm/staging under the install root. DIR and every "
             "directory above it must be writable only by root or by the "
             "account running pkm.")

    # Waiting on the mutation lock. The DEFAULT is deliberately not a constant:
    # it is None here and resolved at acquisition from whether stdin is a
    # terminal, because the right answer differs by caller and not by taste. A
    # person who has just been told another operation is in progress almost
    # always wants to wait for it; a script or a systemd unit almost never does,
    # and a unit that hangs on a lock is worse than one that fails.
    parser.add_argument(
        "--wait", dest="wait", action="store_true", default=None,
        help="Wait for an in-progress pkm operation to finish (default at a terminal)")
    parser.add_argument(
        "--no-wait", dest="wait", action="store_false",
        help="Refuse immediately if another pkm operation holds the lock")
    parser.add_argument(
        "--wait-timeout", type=int, default=PKM_LOCK_WAIT_TIMEOUT_DEFAULT,
        metavar="SECONDS",
        help=f"Give up waiting after this long (default {PKM_LOCK_WAIT_TIMEOUT_DEFAULT}s)")

    # Verbosity (PRIME DIRECTIVE transparency layer). Shared across the
    # mutating subcommands via `parents=[verbosity]` AND accepted before the
    # subcommand on the top-level parser, so both `pkm -v install foo` and
    # `pkm install foo -v` work. NORMAL (neither flag) is the informative
    # default; -v lists every path/URL inline; -q collapses to summary lines.
    verbosity = argparse.ArgumentParser(add_help=False)
    verbosity.add_argument("-v", "--verbose", action="store_true",
                           default=argparse.SUPPRESS,
                           help="Show every file path, URL, and hook line")
    verbosity.add_argument("-q", "--quiet", action="store_true",
                           default=argparse.SUPPRESS,
                           help="Summary lines only (for scripts)")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="Show every file path, URL, and hook line")
    parser.add_argument("-q", "--quiet", action="store_true",
                        help="Summary lines only (for scripts)")

    sub = parser.add_subparsers(dest="command", metavar="command")

    # -- install --
    p_install = sub.add_parser("install", help="Install a package",
                               parents=[verbosity])
    p_install.add_argument("packages", nargs="+", metavar="package")
    p_install.add_argument("--archive", help="Path to .igos.tar.gz archive")
    p_install.add_argument("--archive-trust", choices=["strict","loose","repo-only"],
                           default="strict",
                           help="Trust mode for --archive installs (default: strict)")
    p_install.add_argument(
        "--allow-downgrade", action="store_true",
        help="Permit replacing an installed package with an OLDER "
             "version-release. Without this, a would-be downgrade is refused "
             "and nothing is changed.",
    )
    p_install.add_argument(
        "--yes", "-y", action="store_true", dest="assume_yes",
        help="Accept the resolved transaction without the confirmation "
             "pause, and replace files that no package owns without asking. "
             "The summary still prints.",
    )

    # -- install-helper (hidden back-compat alias; pkm 2b unified this into
    #    `pkm install <app>`. Kept working, suppressed from --help.) --
    p_helper = sub.add_parser("install-helper", help=argparse.SUPPRESS,
                              parents=[verbosity])
    p_helper.add_argument("package", help="Package to install (e.g., chrome, vscode, claude-code)")

    # -- remove --
    p_remove = sub.add_parser("remove", aliases=["uninstall"], help="Remove a package",
                              parents=[verbosity])
    p_remove.add_argument("packages", nargs="+", metavar="package",
                          help="One or more installed packages. Several names "
                               "are ONE transaction: one restore point, one "
                               "confirmation, and a reverse-dependency check "
                               "computed across the whole set.")
    p_remove.add_argument("--force", action="store_true", help="Remove even if others depend on it")
    p_remove.add_argument(
        "--yes", "-y", action="store_true", dest="remove_yes",
        help="Confirm the removal without the pause. With no terminal "
             "attached and no --yes, the removal is refused rather than "
             "assumed — the same rule `pkm upgrade` follows.",
    )
    p_remove.add_argument(
        "--dry-run", action="store_true", dest="remove_dry_run",
        help="Show what the removal would unlink, prune, retain and preserve, "
             "and change nothing. Removal is the one verb that can delete a "
             "file the package cannot put back, so this is the preview for it.",
    )
    p_remove.add_argument(
        "--finish", action="store_true", dest="remove_finish",
        help="Finish a removal that stopped before its post-remove hook had "
             "ended (pkm list and pkm verify name one): run the hook again "
             "from the removal's record and end the record. The package is "
             "already out of the database; nothing else is removed.",
    )

    # -- reinstall --
    p_reinstall = sub.add_parser("reinstall", help="Remove + reinstall a package (repo-fetched)",
                                 parents=[verbosity])
    p_reinstall.add_argument("packages", nargs="+", metavar="package")
    p_reinstall.add_argument(
        "--allow-downgrade", action="store_true",
        help="Permit reinstalling with an OLDER version-release than the one "
             "installed. Without this, a reinstall that would move the "
             "package backwards is refused and nothing is removed. This is "
             "the guard on the locally-built-package-ahead-of-the-mirror "
             "case.",
    )

    # -- list --
    p_list = sub.add_parser("list", aliases=["ls"], help="List packages")
    p_list.add_argument("what",
                        choices=["installed", "available", "upgradable", "upgradeable"],
                        nargs="?", default="installed",
                        help="upgradeable is accepted as a spelling alias of upgradable")
    p_list.add_argument("--tier", help="Filter by tier")

    # -- sync -- (primary; `update`/`refresh` remain accepted aliases)
    sub.add_parser("sync", aliases=["update", "refresh"], help="Refresh the package index from the mirror",
                   parents=[verbosity])

    # -- upgrade --
    p_upgrade = sub.add_parser("upgrade", help="Upgrade installed packages",
                               parents=[verbosity])
    p_upgrade.add_argument(
        "packages", nargs="*", metavar="package",
        help="Specific packages to upgrade. With no packages, no --all and "
             "no --security-only, pkm refuses to mass-modify the system.",
    )
    p_upgrade.add_argument(
        "--all", action="store_true", dest="upgrade_all",
        help="Upgrade every upgradable package. Required (with positional "
             "packages or --security-only as the alternative) for non-empty "
             "scope; bare `pkm upgrade` refuses to act per Q3 confirmation "
             "gate.",
    )
    p_upgrade.add_argument(
        "--yes", "-y", action="store_true", dest="upgrade_yes",
        help="Skip the [y/N] confirmation prompt after the plan summary "
             "prints, and replace files that no package owns without asking. "
             "Non-tty stdin + no --yes = hard error.",
    )
    p_upgrade.add_argument(
        "--dry-run", action="store_true", dest="upgrade_dry_run",
        help="Print the plan summary and exit 0 without modifying anything.",
    )
    p_upgrade.add_argument(
        "--allow-downgrade", action="store_true",
        help="Treat any version mismatch as upgradable, including repo-older-than-installed "
             "(used to roll back after a bad release).",
    )
    p_upgrade.add_argument(
        "--ignore-holds", action="store_true",
        help="Override `pkm hold` and upgrade held packages too. Intended "
             "for emergency security upgrades; surface a justification when "
             "using this flag in scripted contexts.",
    )
    p_upgrade.add_argument(
        "--security-only", action="store_true", dest="upgrade_security_only",
        help="Upgrade only the entries flagged security=true in the "
             "repository index: every one, or the packages named. The flag "
             "is set at index-generation time "
             "from docs/governance/security-advisories.yml, which InterGenOS "
             "maintainers hand-curate as patches land.",
    )
    p_upgrade.add_argument(
        "--allow-kernel-replace", action="store_true",
        dest="upgrade_allow_kernel_replace",
        help="Required to upgrade `linux-kernel`. Kernel upgrades can leave "
             "a system unbootable on partial failure (O-002); pkm refuses to "
             "touch the running kernel package without this explicit flag.",
    )
    p_upgrade.add_argument(
        "--archive", metavar="PATH",
        help="Move ONE named, installed package forward from this local "
             ".igos.tar.gz instead of the repository. The archive's own "
             "metadata must name that package; an older build refuses "
             "unless --allow-downgrade; dependencies it declares must "
             "already be installed. Same restore point, rollback copy and "
             "configuration protection as a repository upgrade.",
    )
    p_upgrade.add_argument(
        "--archive-trust", choices=["strict", "loose", "repo-only"],
        default="strict",
        help="Trust mode for --archive, as for `pkm install --archive` "
             "(default: strict — the signed index must carry this exact "
             "archive; loose proceeds with a warning for a build the "
             "mirror does not serve yet).",
    )

    # -- search --
    p_search = sub.add_parser("search", aliases=["find"], help="Search packages")
    p_search.add_argument("term")

    # -- info --
    p_info = sub.add_parser("info", aliases=["show"], help="Show package details")
    p_info.add_argument("package")

    # -- files --
    p_files = sub.add_parser("files", aliases=["contents"], help="List files in a package")
    p_files.add_argument("package")

    # -- provides --
    p_provides = sub.add_parser("provides", help="Find which package owns a file")
    p_provides.add_argument("file")

    # -- verify --
    p_verify = sub.add_parser(
        "verify",
        help="Verify package integrity",
        description=(
            "Re-checks the files a package installed, or every installed "
            "package's with --all: by default each file must still exist and "
            "its SHA-256 hash must still match the one pkm recorded at install "
            "time; --fast checks existence only. Reports files that are "
            "missing or modified, owned links that are dangling and install "
            "hooks that left the package degraded."
        ),
    )
    p_verify.add_argument("package", nargs="?")
    p_verify.add_argument("--all", action="store_true", dest="verify_all")
    p_verify.add_argument(
        "--detail", action="store_true", dest="verify_detail",
        help="List every path behind the summary: missing, modified, "
             "dangling, expected-absent (by named class) and hook-generated",
    )
    p_verify_mode = p_verify.add_mutually_exclusive_group()
    p_verify_mode.add_argument(
        "--strict", action="store_const", const="strict", dest="verify_mode",
        help="Existence + SHA-256 content hash (default)",
    )
    p_verify_mode.add_argument(
        "--fast", action="store_const", const="fast", dest="verify_mode",
        help="Existence only, no content hashing (an owned link must "
             "still resolve) — sub-second per package",
    )
    p_verify.set_defaults(verify_mode="strict")

    # -- depends --
    p_depends = sub.add_parser("depends", aliases=["deps"], help="Show dependencies")
    p_depends.add_argument("package")
    p_depends.add_argument("--reverse", action="store_true", help="Show reverse dependencies")

    # -- history --
    p_history = sub.add_parser("history", help="Show operation history")
    p_history.add_argument("package", nargs="?")
    history_range = p_history.add_mutually_exclusive_group()

    def history_limit(value):
        try:
            limit = int(value)
        except ValueError:
            raise argparse.ArgumentTypeError("must be a positive integer") from None
        if not 1 <= limit <= (1 << 63) - 1:
            raise argparse.ArgumentTypeError("must be between 1 and 9223372036854775807")
        return limit

    history_range.add_argument(
        "--limit", type=history_limit, default=50, dest="history_limit",
        metavar="N", help="Show the N most recent entries (default: 50)")
    history_range.add_argument(
        "--all", action="store_true", dest="history_all",
        help="Show all recorded entries")

    # -- import --
    p_import = sub.add_parser("import", help="Import existing text manifests into database")

    # -- vacuum --
    # Compaction is an explicit command and never a side effect. Decided
    # 2026-08-06 with the per-part progress standard: a migration that frees
    # a large number of rows says so in one line, and the user decides when
    # the whole-file rewrite happens.
    p_vacuum = sub.add_parser(
        "vacuum",
        help="Return unused space inside the package database to the filesystem",
        description=(
            "Compacts the pkm database file. Removing packages and collapsing "
            "duplicated records leave unused pages inside the file; the "
            "database reuses them but does not hand them back to the "
            "filesystem until it is rebuilt. This rewrites the database into "
            "a new file and swaps it in, which needs free disk space of about "
            "twice the current file size while both exist — so it checks for "
            "that space first and refuses rather than running out partway. "
            "Nothing runs this automatically. No installed file is touched "
            "and no package record changes."
        ),
    )
    p_vacuum.add_argument(
        "--dry-run", action="store_true", dest="vacuum_dry_run",
        help=("report how much space would be returned and whether there is "
              "room to do it, then exit without changing anything"),
    )

    # -- hook-baseline / record-hook-changes --
    # The source-build lane's half of the hook-managed content class. The
    # archive install path observes its own hook by snapshotting before and
    # after; a recipe's post_install is run by the build driver, after the
    # manifest is written and after `pkm import` has registered the rows, so
    # that lane had no observation at all. These two give it the same
    # before/after evidence, scoped to the package's own files.
    p_hook_base = sub.add_parser(
        "hook-baseline",
        help="Record a package's own file state before its post_install runs",
        description=(
            "Writes the sha256, change time and metadata (mode, owner, "
            "modification time, link count, inode and extended attributes) of "
            "each regular file the package owns to a file, for comparison after "
            "the package's post_install has run. Reads only; changes nothing."
        ),
    )
    p_hook_base.add_argument("package")
    p_hook_base.add_argument("--out", required=True,
                             help="path to write the baseline to")

    p_hook_rec = sub.add_parser(
        "record-hook-changes",
        help="Record which of a package's own files its post_install rewrote",
        description=(
            "Compares the package's own files against a baseline written by "
            "`pkm hook-baseline` before its post_install ran. Files whose "
            "content changed are recorded as hook-managed: existence is "
            "checked, the byte comparison against the payload hash is not, and "
            "the text manifest is re-emitted stating the class so the record "
            "survives a later import. A file whose bytes did not change keeps "
            "its content check; if its mode, owner, times, extended attributes, "
            "link count or inode changed, it is named with what changed. The "
            "one exception is the eleven module tables depmod writes into "
            "usr/lib/modules/<release>/, which are recorded as hook-managed "
            "whether or not their bytes changed. Only the package's own files "
            "are considered; a file another package owns is never touched."
        ),
    )
    p_hook_rec.add_argument("package")
    p_hook_rec.add_argument("--baseline", required=True,
                            help="baseline file written by `pkm hook-baseline`")

    # -- refresh-baseline -- (Q4 .pkmnew accept-new helper)
    p_refresh = sub.add_parser(
        "refresh-baseline",
        help="Record the current /etc/* file content as the new baseline",
        description=(
            "Re-records the original_checksum for one or more tracked config "
            "files from the current live content. Use after manually merging "
            "a .pkmnew sidecar (e.g. `mv /etc/foo.conf.pkmnew /etc/foo.conf`) "
            "so subsequent upgrades treat the new content as the baseline "
            "for the user-edited detection check."
        ),
    )
    p_refresh.add_argument("paths", nargs="+", metavar="path",
                           help="One or more /etc/* paths (absolute or relative)")

    # -- check-updates -- (Q8 Phase A notification-surface substrate)
    p_check = sub.add_parser(
        "check-updates",
        help="Check for available package upgrades; write JSON summary",
        description=(
            "Compares installed package versions against the configured repos "
            "and writes a structured JSON summary to "
            "/var/lib/pkm/available-updates.json. Consumed by the systemd "
            "timer (Q8 Phase B) + GNOME notification extension (Q8 Phase C) + "
            "MOTD line (Q8 Phase D). NEVER auto-upgrades — informational only "
            "per the approved Q8 design."
        ),
    )
    p_check.add_argument(
        "--quiet", action="store_true",
        help="Suppress stdout; write JSON only (default for unattended timer use)",
    )

    # -- restart-services -- (Q5 user-driven service restart per O-029)
    p_restart = sub.add_parser(
        "restart-services",
        help="Restart system services after pkm upgrade",
        description=(
            "Restart systemd service units owned by installed pkm packages. "
            "pkm never auto-restarts daemons during upgrade (PRIME DIRECTIVE "
            "— user controls when their machine takes the downtime); this "
            "subcommand is the user-driven companion. --list classifies all "
            "installed packages; --all restarts every active service owned "
            "by a pkm package; positional unit names restart specific units."
        ),
    )
    p_restart_mode = p_restart.add_mutually_exclusive_group()
    p_restart_mode.add_argument(
        "--list", action="store_true", dest="restart_list",
        help="Print restart classification for all installed packages "
             "(reboot / restart / none)",
    )
    p_restart_mode.add_argument(
        "--all", action="store_true", dest="restart_all",
        help="Restart every currently-active service owned by an installed "
             "pkm package",
    )
    p_restart.add_argument(
        "services", nargs="*", metavar="service",
        help="Specific systemd unit names to restart (ignored with "
             "--list or --all)",
    )

    # -- hold / unhold / mark / autoremove -- (Q9 install_reason + hold)
    p_hold = sub.add_parser(
        "hold",
        help="Hold a package — exclude it from `pkm upgrade --all`",
        description=(
            "Sets held=1 on the named package(s). Held packages are "
            "skipped by `pkm upgrade` and refuse explicit `pkm upgrade "
            "<name>` invocations until released via `pkm unhold`. Use "
            "`pkm upgrade --ignore-holds` for emergency security overrides."
        ),
    )
    p_hold.add_argument("packages", nargs="+", metavar="package")

    p_unhold = sub.add_parser(
        "unhold",
        help="Release a hold on a package",
    )
    p_unhold.add_argument("packages", nargs="+", metavar="package")

    p_mark = sub.add_parser(
        "mark",
        help="Mark a package as manually- or dependency-installed",
        description=(
            "Updates the install_reason field. 'auto' (dependency) makes "
            "the package eligible for autoremove if no rdeps point to it; "
            "'manual' protects it from autoremove regardless of rdep state."
        ),
    )
    p_mark.add_argument("reason", choices=["auto", "manual"])
    p_mark.add_argument("packages", nargs="+", metavar="package")

    p_autoremove = sub.add_parser(
        "autoremove",
        help="Remove orphaned dependency-installed packages with no rdeps",
        description=(
            "Removes packages where install_reason='dependency' AND no "
            "currently-installed package depends on them. Manual-installed "
            "packages are never touched. Run after upgrades that drop "
            "dependencies to reclaim disk."
        ),
    )
    p_autoremove.add_argument(
        "--yes", action="store_true", dest="autoremove_yes",
        help="Skip the [y/N] confirmation prompt",
    )
    p_autoremove.add_argument(
        "--dry-run", action="store_true", dest="autoremove_dry_run",
        help="List orphans without removing anything; exit 0",
    )

    # -- iso-prep -- (D-014 Path-b ISO curation, 2026-05-28 walk)
    p_iso_prep = sub.add_parser(
        "iso-prep",
        help="Remove a list of packages from the system for ISO assembly",
        description=(
            "Removes every package named in --packages-from from the "
            "system, in a topologically-sound order that respects pkm's "
            "runtime-dep graph. Used by the live-ISO build pipeline to "
            "evict iso_include:false packages from the chroot before "
            "mksquashfs runs (Path-b of the D-014 ISO curation). Aborts "
            "if any iso_include:true package depends on an iso_include:"
            "false target — that indicates a metadata bug we want "
            "surfaced at build time rather than masked by `pkm remove "
            "--force`. The input names list is normally produced by "
            "scripts/derive-iso-exclusions.py --mode=names."
        ),
    )
    p_iso_prep.add_argument(
        "--packages-from", required=True, metavar="FILE",
        dest="iso_prep_packages_from",
        help="Path to a text file listing package names to remove, one "
             "per line. Blank lines and `#` comments are ignored.",
    )
    p_iso_prep.add_argument(
        "--yes", action="store_true", dest="iso_prep_yes",
        help="Skip the [y/N] confirmation prompt",
    )
    p_iso_prep.add_argument(
        "--dry-run", action="store_true", dest="iso_prep_dry_run",
        help="Print the removal plan + estimated reclaimed size "
             "without modifying the system; exit 0",
    )

    # -- cache -- (O-013 cache GC)
    p_cache = sub.add_parser(
        "cache",
        help="Manage the pkm download + rollback caches",
        description=(
            "Inspect and prune the pkm caches under /var/cache/pkm/: "
            "packages/ (each archive is named for the build it holds, so an "
            "upgrade adds the new release and the one it replaced stays) and "
            "rollback/ (before each upgrade step, pkm copies the archive of "
            "the release being replaced here, so a failed install can be "
            "reverted; when no archive of that release is on the machine the "
            "step says so instead). One subcommand: clean (remove archives "
            "per policy; --rollback switches target to the rollback cache)."
        ),
    )
    p_cache_sub = p_cache.add_subparsers(dest="cache_action", metavar="action")

    p_cache_clean = p_cache_sub.add_parser(
        "clean",
        help="Remove cached archives by policy",
    )
    p_cache_clean_mode = p_cache_clean.add_mutually_exclusive_group()
    p_cache_clean_mode.add_argument(
        "--keep-current", action="store_true", dest="cache_keep_current",
        help="Default. Per package: keep the archive matching the installed "
             "version and release, and the previous release of that version "
             "(the one a rollback restores from); remove others. Packages "
             "not installed have all their cached archives removed.",
    )
    p_cache_clean_mode.add_argument(
        "--keep", type=int, metavar="N", dest="cache_keep_n",
        help="Per package: keep the N most-recent archives by mtime; remove "
             "older ones. Useful for rollback-availability tuning.",
    )
    p_cache_clean_mode.add_argument(
        "--all", action="store_true", dest="cache_all",
        help="Remove every cached archive. Subsequent installs re-download.",
    )
    p_cache_clean_mode.add_argument(
        "--rollback", action="store_true", dest="cache_rollback",
        help="Operate on /var/cache/pkm/rollback/ instead of the packages "
             "cache. Per package: keep the most recent rollback archive for "
             "installed packages; remove older entries (and all entries for "
             "packages no longer installed). An upgrade adds an archive here "
             "whenever the replaced release is available locally, so without "
             "periodic cleanup the directory grows unbounded.",
    )

    # The waiting options must work in BOTH spellings, `pkm --wait install foo`
    # and `pkm install foo --wait`. MEASURED 2026-08-24 by driving the real
    # command: with them only on the top-level parser, `pkm vacuum --wait`
    # exited 2 with "unrecognized arguments: --wait" — the flag existed and the
    # obvious way to type it did not work. -v/-q already solve this with a
    # shared parent; these are added to every mutating subparser instead,
    # because the set of mutating commands is already declared in one place and
    # a parents= list would have to be threaded through every add_parser call.
    #
    # default=SUPPRESS is what makes the pair safe: without it, a subparser
    # option with a default OVERWRITES the value the top-level parser already
    # parsed, so `pkm --wait vacuum` would end up with wait=None. Suppressed,
    # the attribute is only set when the flag is actually given after the
    # subcommand, and the top-level value survives otherwise.
    _seen = set()

    def _add_waiting_options(sp):
        """Add the three options to `sp`, and to its own subcommands if it has
        any. `pkm cache clean` is why the recursion is here: argparse descends
        into the leaf parser, so an option added only to `cache` is not
        recognised after `clean`. Found by a test that walks EVERY mutating
        command rather than spot-checking one — the spot check passed."""
        if id(sp) in _seen:
            return
        _seen.add(id(sp))
        sp.add_argument("--wait", dest="wait", action="store_true",
                        default=argparse.SUPPRESS,
                        help="Wait for an in-progress pkm operation to finish")
        sp.add_argument("--no-wait", dest="wait", action="store_false",
                        default=argparse.SUPPRESS,
                        help="Refuse immediately if another operation holds the lock")
        sp.add_argument("--wait-timeout", dest="wait_timeout", type=int,
                        default=argparse.SUPPRESS, metavar="SECONDS",
                        help="Give up waiting after this long")
        for _action in sp._subparsers._group_actions if sp._subparsers else []:
            for _child in getattr(_action, "choices", {}).values():
                _add_waiting_options(_child)

    for _name, _sp in sub.choices.items():
        if _name in PKM_MUTATING_COMMANDS:
            _add_waiting_options(_sp)

    return parser


def parse_command_line(parser, argv=None):
    """Parse argv, reporting an unknown flag against the SUBCOMMAND's usage.

    argparse collects an unrecognised option at the top level, so
    `pkm remove example --dry-runn` answered with the whole-program usage
    block and the line "unrecognized arguments: --dry-runn". The one thing a
    person in that position needs is the list of flags `remove` takes, and
    that is the one thing the answer did not contain — it sent them to
    `pkm --help`, which lists the commands, not the options of the command
    they were already using.

    So: parse permissively, and when something is left over AND a subcommand
    was chosen, hand the error to that subcommand's parser. Its own error()
    prints its own usage, names the argument, and exits 2 — the same exit
    status a command-line error has always had. With no subcommand chosen the
    top-level usage IS the answer, so nothing changes there.
    """
    args, extra = parser.parse_known_args(argv)
    if not extra:
        return args
    command = getattr(args, "command", None)
    subparsers = [
        action for action in parser._actions
        if isinstance(action, argparse._SubParsersAction)
    ]
    for action in subparsers:
        child = action.choices.get(command)
        if child is not None:
            child.error("unrecognized arguments: " + " ".join(extra))
    parser.error("unrecognized arguments: " + " ".join(extra))


@progress.package_question()
def _ask_before_replacing_unowned_files(name, paths):
    """At the command line, with a person at it: the files that no package's
    record owns, above the question whether to replace them.

    Up to eight are named, because the answer decides about files of the
    person's own; more are counted by directory. A restore point holds the
    files of installed packages only, so none of these is in one, and the
    question says that no copy is kept."""
    one = len(paths) == 1
    print(f"  {name} brings "
          + ("a file that is on the disk already and belongs to no package:"
             if one else
             f"{len(paths):,} files that are on the disk already and belong "
             f"to no package:"))
    if len(paths) <= 8:
        for rel in paths:
            print(f"      /{rel}")
    else:
        by_directory = {}
        for rel in paths:
            where = "/" + os.path.dirname(rel)
            by_directory[where] = by_directory.get(where, 0) + 1
        shown = sorted(by_directory.items(),
                       key=lambda item: (-item[1], item[0]))
        for where, count in shown[:8]:
            print(f"      {where.rstrip('/')}/  {count:,}")
        if len(shown) > 8:
            print(f"      and {len(shown) - 8:,} more directories")
    try:
        answer = input(f"  Replace {'it' if one else 'them'} with {name}'s "
                       f"own? pkm keeps no copy of yours. [y/N] ")
    except EOFError:
        answer = ""
    return answer.strip().lower() in ("y", "yes")


def _unowned_files_question(args):
    """What an install asks before it replaces files no record owns: the
    question above, where a person is there to answer it; None where the
    command line says yes already or nobody is at it (a script, a pipe)."""
    if any(getattr(args, dest, False)
           for dest in ("assume_yes", "upgrade_yes")):
        return None
    try:
        if not sys.stdin.isatty():
            return None
    except (AttributeError, ValueError):
        return None
    return _ask_before_replacing_unowned_files


def _named_packages(args):
    """The packages a command line names, under either of the parser's two
    spellings."""
    names = getattr(args, "packages", None) or [getattr(args, "package", None)]
    return [name for name in names if name]


def _ends_the_stopped_transaction(args, command, record):
    """True when this command is one of the two that end the record's
    transaction: the same operation again, or its other way out."""
    if record.get("unreadable"):
        return False
    if (record["operation"] == journal.INSTALL and command == "install"
            and record.get("verb") == journal.INSTALL
            and record.get("command") == shlex.join(["pkm", *sys.argv[1:]])):
        # The stopped package can be a dependency or a later typed name.
        # Repeating the recorded command preserves that install's reasons;
        # journal.begin still refuses to replace another package's record.
        return True
    if _named_packages(args) != [record["package"]]:
        return False
    if record["operation"] == journal.INSTALL:
        return command in ("install", "remove")
    return command in ("remove", "reinstall", "upgrade")


def _say_a_stopped_transaction(db, args, command, dry_run):
    """Before any command's own work: say the record of an install or a
    removal that did not reach its commit (pkm/journal.py), and refuse a
    command that would place or remove another package's files on top of it.

    Returns the exit status of the refusal, or 0 for a command that goes on:
    one that places and removes no package's files, a preview, and the two
    commands that end the stopped transaction. A record whose transaction
    did commit is a leftover, and a command that changes the system clears
    it without a word.
    """
    root = install_root()
    record = journal.standing(db, root)
    if record is None:
        if (command in PKM_MUTATING_COMMANDS and not dry_run
                and journal.read(root) is not None):
            try:
                journal.clear(root)
            except OSError:
                pass
        return 0
    for line in journal.statement(record, root):
        print(line, file=sys.stderr)
    refused = (command in PKM_TRANSACTION_COMMANDS and not dry_run
               and not _ends_the_stopped_transaction(args, command, record))
    if refused:
        print(f"pkm: '{command}' was not started and changed nothing.",
              file=sys.stderr)
    sys.stderr.flush()
    return STOPPED_TRANSACTION_EXIT if refused else 0


def _after_saying_a_stopped_transaction(command, handler, dry_run):
    """`handler`, run only once _say_a_stopped_transaction has had its say:
    inside the lock and with the database open, as every handler runs."""
    def run(db, args):
        refused = _say_a_stopped_transaction(db, args, command, dry_run)
        if refused:
            return refused
        return handler(db, args)
    return run


def _say_what_the_interrupt_left():
    """After a Ctrl-C: where it fell between a transaction's record and its
    commit, say so at once, in the record's own words. True when it did."""
    try:
        root = install_root()
        if journal.read(root) is None:
            return False
        db = PackageDB(str(rootpaths.db_path(root)), root=str(root),
                       read_only=True)
        try:
            record = journal.standing(db, root)
        finally:
            db.close()
        if record is None:
            return False
        print(file=sys.stderr)
        for line in journal.statement(record, root):
            print(line, file=sys.stderr)
        sys.stderr.flush()
        return True
    except Exception:
        return False


def main():
    """pkm's command line.

    A Ctrl-C between a transaction's record and its commit ends the command
    with the record's own lines on stderr: what was stopped, what state it
    left, and the commands that end it (pkm/journal.py), in place of a Python
    traceback. A Ctrl-C during the hook recorder's walk (pkm.hookrecord.WalkInterrupted)
    ends the command with one line on stderr saying what state the install
    was left in and the command that finishes it, in place of a Python
    traceback. The interrupt then ends the process as before: a plain
    KeyboardInterrupt reaches the interpreter, which runs its exit handlers
    and ends by SIGINT, so a shell or script running pkm sees the interrupt it
    sent. A Ctrl-C at any other moment, at a question for example, ends with
    one line and no traceback."""
    try:
        _main()
    except WalkInterrupted as stop:
        try:
            if not _say_what_the_interrupt_left():
                print(f"pkm: {stop.line} {_unfinished_advice(stop.name, '')}",
                      file=sys.stderr, flush=True)
        finally:
            sys.excepthook = _interrupt_already_reported
        raise KeyboardInterrupt from None
    except KeyboardInterrupt:
        if not _say_what_the_interrupt_left():
            print("\npkm: stopped. What it had finished before stays as it is.",
                  file=sys.stderr, flush=True)
        sys.excepthook = _interrupt_already_reported
        raise


def _interrupt_already_reported(exc_type, exc, tb):
    """sys.excepthook once main() has printed the interrupt's own line."""
    if issubclass(exc_type, KeyboardInterrupt):
        return
    sys.__excepthook__(exc_type, exc, tb)


def _main():
    parser = build_parser()
    args = parse_command_line(parser)

    # Natural-language aliases — pkm's "Natural-language CLI" positioning
    # (README.md:39) accepts what users naturally type. Each alias resolves
    # to its canonical command name before dispatch so the if/elif chain
    # below stays single-name-per-operation.
    _COMMAND_ALIASES = {
        "sync": "update", "refresh": "update",
        "uninstall": "remove",
        "find": "search",
        "show": "info",
        "ls": "list",
        "contents": "files",
        "deps": "depends",
    }
    if args.command in _COMMAND_ALIASES:
        args.command = _COMMAND_ALIASES[args.command]

    # PKM-A28: set the process-wide prose verbosity ONCE from argv so every
    # command's wrapped-prose output (the module-level emit_* helpers) honors
    # -q/-v — not just the four commands that build their own Reporter. The
    # mutually-exclusive flags are validated at the parser layer.
    if getattr(args, "quiet", False):
        set_process_level(QUIET)
    elif getattr(args, "verbose", False):
        set_process_level(VERBOSE)
    else:
        set_process_level(NORMAL)

    if not args.command:
        parser.print_help()
        return

    # What was asked, as typed: a transaction's record carries it, so a later
    # command can say which command was stopped (pkm/journal.py).
    journal.set_command(sys.argv[1:], args.command)
    # An upgrade first has to distinguish a restart from a typed --yes.
    if args.command != "upgrade":
        set_unowned_files_question(_unowned_files_question(args))

    # The install root is resolved BEFORE anything else looks at a path: the
    # root gate below, the database open, the lock, the repository cache and
    # every handler all ask install_root() for where they are working, so it
    # has to be true by this line or some of them would answer for the running
    # system and some for the target — the half-application this option exists
    # to make impossible.
    if getattr(args, "staging_dir", None):
        staging = Path(args.staging_dir)
        if not staging.is_absolute() or not staging.is_dir():
            print(
                f"pkm: --staging-dir {args.staging_dir} is not the absolute "
                f"path of a directory that exists. Nothing was changed.",
                file=sys.stderr,
            )
            sys.exit(2)
        set_staging_dir(staging)
    if getattr(args, "root", None):
        root = Path(args.root)
        if not root.is_absolute():
            print(
                f"pkm: --root {args.root} is not an absolute path. The install "
                f"root has to be unambiguous, because every path pkm writes is "
                f"resolved against it.",
                file=sys.stderr,
            )
            sys.exit(2)
        if not root.is_dir():
            print(
                f"pkm: --root {root} is not a directory that exists. pkm will "
                f"create its own state directories underneath an install root, "
                f"but it will not create the root itself — a typo would "
                f"otherwise silently become a new empty system.",
                file=sys.stderr,
            )
            sys.exit(2)
        set_install_root(root)
        refusal = refuse_unrooted_command(args.command, root)
        if refusal is not None:
            code, message = refusal
            print(message, file=sys.stderr)
            sys.exit(code)
        # Every path of pkm's own state under the root, proven to stay inside
        # it before anything is read or written there (rootpaths): a link in
        # the root's tree that leads one of them out refuses the command here,
        # before the lock is taken and the database is opened.
        try:
            rootpaths.its_state_stays_inside(root)
        except rootpaths.LeavesTheRoot as refused:
            print(f"pkm: {refused}", file=sys.stderr)
            sys.exit(1)

    # Root gate. The mutating commands modify the system (the pkm DB under
    # /var/lib/igos, the live filesystem, the repo cache, the lock) and need
    # root. Run as a normal user they would otherwise blow up further down
    # with a raw PermissionError traceback — precisely the scary, opaque
    # output the PRIME DIRECTIVE rejects. Advise the user plainly and exit.
    # geteuid is the pragmatic gate (pkm has no polkit/group path today).
    # EXEMPT a dry-run PREVIEW: it modifies nothing (read-only DB + cache, no
    # lock, plan-only), so it is meant to run unprivileged — the notifier's
    # top-bar click launches `pkm upgrade --all --dry-run` as the desktop user.
    # A named real mutation (no --dry-run) still refuses under non-root here.
    dry_run_preview = _is_dry_run_invocation(args)
    if (args.command in PKM_MUTATING_COMMANDS and os.geteuid() != 0
            and not dry_run_preview):
        print(
            f"pkm: '{args.command}' changes the system and must be run as root.",
            file=sys.stderr,
        )
        print(
            f"     Try:  sudo {' '.join(['pkm'] + sys.argv[1:])}",
            file=sys.stderr,
        )
        sys.exit(1)

    # Open the structured-trace sink for this pkm invocation. When the
    # caller (build pipeline -> pkg-functions.sh -> pkm import) has already
    # exported IGOS_TRACE_RUNID + IGOS_TRACE_START_TS, the sink inherits
    # those and the pkm trail joins the parent build trail by shared runid.
    # When pkm is invoked standalone on the installed system, a fresh runid
    # is generated and the trail is per-invocation.
    if _TRACE_AVAILABLE:
        try:
            _trace.init_package_trace(f"pkm-{args.command}", phase=args.command)
            _trace.trace_event(
                "pkm_invoke",
                subcommand=args.command,
                argv=sys.argv[1:],
                cwd=str(Path.cwd()),
                version=__version__,
            )
        except Exception:
            pass

    # B7/S-D 2: only the DB-init commands auto-create the SQLite file. Every
    # other command surfaces FileNotFoundError with a diagnostic message
    # rather than silently auto-creating an empty DB. Prime Directive:
    # transparency over convenience for state inspection.
    create_if_missing = creates_database(args.command, install_root())
    # A dry-run preview opens the DB read-only (immutable) too, so an
    # unprivileged preview against the root-owned pkm.db cannot write and any
    # accidental write attempt in a preview path fails closed rather than
    # mutating state.
    read_only = (args.command in PKM_READONLY_COMMANDS) or dry_run_preview
    # An explicit --db still wins: it is the narrower statement, and a caller
    # who names both is saying "this database, that root". With neither, the
    # path is the shipped one, because install_root() is "/".
    db_path = args.db if args.db else str(rootpaths.db_path(install_root()))
    def _open_database():
        # OPENED INSIDE THE LOCK, not before it. A read-only open is not a
        # cheap handle: it runs `PRAGMA table_info` to learn which columns this
        # database actually has, and that read can meet a page another pkm
        # process is rewriting. Measured on 2026-09-20 with a writer looping
        # beside 40 reads against a scratch root: with the lock taken AFTER the
        # open, one read in forty still died here with a traceback, at
        # database.py's column snapshot, while the handler itself was fully
        # protected. A lock acquired after the read has begun protects nothing,
        # so the caller below takes it first and calls this inside it.
        try:
            return PackageDB(db_path, root=str(install_root()),
                             create_if_missing=create_if_missing,
                             read_only=read_only)
        except FileNotFoundError as e:
            if _TRACE_AVAILABLE:
                try:
                    _trace.trace_event(
                        "pkm_db_open_failed",
                        subcommand=args.command, error=str(e),
                    )
                except Exception:
                    pass
            print(f"pkm: {e}", file=sys.stderr)
            sys.exit(2)
        except PermissionError as e:
            # Belt-and-suspenders for the read-only commands (the mutating set
            # is already gated above): a non-root user hitting a root-owned DB
            # gets a clean message, not a traceback.
            print(f"pkm: cannot access the package database: {e}", file=sys.stderr)
            print(
                f"     This usually needs root — try:  sudo "
                f"{' '.join(['pkm'] + sys.argv[1:])}",
                file=sys.stderr,
            )
            sys.exit(1)

    # PKM-A07: dispatch through a table and PROPAGATE the handler's exit code.
    # Several handlers (iso-prep, restart-services, refresh-baseline, cache,
    # hold/unhold/mark, autoremove) return a nonzero code on failure; calling
    # them as bare statements discarded it, so a failed command exited 0 and a
    # pipeline gating on e.g. `pkm iso-prep` saw success while the chroot was
    # left "in a partial state". A handler that returns None/0 still exits 0.
    _dispatch = {
        "install": cmd_install,
        "install-helper": cmd_install_helper,
        "remove": cmd_remove,
        "reinstall": cmd_reinstall,
        "update": cmd_update,
        "upgrade": cmd_upgrade,
        "list": cmd_list,
        "search": cmd_search,
        "info": cmd_info,
        "files": cmd_files,
        "provides": cmd_provides,
        "verify": cmd_verify,
        "depends": cmd_depends,
        "history": cmd_history,
        "import": cmd_import,
        "hook-baseline": cmd_hook_baseline,
        "record-hook-changes": cmd_record_hook_changes,
        "refresh-baseline": cmd_refresh_baseline,
        "restart-services": cmd_restart_services,
        "hold": cmd_hold,
        "unhold": cmd_unhold,
        "mark": cmd_mark,
        "autoremove": cmd_autoremove,
        "iso-prep": cmd_iso_prep,
        "check-updates": cmd_check_updates,
        "cache": cmd_cache,
        "vacuum": cmd_vacuum,
    }
    with _pkm_command_lock(args.command, dry_run=dry_run_preview,
                           wait=getattr(args, "wait", None),
                           wait_timeout=getattr(args, "wait_timeout", None)):
        handler = _dispatch.get(args.command)
        if handler is None:
            emit_error(f"unknown command: {args.command}")
            sys.exit(2)
        handler = _after_saying_a_stopped_transaction(
            args.command, handler, dry_run_preview)
        if args.command in PKM_MUTATING_COMMANDS and not dry_run_preview:
            # Under the exclusive lock just taken: what a stopped pkm left
            # unpacked in this root's staging directory goes now, and is
            # said, before it can stand in the way of the next unpack.
            try:
                _left, _held = empty_the_staging_place(install_root())
            except rootpaths.LeavesTheRoot as refused:
                emit_error(str(refused))
                sys.exit(1)
            if _left:
                emit_info(
                    f"Removed what a stopped pkm had left unpacked in "
                    f"{rootpaths.staging_dir(install_root())}: "
                    f"{txn.human_size(_held)} in {_left} "
                    f"{'entry' if _left == 1 else 'entries'}.")
        if args.command in PKM_READONLY_COMMANDS:
            # The open is inside the guard as well as inside the lock: it is
            # a read of the database like any other and fails the same way.
            rc = run_read_handler(
                args.command,
                lambda _db, _args: _run_with_database(
                    _open_database, handler, _args),
                None, args)
        else:
            db = _open_database()
            try:
                # A TERM is held for the command's whole run, never its
                # default (pkm/stop.py command()).
                with stop.command():
                    rc = handler(db, args)
            except stop.Stopped as stopped:
                # A TERM stopped a transaction between packages (pkm/stop.py).
                rc = stop.report(stopped)
            except rootpaths.LeavesTheRoot as refused:
                # A path a handler proved before its first change (a removal,
                # a stopped install taken back out) leads out of the root.
                emit_error(str(refused))
                rc = 1
            finally:
                try:
                    _fold_the_log(db)
                finally:
                    db.close()
        if rc:
            sys.exit(rc)


def _fold_the_log(db):
    """At the end of every command that opened the database for writing: fold
    the write-ahead log into the database file (PackageDB.checkpoint_wal).

    SQLite folds the log on its own only when the LAST connection closes, and
    another process holding the database open keeps it from doing so; a
    reader that opens the database file without its log then reads the state
    before this command (measured on a build root 2026-10-13: 181 of 193
    packages just installed read as "not installed"). Folding here makes the
    file itself what this command committed, whoever else has it open.

    A fold another connection's read holds up, or one that cannot run, is
    reported in one line and changes nothing about the command's own result:
    its changes are committed either way, and the next command that writes
    folds them.
    """
    try:
        result = db.checkpoint_wal()
    except sqlite3.Error as e:
        emit_warn(
            f"the package database's write-ahead log was not folded into the "
            f"database file at the end of this command ({e}). Its changes are "
            f"committed; a reader that opens the database file without the "
            f"log sees them after the next pkm command that changes "
            f"something.")
        return
    if result is not None and result[0]:
        emit_warn(
            "the package database's write-ahead log was not folded into the "
            "database file at the end of this command: another process was "
            "reading the database. Its changes are committed; a reader that "
            "opens the database file without the log sees them after the "
            "next pkm command that changes something.")


# ------------------------------------------------------------------
# Command implementations
# ------------------------------------------------------------------

def _rollback_proprietary(db, pkg_name, reporter):
    """Remove a half-installed proprietary package after a declined EULA or a
    helper failure, so `[installed]` never shows <app> without the real app."""
    try:
        # No pre-remove hook: this undoes an install that never completed
        # (declined EULA, failed helper). The package's payload was never
        # in service, so there is nothing for a hook to stop, unload or
        # clean up — and the hook itself may be half-deployed.
        PackageRemover(db).remove(pkg_name, force=True, reporter=reporter,
                                  run_pre_remove_hook=False)
    except Exception as e:  # rollback is best-effort; surface but don't crash
        reporter.warn(f"could not fully roll back {pkg_name}: {e}")


# What the signed index has to say about an archive a person named, as three
# answers rather than a pair of booleans each site re-derives.
ARCHIVE_TRUST_MATCHES = "matches"            # the index vouches for THIS file
ARCHIVE_TRUST_CONTRADICTED = "contradicted"  # the index has a hash and it differs
ARCHIVE_TRUST_UNVOUCHED = "unvouched"        # the index offers no hash to compare

# Every trust mode this build recognises, in one place. The gate permits only
# under one of these and refuses anything else, so the tuple is what fail-closed
# is measured against; a case holds it equal to the command line's own `choices`
# for both subcommands that carry --archive-trust, because a mode added there and
# not here would be refused on every archive.
ARCHIVE_TRUST_MODES = ("strict", "repo-only", "loose")

# The mode a person who named none is held to. Both paths that take an archive a
# person named read it from here, so a missing mode cannot mean two things.
ARCHIVE_TRUST_DEFAULT_MODE = "strict"

# The trust modes that require a match. Named rather than inferred, because a
# mode's requiring a match is a decision rather than something to read off its
# spelling — and the modes it leaves are not "everything else" but the rest of
# ARCHIVE_TRUST_MODES; see _explicit_archive_trust.
ARCHIVE_TRUST_MODES_REQUIRING_A_MATCH = ("strict", "repo-only")


def _archive_trust_mode(args):
    """The trust mode this command runs under, read in ONE place.

    `--archive-trust` is optional, so the attribute can be absent or present and
    unset, and every reader of it used to carry its own default: `pkm install`
    took `getattr(args, "archive_trust", "strict")`, which yields None when the
    attribute is there and carries nothing, while the local-archive upgrade path
    coerced the same expression with `or "strict"`. A mode of None therefore MEANT
    two different things depending on which path read it — refused on one,
    permitted on the other — off one command line (second-read finding c1,
    2026-09-30). One default, here, for every reader.

    Absent or None is a mode nobody named, and means ARCHIVE_TRUST_DEFAULT_MODE.
    Anything else is returned as it came, an empty string included: an empty
    string is not a missing mode but an unrecognised one, and an unrecognised mode
    is the gate's to refuse rather than this function's to read as the default.
    """
    mode = getattr(args, "archive_trust", None)
    return ARCHIVE_TRUST_DEFAULT_MODE if mode is None else mode


def _explicit_archive_trust(index_entry, archive_sha256, trust_mode):
    """H3, once: what an archive a PERSON named is held to (trust gate).

    Two paths let someone install a file they chose themselves — `pkm install
    --archive` and the local-archive upgrade candidate — and both hold it to the
    same gate: compare its sha256 with the signed index's entry, then apply the
    mode. Each carried its own copy of that, and the docstring of the second said
    so in words ("the trust gate `pkm install --archive` applies, same modes,
    same words"). Two implementations of one trust gate drift apart silently, and
    a mode added to or tightened in one would leave the other weaker with nothing
    saying so (second-read finding, 2026-09-30) — the same shape as the
    cached-archive rule above, and the sibling of it.

    Returns `(standing, permitted)`. The standing is one of the three constants
    above and is what the caller's own sentence is chosen from; `permitted` is
    whether the mode lets the install go on.

    It DECIDES and does not report, for the same reason as the rule above: the
    two paths do not say the same words — one refuses a package inside a
    multi-package transaction and carries on, the other stops the command and
    says "Nothing was changed" — and one of them names both hashes when they
    disagree while the other prints one warning line. Those differences are the
    sites', and they stay there.

    IT FAILS CLOSED. Only a mode in ARCHIVE_TRUST_MODES can permit anything; a
    mode this build does not recognise — None, an empty string, "STRICT", a
    fourth mode added to the command line and not to this rule — is refused
    whatever the index says of the file. A trust gate that permits what it cannot
    interpret is fail-open in the one direction that matters, which is what may be
    installed. Until 2026-09-30 it permitted under any mode that was neither
    "strict" nor "repo-only", match or no match, which is what both of its copies
    had always done; nothing reachable exercised it, because the command line
    admits only the three modes and both call sites now take a missing one
    through `_archive_trust_mode`, and it is closed here rather than left latent.
    The standing still travels with the refusal, so a caller can say what the
    index thought of the file as well as that the mode was not honoured.
    """
    expected = (index_entry or {}).get("sha256")
    if expected and expected == archive_sha256:
        standing = ARCHIVE_TRUST_MATCHES
    elif expected:
        standing = ARCHIVE_TRUST_CONTRADICTED
    else:
        standing = ARCHIVE_TRUST_UNVOUCHED
    if trust_mode not in ARCHIVE_TRUST_MODES:
        return standing, False
    permitted = (standing == ARCHIVE_TRUST_MATCHES
                 or trust_mode not in ARCHIVE_TRUST_MODES_REQUIRING_A_MATCH)
    return standing, permitted


def _trusted_cached_archive(archive, index_entry):
    """S5-1, once: what a cached archive may be trusted as (security-review
    2026-07-01).

    A cached archive is trusted ONLY when its sha256 equals the one the signed
    index carries for that package. Returns `(archive, expected_sha256)` when it
    is — the caller hands that sha256 to `install()`, whose install-time re-hash
    then guards the file against a swap between this check and the extraction —
    and None when it is not, which is the caller's signal to fetch the verified
    package instead. An archive the index does not list, or lists with another
    hash, is never used.

    ONE function because the rule had grown three copies — the helper-install
    lay-down step, `pkm install` and `pkm reinstall` — each reading the index,
    comparing the hash and threading it onward. Three implementations of one
    security rule drift apart silently, and a tightening applied to two of them
    would leave the third weaker with nothing saying so (second-read finding,
    2026-09-30). The three paths differ only in how the archive reaches them,
    which is what this takes as its argument.

    It DECIDES and does not report: each call site keeps the sentence its own
    person reads, because those sentences are deliberately not identical — only
    `pkm install`, where a person can have named an archive themselves, names the
    deliberate-local-install command, and that advice must not spread to a
    proprietary download helper's path where there is nothing for it to mean.

    The file is hashed only once the index has offered a hash to compare it
    against, so an unlisted archive costs no read.
    """
    if not archive:
        return None
    expected = (index_entry or {}).get("sha256")
    if expected and expected == _sha256(str(archive)):
        return archive, expected
    return None


def _proprietary_install(db, installer, repo, reporter, pkg_name, payload_license,
                         replace=False, target_version=None):
    """pkm 2b items 1+3 — unified `pkm install <app>` for a proprietary-download
    package (one whose .PKGINFO carries payload_license).

    Flow: the continue-prompt (the pause) → install the package infra
    (igos-install-<app>) → run its helper, which downloads the real app, runs
    the vendor "I ACCEPT" EULA, and merges the footprint into ONE honest <app>
    DB entry. A declined EULA (or a helper failure) rolls the package back. Never
    auto-accepts a EULA non-interactively (security-first + PRIME DIRECTIVE).

    replace=True is used by reinstall and a verified vendor upgrade: it skips the
    "already installed" refusal so the helper RE-RUNS and re-fetches the
    proprietary payload. The stub infra is already present (existing row), so
    `laid_down` stays False and only the helper re-download happens.

    Returns what happened, for the caller's exit status: "ok" (the payload is
    present, or was already), "declined" (the person said no — a choice, not
    an error; the command still exits 0), or "failed" (the download, the
    package or the helper failed — the command must exit non-zero). The
    released code returned nothing, so a helper that aborted after depositing
    thousands of untracked files ended a `pkm install` that exited 0
    (measured on the reference laptop 2026-09-02): the terminal the Welcomer
    had opened printed "Installation finished successfully" over an error.
    """
    # The helper package ships in the default install set, so a DB row for
    # <app> is normally already present — that means the HELPER is there, not
    # the app. Refuse as "already installed" ONLY when the real app footprint
    # exists (payload_installed); otherwise this is the expected "helper present,
    # app not yet downloaded" state and we proceed to run the download. On the
    # reinstall path (replace=True) the refusal is skipped — re-fetching the
    # payload IS the requested operation.
    existing = db.get_installed(pkg_name)
    if _stopped_install_record(db, pkg_name):
        existing = None
    if (not replace and existing and not existing.get("superseded_by")
            and helper_payload_present(pkg_name)):
        reporter.info(
            f"{pkg_name} is already installed. Use `pkm reinstall {pkg_name}` "
            f"to replace."
        )
        return "ok"

    # Non-interactive runs are refused unless this machine ALREADY holds an
    # acceptance record for the package. The property being protected is that
    # pkm never accepts a vendor license on the user's behalf — and a recorded
    # acceptance is the user having accepted it here, which is why consulting
    # the record does not weaken the rule. A machine with no record is refused
    # exactly as before.
    #
    # Refusing regardless of the record had a cost that was not obvious: the
    # only remaining way to update an already-accepted payload without a human
    # present was to run the install helper directly, and a direct helper run
    # is precisely the path pkm cannot ingest — the payload lands on disk while
    # the database goes on describing the previous one. The strict-looking gate
    # was pushing every unattended update onto the one road that breaks
    # `pkm verify`.
    interactive = sys.stdin.isatty()
    already_accepted = acceptance_record_exists(pkg_name)
    if not interactive and not already_accepted:
        reporter.error(
            f"'{pkg_name}' downloads proprietary software that requires accepting "
            f"a vendor EULA ({payload_license}); pkm will not accept a license on "
            f"your behalf non-interactively, and this machine holds no acceptance "
            f"record for it. Run this in an interactive terminal."
        )
        sys.exit(1)

    # The pause (operator-authored). The helper runs the actual "I ACCEPT" EULA;
    # this is the discoverability gate that warns before any download.
    print()
    reporter.info(
        f"Installing the {pkg_name} package will download proprietary software "
        f"that may require the acceptance of a vendor EULA (End User License "
        f"Agreement)."
    )
    reporter.info(f"Vendor license: {payload_license}")
    if interactive:
        try:
            reply = input("  Continue? [y/N] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            reply = ""
        if reply not in ("y", "yes"):
            reporter.info("Installation cancelled.")
            return "declined"
    else:
        # Reached only with an acceptance record in hand. The pause exists to
        # warn a human before a proprietary download; with nobody at the
        # terminal there is nobody to warn, so it is stated and the run
        # proceeds. The helper still consults its OWN acceptance record and
        # still prompts if it finds none — reading end-of-file there makes it
        # exit as a decline, which pkm reports as a clean cancellation.
        reporter.info(
            f"No terminal attached; proceeding on the acceptance record this "
            f"machine already holds for {pkg_name}."
        )

    # 1. Ensure the package infra (igos-install-<app> + keyring + the <app> DB
    #    entry) is present. It ships in the default install set, so on a normal
    #    system this is already done — only lay it down if the row is missing.
    #    `laid_down` tracks whether WE installed it this invocation, so a later
    #    decline/failure rolls back only what we added (never the pre-shipped
    #    base helper).
    laid_down = not existing
    if laid_down:
        archive = installer._find_archive(pkg_name)
        expected_sha = None
        refused = None
        if archive:
            # S5-1: the rule is _trusted_cached_archive above, the one copy all
            # three cached-archive paths now apply. This path passes
            # archive_path explicitly, so install()'s implicit-resolution
            # backstop does not fire here — which is why the gate has to be
            # applied before the call rather than relied upon inside it. Without
            # it a cached archive the index does not list, or lists with another
            # sha256, was installed as root with no expected hash.
            _rp = repo.get_package(pkg_name)
            _trusted = _trusted_cached_archive(archive, _rp)
            if _trusted:
                archive, expected_sha = _trusted
                reporter.verify(
                    f"cached archive {archive.name} matches the signed index ✓")
            else:
                if _rp and _rp.get("sha256"):
                    reporter.warn(
                        f"cached archive {archive.name} does not match the "
                        f"signed index for {pkg_name} — fetching the verified package")
                else:
                    reporter.warn(
                        f"cached archive {archive.name} for {pkg_name} is not "
                        f"in the signed index — fetching the verified package")
                refused, archive = archive, None
        if not archive:
            repo_pkg = repo.get_package(pkg_name)
            if not repo_pkg:
                if refused is None:
                    reporter.error(
                        f"'{pkg_name}' is not available locally or from any "
                        f"configured repository."
                    )
                else:
                    reporter.error(
                        f"'{pkg_name}' is not available from any configured "
                        f"repository, and the cached archive {refused.name} "
                        f"cannot be verified without it. Nothing was installed."
                    )
                return "failed"
            dl_ok, dl_result = repo.download_package(pkg_name, reporter=reporter)
            if not dl_ok:
                reporter.error(str(dl_result))
                return "failed"
            archive = dl_result
            expected_sha = repo_pkg.get("sha256")
        inst_ok, inst_msg = installer.install(
            pkg_name, archive_path=archive, expected_sha256=expected_sha,
            reporter=reporter,
        )
        if not inst_ok:
            reporter.error(f"installing {pkg_name}: {inst_msg}")
            next_step = _failed_install_next_step(
                db, pkg_name, inst_ok, inst_msg, f"sudo pkm install {pkg_name}")
            if next_step:
                print(next_step, file=sys.stderr)
            return "failed"

    # 2. Run the helper — downloads the real app + its own "I ACCEPT" EULA and
    #    records the footprint manifest (which is what makes payload_installed
    #    true, i.e. [installed] honest).
    helper = installer._find_helper(pkg_name)
    if not helper:
        reporter.error(
            f"'{pkg_name}' installed but ships no install helper "
            f"(igos-install-{pkg_name}); cannot complete the download."
        )
        if laid_down:
            _rollback_proprietary(db, pkg_name, reporter)
        return "failed"
    if target_version is None:
        ok, msg, declined = installer._run_helper(pkg_name, helper)
    else:
        ok, msg, declined = installer._run_helper(
            pkg_name, helper, target_version=target_version)
    if ok:
        reporter.info(msg)
        return "ok"

    # 3. Declined or failed. Roll back only if WE laid the package down; a
    #    pre-shipped helper stays (the app footprint was never recorded, so
    #    [installed] already reads honestly as not-installed).
    if laid_down:
        _rollback_proprietary(db, pkg_name, reporter)
        suffix = f"; rolled back {pkg_name}."
    else:
        suffix = "."
    if declined:
        reporter.info(f"Installation cancelled ({msg}){suffix}")
        return "declined"
    reporter.error(f"{msg}{suffix}")
    return "failed"


def _continue_into_payload_if_helper(db, installer, repo, reporter, name):
    """After a package is deployed, enter its payload flow if it is a helper.

    WHY THIS IS ASKED TWICE. Routing to the proprietary-payload flow tests
    is_download_helper(), which is the ON-DISK presence of
    /usr/bin/igos-install-<name>. On a first install from the repository that
    binary is not there when the routing decision is first made — it arrives
    INSIDE the archive the transaction is about to deploy. So the transaction
    laid the helper down, reported success, and stopped with the actual
    application absent, while the application's own launcher advised running
    the very command that had just claimed success. `pkm install steam` ended
    exactly there.

    The decision is therefore re-asked AFTER deployment, when the on-disk
    signal finally exists, and the payload flow is entered in the SAME
    invocation. The two-step alternative — stop and print the next command —
    leaves a transaction reporting success with the payload missing, which is
    the silent-failure shape rather than a verified one.

    No-op for a package that is not a helper, and for one whose payload is
    already installed. Returns _proprietary_install's outcome ("ok",
    "declined" or "failed"); "ok" for the no-op.
    """
    if not helper_is_present(name) or helper_payload_present(name):
        return "ok"
    rp = repo.get_package(name)
    payload_license = (rp or {}).get("payload_license") or \
        "a proprietary vendor license (shown during install)"
    reporter.blank()
    reporter.info(
        f"{name} installs its application by download. Continuing into that "
        f"step now — the package just deployed is the installer for it, not "
        f"the application."
    )
    return _proprietary_install(
        db, installer, repo, reporter, name, payload_license)


def _name_header_mode(args):
    """What an archive whose filename and sealed header disagree does to this
    install: 'report' (name both, install the header's build) only for a local
    archive installed deliberately with --archive-trust loose; 'refuse' for
    everything else, strict and repo-only included."""
    if getattr(args, "archive", None) and _archive_trust_mode(args) == "loose":
        return "report"
    return "refuse"


def _restore_point_recovery(capture, *, previous_build=False, reverts=""):
    """The one recovery sentence a transaction's restore point offers.
    ``reverts`` names what else restoring it would undo ("returns ..."); both
    forms say it of the restore: of the named point, or of the capture the
    person finds when no id was returned."""
    points = getattr(capture, "restore_points", ())
    if points:
        return ("Recover from Chronicle restore point " + ", ".join(points)
                + (f", which also {reverts}" if reverts else "") + ".")
    return ("No restore-point id was returned for this transaction. "
            "Inspect `chronicle list restore-point` for a matching capture"
            + (f" (restoring it also {reverts})" if reverts else "") + ", "
            + ("or reinstall a verified archive of the previous build."
               if previous_build else "or retry with a verified archive."))


def _failed_install_message(name, message, capture, *, removed=None,
                            restored=False, unfinished=None):
    """Describe recovery only after the install and rollback outcomes are known.

    An upgrade that removed the package and could not put it back gets its
    recovery from _absent_after_upgrade once the whole transaction has ended,
    because the restore point it names also reverts the transaction's other
    packages, and those are known only then."""
    if removed or unfinished:
        message = message.replace("Nothing was changed.", "").strip()
    if unfinished and not is_unfinished_install(unfinished):
        # It landed, and its own step wrote why it is degraded: the finish
        # advice is the whole next step. A row that still carries the mark
        # install() wrote before its first file stopped short of its end, as
        # a failed install that left no row did: its recovery is named below.
        return message
    if restored:
        return (f"{name} {txn.format_vr(removed)} was removed and restored "
                f"from the rollback cache. {message}")
    if removed:
        return (f"{name} {txn.format_vr(removed)} was removed before this "
                f"install attempt. {message}")
    if "Nothing was changed." in message:
        # install() refused before it wrote anything and says so; its message
        # is the whole outcome, and there is nothing to recover.
        return message
    # install() does not report whether a failed attempt wrote target files.
    # Name the available recovery without claiming that any write occurred.
    return (f"{message} Recovery if this attempt changed files: "
            f"{_restore_point_recovery(capture)}")


def _absent_after_upgrade(absent, capture, returned, installed):
    """The one recovery sentence for the packages an upgrade removed and could
    not put back, composed once the transaction has ended.

    The restore point taken before the transaction covers the installed files
    of every package it named and pkm.db (pretxn.transaction_footprint), so
    restoring it also returns every other package this transaction upgraded
    to its previous build (``returned``: "<name> from <new> to <old>") and
    removes the record of every package it installed as a new dependency
    (``installed``). Both are named, so nobody restores it without knowing.
    The point holds none of a new dependency's files (a package not installed
    before the transaction contributes none to its footprint), so a restore
    leaves them in place, and the sentence says so."""
    def listed(items):
        return (items[0] if len(items) == 1
                else ", ".join(items[:-1]) + " and " + items[-1])
    clauses = []
    if returned:
        clauses.append(f"returns {listed(returned)} (upgraded by this transaction)")
    if installed:
        clauses.append(f"removes the record of {listed(installed)} "
                       f"(installed by this transaction), whose files stay")
    reverts = " and ".join(clauses)
    names = [p["name"] for p in absent]
    return (f"{listed(names)} {'is' if len(names) == 1 else 'are'} not "
            f"installed. "
            + _restore_point_recovery(capture, previous_build=True,
                                      reverts=reverts))


def _releases_held_archives(command):
    """The private copy of an archive named with --archive
    (hold_named_archive) lives as long as the command that made it, however
    the command ends."""
    @functools.wraps(command)
    def run(db, args):
        try:
            return command(db, args)
        finally:
            release_held_archives()
    return run


@_releases_held_archives
def cmd_install(db, args):
    installer = package_installer(db)
    repo = repo_manager()
    reporter = Reporter.from_args(args)

    if args.archive and len(args.packages) > 1:
        reporter.error(
            f"--archive {args.archive} cannot be used with multiple "
            f"packages ({', '.join(args.packages)}). The archive is a "
            f"single-package artifact. Run separately per package, or omit "
            f"--archive to fetch all packages from the repo."
        )
        sys.exit(1)

    _only_the_install_approved(db, repo, args.packages)

    # Chronicle: pre-transaction restore point. Fires before the per-package
    # loop mutates the live filesystem, so a registered backup engine can
    # capture the current bytes of exactly this transaction's footprint first.
    # No-op when no handler is installed (see pkm/pretxn.py); a handler failure
    # is loud but never blocks the install.
    from . import pretxn
    _pretxn_result = None
    if not args.archive:
        pretxn.run_pre_transaction_hook(
            db, "install", args.packages,
            reason=f"pre-transaction install: {', '.join(args.packages)}",
            reporter=reporter,
            handler_dir=pretxn.handler_directory(install_root()),
        )

    # 3.0-F28: names successfully installed in THIS transaction, so a single
    # loud reboot banner can be aggregated + printed once at the end (rather
    # than one advisory lost per-package in the install scroll).
    installed_this_txn = []

    # Packages this transaction REFUSED, as (name, reason). A refusal used to
    # print its error and `continue`, leaving nothing behind: the command then
    # reached its end with an empty transaction and exited 0, so a caller — a
    # script, a build step, a person reading $? — was told the install had
    # succeeded while the package was not installed. An error message that the
    # exit code contradicts is a silent failure with extra steps.
    refused_this_txn = []

    for pkg_name in args.packages:
        archive = args.archive if len(args.packages) == 1 else None

        # pkm 2b: proprietary-download detection. A package whose repo index /
        # .PKGINFO carries payload_license (vscode/chrome/...) is routed through
        # the unified continue-prompt + helper flow instead of a bare archive
        # install. An explicit --archive install falls through to the normal
        # path (the helper can still be run via the package's own infra).
        if not archive:
            try:
                _rp = repo.get_package(pkg_name)
            except OSError as exc:
                _say_the_index_could_not_be_read(
                    exc, f"Could not check whether {pkg_name} is available.")
                sys.exit(1)
            _payload_license = (_rp or {}).get("payload_license")
            # Offline-reliable routing: repo.get_package() only sees a synced
            # repo index (/var/cache/pkm/db), which a clean ISO install does
            # NOT have — so the index-only check above missed helper packages
            # whose stub ships in the base set, and `pkm install <app>` fell
            # through to the generic installer and no-op'd "already installed"
            # on the stub row (the GBC003.2 .241 finding). The signed helper
            # package is on disk regardless of network/index, so its on-disk
            # marker (igos-install-<app>) routes correctly offline. The real
            # per-vendor EULA is still shown by the helper's own "I ACCEPT"
            # gate; a generic label keeps the pre-download consent pause intact
            # when the index isn't present to supply the precise license name.
            if not _payload_license and helper_is_present(pkg_name):
                _payload_license = "a proprietary vendor license (shown during install)"
            if _payload_license:
                # A proprietary-download package installs by running the
                # vendor's own installer against the running system: it
                # downloads a payload, shows the vendor's license gate to a
                # person at this machine's keyboard, and records the
                # acceptance here. None of that is something pkm can perform
                # on behalf of another root, and doing the pkm-package half
                # while skipping the payload half is precisely the
                # half-application the install root refuses.
                if str(install_root()) != "/":
                    reporter.error(
                        f"{pkg_name} is a proprietary-download package: it is "
                        f"installed by running the vendor's own installer on "
                        f"this machine, with a person accepting the vendor's "
                        f"license. That cannot be done for the install root "
                        f"{install_root()}. Nothing was changed."
                    )
                    return 1
                if _proprietary_install(
                        db, installer, repo, reporter, pkg_name,
                        _payload_license) == "failed":
                    sys.exit(1)
                continue

        # A package whose own post-install hook could not run inside this
        # root is refused BEFORE anything is acquired or deployed. pkm runs
        # that hook under chroot(root), and the shipped code treats a hook it
        # cannot execute as a non-fatal warning — right for Forge, whose
        # pipeline has already bind-mounted /dev, /proc and /sys into a fully
        # populated target, and wrong for a bare directory, where it means the
        # install reports success with the package's own post-install step
        # never having happened.
        _hook_refusal = refuse_unrunnable_package_hook(pkg_name, install_root())
        if _hook_refusal is not None:
            _code, _message = _hook_refusal
            reporter.error(_message)
            return _code

        # ALREADY-INSTALLED ROUTING, BY RELEASE (before any acquisition).
        #
        # `pkm install <installed-pkg>` used to answer "already installed, use
        # reinstall" — true, and the line that invited a silent downgrade,
        # because it never said which side was newer. Reinstalling a package
        # whose installed build is AHEAD of the mirror moves it backwards, and
        # the advice gave no way to know that.
        #
        # Now the two releases are compared and named: installed-newer states
        # it and stops, index-newer routes to the upgrade path, identical says
        # so. No branch here replaces anything — `pkm install` still never
        # overwrites an installed package.
        # The package whose install stopped before its commit is not
        # installed, though its row stands (pkm/journal.py stopped_install):
        # the same install goes on below and finishes it.
        _already = db.get_installed(pkg_name)
        if (_already and not _already.get("superseded_by") and not archive
                and pkg_name != journal.stopped_install(db, install_root())):
            _state, _msg = txn.installed_side(
                pkg_name, _already, repo.get_package(pkg_name)
            )
            if _state == "index-newer":
                reporter.info(_msg)
                reporter.info(
                    f"Run `pkm upgrade {pkg_name}` to install it. Nothing was "
                    f"changed."
                )
                continue
            if _state in ("installed-newer", "same", "unknown"):
                reporter.info(_msg)
                continue

        # Try local archive first
        held = None
        if archive:
            trust_mode = _archive_trust_mode(args)

            # The file is opened ONCE and held (hold_named_archive): the hash
            # the trust gate compares, every check below and install() itself
            # read the private copy, never the path again.
            try:
                held = hold_named_archive(archive, root=install_root())
            except NamedArchiveRefused as e:
                reporter.error(str(e))
                sys.exit(1)
            archive_sha = held.sha256

            reporter.step("Archive", str(archive))
            reporter.step("SHA256", archive_sha)

            # Cross-check against repo index
            repo_pkg = None
            _index_read_failed = False
            try:
                repo_pkg = repo.get_package(pkg_name)
            except OSError as e:
                # The ONE failure that genuinely means "there is no entry to
                # compare this archive against": the index cache could not be
                # read. RepoManager.get_package() loads the cached indexes off
                # disk and already handles a rejected or corrupt one itself, so
                # what can still reach here is the filesystem refusing the
                # read. Say so — an unreadable index is not the same fact as a
                # package the index has never heard of — and carry on to the
                # trust gate below, which refuses under strict and repo-only.
                reporter.error(
                    f"the repository index could not be read "
                    f"({type(e).__name__}: {e}); {pkg_name} cannot be checked "
                    f"against it"
                )
                repo_pkg = None
                _index_read_failed = True
            # H3: the gate is _explicit_archive_trust above, the one copy both
            # person-named-archive paths apply; only the sentences below are
            # this path's own.
            _standing, _permitted = _explicit_archive_trust(
                repo_pkg, archive_sha, trust_mode)
            repo_match = _standing == ARCHIVE_TRUST_MATCHES
            if repo_match:
                reporter.verify(
                    f"sha256 matches repository index for {pkg_name} "
                    f"{repo_pkg.get('version','?')} ✓"
                )
            # NOTHING ELSE IS CAUGHT HERE. This used to be a bare
            # `except Exception: repo_pkg = None`, which renamed every error
            # as "no index entry". Measured 2026-09-19: a TypeError raised
            # inside the lookup became an absent entry, so the archive was
            # refused with the "archive SHA256 does not match repository
            # index!" line and both sha256 values GONE and no error reported
            # anywhere. An error that reports itself as an ordinary absence is
            # a silent failure; the error now travels with its own message.

            if _standing == ARCHIVE_TRUST_CONTRADICTED:
                reporter.error("archive SHA256 does not match repository index!")
                reporter.info(f"    archive: {archive_sha}")
                reporter.info(f"    repo:    {repo_pkg['sha256']}")

            # Trust gate (H3): the decision is the rule's; the words and what a
            # refusal does to the rest of this transaction are this path's.
            if not _permitted:
                if _index_read_failed:
                    _refusal_reason = "the repository index could not be read"
                elif _standing == ARCHIVE_TRUST_CONTRADICTED:
                    _refusal_reason = "the archive's SHA256 does not match the repository index"
                elif repo_pkg is None:
                    _refusal_reason = "the repository index does not list this package"
                else:
                    _refusal_reason = "the repository index provides no SHA256 for this package"
                if trust_mode not in ARCHIVE_TRUST_MODES:
                    # Not strict's sentence: the mode itself is the refusal, and
                    # naming a mode the person did not ask for would misreport
                    # why the archive was refused.
                    reporter.error(
                        f"--archive-trust={trust_mode!r} is not a trust mode "
                        f"this build recognises "
                        f"({', '.join(ARCHIVE_TRUST_MODES)}); the archive is "
                        f"refused."
                    )
                    refused_this_txn.append((
                        pkg_name,
                        f"the archive's trust mode {trust_mode!r} is not one "
                        f"this build recognises",
                    ))
                elif trust_mode == "repo-only":
                    reporter.error(
                        "--archive-trust=repo-only requires archive SHA256 to "
                        "match the repository index. Use --archive-trust=loose "
                        "to override."
                    )
                    refused_this_txn.append((
                        pkg_name,
                        f"{_refusal_reason} (--archive-trust=repo-only)",
                    ))
                else:
                    reporter.error(
                        "--archive-trust=strict requires SHA256 match against "
                        "repository index. Use --archive-trust=loose to override."
                    )
                    refused_this_txn.append((
                        pkg_name,
                        f"{_refusal_reason} (--archive-trust=strict)",
                    ))
                continue
            if trust_mode == "loose":
                reporter.warn(
                    "--archive-trust=loose — skipping repo verification. "
                    "Verify SHA256 independently before trusting this archive."
                )

        if archive:
            _, refusal = archive_preflight(
                pkg_name, held.path, expected_sha256=archive_sha,
                name_header_mismatch=_name_header_mode(args),
                named_on_command_line=True, root=install_root(), check_payload=True)
            if refusal:
                reporter.error(refusal)
                refused_this_txn.append((pkg_name, refusal))
                continue
            _pretxn_result = pretxn.run_pre_transaction_hook(
                db, "install", args.packages,
                reason=f"pre-transaction install: {', '.join(args.packages)}",
                reporter=reporter,
                handler_dir=pretxn.handler_directory(install_root()))

        # S5-1 (security-review 2026-07-01): a bare `pkm install <name>` may
        # resolve a cached archive in ARCHIVE_DIR. Trust it ONLY when its sha256
        # matches the signed repo index — the same gate the --archive path applies
        # — and thread that reference into install() so the integrity check fires.
        # A stale/unverifiable cache is deliberately LEFT UNSET here: install() is
        # then called with archive_path=None, its S5-1 backstop refuses to extract
        # the unverified local file, and the fetch-from-repo fallback below routes
        # on that refusal to pull the verified package instead. Never install an
        # unverified local cache.
        if not archive:
            _local = installer._find_archive(pkg_name)
            if _local:
                # S5-1: _trusted_cached_archive above is the rule; only the
                # sentences below are this path's own.
                _rp = repo.get_package(pkg_name)
                _trusted = _trusted_cached_archive(_local, _rp)
                if _trusted:
                    archive, archive_sha = str(_trusted[0]), _trusted[1]
                    reporter.verify(
                        f"cached archive {_local.name} matches the signed index ✓")
                elif _rp and _rp.get("sha256"):
                    reporter.warn(
                        f"cached archive {_local.name} does not match the signed "
                        f"index for {pkg_name} — fetching the verified package")
                else:
                    _cmd = deliberate_install_command(
                        pkg_name, _local, installer.root)
                    reporter.warn(
                        f"cached archive {_local.name} for {pkg_name} is not in the "
                        f"signed index — fetching the verified package (use "
                        f"`{_cmd}` to force a deliberate local install)")

        # L-021: pass the SHA256 we computed for --archive path through
        # to installer.install for the TOCTOU re-verification gate.
        # A filename that disagrees with its sealed header is refused, except
        # for a local archive installed deliberately under --archive-trust
        # loose, where it is named and the header's build is installed. The
        # refusal offers the loose-trust command only to a person who named
        # the archive here with --archive, never for a cached archive.
        stopped = journal.standing(db, install_root())
        resolve_stopped = (
            not args.archive and stopped is not None
            and stopped.get("operation") == journal.INSTALL
            and (stopped.get("package") != pkg_name or not archive)
            and _ends_the_stopped_transaction(args, "install", stopped))
        if resolve_stopped:
            # Resolve an unfinished dependency first. A stopped package
            # with no trusted local archive also needs the repository now.
            # Its unfinished row is not the result of a new install.
            ok, msg = False, ""
        else:
            # A cached or named archive is one package's write: a TERM during
            # it is held until it is whole (pkm/stop.py).
            for _ in stop.packages([pkg_name], verb="installed"):
                with stop.writing(pkg_name):
                    ok, msg = installer.install(
                        pkg_name, archive_path=(str(held.path) if held else archive),
                        expected_sha256=(archive_sha if archive else None),
                        reporter=reporter,
                        name_header_mismatch=_name_header_mode(args),
                        named_on_command_line=bool(getattr(args, "archive", None)),
                    )
                    if ok:
                        stop.done(pkg_name)
        if ok:
            # reporter already emitted the deploy file-list + completion line.
            installed_this_txn.append(pkg_name)
            # THE SECOND DOOR INTO THE SAME SILENT FAILURE. This path installs
            # from a verified cached archive rather than a fresh resolution,
            # and it reaches a completed install without passing through the
            # resolution block below — so a helper package installed from the
            # cache would deploy the helper, report success, and stop with the
            # payload absent, exactly as the repository path did. Fixed at the
            # mechanism, not at the one door where it was observed.
            if _continue_into_payload_if_helper(
                    db, installer, repo, reporter, pkg_name) == "failed":
                sys.exit(1)
            continue

        # It landed, and a critical post-install hook failed after it did: not
        # a missing archive, whatever the hook's output said ("not found" in a
        # hook's stderr would otherwise send this down the repository path to
        # install it again).
        if not resolve_stopped:
            record = _stopped_install_record(db, pkg_name)
            if record:
                reporter.error(msg)
                print(_stopped_install_message(record), file=sys.stderr)
                sys.exit(1)
            unfinished = _unfinished_install(db, pkg_name, ok)
            if args.archive and (unfinished or not db.get_installed(pkg_name)):
                msg = _failed_install_message(
                    pkg_name, msg, _pretxn_result, unfinished=unfinished)
            if unfinished:
                reporter.error(msg)
                reporter.error(
                    f"{pkg_name} is installed, but its install did not finish "
                    f"({unfinished}). {_unfinished_advice(pkg_name, unfinished)}")
                sys.exit(1)

        # No usable local archive — either none is cached, or a cached one was
        # unverifiable and install()'s S5-1 backstop refused it. Either way, fetch
        # the verified package from the repo.
        if (resolve_stopped or "No archive found" in msg or "not found" in msg.lower()
                or "no signed-index verification reference" in msg):
            reporter.info(f"Resolving '{pkg_name}'…")

            # Resolve dependencies
            dep_ok, deps = repo.resolve_dependencies(pkg_name, db)
            if not dep_ok:
                if not args.archive and not _rp:
                    _require_package_list(repo)
                reporter.error(str(deps))
                if resolve_stopped:
                    reporter.error("Nothing was changed. The install is still stopped.")
                sys.exit(1)

            # THE CONFIRMATION GATE — BEFORE ANY DOWNLOAD.
            #
            # `sudo pkm install steam` resolved a 40-package lib32 closure and
            # installed every one of it without asking anything. The
            # transaction was correct; the user was never given the chance to
            # see its size and decline. The gate fires whenever the resolution
            # goes BEYOND the package that was named — installing exactly what
            # was asked for needs no summary of itself.
            #
            # It prints the count, the download total, the installed total and
            # the full resolved name list, then asks. Default is YES: the gate
            # exists so nobody is surprised, not to make routine installs
            # adversarial. Headless states the acceptance rather than asking,
            # the same pattern the proprietary-payload pause already uses.
            _plan = txn.TransactionPlan(
                pkg_name,
                [(d, repo.get_package(d)) for d in deps],
                action="Install",
            )
            if _plan.beyond_requested:
                if not txn.confirm(
                    _plan, reporter,
                    assume_yes=getattr(args, "assume_yes", False),
                ):
                    sys.exit(1)
                reporter.blank()

            # The [N/M] counter on each completion line belongs to the
            # transaction, so it is opened here and closed after the loop.
            _subject_width = max(
                (len(f"{d} {txn.format_vr(repo.get_package(d))}") for d in deps),
                default=0,
            )
            reporter.begin_transaction(len(deps), name_width=_subject_width)

            # Q6 (O-025): free-disk preflight across the resolved-dep queue.
            from . import preflight
            REPO_PKG_CACHE = repo_pkg_cache()
            dep_sizes = []
            for d in deps:
                dpkg = repo.get_package(d)
                if dpkg:
                    dep_sizes.append(int(dpkg.get("size") or 0))
            if any(s > 0 for s in dep_sizes):
                required = preflight.estimate_required_space(dep_sizes)
                check = preflight.check_free_space(required, REPO_PKG_CACHE)
                if not check["ok"]:
                    reporter.error(
                        preflight.format_preflight_failure(check, REPO_PKG_CACHE)
                    )
                    sys.exit(1)

            for dep_name in stop.packages(deps, verb="installed"):
                dl_ok, dl_result = repo.download_package(
                    dep_name, reporter=reporter
                )
                if not dl_ok:
                    reporter.error(str(dl_result))
                    if resolve_stopped and dep_name == stopped["package"]:
                        reporter.error("Nothing was changed. The install is still stopped.")
                    sys.exit(1)

                # L-021: extract expected sha256 from repo index for the
                # installer-side TOCTOU re-verification gate.
                dep_pkg = repo.get_package(dep_name)
                dep_sha = dep_pkg.get("sha256") if dep_pkg else None
                if resolve_stopped and dep_name == stopped["package"] and not dep_sha:
                    reporter.error(
                        f"No signed index checksum for {dep_name}. "
                        "Nothing was changed. The install is still stopped.")
                    sys.exit(1)
                # Q9: the user-requested package is the install_reason=
                # 'manual' anchor; everything else in the resolved queue
                # is dep-resolution-pulled. autoremove later uses this to
                # distinguish "remove the package I asked for" from
                # "remove an orphan I never explicitly wanted".
                dep_reason = "manual" if dep_name == pkg_name else "dependency"
                with stop.writing(dep_name):
                    inst_ok, inst_msg = installer.install(
                        dep_name, archive_path=dl_result,
                        expected_sha256=dep_sha,
                        install_reason=dep_reason,
                        reporter=reporter,
                    )
                    if inst_ok:
                        stop.done(dep_name)
                if not inst_ok:
                    reporter.error(f"installing {dep_name}: {inst_msg}")
                    # The person asked for pkg_name; running that again
                    # resolves this dependency with the reason it had.
                    next_step = _failed_install_next_step(
                        db, dep_name, inst_ok, inst_msg,
                        f"sudo pkm install {pkg_name}")
                    if next_step:
                        print(next_step, file=sys.stderr)
                    sys.exit(1)
                installed_this_txn.append(dep_name)

            reporter.end_transaction()
            reporter.transaction_footer(
                count=len(deps), installed_bytes=_plan.installed_bytes,
            )

            # EVERY package the resolution installed, not only the one that
            # was asked for. The CUDA toolkit is a download-helper package and
            # a dependency of the CUDA inference engine: `pkm install
            # llama-cpp-cuda` deployed the toolkit's small installer package
            # as a dependency, recorded it as installed, and asked only the
            # engine whether it had a download step — so the toolkit's
            # download never ran, the license was never shown, /opt/cuda was
            # never created, and the engine could not start for want of the
            # CUDA libraries while the package database showed the toolkit
            # installed (the reference laptop, 2026-09-02). The queue is
            # walked in install order, so a helper lands its payload before
            # anything that was resolved after it.
            # A failed download step is reported when it happens and walks
            # on, so every helper in the queue gets its turn; the command
            # then exits non-zero, because a transaction whose payload is
            # missing did not succeed, whatever else landed.
            payload_failed = False
            for dep_name in deps:
                if _continue_into_payload_if_helper(
                        db, installer, repo, reporter, dep_name) == "failed":
                    payload_failed = True
            if payload_failed:
                sys.exit(1)
        else:
            reporter.error(msg)
            # An --archive install's next step is already in msg (above).
            next_step = None if args.archive else _failed_install_next_step(
                db, pkg_name, ok, msg, f"sudo pkm install {pkg_name}")
            if next_step:
                print(next_step, file=sys.stderr)
            sys.exit(1)

    # WHAT THE HOOKS SAID TWICE IN THIS TRANSACTION. A hook's NOTE output is
    # shown the first time it says something and folded afterwards, so this is
    # where the transaction states what it folded and how many times each
    # block was said. Nothing is printed when nothing repeated, which is the
    # ordinary single-package install.
    _note_folds = installer.note_fold_summary()
    if _note_folds:
        for _line in _note_folds.splitlines():
            reporter.info(_line)

    # 3.0-F28 / Q5: after the whole transaction, print ONE consolidated,
    # strongest-first "Next steps" block naming every just-installed package
    # that needs a reboot, a service restart, or a re-login before its payload
    # is active. This closes the silent-install PD failure — e.g. nvidia's
    # kernel modules land behind the nouveau blacklist and stay inactive until
    # reboot — and now also surfaces service-restart / desktop-relogin needs in
    # the same place rather than only reboot.
    _print_transaction_next_steps(db, installed_this_txn)

    # Refresh the update advisory so the notifier's top-bar count reflects what
    # this transaction just installed, not the last scheduled check (offline;
    # never fails the transaction).
    if installed_this_txn:
        refresh_available_updates_after_transaction(db)

    # A refused package means this command did not do what it was asked to do,
    # whatever else it managed. Say so once, name each one and why, and exit
    # non-zero — after the successful part of the transaction has reported
    # itself, so a mixed run still tells the person what DID install.
    if refused_this_txn:
        reporter.blank()
        reporter.error(
            f"{len(refused_this_txn)} requested package(s) were refused and "
            f"nothing was installed for them:"
        )
        for name, reason in refused_this_txn:
            reporter.info(f"    {name}: {reason}")
        sys.exit(1)


def cmd_install_helper(db, args):
    installer = package_installer(db)
    name = args.package

    # EULA install-helper hybrid-model resolution path (2026-05-28).
    # Names ending in `-eula` or living under EULA_HELPER_DIR resolve to
    # the EULA helper surface rather than the proprietary-userspace
    # download-helper surface. This lets the operator drive the EULA
    # flow directly for testing (`pkm install-helper nvidia-eula`)
    # without going through a full `pkm install nvidia` first.
    from .installer import EULA_HELPER_DIR
    eula_helper_path = installer._find_eula_helper(name)
    if eula_helper_path is not None:
        # Surface as a direct EULA-helper invocation. Exit code mirrors
        # the helper's exit code so the operator sees the same outcome
        # they would see via the install gate.
        ok, msg = installer._run_eula_helper(name, name)
        if ok:
            emit_info(f"EULA helper '{name}' completed successfully.")
            return
        emit_error(msg)
        sys.exit(1)

    helper = installer._find_helper(name)
    if not helper:
        # Try common aliases
        aliases = {
            "google-chrome": "chrome",
            "code": "vscode",
            "vs-code": "vscode",
            "claude": "claude-code",
        }
        alt = aliases.get(name)
        if alt:
            helper = installer._find_helper(alt)
            if helper:
                name = alt

    if not helper:
        available = []
        from pathlib import Path
        for f in Path("/usr/bin").glob("igos-install-*"):
            available.append(f.name.replace("igos-install-", ""))
        # Surface EULA helpers in the available-list output too so
        # `pkm install-helper` discoverability covers both surfaces.
        eula_available = []
        if EULA_HELPER_DIR.is_dir():
            for f in EULA_HELPER_DIR.iterdir():
                if f.is_file() and os.access(str(f), os.X_OK):
                    eula_available.append(f.name)
        if available or eula_available:
            emit_info(f"No install helper found for '{name}'")
            if available:
                emit_info(f"Available download-helpers: {', '.join(sorted(available))}")
            if eula_available:
                emit_info(f"Available EULA-helpers: {', '.join(sorted(eula_available))}")
        else:
            emit_info("No install helpers found on this system")
        sys.exit(1)

    ok, msg, declined = installer._run_helper(name, helper)
    if ok:
        emit_info(msg)
    elif declined:
        # Item 4: a declined EULA is a user choice, not a failure.
        emit_info(f"Installation cancelled ({msg}).")
        return
    else:
        emit_error(msg)
        sys.exit(1)


def _unfinished_install(db, name, ok):
    """pkm's degraded reason when install() said not-ok but the package LANDED.

    install() returns False both when a package did not land and when it
    landed and a critical post-install hook then failed — a hook that refused
    to sign among them — and only the second marks the installed row DEGRADED.
    The callers that replace a package read every False as "did not land":
    reinstall printed "removed but not reinstalled. Run `pkm install <name>`
    to recover", a command that refuses an installed package, and upgrade
    tried to install the rollback archive over the package that had landed and
    printed CRITICAL when that refused too (found by a second read,
    2026-10-17). The marker on the row is what tells the two apart. Returns
    None when ok, or when no row exists afterwards.
    """
    if ok:
        return None
    row = db.get_installed(name)
    return (row or {}).get("degraded") or None


def _degraded_cause(reason):
    """What a degraded row says happened at its install: the install was
    stopped before its last post-install step had ended (the unfinished mark
    it carries from its commit), or critical hooks failed."""
    if is_unfinished_install(reason):
        return f"its install did not finish ({reason})"
    return f"critical hook(s) failed at install: {reason}"


def _unfinished_advice(name, reason):
    """The one command that finishes an install that landed degraded."""
    if "refused to sign" in reason:
        return (f"Finish it with the signing key passphrase in hand (the one "
                f"set at install, not the MOK enrollment password): "
                f"sudo pkm reinstall {name}")
    return f"Retry it with: sudo pkm reinstall {name}"


def _unfinished_update(row):
    name, reason = row["name"], row["degraded"]
    return (f"{name} {txn.format_vr(row)} did not finish ({reason}). "
            f"{_unfinished_advice(name, reason)}")


def _report_unfinished_updates(db, installed):
    """An empty update list says nothing about unfinished work.

    The command entry point has already printed any standing transaction
    with its recovery command. Its row must not get a second, conflicting
    instruction to reinstall.
    """
    record = journal.standing(db, install_root())
    stopped = record.get("package") if record else None
    removals = [r for r in db.open_removals() if r["package_name"] != stopped]
    _print_open_removals(removals)
    pending = bool(record or removals)
    for row in installed:
        if row.get("degraded") and row["name"] != stopped:
            emit(_unfinished_update(row))
            pending = True
    if record:
        emit("No upgrades found among the completed installs.")
    return pending


def _stopped_install_record(db, name=None):
    """Read the transaction before presenting an unfinished package row."""
    root = install_root()
    stopped = journal.stopped_install(db, root)
    if stopped is None or (name is not None and stopped != name):
        return None
    record = journal.standing(db, root)
    if (record and not record.get("unreadable")
            and record.get("package") == stopped
            and record.get("operation") == journal.INSTALL):
        return record
    return None


def _stopped_install_advice(record):
    """Keep the recorded command's arguments and its other way out."""
    root = install_root()
    return (f"Finish the install with: {journal.finish_command(record, root)}\n"
            f"  Or take it back out with: {journal.other_command(record, root)}")


def _stopped_install_message(record):
    """Describe the record's state without treating its row as a commit."""
    return (f"Stopped install: {record['package']} is not installed.\n"
            f"{_stopped_install_advice(record)}")


def _failed_install_next_step(db, name, ok, message, retry):
    """The one next step after install() failed, for a caller with no outcome
    of its own to report: the finish advice when the package landed degraded,
    the command the person ran (``retry``) when the database step failed after
    the files were deployed, and None when install()'s message is the whole
    outcome. install() names the failure; the next step is decided here,
    after it, because only the caller knows what was asked."""
    stopped = _stopped_install_record(db, name) if not ok else None
    if stopped:
        return _stopped_install_message(stopped)
    unfinished = _unfinished_install(db, name, ok)
    if unfinished:
        return (f"{name} is installed, but its install did not finish "
                f"({unfinished}). {_unfinished_advice(name, unfinished)}")
    if not ok and (DB_FAILED_AFTER_DEPLOY in message
                   or DB_FAILED_BEFORE_DEPLOY in message):
        return f"Retry it with: {retry}"
    return None


def _replace_installed(db, installer, remover, installed_pkg, archive_path, *,
                       expected_sha256=None, install_reason=None, reporter=None,
                       keep_helper_payload=False, sidecars_out=None,
                       room_measured=False):
    """The one step by which pkm upgrade and pkm reinstall replace an
    installed package.

    The old payload goes first, as it always did, but under the old row
    itself, marked unfinished in one commit before the walk
    (remover.remove(replacing=True)); install(replacing=True) then writes the
    new build's row, its file list and its own mark in the commit that
    deletes the old row, before its first file. A stop anywhere in the step
    (a Ctrl-C, a kill, a crash, a power loss) leaves a row marked
    unfinished, which pkm list, pkm verify and pkm upgrade name; the old row
    carries the file list its walk needs until then, so the swap leaves no
    file that nothing records.

    Returns (ok, message, removed). removed is False when the removal
    refused before it changed anything, and message is the refusal."""
    name = installed_pkg["name"]
    # The command handlers normally do this before starting the write.
    # A caller entering here directly needs the same check before removal.
    if not room_measured:
        refusal = installer.refusal_before_replacing(
            name, archive_path, replacing=name)
        if refusal:
            return False, refusal, False
        room_measured = True
    ok, msg = remover.remove(name, force=True, reporter=reporter,
                             run_pre_remove_hook=False,
                             keep_helper_payload=keep_helper_payload,
                             replacing=True)
    if not ok:
        return False, msg, False
    extra = {}
    if install_reason is not None:
        extra["install_reason"] = install_reason
    if sidecars_out is not None:
        extra["sidecars_out"] = sidecars_out
    ok, msg = installer.install(
        name, archive_path=str(archive_path), expected_sha256=expected_sha256,
        reporter=reporter, replacing=True, room_measured=room_measured,
        **extra)
    if not ok and is_replacement_mark(
            (db.get_installed(name) or {}).get("degraded")):
        # install() refused or failed before it wrote the new build's row:
        # nothing of the new build is on disk and the old payload is off it.
        # The removal is finished as a removal, and the caller's own recovery
        # (the rollback copy, or the package named as not installed) follows
        # as it did. A stop instead of a failure leaves the marked row.
        remover.end_replacement(name)
    return ok, msg, True


@contextlib.contextmanager
def _queued_kernel_for_step(installer, pending):
    """Tell only this package's hook whether a kernel follows in the queue."""
    had_state = hasattr(installer, "_kernel_pending")
    previous = getattr(installer, "_kernel_pending", False)
    installer._kernel_pending = pending
    try:
        yield
    finally:
        if had_state:
            installer._kernel_pending = previous
        else:
            del installer._kernel_pending


def cmd_reinstall(db, args):
    """Reinstall packages — ACQUIRE the verified replacement BEFORE removing.

    Closes audit row O-001 (subcommand never existed) + H-010.

    Foot-gun fix (2026-06-14, PRIME DIRECTIVE): the old flow removed the
    package FIRST, then tried `installer.install(name)` with no archive —
    which only ever looks at the local archive cache (empty on a clean
    install) and the helper dir, never the repo. So a routine reinstall of
    a repo-available package always self-destructed into a "degraded state"
    the user had to manually recover. A package manager that breaks a
    working install during its most basic operation is the antithesis of a
    system the user can trust.

    New invariant: resolve + download + signature/sha-verify the replacement
    archive FIRST. Only once a verified archive is in hand do we remove the
    old copy and install the new one. If acquisition fails, the system is
    left exactly as it was — nothing is removed.
    """
    installer = package_installer(db)
    remover = PackageRemover(db)
    repo = repo_manager()
    reporter = Reporter.from_args(args)

    for pkg_name in args.packages:
        existing = db.get_installed(pkg_name)
        if not existing:
            reporter.error(
                f"'{pkg_name}' is not installed; nothing to reinstall. "
                f"Use `pkm install {pkg_name}` instead."
            )
            sys.exit(1)

        # PKM-A19: a proprietary-download helper (vscode/chrome/...) must be
        # reinstalled by RE-RUNNING its helper to re-fetch the payload — NOT by
        # the generic acquire+remove+reinstall below, which only re-acquires
        # the stub archive, removes the package (deleting the downloaded
        # payload), and lays the stub back: the exact opposite of "replace",
        # and contradicting the advice _proprietary_install gives the user.
        if helper_is_present(pkg_name):
            requested = {}
            if pkg_name in APT_DOWNLOAD_HELPERS:
                recorded = existing.get("payload_version")
                if not isinstance(recorded, str) or not recorded:
                    reporter.error(
                        f"'{pkg_name}' has no recorded payload version to reinstall. "
                        f"Use `pkm install {pkg_name}` to install its application."
                    )
                    sys.exit(1)
                requested["target_version"] = recorded
            _rp = repo.get_package(pkg_name)
            _payload_license = (_rp or {}).get("payload_license") or \
                "a proprietary vendor license (shown during install)"
            if _proprietary_install(
                    db, installer, repo, reporter, pkg_name, _payload_license,
                    replace=True, **requested) == "failed":
                sys.exit(1)
            continue

        # --- THE DOWNGRADE GUARD, BEFORE ANYTHING IS ACQUIRED OR REMOVED ---
        #
        # This is the path that silently replaced forge release 133 with the
        # mirror's release 110. Both numbers were already in hand — the
        # installed release in the database row above, the resolved release in
        # the signed index — and nothing compared them. The comparison happens
        # here, before the acquire, so a refusal costs no download and touches
        # nothing.
        try:
            _resolved = repo.get_package(pkg_name)
        except OSError as exc:
            _say_the_index_could_not_be_read(
                exc, f"Could not check the replacement for {pkg_name}.")
            sys.exit(1)
        _decision = txn.downgrade_decision(
            pkg_name, existing, _resolved,
            allow_downgrade=getattr(args, "allow_downgrade", False),
        )
        if not _decision.ok:
            reporter.error(_decision.message)
            sys.exit(1)
        if _decision.kind == "downgrade":
            reporter.warn(_decision.message)

        # Release-bearing transaction line. The old line printed the version
        # only and named one side, so a replacement in either direction read
        # identically.
        if _resolved:
            reporter.info(
                f"Reinstalling {txn.describe_change(pkg_name, existing, _resolved)}"
                if txn.format_vr(existing) != txn.format_vr(_resolved)
                else f"Reinstalling {txn.describe_subject(pkg_name, existing)}"
            )
        else:
            reporter.info(f"Reinstalling {txn.describe_subject(pkg_name, existing)}")

        # --- ACQUIRE FIRST (nothing removed until this succeeds) ---
        # Prefer a local archive if one is cached; otherwise fetch + verify
        # from the repo. Either way we hold a verified archive path before
        # touching the installed copy.
        archive_path = installer._find_archive(pkg_name)
        expected_sha = None
        if archive_path:
            # S5-1: the rule is _trusted_cached_archive above. Reinstall passes
            # archive_path explicitly, so install()'s implicit-resolution
            # backstop does not fire here either.
            _rp = repo.get_package(pkg_name)
            _trusted = _trusted_cached_archive(archive_path, _rp)
            if _trusted:
                archive_path, expected_sha = _trusted
                reporter.verify(
                    f"cached archive {archive_path.name} matches the signed index ✓")
            else:
                if _rp and _rp.get("sha256"):
                    reporter.warn(
                        f"cached archive {archive_path.name} does not match the "
                        f"signed index for {pkg_name} — fetching the verified package")
                else:
                    reporter.warn(
                        f"cached archive {archive_path.name} for {pkg_name} is not "
                        f"in the signed index — fetching the verified package")
                archive_path = None
        if not archive_path:
            repo_pkg = repo.get_package(pkg_name)
            if not repo_pkg:
                _require_package_list(repo)
                reporter.error(
                    f"cannot reinstall '{pkg_name}': no local archive cached "
                    f"and the package is not available from any configured "
                    f"repository. Run `pkm sync`, or check the package name. "
                    f"Nothing was removed — '{pkg_name}' is still installed."
                )
                sys.exit(1)
            dl_ok, dl_result = repo.download_package(pkg_name, reporter=reporter)
            if not dl_ok:
                reporter.error(
                    f"cannot reinstall '{pkg_name}': {dl_result}. Nothing was "
                    f"removed — '{pkg_name}' is still installed."
                )
                sys.exit(1)
            archive_path = dl_result
            expected_sha = repo_pkg.get("sha256")

        # --- the cross-package check, BEFORE the remove ---
        # install() refuses an archive that would put a different kind of file
        # where another installed package owns one, but by the time it runs
        # here the remove below has already taken the installed copy away.
        # The same check, read from the archive's headers, refuses first.
        refusal = installer.refusal_before_replacing(
            pkg_name, archive_path, replacing=pkg_name)
        if refusal:
            reporter.error(
                f"cannot reinstall '{pkg_name}': {refusal}\nNothing was "
                f"removed — '{pkg_name}' is still installed.")
            sys.exit(1)

        # --- now safe to remove + reinstall ---
        # No pre-remove hook: the package is not going away. Remove-then-
        # install is how reinstall replaces the files, and a hook written
        # for an uninstall would tear down state the replacement expects
        # to keep (nvidia's, for one, disables the units its own package
        # ships and nothing re-enables them).
        with journal.making_room_for(pkg_name):
            ok, imsg, removed = _replace_installed(
                db, installer, remover, db.get_installed(pkg_name),
                archive_path, expected_sha256=expected_sha, reporter=reporter,
                room_measured=True)
        journal.room_no_longer_needed(install_root(), pkg_name)
        if not removed:
            reporter.error(f"remove step failed for {pkg_name}: {imsg}")
            sys.exit(1)
        stopped = _stopped_install_record(db, pkg_name) if not ok else None
        if stopped:
            reporter.error(imsg)
            print(_stopped_install_message(stopped), file=sys.stderr)
            sys.exit(1)
        unfinished = _unfinished_install(db, pkg_name, ok)
        if unfinished:
            # It landed; a critical post-install hook failed after it did. The
            # installer's own message says which and why.
            reporter.error(imsg)
            reporter.error(
                f"{pkg_name} is reinstalled, but its install did not finish "
                f"({unfinished}). {_unfinished_advice(pkg_name, unfinished)}")
            sys.exit(1)
        if not ok:
            # With acquire-before-remove this is now genuinely rare (the
            # archive was verified present + sha-matched before remove). Keep
            # the recovery hint for the residual deploy/DB-failure window.
            reporter.error(
                f"install step failed after remove for {pkg_name}: {imsg}"
            )
            reporter.error(
                f"System is in degraded state — {pkg_name} is removed but not "
                f"reinstalled. Run `pkm install {pkg_name}` to recover."
            )
            sys.exit(1)


def _open_removal_line(record):
    """What `pkm list` and `pkm verify` say of a removal that stopped before
    its post-remove hook had ended, with the command that finishes it."""
    return (f"{record['package_name']} {record['old_version']} — its removal "
            f"began at {record['timestamp']} and did not finish (its files, "
            f"its record or its post-remove hook). Finish it with: sudo pkm "
            f"remove --finish {record['package_name']}")


def _finish_removals(db, remover, names, reporter):
    """`pkm remove --finish`: for each name, run the post-remove hook again
    from the removal's record and end the record. Returns the exit status."""
    status = 0
    for name in names:
        records = db.open_removals(name)
        if not records:
            reporter.error(
                f"no unfinished removal of {name} is recorded; nothing to "
                f"finish.")
            status = 1
            continue
        record = records[-1]
        if remover.finish_removal(record):
            reporter.info(
                f"Finished the removal of {name} {record['old_version']}: "
                f"its post-remove hook ran again.")
        else:
            reporter.info(
                f"Finished the removal of {name} {record['old_version']}: its "
                f"post-remove hook is no longer on disk, so nothing was left "
                f"to run.")
    return status


def cmd_remove(db, args):
    remover = PackageRemover(db)
    reporter = Reporter.from_args(args)
    dry_run = bool(getattr(args, "remove_dry_run", False))
    # `packages` is the parser's spelling; `package` is what older callers
    # pass. Both are accepted so a caller that names one package keeps working.
    names = list(getattr(args, "packages", None)
                 or [getattr(args, "package", None)])
    names = [n for n in names if n]
    if not names:
        reporter.error("no package named")
        sys.exit(1)
    # A STOPPED INSTALL TAKEN BACK OUT (pkm/journal.py). The one package
    # named is the one whose install did not reach its commit: it has no row
    # to remove, so what the stopped run placed goes, and its record with it.
    stopped = journal.standing(db, install_root())
    if (stopped is not None and stopped.get("operation") == journal.INSTALL
            and names == [stopped["package"]]):
        if dry_run:
            present, total = journal.counts(stopped, install_root())
            reporter.info(
                f"Dry run: would take the stopped install of "
                f"{journal.subject(stopped)} back out ({present:,} of its "
                f"{total:,} files are in place). Nothing was changed.")
            return 0
        removed, left = take_out_stopped_install(db, install_root(), stopped)
        journal.clear(install_root())
        kept = ""
        if left:
            kept = (f" {left:,} of its files were on the disk before it, or "
                    f"belong to an installed package, and are left as they "
                    f"are.")
        reporter.done(
            f"Took the stopped install of {journal.subject(stopped)} back "
            f"out: {removed:,} files removed.{kept} {names[0]} is not "
            f"installed.")
        return 0
    if getattr(args, "remove_finish", False):
        sys.exit(_finish_removals(db, remover, names, reporter))
    subject = ", ".join(names)
    ordered = _removal_order(db, names)
    # ONE TRANSACTION means the whole set is checked before any of it goes.
    # Every name meets the same refusal check a removal applies to itself
    # (not installed; depended on by something that is not also going),
    # computed across the whole set, and ANY refusal refuses the set with
    # nothing changed. Decided 2026-09-22: the check used to run inside the
    # removal loop, one name at a time, so a set whose second name had an
    # outside dependant lost its first package and then stopped, and a
    # preview of that set reported the first package as already removed
    # when nothing had been. It sits before the question and the restore
    # point: a set that cannot be removed is not asked about and costs
    # nothing.
    refusals = [msg for msg in (
        remover.refusal(n, force=args.force, also_removing=ordered)
        for n in ordered) if msg]
    if refusals:
        for msg in refusals:
            reporter.error(msg)
        reporter.error(
            f"Nothing was removed: {subject} cannot be removed as one "
            f"transaction." if len(names) > 1 else "Nothing was removed.")
        sys.exit(1)
    # Ask before the destructive direction, and refuse rather than assume.
    # ONE question for the whole transaction: asking once per package would
    # make a three-package removal three separate decisions, which is the
    # shape that teaches people to reach for --yes.
    # This sits BEFORE the restore point, so a declined or refused removal
    # costs the machine nothing — taking a restore point for a removal the
    # person then declines would charge them for changing their mind.
    if not dry_run and not _confirm_remove(args, subject):
        return
    # Chronicle: ONE pre-transaction restore point for the whole set, before
    # the removal mutates the live filesystem. No-op without a registered
    # handler; a handler failure is loud, not fatal. A preview takes none:
    # a restore point consumes disk, and spending it on an operation that
    # changes nothing is the cost that would stop people previewing.
    from . import pretxn
    if not dry_run:
        pretxn.run_pre_transaction_hook(
            db, "remove", names,
            reason=f"pre-transaction remove: {subject}",
            reporter=reporter,
            handler_dir=pretxn.handler_directory(install_root()),
        )
    # S3 — removing a large package unlinks its whole payload and then walks
    # the ancestor closure of every path it touched, all of it between the
    # command and its one closing line. The per-part progress standard
    # brackets it; the heartbeat only ever appears once the part has been
    # running longer than a person would wait without wondering, so an
    # ordinary small removal still prints just its announce and its outcome.
    # A preview says "Planning", not "Removing": the announce line is the
    # first thing a person reads and it may not describe work that will not
    # happen.
    op = progress.LongOperation(
        f"{'Planning the removal of' if dry_run else 'Removing'} {subject}",
        detail=("reading the records this removal would consume; nothing is "
                "changed." if dry_run else
                "unlinking the files these packages own and pruning the "
                "directories nothing else needs."),
        parts=(progress.PART_REMOVE,),
    )
    op.announce()
    op.step("reading the recorded files and classifying each one" if dry_run
            else "unlinking recorded files and pruning empty directories")

    def _on_file(index, total, path):
        op.tick(note=f"{index:,} of {total:,}")

    plans = []
    # Each removal is one package's write: a TERM during it is held until the
    # package is gone, and stops the set before the next (pkm/stop.py).
    for name in (ordered if dry_run else stop.packages(ordered, verb="removed")):
        try:
            with stop.writing(name):
                ok, msg = remover.remove(
                    name, force=args.force,
                    reporter=None if dry_run else reporter,
                    on_file=_on_file, dry_run=dry_run,
                    also_removing=ordered,
                )
                if ok and not dry_run:
                    stop.done(name)
        except Exception:
            op.failed()
            raise
        if not ok:
            # Every refusal the set can meet was checked above, before
            # anything changed; what can still stop the loop here is a failure
            # partway through a real removal. The packages already removed
            # stay removed and are named, because a person reading this has
            # to know what state the machine is in. A preview removed nothing,
            # so it never claims it did.
            op.end_step()
            op.failed(msg.splitlines()[0] if msg else None)
            reporter.error(msg)
            done = [n for n in ordered[:ordered.index(name)]]
            if done and not dry_run:
                reporter.error(
                    "Already removed before this refusal: " + ", ".join(done))
            elif dry_run:
                reporter.error("Nothing was removed: this was a preview.")
            sys.exit(1)
        plans.append(msg)
    op.end_step()
    if dry_run:
        # The preview's whole output is the plan; print it and stop before
        # the completion wording, which would claim work that did not happen.
        op.finish("planned")
        for plan in plans:
            for line in plan.splitlines():
                reporter.info(line)
        return
    # The reporter's own `Removed <name> <version>` line is the completion
    # signal for each package; this states that the long part is over and how
    # long it took, without repeating the subject.
    op.finish("done")
    # On success the reporter already emitted the removed-file list + done
    # line; nothing more to print.
    # A removal can change what is upgradable (a removed package drops off the
    # advisory); refresh it so the notifier count stays truthful (offline;
    # never fails the transaction).
    refresh_available_updates_after_transaction(db)


def cmd_update(db, args):
    repo = repo_manager()
    reporter = Reporter.from_args(args)
    results = repo.sync(reporter=reporter)
    # The reporter surfaces each repo's Hit/Index/Signature/count inline.
    # Any FAILED repo still needs its error shown (sync only emits the
    # signature-fail line, not the reason string) so the user sees why.
    failures = [(name, msg) for name, ok, msg in results if not ok]
    for name, msg in failures:
        reporter.error(f"{name}: {msg}")
    if failures:
        sys.exit(1)

    if not results or all(msg == "skipped (disabled)" for _, _, msg in results):
        _require_package_list(repo)

    # Descriptive summary (apt/dnf style) so `pkm update` tells the user what
    # it did and what to do next, instead of returning silently. `pkm update`
    # only refreshes the repo index — it never changes installed packages — so
    # the actionable next step is `pkm upgrade`.
    from .version import is_upgradable, VersionParseError
    held = set(db.list_held())
    upgradable = 0
    held_upgradable = 0
    not_in_repo = []     # PKM-A10: installed but absent from every repo index
    unevaluable = []     # PKM-A09: version/release could not be compared
    stopped = _stopped_install_record(db)
    for pkg in db.list_installed():
        if stopped and pkg["name"] == stopped["package"]:
            continue
        remote = repo.get_package(pkg["name"])
        if not remote:
            # Suppress build-stage intermediates (plumbing, by-design unpublished)
            # so the warning surfaces only genuine orphans — not a wall of -pass/
            # -bootstrap internals that buries real signal (PKM-A10).
            if not _BUILD_INTERMEDIATE_RE.search(pkg["name"]):
                not_in_repo.append(pkg["name"])
            continue
        try:
            if is_upgradable(pkg, remote):
                if pkg["name"] in held:
                    held_upgradable += 1
                else:
                    upgradable += 1
        except VersionParseError:
            unevaluable.append(pkg["name"])
            continue
    print()
    if upgradable:
        noun = "package" if upgradable == 1 else "packages"
        reporter.info(
            f"Package index updated. {upgradable} {noun} can be upgraded — "
            f"run `sudo pkm upgrade --all` (or `pkm list upgradable` to preview)."
        )
    else:
        reporter.info("Package index updated. No upgrades found among the completed installs."
                      if stopped else "Package index updated. All packages are up to date.")
    if held_upgradable:
        hn = "package" if held_upgradable == 1 else "packages"
        reporter.info(
            f"({held_upgradable} held {hn} also have updates — "
            f"`pkm unhold <name>` to include them.)"
        )
    # PKM-A09: an all-clear must NEVER hide packages pkm could not evaluate.
    if unevaluable:
        n = len(unevaluable)
        reporter.warn(
            f"{n} package(s) could not be version-compared and were NOT "
            f"assessed for updates: {', '.join(sorted(unevaluable))}. This "
            f"points to a malformed version or release in the local DB or the "
            f"repo index — investigate rather than assume up to date."
        )
    # PKM-A10: surface installed packages outside every repo's update horizon
    # — they receive no updates and the user has a right to know which.
    if not_in_repo:
        n = len(not_in_repo)
        reporter.note(
            f"{n} installed package(s) are not in any configured repository "
            f"and will not receive updates: {', '.join(sorted(not_in_repo))}."
        )


# The environment variable that carries "pkm replaced itself in the previous
# process; this one continues the same `pkm upgrade --all`" across the
# re-execution (R001.3 walk row S1-5). Its value names the release move.
_SELF_UPGRADE_CONTINUATION_ENV = "PKM_CONTINUED_AFTER_SELF_UPGRADE"

# Beside it, what the person approved and is still to be done, as JSON: the
# build each package goes to ("upgrade"), the builds of the packages they
# bring in ("new"), and what was left out of the plan with its reason
# ("refused"). Only an explicit --yes also covers files no package owns.
_APPROVED_REST_ENV = "PKM_APPROVED_REST"


_BACKUP_PACKAGE = "intergenos-backup"


def _upgrade_all_reexec_argv(args, python=None, *, completed="pkm"):
    """The argument vector that continues a `pkm upgrade --all` under the
    NEW package manager: the interpreter with -P (the current directory is
    never on the module path — the launcher class of R001.3 row 30), the
    package by module name, the subcommand, the packages that were named,
    --all, --yes (the confirmation was given to the previous process), and
    every option of the original invocation that says where pkm works or
    shapes the queue. --dry-run cannot reach here (nothing installs under
    it). Kept as a pure function so a test can read it."""
    argv = [python or sys.executable, "-P", "-m", "pkm"]
    for option, value in (("--db", getattr(args, "db", None)),
                          ("--staging-dir", getattr(args, "staging_dir", None))):
        if value:
            argv += [option, str(value)]
    if getattr(args, "wait", None) is not None:
        argv.append("--wait" if args.wait else "--no-wait")
    if getattr(args, "wait_timeout", None) not in (None, PKM_LOCK_WAIT_TIMEOUT_DEFAULT):
        argv += ["--wait-timeout", str(args.wait_timeout)]
    if getattr(args, "verbose", False):
        argv.append("-v")
    if getattr(args, "quiet", False):
        argv.append("-q")
    argv += ["upgrade", *(n for n in getattr(args, "packages", None) or [] if n != completed),
             "--all", "--yes"]
    if getattr(args, "upgrade_allow_kernel_replace", False):
        argv.append("--allow-kernel-replace")
    if getattr(args, "upgrade_security_only", False):
        argv.append("--security-only")
    if getattr(args, "ignore_holds", False):
        argv.append("--ignore-holds")
    if getattr(args, "allow_downgrade", False):
        argv.append("--allow-downgrade")
    return argv


# What a person approved before pkm was started for an install, as JSON: the
# build of each package they were shown, or null for a package named to them
# without one. Whoever asked them hands it over (the assistant, whose card
# shows the list); a person at a terminal is asked by pkm itself.
_APPROVED_INSTALL_ENV = "PKM_APPROVED_INSTALL"
# The exit status of an install that was not begun for that reason alone, so
# whoever handed the list over can tell it from an install that failed.
EXIT_NOT_AS_APPROVED = 4


def _only_the_install_approved(db, repo, packages):
    """Stop an install, before anything is written, where it would bring other
    packages or other builds than the ones that were approved."""
    handed = os.environ.pop(_APPROVED_INSTALL_ENV, None)
    if handed is None:
        return
    try:
        approved = dict(json.loads(handed))
    except (ValueError, TypeError) as e:
        emit_error(f"the list you approved cannot be read ({type(e).__name__}: "
                   f"{e}), so nothing was installed")
        sys.exit(EXIT_NOT_AS_APPROVED)
    now = {}
    for name in packages:
        found, names = repo.resolve_dependencies(name, db)
        if found:
            now.update(txn.TransactionPlan(
                name, [(n, repo.get_package(n)) for n in names]).builds)
    moved = _moved(approved, now)
    if moved:
        more = f"; and {len(moved) - 5} more" if len(moved) > 5 else ""
        emit_error(
            f"this install is not the one you approved "
            f"({'; '.join(moved[:5])}{more}), so nothing was installed; ask "
            f"for it again to see what it brings now")
        sys.exit(EXIT_NOT_AS_APPROVED)


def _moved(approved, now):
    """Where what would be done NOW is not what was APPROVED, a sentence a
    package. One approved without a build may come at any."""
    return [f"{name}: you approved {approved.get(name) or 'nothing'}, it is now {now.get(name) or 'nothing'}"
            for name in sorted({*approved, *now})
            if approved.get(name) != now.get(name)
            and not (name in approved and approved[name] is None)]


def _builds(packages):
    """The build each of these packages is to have, by name."""
    return {p["name"]: _vr_str(p["version"], p.get("release", 1)) for p in packages}


def _approved_rest():
    """What was approved before pkm replaced itself and is still to be done,
    or None where the replaced release handed nothing over."""
    handed = os.environ.pop(_APPROVED_REST_ENV, None)
    if handed is None:
        return None
    try:
        rest = json.loads(handed)
        approved = {part: dict(rest[part]) for part in ("upgrade", "new", "refused")}
        approved["typed_yes"] = rest.get("typed_yes") is True
        return approved
    except (ValueError, KeyError, TypeError) as e:
        emit_error(
            f"the list you approved cannot be read after the restart "
            f"({type(e).__name__}: {e}). The remaining packages were "
            f"left alone. Run the upgrade again to see its list.")
        sys.exit(1)


def _still_as_approved(approved, now):
    """Stop, before anything is written, where what would be done after the
    restart is not what was approved before it: another process can have
    refreshed the index or changed a package in between."""
    moved = _moved(approved, now)
    if moved:
        emit_error(
            f"the rest of this upgrade is no longer what you approved "
            f"({'; '.join(moved)}). The remaining packages were "
            f"left alone. Run the upgrade again to see the new list.")
        sys.exit(1)


def _reexec_upgrade_all_under_new_pkm(args, installed_pkg, remote_pkg, db,
                                      remaining, approved=None):
    """Continue with the approved remainder after replacing an upgrade tool.

    A new process picks up the installed implementation, opens the database
    afresh and verifies the approved list before taking the next restore
    point. Older versions pass a bare version change for pkm.
    """
    name = installed_pkg["name"]
    move = f"{txn.format_vr(installed_pkg)} -> {txn.format_vr(remote_pkg)}"
    argv = _upgrade_all_reexec_argv(args, completed=name)
    emit_info(
        f"{name} {move} is installed. Re-executing `{' '.join(argv[1:])}` "
        f"under the new release for the remaining {remaining} package(s)."
    )
    env = dict(os.environ)
    env[_SELF_UPGRADE_CONTINUATION_ENV] = move if name == "pkm" else f"{name} {move}"
    if approved is not None:
        env[_APPROVED_REST_ENV] = json.dumps(
            dict(approved, typed_yes=getattr(args, "upgrade_yes", False)))
    # A TERM held during pkm's own upgrade is carried into the new pkm, which
    # stops at its first point between packages (pkm/stop.py).
    stop.hand_on(env)
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except (OSError, ValueError):
        pass
    try:
        db.close()
    except Exception:  # noqa: BLE001 — the exec must not be blocked by a close
        pass
    try:
        os.execve(argv[0], argv, env)
    except OSError as e:
        subject = "pkm itself" if name == "pkm" else name
        emit_error(
            f"could not restart the upgrade ({e}). {subject} IS upgraded; the remaining "
            f"{remaining} package(s) were NOT touched. Run "
            f"`pkm upgrade --all` again to upgrade them under the new release."
        )
        sys.exit(1)


def _upgrade_named_helper_payloads(db, args, installer, repo, names):
    """Check all named vendor payloads before replacing any of them.

    Archive upgrades (--all, --archive, and --security-only) retain their
    repository plan. An explicit application name checks its vendor payload,
    whose version is independent of the installer package's release.
    """
    if not getattr(args, "ignore_holds", False):
        held = set(args.packages) & set(db.list_held())
        if held:
            emit_error(
                f"{', '.join(sorted(held))} is held. Run `pkm unhold <name>` "
                "first, or pass --ignore-holds."
            )
            sys.exit(1)
    plan = []
    for name in names:
        existing = db.get_installed(name)
        recorded = (existing or {}).get("payload_version")
        if not isinstance(recorded, str) or not recorded:
            emit_error(
                f"'{name}' has no recorded payload version to upgrade. "
                f"Use `pkm install {name}` to install its application."
            )
            sys.exit(1)
        result, error = installer.query_helper_version(name, recorded)
        if result is None:
            emit_error(error)
            sys.exit(1)
        latest = result["version"]
        if result["comparison"] <= 0:
            emit_info(
                f"{name}: installed payload {recorded}; verified vendor version "
                f"{latest}. No payload upgrade is needed."
            )
        else:
            emit_info(f"{name}: installed payload {recorded}; verified vendor version {latest}.")
            plan.append((name, latest))
    if not plan:
        return True
    if not _confirm_upgrade(args):
        return False
    from . import pretxn
    pretxn.run_pre_transaction_hook(
        db, "upgrade", [name for name, _ in plan],
        reason="pre-transaction upgrade of vendor payloads",
        handler_dir=pretxn.handler_directory(install_root()),
    )
    reporter = Reporter.from_args(args)
    for name, latest in plan:
        package = repo.get_package(name) or {}
        license_name = package.get("payload_license") or "a vendor license (shown during install)"
        if _proprietary_install(
                db, installer, repo, reporter, name, license_name,
                replace=True, target_version=latest) == "failed":
            sys.exit(1)
    return True


@_releases_held_archives
@progress.package_work()
def cmd_upgrade(db, args):
    stopped = _stopped_install_record(db)
    if stopped:
        print(_stopped_install_message(stopped))
        emit_info("An upgrade cannot be planned until this stopped install "
                  "is finished or taken back out.")
        return STOPPED_TRANSACTION_EXIT
    # Q3 (O-027): refuse bare `pkm upgrade` invocations. Bare = no
    # positional packages, no --all and no --security-only. Default-deny on
    # destructive mass-mutate — silent mass-modify is the opposite of "when
    # in doubt, deny." --security-only says which packages are meant, so
    # without a name it is a request of its own and takes --all's path.
    upgrade_all = getattr(args, "upgrade_all", False) or (
        getattr(args, "upgrade_security_only", False) and not args.packages)
    if not args.packages and not upgrade_all:
        emit_error(
            "bare `pkm upgrade` refuses to mass-modify the system. "
            "Pass --all to upgrade everything or --security-only to take "
            "only the security fixes (a plan summary + confirmation prompt "
            "follows), or name specific packages to upgrade. Add --dry-run "
            "to preview without modifying anything."
        )
        sys.exit(1)

    # The earlier package manager sends only its version change. A backup
    # update is the last possible split, including after that older handoff.
    _continued = os.environ.get(_SELF_UPGRADE_CONTINUATION_ENV)
    approved = _approved_rest() if _continued else None
    backup_done = bool(_continued and _continued.startswith(_BACKUP_PACKAGE + " "))
    if _continued:
        if backup_done:
            emit_info("Continuing the upgrade with the updated backup tool.")
        else:
            emit_info(f"Continuing the upgrade under the new package manager "
                      f"({_continued}).")
        # With no terminal, the replaced release can only have gone on by a
        # --yes that was typed.
        if approved is None and getattr(args, "upgrade_yes", False) and sys.stdin.isatty():
            emit_info("The pkm that was replaced did not hand over what you "
                      "approved, so the whole list is shown and asked about "
                      "once more.")
            args = argparse.Namespace(**vars(args))
            args.upgrade_yes = False

    # The restart adds --yes for the approved list. Keep that answer for
    # the list alone. File replacement and any further restart both use
    # the original choice, including after the older handoff above.
    plan_args = args
    if approved is not None and not approved["typed_yes"]:
        args = argparse.Namespace(**vars(args))
        args.upgrade_yes = False
    set_unowned_files_question(
        _unowned_files_question(args), assume_yes=getattr(args, "upgrade_yes", False))

    repo = repo_manager()
    installer = package_installer(db)

    # Explicit vendor payload requests are independent of the mirror's
    # installer-archive versions. The all/archive/security plans below keep
    # their existing meaning and preserve already installed payloads.
    helper_names = list(dict.fromkeys(
        name for name in args.packages if name in APT_DOWNLOAD_HELPERS
    )) if not (getattr(args, "archive", None)
               or getattr(args, "upgrade_security_only", False)) else []
    if helper_names:
        if not _upgrade_named_helper_payloads(db, args, installer, repo, helper_names):
            return 0
        remaining = [name for name in args.packages if name not in helper_names]
        if not remaining:
            return 0
        args = argparse.Namespace(**vars(args))
        args.packages = remaining

    # Where the replacement comes from. A local archive names ONE installed
    # package and is checked for identity, direction, trust and dependencies
    # before anything is planned; the repository path derives the queue from
    # the signed index. From the plan summary on, both run the same code.
    local_archive = getattr(args, "archive", None)
    if local_archive:
        upgradable, held_excluded_names = _local_archive_upgrade_candidates(
            db, repo, args, local_archive)
    else:
        installed = db.list_installed()
        upgradable, held_excluded_names = _repository_upgrade_candidates(
            db, repo, args, installed=installed, remaining=(
                len(approved["upgrade"]) if approved is not None else None))
    if _continued:
        for package, _ in upgradable:
            if package["name"] == "pkm" or (backup_done and package["name"] == _BACKUP_PACKAGE):
                _refuse_to_loop(_continued, package["name"])
    if approved is not None:
        upgradable = [(p, r) for p, r in upgradable if p["name"] in approved["upgrade"]]
        _still_as_approved(approved["upgrade"], _builds(r for _, r in upgradable))
    if not upgradable:
        if (not local_archive and not held_excluded_names
                and not getattr(args, "upgrade_security_only", False)):
            if _report_unfinished_updates(db, installed):
                return 1
            emit_info("Everything is up to date.")
        return 0

    # Q1 (O-002): kernel-replace gate. The running kernel image stays loaded in
    # memory until reboot, so a partial-failure kernel upgrade can leave the
    # system unbootable (modules deleted, new vmlinuz not yet signed/installed).
    # `linux-kernel` therefore requires explicit --allow-kernel-replace intent.
    # Placed BEFORE the disk preflight + plan summary so the queue the user is
    # shown and asked to confirm already reflects the exclusion.
    #   - `pkm upgrade --all` (no named packages): EXCLUDE the kernel with a
    #     loud notice and upgrade everything else — a mass upgrade should not be
    #     aborted wholesale by one gated package.
    #   - `pkm upgrade linux-kernel` (named): the user asked for the kernel by
    #     name; refuse loudly (exit 1) rather than silently drop their request.
    allow_kernel_replace = getattr(args, "upgrade_allow_kernel_replace", False)
    KERNEL_REPLACE_GATED = frozenset({"linux-kernel"})
    if not allow_kernel_replace:
        gated_in_queue = [
            (p, r) for p, r in upgradable if p["name"] in KERNEL_REPLACE_GATED
        ]
        if gated_in_queue:
            if args.packages:
                listed = ", ".join(
                    sorted(p["name"] for p, _ in gated_in_queue)
                )
                emit_error(
                    f"refusing to upgrade {listed} without "
                    f"--allow-kernel-replace. Kernel upgrades can leave the "
                    f"system unbootable on partial failure; pass the flag to "
                    f"confirm intent."
                )
                sys.exit(1)
            for p, r in gated_in_queue:
                emit_warn(
                    f"excluding {p['name']} "
                    f"{_vr_str(r['version'], r.get('release', 1))} from this "
                    f"upgrade — pass --allow-kernel-replace to upgrade it "
                    f"deliberately (kernel replacement can leave the system "
                    f"unbootable on partial failure)."
                )
            gated_names = {p["name"] for p, _ in gated_in_queue}
            upgradable = [
                (p, r) for p, r in upgradable if p["name"] not in gated_names
            ]
            if not upgradable:
                _say_what_is_held(held_excluded_names)
                emit_info(
                    "Nothing to upgrade — "
                    + ("what is not held is" if held_excluded_names
                       else "the only candidate was")
                    + " the kernel, which is excluded without "
                    "--allow-kernel-replace."
                )
                return

    # Q2: order the queue topologically so each package's in-queue runtime deps
    # upgrade before it (repo-index runtime edges; alphabetical tiebreak within
    # a rank). An authorized kernel replacement is forced to the very end so a
    # mid-queue failure never strands the system on a half-swapped kernel.
    # Runs before the plan summary so the plan prints in execution order.
    kernel_last = "linux-kernel" if (
        allow_kernel_replace
        and any(p["name"] == "linux-kernel" for p, _ in upgradable)
    ) else None
    upgradable, cycle_groups = _topological_upgrade_order(
        upgradable, kernel_last_name=kernel_last
    )
    for group in cycle_groups:
        emit_warn(
            f"dependency cycle among {', '.join(group)} — the repo index "
            f"declares a circular runtime dependency; upgrading them in "
            f"alphabetical order within the cycle (a correct index has none)."
        )

    # What the upgrades bring in beside themselves is worked out here, once,
    # before the question: what is asked about and what is installed are both
    # read from it. An upgrade that cannot be planned is told now, left out,
    # and counted at the end like one that failed.
    previous = {p["name"]: p for p, _ in upgradable}
    needed, refused = _new_packages_of(db, repo, upgradable)
    for name, reason in refused.items():
        emit_error(f"{name} is left out of this upgrade: {reason}")
    upgradable = [(p, r) for p, r in upgradable if r["name"] not in refused]
    if approved is not None:
        _still_as_approved(approved["new"], _builds(_each_once(needed)))
        refused.update(approved["refused"])
    asked = len(upgradable) + len(refused)
    if not upgradable:
        return _did_not_upgrade(db, refused, asked, previous)

    # Ask once about the complete plan. Give each tool the rest of this
    # upgrade relies on its own small transaction, pkm before the backup
    # engine. Do not let an old capture engine see the large footprint.
    first = None
    if upgrade_all and not local_archive and len(upgradable) > 1:
        names = {p["name"] for p, _ in upgradable}
        first = next((n for n in ("pkm", _BACKUP_PACKAGE) if n in names), None)
    if first:
        upgradable.sort(key=lambda pair: pair[0]["name"] != first)
        emit_info(
            f"{first} is in this queue: it upgrades FIRST, then this command "
            f"re-runs itself for the remaining {len(upgradable) - 1} package(s). "
            "Your confirmation covers the whole list."
        )

    # Q6 (O-025): free-disk preflight. Sum repo-declared compressed
    # sizes across the queue; refuse if /var/cache/pkm/ can't hold the
    # extraction estimate with safety margin. Run BEFORE plan summary +
    # confirmation prompt so the user isn't asked to confirm an upgrade
    # that's going to fail mid-extraction.
    from . import preflight
    REPO_PKG_CACHE = repo_pkg_cache()
    new_packages = _each_once(needed)
    archive_sizes = [int(r.get("size") or 0)
                     for r in [r for _, r in upgradable] + new_packages]
    if any(s > 0 for s in archive_sizes):
        required = preflight.estimate_required_space(archive_sizes)
        check = preflight.check_free_space(required, REPO_PKG_CACHE)
        if not check["ok"]:
            emit_error(preflight.format_preflight_failure(check, REPO_PKG_CACHE))
            sys.exit(1)

    # Q3: plan summary + Q5 service-restart classification integration.
    # A list handed over by the process before was shown and approved there.
    if approved is None:
        _print_upgrade_plan_summary(upgradable, held_excluded_names, db, new_packages)

    # Q3: confirmation gate.
    plan_args = argparse.Namespace(**vars(plan_args))
    plan_args.announce_signing = approved is None and any(
        pkg["name"] == "linux-kernel" for pkg, _ in upgradable)
    if not _confirm_upgrade(plan_args):
        return 0

    if any(p["name"] == "pkm" for p, _ in upgradable):
        _n = _load_own_modules_before_replacement()
        emit_info(
            f"pkm is replacing itself: its {_n} modules were loaded before "
            f"the first file is replaced, so this transaction runs to the "
            f"end on the code it started with; the next pkm command runs "
            f"the new release."
        )

    # Chronicle: pre-transaction restore point, taken after the user confirms
    # and before the loop mutates anything (so a cancelled upgrade captures
    # nothing). Captures the current bytes of every to-be-upgraded package plus
    # pkm.db. No-op without a registered handler; a handler failure is loud but
    # never blocks the upgrade.
    from . import pretxn
    batch = upgradable[:1] if first else upgradable
    _upgrade_names = [p["name"] for p, _ in batch]
    _pretxn_result = pretxn.run_pre_transaction_hook(
        db, "upgrade", _upgrade_names,
        reason=f"pre-transaction upgrade: {', '.join(_upgrade_names)}",
        handler_dir=pretxn.handler_directory(install_root()),
    )
    # Count copies actually saved, not cache hits. A copy can fail even
    # when its source is present. Keep the same verified paths and hashes
    # for recovery, before any download can replace the cached release.
    rollback_copies = {
        p["name"]: _save_rollback_archive(
            p["name"], p["version"], p.get("release", 1))
        for p, _ in batch
    }
    if not getattr(_pretxn_result, "restore_points", ()):
        missing = [name for name, copy in rollback_copies.items() if not copy]
        if missing:
            emit_done(
                f"{len(missing)} of {len(batch)} packages have neither "
                "a confirmed restore point nor a rollback copy.")
            if getattr(args, "verbose", False):
                emit_info("  Without a copy: " + ", ".join(missing))
        else:
            emit_done("Kept rollback copies of all packages being upgraded.")

    upgraded_this_txn = []
    # Every package whose upgrade did NOT succeed, with the reason. The
    # upgrade loop used to print an error and carry on, and the command then
    # returned normally — so `pkm upgrade linux-kernel --allow-kernel-replace`
    # exited 0 having reported a CRITICAL hook failure (measured on this
    # machine 2026-08-06: the unit recorded ExecMainStatus=0 while the output
    # said the package was marked DEGRADED). Any automation gating on the
    # exit code was told the upgrade worked. Collected here and turned into
    # a non-zero exit at the end, after every other package has had its turn.
    failed_this_txn = list(refused.items())
    restored_unfinished = set()
    # Packages whose new release LANDED but did not finish (a critical
    # post-install hook failed, a refused signing among them): not "did not
    # upgrade", and named apart from those in the closing line.
    unfinished_this_txn = []
    # Packages removed and not put back (their old row), and the new
    # dependencies this transaction installed: the recovery sentence names the
    # first once the transaction has ended, with what its restore point would
    # also revert (see _absent_after_upgrade).
    absent_this_txn = []
    installed_deps_this_txn = []
    # Did this transaction change installed state at all? Not the same
    # question as "did anything upgrade": a package whose files deployed and
    # whose critical hook then failed IS a changed system — it is registered,
    # it is marked degraded, and what is available to upgrade has moved. The
    # advisory refresh keyed on the success list alone, so precisely that
    # case left the notifier lit against a stale count (the kernel step of
    # a multi-package upgrade on 2026-08-06: JSON written 11:25:12, kernel replaced
    # 11:29:44, nothing rewrote it).
    state_changed = False
    # Config sidecars written anywhere in this transaction, reported once at
    # the end. Per-package reporting during a 44-package upgrade scrolls away
    # before the run is over.
    sidecars_this_txn = []
    transaction_start_epoch = time.time()
    unfinished_reasons = {}
    positions = {}
    for _, candidate in batch:
        for item in (*needed[candidate["name"]], candidate):
            positions.setdefault(item["name"], len(positions) + 1)

    def announce(action, package):
        name = package["name"]
        version = txn.format_vr(package)
        if action == "Upgrading":
            version = f"to {version}"
        progress.begin_package(
            name, f"{action} {name} {version} "
            f"({positions[name]} of {len(positions)})")

    last_kernel_index = max(
        (index for index, (pkg, _) in enumerate(batch)
         if pkg["name"] == "linux-kernel"), default=-1)
    for index, (installed_pkg, remote_pkg) in enumerate(stop.packages(
            batch, verb="upgraded", name=lambda pair: pair[0]["name"])):
        kernel_pending = index < last_kernel_index
        # O-005: install what the plan says this upgrade brings in, BEFORE
        # touching the upgrade target, at the build that was planned. A
        # failure to download or install one skips this upgrade (treated as
        # one transactional unit per the audit-row remediation).
        dep_install_failed = False
        for planned in needed[remote_pkg["name"]]:
            new_dep = planned["name"]
            # An upgrade before this one brought it, unless its install stopped.
            if db.get_installed(new_dep) and not _stopped_install_record(db, new_dep):
                continue
            announce("Installing", planned)
            dl_ok, dl_result = repo.download_package(new_dep)
            if not dl_ok:
                progress.end_package()
                emit_error(f"downloading new dep {new_dep}: {dl_result}")
                dep_install_failed = True
                break
            with stop.writing(new_dep), _queued_kernel_for_step(
                    installer, kernel_pending):
                dep_ok, dep_msg = installer.install(
                    new_dep, archive_path=dl_result,
                    expected_sha256=planned.get("sha256"),
                    install_reason="dependency",
                )
                if dep_ok:
                    stop.done(new_dep, verb="installed")
            progress.end_package()
            if not dep_ok:
                emit_error(f"installing new dep {new_dep}: {dep_msg}")
                next_step = _failed_install_next_step(
                    db, new_dep, dep_ok, dep_msg,
                    f"sudo pkm upgrade {remote_pkg['name']}")
                if next_step:
                    print(next_step, file=sys.stderr)
                dep_install_failed = True
                break
            emit_info(f"Installed new dep for {remote_pkg['name']}: {new_dep}")
            installed_deps_this_txn.append(new_dep)
        if dep_install_failed:
            emit_warn(
                f"Skipping upgrade of {remote_pkg['name']} due to new "
                f"dependency install failure."
            )
            failed_this_txn.append((
                remote_pkg["name"],
                "a dependency its new release introduces could not be installed"))
            continue

        announce("Upgrading", remote_pkg)
        rollback_saved = rollback_copies[installed_pkg["name"]]
        if remote_pkg.get("local_archive"):
            # The file was checked (identity, trust, direction, dependencies)
            # before the plan; its sha256 rides into the install-time re-hash.
            dl_ok, dl_result = True, remote_pkg["local_archive"]
        else:
            dl_ok, dl_result = repo.download_package(remote_pkg["name"])
        if not dl_ok:
            emit_error(f"downloading {remote_pkg['name']}: {dl_result}")
            failed_this_txn.append((
                remote_pkg["name"], f"its archive could not be downloaded: {dl_result}"))
            continue

        rollback_archive, rollback_sha = (
            rollback_saved if rollback_saved is not None else (None, None)
        )

        if remote_pkg.get("local_archive"):
            _, refusal = archive_preflight(
                remote_pkg["name"], dl_result,
                expected_sha256=remote_pkg.get("sha256"), root=install_root())
            if refusal:
                emit_error(
                    f"upgrading {installed_pkg['name']}: {refusal}\nNothing was "
                    f"removed — {installed_pkg['name']} "
                    f"{txn.format_vr(installed_pkg)} is still installed.")
                failed_this_txn.append((installed_pkg["name"], refusal))
                continue

        # The cross-package check, BEFORE the remove: install() refuses an
        # archive that would put a different kind of file where another
        # installed package owns one, but it runs after the remove below has
        # taken the installed release away. Read from the new archive's
        # headers, the same check refuses while nothing has changed.
        refusal = installer.refusal_before_replacing(
            remote_pkg["name"], dl_result, replacing=installed_pkg["name"])
        if refusal:
            emit_error(
                f"upgrading {installed_pkg['name']}: {refusal}\nNothing was "
                f"removed — {installed_pkg['name']} "
                f"{txn.format_vr(installed_pkg)} is still installed.")
            failed_this_txn.append((installed_pkg["name"], refusal))
            continue

        # Remove old, install new
        from .remover import PackageRemover
        remover = PackageRemover(db)
        # No pre-remove hook: same reason as reinstall — an upgrade is not
        # an uninstall. The old version's files are being replaced by the
        # new version's, and the new version's post-install hook is what
        # re-establishes runtime state.
        # A download-helper package owns two things: the installer script its
        # archive deposits, and the application that script fetched (the CUDA
        # toolkit: seven gigabytes from NVIDIA, after a license acceptance).
        # An upgrade of the package replaces the script. The application
        # stays on disk and is re-recorded on the new row below; removing it
        # here — as every upgrade did until 2026-09-03, when `pkm upgrade
        # cuda-toolkit` deleted the toolkit with exit 0 — would leave the
        # person with a working package record and no application.
        _row = db.get_installed(installed_pkg["name"]) or {}
        payload_kept = (
            _row.get("install_method") == "helper"
            and helper_payload_present(installed_pkg["name"])
        )
        # The package's write begins with the old version's removal and runs
        # to the new version's install and its rollback: a TERM from here is
        # held until the next package (pkm/stop.py).
        stop.begin_write(installed_pkg["name"])
        pkg_sidecars = []
        with journal.making_room_for(remote_pkg["name"]), \
                _queued_kernel_for_step(installer, kernel_pending):
            ok, msg, removed = _replace_installed(
                db, installer, remover, installed_pkg, dl_result,
                # Thread the signed-index sha through to the install-time
                # re-hash gate, like every other download-then-install site.
                expected_sha256=remote_pkg.get("sha256"),
                # Q9: preserve install_reason across the upgrade so an
                # autoremove-eligible dependency stays dependency-marked.
                install_reason=installed_pkg.get("install_reason", "manual"),
                keep_helper_payload=payload_kept,
                sidecars_out=pkg_sidecars,
                # The room was measured before the removal, while the
                # installed release still stood (refusal_before_replacing).
                room_measured=True,
            )
        journal.room_no_longer_needed(install_root(), remote_pkg["name"])
        if not removed:
            # The return value was previously discarded outright. A remove
            # that refuses leaves the OLD package in place, and the install
            # that follows then lands on top of a package that was supposed
            # to be gone — a state nobody was told about.
            emit_error(
                f"removing the installed {installed_pkg['name']} before "
                f"upgrading it did not succeed: {msg}"
            )
            failed_this_txn.append((installed_pkg["name"], msg))
            continue
        state_changed = True
        sidecars_this_txn.extend(pkg_sidecars)
        # A new release that LANDED and then had a critical post-install hook
        # fail (a refused signing among them) is not a failed install: its
        # row is there, marked degraded, and the rollback below would try to
        # install the old archive over it and refuse. It is named as what it
        # is, with the command that finishes it, and nothing is rolled back.
        unfinished = _unfinished_install(db, remote_pkg["name"], ok)
        # Q1 (O-007): install-failure rollback. If installer.install
        # returned not-ok, the old package is gone (removed) and the new
        # package didn't land. Reinstall from the rollback archive to
        # leave the system at its pre-upgrade state. install() writes its
        # row, marked unfinished, before its first file, so a failure before
        # its end leaves that row and that mark: the new build did not land
        # whole, and the rollback copy goes back over it. A row whose own
        # step wrote another reason (a critical hook, a refused signing)
        # landed, and is not rolled back.
        _stopped_short = not ok and is_unfinished_install(unfinished)
        _rollback_usable = (
            not ok
            and (not unfinished or _stopped_short)
            and rollback_archive is not None
            and rollback_archive.exists()
        )
        rb_ok = False
        rb_unfinished = None
        if _rollback_usable:
            # LAST GATE BEFORE THE RESTORE. The copy was qualified when it was
            # saved; this reads it again at the moment it would be installed,
            # because the save-to-restore window is exactly when a file can be
            # replaced, and because a file that reached this directory some
            # other way must not be trusted on its name. Restoring the wrong
            # release into a failed upgrade is the worst moment to be wrong.
            _name_ok, _name_why = rollback_archive_matches_its_name(
                rollback_archive)
            if not _name_ok:
                # The facts only: the recovery is the one sentence for every
                # package left absent, once the transaction has ended.
                emit(
                    f"NOT restoring {installed_pkg['name']} from the rollback "
                    f"cache: {_name_why}. The upgrade has already failed and "
                    f"this file would put an unknown release on the machine.",
                    err=True,
                )
                _rollback_usable = False
        if _rollback_usable:
            emit(
                f"Install of {remote_pkg['name']} {remote_pkg['version']} "
                f"failed; restoring {installed_pkg['name']} "
                f"{installed_pkg['version']} from rollback cache...",
                err=True,
            )
            rb_ok, rb_msg = installer.install(
                installed_pkg["name"], archive_path=str(rollback_archive),
                # Re-supply the sha recorded when the rollback archive was
                # saved, so the install-time re-hash gate covers the
                # save-to-restore window too.
                expected_sha256=rollback_sha,
                install_reason=installed_pkg.get("install_reason", "manual"),
                replacing=_stopped_short,
            )
            # The rollback install has every install's outcomes: restored, not
            # landed, or LANDED with a critical post-install hook failed (a
            # refused signing among them). The last leaves the old build's row
            # present and marked degraded, so the package is not absent: its
            # one next step is the command that finishes it, named below after
            # the new build's failure, never the transaction's restore point.
            rb_unfinished = _unfinished_install(db, installed_pkg["name"], rb_ok)
            if rb_ok or rb_unfinished:
                # The rollback's own row replaced the new build's.
                unfinished = None
            if rb_ok:
                emit_info(
                    f"Rollback succeeded: {installed_pkg['name']} "
                    f"{installed_pkg['version']} restored."
                )
            elif rb_unfinished:
                emit(f"Rollback of {installed_pkg['name']}: {rb_msg}", err=True)
            else:
                # The facts only, as above: the copy that was just refused is
                # not offered again as the way back.
                emit(
                    f"CRITICAL: rollback of {installed_pkg['name']} also "
                    f"failed: {rb_msg}. System may be in a partially-upgraded "
                    f"state.",
                    err=True,
                )
            if rb_ok and payload_kept:
                # The application never left the disk; put it back on the
                # restored row so verify/remove see it again.
                installer.reattach_helper_payload(installed_pkg["name"])
        if not ok:
            msg = _failed_install_message(
                remote_pkg["name"], msg, _pretxn_result,
                removed=installed_pkg, restored=rb_ok, unfinished=unfinished)
        if ok and payload_kept:
            # The new archive is installed and the application is still on
            # disk; record it on the new row from the manifest the remove
            # kept. The row then reads exactly as a fresh helper install does.
            r_ok, r_msg = installer.reattach_helper_payload(remote_pkg["name"])
            if not r_ok:
                emit_error(f"upgrading {remote_pkg['name']}: {r_msg}")
                failed_this_txn.append((remote_pkg["name"], r_msg))
                continue
        if ok and not payload_kept and helper_is_present(remote_pkg["name"]) \
                and not helper_payload_present(remote_pkg["name"]):
            # The installer script was upgraded; the application it installs
            # is not on this machine and an upgrade does not start a vendor
            # download nobody asked for. Say so once, plainly.
            emit_info(
                f"{remote_pkg['name']} installs its application by download, "
                f"and that application is not installed on this machine, so "
                f"only the installer was upgraded. To install the "
                f"application: sudo pkm install {remote_pkg['name']}"
            )
        stopped = _stopped_install_record(db, remote_pkg["name"]) if not ok else None
        if stopped:
            emit_error(f"upgrading {remote_pkg['name']}: {msg}")
            print(_stopped_install_message(stopped), file=sys.stderr)
            failed_this_txn.append((remote_pkg["name"], msg))
            continue
        if ok:
            # O-009: record the upgrade as its own history row with old/new
            # version linkage so `pkm history` shows the version transition
            # explicitly. The constituent remove/install rows still land
            # (logged inside PackageRemover.remove and PackageInstaller.install
            # respectively); this entry sits above them as the upgrade-aware
            # summary. Tag-or-suppress of the constituent rows is intentionally
            # out-of-scope per the audit row remediation note.
            db.log_operation(
                "upgrade",
                remote_pkg["name"],
                old_version=installed_pkg["version"],
                new_version=remote_pkg["version"],
                method=("local-archive" if remote_pkg.get("local_archive")
                        else "archive"),
            )
            # RELEASE-BEARING COMPLETION LINE. This printed the version alone,
            # so an upgrade that moved release 256 to release 269 said
            # "Upgraded intergen to 0.1.0" — the same six characters before and
            # after, on the one line a person reads to confirm what landed
            # (measured on an installed machine, 2026-09-18). The release is
            # read back off the row the install just wrote, which is the
            # authority for what is now installed, with the index entry as the
            # fallback when the row cannot be read.
            _installed_row = db.get_installed(remote_pkg["name"]) or remote_pkg
            progress.end_package()
            emit_info(f"Upgraded {remote_pkg['name']} to "
                      f"{txn.format_vr(_installed_row)}")
            upgraded_this_txn.append(remote_pkg["name"])
            stop.done(remote_pkg["name"])
            if first:
                _reexec_upgrade_all_under_new_pkm(
                    args, installed_pkg, remote_pkg, db,
                    remaining=len(upgradable) - 1,
                    approved={
                        "upgrade": _builds(r for _, r in upgradable[1:]),
                        "new": _builds(
                            d for d in _each_once({r["name"]: needed[r["name"]]
                                                   for _, r in upgradable[1:]})
                            if not db.get_installed(d["name"])),
                        "refused": refused},
                )
        elif unfinished:
            _installed_row = db.get_installed(remote_pkg["name"]) or remote_pkg
            # A step that refused to sign has said why by itself, on the
            # terminal. What any other step said stands only in this message.
            unsigned = unfinished == (
                f"{remote_pkg['name']} post-install (refused to sign)")
            if not unsigned:
                emit_error(f"upgrading {remote_pkg['name']}: {msg}")
            emit_error(
                f"{remote_pkg['name']} is upgraded to "
                f"{txn.format_vr(_installed_row)}, but its install did not "
                f"finish ({unfinished}); nothing was rolled back."
                + (" Please do not reboot for it yet." if unsigned else ""))
            unfinished_this_txn.append(remote_pkg["name"])
            unfinished_reasons[remote_pkg["name"]] = unfinished
        else:
            emit_error(f"upgrading {remote_pkg['name']}: {msg}")
            failed_this_txn.append((remote_pkg["name"], msg))
            if rb_unfinished:
                restored_unfinished.add(installed_pkg["name"])
            elif db.get_installed(installed_pkg["name"]) is None:
                absent_this_txn.append(installed_pkg)

    progress.end_package()
    if first:
        # Success replaced this process. A failed first step must not
        # fall through into work that has no restore point of its own.
        emit_error(f"{first} did not finish. The remaining {len(upgradable) - 1} "
                   "package(s) are still waiting.")

    # An unfinished install's recovery comes before any restart advice. The
    # next-step block can then say when a reboot is safe instead of giving an
    # unconditional command below a refusal to sign.
    if absent_this_txn:
        _landed = set(upgraded_this_txn) | set(unfinished_this_txn)
        _returned = [
            f"{n} from {txn.format_vr(db.get_installed(n) or previous[n])} to "
            f"{txn.format_vr(previous[n])}"
            for n in (p["name"] for p, _ in upgradable) if n in _landed]
        emit_error(_absent_after_upgrade(
            absent_this_txn, _pretxn_result, _returned, installed_deps_this_txn))
    if unfinished_this_txn:
        emit_error(
            f"{len(unfinished_this_txn)} of {len(batch)} package(s) "
            f"upgraded but did not finish: {', '.join(unfinished_this_txn)}.")
        for name in unfinished_this_txn:
            emit_error(f"  {name}: {_unfinished_advice(name, unfinished_reasons[name])}")
    failed_status = (
        _did_not_upgrade(db, [n for n, _ in failed_this_txn],
                         len(batch) + len(refused), previous, restored_unfinished)
        if failed_this_txn else 0)

    # What actually needs another action, in the order a person can do it.
    _print_transaction_next_steps(
        db, upgraded_this_txn, transaction_start_epoch=transaction_start_epoch,
        after_unfinished=bool(absent_this_txn or unfinished_this_txn
                              or failed_this_txn))

    # The config sidecars this transaction wrote, named once, here. They were
    # already on disk before this change and nothing in the upgrade path ever
    # said so — the message that carries the text is discarded on success, so
    # the pending-merge work was invisible on every box that upgraded.
    if sidecars_this_txn:
        block = configprotect_summary_lines(sidecars_this_txn)
        if block:
            print(block)

    # Refresh the update advisory so the notifier's top-bar count reflects what
    # this transaction just installed, not the last scheduled check (offline;
    # never fails the transaction). Keyed on whether installed state CHANGED,
    # not on whether every change succeeded: a package that deployed and then
    # failed a critical hook has moved the system, and leaving the advisory
    # describing the system as it was before is the stale-indicator class.
    if state_changed or upgraded_this_txn:
        refresh_available_updates_after_transaction(db)

    # The exit code retains the transaction's outcome after its advice.
    if failed_status:
        return failed_status
    if unfinished_this_txn:
        return 1
    return 0


def _print_transaction_next_steps(db, package_names, *,
                                  transaction_start_epoch=None,
                                  after_unfinished=False):
    """Classify each just-installed/upgraded package and print the consolidated
    end-of-transaction "Next steps" block (reboot / restart / relogin / none).

    Shared by cmd_install and cmd_upgrade so both paths render an identical,
    strongest-first advisory from the post-transaction installed state.
    """
    from .services import (boot_time_epoch, classify_restart_requirement,
                           format_next_steps, unit_active_since_epoch)
    classifications = []
    boot = boot_time_epoch() if transaction_start_epoch is not None else None
    for name in package_names:
        files = db.get_files(name)
        file_list = [
            f["path"] + ("/" if f["is_dir"] else "") for f in files
        ]
        row = db.get_installed(name)
        declared = bool(row.get("reboot_required")) if row else False
        classified = classify_restart_requirement(
            name, file_list, declared_reboot_required=declared)
        if transaction_start_epoch is not None and classified["requirement"] == "restart":
            stale = []
            for unit in classified.get("services", []):
                since = unit_active_since_epoch(unit, boot)
                if since is None or since < transaction_start_epoch:
                    stale.append(unit)
            classified = {**classified, "services": stale,
                          "requirement": "restart" if stale else "none"}
        classifications.append((name, classified))
    # Coloured only on a real terminal, decided by the same helper the
    # severity prefixes use — so a piped or captured run cannot come out
    # coloured by one and plain by the other.
    from .output import _supports_color
    block = format_next_steps(classifications,
                              color=_supports_color(sys.stdout),
                              after_unfinished=after_unfinished)
    if block:
        print(block)


def _app_status(name, installed_names):
    """Honest install-status token for a search/list entry.

    A proprietary-download helper (is_download_helper) ships in the default
    install set, so its DB row is always present — but that means only the
    HELPER is there, not the app. Report `[installed]` for such a package
    ONLY when the real app footprint exists (payload_installed); otherwise
    report it as available-to-install. A normal package is `[installed]`
    whenever its DB row is present. (PRIME DIRECTIVE: never tell the user the
    app is installed when it is not.)
    """
    if helper_is_present(name):
        if helper_payload_present(name):
            return "[installed]"
        return f"(available — run: pkm install {name})"
    return "[installed]" if name in installed_names else ""


def _print_pkg_entry(name, version, tier, description, status):
    """Two-line, terminal-width-aware package entry (pacman -Ss style).

    Line 1: name / version / [tier] / status. Line 2: the FULL description
    word-wrapped to the terminal width and indented, so a long description
    never runs off the right edge (the prior `desc[:50]` truncation +
    single-line layout overflowed narrow terminals).
    """
    import shutil
    import textwrap

    head = f"    {name}  {version}"
    if tier:
        head += f"  [{tier}]"
    if status:
        head += f"  {status}"
    print(head)
    if description:
        width = shutil.get_terminal_size((80, 24)).columns
        indent = "        "
        for line in textwrap.wrap(
            description.strip(), width=max(24, width - len(indent))
        ):
            print(indent + line)


def _print_open_removals(records):
    if not records:
        return
    print(f"  Unfinished removals ({len(records)}):")
    for record in records:
        print(f"    ✗ {_open_removal_line(record)}")


def cmd_list(db, args):
    if args.what == "installed":
        stopped = _stopped_install_record(db)
        packages = db.list_installed(tier=args.tier)
        if stopped:
            unfinished = [p for p in packages if p["name"] == stopped["package"]]
            packages = [p for p in packages if p["name"] != stopped["package"]]
            if unfinished:
                print(f"  Stopped installs ({len(unfinished)}):")
                for pkg in unfinished:
                    _print_pkg_entry(
                        pkg["name"], _vr_str(pkg["version"], pkg.get("release", 1)),
                        pkg.get("tier", ""), pkg.get("description", ""),
                        "[stopped install — not installed]",
                    )
        # A removal that stopped before its post-remove hook had ended has no
        # row left to carry a mark; its own record says it, here and in
        # `pkm verify`, whether or not anything is still installed.
        unfinished_removals = db.open_removals()
        if not packages:
            emit_info("No packages installed" + (f" in tier '{args.tier}'" if args.tier else ""))
            _print_open_removals(unfinished_removals)
            return
        installed_names = {p["name"] for p in packages}
        print(f"  Installed packages ({len(packages)}):")
        for pkg in packages:
            status = _app_status(pkg["name"], installed_names)
            # A helper-only proprietary entry is not really the app being
            # installed; mark it so `list installed` doesn't imply it is.
            tag = "" if status == "[installed]" else status
            # PKM-A25: a degraded package (a critical post-install hook failed)
            # is registered but the live system may diverge from its metadata —
            # flag it loudly so it never reads as a clean install.
            if pkg.get("degraded"):
                tag = (tag + " " if tag else "") + f"[DEGRADED: {pkg['degraded']}]"
            version = pkg["version"]
            if pkg.get("install_method") == "helper":
                version = _vr_str(version, pkg.get("release", 1))
                if pkg.get("payload_version"):
                    version += f" (payload {pkg['payload_version']})"
            _print_pkg_entry(
                pkg["name"], version, pkg.get("tier", ""),
                pkg.get("description", ""), tag,
            )
        _print_open_removals(unfinished_removals)
    elif args.what == "available":
        repo = repo_manager()
        try:
            packages = repo.list_available(tier=args.tier)
            if not packages and not repo.has_synced_index():
                emit_done(_missing_package_list())
                return
        except OSError as e:
            _say_the_index_could_not_be_read(
                e, "the available packages could not be listed.")
            sys.exit(1)
        if not packages:
            emit_info("No packages available. Run `pkm sync` first.")
            return
        print(f"  Available packages ({len(packages)}):")
        for pkg in packages:
            _print_pkg_entry(
                pkg["name"], pkg["version"], pkg.get("tier", ""),
                pkg.get("description", ""), "",
            )
    elif args.what in ("upgradable", "upgradeable"):  # A29: accept both spellings
        from .version import is_upgradable, VersionParseError
        repo = repo_manager()
        _require_package_list(repo)
        installed = db.list_installed()
        stopped = _stopped_install_record(db)
        if stopped:
            print(_stopped_install_message(stopped))
            installed = [p for p in installed if p["name"] != stopped["package"]]
        count = 0
        # An installed package the repository index has no entry for cannot be
        # compared against anything. Skipping it silently made "Everything is up
        # to date" mean two different things — every package checked and current,
        # or a package nobody could check at all. Measured 2026-09-17 on an
        # installed machine: `pkm list upgradable` answered that a package was up
        # to date while the index held no row for it whatsoever, and that answer
        # was then read as proof the package's release was right.
        uncomparable = []
        for pkg in installed:
            try:
                remote = repo.get_package(pkg["name"])
            except OSError as e:
                # The comparison is abandoned where it stopped rather than
                # finished without the index: "Everything is up to date" over a
                # set nobody could compare is the sentence the 2026-09-17
                # measurement already caught in its other form.
                _say_the_index_could_not_be_read(
                    e, f"the installed packages could not be compared with the "
                    f"repository index; the comparison stopped at "
                    f"{pkg['name']}.")
                sys.exit(1)
            if not remote:
                # Build-stage intermediates are deliberately unpublished (see
                # _BUILD_INTERMEDIATE_RE): the index is SUPPOSED to have no row
                # for them, they are plumbing nobody chose, and `pkm update`
                # already refuses to dump them for exactly that reason. Naming
                # them here would re-create the wall that decision removed — and
                # bury the packages a person can actually act on. Measured
                # 2026-09-17 on an installed machine: 19 packages had no index
                # row and every one of them was an intermediate.
                if not _BUILD_INTERMEDIATE_RE.search(pkg["name"]):
                    uncomparable.append(pkg["name"])
                continue
            try:
                # O-010: same version-aware compare as cmd_upgrade. Listing
                # has no --allow-downgrade surface, so default (upgrades only).
                if is_upgradable(pkg, remote):
                    print(f"    {pkg['name']:30s} "
                          f"{_vr_str(pkg['version'], pkg.get('release', 1)):15s} → "
                          f"{_vr_str(remote['version'], remote.get('release', 1))}")
                    count += 1
            except VersionParseError as e:
                emit_warn(f"cannot compare versions for {pkg['name']}: {e}")
                continue
        if count == 0 and not _report_unfinished_updates(db, installed):
            if uncomparable:
                emit_info("Everything the repository index carries is up to "
                          "date.")
            else:
                emit_info("Everything is up to date.")
        if uncomparable:
            _print_uncomparable(uncomparable)


def _print_uncomparable(names):
    """Say which installed packages the repository index cannot answer for.

    Named individually while the list is short enough to read; counted, with the
    first few named, once it is not. Either way the reader is told that these
    packages were not checked, rather than being left to read silence as a pass.
    """
    n = len(names)
    noun = "package" if n == 1 else "packages"
    emit_info(f"{n} installed {noun} {'has' if n == 1 else 'have'} no entry in "
              f"the repository index, so {'it was' if n == 1 else 'they were'} "
              f"not checked for upgrades. Run `pkm sync` if the index should "
              f"carry {'it' if n == 1 else 'them'}.")
    shown = sorted(names)
    if n <= UNCOMPARABLE_NAMES_SHOWN:
        for name in shown:
            print(f"    {name}")
    else:
        for name in shown[:UNCOMPARABLE_NAMES_SHOWN]:
            print(f"    {name}")
        print(f"    … and {n - UNCOMPARABLE_NAMES_SHOWN} more")


def _missing_package_list(remaining=None):
    message = ("pkm has no list of available packages, so it cannot tell. "
               "Run 'sudo pkm sync' to download the list, then try again.")
    if remaining is not None:
        noun = "package is" if remaining == 1 else "packages are"
        message += f" {remaining} {noun} still waiting for the upgrade."
    return message


def _require_package_list(repo, *, remaining=None):
    """Stop before planning or reporting a comparison with no reference."""
    try:
        if repo.has_synced_index():
            return
    except (OSError, IndexFormatError) as exc:
        emit_error(f"The repository index could not be read ({exc}). "
                   + _missing_package_list(remaining))
        sys.exit(1)
    emit_error(_missing_package_list(remaining))
    sys.exit(1)


def _say_the_index_could_not_be_read(exc, doing, *, remaining=None):
    """Report an index the filesystem would not let pkm read, for a READ command.

    The index layer raises here rather than deleting the cached file and
    answering "nothing found" (pkm/repo.py `_ensure_synced`, 2026-10-01): it
    prints the technical line — the repo, the errno, the path, and that the file
    was left in place — and the error travels. What is missing at a read
    command's call site is the command's OWN account: `search` and `list` used
    to print "No repository index yet" or "No packages available" and exit 0 for
    an index that exists and could not be read, and once the layer began to
    raise they ended in a traceback instead. Measured at the real mechanism on
    2026-10-01, both ends.

    `doing` is the calling command's sentence, naming what it was doing when the
    read failed; the clause this function adds is the part that is the same
    everywhere, because the fact is the same everywhere: a file that cannot be
    read is not a repository with nothing in it, and the command cannot answer.
    The caller decides its own exit — a non-zero one: a read command that could
    not read the index has not done its job, and exit 0 would say it had.
    """
    emit_error(
        f"{doing} The repository index could not be read "
        f"({type(exc).__name__}: {exc}). It is left on disk, and an index that "
        f"cannot be read is not a repository with nothing in it — fix the read "
        f"error. " + _missing_package_list(remaining)
    )


def cmd_search(db, args):
    stopped = _stopped_install_record(db)
    # Search local database
    local = db.search(args.term)

    # Search repositories
    repo = repo_manager()
    try:
        remote = repo.search(args.term)
    except OSError as e:
        _say_the_index_could_not_be_read(
            e, f"the search for '{args.term}' could not be completed: the "
            f"packages installed on this machine were searched, the "
            f"repository index was not.")
        sys.exit(1)

    # Merge — mark installed packages
    local_names = {p["name"] for p in local}
    installed_names = local_names - ({stopped["package"]} if stopped else set())
    all_results = list(local)
    for r in remote:
        if r["name"] not in local_names:
            all_results.append(r)

    if not remote:
        try:
            synced = repo.has_synced_index()
        except OSError as e:
            _say_the_index_could_not_be_read(
                e, f"Whether the repository index lists '{args.term}' is not known.")
            sys.exit(1)
        if not synced:
            emit_done(_missing_package_list())
        elif not all_results:
            emit_info(f"No packages matching '{args.term}'")
        if not all_results:
            return
    print(f"  Search results for '{args.term}' ({len(all_results)} matches):")
    for pkg in all_results:
        status = ("[stopped install — not installed]"
                  if stopped and pkg["name"] == stopped["package"]
                  else _app_status(pkg["name"], installed_names))
        _print_pkg_entry(
            pkg["name"], pkg["version"], pkg.get("tier", ""),
            pkg.get("description", ""), status,
        )


def cmd_info(db, args):
    """Describe a package; 0 when a report was printed, non-zero when the name
    is one pkm cannot find at all.

    The exit status answers "did the command do its job". Describing a package
    that is not installed IS the job — `pkm info` is the verb for asking about
    a package, installed or not — so a full, correct report about an available
    package exits 0. It used to exit 1 after printing that report, which told
    a script the query had failed while the answer sat on stdout.

    The only failure is a name with no installed record and nothing in the
    index, and that is the case a script actually needs to tell apart.
    """
    stopped = _stopped_install_record(db, args.package)
    if stopped:
        emit_info(f"Package '{args.package}' has a stopped install and is not installed.")
        print(f"  {_stopped_install_advice(stopped)}")
        return 0
    pkg = db.get_installed(args.package)
    if not pkg:
        # Not installed is not the same as nothing to say. The repository index
        # this machine has already synced carries the version, tier, license and
        # description of every AVAILABLE package, and `pkm search` prints them
        # from that same index in the same session. Refusing to read it here
        # made `info` useless for the one question it is most often asked —
        # "what is this package, before I install it?" — and made the worked
        # example in the package-management guide false.
        #
        # The report below never implies the package is present: the first line
        # says it is not installed, and only fields the index actually carries
        # are printed. Missing availability data is reported separately.
        try:
            repo = repo_manager()
            available = repo.get_package(args.package)
            if not available and not repo.has_synced_index():
                emit_done(_missing_package_list())
        except OSError as e:
            emit_info(f"Package '{args.package}' is not installed")
            _say_the_index_could_not_be_read(
                e, f"whether the repository index describes "
                f"'{args.package}' could not be established.")
            return 1
        except Exception:  # noqa: BLE001 — local status is still known
            emit_done(_missing_package_list())
            available = None
        if not available:
            emit_info(f"Package '{args.package}' is not installed")
            return 1
        title = f"{available['name']} {_vr_str(available.get('version', ''), available.get('release', 1))}"
        rule = "=" * len(title)
        print(f"  {rule}")
        print(f"  {title}")
        print(f"  {rule}")
        print(f"  {'status':20s}: available, not installed")
        for key in ["tier", "description", "license", "size", "sha256"]:
            val = available.get(key)
            if val:
                print(f"  {key:20s}: {val}")
        print(f"\n  Install it with: sudo pkm install {available['name']}")
        print()
        # A report was produced and it is correct. See the docstring for why
        # this is 0: the status answers whether the command did its job, and
        # describing an available package is the job.
        return 0

    # PKM-A30: show the full version-release identity (a same-version mirror
    # republish only advances release — version alone hides it, per A06), and
    # size the rule to the title instead of a fixed 50 columns.
    title = f"{pkg['name']} {_vr_str(pkg['version'], pkg.get('release', 1))}"
    rule = "=" * len(title)
    print(f"  {rule}")
    print(f"  {title}")
    print(f"  {rule}")
    # For a download-helper package the identity above is the STUB's — the
    # small package that ships the helper and the vendor keyring. The build of
    # the vendor application the machine actually runs is recorded separately,
    # and is the thing an operator asking "what version of this app am I on?"
    # means. Printed first so it is not read as a detail of the stub.
    payload = pkg.get("payload_version")
    if payload:
        print(f"  {'payload_version':20s}: {payload}")
    for key in ["tier", "description", "license", "build_date", "install_date",
                 "install_method", "uncompressed_size"]:
        val = pkg.get(key)
        if val:
            if key == "uncompressed_size" and isinstance(val, int) and val > 0:
                val = f"{val / 1024 / 1024:.1f} MB" if val > 1024*1024 else f"{val / 1024:.0f} KB"
            print(f"  {key:20s}: {val}")
    # A download-helper package whose download has not run. The install
    # record above is the small installer package's; the application it
    # exists to fetch is not on this machine, and a report that stopped at
    # the install record would say the opposite. Read by the Welcomer's
    # installed-state check as well as by people.
    if helper_is_present(pkg["name"]) and not helper_payload_present(pkg["name"]):
        print(f"  {'payload':20s}: not installed — this package is the "
              f"installer for a vendor download that has not run yet. "
              f"Run: sudo pkm install {pkg['name']}")
    # A package whose install did not finish: a critical post-install hook
    # failed — a refused signing among them — so the row carries the DEGRADED
    # marker. `pkm list` and `pkm verify` already said so; `info`, the verb a
    # person and the Welcomer ask about one package, did not, so after a driver
    # install whose boot image had been refused the Welcomer read an ordinary
    # install record and said to reboot (2026-10-16). Read by the Welcomer.
    if pkg.get("degraded"):
        print(f"  {'degraded':20s}: {pkg['degraded']}")
        print(f"  {'':20s}  this install did not finish. "
              f"{_unfinished_advice(pkg['name'], pkg['degraded'])}")

    deps = db.get_depends(args.package)
    if deps:
        print(f"\n  Dependencies ({len(deps)}):")
        for d in deps:
            print(f"    [{d['type']:8s}] {d['name']}")

    rdeps = db.get_reverse_depends(args.package)
    if rdeps:
        print(f"\n  Required by ({len(rdeps)}):")
        for d in rdeps:
            print(f"    {d['name']} {_vr_str(d['version'], d.get('release', 1))}")

    files = db.get_files(args.package)
    file_count = len([f for f in files if not f["is_dir"]])
    print(f"\n  Files: {file_count}")
    print()
    return 0


def cmd_files(db, args):
    files = db.get_files(args.package)
    if not files:
        emit_info(f"Package '{args.package}' not found or has no tracked files")
        return
    print(f"  Files in {args.package} ({len(files)}):")
    for f in files:
        prefix = "d " if f["is_dir"] else "  "
        print(f"  {prefix}/{f['path']}")


def cmd_provides(db, args):
    result = db.find_owner(args.file)
    if result:
        emit_info(f"/{result['path']} is owned by {result['name']} {result['version']}")
    else:
        emit_info(f"No package owns '{args.file}'")


def _merge_expected_absent_classes(dest, by_class):
    """Fold a single package's expected_absent_by_class ({class_id: [paths]})
    into a running aggregate ({class_id: count}). Component B — so `verify --all`
    can name the classes across the whole set, not just a bare total."""
    for cls, paths in (by_class or {}).items():
        dest[cls] = dest.get(cls, 0) + len(paths)


def _expected_absent_note(class_counts):
    """Render an expected-absent summary that NAMES each class (Component B):
    `; 28 expected-absent: 26 ch8-la-sweep, 2 volatile-run`. Empty string when
    there are none. Ordered by count desc then class_id so output is stable."""
    total = sum(class_counts.values())
    if not total:
        return ""
    parts = ", ".join(
        f"{n} {cls}" for cls, n in
        sorted(class_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    )
    return f"; {total} expected-absent: {parts}"


def _generated_note(count):
    """Render the hook-generated summary: `; 3 hook-generated (existence-
    checked)`. Empty string when there are none. D-9: a generated file's
    content is regenerated by the next run of the same cache/index refresh,
    so verify checks that it EXISTS and says so — naming the exemption on
    the output is what keeps it from reading as a silent pass."""
    if not count:
        return ""
    return f"; {count} hook-generated (existence-checked)"


def _generated_absent_note(count):
    """Render the hook-generated-and-absent summary: `; 2 hook-generated not
    present`. Empty string when there are none.

    A file the package's own hook created on this machine, and that is not
    there now. The package is not damaged by that — the file was never in the
    archive — and the usual cause is the documented undo of whatever the hook
    applied. It is NOT a fault, and it is NOT dropped: it is counted here so a
    clean verify still says what it saw, which is the difference between an
    exemption and a silent mask.
    """
    if not count:
        return ""
    return f"; {count} hook-generated not present"


def _print_generated_absent_detail(paths):
    """Under --detail, name every hook-generated file that is not present."""
    if not paths:
        return
    print(f"  hook-generated, not present ({len(paths)}) — created on this "
          f"machine by this package's hook, not shipped in the archive:")
    for f in paths:
        print(f"    /{f}")


def _print_file_problem_detail(result, limit=None):
    """Under --detail, name every file verify reports as missing or modified,
    and every owned link it reports as dangling, with where the link points.

    A whole-machine `pkm verify --all` printed a COUNT per package and no path,
    so the one run that checks every package was the one that could not say
    which file was wrong; a person then had to re-run verify per package to
    find out. The per-package run has printed these paths all along — this is
    the same list, under the flag whose whole purpose is to show it.

    `limit` caps the list and says how many were not named. Under --detail it
    is None, because a list that stops at twenty without saying so is a
    curated instrument, and the flag exists to ask for all of it.
    """
    for kind in ("missing", "modified"):
        paths = result.get(kind) or []
        if not paths:
            continue
        print(f"  {kind} ({len(paths)}):")
        shown = paths if limit is None else paths[:limit]
        for f in shown:
            print(f"    /{f}")
        if len(paths) > len(shown):
            print(f"    … and {len(paths) - len(shown)} more")
    paths = result.get("dangling") or []
    if paths:
        print(f"  dangling links — the link is there, what it names is not "
              f"({len(paths)}):")
        _print_link_lines(result, paths, limit)


def _print_link_lines(result, paths, limit=None):
    """One line per reported link: `/path -> its text (why)`."""
    targets = result.get("link_targets") or {}
    reasons = result.get("link_reasons") or {}
    shown = paths if limit is None else paths[:limit]
    for f in shown:
        text = targets.get(f)
        why = reasons.get(f)
        print(f"    /{f} -> {text if text is not None else '?'}"
              f"{f' ({why})' if why else ''}")
    if len(paths) > len(shown):
        print(f"    … and {len(paths) - len(shown)} more")


def _split_unknowns(result):
    """The could-not-be-checked paths, parted into files and links.

    A link lands there when its target could not be followed, and root
    cannot always change that: a target under an offline root's unmounted
    /run is not there for anyone. A file lands there when this user could
    not read it, which root can. A link whose target was reached but could
    not be read counts as a file here, and root is its remedy too.
    """
    texts = result.get("link_targets") or {}
    unknown = result.get("undeterminable") or []
    return ([f for f in unknown if f not in texts],
            [f for f in unknown if f in texts])


def _print_unfollowed_links(result, links, limit=None):
    """Each link whose target could not be followed: `/path -> text (why)`."""
    print(f"  links whose target could not be followed ({len(links)}):")
    _print_link_lines(result, links, limit)
    print(f"    (these links are NOT reported dangling — where they lead "
          f"could not be established here.)")


def _print_unknown_files_detail(result):
    """Under --detail, list the files behind the could-not-be-checked and the
    unverifiable counts. The whole-machine form counted them and named none,
    so --detail, whose purpose is the path behind every count, left the one
    question a person has about them unanswered."""
    unreadable, _ = _split_unknowns(result)
    if unreadable:
        print(f"  could not be checked — not readable by this user "
              f"({len(unreadable)}):")
        for f in unreadable:
            print(f"    /{f}")
    unverifiable = result.get("unverifiable") or []
    if unverifiable:
        print(f"  unverifiable — no recorded content hash "
              f"({len(unverifiable)}):")
        for f in unverifiable:
            print(f"    /{f}")


def _print_generated_detail(paths):
    """Under --detail, list the hook-generated paths verify did not
    content-check."""
    if not paths:
        return
    print(f"  hook-generated — existence-checked, not content-checked "
          f"({len(paths)}):")
    for p in sorted(paths):
        print(f"    /{p}")


def _print_expected_absent_detail(by_class):
    """Under --detail, list the expected-absent paths grouped by named class."""
    for cls, paths in sorted(by_class.items()):
        print(f"  expected-absent [{cls}] ({len(paths)}):")
        for p in sorted(paths):
            print(f"    /{p}")


def cmd_verify(db, args):
    # Exit codes (CLI-local; differ from verifier.py API EXIT_* dict codes):
    #   0 = OK (incl. single-pkg routed-to-superseded-successor message)
    #   1 = verification FAILED — files are missing or modified, an owned
    #       symbolic link is dangling (present, naming nothing), or a
    #       critical install hook left the package degraded
    #   2 = usage error (no package + no --all)
    #   3 = verification COULD NOT BE COMPLETED — nothing failed, but at
    #       least one check could not run: files this process may not read
    #       or links whose target it could not follow (undeterminable), or
    #       files with no recorded hash to compare against (unverifiable).
    #       Distinct from 1 because a run that was
    #       prevented from checking has not found a fault, and reporting it
    #       as one hands the user a fright about a healthy system. The usual
    #       cause is running verify as a non-root user over root-only files.
    #   4 = the named package is NOT INSTALLED. It printed that and exited 0
    #       until this release, so a caller gating on the status read an
    #       absent package as a verified one — measured in
    #       installer/smoke/ge-eval-stage.sh, whose `pkm verify "$p" || fail`
    #       loop passed for a member that never installed. Nothing was
    #       verified, so the status may not say ok; and it is its OWN code
    #       because a caller must be able to tell "not there" from "there and
    #       corrupt" (1) and from "there and unreadable" (3). 4 rather than a
    #       reuse of 2: installer/smoke/checks/pkm.sh branches on 2 by number
    #       for the missing-`--all` usage error (its H-006 note), and a shared
    #       code would make those two outcomes indistinguishable to it.
    # API-level EXIT_SUPERSEDED=2 is a dict-level informational code and is
    # NEVER propagated as sys.exit; CLI translates it to message + exit 0.
    stopped = _stopped_install_record(db)
    verifier = PackageVerifier(db)
    mode = getattr(args, "verify_mode", "strict")

    if args.verify_all or not args.package:
        if not args.verify_all and not args.package:
            emit_error("usage: pkm verify <package> — or — pkm verify --all")
            sys.exit(2)
        # S1 — the whole-system verify was the longest silent pause pkm had:
        # a strict run reads and hashes every owned file on the machine and
        # printed nothing at all until it was over (over forty seconds
        # measured). The per-part progress standard brackets it: what is
        # about to happen, which package is being read now, that it is still
        # working, and what the answer was. The opening and closing lines
        # survive -q; the per-package detail does not.
        _installed_total = len(db.list_installed())
        _scope = "recorded" if stopped else "installed"
        _op = progress.LongOperation(
            f"Verifying {_scope} packages ({mode})",
            detail=(f"{_installed_total:,} packages to check — a strict "
                    f"verify reads and hashes every file each one owns."),
            parts=(progress.PART_SCAN,),
        )
        _op.announce()
        _op.step("reading recorded files and comparing them against disk")

        def _on_package(index, total, name):
            _op.tick(note=f"{index:,} of {total:,} — {name}")

        try:
            results = verifier.verify_all(mode=mode, on_package=_on_package)
        except Exception:
            _op.failed()
            raise
        _op.end_step()
        ok_count = 0
        problem_count = 0
        undetermined_count = 0        # packages whose checks could not run
        expected_absent_classes = {}  # Component B: class_id -> count across all
        generated_total = 0           # D-9: hook-generated across the whole set
        generated_absent_total = 0    # hook-generated and not present now
        file_problem_names = set()
        unreadable_seen = False       # a file this user could not read
        for name, version, result in results:
            if stopped and name == stopped["package"]:
                problem_count += 1
                file_problem_names.add(name)
                print(f"  ✗ {name} {version} — stopped install, not installed.")
                print(f"  {_stopped_install_advice(stopped)}")
                continue
            _merge_expected_absent_classes(
                expected_absent_classes, result.get("expected_absent_by_class"))
            generated_total += len(result.get("generated", []))
            generated_absent_total += len(result.get("generated_absent", []))
            und = result.get("undeterminable", [])
            unv = result.get("unverifiable", [])
            dng = result.get("dangling", [])
            und_files, und_links = _split_unknowns(result)
            unreadable_seen = unreadable_seen or bool(und_files)
            if result["missing"] or result["modified"] or dng:
                problem_count += 1
                file_problem_names.add(name)
                dng_note = (f", {len(dng)} dangling "
                            f"link{'' if len(dng) == 1 else 's'}" if dng else "")
                unv_note = f", {len(unv)} unverifiable" if unv else ""
                und_note = (f", {len(und)} could not be checked" if und else "")
                # A row whose install has not ended can be missing files it
                # records because the stop came before they were placed: the
                # line says so, as the per-package verify does, and the
                # degraded loop below does not count it again.
                _marked = (db.get_installed(name) or {}).get("degraded")
                _why = (f" — DEGRADED: {_degraded_cause(_marked)}. "
                        f"{_unfinished_advice(name, _marked)}" if _marked else "")
                print(f"  ✗ {name} {version} — {len(result['missing'])} missing, "
                      f"{len(result['modified'])} modified{dng_note}{unv_note}"
                      f"{und_note}{_why}")
            elif und or unv:
                # Nothing is wrong that we can see; we were prevented from
                # looking. A separate marker and a separate count, so this
                # never reads as a failure.
                undetermined_count += 1
                parts = []
                if und:
                    parts.append(f"{len(und)} could not be checked")
                if unv:
                    parts.append(f"{len(unv)} unverifiable")
                print(f"  ? {name} {version} — {', '.join(parts)} "
                      f"(no fault found; the check could not run)")
            else:
                ok_count += 1
            # Every link that could not be followed is named with its reason,
            # --detail or not: a count alone left the person to re-run verify
            # per package to learn which link, and why.
            if und_links:
                _print_unfollowed_links(result, und_links)
            if getattr(args, "verify_detail", False):
                _print_file_problem_detail(result)
                _print_unknown_files_detail(result)
                _print_expected_absent_detail(
                    result.get("expected_absent_by_class", {}))
                _print_generated_detail(result.get("generated", []))
                _print_generated_absent_detail(
                    result.get("generated_absent", []))
        # PKM-A25: a degraded package may have intact FILES but a failed
        # critical post-install hook (e.g. an unsigned UKI) — file-integrity
        # alone passes it silently. Surface degraded packages as problems too
        # (don't double-count one already reported for file issues).
        for p in db.list_installed():
            if p.get("degraded") and p["name"] not in file_problem_names:
                problem_count += 1
                print(f"  ✗ {p['name']} {p['version']} — DEGRADED: "
                      f"{_degraded_cause(p['degraded'])}. "
                      f"{_unfinished_advice(p['name'], p['degraded'])}")
        # A removal that stopped before its post-remove hook had ended has no
        # row to verify; its own record is the problem to report.
        for record in db.open_removals():
            problem_count += 1
            print(f"  ✗ {_open_removal_line(record)}")
        print()
        ea_note = _expected_absent_note(expected_absent_classes)
        gen_note = _generated_note(generated_total)
        gen_absent_note = _generated_absent_note(generated_absent_total)
        und_note = (f", {undetermined_count} could not be checked"
                    if undetermined_count else "")
        # The closing line of the long operation IS the outcome line. There
        # is deliberately not a second summary beside it: two lines saying
        # the same thing is how a run's real result gets lost inside its own
        # narration (the same rule the completion line for an install
        # follows). It prints at every level, -q included.
        _op.finish(f"{ok_count} ok, {problem_count} with "
                   f"issues{und_note}{ea_note}{gen_note}{gen_absent_note}")
        # Root is offered only where root is the remedy: a file this user
        # could not read. A link into a runtime directory an offline root
        # lacks cannot be followed by root either, and saying otherwise sent
        # a person to re-run a command that could not change the answer.
        if undetermined_count and not problem_count:
            if unreadable_seen:
                emit_info("Some checks could not run — this is not a fault "
                          "report. Re-run as root to check the files this "
                          "user cannot read.")
            else:
                emit_info("Some checks could not run — this is not a fault "
                          "report.")
        if problem_count > 0:
            sys.exit(1)
        if undetermined_count > 0:
            sys.exit(3)
        return

    result = verifier.verify(args.package, mode=mode)
    # Read as a list: a stand-in database (a test's double) answers with an
    # object that is true and holds nothing.
    _open = list(db.open_removals(args.package) or [])
    if result is None:
        for record in _open:
            emit_done(f"✗ {_open_removal_line(record)}")
        emit_info(f"Package '{args.package}' is not installed")
        return VERIFY_EXIT_NOT_INSTALLED
    if _open:
        # Its removal began and stopped before the row's commit: the row is
        # still here, and what it records is partly gone by design.
        for record in _open:
            emit_done(f"✗ {_open_removal_line(record)}")
        sys.exit(1)
    if result.get("superseded_by"):
        emit_info(result["message"])
        return
    # PKM-A25: surface a degraded marker (critical hook failed at install) even
    # when the files themselves verify clean.
    _row = db.get_installed(args.package)
    _degraded = _row.get("degraded") if _row else None
    if (not result["missing"] and not result["modified"]
            and not result.get("dangling")
            and not result.get("unverifiable")
            and not result.get("undeterminable")):
        if _degraded:
            emit_done(f"✗ {args.package}: DEGRADED — files ok, but "
                      f"{_degraded_cause(_degraded)}. "
                      f"{_unfinished_advice(args.package, _degraded)}")
            sys.exit(1)
        # The same honesty as `pkm info`: a download-helper package whose
        # files verify clean has only proven that its installer script is
        # intact. When the download it exists to perform has not run, saying
        # "ok" would certify an application that is not there.
        if helper_is_present(args.package) and not helper_payload_present(args.package):
            emit_done(f"✗ {args.package}: the installer package is intact "
                      f"({result['total']} files), but the vendor download it "
                      f"performs has not run — the application is not "
                      f"installed. Run: sudo pkm install {args.package}")
            sys.exit(1)
        suffix = "files verified" if mode == "strict" else "files present (existence-only)"
        by_class = result.get("expected_absent_by_class", {})
        ea_note = _expected_absent_note(
            {cls: len(paths) for cls, paths in by_class.items()})
        gen_note = _generated_note(len(result.get("generated", [])))
        gen_absent_note = _generated_absent_note(
            len(result.get("generated_absent", [])))
        if getattr(args, "verify_detail", False):
            _print_expected_absent_detail(by_class)
            _print_generated_detail(result.get("generated", []))
            _print_generated_absent_detail(result.get("generated_absent", []))
        emit_done(f"✓ {args.package}: ok ({result['total']} {suffix}"
                  f"{ea_note}{gen_note}{gen_absent_note})")
        return
    if _degraded:
        emit_done(f"✗ {args.package}: DEGRADED — "
                  f"{_degraded_cause(_degraded)}")
    # Without --detail this stays the summary it has always been: the first
    # twenty of each kind, with the remainder counted. Under --detail nothing
    # is capped, and `modified` gains the "… and N more" line that `missing`
    # already had — its list simply stopped at twenty and said nothing, so a
    # package with more than twenty modified files under-reported itself.
    _detail = getattr(args, "verify_detail", False)
    _print_file_problem_detail(result, limit=None if _detail else 20)
    if result.get("unverifiable"):
        _unv = result["unverifiable"]
        print(f"  unverifiable — no recorded content hash ({len(_unv)}):")
        _shown = _unv if _detail else _unv[:20]
        for f in _shown:
            print(f"    /{f}")
        if len(_unv) > len(_shown):
            print(f"    … and {len(_unv) - len(_shown)} more")
        print(f"    (existence confirmed; content cannot be checked. "
              f"Reinstall the package to record hashes.)")
    # A link lands in undeterminable when its TARGET could not be followed,
    # which is not always a permission this user lacks (a target under an
    # unmounted /run is the other cause), so links are listed apart, each
    # with its own reason, and the files keep the note that is true of them.
    _und_files, _und_links = _split_unknowns(result)
    if _und_files:
        print(f"  could not be checked — not readable by this user "
              f"({len(_und_files)}):")
        _shown = _und_files if _detail else _und_files[:20]
        for f in _shown:
            print(f"    /{f}")
        if len(_und_files) > len(_shown):
            print(f"    … and {len(_und_files) - len(_shown)} more")
        print(f"    (these files are NOT reported missing or modified — this "
              f"user cannot read them, so their state is unknown. Re-run as "
              f"root to check them.)")
    if _und_links:
        _print_unfollowed_links(result, _und_links, None if _detail else 20)
    if result.get("generated_absent"):
        # Named on the fault path too: a package with a real problem may also
        # carry hook-generated absences, and rolling them into the fault would
        # overstate the damage exactly as this lane's defect did.
        _print_generated_absent_detail(result["generated_absent"])
    if getattr(args, "verify_detail", False):
        _print_generated_detail(result.get("generated", []))
    elif result.get("generated"):
        print(f"  hook-generated — existence-checked, not content-checked "
              f"({len(result['generated'])}); --detail to list")
    # A real fault outranks an unknown. Only when nothing failed and nothing
    # is degraded does the run report "could not be completed" instead.
    if (not result["missing"] and not result["modified"]
            and not result.get("dangling") and not _degraded):
        sys.exit(3)
    sys.exit(1)


def cmd_depends(db, args):
    if args.reverse:
        rdeps = db.get_reverse_depends(args.package)
        if not rdeps:
            emit_info(f"No packages depend on '{args.package}'")
            return
        print(f"  Packages that depend on {args.package} ({len(rdeps)}):")
        for d in rdeps:
            print(f"    {d['name']} {d['version']} ({d['type']})")
    else:
        deps = db.get_depends(args.package)
        if not deps:
            pkg = db.get_installed(args.package)
            if not pkg:
                emit_info(f"Package '{args.package}' is not installed")
            else:
                emit_info(f"{args.package} has no tracked dependencies")
            return
        print(f"  Dependencies of {args.package} ({len(deps)}):")
        stopped = _stopped_install_record(db)
        for d in deps:
            installed = db.get_installed(d["name"])
            status = (" [stopped install — not installed]"
                      if stopped and d["name"] == stopped["package"]
                      else f" [installed: {installed['version']}]" if installed
                      else " [not installed]")
            print(f"    [{d['type']:8s}] {d['name']}{status}")


def cmd_history(db, args):
    limit = -1 if getattr(args, "history_all", False) else getattr(args, "history_limit", 50)
    entries = db.get_history(package_name=args.package, limit=limit)
    if not entries:
        emit_info("No history recorded")
        return
    print(f"  Package history ({len(entries)} entries):")
    for e in entries:
        status = "✓" if e["success"] else "✗"
        ver = ""
        if e["old_version"] and e["new_version"]:
            ver = f" {e['old_version']} → {e['new_version']}"
        elif e["new_version"]:
            ver = f" {e['new_version']}"
        elif e["old_version"]:
            ver = f" {e['old_version']}"
        method = f" ({e['method']})" if e["method"] else ""
        print(f"    {e['timestamp'][:19]}  {e['operation']:10s} {e['package_name']}{ver}{method} [{status}]")


def cmd_import(db, args):
    # S2 — a corpus-wide import re-reads every installed package's text
    # manifest and rewrites the file rows of each one whose bytes changed.
    # On a full system that is a thousand manifests and hundreds of
    # thousands of rows, and it printed one line before and one line after,
    # with everything in between silent. The per-part progress standard
    # brackets it and reports which manifest it is on.
    op = progress.LongOperation(
        "Importing installed package manifests",
        detail=("reading each package's text manifest and bringing its "
                "database record into line with it."),
        parts=(progress.PART_SCAN, progress.PART_DATABASE),
    )
    op.announce()
    op.step("reading manifests and updating package records")

    def _on_manifest(index, total, name):
        op.tick(note=f"{index:,} of {total:,} — {name}")

    try:
        # The manifests of the install root this command was given: under
        # --root ROOT they are ROOT's own, never those of the system pkm
        # runs on. Under / this is the same directory as before.
        count = db.import_manifests(
            manifest_dir=rootpaths.manifest_dir(install_root()),
            on_manifest=_on_manifest)
    except Exception:
        op.failed()
        raise
    op.end_step()
    # A refused claim is a finding, and the import runs unattended inside the
    # build pipeline — printing it beside the count is the only place an
    # operator can see that a manifest asked for something it was not
    # entitled to. Reported, never absorbed.
    for refusal in db.import_refusals:
        emit_warn(refusal)
    op.finish(f"{count} package(s) imported into the pkm database")


def cmd_vacuum(db, args):
    """pkm vacuum — return unused space inside the database to the filesystem.

    Exit codes:
      0 — compacted, or nothing worth compacting, or a dry run that answered
      1 — refused: not enough free disk to rebuild the database safely, or
          the database file could not be measured to decide

    Decided 2026-08-06. Three properties are the point of the command:
    it is EXPLICIT (nothing in pkm compacts on its own), its space check is
    FAIL-CLOSED (a rebuild that runs out of disk halfway leaves a full
    filesystem and no compaction, which is worse than not starting), and it
    reports its parts while it runs like every other long pkm operation.
    """
    from .output import human_size

    reclaimable = db.reclaimable_bytes()
    check = db.vacuum_space_check()
    if check is None:
        emit_error(
            f"cannot measure the package database at {db.db_path}, so the "
            f"free space a rebuild needs cannot be established. Refusing "
            f"rather than starting a whole-file rewrite blind."
        )
        return 1

    db_h = human_size(check["db_bytes"], precision=1)
    recl_h = human_size(reclaimable, precision=1)
    emit_info(
        f"Package database: {db_h}, of which about {recl_h} is unused space "
        f"inside the file."
    )

    if getattr(args, "vacuum_dry_run", False):
        # A preview states BOTH answers — how much there is to reclaim and
        # whether there is room to do it — because either one alone would
        # leave the user to guess the other.
        #
        # It also applies the SAME not-worth-it threshold the real command
        # applies, and in the same order. A preview that promises a rebuild
        # the command would then decline is worse than no preview: it
        # describes a different program. (Caught by running both against a
        # real 4.3 MiB database on 2026-08-06, where the preview offered a
        # rebuild and the command correctly refused to spend it.)
        if reclaimable < db.VACUUM_ADVICE_MIN_BYTES:
            emit_done(
                f"Dry run: {recl_h} of unused space is below the point where "
                f"a rebuild is worth its cost, so `pkm vacuum` would leave "
                f"the database exactly as it is."
            )
            return 0
        if check["ok"]:
            emit_done(
                f"Dry run: `pkm vacuum` would rebuild the database and return "
                f"about {recl_h} to the filesystem. There is room to do it "
                f"({human_size(check['available_bytes'], precision=1)} free; "
                f"the rebuild needs about "
                f"{human_size(check['required_with_margin'], precision=1)})."
            )
            return 0
        emit_done(
            f"Dry run: about {recl_h} could be returned, but there is not "
            f"enough free space to rebuild the database "
            f"({human_size(check['available_bytes'], precision=1)} free; the "
            f"rebuild needs about "
            f"{human_size(check['required_with_margin'], precision=1)}). "
            f"`pkm vacuum` would refuse."
        )
        return 0

    if not check["ok"]:
        # FAIL-CLOSED. The rebuilt copy stands beside the original until the
        # swap, so the peak requirement is about twice the file. Refusing is
        # the whole reason the preflight exists.
        emit_error(
            preflight_module.format_preflight_failure(check, db.db_path.parent)
            + f" A database rebuild needs room for the new copy beside the "
              f"current {db_h} file until the swap completes."
        )
        return 1

    if reclaimable < db.VACUUM_ADVICE_MIN_BYTES:
        # Truthful no-op. Rebuilding a database with nothing to reclaim
        # spends the whole cost for no gain, so say so and stop.
        emit_done(
            f"Nothing worth reclaiming — {recl_h} of unused space is below "
            f"the point where a rebuild is worth its cost. The database was "
            f"left exactly as it was."
        )
        return 0

    op = progress.LongOperation(
        "Compacting the package database",
        detail=(f"rebuilding {db_h} into a fresh file and swapping it in. No "
                f"installed file is touched and no package record changes."),
        parts=(progress.PART_DATABASE,),
    )
    op.announce()
    op.step("rewriting the database")
    try:
        before, after = db.vacuum()
    except Exception as e:
        op.failed(str(e))
        emit_error(
            f"the database rebuild did not complete: {e}. SQLite performs "
            f"this as a transaction, so the original database is intact and "
            f"unchanged."
        )
        return 1
    op.end_step()
    freed = max(before - after, 0)
    op.finish(
        f"{human_size(before, precision=1)} → "
        f"{human_size(after, precision=1)}; "
        f"{human_size(freed, precision=1)} returned to the filesystem"
    )
    return 0


def cmd_hook_baseline(db, args):
    """pkm hook-baseline <package> --out FILE — state before a post_install.

    Exit code:
      0 — a baseline was written (including an empty one, which is a truthful
          answer for a package that owns no readable regular files)
      1 — the package is not registered, or the baseline cannot be written.
          Fail loud: a build driver that silently got no baseline would later
          compare against nothing and record no hook changes at all, which is
          the exact silent-loss shape this seam exists to remove.
    """
    from .installer import PackageInstaller
    if db.get_installed(args.package) is None:
        emit_error(f"{args.package} is not registered — no baseline to take")
        return 1
    installer = package_installer(db)
    baseline = installer.hook_baseline(args.package)
    try:
        with open(args.out, "w") as fh:
            for path in sorted(baseline):
                fh.write(f"{baseline[path]}  {path}\n")
    except OSError as e:
        emit_error(f"cannot write baseline {args.out}: {e}")
        return 1
    emit_done(
        f"Baseline recorded for {args.package}: {len(baseline)} file(s)")
    return 0


def cmd_record_hook_changes(db, args):
    """pkm record-hook-changes <package> --baseline FILE — after post_install.

    Exit code:
      0 — the comparison ran, whether or not anything changed
      1 — the package is not registered, or the baseline cannot be read
    """
    from .installer import PackageInstaller
    if db.get_installed(args.package) is None:
        emit_error(f"{args.package} is not registered — nothing to record")
        return 1
    baseline = {}
    try:
        with open(args.baseline) as fh:
            for line in fh:
                line = line.rstrip("\n")
                if not line:
                    continue
                # "<sha256>:<ctime_ns>:<owner_sha256>:<metadata>  <path>" (or an earlier form), split
                # on the FIRST double space so a
                # path containing spaces survives the round trip.
                digest, _, path = line.partition("  ")
                if path:
                    baseline[path] = digest
    except OSError as e:
        emit_error(f"cannot read baseline {args.baseline}: {e}")
        return 1

    installer = package_installer(db)
    try:
        changed, messages = installer.record_hook_changes(args.package, baseline)
    except ValueError as e:
        emit_error(f"invalid hook baseline: {e}")
        return 1
    for line in messages:
        emit(line)
    if changed:
        emit_done(
            f"{args.package}: {len(changed)} own payload file(s) recorded as "
            f"hook-managed")
    else:
        emit_done(f"{args.package}: no own payload files newly classified "
                  f"as hook-managed")
    return 0


def cmd_refresh_baseline(db, args):
    """pkm refresh-baseline <path>... — record current live content as baseline.

    User-facing accept-new step after manually merging a .pkmnew sidecar.
    Recomputes the live file's sha256 and stores it as the original_checksum
    for each tracked config path, so subsequent upgrades treat the new content
    as the baseline for the user-edited detection check.

    Exit code:
      0 — all paths refreshed successfully
      1 — at least one path failed (not tracked, file not found, etc.);
          successful paths are still committed.
    """
    any_failed = False
    for path in args.paths:
        success, msg = db.refresh_baseline(path)
        emit_info(msg)
        if not success:
            any_failed = True
    return 1 if any_failed else 0


def cmd_restart_services(db, args):
    """pkm restart-services [--list | --all | <service>...] — Q5 user-driven
    service restart after upgrade.

    pkm never auto-restarts daemons during upgrade (PRIME DIRECTIVE — user
    controls when their machine takes the downtime). This subcommand is the
    user-driven companion that surfaces what needs attention and performs
    the restarts on explicit request.

    Three modes:

      --list      Classify the packages installed or upgraded SINCE THIS
                  BOOT against the Q5 restart rules (reboot / restart /
                  relogin) and print the non-trivial ones. Everything
                  installed before this boot was loaded fresh at boot and
                  is counted, not listed. Read-only.
      --all       Restart every running unit that belongs to a package
                  upgraded since this boot AND that has not been restarted
                  since that upgrade (systemd's ActiveEnterTimestamp is
                  compared with the upgrade's history stamp). Units that
                  carry the login session (the system bus, logind, the
                  journal, the display manager) are never restarted here;
                  a package whose only running units are such is reported
                  as REBOOT REQUIRED. Packages that declare a reboot
                  surface as REBOOT REQUIRED only when they changed since
                  this boot. Refuses when the boot time cannot be read.
      <service>...  Restart specific systemd unit names directly. No
                  classification scan — operator-driven targeted action.
                  A session-carrying unit named here is restarted, with a
                  warning that says what it costs, because the person
                  asked for it by name.

    Exit code: 0 on full success, 1 if any restart failed or --all could
    not bound itself to this boot.

    Why the "since this boot" bound (R001.3 gating row 41): the previous
    --all walked EVERY installed package and restarted every active unit
    any of them owned — on a workstation that was dbus, gdm, logind, sshd,
    NetworkManager and polkit among 23 units, and the desktop session ended
    (2026-09-11). Its REBOOT REQUIRED lines fired for every reboot-class
    package on the machine regardless of when it was installed (13 lines,
    all for packages installed five days before that boot).
    """
    from datetime import datetime, timezone
    from .services import (
        boot_time_epoch,
        classify_restart_requirement,
        format_service_summary,
        is_session_critical,
        run_restart_services,
        unit_active_since_epoch,
    )

    def _history_epoch(ts):
        try:
            return datetime.fromisoformat(ts).timestamp()
        except (TypeError, ValueError):
            return None

    boot = boot_time_epoch()
    changed = {}
    if boot is not None:
        since_iso = datetime.fromtimestamp(boot, timezone.utc).isoformat()
        changed = db.packages_changed_since(since_iso)

    stopped = (_stopped_install_record(db)
               if args.restart_list or args.restart_all else None)
    if stopped:
        print(_stopped_install_message(stopped))
        changed = {name: stamp for name, stamp in changed.items()
                   if name != stopped["package"]}

    if args.restart_list:
        installed = [p for p in db.list_installed()
                     if not stopped or p["name"] != stopped["package"]]
        if boot is None:
            emit_warn(
                "the boot time could not be read from /proc/stat; every "
                "installed package is classified, including packages that "
                "were loaded fresh at boot."
            )
        any_action = False
        skipped_before_boot = 0
        for pkg in installed:
            if boot is not None and pkg["name"] not in changed:
                skipped_before_boot += 1
                continue
            files = db.get_files(pkg["name"])
            file_list = [f["path"] + ("/" if f["is_dir"] else "") for f in files]
            classification = classify_restart_requirement(
                pkg["name"], file_list,
                declared_reboot_required=bool(pkg.get("reboot_required")),
            )
            if classification["requirement"] == "none":
                continue
            any_action = True
            print(f"  {pkg['name']} (changed {changed.get(pkg['name'], 'this boot')}):")
            summary = format_service_summary(classification)
            if summary:
                print(summary)
        if not any_action:
            emit_info("No services need restart and no reboot is required "
                      + ("for completed installs changed since this boot."
                         if stopped else "for anything changed since this boot."))
        if skipped_before_boot:
            emit_info(
                f"{skipped_before_boot} installed package(s) predate this "
                f"boot and were loaded fresh at boot — not listed."
            )
        return 0

    if args.restart_all:
        if boot is None:
            emit_error(
                "cannot read this boot's start time from /proc/stat; "
                "`--all` restarts only units of packages upgraded since this "
                "boot and cannot bound itself. Name the units instead: "
                "`pkm restart-services <unit>...` (`--list` still classifies)."
            )
            return 1
        if not changed:
            emit_info(
                "No completed package was installed or upgraded since this boot."
                if stopped else
                "No package was installed or upgraded since this boot; "
                "nothing is running old code. To restart a unit anyway, "
                "name it: `pkm restart-services <unit>`."
            )
            return 0
        installed_by_name = {p["name"]: p for p in db.list_installed()
                             if not stopped or p["name"] != stopped["package"]}
        to_restart = []       # (unit, package)
        already_current = []  # (unit, package)
        state_unknown = []    # unit names whose active-since could not be read
        reboot_reasons = []
        for name in sorted(changed):
            pkg = installed_by_name.get(name)
            if pkg is None:
                continue  # changed since boot, but not installed now (removed)
            files = db.get_files(name)
            file_list = [f["path"] + ("/" if f["is_dir"] else "") for f in files]
            classification = classify_restart_requirement(
                name, file_list,
                declared_reboot_required=bool(pkg.get("reboot_required")),
            )
            if classification["requirement"] == "reboot":
                reboot_reasons.append(format_service_summary(classification))
                continue
            if classification["requirement"] != "restart":
                continue
            changed_at = _history_epoch(changed[name])
            for unit in classification["services"]:
                since = unit_active_since_epoch(unit, boot)
                if since is None or changed_at is None:
                    state_unknown.append(unit)
                    to_restart.append((unit, name))
                elif since >= changed_at:
                    already_current.append((unit, name))
                else:
                    to_restart.append((unit, name))
            for unit in classification.get("session_critical", []):
                reboot_reasons.append(
                    f"  {name}: {unit} carries the login session and is not "
                    f"restarted live — its new code activates on the next boot"
                )

        # Dedupe while preserving discovery order so summary output is
        # stable across runs against the same install state.
        seen = set()
        unique_units = []
        for unit, _pkg in to_restart:
            if unit not in seen:
                seen.add(unit)
                unique_units.append(unit)

        for r in reboot_reasons:
            print(r)
        if already_current:
            emit_info(
                "Already running the upgraded code (restarted after the "
                "upgrade): " + ", ".join(
                    f"{u} ({p})" for u, p in already_current)
            )
        if state_unknown:
            emit_warn(
                "systemd could not say when these unit(s) last started; "
                "they are restarted to be safe: " + ", ".join(state_unknown)
            )
        if not unique_units:
            if not reboot_reasons and not already_current:
                emit_info("No active services to restart.")
            return 0
        emit_info(f"Restarting {len(unique_units)} service(s) of packages "
                  f"changed since this boot: {', '.join(unique_units)}")
        results = run_restart_services(unique_units)
        return _render_restart_results(results)

    if args.services:
        critical = [u for u in args.services if is_session_critical(u)]
        if critical:
            emit_warn(
                "these unit(s) carry the login session; restarting them "
                "ends or breaks the current session: " + ", ".join(critical)
            )
        emit_info(f"Restarting {len(args.services)} service(s): "
                  f"{', '.join(args.services)}")
        results = run_restart_services(args.services)
        return _render_restart_results(results)

    # No flag, no positional — print usage hint.
    print("  Usage: pkm restart-services [--list | --all | <service>...]")
    print("    --list       Classify the packages changed since this boot")
    print("    --all        Restart the running units of packages upgraded since this boot")
    print("    <service>    Restart specific systemd unit name(s)")
    return 0


def archive_pkginfo(path):
    """The ``.PKGINFO`` key/value pairs inside an .igos archive, or None.

    None means the file could not be read as an archive carrying package
    metadata — a truncated download, a directory, something that is not a
    tarball at all. The caller treats that as "this is not the archive I am
    looking for", never as "close enough".
    """
    import tarfile

    try:
        with tarfile.open(str(path)) as tf:
            member = None
            for candidate in ("./.PKGINFO", ".PKGINFO"):
                try:
                    member = tf.getmember(candidate)
                    break
                except KeyError:
                    continue
            if member is None:
                return None
            body = tf.extractfile(member)
            if body is None:
                return None
            fields = {}
            for line in body.read().decode("utf-8", "replace").splitlines():
                if "=" in line:
                    key, _, value = line.partition("=")
                    fields.setdefault(key.strip(), value.strip())
            return fields or None
    except (OSError, IOError, tarfile.TarError, UnicodeError):
        return None


def _archive_matches_installed_build(db, name, archive_path):
    """Is this archive EXACTLY the build the database records for `name`?

    Returns (verdict, detail): verdict is "match", "differs" or
    "unrecorded", and detail is the sentence a person reads.

    WHAT "THE INSTALLED BUILD'S RECORDED IDENTITY" IS, read off the schema
    rather than assumed: pkm records no archive-level sha256 anywhere. The
    installed table carries `manifest_sha256` — the hash of the TEXT
    MANIFEST's bytes, not of any archive — and nothing else that could
    stand for the archive a build came from. What it does record, for every
    installed build, is the sha256 of each file that build deployed, in the
    `files` table and in the text manifest beside it. That set IS the
    recorded identity of the installed build, and it is what an archive is
    compared against here.

    Every regular file the archive carries is hashed and matched against
    the recorded hash for its path. A member the record does not hold, a
    member whose bytes differ, or a recorded file the archive does not
    carry, each make the archive a different build — which is the case this
    exists for: an archive measured on an installed machine at the same
    version and release as the installed package, carrying a function twice
    that was absent on disk.

    A build with no recorded content at all — no file rows, or rows with no
    hash — is "unrecorded", NOT "match". Identity cannot be asserted from
    an absence of evidence, and the caller re-deploys rather than claiming
    the two are the same.

    Directories, hook-generated files and the archive's own metadata are
    not compared: a directory carries no content, a hook-generated file was
    never in the payload (it is created on the machine, and verify already
    excludes it from content checks for the same reason), and .PKGINFO is
    the archive's own description of itself.
    """
    import hashlib
    import tarfile

    recorded = db.get_file_checksums(name)
    generated = {
        r["path"] for r in db.get_files(name) if r.get("source") == "helper"
    }
    comparable = {p: h for p, h in recorded.items()
                  if h and p not in generated}
    if not comparable:
        return ("unrecorded", (
            f"the database records no file content for the installed "
            f"{name}: {len(recorded)} file(s) are owned and none carries a "
            f"recorded hash"))

    seen = set()
    try:
        with tarfile.open(str(archive_path)) as tf:
            for member in tf:
                if not member.isfile():
                    continue
                path = member.name.lstrip("./").lstrip("/")
                if path in (".PKGINFO", "PKGINFO") or path.startswith(".INSTALL"):
                    continue
                if path in generated:
                    continue
                expected = comparable.get(path)
                if expected is None:
                    if path in recorded:
                        continue  # owned, but no hash was ever recorded for it
                    return ("differs", (
                        f"the archive carries {path}, which the installed "
                        f"{name} does not own"))
                h = hashlib.sha256()
                fh = tf.extractfile(member)
                if fh is None:
                    continue
                for chunk in iter(lambda: fh.read(1 << 16), b""):
                    h.update(chunk)
                if h.hexdigest() != expected:
                    return ("differs", (
                        f"{path} in the archive is not the installed build's "
                        f"file: archive sha256 {h.hexdigest()}, recorded "
                        f"{expected}"))
                seen.add(path)
    except (OSError, tarfile.TarError) as e:
        return ("unrecorded",
                f"the archive could not be read for comparison: {e}")

    missing = sorted(set(comparable) - seen)
    if missing:
        return ("differs", (
            f"the installed {name} owns {len(missing)} file(s) the archive "
            f"does not carry, starting with {missing[0]}"))
    return ("match", f"{len(seen)} file(s) compared by sha256")


def _archive_is(path, name, version, release):
    """True when this archive's own .PKGINFO names exactly this build."""
    fields = archive_pkginfo(path)
    if not fields:
        return False
    try:
        archive_release = int(fields.get("pkgrel", "") or 0)
    except ValueError:
        return False
    return (
        fields.get("pkgname") == name
        and fields.get("pkgver") == version
        and archive_release == int(release or 1)
    )


def rollback_archive_matches_its_name(path):
    """(ok, reason) — does this rollback file carry the build its name claims?

    A rollback file is named ``<name>-<version>-<release>.igos.tar.gz``. Read
    the release out of the file's own .PKGINFO and compare. Anything that
    cannot be read is not ok: an unreadable rollback target is not a rollback
    target.

    Returns the reason as plain text for printing beside the filename, so a
    person is told which release the file actually carries rather than being
    left to guess why it was refused.
    """
    path = Path(path)
    stem = path.name
    for suffix in (".igos.tar.gz",):
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
    claimed_release = stem.rpartition("-")[2]
    fields = archive_pkginfo(path)
    if not fields:
        return False, (
            f"{path.name} could not be read as a package archive, so what it "
            f"would restore is unknown"
        )
    actual = fields.get("pkgrel", "?")
    if actual != claimed_release:
        return False, (
            f"{path.name} carries release {actual}, not the release "
            f"{claimed_release} its name claims"
        )
    return True, f"{path.name} carries release {actual}, as its name says"


def _save_rollback_archive(name, version, release):
    """Q1 (O-007): keep the archive of the release being replaced, so an
    upgrade that fails can be undone to the build the machine actually had.

    THE COPY IS THAT RELEASE OR IT IS NOTHING. Measured on installed machines
    2026-09-19: /var/cache/pkm/rollback/ held four pkm archives named -71,
    -73, -76 and -86 that were byte-identical and all carried pkgrel=73, and
    five intergen archives named -245 through -285 that all carried pkgrel=248.
    The destination name was built from the release being replaced while the
    source was taken from the download cache on filename alone — and the live
    index publishes RELEASE-LESS filenames, so the file that always matched was
    whatever build the mirror last served. The name asserted one release, the
    bytes were another, and the file exists precisely to be restored from by
    someone whose upgrade has already failed. A safety net that names a release
    it does not carry is worse than no net, because it is believed.

    So the source is now qualified by the archive's OWN .PKGINFO, not by its
    filename, and no file is written when nothing qualifies.

    Args:
        name: package name.
        version: version string of the currently-installed package.
        release: integer release counter (defaults to 1 if unset).

    Returns:
        (Path, sha256) tuple for the rollback archive on success — the
        sha is computed from the saved copy at save time so a later
        rollback install can re-verify the archive was not swapped in
        the save-to-restore window — or None when no archive carrying
        this exact build is cached. Caller treats None as "rollback
        unavailable" and says so on the transaction.
    """
    import shutil

    src = _cached_old_archive(name, version, release)
    if src is None:
        return None
    try:
        REPO_ROLLBACK_DIR = repo_rollback_dir()
        REPO_ROLLBACK_DIR.mkdir(parents=True, exist_ok=True)
        # Destination keeps the fully-qualified name regardless of which
        # cache shape matched, so `cache clean --rollback`'s
        # name-version-release parsing sees one consistent shape. The name
        # is safe to build from the arguments now: _cached_old_archive has
        # already proven the bytes carry this release.
        dest = (REPO_ROLLBACK_DIR
                / f"{name}-{version}-{int(release or 1)}.igos.tar.gz")
        shutil.copy2(str(src), str(dest))
        return dest, _sha256(str(dest))
    except (OSError, IOError):
        return None


def _cached_old_archive(name, version, release):
    """The pkg-cache Path holding THIS EXACT BUILD's archive, or None.

    The cache is written by repo.download_package under the signed index's
    `filename` field, and the live index publishes RELEASE-LESS names
    (`acl-2.3.2.igos.tar.gz`).

    The population behind that statement: every entry of the served signed
    repository index, InterGenOS.db — the whole index, not a sample. The
    property counted is each entry's `filename`, which in every entry is
    exactly <name>-<version>.igos.tar.gz and carries no release. Measured
    2026-08-21 at 1,126 entries; re-derived 2026-09-22 against a machine's
    synced copy (index generated 2026-09-03): 1,126 entries, 1,126
    release-less, 0 otherwise. To re-derive, read the index with gzip + json
    and compare each entry's filename against <name>-<version>.igos.tar.gz;
    a filename-shape regular expression gets this wrong, because seventeen
    entries carry a date or hyphenated upstream version
    (dialog-1.3-20260107, re2-2025-11-05, imagemagick-7.1.2-13) whose tail
    reads as a release suffix and is not one.

    An earlier lookup built only the release-qualified name, which the cache
    therefore never contained, so the rollback save missed on every upgrade;
    adding the release-less shape made it hit, and made it hit the WRONG FILE
    — the mirror's current build for that version, whatever release that is.

    Both shapes are still checked, most-specific first, and each candidate is
    then read: it qualifies only when its own .PKGINFO names this package,
    this version and this release. A filename is a claim; the .PKGINFO is the
    file saying what it is.
    """
    REPO_PKG_CACHE = repo_pkg_cache()

    for archive_name in candidate_filenames(
            name, version, int(release or 1)):
        src = REPO_PKG_CACHE / archive_name
        if src.exists() and _archive_is(src, name, version, release):
            return src
    return None


def _render_restart_results(results):
    """Print per-unit success/failure summary for a restart batch.

    Args:
        results: dict {unit_name: success_bool} from run_restart_services.

    Returns:
        0 if every unit succeeded; 1 if any failed (so the caller can
        propagate as the process exit code).
    """
    successes = [u for u, ok in results.items() if ok]
    failures = [u for u, ok in results.items() if not ok]
    if successes:
        emit_info(f"Restarted: {', '.join(successes)}")
    if failures:
        emit_error(f"failed to restart: {', '.join(failures)}")
        return 1
    return 0


def _vr_str(version, release=1):
    """Render a package's full identity as 'version-release'.

    Release matters: a same-version mirror republish only advances `release`,
    so showing the version alone makes a real upgrade render as a no-op
    ('0.1.0 -> 0.1.0') at the confirmation gate (PKM-A06). An absent release
    is the schema default 1; a malformed one is shown verbatim rather than
    masked, so the anomaly is visible.
    """
    try:
        rel = int(release) if release is not None else 1
    except (TypeError, ValueError):
        rel = release
    return f"{version}-{rel}"


def _new_packages_of(db, repo, upgradable):
    """What these upgrades bring in beside themselves.

    Returns ``(needed, refused)``: for each upgrade the packages its new
    release needs and this machine lacks, in install order, as the index
    lists them now; and the upgrades that cannot be planned, with the reason.
    """
    needed, refused = {}, {}
    for _, remote in upgradable:
        found = {}
        for dep in remote.get("depends") or []:
            if db.get_installed(dep):
                continue
            ok, chain = repo.resolve_dependencies(dep, db)
            if not ok:
                refused[remote["name"]] = (
                    f"its new release needs '{dep}', and that cannot be "
                    f"resolved: {chain}")
                break
            found.update((n, dict(repo.get_package(n) or {}, name=n)) for n in chain)
        else:
            needed[remote["name"]] = list(found.values())
    return needed, refused


def _each_once(needed):
    """The new packages of a plan, each once, in install order."""
    return list({d["name"]: d for chain in needed.values() for d in chain}.values())


def _refuse_to_loop(move, name="pkm"):
    emit_error(
        f"{name} is still upgradable after its update "
        f"({move}); refusing to loop. Run `pkm upgrade {name}` "
        "alone and read its output."
    )
    sys.exit(1)


def _did_not_upgrade(db, failed, asked, previous, restored_unfinished=()):
    """Only an intact old build can be retried with the same upgrade.

    A stopped or absent package already has its recovery above. A failure
    after deployment can leave a new build too.
    An earlier process may have handed over a refusal before any write.
    """
    record = journal.standing(db, install_root())
    names = []
    for name in failed:
        if record and record.get("package") == name:
            continue
        row = db.get_installed(name)
        if not row:
            continue
        reason = row.get("degraded")
        if reason:
            if name in restored_unfinished:
                emit_error(
                    f"{name} is back at {txn.format_vr(row)} from the rollback "
                    f"cache, but its install did not finish ({reason}). "
                    f"{_unfinished_advice(name, reason)}")
            else:
                emit_error(_unfinished_update(row))
            continue
        if name in previous and txn.format_vr(row) != txn.format_vr(previous[name]):
            continue
        names.append(name)
    if not names:
        return 1
    emit_error(
        f"{len(names)} of {asked} package(s) did not upgrade: "
        f"{', '.join(names)}. The reason is above; once that is put right, run "
        f"the same upgrade command again."
        + (" Until then this machine starts with its old boot image."
           if "linux-kernel" in names else "")
    )
    return 1


def _say_what_is_held(names):
    if names:
        emit_info(f"Excluded (held): {', '.join(names)} "
                  f"(use --ignore-holds to override)")


def _topological_upgrade_order(upgradable, kernel_last_name=None):
    """Order the upgrade queue so each package's in-queue deps upgrade first.

    Kahn topological sort over the in-queue package names, using repo-index
    runtime-dependency edges (remote_pkg["depends"]) restricted to names that
    are themselves in the queue — a dep already installed (or not being
    upgraded) imposes no intra-queue ordering constraint. Within a topological
    rank, ready nodes are emitted ALPHABETICALLY so the order is fully
    deterministic (stable plan output, reproducible execution).

    A correct repo graph is acyclic; a corrupt or hand-edited index could
    declare a runtime-dependency cycle, which cannot be topologically ordered.
    Cycle nodes are grouped by connected component, each group sorted
    alphabetically, and the groups appended (alphabetically by first member)
    after the acyclic prefix — the upgrade still proceeds and the caller
    loud-notes each cycle group.

    Args:
        upgradable: list of (installed_pkg, remote_pkg) tuples.
        kernel_last_name: when set (only for an AUTHORIZED kernel replacement
            present in the queue), that package is forced to the very end
            regardless of topological rank, so a mid-queue failure never
            strands the system on a half-swapped kernel.

    Returns:
        (ordered, cycle_groups):
          ordered — the input tuples reordered for execution.
          cycle_groups — list[list[str]] of name groups in a dependency cycle
            (empty when the graph is acyclic).
    """
    by_name = {p["name"]: (p, r) for p, r in upgradable}
    names = set(by_name)

    # deps[x] = in-queue packages x depends on (must upgrade before x).
    # The sort itself is the shared pkm.deporder implementation — the ONE
    # sorter (Forge's install ordering consumes the same one; a second
    # implementation here is exactly the drift class that left Forge
    # alphabetical while upgrades were ordered).
    deps = {
        name: [d for d in (remote.get("depends", []) or [])]
        for name, (_, remote) in by_name.items()
    }
    from .deporder import topological_order
    ordered_names, cycle_groups = topological_order(names, deps)

    if kernel_last_name and kernel_last_name in names:
        ordered_names = [n for n in ordered_names if n != kernel_last_name]
        ordered_names.append(kernel_last_name)

    ordered = [by_name[n] for n in ordered_names]
    return ordered, cycle_groups


def _reinstall_reason(installed_pkg, remote_pkg):
    """Why pkm upgrade offers a package again at the build it already has, or
    None: its row carries the unfinished mark (an install, an upgrade or a
    reinstall that stopped before its end), and the repository carries that
    same build. The reinstall runs the work again; a finished one clears the
    mark. A row a failed critical hook left degraded is not offered: its cause
    (a signing that needs its passphrase in hand, for one) stands until the
    person acts, and pkm upgrade would fail on it again each time."""
    reason = installed_pkg.get("degraded")
    if not is_unfinished_install(reason):
        return None
    try:
        same = (str(installed_pkg["version"]) == str(remote_pkg["version"])
                and int(installed_pkg.get("release") or 1)
                == int(remote_pkg.get("release") or 1))
    except (KeyError, TypeError, ValueError):
        return None
    if not same:
        return None
    return "its last install did not finish"


def _repository_upgrade_candidates(db, repo, args, *, remaining=None, installed=None):
    """The upgrade queue from the signed index: every installed package the
    repository carries a newer (or, with --allow-downgrade, different) build
    of, filtered to the named packages, the security flag and the holds.
    Returns ``(upgradable, held_excluded_names)``. The command decides
    whether an empty queue means that all installs are finished.
    """
    from .version import is_upgradable, VersionParseError
    allow_downgrade = getattr(args, "allow_downgrade", False)
    ignore_holds = getattr(args, "ignore_holds", False)
    held_set = set(db.list_held())
    # O-010: route (version, release) compare through pkm.version so that
    # 1.10 sorts above 1.9, release-suffix bumps are detected, and the
    # downgrade case requires explicit --allow-downgrade.
    if installed is None:
        installed = db.list_installed()
    if not installed:
        _require_package_list(repo, remaining=remaining)
    upgradable = []
    # Packages the repository would move BACKWARDS. Without --allow-downgrade
    # these are correctly not upgraded — but they were also silently dropped,
    # so naming one explicitly produced "nothing to upgrade" with no reason
    # given. Collected here and reported below for anything the user named.
    downgrade_blocked = []

    for pkg in installed:
        try:
            remote = repo.get_package(pkg["name"])
        except (OSError, IndexFormatError) as exc:
            _say_the_index_could_not_be_read(
                exc, f"Upgrades could not be checked for {pkg['name']}.",
                remaining=remaining)
            sys.exit(1)
        if not remote:
            # A missing entry only means this package is absent after
            # a list was loaded. Check before moving to the next name.
            _require_package_list(repo, remaining=remaining)
            continue
        try:
            if is_upgradable(pkg, remote, allow_downgrade=allow_downgrade):
                upgradable.append((pkg, remote))
                continue
        except VersionParseError as e:
            emit_warn(f"cannot compare versions for {pkg['name']}: {e}")
            continue
        # The same build again, when the row says its install is not whole:
        # passing it over as current would leave the mark standing with no
        # command that offers to clear it.
        if _reinstall_reason(pkg, remote):
            upgradable.append((pkg, remote))
            continue
        _d = txn.downgrade_decision(
            pkg["name"], pkg, remote, allow_downgrade=allow_downgrade)
        if _d.kind == "refuse":
            downgrade_blocked.append((pkg["name"], _d))

    # Q7 (O-030): --security-only restricts candidates to repo entries
    # flagged security=true (set by generate-repodb.py from docs/
    # governance/security-advisories.yml). Applied before held-filter so
    # the held-skip notice only mentions held packages that WOULD have
    # been security-eligible — keeps the user signal sharp.
    security_only = getattr(args, "upgrade_security_only", False)
    if security_only:
        upgradable = [(i, r) for i, r in upgradable if r.get("security")]
        if not upgradable:
            emit_info(
                "No newer security-flagged build was selected."
            )
            return [], []

    held_excluded_names = []
    if args.packages:
        # Filter to requested packages
        names = set(args.packages)
        # A named package the repository would move BACKWARDS gets the reason,
        # with both version-releases, instead of vanishing into "nothing to
        # upgrade". Same guard as install and reinstall, same override.
        for _name, _d in downgrade_blocked:
            if _name in names:
                emit_error(_d.message)
        # Q9: explicit-named upgrade of a held package fails loud unless
        # --ignore-holds. Avoids the "I asked for nginx and got nothing"
        # silent skip.
        if not ignore_holds:
            held_requested = names & held_set
            if held_requested:
                listed = ", ".join(sorted(held_requested))
                verb = "is" if len(held_requested) == 1 else "are"
                emit_error(
                    f"{listed} {verb} held. Run `pkm unhold <name>` "
                    f"first, or pass --ignore-holds to override (intended "
                    f"for emergency security upgrades only)."
                )
                sys.exit(1)
        upgradable = [(i, r) for i, r in upgradable if i["name"] in names]
    elif not ignore_holds:
        # Q9: --all `pkm upgrade` filters held packages with informational
        # notice. --ignore-holds bypasses for emergency security override.
        held_excluded_names = sorted(
            p["name"] for p, _ in upgradable if p["name"] in held_set
        )
        if held_excluded_names:
            upgradable = [
                (i, r) for i, r in upgradable if i["name"] not in held_set
            ]

    if not upgradable and held_excluded_names:
        emit_info(
            f"Nothing to upgrade — the only candidates "
            f"({', '.join(held_excluded_names)}) are held. Run "
            f"`pkm unhold <name>` to release, or pass --ignore-holds."
        )
    return upgradable, held_excluded_names


def _local_archive_upgrade_candidates(db, repo, args, archive):
    """The upgrade queue for `pkm upgrade <name> --archive <file>`: exactly
    one installed package, replaced from the given local archive.

    Origin: a package built ahead of the mirror had no honest way onto a
    machine that already carried it. `pkm install --archive` refuses an
    installed package by design; `upgrade` and `reinstall` resolve only from
    the signed index. The pre-mint installed-gate record — a freshly built
    assistant archive deployed onto a real installed machine — was blocked
    on exactly that (2026-08-27), and remove-then-install, the only way
    through, discards the downgrade guard, the restore point and the
    rollback copy this path carries.

    Everything below is checked BEFORE anything is planned or touched, and
    every refusal names what it saw:
      - one name, no --all, no --security-only;
      - the package is installed and not superseded; a hold is honoured
        exactly as the repository path honours it;
      - the file is readable and carries a .PKGINFO that names THIS package
        (an archive of another package is refused — the sibling-archive
        class the pre-r13 reinstall resolver fell into);
      - the trust gate `pkm install --archive` applies: strict (default) and
        repo-only need the signed index to carry this exact archive; loose
        proceeds with the warning;
      - the direction: an older build refuses and names both numbers,
        --allow-downgrade permits it and says so, the same build is nothing
        to do;
      - every runtime dependency the archive declares is already installed.
        This command fetches nothing from the repository: a local build's
        dependencies are the person's to install first, in the open.
    The candidate entry carries ``local_archive`` so the shared transaction
    code takes the file instead of downloading, and ``sha256`` so the
    install-time re-hash gate covers the file between here and the extract.
    """
    if getattr(args, "upgrade_all", False):
        emit_error(
            "--archive names one file for one package; it cannot be "
            "combined with --all. Nothing was changed."
        )
        sys.exit(1)
    if getattr(args, "upgrade_security_only", False):
        emit_error(
            "--archive names one file for one package; --security-only "
            "selects from the repository index and cannot be combined with "
            "it. Nothing was changed."
        )
        sys.exit(1)
    if len(args.packages) != 1:
        emit_error(
            f"--archive upgrades exactly one package: name it once "
            f"(`pkm upgrade <name> --archive {archive}`). Nothing was changed."
        )
        sys.exit(1)
    name = args.packages[0]

    existing = db.get_installed(name)
    if not existing:
        emit_error(
            f"{name} is not installed; `pkm upgrade --archive` moves an "
            f"installed package forward. To install it from this archive: "
            f"`pkm install {name} --archive {archive}`. Nothing was changed."
        )
        sys.exit(1)
    if existing.get("superseded_by"):
        emit_error(
            f"{name} {txn.format_vr(existing)} was superseded by "
            f"{existing['superseded_by']}; there is no installed package to "
            f"move forward. Nothing was changed."
        )
        sys.exit(1)
    if name in set(db.list_held()) and not getattr(args, "ignore_holds", False):
        emit_error(
            f"{name} is held. Run `pkm unhold {name}` first, or pass "
            f"--ignore-holds to override (intended for emergency security "
            f"upgrades only)."
        )
        sys.exit(1)

    path = Path(archive)
    # The file is opened ONCE and held (hold_named_archive): the hash, the
    # header read here and every step of the transaction read the private
    # copy, never the path again. The words name the file the person named.
    try:
        held = hold_named_archive(path, root=install_root())
    except NamedArchiveRefused as e:
        emit_error(str(e))
        sys.exit(1)
    archive_sha, archive_size = held.sha256, held.size
    try:
        meta = _read_package_meta(held.path)
    except ArchiveReadError as e:
        emit_error(f"cannot read archive {path}: {e}. Nothing was changed.")
        sys.exit(1)
    if not meta:
        emit_error(
            f"{path} carries no .PKGINFO, so the package it holds cannot be "
            f"established; a build from the project's own build tool always "
            f"carries one. Nothing was changed."
        )
        sys.exit(1)
    if meta.get("name") != name:
        emit_error(
            f"{path} names the package {meta.get('name') or '?'} "
            f"{txn.format_vr(meta)}, not {name}. An archive replaces only the "
            f"package it was built as. Nothing was changed."
        )
        sys.exit(1)
    if not meta.get("version"):
        emit_error(
            f"{path} states no version for {name}; its build cannot be "
            f"compared with the installed {txn.format_vr(existing)}. Nothing "
            f"was changed."
        )
        sys.exit(1)
    candidate = {
        "name": name,
        "version": meta["version"],
        "release": meta.get("release", 1),
        "sha256": archive_sha,
        "size": archive_size,
        "depends": [d for d in (meta.get("depends") or []) if isinstance(d, str)],
        "local_archive": str(held.path),
        "local_archive_named": str(path),
    }

    emit_info(f"Archive: {path}")
    emit_info(f"SHA256:  {archive_sha}")
    # The trust gate `pkm install --archive` applies, same modes, same words.
    trust_mode = _archive_trust_mode(args)
    repo_pkg = None
    try:
        repo_pkg = repo.get_package(name)
    except OSError as e:
        # The ONE failure that genuinely means "there is no entry to compare
        # this archive against": the index could not be read. It is reported as
        # a failure and the command carries on to the trust gate below, which
        # refuses under strict and repo-only — an unreadable index is not the
        # same fact as a package the index has never heard of, and a person told
        # the second when the first is true cannot act on it.
        #
        # It was a bare `except Exception` until 2026-09-30: the unfixed half of
        # a pair. The install path's identical shape was measured and narrowed on
        # 2026-09-19, when a TypeError raised inside the lookup arrived here as
        # an absent entry, the refusal lost its reason and nothing anywhere
        # reported an error. This path renamed every error the same way, so a
        # programming error in the lookup vanished and an unreadable index was
        # announced as a package the index does not list. An error that reports
        # itself as an ordinary absence is a silent failure; everything that is
        # not an unreadable index now travels with its own message.
        #
        # The words are this path's own, as the gate's refusals are: it names the
        # archive it cannot check, and it does not say "Nothing was changed",
        # because nothing has been decided yet.
        emit_error(
            f"the repository index could not be read ({type(e).__name__}: "
            f"{e}); this archive cannot be checked against the index entry "
            f"for {name}"
        )
        repo_pkg = None
    # H3: the gate is _explicit_archive_trust; this path's words are its own.
    standing, permitted = _explicit_archive_trust(repo_pkg, archive_sha, trust_mode)
    repo_match = standing == ARCHIVE_TRUST_MATCHES
    if repo_match:
        emit_info(
            f"sha256 matches the repository index for {name} "
            f"{txn.format_vr(repo_pkg)}"
        )
    elif standing == ARCHIVE_TRUST_CONTRADICTED:
        emit_warn(
            f"archive sha256 does not match the repository index entry for "
            f"{name} {txn.format_vr(repo_pkg)}: archive {archive_sha}, "
            f"index {repo_pkg['sha256']}"
        )
    if not permitted:
        if trust_mode not in ARCHIVE_TRUST_MODES:
            emit_error(
                f"--archive-trust={trust_mode!r} is not a trust mode this build "
                f"recognises ({', '.join(ARCHIVE_TRUST_MODES)}). Nothing was "
                f"changed."
            )
        elif trust_mode == "repo-only":
            emit_error(
                "--archive-trust=repo-only requires archive SHA256 to match the "
                "repository index. Use --archive-trust=loose to override. "
                "Nothing was changed."
            )
        else:
            emit_error(
                "--archive-trust=strict requires SHA256 match against repository "
                "index. Use --archive-trust=loose to override. Nothing was "
                "changed."
            )
        sys.exit(1)
    if trust_mode == "loose":
        emit_warn(
            "--archive-trust=loose — skipping repo verification. Verify "
            "SHA256 independently before trusting this archive."
        )

    _, refusal = archive_preflight(
        name, held.path, expected_sha256=archive_sha, root=install_root(),
        check_payload=True)
    if refusal:
        emit_error(f"{refusal}\nNothing was removed — {name} "
                   f"{txn.format_vr(existing)} is still installed.")
        sys.exit(1)

    # Direction: the same guard, the same override, the same words as the
    # repository path.
    decision = txn.downgrade_decision(
        name, existing, candidate,
        allow_downgrade=getattr(args, "allow_downgrade", False))
    if not decision.ok:
        emit_error(decision.message)
        sys.exit(1)
    if decision.kind == "same":
        # THE VERSION AND RELEASE BEING EQUAL IS NOT THE SAME BUILD.
        #
        # This branch used to decide by version comparison alone and print
        # "exactly the archive's build" for any archive whose numbers
        # matched. Measured on an installed machine: an archive at the same
        # version and release as the installed package, whose content
        # differed from what was on disk — a function present twice in the
        # archive and absent on the machine — was answered "nothing to do".
        # A person who has just built that archive and is deploying it is
        # told, wrongly, that the machine already has it.
        #
        # So the claim is now checked before it is made, against the only
        # record of the installed build's content that exists (see
        # _archive_matches_installed_build). Identical: nothing to do, as
        # before. Different, or not establishable: the archive is deployed,
        # and the reason is stated. Deploying is the fail-closed direction —
        # the person named this file and asked for it to be installed.
        #
        # The comparison reads the held copy, as every step after the hold
        # does: opening the named path again here would read whatever the path
        # reaches now (a link, a FIFO, another build), not the bytes the trust
        # gate and the preflight judged.
        _verdict, _detail = _archive_matches_installed_build(db, name, held.path)
        _why = _reinstall_reason(existing, candidate)
        if _verdict == "match" and _why:
            emit_warn(
                f"{txn.describe_subject(name, existing)} is installed at "
                f"exactly the archive's build ({_detail}), but {_why}. "
                f"Reinstalling it from the archive runs that work again.")
            return [(existing, candidate)], []
        if _verdict == "match":
            emit_info(
                f"{txn.describe_subject(name, existing)} is already "
                f"installed at exactly the archive's build ({_detail}). "
                f"Nothing to do; nothing was changed."
            )
            return [], []
        if _verdict == "differs":
            emit_warn(
                f"{name} {txn.format_vr(existing)} is installed at this "
                f"version and release, but the archive is NOT the installed "
                f"build: {_detail}. Deploying the archive."
            )
        else:
            emit_warn(
                f"{name} {txn.format_vr(existing)} is installed at this "
                f"version and release, but whether it is the archive's build "
                f"cannot be established: {_detail}. Deploying the archive."
            )
        return [(existing, candidate)], []
    if decision.kind == "downgrade":
        emit_warn(decision.message)

    missing = sorted(d for d in candidate["depends"] if not db.get_installed(d))
    if missing:
        emit_error(
            f"{name} {txn.format_vr(candidate)} declares runtime "
            f"dependencies that are not installed: {', '.join(missing)}. A "
            f"local archive's dependencies are not fetched from the "
            f"repository by this command; install them first "
            f"(`sudo pkm install {' '.join(missing)}`), then re-run. Nothing "
            f"was changed."
        )
        sys.exit(1)

    emit_info(
        f"Upgrading {txn.describe_change(name, existing, candidate)} from "
        f"the local archive"
    )
    return [(existing, candidate)], []


def _load_own_modules_before_replacement():
    """Load every module of this package into the running process NOW.

    When the package being replaced is pkm itself, the files under the
    package directory change while this process is still running the
    transaction. Python loads a module the first time it is imported; the
    steps after the replacement (the next-steps block, the advisory refresh,
    the configuration summary) import modules of their own, and an import
    that first happens AFTER the files moved would load the NEW release's
    module into the OLD release's process — a transaction finishing on code
    it did not start with. Loading everything first keeps the whole
    transaction on one release; the next invocation runs the new one.
    Returns the number of modules loaded.
    """
    import importlib
    import pkgutil
    package = sys.modules[__package__]
    count = 0
    for module in pkgutil.iter_modules(package.__path__):
        if module.name == "__main__":
            continue
        importlib.import_module(f"{__package__}.{module.name}")
        count += 1
    return count


def _print_upgrade_plan_summary(upgradable, held_excluded_names, db, new_packages=()):
    """Q3: structured plan summary printed before the confirmation gate.

    Args:
        upgradable: list of (installed_pkg, remote_pkg) tuples.
        held_excluded_names: list of held package names that were filtered.
        db: PackageDB for per-package file_list lookups (Q5 classification).
        new_packages: everything the upgrades bring in beside themselves.
    """
    from .services import classify_restart_requirement, format_next_steps

    n = len(upgradable)
    print(f"  Upgrade plan: {n} package(s)")
    for installed_pkg, remote_pkg in upgradable:
        _why = _reinstall_reason(installed_pkg, remote_pkg)
        print(
            f"    {installed_pkg['name']:30s} "
            f"{_vr_str(installed_pkg['version'], installed_pkg.get('release', 1)):15s}"
            f" -> {_vr_str(remote_pkg['version'], remote_pkg.get('release', 1))}"
            + (f"  (reinstall: {_why})" if _why else "")
        )

    # Download size summary — sum repo-declared sizes for packages where
    # the repo index provides one. Missing size is treated as 0 (no warn).
    # A local archive is not downloaded: it is named with its own size.
    total_size = sum(int(r.get("size") or 0)
                     for r in [*(r for _, r in upgradable), *new_packages]
                     if not r.get("local_archive"))
    if total_size > 0:
        mb = total_size / (1024 * 1024)
        print(f"  Download size: ~{mb:.1f} MiB")
    for _, r in upgradable:
        if r.get("local_archive"):
            mb = int(r.get("size") or 0) / (1024 * 1024)
            shown = r.get("local_archive_named") or r["local_archive"]
            print(f"  Local archive: {shown} (~{mb:.1f} MiB)")

    _say_what_is_held(held_excluded_names)

    # O-005: every new package the upgrades bring in, so the user knows what
    # they're consenting to before the [y/N] prompt.
    if new_packages:
        emit_info("New dependencies to install: "
                  + ", ".join(p["name"] for p in new_packages))

    # Q5 / CUT-028: full-ladder pre-transaction ESTIMATE. Classify every upgrade
    # target and render it through the SAME classifier + renderer the
    # authoritative post-transaction block uses — reboot / restart-services /
    # relogin / active-now — instead of the coarse reboot+restart-only preview
    # this used to print. Classified against the CURRENTLY-installed file_list
    # (the new files are not on disk until the upgrade runs; service and
    # desktop-shell paths rarely change between versions, so this is a good
    # estimate). Marked as an estimate; the post-transaction Next-steps block,
    # classified from what actually landed, remains authoritative.
    classifications = []
    for installed_pkg, _ in upgradable:
        files = db.get_files(installed_pkg["name"])
        file_list = [
            f["path"] + ("/" if f["is_dir"] else "") for f in files
        ]
        classifications.append((
            installed_pkg["name"],
            classify_restart_requirement(
                installed_pkg["name"], file_list,
                declared_reboot_required=bool(
                    installed_pkg.get("reboot_required")),
            ),
        ))
    estimate_block = format_next_steps(classifications, estimate=True)
    if estimate_block:
        print(estimate_block)

    # Q4 sidecar reminder — which files it will be is known only once each
    # package is unpacked; the list stands at the end of the upgrade.
    emit_info(
        "Configuration files you changed are kept. Where the upgrade brings "
        "a new version, it is put beside yours and named at the end."
    )


def _removal_order(db, names):
    """The named packages, dependants before what they depend on.

    Within one transaction the order still matters: a package's own
    pre-remove hook runs while the things it depends on are still installed,
    which is the state that hook was written against. Anything the set does
    not settle keeps the order the person typed, so the command is
    predictable.
    """
    remaining = list(names)
    ordered = []
    # Each pass takes the packages nothing else still waiting depends on.
    while remaining:
        takeable = [
            n for n in remaining
            if not any(
                d["name"] in remaining and d["name"] != n
                for d in db.get_reverse_depends(n)
            )
        ]
        if not takeable:
            # A cycle among the named packages. Nothing here can order them,
            # and refusing would be worse than proceeding: they are all going.
            ordered.extend(remaining)
            break
        for n in takeable:
            ordered.append(n)
            remaining.remove(n)
    return ordered


def _confirm_remove(args, subject):
    """The removal's confirmation gate, on `pkm upgrade`'s rule.

    Returns True to proceed, False when the person declined. Exits 1 when
    there is no terminal and no --yes: silence is not consent, and removal is
    the direction that can unlink a file the package cannot put back. The
    refusal names BOTH flags, because a person who reached it wants one of two
    things — to proceed anyway, or to see the plan first — and a refusal that
    names only the first pushes everybody toward proceeding blind.

    A --dry-run never reaches here; a preview changes nothing, so there is
    nothing to confirm.
    """
    if getattr(args, "remove_yes", False):
        return True
    if not sys.stdin.isatty():
        emit_error(
            f"stdin is not a tty, so nobody can confirm removing {subject}. "
            f"Pass --yes to confirm non-interactively, or --dry-run to see "
            f"what the removal would take off this machine without changing "
            f"anything."
        )
        sys.exit(1)
    try:
        answer = input(f"  Remove {subject}? [y/N] ").strip().lower()
    except EOFError:
        answer = ""
    if answer not in ("y", "yes"):
        print("  Aborted. Nothing was removed.")
        return False
    return True


def _confirm_upgrade(args):
    """Q3 confirmation gate.

    Returns True if the upgrade should proceed; False if the user
    declined OR --dry-run was passed (preview only). Calls sys.exit(1)
    on non-tty stdin without --yes (hard error per dispatch text).
    """
    if getattr(args, "upgrade_dry_run", False):
        emit_info("--dry-run: plan only; nothing modified.")
        return False
    if getattr(args, "announce_signing", False) and sys.stdin.isatty():
        emit("Near the end you will be asked for the signing key passphrase "
             "you set at install. The question waits 15 minutes.")
    if getattr(args, "upgrade_yes", False):
        return True
    if not sys.stdin.isatty():
        emit_error(
            "stdin is not a tty. Pass --yes to confirm "
            "non-interactively, or --dry-run to preview without changes."
        )
        sys.exit(1)
    try:
        answer = input("  Proceed with upgrade? [y/N] ").strip().lower()
    except EOFError:
        answer = ""
    if answer != "y":
        print("  Aborted.")
        return False
    return True


def cmd_hold(db, args):
    """pkm hold <pkg>... — exclude packages from `pkm upgrade --all`.

    Exit code 0 if every named package was found and held; 1 if any
    name was not installed (already-held packages count as success).
    """
    any_failed = False
    for name in args.packages:
        if not db.get_installed(name):
            emit_error(f"{name} is not installed")
            any_failed = True
            continue
        db.set_held(name, held=True)
        emit_done(f"Held {name}")
    return 1 if any_failed else 0


def cmd_unhold(db, args):
    """pkm unhold <pkg>... — release a hold."""
    any_failed = False
    for name in args.packages:
        if not db.get_installed(name):
            emit_error(f"{name} is not installed")
            any_failed = True
            continue
        db.set_held(name, held=False)
        emit_done(f"Released {name}")
    return 1 if any_failed else 0


def cmd_mark(db, args):
    """pkm mark auto|manual <pkg>... — update install_reason."""
    reason = "dependency" if args.reason == "auto" else "manual"
    any_failed = False
    for name in args.packages:
        if not db.get_installed(name):
            emit_error(f"{name} is not installed")
            any_failed = True
            continue
        db.set_install_reason(name, reason)
        emit_done(f"Marked {name} as {args.reason} ({reason})")
    return 1 if any_failed else 0


def cmd_autoremove(db, args):
    """pkm autoremove [--yes] [--dry-run] — remove orphan dep-installed pkgs.

    Eligibility: install_reason='dependency' AND no currently-installed
    package depends on them. Manual-installed packages are NEVER touched.
    """
    stopped = _stopped_install_record(db)
    if stopped:
        print(_stopped_install_message(stopped))
        return 75
    orphans = db.find_orphan_packages()
    if not orphans:
        emit_info("No orphan packages to remove.")
        return 0

    emit_info(f"{len(orphans)} orphan package(s) eligible for removal:")
    for o in orphans:
        tier = f" [{o['tier']}]" if o.get("tier") else ""
        print(f"    {o['name']:30s} {o['version']:15s}{tier}")

    if getattr(args, "autoremove_dry_run", False):
        emit_info("--dry-run: nothing removed.")
        return 0

    if not getattr(args, "autoremove_yes", False):
        if not sys.stdin.isatty():
            emit_error(
                "stdin is not a tty; pass --yes to confirm "
                "non-interactively, or --dry-run to preview."
            )
            return 1
        try:
            answer = input("  Proceed with removal? [y/N] ").strip().lower()
        except EOFError:
            answer = ""
        if answer != "y":
            print("  Aborted.")
            return 0

    remover = PackageRemover(db)
    any_failed = False
    for o in orphans:
        ok, msg = remover.remove(o["name"], force=False)
        if ok:
            emit_info(f"Removed {txn.describe_subject(o['name'], o)}")
        else:
            emit_error(f"removing {o['name']}: {msg}")
            any_failed = True
    return 1 if any_failed else 0


def _known_owned_paths(db, root, name, version):
    """Every path `name` is known to own, from BOTH of pkm's records.

    The database file rows are the obvious source and are not sufficient on
    their own: a package whose rows are missing or incomplete has no rows to
    check, and a build chroot's database has carried exactly that damage
    (directory rows written with the wrong is_dir flag corpus-wide, release
    columns reset). The on-disk text manifest is the second, independent
    record of the same payload, so the union is what the package is known to
    own. Read before the removal, which unlinks the manifest.

    Returns root-relative paths with no leading or trailing slash.
    """
    from .database import MANIFEST_DIR, _parse_manifest

    paths = {f["path"].strip("/") for f in db.get_files(name)}
    if version:
        manifest = (Path(root) / MANIFEST_DIR.relative_to("/")
                    / f"{name}-{version}")
        try:
            parsed = _parse_manifest(manifest.read_text(errors="replace"))
        except OSError:
            parsed = None
        if parsed:
            paths |= {p.strip("/") for p in parsed.get("files", [])}
    return {p for p in paths if p}


def cmd_iso_prep(db, args):
    """pkm iso-prep --packages-from FILE [--yes] [--dry-run]

    Remove a list of packages from the system in a topologically-sound
    order that respects pkm's runtime-dep graph. Used by the live-ISO
    build pipeline to evict iso_include:false packages from the chroot
    before mksquashfs runs (Path-b of the D-014 ISO curation walked
    on 2026-05-28).

    Safety rules:
    - Names in the input list that aren't installed are skipped with a
      warning.
    - If any NOT-in-list installed package has a runtime dep on an IN-list
      package, ABORT. That's a metadata bug: an iso_include:true package
      cannot depend on an iso_include:false library because the library
      lives in the mirror, not the ISO. We surface it as a fixable build-
      time error rather than mask it via --force.
    - Removal order is consumers-first / libraries-last via Kahn's
      algorithm against the runtime-dep graph. PackageRemover.remove(...,
      force=False) refuses to remove anything still depended-on, so a
      wrong order would also abort mid-flight with a clear error.
    """
    path = Path(args.iso_prep_packages_from)
    if not path.is_file():
        emit_error(f"--packages-from file not found: {path}")
        sys.exit(1)

    candidates = []
    for line in path.read_text().splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        candidates.append(s)

    if not candidates:
        emit_info(f"No package names listed in {path} — nothing to do.")
        return 0

    installed = {p["name"]: p for p in db.list_installed()}
    targets = [n for n in candidates if n in installed]
    skipped_not_installed = [n for n in candidates if n not in installed]

    if skipped_not_installed:
        emit_info(
            f"{len(skipped_not_installed)} package(s) in input list not installed, "
            f"skipping:"
        )
        for n in skipped_not_installed[:5]:
            print(f"    {n}")
        if len(skipped_not_installed) > 5:
            print(f"    ... and {len(skipped_not_installed) - 5} more")

    if not targets:
        emit_info("No installed packages match the input list — nothing to remove.")
        return 0

    emit_info(f"{len(targets)} installed package(s) match the iso-prep list.")

    # Safety check: no iso_include:true (not-in-list) package should depend
    # on an iso_include:false (in-list) package. If found, ABORT.
    target_set = set(targets)
    cross_deps = []  # (consumer_name, dep_name)
    for pkg in db.list_installed():
        if pkg["name"] in target_set:
            continue
        for dep in db.get_depends(pkg["name"]):
            # PKM-A18: get_depends yields {"name","type"} — NOT "dep_name"
            # (that's the DB column). The old dep["dep_name"] raised KeyError on
            # the first dependency of any non-target package, crashing this
            # fail-closed cross-dep guard with an opaque traceback instead of
            # either passing or aborting with the metadata-bug message below.
            if dep["name"] in target_set:
                cross_deps.append((pkg["name"], dep["name"]))

    if cross_deps:
        emit_error(
            f"{len(cross_deps)} ISO-shipped package(s) depend on MIRROR-only "
            f"targets.\n"
            f"This is a metadata bug — an iso_include:true package cannot "
            f"depend on an iso_include:false library.\n"
            f"Fix by either flipping the library to iso_include:true (move "
            f"to ISO),\n"
            f"or flipping the consumer to iso_include:false (move to mirror)."
        )
        # Group + sort the offenders by consumer for readable output
        from collections import defaultdict
        by_consumer = defaultdict(list)
        for (consumer, dep) in cross_deps:
            by_consumer[consumer].append(dep)
        for consumer in sorted(by_consumer):
            deps_str = ", ".join(sorted(by_consumer[consumer]))
            print(f"    {consumer} -> {deps_str}", file=sys.stderr)
        sys.exit(1)

    # Topo-sort: Kahn's algorithm against the runtime-dep graph restricted
    # to the target set. Consumers (with no in-target rdeps) go first.
    remaining = set(targets)
    removal_order = []
    while remaining:
        ready = []
        for n in sorted(remaining):
            rdep_names = {r["name"] for r in db.get_reverse_depends(n)}
            if not (rdep_names & remaining):
                ready.append(n)
        if not ready:
            # Cycle within the target set — should not happen given cross-deps
            # check passed, but surface it loudly if it does.
            emit_error(
                f"removal-order topological sort stuck. "
                f"{len(remaining)} package(s) form a cycle:"
            )
            for n in sorted(remaining):
                print(f"    {n}", file=sys.stderr)
            sys.exit(1)
        removal_order.extend(ready)
        remaining -= set(ready)

    # Aggregate reclaimed-size estimate (uncompressed). Sizes can be NULL
    # chroot-wide (the build-time registration path does not populate
    # uncompressed_size), and summing NULLs as 0 printed "0.00 MB
    # reclaimed" over a multi-GB prune — a masked signal that helped the
    # F41 no-op-shaped log read as normal. Track the unknowns explicitly
    # and say so instead of reporting a confident zero.
    _known_sizes = [
        installed[n].get("uncompressed_size") for n in removal_order
        if installed[n].get("uncompressed_size")
    ]
    reclaimed_uncompressed = sum(_known_sizes)
    size_unknown_count = len(removal_order) - len(_known_sizes)

    # --dry-run mode: print plan + size estimate, exit 0
    if getattr(args, "iso_prep_dry_run", False):
        print(f"\n  --dry-run: removal plan ({len(removal_order)} packages):")
        for n in removal_order:
            sz = installed[n].get("uncompressed_size")
            if sz:
                print(f"    {n:40s} {sz / (1024 * 1024):8.2f} MB")
            else:
                print(f"    {n:40s}  size unrecorded")
        total_mb = reclaimed_uncompressed / (1024 * 1024)
        print(f"\n  Estimated reclaimed: {total_mb:.2f} MB uncompressed"
              + (f" (+{size_unknown_count} package(s) of unrecorded size)."
                 if size_unknown_count else "."))
        return 0

    if not getattr(args, "iso_prep_yes", False):
        if not sys.stdin.isatty():
            emit_error(
                "stdin is not a tty; pass --yes to confirm "
                "non-interactively, or --dry-run to preview."
            )
            return 1
        try:
            answer = input(
                f"\n  Proceed with removal of {len(removal_order)} package(s)? "
                f"[y/N] "
            ).strip().lower()
        except EOFError:
            answer = ""
        if answer != "y":
            print("  Aborted.")
            return 0

    remover = PackageRemover(db)
    failures = []
    # Ancestor closure of everything the prune removes, collected per package
    # BEFORE its rows go away — the post-pass below has no other way to know
    # which directories the prune touched once the file rows are gone.
    swept_candidates = set()
    # Every path each pruned package was KNOWN to own, kept per package so the
    # post-removal audit can attribute a survivor to the package that owned
    # it. Collected before the removal, because the removal takes both the
    # rows and the text manifest away.
    owned_by_target = {}
    for n in removal_order:
        for f in db.get_files(n):
            swept_candidates |= ancestor_chain(f["path"])
        owned_by_target[n] = _known_owned_paths(db, remover.root, n,
                                                installed[n].get("version"))
        # No pre-remove hook: this is the build-time prune of packages the
        # image never ships, and it runs inside the mint chroot, whose
        # /run, /proc and /sys belong to the build machine. A hook fired
        # here would act on the builder — stopping its services, unloading
        # its modules — for a package that was never in service on any
        # machine. Runtime hooks belong to real removals on real installs.
        ok, msg = remover.remove(n, force=False, run_pre_remove_hook=False)
        if ok:
            # Surface the remover's own message — it carries the actual
            # file count plus any retained/failed/preserved warnings. The
            # old bare "Removed {n}" line discarded all of it, which let a
            # row-only removal (0 files touched) read identically to a
            # real 16k-file prune in the build log (F41).
            emit_info(msg.replace("\n", "\n    "))
        else:
            emit_error(f"removing {n}: {msg}")
            failures.append((n, msg))

    if failures:
        emit_error(
            f"{len(failures)} removal(s) failed — chroot is in a partial state. "
            f"Inspect each error above and re-run after fixes."
        )
        return 1

    # Emptied-directory cleanup. Removing a package's files leaves its parent
    # chains behind as unowned skeletons: remove() sweeps each package's own
    # ancestors, but a chain usually only becomes empty once a LATER package
    # in the order is removed, by which time that sweep has already run. The
    # residue then ships — a pruned package's directory tree read as present
    # payload on a live evaluation, and 51 such chains needed manual
    # disposition at the shipping-tree ownership gate on the last candidate.
    # This post-pass makes that disposition the prune's own step. It runs only
    # after every removal succeeded: on a partial state the chroot is being
    # inspected and re-run, and the sweep is idempotent, so there is nothing
    # to gain by sweeping a tree that is about to change again.
    swept, exempt_seen = prune_empty_unowned_dirs(db, remover.root,
                                                  swept_candidates)
    if swept:
        emit_info(f"{len(swept)} emptied director"
                  f"{'y' if len(swept) == 1 else 'ies'} removed "
                  f"(empty, and recorded by no remaining package):")
        # Every path, not a truncated sample: the shipping-tree ownership gate
        # reports what survives, and the two lists are only cross-checkable if
        # this one is complete. A count alone is the shape that let an earlier
        # no-op prune read as a normal one in the build log.
        for rel in swept:
            print(f"    /{rel}")
    if exempt_seen:
        emit_info(f"{len(exempt_seen)} empty director"
                  f"{'y' if len(exempt_seen) == 1 else 'ies'} left in place "
                  f"(hook-product or package-state subtree):")
        for rel in exempt_seen:
            print(f"    /{rel}")

    # Outcome assertion. The prune states that the listed packages are gone;
    # this proves it rather than assuming it. On the 2026-08-15 from-scratch
    # build two DESTDIR-staged compatibility symlinks of pruned packages
    # (/opt/jdk, /opt/rocm/llvm) survived the prune and surfaced later at the
    # shipping-tree ownership gate as unowned content with nothing to
    # attribute them to; why removal did not unlink them was never determined
    # from the evidence that survived the burn. An undetermined cause is a
    # reason to check the outcome, not to guess at the cause.
    #
    # Residue is a path a pruned package was known to own that is still on
    # disk, that no remaining package records, and that pkm did not retain on
    # purpose. Directories belong to the emptied-skeleton sweep above: a
    # non-empty one holds somebody's payload, and an empty unowned one has
    # already been judged. Nothing is deleted here — a removal path that left
    # payload behind is not one to give a second, unaudited deletion pass.
    remaining_recorded = {p.strip("/") for (p,) in
                          db.conn.execute("SELECT path FROM files")}
    residue = []  # (package, path)
    checked = 0
    for name in removal_order:
        for rel in sorted(owned_by_target.get(name, ())):
            if "/" not in rel:
                continue  # top-level FHS skeleton: removal refuses it by rule
            checked += 1
            if rel in remaining_recorded:
                continue  # a remaining package still records it
            if rel in remover.deliberately_retained:
                continue  # co-owned, or configuration preserved on purpose
            abs_path = str(remover.root / rel)
            if not os.path.lexists(abs_path):
                continue
            if os.path.isdir(abs_path) and not os.path.islink(abs_path):
                continue  # the emptied-skeleton sweep's subject, not this one
            residue.append((name, rel))

    if residue:
        emit_error(
            f"{len(residue)} path(s) of pruned package(s) are STILL ON DISK "
            f"after the prune, recorded by no remaining package.\n"
            f"The prune did not do what it reports. Each path below would "
            f"reach the shipping-tree ownership gate as unowned content with "
            f"nothing to attribute it to.\n"
            f"Nothing was deleted here: fix the removal of the named package "
            f"and re-run iso-prep on a clean substrate."
        )
        # Every path, never a sample: the ownership gate reports what
        # survives, and the two lists are only cross-checkable in full.
        for name, rel in residue:
            print(f"    /{rel}   (owned by pruned {name})", file=sys.stderr)
        return 1

    emit_info(f"prune outcome verified: {checked} owned path(s) across "
              f"{len(removal_order)} pruned package(s) checked, none left on "
              f"disk unowned.")

    _size_part = f"{reclaimed_uncompressed / (1024*1024):.2f} MB reclaimed"
    if size_unknown_count:
        _size_part += (
            f" ({size_unknown_count} package(s) had no recorded size — "
            f"true total is higher; per-package file counts above are "
            f"the honest record)"
        )
    emit_done(
        f"iso-prep complete: {len(removal_order)} package(s) removed, "
        f"{_size_part}."
    )
    return 0


# Q8 Phase A: notification-surface substrate. The systemd timer +
# GNOME extension + MOTD line (Phases B/C/D, landing in a follow-on
# bundle commit) all read this JSON file. Atomic write via tmp +
# rename so concurrent readers never see a partial JSON document.
# Path is module-level for production use; cmd_check_updates accepts
# an `output_path` kwarg so tests can target a temp directory without
# touching system state.
# Where `pkm check-updates` writes its report for the desktop notifier. Kept as
# a module constant because that is the path the notifier unit reads; the
# root-derived form is available_updates_path() below, and the two are the same
# value whenever no install root is named.
AVAILABLE_UPDATES_PATH = Path("/var/lib/pkm/available-updates.json")


def available_updates_path():
    """The available-updates report file for the root this invocation acts on.

    AVAILABLE_UPDATES_PATH above is the declared default and is what this
    returns when no install root is named.
    """
    root = install_root()
    if str(root) == "/":
        return AVAILABLE_UPDATES_PATH
    return rootpaths.available_updates_path(root)


def _compute_available_updates(db, repo, warn=None, *, installed=None):
    """Compute (packages, skipped) for the update advisory from the installed
    DB against `repo`'s LOCAL cached index (offline — no network). `packages`
    are the upgradable entries in the stable consumer shape; `skipped` records
    each installed package whose version could not be compared. `warn(name,
    reason)` is called per skip (the interactive check prints a WARN; the
    end-of-transaction refresh passes None). The single source of the advisory's
    package shape, shared by the scheduled check and the transaction refresh."""
    from .version import is_upgradable, VersionParseError
    packages = []
    skipped = []  # PKM-A15: packages that could NOT be evaluated (name+reason)
    stopped = _stopped_install_record(db)
    if installed is None:
        installed = db.list_installed()
    for pkg in installed:
        if stopped and pkg["name"] == stopped["package"]:
            continue
        remote = repo.get_package(pkg["name"])
        if not remote:
            continue
        try:
            if is_upgradable(pkg, remote):
                packages.append({
                    "name": pkg["name"],
                    "installed_version": pkg["version"],
                    "installed_release": pkg.get("release", 1),
                    "remote_version": remote["version"],
                    "remote_release": remote.get("release", 1),
                })
        except VersionParseError as e:
            skipped.append({
                "name": pkg["name"],
                "reason": f"version comparison failed: {e}",
            })
            if warn:
                warn(pkg["name"], str(e))
    # Stable alphabetical order so successive JSONs diff cleanly.
    packages.sort(key=lambda p: p["name"])
    skipped.sort(key=lambda p: p["name"])
    return packages, skipped


def _available_updates_summary(packages, skipped):
    """Assemble the advisory JSON dict — the stable consumer contract the
    notifier extension, the MOTD line, and the timer all read."""
    import time
    now = time.time()
    return {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
        "checked_at": int(now),
        "count": len(packages),
        "packages": packages,
        # PKM-A15: surface un-evaluated packages to the notification readers.
        "skipped_count": len(skipped),
        "skipped": skipped,
    }


def _write_available_updates_json(summary, output_path):
    """Atomically write the advisory JSON (.tmp sibling + os.replace, atomic on
    POSIX within one filesystem, so a reader never observes a partial file).
    Raises OSError on failure; the caller decides fail-hard (the scheduled
    check, whose systemd unit surfaces a failed run) vs fail-soft (a
    transaction refresh, which must never fail the transaction)."""
    import json
    import os
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(output_path.name + ".tmp")
    try:
        with open(tmp_path, "w") as f:
            json.dump(summary, f, indent=2, sort_keys=True)
        os.replace(str(tmp_path), str(output_path))
    except OSError:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


# The three index/computation/write sentences of the end-of-transaction refresh, and the two
# fragments they all share. The refresh is advisory and must never fail the
# transaction, so every fault below ends in a warning — but a warning that
# names the WRONG cause is worse than a quiet one, because the person acts on
# it. The stem and the tail live here so the three cannot drift apart, and each
# cause's own words live in exactly one function so a stage cannot borrow
# another stage's explanation.
_REFRESH_STEM = "could not refresh the available-updates advisory at"
_REFRESH_TAIL = ("The previous advisory is unchanged, and the top-bar update "
                 "count may be stale until the next scheduled check.")


def _warn_refresh_unreadable_index(output_path, e):
    """An I/O cause: the cached repository index could not be read."""
    emit_warn(
        f"{_REFRESH_STEM} {output_path}: the repository index in the local "
        f"cache could not be READ ({type(e).__name__}: {e}). {_REFRESH_TAIL} "
        f"Fix the read error (permissions, ownership, the filesystem itself), "
        f"or run `pkm sync` to replace the index."
    )


def _warn_refresh_unwritable_advisory(output_path, e):
    """The other I/O cause: the advisory file itself could not be written."""
    emit_warn(
        f"{_REFRESH_STEM} {output_path}: the advisory file could not be "
        f"WRITTEN ({type(e).__name__}: {e}). The new update count was computed "
        f"from the index without trouble; only the file the notifier reads "
        f"could not be replaced. {_REFRESH_TAIL} Fix the write error "
        f"(permissions, ownership, a full or read-only filesystem)."
    )


def _warn_refresh_internal_error(output_path, e):
    """NOT an I/O cause: pkm's own computation raised. Named as what it is —
    a defect in pkm — because sending someone to check permissions for a
    programming error costs them the one thing the message owes them."""
    emit_warn(
        f"{_REFRESH_STEM} {output_path}: an INTERNAL ERROR in pkm's update "
        f"computation ({type(e).__name__}: {e}). This is a defect in pkm, not "
        f"a fault in this system, its files or their permissions. "
        f"{_REFRESH_TAIL}"
    )


def refresh_available_updates_after_transaction(db, output_path=None):
    """Recompute the update advisory from the DB against the LOCAL cached index
    and rewrite it atomically at the end of a state-changing transaction, so the
    notifier's top-bar count reflects what just landed instead of the last
    scheduled check (the stale-indicator class fixed here). Cache-only — the
    scheduled timer stays the freshness mechanism for NEW remote releases, so
    this never reaches the network at transaction end.

    Degrades loudly-informationally, never failing the transaction: with no
    synced index (e.g. a purely-local `--archive` install before any
    `pkm update`) recomputing would report zero upgradable and CLOBBER a real
    advisory, so the last-good file is left untouched and the reason is stated.
    Every other fault is reported in the words of ITS OWN cause — repository
    configuration/setup, an index that could not be read, an advisory that could
    not be written, or an internal error in pkm — and the previous advisory is
    left byte-identical in each case."""
    if output_path is None:
        output_path = available_updates_path()
    # Best-effort by contract: the transaction has already committed, so a
    # cosmetic re-count must NEVER propagate an error and undo/abort it. That
    # guarantee is unchanged. What changed is that it no longer costs the
    # person the reason: ONE broad boundary used to report every fault as
    # "could not refresh ... : <message>", and measured at the real function
    # under a throwaway root on 2026-10-01 a cached index at mode 000, an
    # advisory directory at mode 500 and a closed database produced that same
    # sentence with a bare errno or driver message appended. Two of those are
    # I/O on two different files, fixed in two different places; the third is
    # a defect in pkm that no permission change will help. Each stage is now
    # bounded on its own. Construction reads configuration and prepares the
    # cache before index loading, so its failures need their own setup words.
    # In the later stages, OSError gets the I/O words of the file that stage
    # touches and anything else is named as an internal error with its type.
    # Nothing propagates out of any of them.
    try:
        repo = repo_manager()
    except Exception as e:
        from .repo import REPO_CONFIG_PATH
        emit_warn(
            f"{_REFRESH_STEM} {output_path}: repository setup failed using "
            f"configuration {REPO_CONFIG_PATH} ({type(e).__name__}: {e}). "
            f"{_REFRESH_TAIL} Check the configuration file and the reported "
            f"setup error."
        )
        return

    try:
        synced = repo.has_synced_index()
    except OSError as e:
        # Loading the cache is this stage's only I/O: _ensure_synced raises the
        # filesystem's own error here rather than presenting an unreadable
        # index as a repository with nothing in it.
        _warn_refresh_unreadable_index(output_path, e)
        return
    except Exception as e:
        _warn_refresh_internal_error(output_path, e)
        return

    if not synced:
        emit_warn(
            "skipped refreshing the available-updates advisory: no synced "
            "repository index in the local cache. The top-bar update count "
            "reflects the last scheduled check until `pkm update` runs."
        )
        return

    try:
        packages, skipped = _compute_available_updates(db, repo)
        summary = _available_updates_summary(packages, skipped)
    except OSError as e:
        # The only file this stage can fail to read is the same index: every
        # get_package re-enters _ensure_synced. The installed-package database
        # is sqlite, which reports its faults as sqlite3.Error, not OSError —
        # those arrive at the internal-error boundary below, where they belong.
        _warn_refresh_unreadable_index(output_path, e)
        return
    except Exception as e:
        _warn_refresh_internal_error(output_path, e)
        return

    try:
        _write_available_updates_json(summary, output_path)
    except OSError as e:
        # The atomic write already removed its own temporary file and left the
        # previous advisory in place; all that is owed here is saying which
        # file the system refused.
        _warn_refresh_unwritable_advisory(output_path, e)
        return
    except Exception as e:
        _warn_refresh_internal_error(output_path, e)
        return


def cmd_check_updates(db, args, output_path=None):
    """Compare installed packages against repos; write JSON summary.

    Substrate for the Q8 notification surface. NEVER auto-upgrades —
    informational only per the approved Q8 design. The
    consumers (systemd timer + GNOME extension + MOTD line) read the
    written JSON; this function only writes it.

    JSON shape:
        {
            "timestamp": "2026-05-19T07:24:00Z",
            "checked_at": 1748254800,
            "count": 3,
            "packages": [
                {
                    "name": "firefox",
                    "installed_version": "138.0",
                    "installed_release": 1,
                    "remote_version": "139.0",
                    "remote_release": 1
                },
                ...
            ],
            "skipped_count": 1,
            "skipped": [
                {"name": "bad-pkg",
                 "reason": "version comparison failed: <detail>"}
            ]
        }

    `skipped` (PKM-A15) records every installed package whose version
    could not be compared (VersionParseError). It is written regardless
    of --quiet so the unattended consumers can surface "K packages could
    not be evaluated" instead of silently under-reporting.

    Returns 0 on success and non-zero when the advisory could not be
    established or written, so a scripted caller and the journal both see
    it. pkm-check-updates.service declares NO Restart= (the timer is the
    schedule controller and says so in the unit), so a non-zero run shows
    up as a failed unit in `systemctl --failed` and in
    `journalctl -u pkm-check-updates.service` rather than being retried at
    once — this text used to claim a Restart=on-failure policy the unit
    does not have. The --quiet flag suppresses stdout output for unattended
    timer runs; the JSON is written on every run that actually established
    a count, regardless of --quiet.
    """
    if output_path is None:
        output_path = available_updates_path()
    output_path = Path(output_path)

    def _warn(name, _reason):
        if not getattr(args, "quiet", False):
            print(
                f"  WARN: cannot compare versions for {name}; skipping",
                file=sys.stderr,
            )

    repo = repo_manager()

    # A ZERO THIS COMMAND DID NOT ESTABLISH IS NEVER PUBLISHED.
    #
    # _compute_available_updates asks the LOCAL cached index about each
    # installed package and skips every package the index does not answer
    # for. With no usable index it answers for none, so the computation
    # returns zero upgradable — and this command used to print "Everything is
    # up to date.", write count 0 into the advisory the desktop notifier and
    # the message of the day read, and exit 0. Measured 2026-09-22 with the
    # cache directory made read-only and a package installed: exactly that. A
    # machine with pending updates was telling its user there were none.
    #
    # refresh_available_updates_after_transaction, which rewrites the SAME
    # file, already refuses this — in its own words, recomputing with no
    # synced index "would report zero upgradable and CLOBBER a real
    # advisory". It is best-effort and warns; this command is the scheduled
    # check, so it says why, writes nothing at all (no fresh file, no
    # clobbered previous one) and exits non-zero — which its unit turns into a
    # failed unit in `systemctl --failed` and a line in the journal, the two
    # places a person looks when the top-bar count stops moving.
    _cache_error = getattr(repo, "cache_error", None)
    if _cache_error is not None:
        _path, _err = _cache_error
        print(f"  ERROR: the repository cache at {_path} cannot be used "
              f"({_err}), so no package could be checked against the index. "
              f"No update count was written and the previous advisory was "
              f"left as it is. Correct the permissions on that directory, "
              f"then retry. " + _missing_package_list(), file=sys.stderr)
        return 1
    _has_index = getattr(repo, "has_synced_index", None)
    try:
        _synced = True if _has_index is None else bool(_has_index())
    except OSError as e:
        # An index that is PRESENT and cannot be read is a third answer, next to
        # a cache directory this command cannot use and an index nobody has
        # synced yet — and until 2026-10-01 the index layer hid it by deleting
        # the file and reporting an empty cache, so this command wrote a zero
        # that looked checked. The layer now raises (pkm/repo.py
        # `_ensure_synced`), and the scheduled check says so in its own words
        # and writes NOTHING, exactly as its two refusals below do: no fresh
        # count, no clobbered advisory, non-zero so the unit shows as failed.
        print(f"  ERROR: the repository index in the local cache could not be "
              f"READ ({type(e).__name__}: {e}), so nothing could be compared "
              f"against it. The file is left on disk. No update count was "
              f"written and the previous advisory was left as it is. Fix the "
              f"read error. " + _missing_package_list(), file=sys.stderr)
        return 1
    if _has_index is not None and not _synced:
        print(f"  ERROR: no repository index is synced in the local cache "
              f"({repo.cache_dir() if hasattr(repo, 'cache_dir') else ''}), "
              f"so nothing could be compared against it. No update count was "
              f"written and the previous advisory was left as it is. "
              + _missing_package_list(), file=sys.stderr)
        return 1

    try:
        installed = db.list_installed()
        packages, skipped = _compute_available_updates(db, repo, warn=_warn, installed=installed)
    except OSError as e:
        # The same third answer, reached while the installed set is being
        # compared one package at a time: the read can fail here even when the
        # probe above succeeded, because the cache can change under a command.
        # The shared helper is NOT changed — the end-of-transaction refresh
        # calls it too and has its own handling — so the guard sits at this
        # command's own call, where this command's words belong.
        print(f"  ERROR: the repository index could not be READ while "
              f"comparing the installed packages against it "
              f"({type(e).__name__}: {e}), so no package could be checked. The "
              f"file is left on disk. No update count was written and the "
              f"previous advisory was left as it is. Fix the read error. "
              + _missing_package_list(), file=sys.stderr)
        return 1
    summary = _available_updates_summary(packages, skipped)

    # Fail-hard on write failure so the run is recorded as failed.
    try:
        _write_available_updates_json(summary, output_path)
    except OSError as e:
        print(f"  ERROR: the available-updates advisory at {output_path} could "
              f"not be WRITTEN ({type(e).__name__}: {e}). No update count was "
              f"written and the previous advisory was left as it is. Fix the "
              f"write error (permissions, ownership, a full or read-only "
              f"filesystem), then re-run.", file=sys.stderr)
        sys.exit(1)

    if not getattr(args, "quiet", False):
        if summary["count"] == 0:
            if not _report_unfinished_updates(db, installed):
                print("  Everything is up to date.")
        else:
            print(f"  {summary['count']} package(s) have updates available:")
            for p in packages:
                print(
                    f"    {p['name']:30s} "
                    f"{_vr_str(p['installed_version'], p.get('installed_release', 1)):15s} "
                    f"→ {_vr_str(p['remote_version'], p.get('remote_release', 1))}"
                )
            print(f"  Run `sudo pkm upgrade --all` to install.")
        if summary["skipped_count"]:
            print(
                f"  {summary['skipped_count']} package(s) could NOT be "
                f"evaluated (see `skipped` in {output_path.name}):",
                file=sys.stderr,
            )
            for s in skipped:
                print(f"    {s['name']}: {s['reason']}", file=sys.stderr)
        print(f"  Wrote {output_path}")


def cmd_cache(db, args):
    """pkm cache <action> — manage the pkm download + rollback caches.

    Two cache directories under /var/cache/pkm/:
      packages/   the primary download cache that `pkm install` reads.
                  Each archive is named for the build it holds, so an
                  upgrade adds the new release beside the one it
                  replaced instead of writing over it.
      rollback/   before each upgrade step, the archive of the release
                  being replaced is copied here, so a failed install can
                  be reverted. When no archive of that release is on the
                  machine, the step says so in place of writing a file.

    Subcommands:
      clean   Remove cached archives by policy. Default target is the
              packages/ cache (--keep-current, --keep N, or --all);
              --rollback switches target to the rollback/ cache.

    No subcommand: print usage hint.
    """
    if getattr(args, "cache_action", None) == "clean":
        return cmd_cache_clean(db, args)
    print("  Usage: pkm cache <action>")
    print("    clean   Remove cached archives by policy")
    return 0


def cmd_cache_clean(db, args):
    """pkm cache clean [--keep-current | --keep N | --all | --rollback].

    Default target: walks /var/cache/pkm/packages/, parses each archive
    filename into (name, version, release), groups by package name, and
    applies the selected policy. Default behavior (no flag) is
    --keep-current. With --rollback, the target switches to
    /var/cache/pkm/rollback/ and the policy is fixed: keep most-recent
    archive per installed package; remove older entries + all entries
    for packages no longer installed.

    --keep-current  Per package: keep the archive matching the installed
                    version and release (the one that can serve `pkm reinstall`)
                    AND the previous release of that version, which is what an
                    upgrade's pre-upgrade snapshot copies. Remove everything
                    else. For packages NOT currently installed, all cached
                    archives are removed (no rollback target to preserve).
    --keep N        Per package: keep the N most-recent archives by
                    mtime; remove older ones. Useful when the operator
                    wants more than one rollback target available.
    --all           Remove every cached archive. Subsequent installs
                    re-download.
    --rollback      Switch target to /var/cache/pkm/rollback/: keep
                    most-recent per installed package; remove older
                    entries + entries for packages no longer installed.
    """
    if getattr(args, "cache_rollback", False):
        return _cache_clean_rollback(db)

    import re
    REPO_PKG_CACHE = repo_pkg_cache()

    if not REPO_PKG_CACHE.exists():
        emit_info(f"Cache directory {REPO_PKG_CACHE} does not exist; nothing to clean.")
        return 0

    archives = sorted(REPO_PKG_CACHE.glob("*.igos.tar.gz"))
    if not archives:
        emit_info("Cache is empty; nothing to clean.")
        return 0

    # Both package names and upstream versions can contain hyphens. Resolve
    # the installed name/version before falling back to the filename split.
    # A name prefix alone could mistake a different package for this one.
    installed_by_name = {pkg["name"]: pkg for pkg in db.list_installed()}
    installed_stems = {
        f"{name}-{pkg['version']}": name
        for name, pkg in installed_by_name.items()
    }
    installed_archives = {
        f"{name}-{pkg['version']}-{pkg.get('release', 1)}.igos.tar.gz": name
        for name, pkg in installed_by_name.items()
    }
    pattern = re.compile(r"^(.+)-([^-]+)-(\d+)\.igos\.tar\.gz$")
    by_pkg = {}  # name -> list of (path, version, release, mtime)
    unmatched = []
    for path in archives:
        body, _, release_text = path.name[:-len(".igos.tar.gz")].rpartition("-")
        name = installed_archives.get(path.name, installed_stems.get(body))
        if name is not None:
            version = body[len(name) + 1:]
            if not version or not release_text.isdigit():
                unmatched.append(path)
                continue
            release = int(release_text)
        else:
            m = pattern.match(path.name)
            if not m:
                unmatched.append(path)
                continue
            name, version, release = m.group(1), m.group(2), int(m.group(3))
        by_pkg.setdefault(name, []).append(
            (path, version, release, path.stat().st_mtime),
        )

    if unmatched:
        # Don't touch files whose names we can't parse — could be
        # third-party content or a partial download from the Q6 retry
        # layer. WARN once so the operator can investigate.
        emit_warn(
            f"{len(unmatched)} file(s) in {REPO_PKG_CACHE} did not "
            f"match the <name>-<version>-<release>.igos.tar.gz shape; "
            f"leaving them untouched."
        )

    to_remove = []
    keep_n = getattr(args, "cache_keep_n", None)
    cache_all = getattr(args, "cache_all", False)

    if cache_all:
        # --all wins everything in by_pkg + every parseable archive.
        for entries in by_pkg.values():
            to_remove.extend(e[0] for e in entries)
    elif keep_n is not None:
        if keep_n < 0:
            emit_error("--keep N must be >= 0")
            return 1
        for entries in by_pkg.values():
            entries.sort(key=lambda e: e[3], reverse=True)
            to_remove.extend(e[0] for e in entries[keep_n:])
    else:
        # Default: --keep-current, WHICH KEEPS THE PREVIOUS RELEASE TOO.
        #
        # The previous release is not a spare copy, it is the rollback source:
        # `pkm upgrade` snapshots the archive of the release it is replacing,
        # and that archive is exactly the one a clean that kept only the
        # installed release had just deleted. Keeping one build behind is what
        # makes the rollback cache's promise survive a clean, and the cost is
        # one archive per installed package. Exactly one: this keeps the
        # highest release BELOW the installed one and nothing older.
        for name, entries in by_pkg.items():
            installed = installed_by_name.get(name)
            if not installed:
                # Package not installed — no rollback target to preserve.
                to_remove.extend(e[0] for e in entries)
                continue
            installed_ver = installed["version"]
            installed_release = int(installed.get("release", 1))
            matching = [e for e in entries
                        if e[1] == installed_ver and e[2] == installed_release]
            keep_paths = set()
            if matching:
                matching.sort(key=lambda e: e[3], reverse=True)
                keep_paths.add(matching[0][0])
            else:
                # No archive matches installed version and release (installed
                # via --archive then archive evicted, perhaps).
                # Keep the most-recent archive in case the operator
                # wants to roll forward to it.
                entries.sort(key=lambda e: e[3], reverse=True)
                keep_paths.add(entries[0][0])
            # The rollback candidate: the same version's highest release below
            # the installed one. A different version is not what an upgrade of
            # this build would have replaced, so it is not kept on this rule.
            previous = [e for e in entries
                        if e[1] == installed_ver and e[2] < installed_release]
            if previous:
                previous.sort(key=lambda e: e[2], reverse=True)
                keep_paths.add(previous[0][0])
            to_remove.extend(e[0] for e in entries if e[0] not in keep_paths)

    if not to_remove:
        emit_info("Nothing to clean (cache state matches policy).")
        return 0

    total_bytes = sum(p.stat().st_size for p in to_remove)
    emit_info(
        f"Removing {len(to_remove)} archive(s) "
        f"({total_bytes / (1024 * 1024):.1f} MiB):"
    )
    for p in sorted(to_remove):
        print(f"    {p.name}")
    any_failed = False
    for p in to_remove:
        try:
            p.unlink()
        except OSError as e:
            emit_warn(f"failed to remove {p}: {e}")
            any_failed = True
    return 1 if any_failed else 0


def _cache_clean_rollback(db):
    """Prune /var/cache/pkm/rollback/ to one archive per installed package.

    Each `pkm upgrade` writes a fresh archive to REPO_ROLLBACK_DIR via
    _save_rollback_archive (pkm/cli.py:1321) so the old version can be
    restored on install failure. Without periodic cleanup, the directory
    grows unbounded -- every upgrade ever performed leaves a stale
    rollback target behind.

    Policy (matches the spirit of --keep-current on the pkg cache):
      - For installed packages: keep the most-recent archive by mtime
        (the freshest pre-upgrade snapshot); remove older entries.
      - For packages no longer installed: remove all their rollback
        archives -- no install state left to roll back to.

    Implementation note (db-driven longest-prefix-match): the rollback
    filename shape is `<name>-<version>-<release>.igos.tar.gz` where
    both `<name>` and `<version>` may contain hyphens (9 in-tree
    packages today including dialog `1.3-20260107` and imagemagick
    `7.1.2-13` plus 7 desktop themes with date-shaped versions). A
    single regex cannot disambiguate the boundary, so this routine
    asks the DB for the set of known installed package names + uses
    longest-prefix-match against each rollback file to assign it to a
    package. Files that match no installed name are orphans + removed.
    """
    REPO_ROLLBACK_DIR = repo_rollback_dir()

    if not REPO_ROLLBACK_DIR.exists():
        emit_info(f"Rollback directory {REPO_ROLLBACK_DIR} does not exist; "
                  "nothing to clean.")
        return 0

    archives = sorted(REPO_ROLLBACK_DIR.glob("*.igos.tar.gz"))
    if not archives:
        emit_info("Rollback cache is empty; nothing to clean.")
        return 0

    # Sort installed names longest-first so longest-prefix-match wins
    # (e.g. `dialog-tui` wins over `dialog` for a `dialog-tui-1.0-1...`
    # file when both packages are installed).
    installed_names = sorted(
        (row["name"] for row in db.list_installed()),
        key=len,
        reverse=True,
    )

    by_pkg = {}      # installed_name -> list of (path, mtime)
    orphans = []     # files whose name-prefix matches no installed package
    for path in archives:
        fname = path.name
        matched = None
        for name in installed_names:
            if fname.startswith(name + "-"):
                matched = name
                break
        if matched is None:
            orphans.append(path)
        else:
            by_pkg.setdefault(matched, []).append(
                (path, path.stat().st_mtime),
            )

    # A file whose bytes contradict its name is REPORTED AND KEPT, never
    # pruned and never counted as a package's kept snapshot. Measured on
    # three machines 2026-09-19: most of this directory was mislabelled, in
    # two shapes — the mirror's stale release under a newer name, and the
    # incoming release under the replaced release's name. Deleting them
    # quietly would destroy the only evidence a person has that their
    # rollback target is not what it says, and keeping one as "the freshest
    # snapshot" would hand the next failure a restore that moves the machine
    # somewhere nobody chose. Refuse it, name what it actually carries, and
    # leave it on disk for its owner to decide about.
    # Only a file this routine can READ and that contradicts itself is
    # treated this way. A file that is not a readable archive at all is left
    # to the policy that was already here: it says nothing about which
    # release it holds, so there is nothing to contradict, and re-classifying
    # it would turn this GC into something that never prunes.
    mislabelled = []
    for name, entries in list(by_pkg.items()):
        kept = []
        for path, mtime in entries:
            fields = archive_pkginfo(path)
            if fields is None:
                kept.append((path, mtime))
                continue
            ok, why = rollback_archive_matches_its_name(path)
            if ok:
                kept.append((path, mtime))
            else:
                mislabelled.append((path, why))
        if kept:
            by_pkg[name] = kept
        else:
            del by_pkg[name]

    if mislabelled:
        emit_warn(
            f"{len(mislabelled)} rollback archive(s) do not carry the release "
            f"their name claims. They are NOT restore targets and were left "
            f"untouched:"
        )
        for path, why in sorted(mislabelled):
            print(f"    {why}")
        emit_info(
            "Remove them yourself once you have read them, or leave them: "
            "pkm will not restore from a file whose release it cannot confirm."
        )

    to_remove = list(orphans)
    for name, entries in by_pkg.items():
        # Keep the most-recent (freshest pre-upgrade snapshot); remove
        # older entries for the same installed package.
        entries.sort(key=lambda e: e[1], reverse=True)
        to_remove.extend(e[0] for e in entries[1:])

    if not to_remove:
        if not mislabelled:
            emit_info("Rollback cache state matches policy "
                      "(one archive per installed package); nothing to clean.")
        return 0

    total_bytes = sum(p.stat().st_size for p in to_remove)
    emit_info(
        f"Removing {len(to_remove)} rollback archive(s) "
        f"({total_bytes / (1024 * 1024):.1f} MiB):"
    )
    for p in sorted(to_remove):
        print(f"    {p.name}")
    any_failed = False
    for p in to_remove:
        try:
            p.unlink()
        except OSError as e:
            emit_warn(f"failed to remove {p}: {e}")
            any_failed = True
    return 1 if any_failed else 0


if __name__ == "__main__":
    main()
