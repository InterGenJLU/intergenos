# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""User-data layer — hardlink rotation (spec §2.1).

Each capture writes a full-looking directory tree of the protected home data on
the target. A file unchanged since the previous version is a HARDLINK to the
prior version's inode (rsync --link-dest semantics, implemented here for control
over the manifest + integrity hooks), so the on-disk cost is O(changed bytes)
while every version browses as a complete tree. This is the mechanism that works
when neither source nor target is copy-on-write, and it is already the
distribution's idiom.

The version manifest still records each file's sha256 (spec §3) so a version
self-verifies and a restore re-hashes before writing. Hardlink reuse requires
matching nanosecond metadata and verified source and previous-version hashes.
A file that changes while it is copied is copied again, and one that never
holds still is recorded as not saved; the version holds everything else.

Root reads every home here, and each home's owner controls the names and the
directories in it, so nothing in a home is acted on by path: each directory
os.walk lists is walked to from / by descriptor without following a link
(held_open), each name in it is held with O_PATH before anything opens it, its
type and metadata come from that hold, and a regular file's bytes are read from
the descriptor opened through the hold, never from its path. A directory
swapped for a link while the capture runs makes the walk refuse, and the
capture is refused whole.

Commit-last (spec §14): the tree is built under a staging name, then renamed to
its version-id name, and only then is the manifest committed. A capture
interrupted before that, by a power cut or a disk pulled out, leaves its staging
tree with no manifest: invisible to list(), removed when the next capture
starts, and never disturbing the prior version.
"""

from contextlib import contextmanager, ExitStack
import errno
import hashlib
import logging
import os
import re
import shutil
import stat
import tempfile
from pathlib import Path

from . import cas as _cas
from . import held_open as _held
from . import manifest as _manifest
from . import paths as _paths

_CHUNK = 1024 * 1024
_LOG = logging.getLogger("chronicle.capture")
_STAGING_NAME = re.compile(r"\.staging-[0-9]+-[A-Za-z0-9_]+")


class SourceChangedError(RuntimeError):
    """A source changed while its capture was being prepared."""


class FileChangedError(SourceChangedError):
    """One file changed while it was copied: that copy is not the file."""


class SourceUnreadable(Exception):
    """One file of a home could not be read; __cause__ says why."""


@contextmanager
def _reading():
    """What fails in here is the reading of a home's file, never the writing
    to the backup disk: the one costs that file, the other the backup."""
    try:
        yield
    except _held.HeldOpenRefused:
        raise
    except OSError as error:
        raise SourceUnreadable() from error


def userdata_tree(target_root, version_id):
    """The version's tree directory. Refuses any id that is not in the canonical
    shape, refuses a store whose ``userdata`` directory is itself a symlink, and
    refuses a joined path that does not resolve to a direct child of the
    userdata directory — so a stored id can never name the store root or
    anything outside it (remove_version_tree deletes what this returns).

    The userdata directory is checked with lstat, not resolved: a symlink there
    would make BOTH sides of the resolved-parent comparison point outside the
    store and let the lexical path reach a deletion outside it (review finding
    G1, 2026-09-11). The configured store root itself may be an alias; the
    directory the engine created inside it may not.
    """
    if not _manifest.is_canonical_version_id(version_id):
        raise ValueError(f"user-data version id is not canonical: {version_id!r}")
    base = Path(target_root) / "userdata"
    if base.is_symlink():
        raise ValueError("user-data directory of the store is a symlink; refused")
    tree = base / version_id
    if tree.resolve(strict=False).parent != base.resolve(strict=False):
        raise ValueError(f"user-data version path escapes the store: {version_id!r}")
    return tree


def _tree_path(staging, abs_path):
    # Store the file at <staging>/<abs path without leading slash>, so the tree
    # mirrors the real layout and browses naturally.
    return Path(staging) / str(abs_path).lstrip("/")


def _index_by_path(prev_manifest):
    if not prev_manifest:
        return {}
    return {e["path"]: e for e in prev_manifest.get("entries", [])}


@contextmanager
def store_identities(roots):
    """Hold the stores for the walk, so their device/inode pairs stay live.

    A missing or unwalkable store has no directory this walk can enter.
    Other I/O errors propagate instead of silently dropping an exclusion.
    These holds identify exclusions only; they never authorize store access.
    """
    with ExitStack() as holds:
        identities = set()
        for root in roots:
            try:
                fd = _held.held_directory(root)
            except (FileNotFoundError, PermissionError, _held.HeldOpenRefused):
                continue
            holds.callback(os.close, fd)
            st = os.fstat(fd)
            identities.add((st.st_dev, st.st_ino))
        yield identities


def is_store_directory(dir_fd, identities):
    st = os.fstat(dir_fd)
    return (st.st_dev, st.st_ino) in identities


def estimate_directories(source_roots, store_roots, is_excluded):
    """Yield estimate inputs after excluding each held store directory."""
    with store_identities(store_roots) as stores:
        for base in source_roots:
            for dirpath, dirnames, files in os.walk(base):
                dir_fd = _held.held_directory(dirpath)
                try:
                    if is_store_directory(dir_fd, stores):
                        dirnames[:] = []
                        continue
                    dirnames[:] = [
                        name for name in dirnames
                        if not is_excluded(os.path.join(dirpath, name) + "/")
                    ]
                    yield dirpath, files
                finally:
                    os.close(dir_fd)


def remove_interrupted(userdata_root):
    """Remove the staging trees earlier captures never finished. The caller
    holds the store's lock, under which every capture runs, so a tree found
    here has no capture working in it. One that cannot be removed takes room
    and nothing else: it is told, and the capture goes on."""
    fd = os.open(userdata_root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
                 | os.O_CLOEXEC)
    try:
        for name in sorted(os.listdir(fd)):
            if not _STAGING_NAME.fullmatch(name):
                continue
            try:
                shutil.rmtree(name, dir_fd=fd)
            except OSError as error:
                _LOG.warning("What an interrupted backup left, %s, could not "
                             "be removed: %s", name, error)
    finally:
        os.close(fd)


def capture(source_roots, target_root, prev_manifest, sequence, wall_clock,
            reason, is_excluded=None, store_roots=(), confirm=None):
    """Capture a user-data version by hardlink rotation against prev_manifest.

    Args:
        source_roots: iterable of absolute source directories (config's
            user_data_paths, e.g. ["/home"]).
        target_root: the target store root (whole-volume mountpoint, or the
            directory-class subtree).
        prev_manifest: the previous user-data manifest (or None for the first
            capture) — the hardlink source.
        sequence: the engine's monotonic sequence number for this version.
        wall_clock: epoch seconds to display (ordering is by sequence).
        reason: human reason recorded in the manifest.
        is_excluded: optional callable(path)->bool to skip cache/trash trees.
        store_roots: additional stores to exclude by held directory identity.
        confirm: called when every file is written and nothing is recorded yet;
            it raises when the disk they were written to does not hold them.

    Returns:
        the committed version_id.
    """
    target_root = Path(target_root)
    prev_index = _index_by_path(prev_manifest)
    prev_id = prev_manifest["version_id"] if prev_manifest else None
    prev_tree = userdata_tree(target_root, prev_id) if prev_id else None

    userdata_root = target_root / "userdata"
    userdata_root.mkdir(mode=_paths.STORE_DIR_MODE, parents=True, exist_ok=True)
    remove_interrupted(userdata_root)
    staging = Path(tempfile.mkdtemp(
        prefix=f".staging-{int(sequence)}-", dir=str(userdata_root)
    ))

    entries = []
    unreadable = []
    moved = False

    def record_unreadable(error):
        """os.walk's error hook. WITHOUT this argument os.walk swallows the
        error from its own listing and yields nothing for that subtree, so a
        directory the engine cannot read leaves no trace anywhere and the
        version commits looking complete. Measured on an installed machine on
        2026-09-30: one locked directory turned a 2762-file corpus into a
        committed version of 2562 files with nothing said."""
        unreadable.append(_manifest.refusal_record(
            error.filename if error.filename is not None else "", error))

    try:
        with store_identities((target_root, *store_roots)) as stores:
            for root in source_roots:
                root = str(root)
                if not os.path.exists(root):
                    continue
                for dirpath, dirnames, filenames in os.walk(
                    root, topdown=True, onerror=record_unreadable
                ):
                    # Prune excluded directories so we never descend into them.
                    if is_excluded:
                        dirnames[:] = [
                            d for d in dirnames
                            if not is_excluded(os.path.join(dirpath, d) + "/")
                        ]
                    # The names os.walk listed are only names: each is acted on
                    # through this directory's descriptor, walked to from /.
                    try:
                        dir_fd = _held_source_directory(dirpath)
                    except FileNotFoundError as gone:
                        unreadable.append(_manifest.refusal_record(dirpath, gone))
                        dirnames[:] = []
                        continue
                    try:
                        if is_store_directory(dir_fd, stores):
                            dirnames[:] = []
                            continue
                        _capture_dir(dirpath, dir_fd, staging, entries)
                        # os.walk lists directory symlinks among the directories
                        # but does not visit them; the hold tells them apart.
                        for fn in filenames + dirnames:
                            ap = os.path.join(dirpath, fn)
                            if is_excluded and is_excluded(ap):
                                continue
                            _capture_file_or_link(
                                ap, dir_fd, fn, fn in dirnames, staging,
                                prev_index, prev_tree, entries, unreadable
                            )
                    finally:
                        os.close(dir_fd)
        manifest = _manifest.build_manifest(
            _paths.LAYER_USER_DATA, sequence, wall_clock, reason, entries,
            unreadable
        )
        final_tree = userdata_tree(target_root, manifest["version_id"])
        if final_tree.exists():
            raise _manifest.ManifestCollision(
                f"version {manifest['version_id']} already has a user-data tree"
            )
        if confirm is not None:
            confirm()
        os.rename(staging, final_tree)
        moved = True
        _manifest.commit_manifest(target_root, manifest)
    except BaseException as error:
        # Every pre-commit failure removes only this capture's partial tree.
        # A collision must leave the previously published tree untouched.
        try:
            shutil.rmtree(final_tree if moved else staging)
        except OSError as cleanup_error:
            raise RuntimeError(
                f"capture failed: {error}; "
                f"staging cleanup failed: {cleanup_error}"
            ) from error
        raise

    return manifest["version_id"]


def _stat_meta(st):
    return {
        "mode": stat.S_IMODE(st.st_mode),
        "uid": st.st_uid,
        "gid": st.st_gid,
        "mtime": int(st.st_mtime),
        # Retain the full filesystem timestamp for hardlink reuse. Older
        # manifests lack this field and therefore take the conservative copy
        # path on their first successor capture.
        "mtime_ns": st.st_mtime_ns,
    }


def _held_source_directory(dirpath):
    """An O_PATH descriptor on a directory os.walk listed, walked from / by
    descriptor. A link on the way (a directory swapped while the capture
    ran) is a source that changed; one that is gone is FileNotFoundError."""
    try:
        return _held.held_directory(dirpath)
    except FileNotFoundError:
        raise
    except OSError as error:
        raise SourceChangedError(
            f"source changed during capture: {dirpath}: {error}"
        ) from error


def _capture_dir(dirpath, dir_fd, staging, entries):
    st = os.fstat(dir_fd)
    tp = _tree_path(staging, dirpath)
    tp.mkdir(parents=True, exist_ok=True)
    e = {"path": dirpath, "type": _manifest.T_DIR}
    e.update(_stat_meta(st))
    entries.append(e)


def _source_signature(st):
    return (st.st_dev, st.st_ino, st.st_mode, st.st_uid, st.st_gid,
            st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def _require_unchanged_source(path, dir_fd, name, fd, before):
    """The source is the object held and has not changed: the descriptor the
    bytes come from (when one is open) and the name in the held directory
    both still show the signature taken from the hold."""
    try:
        now = [os.stat(name, dir_fd=dir_fd, follow_symlinks=False)]
        if fd is not None:
            now.append(os.fstat(fd))
    except OSError as error:
        raise FileChangedError(
            f"source changed during capture: {path}: {error}"
        ) from error
    if any(_source_signature(after) != _source_signature(before)
           for after in now):
        raise FileChangedError(f"source changed during capture: {path}")


def _sha256_fd(fd):
    """The sha256 of everything readable from `fd`, from its start."""
    os.lseek(fd, 0, os.SEEK_SET)
    h = hashlib.sha256()
    for chunk in iter(lambda: os.read(fd, _CHUNK), b""):
        h.update(chunk)
    return h.hexdigest()


def _read_source(fd):
    with _reading():
        return os.read(fd, _CHUNK)


def _copy_xattrs(src_fd, dst_fd):
    """The extended attributes shutil.copy2 carried, copied between
    descriptors, skipping the same errors it skips."""
    try:
        names = os.listxattr(src_fd)
    except OSError as error:
        if error.errno not in (errno.ENOTSUP, errno.ENODATA, errno.EINVAL):
            raise SourceUnreadable() from error
        return
    for name in names:
        try:
            os.setxattr(dst_fd, name, os.getxattr(src_fd, name))
        except OSError as error:
            if error.errno not in (errno.EPERM, errno.ENOTSUP, errno.ENODATA,
                                   errno.EINVAL, errno.EACCES):
                raise


def _copy_from_descriptor(fd, st, tp):
    """Copy the bytes readable from `fd` into the new staged file `tp` with
    the source's mode, times and extended attributes (what copy2 kept).
    Returns the staged file's fstat and the sha256 of its own bytes."""
    out = os.open(tp, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                  | os.O_CLOEXEC, 0o600)
    try:
        os.lseek(fd, 0, os.SEEK_SET)
        for chunk in iter(lambda: _read_source(fd), b""):
            view = memoryview(chunk)
            while view:
                view = view[os.write(out, view):]
            # A file of many gigabytes that is being written is given up here,
            # not after all of it was copied.
            if _source_signature(os.fstat(fd)) != _source_signature(st):
                raise FileChangedError(f"source changed during capture: {tp}")
        _copy_xattrs(fd, out)
        os.fchmod(out, stat.S_IMODE(st.st_mode))
        os.utime(out, ns=(st.st_atime_ns, st.st_mtime_ns))
        # Describe and hash the bytes in the staged version.
        return os.fstat(out), _sha256_fd(out)
    finally:
        os.close(out)


