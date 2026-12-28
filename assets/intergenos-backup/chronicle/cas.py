# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Content-addressed blob store.

Every blob is named by the sha256 of its contents, so a blob read back that
does not hash to its name is corrupt by definition (spec §3). This is the store
behind the config-state layer and the restore points: /etc, the account
databases, and package state are small, change often, and share almost
everything between versions, so sha-keyed dedup is far tighter than hardlink
trees — and identical bytes are stored exactly once.

Guarantees:
  * One sync for a version, not one for each blob — a blob is written to a temp
    file in the same shard directory and renamed into place. The disk is made
    to hold all of them at once, right before the version that brought them
    gets its name (manifest.commit_manifest), so no version ever names a blob
    the disk does not hold.
  * A cut in the middle heals — a power cut before that sync can leave a blob
    under its right name with missing or wrong bytes. No version names it, and
    whoever stores the same bytes next finds it out and writes it again.
  * A blob that stands is never lost to a new one — one that is damaged, or
    that the disk cannot read, may be all an older version has. The right bytes
    are written beside it, are on the disk and are read back from there before
    they take its place in one step; a failure on the way leaves it as it was.
  * Read-back verification at write — immediately after storing, the blob is
    re-read and re-hashed (spec §3.1: catches a target that is already
    failing). A mismatch removes the bad blob and raises.
  * Self-verification — verify() recomputes any blob's hash on demand; scrub
    walks the whole store (the engine drives the scheduled scrub).
  * Garbage collection — gc() deletes exactly the blobs no surviving manifest
    references (spec §7: a blob is deleted only when unreferenced).
"""

import errno
import hashlib
import os
from pathlib import Path

from . import held_open as _held
from . import paths as _paths

_CHUNK = 1024 * 1024


class CorruptBlob(Exception):
    """A blob's bytes do not hash to its name."""


