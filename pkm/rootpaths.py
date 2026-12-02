# SPDX-License-Identifier: GPL-3.0-or-later
"""Where pkm's own state lives, derived from one install root.

pkm has always been able to act on a filesystem that is not the running
system's: PackageDB takes ``root=``, PackageInstaller takes ``root=``,
PackageRemover defaults its root to the database's, and the canonical hooks in
``pkm/hooks.py`` each adapt (``depmod -b``, ``ldconfig -r``) or skip when the
root is not ``/``. The Forge installer uses all of it to install a whole system
into ``/mnt/target``. What was missing was a single place that answers the
question the command line has to ask: given an install root, where does every
piece of pkm's own state go?

Answering it in one module is not tidiness. The paths were nine separate
constants in five modules, and a ``--root`` option that moved eight of them
would report a successful install into a directory while writing the ninth onto
the live machine. Rule 21 — a stub is a lie — applies exactly: either all of it
derives from the root, or the option must not exist.

THE ONE ASYMMETRY, AND WHY IT IS RIGHT.

Two inputs deliberately do NOT derive from the root: the repository
configuration (``/etc/pkm/repos.conf``) and the signature keyring
(``/etc/pkm/trusted.gpg``). They are not state pkm writes into a target; they
are what pkm BELIEVES. Deriving them would mean two things, both wrong. A target
being bootstrapped has no keyring at all, so a derived keyring leaves a fresh
root with nothing to verify its packages against — verification would either
fail closed on every install into an empty directory, or, far worse, be skipped.
And a target that DOES carry a keyring would then be the thing that decides
which signatures pkm accepts while installing into it, which inverts the trust
direction: the artifact under construction would choose its own verifier. Where
packages are PUT is what the install root controls. Which signatures pkm
believes is a property of the machine doing the installing, and stays there.

That distinction is stated in the option's own help text, because a reader who
takes ``--root`` to mean "behave entirely as though this directory were the
system" would assume the opposite.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

# The install root a run resolves against when the operator names none. Every
# accessor below defaults to it, so a pkm invocation without the option
# resolves exactly the paths the shipped constants have always named.
DEFAULT_ROOT = Path("/")


# Every path here is the ROOT'S OWN STATE: something pkm writes into, or reads
# back out of, the filesystem it is installing to. Stored relative (no leading
# slash) so the join below cannot be defeated by pathlib's rule that an
# absolute right-hand operand discards the left — the same trap the PackageDB
# docstring warns about for manifest paths.
_STATE_RELPATHS = {
    # The package database itself.
    "db_path": "var/lib/igos/pkm.db",
    # The record of a transaction that has not reached its commit: written
    # before an install or a removal moves its first file, removed at the
    # database commit (pkm/journal.py). Beside the database, because the two
    # are read together.
    "transaction_record_path": "var/lib/igos/pkm.transaction",
    # The text manifests, one per installed package. Written by the installer,
    # read by `pkm import` and by the remover.
    "manifest_dir": "var/lib/igos/packages",
    # The sealed archives an install resolves from when no --archive is given.
    "archive_dir": "var/lib/igos/archives",
    # Footprint manifests for the proprietary-download helper packages.
    "helper_manifest_dir": "var/lib/igos/helpers",
    # The mutation lock. Rooting it is what lets a transaction against a target
    # run beside one against the live system without either waiting on the
    # other — they are genuinely independent, and a shared lock would have said
    # they were not.
    "lock_path": "var/lock/pkm.lock",
    # The synced repository index and downloaded packages.
    "repo_cache_dir": "var/cache/pkm",
    # Where an archive is unpacked before its files are put in place. On disk,
    # inside the root: the system's temporary directory is a memory-backed
    # filesystem on a default installation, smaller than the larger packages.
    "staging_dir": "var/cache/pkm/staging",
    # What `pkm check-updates` writes for the desktop notifier.
    "available_updates_path": "var/lib/pkm/available-updates.json",
    # Per-package post-install hooks, shipped inside the packages themselves.
    "package_hooks_dir": "var/lib/pkm/hooks",
    # Pre-transaction restore-point handlers. Rooted so a target that has
    # registered none is a no-op rather than running the live system's.
    "pretxn_handler_dir": "usr/lib/pkm/pre-transaction.d",
    # The anti-rollback record: the newest index generation this root has
    # accepted. Rooted because it is a SECURITY record about one filesystem's
    # history — a sync into a target must not advance the running system's
    # record, and the target must end up with its own. Found by the reality
    # proof: a rooted `pkm update` wrote /var/lib/pkm/state on the live machine
    # while the target got none.
    "repo_state_dir": "var/lib/pkm/state",
}

# Inputs read from the RUNNING system whatever root is named. See the module
# docstring for why these two are the exception.
_RUNNING_SYSTEM_PATHS = {
    "repo_config_path": Path("/etc/pkm/repos.conf"),
    "keyring_path": Path("/etc/pkm/trusted.gpg"),
}


def _resolve(root):
    """The install root as a Path, with None meaning the running system."""
    if root is None:
        return DEFAULT_ROOT
    return Path(root)


def state_relpaths():
    """The name -> root-relative path map, for callers that need to enumerate.

    Returned as a copy so a caller cannot edit the table that every path in the
    program is derived from.
    """
    return dict(_STATE_RELPATHS)


def under(root, relpath):
    """Join a root-relative path onto an install root.

    The single join every accessor goes through, so there is one place where a
    leading slash could ever silently discard the root — and it cannot, because
    the table holds no leading slashes and this asserts it.
    """
    rel = str(relpath)
    if rel.startswith("/"):
        raise ValueError(
            f"install-root paths are stored relative; {rel!r} begins with a "
            f"slash, which would discard the root entirely"
        )
    return _resolve(root) / rel


class LeavesTheRoot(Exception):
    """A path pkm would make, write or remove under an install root leads out
    of that root through a link, or holds a component that could not be read
    to prove that it does not. Its text says, in a person's words, which path
    leaves the root or could not be read, that nothing was changed, and what
    to do."""


def inside(root, path, follow_the_last=True):
    """PATH, a path built under ROOT, proven to stay inside ROOT before pkm
    makes, writes or removes anything through it.

    The proof is the one the deploy gives its own paths (resolved, then read
    against the resolved root), taken one component at a time from the
    resolved root: a component that is a link is resolved, and where it leads
    out of the root nothing is followed and LeavesTheRoot is raised, naming the
    link. A link that leads out and back in is refused too: the way it takes
    passes through a place the root does not hold. A component that is not a
    link, or is not there yet, cannot lead out. The running system's root
    holds every path, so under / PATH is returned as given and nothing is
    read. A change of the tree between this proof and the act is not covered.

    Each component is read with lstat. One that is not there, or lies under
    something that is not a directory, is not there yet, as the database's
    own link walk (_resolve_in_root) reads them; one that cannot be read for
    any other reason is refused, naming it and the link whose target led
    there, because what the walk cannot read it cannot prove. A test that
    answers no when it cannot read, as os.path.islink does, took such a
    component for one that is not a link: a link's target that descends far
    enough grows the walk's path past PATH_MAX, no component beyond that
    length can be read by its whole path, and the kernel, which follows
    pkm's own short path a link at a time, still follows a link there out
    of the root.

    A component '..' is walked as the step to its parent, and one that would
    climb above the root is refused the same way: a record in the root's tree
    (a text manifest, a database row, a transaction record) can name such a
    path, and joined to the root it leads out of it.

    A link's target is walked as the kernel walks it, a component at a time,
    never straightened by its text: in a target s/../t the kernel follows s
    before it climbs, and so does this walk, so a link at s that leads out of
    the root is read and refused where reading the target's text would have
    found only t. A relative target is walked from the link's own directory;
    an absolute one from the resolved root, where its first components are
    the resolved root's own (or the root as it was given), and otherwise it
    leads out.

    follow_the_last=False is for an act on the last component itself, as a
    removal is (a link is unlinked as it stands, never followed): every
    component before it is proven, and a last component that is a link is
    left as it stands.
    """
    given = _resolve(root)
    real_root = Path(os.path.realpath(given))
    if real_root == DEFAULT_ROOT:
        return Path(path)
    # The walk keeps `step` a directory inside the resolved root that holds no
    # link: every component before it was read and is not one, so a '..' is
    # the step to its parent, exactly. A component that came from a link's
    # target carries that link (its name, its target as written, and whether
    # the path goes on past it), so a refusal names the link that leads out.
    pending = [(part, None) for part in Path(path).relative_to(given).parts]
    step, hops = real_root, 0
    prefixes = [real_root.parts]
    if given.is_absolute() and given.parts != real_root.parts:
        prefixes.append(given.parts)
    while pending:
        part, through = pending.pop(0)
        if part == "..":
            if step == real_root:
                if through is None:
                    raise LeavesTheRoot(
                        f"pkm does not act on {given}: {Path(path)} climbs "
                        f"above it. Nothing was changed. Remove that path "
                        f"from the record that names it, and run this again.")
                raise _leads_out(given, *through)
            step = step.parent
            continue
        step = step / part
        if not pending and not follow_the_last:
            break
        try:
            mode = os.lstat(step).st_mode
        except (FileNotFoundError, NotADirectoryError):
            # Not there yet, or under something that is not a directory: the
            # kernel cannot pass it either, so it cannot lead out.
            continue
        except OSError as err:
            raise _unreadable(given, given / step.relative_to(real_root), err, through)
        if not stat.S_ISLNK(mode):
            continue
        named = given / step.relative_to(real_root)
        hops += 1
        if hops > 40:
            raise LeavesTheRoot(
                f"pkm does not act on {given}: {named} is one of a chain of "
                f"links that never ends. Nothing was changed. Remove that "
                f"link, and run this again.")
        written = os.readlink(step)
        link = (named, written, bool(pending))
        if written.startswith(os.sep):
            # An absolute target, however many slashes lead it (the kernel
            # reads //x as /x, where pathlib keeps // as a part of its own).
            parts = Path(os.sep + written.lstrip(os.sep)).parts
            own = max((p for p in prefixes if parts[:len(p)] == p), key=len, default=None)
            if own is None:
                raise _leads_out(given, *link)
            parts, step = parts[len(own):], real_root
        else:
            parts, step = Path(written).parts, step.parent
        pending = [(p, link) for p in parts] + pending
    return Path(path)


def _leads_out(given, named, written, on_the_way):
    """The refusal for NAMED, a link under the root GIVEN whose target, as
    WRITTEN, leads out of it. A link ON_THE_WAY must be a directory for the
    path to pass through it; the last one is the thing itself, a file or a
    directory."""
    instead = (f"make it a directory inside {given}" if on_the_way
               else f"put what it names in its place inside {given}")
    return LeavesTheRoot(
        f"pkm does not act on {given}: {named} is a link that leads out of "
        f"it, to {written}. Nothing was changed. Remove that link, or "
        f"{instead}, and run this again.")


def _unreadable(given, named, err, through):
    """The refusal for NAMED, a component under the root GIVEN that the walk
    could not read (ERR, an error other than its absence), so it cannot be
    proven to stay inside the root. THROUGH is the link whose target led
    there, as _leads_out takes it, or None."""
    why = err.strerror or type(err).__name__
    if through is None:
        return LeavesTheRoot(
            f"pkm does not act on {given}: {named} could not be read ({why}), "
            f"so pkm cannot prove that it stays inside {given}. Nothing was "
            f"changed. Make that path one pkm can read, and run this again.")
    return LeavesTheRoot(
        f"pkm does not act on {given}: {named}, where the link {through[0]} "
        f"leads, could not be read ({why}), so pkm cannot prove that it stays "
        f"inside {given}. Nothing was changed. Remove that link, or make what "
        f"it names a path pkm can read inside {given}, and run this again.")


class NotAFilename(LeavesTheRoot):
    """A manifest pkm keeps by a package's name (and version) whose name, as
    a record holds it, is not a filename in the manifest's directory."""