#: How often one file is copied before the backup goes on without it. A program
#: that writes now and then is caught between two writes; a download or a
#: virtual machine's disk is not, and must not cost the person everything else.
_COPIES_AT_MOST = 3


def _capture_file_or_link(ap, dir_fd, name, listed_as_directory, staging,
                          prev_index, prev_tree, entries, unreadable):
    """Capture one name of a held directory, or record in `unreadable` why it
    is not in the version. One file that cannot be saved costs that file."""
    for _copy in range(_COPIES_AT_MOST):
        try:
            held, st = _held.hold_at(dir_fd, name)
        except OSError as error:
            if not listed_as_directory:  # os.walk goes there next and records it
                unreadable.append(_manifest.refusal_record(ap, error))
            return
        try:
            _capture_held(ap, dir_fd, name, held, st, listed_as_directory,
                          staging, prev_index, prev_tree, entries)
            return
        except SourceUnreadable as unread:
            _tree_path(staging, ap).unlink(missing_ok=True)
            unreadable.append(_manifest.refusal_record(ap, unread.__cause__))
            return
        except FileChangedError:
            _tree_path(staging, ap).unlink(missing_ok=True)
        finally:
            os.close(held)
    unreadable.append({"path": ap, "error": _manifest.BEING_WRITTEN})