def sha256_file(path, tick=None):
    """Return the hex sha256 of a file's contents, streamed."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in _chunks(lambda: f.read(_CHUNK), tick):
            h.update(chunk)
    return h.hexdigest()


def _chunks(read, tick=None):
    """What read() gives, piece by piece, until it gives nothing. `tick()` is
    called for each, so that a file of many gigabytes is no long silence;
    what it raises ends the work."""
    for chunk in iter(read, b""):
        if tick is not None:
            tick()
        yield chunk


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


class ContentStore:
    """A sha256 content-addressed blob store rooted at a store root's cas/.

    The writing of a version has one of these to itself: `brought` lists the
    blobs it added, `renewed` those it found damaged and wrote again, and
    `tick` is called for every piece it reads or writes."""

    def __init__(self, store_root, tick=None):
        self.root = Path(store_root)
        self.cas = _paths.cas_dir(self.root)
        self.brought = []
        self.renewed = []
        self._tick = tick

    # -- write ----------------------------------------------------------

    def _finalize(self, tmp_path, sha):
        dest = _paths.blob_path(self.root, sha)
        dest.parent.mkdir(mode=_paths.STORE_DIR_MODE, parents=True,
                          exist_ok=True)
        # Whoever stores bytes asks holds() first, so a blob that stands here
        # already is damaged or cannot be read.
        if _stands(dest):
            self._renew(tmp_path, dest, sha)
            return sha
        # Noted before it stands there: whoever takes a version back finds it
        # here, even when the work ends in the middle of the read-back.
        self.brought.append(sha)
        os.replace(tmp_path, dest)
        try:
            self._read_back(dest, sha)
        except CorruptBlob:
            os.unlink(dest)
            raise
        return sha

    def _renew(self, tmp_path, dest, sha):
        """Put the right bytes in the place of a blob that is damaged or
        cannot be read. It may be whole all the same, and older versions rest
        on it, so it stays until the new bytes are proven beside it: on the
        disk, and read back from there and not from the memory."""
        fd = os.open(tmp_path, os.O_RDONLY | os.O_CLOEXEC)
        try:
            os.fsync(fd)
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
        finally:
            os.close(fd)
        self._read_back(tmp_path, sha)
        os.replace(tmp_path, dest)
        self.renewed.append(sha)

    def _read_back(self, path, sha):
        """Read-back verification (spec §3.1): re-hash what actually landed."""
        actual = sha256_file(path, self._tick)
        if actual != sha:
            raise CorruptBlob(
                f"blob failed read-back verification: expected {sha}, "
                f"target returned {actual} (the destination volume may be "
                f"failing)"
            )

    def put_bytes(self, data):
        """Store bytes; return the sha256. Idempotent (dedup)."""
        sha = sha256_bytes(data)
        if self.holds(sha):
            return sha
        self.cas.mkdir(mode=_paths.STORE_DIR_MODE, parents=True, exist_ok=True)
        shard = _paths.blob_path(self.root, sha).parent
        shard.mkdir(mode=_paths.STORE_DIR_MODE, parents=True, exist_ok=True)
        fd, tmp = _mkstemp_in(shard)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            return self._finalize(tmp, sha)
        except BaseException:
            _silent_unlink(tmp)
            raise

    def put_file(self, src_path):
        """Store a regular file's contents; return the sha256. The file is
        held before it is opened (chronicle.held_open), so a FIFO, a device or
        a link at the path is refused without being opened, then streamed
        from that one descriptor (put_fd)."""
        fd, _info = _held.open_held(os.fspath(src_path), os.O_RDONLY)
        try:
            return self.put_fd(fd)
        finally:
            os.close(fd)

    def put_fd(self, src_fd):
        """Store the bytes readable from an open descriptor; return the
        sha256. The descriptor is read from its start twice, once to name the
        blob and once to copy it, and the copy must hash to the same name, so
        a source that changes between the reads stores nothing. Streamed, so
        arbitrarily large files never load whole into memory."""
        sha = _sha256_fd(src_fd, self._tick)
        if self.holds(sha):
            return sha
        shard = _paths.blob_path(self.root, sha).parent
        shard.mkdir(mode=_paths.STORE_DIR_MODE, parents=True, exist_ok=True)
        fd, tmp = _mkstemp_in(shard)
        try:
            copied = hashlib.sha256()
            with os.fdopen(fd, "wb") as out:
                os.lseek(src_fd, 0, os.SEEK_SET)
                for chunk in _chunks(lambda: os.read(src_fd, _CHUNK),
                                     self._tick):
                    copied.update(chunk)
                    out.write(chunk)
            if copied.hexdigest() != sha:
                raise CorruptBlob(
                    f"the source changed while it was stored: it hashed to "
                    f"{sha}, then copied as {copied.hexdigest()}"
                )
            return self._finalize(tmp, sha)
        except BaseException:
            _silent_unlink(tmp)
            raise

    # -- read -----------------------------------------------------------

    def exists(self, sha):
        return _paths.blob_path(self.root, sha).exists()

    def blob_path(self, sha):
        return _paths.blob_path(self.root, sha)

    def read_bytes(self, sha):
        p = _paths.blob_path(self.root, sha)
        if not p.exists():
            raise FileNotFoundError(f"blob {sha} not in store {self.root}")
        return p.read_bytes()

    # -- integrity ------------------------------------------------------

    def verify(self, sha):
        """Recompute a stored blob's hash; True iff it matches its name."""
        p = _paths.blob_path(self.root, sha)
        if not p.exists():
            return False
        return sha256_file(p, self._tick) == sha.lower()

    def holds(self, sha):
        """Whether the store holds the bytes this name promises. Dedup is valid
        only then: a blob whose bytes are others, or that the disk cannot read
        any more, is as good as missing to a caller that has the bytes."""
        try:
            return self.verify(sha)
        except OSError as error:
            if error.errno != errno.EIO:
                raise
            return False

    def iter_blobs(self):
        """Yield the sha256 of every stored blob (derived from its path)."""
        if not self.cas.exists():
            return
        for shard in sorted(self.cas.iterdir()):
            if not shard.is_dir() or len(shard.name) != 2:
                continue
            for blob in sorted(shard.iterdir()):
                if blob.is_file():
                    yield shard.name + blob.name

    def scrub(self):
        """Walk the whole store, re-hashing every blob. Returns the sorted list
        of corrupt blob shas (empty when clean). The engine maps each corrupt
        blob back to every version that references it (spec §3)."""
        corrupt = []
        for sha in self.iter_blobs():
            if not self.verify(sha):
                corrupt.append(sha)
        return corrupt

    def gc(self, referenced):
        """Delete every blob NOT in `referenced` (a set/iterable of shas).
        Returns the sorted list of deleted shas. A blob is removed only when no
        surviving manifest references it (spec §7)."""
        keep = {s.lower() for s in referenced}
        deleted = []
        for sha in list(self.iter_blobs()):
            if sha.lower() not in keep:
                try:
                    _paths.blob_path(self.root, sha).unlink()
                    deleted.append(sha)
                except OSError:
                    pass
        # Prune now-empty shard directories.
        if self.cas.exists():
            for shard in self.cas.iterdir():
                if shard.is_dir() and not any(shard.iterdir()):
                    try:
                        shard.rmdir()
                    except OSError:
                        pass
        return sorted(deleted)


def _sha256_fd(fd, tick=None):
    """The sha256 of everything readable from `fd`, from its start."""
    os.lseek(fd, 0, os.SEEK_SET)
    h = hashlib.sha256()
    for chunk in _chunks(lambda: os.read(fd, _CHUNK), tick):
        h.update(chunk)
    return h.hexdigest()


def _stands(path):
    """Whether something stands at `path`. Only "no such file" is a no: a name
    that the disk cannot look up may be that of a whole file."""
    try:
        os.lstat(path)
    except FileNotFoundError:
        return False
    except OSError:
        pass
    return True


def _mkstemp_in(directory):
    import tempfile
    return tempfile.mkstemp(prefix=".tmp-", dir=str(directory))


def _silent_unlink(path):
    try:
        os.unlink(path)
    except OSError:
        pass