def manifest_file(directory, identity, record):
    """DIRECTORY / IDENTITY, the file pkm keeps a package's manifest in, named
    by the package's name (and version) as RECORD holds them, proven to be a
    filename in DIRECTORY before pkm reads, writes or removes it.

    A name or a version that holds a slash, or an identity that is . or ..,
    names a path elsewhere when joined to the directory: x/../../t climbs out
    of it, and out of an install root, with no link on the way, so no walk of
    links can refuse it. NotAFilename is raised, naming RECORD and the
    identity. The rule is the one the database's manifest repair makes: the
    path's parent must be the directory."""
    directory = Path(directory)
    path = directory / identity
    if ("/" in identity or "\0" in identity or identity in ("", ".", "..")
            or path.parent != directory):
        raise NotAFilename(
            f"pkm does not act on {directory}: {record} names the manifest "
            f"{identity!r}, which is not a filename there; joined to it, a "
            f"name or a version that holds a slash names a path elsewhere. "
            f"Nothing was changed. Correct the package's name or version in "
            f"that record, and run this again.")
    return path


# The paths of the table that name a FILE; every other path of it names a
# directory of pkm's own.
_STATE_FILES = frozenset({"db_path", "transaction_record_path", "lock_path",
                          "available_updates_path"})

# The directories pkm makes under the repository cache by these names
# (pkm/repo.py: db_cache, pkg_cache, rollback_dir, and the partial downloads).
_CACHE_DIRS = ("db", "packages", "rollback", "partial")