def _capture_held(ap, dir_fd, name, held, st, listed_as_directory, staging,
                  prev_index, prev_tree, entries):
    if stat.S_ISDIR(st.st_mode):
        if listed_as_directory:
            return  # os.walk visits it and captures it as its own directory
        raise SourceChangedError(
            f"source changed during capture: {ap} became a directory")
    if listed_as_directory and not stat.S_ISLNK(st.st_mode):
        raise SourceChangedError(
            f"source changed during capture: {ap} is no longer a directory")

    tp = _tree_path(staging, ap)
    tp.parent.mkdir(parents=True, exist_ok=True)

    if stat.S_ISLNK(st.st_mode):
        target = _held.read_link(held)
        try:
            os.symlink(target, tp)
        except FileExistsError:
            pass
        e = {"path": ap, "type": _manifest.T_SYMLINK, "target": target}
        e.update(_stat_meta(st))
        entries.append(e)
        return

    if not stat.S_ISREG(st.st_mode):
        # Sockets/fifos/devices in a home tree are not user data to restore;
        # record their presence without bytes so the manifest is complete.
        # The hold names their kind; nothing opens them.
        e = {"path": ap, "type": _manifest.T_SPECIAL,
             "kind": _held.kind_of(st.st_mode)}
        e.update(_stat_meta(st))
        entries.append(e)
        return

    with _reading():
        fd, _opened = _held.reopened(held, st, os.O_RDONLY, ap)
    try:
        prev = prev_index.get(ap)
        unchanged = (
            prev is not None
            and prev.get("type") == _manifest.T_FILE
            and prev.get("size") == st.st_size
            and prev.get("mtime_ns") == st.st_mtime_ns
            and prev_tree is not None
            and _tree_path(prev_tree, ap).exists()
        )
        if unchanged:
            # Timestamp-preserving copies and a damaged previous version
            # must not make different bytes look eligible for hardlink reuse.
            # The source is hashed from the held descriptor, not its path.
            with _reading():
                source_sha = _sha256_fd(fd)
            _require_unchanged_source(ap, dir_fd, name, fd, st)
            unchanged = (
                source_sha == prev.get("sha256")
                and _cas.sha256_file(_tree_path(prev_tree, ap)) == source_sha
            )
        if unchanged:
            os.link(_tree_path(prev_tree, ap), tp)
            sha = prev["sha256"]
            captured_st = st
        else:
            captured_st, sha = _copy_from_descriptor(fd, st, tp)
        _require_unchanged_source(ap, dir_fd, name, fd, st)
    finally:
        os.close(fd)
    e = {"path": ap, "type": _manifest.T_FILE,
         "size": captured_st.st_size, "sha256": sha}
    # Ownership describes the source to restore, not the daemon-owned staging
    # file. copy2 preserves mode and timestamps but deliberately not uid/gid.
    e.update(_stat_meta(st))
    entries.append(e)


def read_file(target_root, version_id, entry):
    """Return the stored path of a captured user-data file for restore/verify.
    The bytes live in the version tree (not the CAS)."""
    return _tree_path(userdata_tree(target_root, version_id), entry["path"])


def _open_checked_userdata(target_root, version_id):
    """Open the store's userdata directory bound to the checked object and
    inspect the version entry relative to it, without changing anything.

    Returns (fd, entry) where entry is the lstat of the version directory, or
    (None, None) when the userdata directory or the version does not exist
    (nothing to remove). Raises ValueError for every layout the removal
    refuses: a non-canonical id, a symlinked userdata directory, a joined path
    that escapes the store, a userdata directory that changed between the
    check and the open, and a version entry that is a symlink or not a
    directory. The caller owns the returned descriptor.
    """
    tree = userdata_tree(target_root, version_id)  # raises on a non-canonical, symlinked or escaping layout
    base = tree.parent
    try:
        checked = os.lstat(base)
    except FileNotFoundError:
        return None, None
    fd = os.open(base, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        opened = os.fstat(fd)
        if (opened.st_dev, opened.st_ino) != (checked.st_dev, checked.st_ino):
            raise ValueError("user-data directory changed between check and open; not removed")
        try:
            entry = os.lstat(version_id, dir_fd=fd)
        except FileNotFoundError:
            os.close(fd)
            return None, None
        if stat.S_ISLNK(entry.st_mode):
            raise ValueError(f"user-data version path is a symlink, not removed: {version_id!r}")
        if not stat.S_ISDIR(entry.st_mode):
            raise ValueError(f"user-data version path is not a directory, not removed: {version_id!r}")
    except BaseException:
        os.close(fd)
        raise
    return fd, entry


def check_version_removal(target_root, version_id):
    """Perform every check remove_version_tree performs, touching nothing.

    Raises ValueError for any layout the removal would refuse; returns
    normally when the version's tree can be removed or is already absent.
    Retention runs this over a whole prune plan before the first removal so
    one refused version refuses the plan with nothing removed (all before
    any), instead of stopping part-way with earlier versions already gone.
    """
    fd, _entry = _open_checked_userdata(target_root, version_id)
    if fd is not None:
        os.close(fd)


def remove_version_tree(target_root, version_id):
    """Delete a pruned version's tree. Hardlinked inodes shared with surviving
    versions stay alive by refcount; only this version's links are dropped.

    The deletion is bound to a descriptor: the userdata directory is opened
    without following a final symlink, the opened object must be the same
    device and inode the path check saw, the version entry is inspected
    relative to that descriptor, and the removal itself is descriptor-relative
    (``dir_fd``), so no path component between the store and the version can be
    swapped for a symlink between the check and the delete (review finding G1).

    The removal is loud and verified: an error while deleting propagates as
    OSError (nothing is suppressed), and the entry is re-checked relative to
    the descriptor afterwards — a tree still present after the delete is an
    OSError too. A removal that fails part-way leaves the version's manifest
    untouched (the engine unlinks it last), so the version stays listed and is
    planned again by the next retention pass.
    """
    fd, _entry = _open_checked_userdata(target_root, version_id)
    if fd is None:
        return
    try:
        shutil.rmtree(version_id, dir_fd=fd)
        try:
            os.lstat(version_id, dir_fd=fd)
        except FileNotFoundError:
            return
        raise OSError(
            f"user-data version tree still present after removal: {version_id!r}"
        )
    finally:
        os.close(fd)