def its_state_stays_inside(root):
    """Every path of pkm's own state under ROOT proven to stay inside ROOT
    (inside) before a command acts there: each path of the table above, and
    each directory of pkm's own (the table's directories, the directories of
    its files, the repository cache's) with every entry in it, because pkm
    makes, writes and removes there by names it chooses as it goes. The lock's
    directory is the exception: var/lock is every program's, and pkm uses one
    name there, its lock, which the table proves. Raises LeavesTheRoot for the
    first path that leads out, or that holds a component inside could not
    read. Under / nothing is read. A change of the tree between this proof
    and the act is not covered.
    """
    given = _resolve(root)
    if Path(os.path.realpath(given)) == DEFAULT_ROOT:
        return None
    lock_dir = under(root, _STATE_RELPATHS["lock_path"]).parent
    own = []
    for name, rel in _STATE_RELPATHS.items():
        path = under(root, rel)
        inside(root, path)
        place = path.parent if name in _STATE_FILES else path
        if place != lock_dir and place not in own:
            own.append(place)
    cache = under(root, _STATE_RELPATHS["repo_cache_dir"])
    own.extend(cache / name for name in _CACHE_DIRS)
    for place in own:
        inside(root, place)
        try:
            entries = sorted(os.listdir(place))
        except OSError:
            continue    # not there yet, or not a directory: nothing to act on
        for entry in entries:
            inside(root, place / entry)
    return None


def db_path(root=None):
    """The package database file under `root`."""
    return under(root, _STATE_RELPATHS["db_path"])


def transaction_record_path(root=None):
    """The record of an install or a removal that has not reached its commit,
    under `root`."""
    return under(root, _STATE_RELPATHS["transaction_record_path"])


def manifest_dir(root=None):
    """The text-manifest directory under `root`."""
    return under(root, _STATE_RELPATHS["manifest_dir"])


def archive_dir(root=None):
    """The sealed-archive directory under `root`."""
    return under(root, _STATE_RELPATHS["archive_dir"])


def helper_manifest_dir(root=None):
    """The helper-footprint manifest directory under `root`."""
    return under(root, _STATE_RELPATHS["helper_manifest_dir"])


def lock_path(root=None):
    """The mutation lock file under `root`."""
    return under(root, _STATE_RELPATHS["lock_path"])


def repo_cache_dir(root=None):
    """The repository cache directory under `root`."""
    return under(root, _STATE_RELPATHS["repo_cache_dir"])


def staging_dir(root=None):
    """The directory archives are unpacked in, under `root`."""
    return under(root, _STATE_RELPATHS["staging_dir"])


def available_updates_path(root=None):
    """The available-updates report file under `root`."""
    return under(root, _STATE_RELPATHS["available_updates_path"])


def package_hooks_dir(root=None):
    """The per-package post-install hook directory under `root`."""
    return under(root, _STATE_RELPATHS["package_hooks_dir"])


def pretxn_handler_dir(root=None):
    """The pre-transaction handler drop-in directory under `root`."""
    return under(root, _STATE_RELPATHS["pretxn_handler_dir"])


def repo_state_dir(root=None):
    """The anti-rollback freshness record directory under `root`."""
    return under(root, _STATE_RELPATHS["repo_state_dir"])


def repo_config_path(root=None):
    """The repository configuration — the RUNNING system's, always.

    `root` is accepted and ignored so that every path in the program is asked
    for the same way and the exception is visible at each call site rather than
    being a call that looks different for no stated reason.
    """
    return _RUNNING_SYSTEM_PATHS["repo_config_path"]


def keyring_path(root=None):
    """The signature keyring — the RUNNING system's, always. See repo_config_path."""
    return _RUNNING_SYSTEM_PATHS["keyring_path"]
