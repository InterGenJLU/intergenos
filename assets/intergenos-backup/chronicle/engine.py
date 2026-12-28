# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The Chronicle engine — owns all state and implements the verbs.

One privileged object that owns capture, the on-disk stores, retention, restore,
and verification. Both clients (the user-facing CLI/GUI and the automation
sentinel/pkm hook) drive it through the same verbs; neither holds policy.

Versions are ordered by a monotonic sequence number the engine allocates
(spec §14.3), stored in state.json alongside the adopted target and the pin set.
Wall-clock is recorded for display only; a backward wall-clock jump is detected
and flagged, never allowed to mis-order.
"""

import contextlib
import errno
import fcntl
import functools
import hashlib
import json
import logging
import os
import shutil
import stat
import threading
import time
import uuid
from pathlib import Path

from . import cas as _cas
from . import config as _config
from . import configstate as _configstate
from . import enumerate as _enumerate
from . import escalate as _escalate
from . import held_open as _held
from . import manifest as _manifest
from . import paths as _paths
from . import queue as _queue
from . import restorepoint as _restorepoint
from . import retention as _retention
from . import userdata as _userdata

# Every retention event is emitted here at WARNING. The daemon runs under systemd,
# whose journal carries the process's stderr — where an unconfigured logger's
# warnings go — so the journal is the durable copy of the bounded state record.
_LOG = logging.getLogger("chronicle.retention")
_CAPTURE_LOG = logging.getLogger("chronicle.capture")


class _StoreTransactionLock:
    def __init__(self, root):
        self.path = Path(root) / ".engine.lock"
        self.thread_lock = threading.RLock()
        self.local = threading.local()


_STORE_LOCKS = {}
_STORE_LOCKS_GUARD = threading.Lock()


def _raise_walk_error(error):
    raise error


def _store_paths(root):
    """Yield every allocated directory entry without following symlinks."""
    for dirpath, dirnames, filenames in os.walk(
        root, followlinks=False, onerror=_raise_walk_error
    ):
        yield dirpath
        for name in dirnames:
            path = os.path.join(dirpath, name)
            if os.path.islink(path):
                yield path
        for name in filenames:
            yield os.path.join(dirpath, name)


def _allocated_bytes(root, excluded_paths=()):
    """Physical bytes below root, counting each hardlinked inode once."""
    excluded = {os.fspath(path) for path in excluded_paths}
    seen = set()
    total = 0
    for path in _store_paths(root):
        if os.fspath(path) in excluded:
            continue
        metadata = os.lstat(path)
        identity = (metadata.st_dev, metadata.st_ino)
        if identity in seen:
            continue
        seen.add(identity)
        total += metadata.st_blocks * 512
    return total


def _cas_referenced_shas(inventories):
    referenced = set()
    # User-data hashes address files in version trees, not CAS objects.
    for layer in _paths.LOCAL_LAYERS:
        referenced |= _manifest.referenced_shas(inventories[layer])
    return referenced


def _store_transaction_lock(root):
    key = os.path.realpath(root)
    with _STORE_LOCKS_GUARD:
        lock = _STORE_LOCKS.get(key)
        if lock is None:
            lock = _StoreTransactionLock(key)
            _STORE_LOCKS[key] = lock
        return lock


def _state_locked(method):
    @functools.wraps(method)
    def locked(self, *args, **kwargs):
        with self._state_transaction():
            return method(self, *args, **kwargs)
    return locked


class EngineError(Exception):
    pass


class TargetAbsent(EngineError):
    """The chosen backup disk is not the one mounted at its folder."""


class TargetFailing(EngineError):
    """The backup disk is there and did not take a backup. `reason` says why:
    "full" or "unwritable"."""

    def __init__(self, reason, message):
        super().__init__(message)
        self.reason = reason


_FULL = (errno.ENOSPC, errno.EDQUOT)
_UNWRITABLE = (errno.EIO, errno.EROFS, errno.ENODEV, errno.ENXIO,
               errno.ESHUTDOWN, errno.EUCLEAN)


#: How long the backups in a target's folder itself are counted, in seconds,
#: before status answers with what it has.
_COUNT_FOR = 2


def _room(size):
    return (f"{size / 2**30:.1f} GiB" if size >= 2**30
            else f"{size / 2**20:.1f} MiB")


class Engine:
    def __init__(self, local_root=None, config=None, config_path=None,
                 now_fn=None):
        self.local_root = Path(local_root) if local_root else _paths.LOCAL_ROOT
        try:
            _paths.ensure_store_skeleton(self.local_root)
        except _held.HeldOpenRefused as refused:
            raise EngineError(
                f"the local store {self.local_root} is refused: {refused}"
            ) from refused
        self._transaction_lock = _store_transaction_lock(self.local_root)
        self._transaction_depth = 0
        self.config = config if config is not None else _config.load(config_path)
        self.local_store = _cas.ContentStore(self.local_root)
        self.queue = _queue.Queue(self.local_root)
        self._now_fn = now_fn or time.time
        self._counted_in_the_folder = {}
        self.state = {}
        with self._state_transaction(refresh=False):
            self.state = self._load_state()

    # -- state ----------------------------------------------------------

    @contextlib.contextmanager
    def _state_transaction(self, refresh=True):
        """Serialize one store operation across threads and processes."""
        shared = self._transaction_lock
        with shared.thread_lock:
            shared_depth = getattr(shared.local, "depth", 0)
            outer_store = shared_depth == 0
            if outer_store:
                fd = os.open(
                    shared.path,
                    os.O_CREAT | os.O_RDWR | getattr(os, "O_CLOEXEC", 0),
                    0o600,
                )
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX)
                except BaseException:
                    os.close(fd)
                    raise
                shared.local.fd = fd
            shared.local.depth = shared_depth + 1
            outer_instance = self._transaction_depth == 0
            self._transaction_depth += 1
            try:
                if refresh and outer_instance:
                    self.state = self._load_state()
                yield
            finally:
                self._transaction_depth -= 1
                shared.local.depth -= 1
                if outer_store:
                    fd = shared.local.fd
                    del shared.local.fd
                    fcntl.flock(fd, fcntl.LOCK_UN)
                    os.close(fd)

    def _load_state(self):
        p = _paths.state_path(self.local_root)
        default = {"sequence": 0, "pins": [], "target": None,
                   "last_capture": {}, "clock_last_wall": 0,
                   "clock_skew_events": [], "retention_events": [],
                   # A state that does not say is from an engine that kept no
                   # note of it, so what it may have left is looked for once.
                   "unfinished": True}
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return default
        except (OSError, ValueError) as error:
            raise EngineError(
                f"cannot load Chronicle state {p}: "
                f"{type(error).__name__}: {error}"
            ) from error
        if not isinstance(data, dict):
            raise EngineError(f"invalid Chronicle state {p}: expected an object")
        for k, v in default.items():
            data.setdefault(k, v)
        return data

    def _save_state(self):
        p = _paths.state_path(self.local_root)
        fd, tmp = _mkstemp_in(self.local_root)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.state, f, sort_keys=True)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, p)
        except BaseException:
            _silent_unlink(tmp)
            raise

    def _next_sequence(self):
        self.state["sequence"] = int(self.state.get("sequence", 0)) + 1
        self._save_state()
        return self.state["sequence"]

    def _wall_clock(self):
        now = int(self._now_fn())
        last = int(self.state.get("clock_last_wall", 0))
        if now < last:
            # Backward wall-clock jump — flagged, never allowed to mis-order
            # (ordering is by sequence, spec §14.3).
            self.state.setdefault("clock_skew_events", []).append(
                {"at_sequence": self.state.get("sequence", 0),
                 "from_wall": last, "to_wall": now}
            )
        self.state["clock_last_wall"] = max(now, last)
        return now

    # -- target ---------------------------------------------------------

    def target_root(self):
        """The target store root when the adopted backup disk is attached, else
        None (target_absence says why). Directory-class targets root at
        <mount>/ChronicleBackups.

        Every caller comes through here, so this is where the disk is known by
        its own mark: the folder alone proves nothing, because it stays when
        the disk goes and another disk can be mounted at it.

        Raises EngineError when the store root, or a directory above it, is
        one another account could change (paths.require_trusted_root): every
        verb that reads or writes the target refuses it, rather than capture
        into, or restore as root from, a store whose manifests and files
        another account could have replaced."""
        return self._attached_target()[0]

    def target_absence(self):
        """Why the adopted backup disk is not attached, in words, or None when
        it is attached or none was adopted."""
        return self._attached_target()[1]

    def _attached_target(self):
        """(store root, None) when the adopted disk is the one mounted at its
        folder, (None, why not) when it is not, (None, None) with no target."""
        t = self.state.get("target")
        if not t or not t.get("mountpoint"):
            return None, None
        mount = t["mountpoint"]
        why = (_paths.not_a_mounted_disk(mount)
               or _paths.no_longer_connected(mount))
        if why:
            return None, why
        root = _paths.target_store_root(
            mount, directory_class=(t.get("class") == "directory")
        )
        kept = t.get("store_id") or self._mark_known_by_its_versions(t, root)
        if kept is None:
            return None, (f"the disk mounted at {mount} holds nothing this "
                          f"machine recognises; if it is your backup disk, "
                          f"choose it again with: "
                          f"chronicle target adopt {mount}")
        try:
            mark = _paths.read_store_id(root)
        except OSError as error:
            return None, (f"the disk mounted at {mount} cannot be read: "
                          f"{error.strerror}")
        if mark != kept:
            return None, (f"the disk mounted at {mount} is not your backup "
                          f"disk; to back up to it instead, choose it with: "
                          f"chronicle target adopt {mount}")
        try:
            # A store not made yet is made under its mount by the first write.
            _paths.require_trusted_root(
                root if os.path.lexists(root) else mount)
        except FileNotFoundError:
            return None, f"{root} is gone"
        except _held.HeldOpenRefused as refused:
            raise EngineError(
                f"the backup target's store {root} is refused: {refused}"
            ) from refused
        return root, None

    @contextlib.contextmanager
    def _held_target(self, root):
        """The backup disk at `root`, held for one backup: yields (the root to
        write through, confirm).

        That root is the held directory itself, so every write lands on the
        disk that was checked or fails. The folder's name is not enough: when
        the disk goes, the name leads to the folder beneath, on the system
        disk. confirm() stands before anything is recorded: the disk has taken
        every byte, and it is still the one mounted there."""
        try:
            fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
                         | os.O_CLOEXEC)
        except OSError as error:
            raise TargetAbsent(self._absent_words()) from error
        held = Path(f"/proc/self/fd/{fd}")

        def confirm():
            _paths.sync_filesystem(fd)
            if not self._still_attached(fd):
                raise TargetAbsent(self._went_away_words())

        try:
            if not self._still_attached(fd):
                raise TargetAbsent(self._absent_words())
            yield held, confirm
        except TargetAbsent:
            raise
        except Exception as error:
            if not self._still_attached(fd):
                # What failed, the clean-up after it included, failed because
                # the disk is gone.
                raise TargetAbsent(self._went_away_words()) from error
            failing = self._disk_failure(error, fd)
            if failing is not None:
                raise failing from error
            raise
        finally:
            os.close(fd)

    def _disk_failure(self, error, fd):
        """What `error` says of the backup disk in a person's words, or None
        when it is of something else. The homes' own read errors do not come
        this far (userdata.SourceUnreadable)."""
        while error is not None and not isinstance(error, OSError):
            error = error.__cause__
        if error is None or isinstance(error, _held.HeldOpenRefused):
            return None
        mount = self.state["target"]["mountpoint"]
        kept = "Nothing was recorded on it; the backups already there are kept."
        if error.errno in _FULL:
            room = os.fstatvfs(fd)
            fits = (f"this backup does not fit in the "
                    f"{_room(room.f_bavail * room.f_frsize)} left on it"
                    if room.f_favail or not room.f_files
                    else "it can hold no more files")
            return TargetFailing("full", (
                f"the backup disk at {mount} is full: {fits}. {kept} Old "
                f"versions are not deleted by themselves: make room on the "
                f"disk, or choose a larger one."))
        if error.errno in _UNWRITABLE:
            return TargetFailing("unwritable", (
                f"the backup disk at {mount} could not be written: "
                f"{os.strerror(error.errno)}. {kept} The disk may be failing, "
                f"or its connection."))
        return None

    @contextlib.contextmanager
    def _one_local_version(self, waiting=None):
        """The writing of one version into the machine's own store. Yields
        (the store to write to, confirm). confirm() stands right before the
        version gets its name: the disk has taken every file, and whoever
        waits for the version still does.

        The store is held from before the first write, because a write that
        fails is told to a descriptor that was open by then. Whatever ends the
        version takes back the files it alone brought, so that neither a
        caller that left nor a full disk leaves the system disk fuller."""
        store = _cas.ContentStore(
            self.local_root, waiting.in_a_file if waiting else None)
        fd = os.open(self.local_root,
                     os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)

        def confirm():
            _paths.sync_filesystem(fd)
            if waiting is not None:
                waiting.still_there()

        try:
            yield store, confirm
        except BaseException:
            try:
                self._discard_unreferenced_blobs(self.local_root, store.brought)
                self.state["unfinished"] = False
                self._save_state()
            except Exception as left:
                _CAPTURE_LOG.warning(
                    "The files of a version that was not finished could not "
                    "all be removed: %s", left)
            raise
        finally:
            os.close(fd)
        self.state["unfinished"] = False  # saved with the version's time
        self._say_renewed(store, "the machine's own backup store")

    @staticmethod
    def _say_renewed(store, where):
        """A damaged file is mended where its bytes are at hand, never without
        a word: a power cut leaves some, and so does a disk that is failing."""
        if store.renewed:
            _CAPTURE_LOG.warning(
                "%d file(s) in %s were damaged, as a power cut or a failing "
                "disk leaves them, and were written again.",
                len(store.renewed), where)

    @_state_locked
    def remove_unfinished(self):
        """Take away what a version that never got its name left in the
        machine's own store: its engine was restarted, was killed or lost its
        power in the middle. No version names those files, and nothing else
        would ever remove them.

        Every version is written under the lock this holds, so what is found
        here has no writer. What cannot be removed takes room and nothing
        else: it is told, and the work goes on."""
        if not self.state["unfinished"]:
            return
        try:
            for layer in _paths.LOCAL_LAYERS:
                for left in _paths.versions_dir(self.local_root, layer).glob(
                        ".tmp-*"):
                    left.unlink()
            removed = self._gc(self.local_root)
        except (EngineError, OSError) as error:
            _CAPTURE_LOG.warning(
                "What an unfinished version left in the machine's own backup "
                "store could not be removed: %s", error)
            return
        if removed:
            _CAPTURE_LOG.warning(
                "A version was cut off before it was finished. The %d file(s) "
                "it left in the machine's own backup store are removed.",
                len(removed))
        self.state["unfinished"] = False
        self._save_state()

    def _record_failure(self, layer, error):
        """Keep why the newest backup of a layer failed until one succeeds, so
        that status and the window say it: nobody watches a scheduled run. The
        words name no path of a home; every account may ask for status."""
        self.state.setdefault("backup_failures", {})[layer] = {
            "wall_clock": int(self._now_fn()),
            "reason": getattr(error, "reason", "failed"),
            "error": str(error) if isinstance(error, TargetFailing) else (
                "the last backup did not succeed; the journal says why"),
        }
        try:
            self._save_state()
        except OSError as unsaved:
            _CAPTURE_LOG.warning(
                "The failed %s backup could not be noted: %s", layer, unsaved)

    def _forget_failure(self, layer):
        self.state.get("backup_failures", {}).pop(layer, None)

    def _still_attached(self, fd):
        """The directory held at `fd` is the adopted disk's store, and is the
        one its folder's name leads to."""
        try:
            root = self._attached_target()[0]
            return (root is not None
                    and os.path.samestat(os.stat(root), os.fstat(fd)))
        except OSError:
            return False

    def _went_away_words(self):
        why = self.target_absence()
        return ("the backup disk went away while the backup ran"
                + (f": {why}" if why else "")
                + ". Nothing was recorded")

    def _mark_known_by_its_versions(self, target, root):
        """The mark of a disk adopted before disks were marked, which this
        binds at its first use, or None when it is not known to be that disk.

        The local layers are copied to the disk under the same version ids (a
        sequence and a hash of the content), so a disk that holds one this
        machine also holds is this machine's: nobody has to choose it again."""
        def held(store):
            found = set()
            for layer in _paths.LOCAL_LAYERS:
                try:
                    names = os.listdir(_paths.versions_dir(store, layer))
                except OSError:
                    continue
                found.update((layer, name) for name in names
                             if _manifest.is_canonical_version_id(
                                 name.removesuffix(".json")))
            return found

        if not held(self.local_root) & held(root):
            return None
        try:
            _paths.require_trusted_root(root)
            mark = _paths.ensure_store_id(root)
        except OSError as error:
            raise EngineError(
                f"the backup target's store {root} could not be marked as "
                f"this machine's: {error}") from error
        with self._state_transaction():
            now = self.state.get("target") or {}
            if now.get("mountpoint") == target["mountpoint"]:
                now["store_id"] = mark
                self._save_state()
        return mark

    def target_store(self):
        root = self.target_root()
        return _cas.ContentStore(root) if root else None

    def target_scan(self, home_estimate_bytes=None, floor_bytes=None,
                    _lsblk_json=None):
        if home_estimate_bytes is None:
            home_estimate_bytes = self._estimate_home_size()
        if floor_bytes is None:
            floor_bytes = self.config.size_floor_bytes
        return _enumerate.scan(
            home_estimate_bytes, floor_bytes,
            cap_default_bytes=self.config.target_size_cap_bytes,
            _lsblk_json=_lsblk_json,
        )

    @_state_locked
    def target_adopt(self, mountpoint, target_class="whole-volume",
                     device=None, cap_bytes=None):
        """Initialize a target and record it. Creates the store skeleton at the
        resolved root (directory-class => <mount>/ChronicleBackups) and marks
        the store, so that from here on the disk is known by its mark.

        Only a folder on a disk of its own is taken, the one it is mounted at
        or one on it: any other is on the system disk, where a backup would
        fill it and be lost with it."""
        if target_class not in ("whole-volume", "directory"):
            raise EngineError(f"unknown target class: {target_class}")
        mountpoint = os.path.normpath(os.fspath(mountpoint))
        if not os.path.isabs(mountpoint):
            raise EngineError(
                f"a target is adopted by its absolute mountpoint, not "
                f"{mountpoint!r}")
        root = _paths.target_store_root(
            mountpoint, directory_class=(target_class == "directory")
        )
        # The mountpoint and every directory above it, then the store root
        # made in it, must be ones no other account can change: the store
        # holds what a restore writes as root (paths.require_trusted_root).
        why = (_paths.not_a_mounted_disk(mountpoint)
               or _paths.no_longer_connected(mountpoint))
        if why:
            raise EngineError(
                f"{why}: mount the backup disk first, then choose the folder "
                f"it is mounted at. Nothing was written.")
        try:
            _paths.require_trusted_root(mountpoint)
            _paths.ensure_store_skeleton(root)
            mark = _paths.ensure_store_id(root)
        except (_held.HeldOpenRefused, FileNotFoundError) as refused:
            raise EngineError(
                f"{mountpoint} cannot hold a backup target: {refused}"
            ) from refused
        self._take_the_last_backup_of(mark)
        self.state["target"] = {
            "class": target_class, "mountpoint": str(mountpoint),
            "device": device, "cap_bytes": cap_bytes, "store_id": mark,
        }
        self.state["backup_failures"] = {}
        self._save_state()
        return {"adopted": True, "root": str(root), "class": target_class}

    def _take_the_last_backup_of(self, mark):
        """The time of the last backup of the homes belongs to the disk that
        holds it: it is kept with that disk's mark, and the disk now chosen
        brings its own, or none until this machine has backed up to it. What
        another machine left on it is no backup of this one."""
        last = self.state.setdefault("last_capture", {})
        by_disk = self.state.setdefault("last_backup_by_disk", {})
        made = last.pop(_paths.LAYER_USER_DATA, None)
        before = (self.state.get("target") or {}).get("store_id")
        if before and made:
            by_disk[before] = made
        if mark in by_disk:
            last[_paths.LAYER_USER_DATA] = by_disk[mark]

    # -- capture --------------------------------------------------------

    @_state_locked
    def capture(self, layer, scope=None, reason="", sync=True, estimate=None,
                waiting=None):
        """Take a version of a layer. sync=True blocks and returns the
        version-id; sync=False writes a durable queue intent for off-peak drain
        and returns the intent id (spec §5). `waiting` (restorepoint.Waiting)
        is whoever waits for the restore point of a pending transaction."""
        if layer not in _paths.LAYERS:
            raise EngineError(f"unknown layer: {layer}")
        if not sync:
            intent = {"layer": layer, "scope": scope, "reason": reason,
                      "trigger_time": self._wall_clock(),
                      "estimate": int(estimate or 0)}
            waiting = self.queue.of_layer(layer) if (
                layer in _paths.TARGET_ONLY_LAYERS) else []
            result = {"queued": (waiting[0]["id"] if waiting
                                 else self.queue.enqueue(intent))}
            self._save_state()
            result["queue_summary"] = self.queue_status()["summary"]
            return result
        try:
            vid, refused = self._capture_now(layer, scope, reason, waiting)
        except TargetAbsent:
            raise  # status says so by itself, for as long as it is so
        except _restorepoint.CallerGone as gone:
            # Nobody is left to be told, so the journal is.
            _CAPTURE_LOG.warning("%s", gone)
            raise
        except Exception as error:
            if layer in _paths.TARGET_ONLY_LAYERS:
                self._record_failure(layer, error)
            raise
        result = {"version_id": vid,
                  "unreadable": self._unreadable_of(layer, vid)}
        if refused:
            result.update(mirrored=False, target_refused=refused)
        return result

    def _unreadable_of(self, layer, version_id):
        """The paths the capture could not read, from the committed manifest.

        Read back from what was written rather than carried out of the capture
        in memory, so the answer a person is given is the answer the manifest
        holds. Capture is a .manage-tier verb, which is the tier the polkit
        policy reserves for responses that can name paths, so returning them
        here discloses nothing the caller was not already authorized for.
        """
        root = self._store_root_for(layer)
        m = _manifest.find_version(root, layer, version_id) if root else None
        return list((m or {}).get("unreadable", []))

    def _capture_now(self, layer, scope, reason, waiting=None):
        if layer in _paths.LOCAL_LAYERS:
            self.remove_unfinished()
            self.state["unfinished"] = True  # saved with the number
        seq = self._next_sequence()
        wall = self._wall_clock()
        mirror_refused = None
        if layer == _paths.LAYER_CONFIG_STATE:
            paths_set = scope or _configstate.DEFAULT_CONFIG_PATHS
            with self._one_local_version() as (store, confirm):
                vid = _configstate.capture(
                    paths_set, self.local_root, store, seq, wall, reason,
                    store_roots=self._capture_store_roots(),
                    confirm=confirm,
                )
        elif layer == _paths.LAYER_RESTORE_POINT:
            # pkm's pre-transaction handler hands a footprint dict over; an
            # on-demand capture (no scope, or the CLI's PATH list) gets the
            # footprint of no pending transaction: those paths and pkm.db.
            footprint = scope
            if not isinstance(footprint, dict):
                waiting = None  # no transaction goes on without it
                try:
                    footprint = _restorepoint.on_demand_footprint(scope, reason)
                except ValueError as error:
                    raise EngineError(str(error)) from error
            with self._one_local_version(waiting) as (store, confirm):
                vid = _restorepoint.capture_from_footprint(
                    footprint, self.local_root, store, seq, wall,
                    confirm=confirm, waiting=waiting,
                )
        elif layer == _paths.LAYER_USER_DATA:
            target_root = self.target_root()
            if not target_root:
                raise TargetAbsent(self._absent_words())
            self._cap_inventory_preflight(target_root)
            with self._held_target(target_root) as (held, confirm):
                prev = self._latest(_paths.LAYER_USER_DATA, root=held)
                if prev and prev["sequence"] >= seq:
                    # A machine installed again counts from 1, and its old
                    # disk holds higher numbers: they are the older versions,
                    # so the count goes on after them. Saved with the version.
                    seq = self.state["sequence"] = prev["sequence"] + 1
                vid = _userdata.capture(
                    self.config.user_data_paths, held, prev, seq, wall,
                    reason, is_excluded=self.config.is_excluded,
                    store_roots=self._capture_store_roots(), confirm=confirm,
                )
            self._finalize_target_candidate(target_root, layer, vid)
            self._forget_failure(layer)
            # Every one of them asked for the whole of the homes as they are.
            for intent in self.queue.of_layer(layer):
                self.queue.remove(intent["id"])
        else:  # pragma: no cover - guarded above
            raise EngineError(f"unhandled layer: {layer}")
        if layer in _paths.LOCAL_LAYERS:
            try:
                mirror_refused = self._mirror_to_target(layer, vid, waiting)
            except Exception as mirror_error:
                try:
                    self._rollback_local_capture(layer, vid)
                except Exception as rollback_error:
                    raise EngineError(
                        f"mirror failed ({type(mirror_error).__name__}: "
                        f"{mirror_error}) and local capture rollback failed "
                        f"({type(rollback_error).__name__}: {rollback_error})"
                    ) from mirror_error
                raise
            if mirror_refused:
                _CAPTURE_LOG.warning(
                    "Local %s version %s kept, not mirrored: %s",
                    layer, vid, mirror_refused)
        self.state.setdefault("last_capture", {})[layer] = wall
        self._save_state()
        return vid, mirror_refused

    def _rollback_local_capture(self, layer, version_id):
        """Remove one local version whose required target mirror failed."""
        manifest = _manifest.find_version(self.local_root, layer, version_id)
        if manifest is None:
            raise EngineError(
                f"local capture {version_id} is missing during mirror rollback"
            )
        candidate_shas = _manifest.referenced_shas([manifest])
        self._drop_version(self.local_root, layer, manifest)
        self._discard_unreferenced_blobs(self.local_root, candidate_shas)

    def _discard_unreferenced_blobs(self, store_root, candidates):
        """Remove named unreferenced blobs and verify each removal."""
        candidates = set(candidates)
        if not candidates:
            return
        inventories = self._complete_manifest_inventory(store_root)
        referenced = _cas_referenced_shas(inventories)
        store = _cas.ContentStore(store_root)
        for sha in sorted(candidates):
            if sha in referenced:
                continue
            path = store.blob_path(sha)
            try:
                path.unlink()
            except FileNotFoundError:
                continue
            shard = path.parent
            if shard.exists() and not any(shard.iterdir()):
                shard.rmdir()
            if path.exists():
                raise EngineError(
                    f"unreferenced blob remains after rollback: {sha}"
                )

    def _finalize_target_candidate(
        self, target_root, layer, version_id, created=()
    ):
        """Enforce the cap and roll back this candidate on any refusal."""
        candidate = _manifest.find_version(target_root, layer, version_id)
        candidate_shas = (
            _manifest.referenced_shas([candidate])
            if candidate is not None and layer in _paths.LOCAL_LAYERS
            else set()
        )
        try:
            self._enforce_directory_target_cap(
                target_root, candidate=(layer, version_id)
            )
        except Exception as cap_error:
            manifest = _manifest.find_version(target_root, layer, version_id)
            if manifest is not None:
                try:
                    self._prune_versions(
                        target_root, layer, [manifest], reason="cap"
                    )
                except Exception as rollback_error:
                    raise EngineError(
                        f"directory target cap failed ({type(cap_error).__name__}: "
                        f"{cap_error}) and candidate rollback failed "
                        f"({type(rollback_error).__name__}: {rollback_error})"
                    ) from cap_error
            try:
                self._discard_unreferenced_blobs(
                    target_root, set(created) | candidate_shas
                )
            except Exception as rollback_error:
                raise EngineError(
                    f"directory target cap failed ({type(cap_error).__name__}: "
                    f"{cap_error}) and target blob rollback failed "
                    f"({type(rollback_error).__name__}: {rollback_error})"
                ) from cap_error
            raise

    def _mirror_to_target(self, layer, version_id, waiting=None):
        """Copy a local-layer version (manifest + its blobs) to the target when
        one is attached, so the target is a complete recovery source (spec §10:
        config-state + restore-points live local AND on target)."""
        try:
            target_root = self.target_root()
        except EngineError as refused:
            # Refusing an unusable target does not invalidate the local layer.
            # Other failures after mirroring begins still roll the capture back.
            return str(refused)
        if not target_root:
            return
        m = _manifest.find_version(self.local_root, layer, version_id)
        if not m:
            return
        self._cap_inventory_preflight(target_root)
        try:
            with self._held_target(target_root) as (held, confirm):
                created = self._copy_to_target(m, held, confirm, waiting)
        except TargetAbsent as gone:
            # As with a disk that was away from the start: the local version
            # is what the disk's copy is a copy of, and it is kept.
            return str(gone)
        except TargetFailing as failing:
            # A full backup disk must not take the machine's own history, or
            # the undo of a package change, with it.
            self._record_failure(layer, failing)
            return str(failing)
        self._finalize_target_candidate(
            target_root, layer, version_id, created=created
        )
        self._forget_failure(layer)

    def _copy_to_target(self, m, target_root, confirm, waiting=None):
        """Write one local version to the backup disk; returns the blobs made.

        Whoever waits is given a sign of life and is not asked whether it
        still does: the version has its name, its files were all read while it
        waited, and the copy is made from them."""
        tstore = _cas.ContentStore(
            target_root, waiting.sign_of_life if waiting else None)
        created = tstore.brought
        try:
            for e in m.get("entries", []):
                if e.get("type") == _manifest.T_FILE and e.get("sha256"):
                    expected = e["sha256"]
                    if not tstore.holds(expected):
                        # A file of the store may be larger than the memory.
                        stored = tstore.put_file(
                            self.local_store.blob_path(expected))
                        if stored != expected:
                            raise _cas.CorruptBlob(
                                f"source blob changed while mirroring: expected "
                                f"{expected}, found {stored}"
                            )
            _manifest.commit_manifest(target_root, m, confirm)
        except Exception as mirror_error:
            try:
                self._discard_unreferenced_blobs(target_root, created)
            except Exception as cleanup_error:
                raise EngineError(
                    f"target mirror failed ({type(mirror_error).__name__}: "
                    f"{mirror_error}) and target cleanup failed "
                    f"({type(cleanup_error).__name__}: {cleanup_error})"
                ) from mirror_error
            raise
        self._say_renewed(
            tstore, f"the backup disk at {self.state['target']['mountpoint']}")
        return created

    def _absent_words(self):
        why = self.target_absence()
        if why is None:
            return ("no backup disk has been chosen; user-data is kept on one "
                    "only (chronicle target scan lists the disks)")
        return f"the backup disk is not attached: {why}"

    def _store_root_for(self, layer):
        if layer in _paths.TARGET_ONLY_LAYERS:
            return self.target_root()
        return self.local_root

    def _latest(self, layer, root=None):
        root = root or self._store_root_for(layer)
        if not root:
            return None
        vs = _manifest.list_versions(root, layer)
        return vs[-1] if vs else None

    # -- read verbs -----------------------------------------------------

    @_state_locked
    def list_versions(self, layer, since=None, until=None):
        root = self._store_root_for(layer)
        if not root:
            return []
        pins = set(self.state.get("pins", []))
        out = []
        for m in _manifest.list_versions(root, layer):
            w = m.get("wall_clock", 0)
            if since is not None and w < since:
                continue
            if until is not None and w > until:
                continue
            out.append({
                "version_id": m["version_id"], "layer": layer,
                "sequence": m["sequence"], "wall_clock": w,
                "reason": m.get("reason", ""),
                "pinned": m["version_id"] in pins,
                "files": sum(1 for e in m.get("entries", [])
                             if e.get("type") == _manifest.T_FILE),
                # A COUNT only. list is a .read-tier verb and the policy keeps
                # paths out of that tier; the count is what makes a short
                # version visible in the timeline, while capture and the
                # manifest verb carry the paths for callers authorized to see
                # them.
                "unreadable": len(_manifest.not_saved(m.get("unreadable"))),
            })
        return out

    @_state_locked
    def get_manifest(self, layer, version_id):
        root = self._store_root_for(layer)
        if not root:
            raise TargetAbsent(self._absent_words())
        m = _manifest.find_version(root, layer, version_id)
        if not m:
            raise EngineError(f"version {version_id} not found in {layer}")
        return m

    @_state_locked
    def diff(self, layer, version_id, path):
        """then-vs-now for a config path: compare the stored sha to the live
        file's sha (feeds config restore, spec §8)."""
        m = self.get_manifest(layer, version_id)
        entry = next((e for e in m["entries"] if e["path"] == path), None)
        if entry is None:
            raise EngineError(f"{path} is not in version {version_id}")
        stored = entry.get("sha256")
        # The live path is in a directory its account may control: it is
        # walked to by descriptor and held before it is opened, so a link
        # there is never followed and a FIFO or a device is never opened.
        live = refused = None
        try:
            fd, _info = _held.open_held(path, os.O_RDONLY)
        except FileNotFoundError:
            pass
        except _held.HeldOpenRefused as error:
            refused = str(error)
        else:
            with os.fdopen(fd, "rb") as f:
                live = _sha256_stream(f)
        result = {"path": path, "stored_sha256": stored, "live_sha256": live,
                  "changed": stored != live, "live_exists": live is not None}
        if refused is not None:
            result["live_refused"] = refused
        return result

    # -- verify / scrub -------------------------------------------------

    @_state_locked
    def verify(self, layer, version_id):
        root = self._store_root_for(layer)
        if not root:
            raise TargetAbsent(self._absent_words())
        m = _manifest.find_version(root, layer, version_id)
        if not m:
            raise EngineError(f"version {version_id} not found")
        if layer == _paths.LAYER_USER_DATA:
            # Tree-backed: re-hash the version-tree file, not a CAS blob.
            def _check(e):
                src = _userdata.read_file(root, version_id, e)
                if not src.exists():
                    if _manifest.may_store_nothing(e):
                        return None
                    return f"missing stored file for {e['path']}"
                if _cas.sha256_file(src) != e.get("sha256"):
                    return f"corrupt stored file for {e['path']}"
                return None
            ok, problems = _manifest.verify_version(root, m, None, file_checker=_check)
        else:
            store = self.local_store if root == self.local_root else _cas.ContentStore(root)
            ok, problems = _manifest.verify_version(root, m, store)
        return {"version_id": version_id, "ok": ok, "problems": problems}

    @_state_locked
    def scrub(self):
        """Validate every manifest, reference, blob, and user-data file."""
        report = {"corrupt": [], "clean": True}
        roots = []
        seen_roots = set()
        try:
            target_root, absent = self._attached_target()
        except EngineError as refused:
            target_root = absent = None
            report["target_refused"] = str(refused)
        if absent:
            report["target_absent"] = absent
        for candidate in filter(None, [self.local_root, target_root]):
            root = Path(candidate)
            key = os.path.realpath(root)
            if key not in seen_roots:
                roots.append(root)
                seen_roots.add(key)

        names_only = {}
        for root in roots:
            inventories = {}
            for layer in _paths.LAYERS:
                manifests, problems = _manifest.inspect_versions(root, layer)
                inventories[layer] = manifests
                for problem in problems:
                    versions = (
                        [problem["version_id"]]
                        if problem.get("version_id") else []
                    )
                    report["corrupt"].append({
                        "kind": problem["kind"],
                        "path": problem["path"],
                        "store": str(root),
                        "versions": versions,
                        "problem": problem["problem"],
                    })

            # CAS-backed layers: check that every reference exists, then hash
            # every object and report its full CAS-backed version blast radius.
            store = _cas.ContentStore(root)
            refs = self._blob_to_versions(inventories)
            for sha, versions in sorted(refs.items()):
                if not store.exists(sha):
                    report["corrupt"].append({
                        "kind": "missing-blob",
                        "sha256": sha,
                        "store": str(root),
                        "versions": sorted(versions),
                        "problem": "referenced content-addressed blob is missing",
                    })
            for sha in store.scrub():
                report["corrupt"].append({
                    "kind": "corrupt-blob",
                    "sha256": sha,
                    "store": str(root),
                    "versions": sorted(refs.get(sha, [])),
                    "problem": "blob bytes do not match its content address",
                })

            # Tree-backed user-data: re-hash each version tree's files.
            for m in inventories[_paths.LAYER_USER_DATA]:
                for e in m.get("entries", []):
                    if e.get("type") != _manifest.T_FILE:
                        continue
                    src = _userdata.read_file(root, m["version_id"], e)
                    if not src.exists() and _manifest.may_store_nothing(e):
                        names_only.setdefault(e["path"], []).append(
                            m["version_id"])
                        continue
                    if not src.exists():
                        report["corrupt"].append({
                            "kind": "missing-user-data",
                            "path": e["path"],
                            "store": str(root),
                            "versions": [m["version_id"]],
                            "problem": "stored user-data file is missing",
                        })
                        continue
                    try:
                        actual = _cas.sha256_file(src)
                    except OSError as exc:
                        report["corrupt"].append({
                            "kind": "unreadable-user-data",
                            "path": e["path"],
                            "store": str(root),
                            "versions": [m["version_id"]],
                            "problem": f"{type(exc).__name__}: {exc}",
                        })
                        continue
                    if actual != e.get("sha256"):
                        report["corrupt"].append({
                            "kind": "corrupt-user-data",
                            "path": e["path"],
                            "store": str(root),
                            "versions": [m["version_id"]],
                            "problem": "stored bytes do not match the manifest",
                        })
        if names_only:
            report["names_only"] = [{"path": p, "versions": v}
                                    for p, v in sorted(names_only.items())]
        report["clean"] = not report["corrupt"]
        return report

    def _blob_to_versions(self, inventories):
        idx = {}
        for layer in _paths.LOCAL_LAYERS:
            for m in inventories[layer]:
                for e in m.get("entries", []):
                    if e.get("type") == _manifest.T_FILE and e.get("sha256"):
                        idx.setdefault(e["sha256"], set()).add(m["version_id"])
        return idx

    # -- pins -----------------------------------------------------------

    @_state_locked
    def pin(self, version_id):
        pins = self.state.setdefault("pins", [])
        if version_id not in pins:
            pins.append(version_id)
            self._save_state()
        return {"pinned": version_id}

    @_state_locked
    def unpin(self, version_id):
        pins = self.state.setdefault("pins", [])
        if version_id in pins:
            pins.remove(version_id)
            self._save_state()
        return {"unpinned": version_id}

    # -- retention ------------------------------------------------------

    @_state_locked
    def retention_apply(self, layer):
        """Run graduated thinning for a layer, then GC unreferenced blobs. Pins
        are never pruned (spec §7)."""
        root = self._store_root_for(layer)
        if not root:
            return {"pruned": [], "note": "layer store not present"}
        inventories = self._complete_manifest_inventory(root)
        now = self._wall_clock()
        pins = set(self.state.get("pins", []))
        raw = inventories[layer]
        vs = [{"version_id": m["version_id"], "sequence": m["sequence"],
               "wall_clock": m.get("wall_clock", 0),
               "pinned": m["version_id"] in pins} for m in raw]
        if layer == _paths.LAYER_USER_DATA:
            keep = _retention.thin_keep_user_data(vs, now)
        elif layer == _paths.LAYER_CONFIG_STATE:
            keep = _retention.thin_keep_config_state(vs, now)
        else:
            keep = _retention.thin_keep_restore_points(vs)
        prune_ids = _retention.prune_set(vs, keep)
        manifests_by_id = {m["version_id"]: m for m in raw}
        self._prune_versions(
            root, layer, [manifests_by_id[vid] for vid in prune_ids],
            reason="thinning",
        )
        inventories[layer] = [
            m for m in inventories[layer]
            if m.get("version_id") not in prune_ids
        ]
        self._gc(root, inventories)
        cap_pruned = self._enforce_directory_target_cap(root)
        cap_pruned_ids = set(cap_pruned)
        self._save_state()
        return {
            "pruned": prune_ids + [
                version_id for version_id in cap_pruned
                if version_id not in prune_ids
            ],
            "kept": sorted(set(keep) - cap_pruned_ids),
        }

    def _directory_target_cap(self, root):
        target = self.state.get("target") or {}
        cap = target.get("cap_bytes")
        try:
            active_root = self.target_root()
        except EngineError:
            if Path(root) == self.local_root:
                return None  # A refused target's cap does not govern local history.
            raise
        if (
            target.get("class") != "directory"
            or cap is None
            or active_root is None
            or os.path.realpath(root) != os.path.realpath(active_root)
        ):
            return None
        try:
            cap = int(cap)
        except (TypeError, ValueError) as exc:
            raise EngineError(f"invalid directory target cap: {cap!r}") from exc
        if cap < 0:
            raise EngineError(f"invalid directory target cap: {cap}")
        return cap

    def _cap_inventory_preflight(self, root):
        if self._directory_target_cap(root) is not None:
            self._complete_manifest_inventory(root)

    def _projected_target_usage(self, root, inventories, removed):
        removed = set(removed)
        excluded = set()
        remaining = {}
        for layer, manifests in inventories.items():
            remaining[layer] = []
            for manifest in manifests:
                key = (layer, manifest["version_id"])
                if key not in removed:
                    remaining[layer].append(manifest)
                    continue
                excluded.add(manifest["_path"])
                if layer == _paths.LAYER_USER_DATA:
                    tree = _userdata.userdata_tree(root, manifest["version_id"])
                    if tree.is_symlink():
                        excluded.add(tree)
                    elif tree.exists():
                        excluded.update(_store_paths(tree))

        referenced = _cas_referenced_shas(remaining)
        store = _cas.ContentStore(root)
        for sha in store.iter_blobs():
            if sha not in referenced:
                excluded.add(store.blob_path(sha))

        if store.cas.exists():
            excluded_text = {os.fspath(path) for path in excluded}
            for shard in store.cas.iterdir():
                if not shard.is_dir():
                    continue
                if not any(
                    os.fspath(child) not in excluded_text
                    for child in shard.iterdir()
                ):
                    excluded.add(shard)
        return _allocated_bytes(root, excluded)

    def _reject_cap_candidate(self, root, inventories, candidate, message):
        if candidate is not None:
            layer, version_id = candidate
            manifest = next(
                (m for m in inventories[layer]
                 if m["version_id"] == version_id),
                None,
            )
            if manifest is not None:
                self._prune_versions(
                    root, layer, [manifest], reason="cap"
                )
                inventories[layer] = [
                    m for m in inventories[layer]
                    if m["version_id"] != version_id
                ]
        raise EngineError(message)

    def _collect_cap_orphans(self, root, inventories):
        """Collect current CAS orphans before deciding version reclamation."""
        self._gc(root, inventories)
        referenced = _cas_referenced_shas(inventories)
        store = _cas.ContentStore(root)
        leftovers = sorted(
            sha for sha in store.iter_blobs() if sha not in referenced
        )
        if leftovers:
            raise EngineError(
                "directory target cap cleanup could not remove unreferenced "
                "blobs: " + ", ".join(leftovers)
            )

    def _enforce_directory_target_cap(self, root, candidate=None):
        """Prune a directory target to its physical cap, or reject candidate.

        The whole oldest-first plan is proven before its first unlink. A new
        candidate is never counted as reclaimable: if prior unpinned history
        cannot make it fit, only that candidate is rolled back.
        """
        cap = self._directory_target_cap(root)
        if cap is None:
            return []
        if _allocated_bytes(root) <= cap:
            return []
        inventories = self._complete_manifest_inventory(root)
        self._collect_cap_orphans(root, inventories)
        if _allocated_bytes(root) <= cap:
            return []
        user_data = sorted(
            inventories[_paths.LAYER_USER_DATA],
            key=lambda manifest: int(manifest["sequence"]),
        )
        protected_id = (
            candidate[1]
            if candidate is not None
            and candidate[0] == _paths.LAYER_USER_DATA
            else None
        )
        history = [
            manifest for manifest in user_data
            if manifest["version_id"] != protected_id
        ]
        prior = {
            (_paths.LAYER_USER_DATA, manifest["version_id"])
            for manifest in history
        }

        minimum = self._projected_target_usage(root, inventories, prior)
        if minimum > cap:
            self._reject_cap_candidate(
                root,
                inventories,
                candidate,
                "directory target cap exceeded: minimum projected use "
                f"is {minimum} bytes, above the {cap}-byte cap",
            )

        pins = set(self.state.get("pins", []))
        current = _allocated_bytes(root)
        need = current - cap
        projected = current
        projected_removed = set()
        versions = []
        for manifest in history:
            version_id = manifest["version_id"]
            pinned = version_id in pins
            reclaimable = 0
            if not pinned:
                key = (_paths.LAYER_USER_DATA, version_id)
                next_removed = projected_removed | {key}
                next_projected = self._projected_target_usage(
                    root, inventories, next_removed
                )
                reclaimable = max(0, projected - next_projected)
                projected_removed = next_removed
                projected = next_projected
            versions.append({
                "version_id": version_id,
                "sequence": int(manifest["sequence"]),
                "wall_clock": manifest.get("wall_clock", 0),
                "pinned": pinned,
                "size_bytes": reclaimable,
            })
        try:
            order, _freed = _retention.volume_full_prune_plan(versions, need)
        except _retention.PinsHoldingSpace:
            self._reject_cap_candidate(
                root,
                inventories,
                candidate,
                "directory target cap exceeded: pinned versions are holding "
                "space; unpin a version or raise the cap",
            )

        by_id = {manifest["version_id"]: manifest for manifest in history}
        plan = [by_id[version_id] for version_id in order]
        self._prune_versions(
            root, _paths.LAYER_USER_DATA, plan, reason="cap"
        )
        inventories[_paths.LAYER_USER_DATA] = [
            manifest for manifest in inventories[_paths.LAYER_USER_DATA]
            if manifest["version_id"] not in set(order)
        ]
        self._gc(root, inventories)
        actual = _allocated_bytes(root)
        if actual > cap:
            raise EngineError(
                "directory target cap enforcement stopped: physical use is "
                f"{actual} bytes after the planned prune, above the "
                f"{cap}-byte cap"
            )
        return order

    # The engine keeps the newest retention records in persistent state, and
    # eviction never drops an announcement whose plan has no terminal record —
    # an interrupted plan stays visible until it is resolved. Every event also
    # goes to the module logger (see _LOG). Review finding R2, 2026-09-11: the
    # earlier unconditional newest-200 eviction could erase an unresolved plan,
    # and the comment here claimed a journal timer task that did not exist.
    _RETENTION_EVENTS_KEPT = 200
    _RETENTION_TERMINAL = ("prune-completed", "prune-stopped", "prune-refused")

    def _record_retention_event(self, kind, layer, reason, version_ids, **extra):
        event = {"kind": kind, "layer": layer, "reason": reason,
                 "version_ids": list(version_ids),
                 "at_sequence": self.state.get("sequence", 0),
                 "wall_clock": self._wall_clock()}
        event.update(extra)
        events = self.state.setdefault("retention_events", [])
        events.append(event)
        events[:] = self._evict_retention_events(events)
        self._save_state()
        _LOG.warning(
            "retention %s layer=%s reason=%s plan=%s root=%s versions=%s%s",
            kind, layer, reason, event.get("plan", "-"), event.get("root", "-"),
            ",".join(event["version_ids"]) or "-",
            f" error={extra['error']}" if "error" in extra else "",
        )

    def _evict_retention_events(self, events):
        """Keep the newest records, plus every older announcement whose plan
        has no terminal record (completed / stopped / refused). An announcement
        without a plan id predates plan ids and is kept as unresolved."""
        keep = self._RETENTION_EVENTS_KEPT
        if len(events) <= keep:
            return list(events)
        old, recent = events[:-keep], events[-keep:]
        resolved = {e.get("plan") for e in events
                    if e.get("kind") in self._RETENTION_TERMINAL and e.get("plan")}
        unresolved = [e for e in old
                      if e.get("kind") == "prune-announced"
                      and (not e.get("plan") or e["plan"] not in resolved)]
        return unresolved + recent

    def _prune_versions(self, root, layer, manifests, reason):
        """Remove a planned set of versions all-before-any, announced, and
        fail-loud (spec §7: pruning is loud and announced before it runs).

        Every candidate is checked with the non-mutating validator first; one
        refused candidate refuses the whole plan and nothing is removed. The
        plan is then recorded in persistent state (prune-announced) BEFORE the
        first removal, and its outcome after (prune-completed, or prune-stopped
        naming the error, what was removed and what remains). Every caller
        that prunes — graduated thinning, the directory-class cap — goes
        through here; nothing drops a version any other way.
        """
        version_ids = [m["version_id"] for m in manifests]
        if not version_ids:
            return []
        # One plan id ties the announcement to its outcome, and the store root
        # says which target the plan acted on (events outlive a target swap).
        ident = {"plan": uuid.uuid4().hex, "root": str(root)}
        problems = []
        for m in manifests:
            try:
                self._check_drop(root, layer, m)
            except EngineError as exc:
                problems.append(str(exc))
        if problems:
            self._record_retention_event(
                "prune-refused", layer, reason, version_ids, problems=problems, **ident
            )
            raise EngineError(
                "retention refused, nothing removed: " + "; ".join(problems)
            )
        self._record_retention_event("prune-announced", layer, reason, version_ids, **ident)
        removed = []
        try:
            for m in manifests:
                self._drop_version(root, layer, m)
                removed.append(m["version_id"])
        except EngineError as exc:
            self._record_retention_event(
                "prune-stopped", layer, reason, version_ids,
                removed=removed,
                remaining=[v for v in version_ids if v not in removed],
                error=str(exc), **ident,
            )
            raise
        self._record_retention_event("prune-completed", layer, reason, version_ids, **ident)
        return version_ids

    def _complete_manifest_inventory(self, root):
        try:
            return {
                layer: _manifest.list_versions_complete(root, layer)
                for layer in _paths.LAYERS
            }
        except _manifest.ManifestInventoryError as exc:
            raise EngineError(f"retention stopped: {exc}") from exc

    def _check_drop(self, root, layer, manifest):
        """Every check _drop_version performs, touching nothing."""
        version_id = manifest["version_id"]
        if not manifest.get("_path"):
            raise EngineError(
                f"retention stopped: manifest path missing for {version_id}"
            )
        if layer == _paths.LAYER_USER_DATA:
            # ValueError = a layout the removal refuses; OSError = the store
            # could not be inspected (lstat/open/fstat). Both are the engine's
            # error so the plan records prune-refused (preflight) or
            # prune-stopped (a later candidate) instead of escaping without a
            # saved outcome (review finding R1, 2026-09-11).
            try:
                _userdata.check_version_removal(root, version_id)
            except (ValueError, OSError) as exc:
                raise EngineError(f"retention stopped: {exc}") from exc

    def _drop_version(self, root, layer, manifest):
        """Remove one version: its tree FIRST, its manifest LAST.

        A tree removal that fails stops retention loudly with the manifest
        still in place, so the version stays listed and the next pass plans
        it again — never an orphaned tree behind a deleted manifest.
        """
        version_id = manifest["version_id"]
        self._check_drop(root, layer, manifest)
        path = manifest["_path"]
        if layer == _paths.LAYER_USER_DATA:
            try:
                _userdata.remove_version_tree(root, version_id)
            except (OSError, ValueError) as exc:
                raise EngineError(
                    f"retention stopped: could not remove the user-data tree "
                    f"of {version_id}: {exc}"
                ) from exc
        try:
            os.unlink(path)
        except OSError as exc:
            raise EngineError(
                f"retention stopped: could not remove manifest "
                f"{Path(path).name}: {exc}"
            ) from exc

    def _gc(self, root, inventories=None):
        if inventories is None:
            inventories = self._complete_manifest_inventory(root)
        return _cas.ContentStore(root).gc(_cas_referenced_shas(inventories))

    # -- restore --------------------------------------------------------

    @staticmethod
    def _check_restore_paths(paths):
        if not isinstance(paths, list) or any(not isinstance(path, str) for path in paths):
            raise EngineError("Restore paths must be a list of strings.")
        if any(not path.strip() for path in paths):
            raise EngineError("Restore paths must not be empty or blank.")

    @staticmethod
    def _missing_restore_path_reason(path, entries):
        # A path with neither an entry of its own nor a saved descendant is not
        # in this version, whatever exists at that path now. A path WITH saved
        # descendants is a directory request and never reaches here: it is
        # expanded by _expand_restore_request before the lookup.
        return "not in this version"

    @staticmethod
    def _expand_restore_request(path, by_path):
        """The stored paths one requested path stands for, parents first.

        A requested FILE stands for itself. A requested DIRECTORY stands for its
        own entry, when the version holds one, plus every entry beneath it —
        matched on the separator, so a sibling whose name merely begins the same
        way ("documents-other" beside "documents") is never carried along. A
        request with neither an entry nor a descendant expands to itself, so the
        caller reports it absent exactly as before.

        Sorting by path puts a parent before its children, because the separator
        sorts below every character that can follow it in a name.
        """
        bare = path.rstrip("/") or path
        prefix = bare + "/"
        beneath = sorted(saved for saved in by_path if saved.startswith(prefix))
        if not beneath:
            return [bare] if bare in by_path else [path]
        return ([bare] if bare in by_path else []) + beneath

    @classmethod
    def _restore_work_list(cls, paths, by_path):
        """Every requested path expanded, in request order, each stored path once.

        The subtree count rides on the requested directory's own action so a
        reader — a person at a dry run, or a script reading the JSON — sees that
        the request stood for more than itself, and how much more.
        """
        work = []
        seen = set()
        for requested in paths:
            expanded = cls._expand_restore_request(requested, by_path)
            subtree = len([p for p in expanded if p != requested.rstrip("/")])
            for resolved in expanded:
                if resolved in seen:
                    continue
                seen.add(resolved)
                work.append({
                    "path": resolved,
                    "requested_as": requested,
                    "subtree": subtree if resolved == requested.rstrip("/") else None,
                })
        return work

    @_state_locked
    def restore_plan(self, layer, version_id, paths, mode="replace-confirm"):
        """Describe what a restore will change WITHOUT writing (spec §8: never
        a silent overwrite — the plan is shown and confirmed first)."""
        self._check_restore_paths(paths)
        m = self.get_manifest(layer, version_id)
        by_path = {e["path"]: e for e in m["entries"]}
        root = self._store_root_for(layer)
        actions = []
        for item in self._restore_work_list(paths, by_path):
            p = item["path"]
            e = by_path.get(p)
            if e is None:
                actions.append({"path": p, "action": "skip",
                                "reason": self._missing_restore_path_reason(p, by_path)})
                continue
            name_only = self._name_only(layer, version_id, e, root)
            if name_only:
                actions.append({"path": p, "action": "skip", "reason": name_only})
                continue
            live_exists = os.path.lexists(p)
            action = {
                "path": p, "type": e.get("type"),
                "action": "restore",
                "mode": mode,
                "live_exists": live_exists,
                "will_overwrite": live_exists and mode == "replace-confirm",
            }
            if item["requested_as"] != p:
                action["requested_as"] = item["requested_as"]
            if item["subtree"]:
                action["subtree"] = item["subtree"]
            actions.append(action)
        return {"version_id": version_id, "mode": mode, "actions": actions}

    def restore_apply(self, layer, version_id, paths, mode="replace-confirm"):
        """Apply a restore. Every file is re-hashed before it lands (spec §3.2);
        a mismatch aborts that file loudly. `replace-confirm` assumes the caller
        already confirmed the plan; `beside` writes next to the original.
        Config-layer restores land as `.pkmnew` so they are a reviewed change,
        never a silent revert (spec §8).

        Restore recreates recorded ownership/mode (`_apply_meta`), which needs
        CAP_CHOWN. When this process lacks it (the always-on low-capability
        `chronicled.service` handling a socket verb), the work is escalated to
        the higher-capability `chronicle-restore@` unit rather than silently
        dropping ownership (spec §6, §16.2). A caller that already holds the
        capability — a root CLI, or the restore unit itself — runs it directly.
        """
        self._check_restore_paths(paths)
        if not _escalate.has_cap_chown():
            return _escalate.run_restore_via_unit(layer, version_id, paths, mode)
        with self._state_transaction():
            return self._restore_apply_direct(layer, version_id, paths, mode)

    def _restore_apply_direct(self, layer, version_id, paths, mode):
        m = self.get_manifest(layer, version_id)
        by_path = {e["path"]: e for e in m["entries"]}
        root = self._store_root_for(layer)
        store = _cas.ContentStore(root)
        results = []
        for item in self._restore_work_list(paths, by_path):
            p = item["path"]
            e = by_path.get(p)
            if e is None:
                results.append({"path": p, "ok": False,
                                "reason": self._missing_restore_path_reason(p, by_path)})
                continue
            try:
                name_only = self._name_only(layer, version_id, e, root)
                if name_only:
                    result = {"path": p, "ok": True, "skipped": name_only}
                else:
                    dest = self._restore_one(
                        layer, version_id, e, root, store, mode)
                    result = {"path": p, "ok": True, "written_to": str(dest)}
            except Exception as exc:  # loud per-file abort, keep going
                result = {"path": p, "ok": False, "reason": str(exc)}
            if item["requested_as"] != p:
                result["requested_as"] = item["requested_as"]
            results.append(result)
        return {"version_id": version_id, "results": results}

    @staticmethod
    def _name_only(layer, version_id, entry, root):
        """Why nothing is restored for this entry, or None: a socket or its
        kind is a name its program makes again when it runs."""
        kind = None
        if entry.get("type") == _manifest.T_SPECIAL:
            kind = entry.get("kind")
        elif (layer == _paths.LAYER_USER_DATA
              and _manifest.may_store_nothing(entry)
              and not _userdata.read_file(root, version_id, entry).exists()):
            kind = "a socket or a pipe"
        return kind and f"it is {kind}: the program that made it makes it again"

    def _restore_one(self, layer, version_id, entry, root, store, mode):
        src_type = entry.get("type")
        target_path = entry["path"]
        if mode == "beside":
            dest = target_path + f".chronicle-restored-{version_id}"
        elif layer == _paths.LAYER_CONFIG_STATE:
            # Reviewed change, not a silent revert (spec §8).
            dest = target_path + ".pkmnew"
        else:
            dest = target_path

        # The destination's directory is walked to from / by descriptor,
        # never through a link, a missing directory made at the descriptor
        # above it, and every act lands at that descriptor: a directory an
        # account controls cannot turn root's write toward another file.
        dir_fd, name, dest = _held.held_parent(dest, create=True)
        try:
            return Path(Engine._restore_at(layer, version_id, entry, root,
                                           store, dir_fd, name, dest,
                                           src_type))
        finally:
            os.close(dir_fd)

    @staticmethod
    def _restore_at(layer, version_id, entry, root, store, dir_fd, name,
                    dest, src_type):
        if src_type == _manifest.T_DIR:
            try:
                os.mkdir(name, 0o777, dir_fd=dir_fd)
            except FileExistsError:
                pass
            held, info = _held.hold_at(dir_fd, name)
            try:
                if not stat.S_ISDIR(info.st_mode):
                    raise EngineError(
                        f"{dest} is {_held.kind_of(info.st_mode)}, not a "
                        f"directory; its mode and owner were not set")
                opened = _held.opened_directory(held, info, dest)
            finally:
                os.close(held)
            try:
                _apply_meta(opened, entry)
            finally:
                os.close(opened)
            return dest
        if src_type == _manifest.T_SYMLINK:
            try:
                os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                os.unlink(name, dir_fd=dir_fd)
            os.symlink(entry["target"], name, dir_fd=dir_fd)
            return dest
        # Regular file: fetch bytes, re-hash before writing (spec §3.2). The
        # bytes hashed are the bytes written: a user-data file is read once,
        # from one descriptor, and never through its path again.
        sha = entry["sha256"]
        if layer == _paths.LAYER_USER_DATA:
            data = _read_stored_once(_userdata.read_file(root, version_id, entry), entry)
            actual = _cas.sha256_bytes(data)
        else:
            if not store.exists(sha):
                raise EngineError(f"stored blob missing for {entry['path']}")
            data = store.read_bytes(sha)
            actual = _cas.sha256_bytes(data)
        if actual != sha:
            raise EngineError(
                f"integrity check failed for {entry['path']}: version "
                f"{version_id} blob hashes to {actual}, manifest says {sha}"
            )
        # The copy is a new name made at the walked directory's descriptor,
        # hashed in full from its own descriptor and given its recorded mode
        # and owner there before it is renamed over the name, so what lands
        # is the verified version or nothing, and nothing is set by path.
        tmp = f".tmp-{uuid.uuid4().hex}"
        fd = os.open(tmp, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                     | os.O_CLOEXEC, 0o600, dir_fd=dir_fd)
        try:
            try:
                with os.fdopen(os.dup(fd), "r+b") as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
                    f.seek(0)
                    landed = _sha256_stream(f)
                if landed != sha:
                    raise EngineError(
                        f"the restored copy of {entry['path']} hashes to "
                        f"{landed}, manifest says {sha}; nothing was replaced"
                    )
                _apply_meta(fd, entry)
            finally:
                os.close(fd)
            os.rename(tmp, name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
        except BaseException:
            try:
                os.unlink(tmp, dir_fd=dir_fd)
            except OSError:
                pass
            raise
        return dest

    # -- queue / status -------------------------------------------------

    @_state_locked
    def queue_status(self):
        window = f"{self.config.work_start}–{self.config.work_end}"
        refused = None
        try:
            present = self.target_root() is not None
        except EngineError as error:
            present, refused = False, str(error)
        return {"count": self.queue.count(),
                "summary": self.queue.status_summary(
                    window, target_present=present,
                    target_adopted=bool(self.state.get("target")),
                    target_refused=refused),
                "intents": self.queue.list(),
                **({"target_refused": refused} if refused else {})}

    @_state_locked
    def status(self):
        try:
            (target_root, absent), refused = self._attached_target(), None
        except EngineError as error:
            target_root, absent, refused = None, None, str(error)
        # The mark is what a disk is known by, so it is not told: status is
        # answered to every account that may ask how the backups are.
        target = {k: v for k, v in (self.state.get("target") or {}).items()
                  if k != "store_id"} or None
        left = self._left_in_the_folder() if absent else None
        free = None
        if target_root and os.path.isdir(target_root):
            try:
                st = shutil.disk_usage(str(target_root))
                free = st.free
            except OSError:
                free = None
        return {
            "target": target,
            "target_present": target_root is not None,
            "target_free_bytes": free,
            "last_capture": self.state.get("last_capture", {}),
            "newest_unreadable": self._newest_unreadable_by_layer(),
            "queue": self.queue_status(),
            "clock_skew_events": self.state.get("clock_skew_events", []),
            "retention_events": self.state.get("retention_events", []),
            "pins": self.state.get("pins", []),
            **({"target_refused": refused} if refused else {}),
            **({"target_absent": absent} if absent else {}),
            **({"left_in_the_folder": left} if left else {}),
            **({"backup_failures": self.state["backup_failures"]}
               if self.state.get("backup_failures") else {}),
        }

    def _left_in_the_folder(self):
        """The backups in the target's folder itself, with no disk mounted at
        it: where they are and their size, or None. An engine that judged the
        disk by its folder wrote them there, onto the machine's own disk.

        They are counted once for this process and for _COUNT_FOR seconds at
        most, because status is asked often and a copy of every home is slow
        to walk; "counted" says whether that was the whole of them."""
        target = self.state["target"]
        if not _paths.not_a_mounted_disk(target["mountpoint"]):
            return None   # what is in the folder is on the disk mounted there
        root = os.fspath(_paths.target_store_root(
            target["mountpoint"],
            directory_class=(target.get("class") == "directory")))
        if root in self._counted_in_the_folder:
            return self._counted_in_the_folder[root]
        size, files, counted, seen = 0, 0, True, set()
        until = time.monotonic() + _COUNT_FOR
        for name in ("cas", "versions", "userdata"):
            tree = os.path.join(root, name)
            try:
                if not stat.S_ISDIR(os.lstat(tree).st_mode):
                    continue
                for path in _store_paths(tree):
                    info = os.lstat(path)
                    if stat.S_ISDIR(info.st_mode):
                        continue
                    files += 1
                    if (info.st_dev, info.st_ino) not in seen:
                        seen.add((info.st_dev, info.st_ino))
                        size += info.st_blocks * 512
                    if time.monotonic() > until:
                        counted = False
                        break
            except FileNotFoundError:
                continue
            except OSError:
                counted = False
        if not files:
            return None
        self._counted_in_the_folder[root] = {
            "path": root, "bytes": size, "counted": counted}
        return self._counted_in_the_folder[root]

    def _newest_unreadable_by_layer(self):
        """Per layer, the newest version and the number of paths it could not
        read, so a caller that only asks for status learns that the newest
        version is short of its source.

        A COUNT only, exactly as the list verb carries it: status is a
        .read-tier verb and the shipped policy keeps paths out of that tier.
        The manifests are read here rather than through the list verb so that
        this stays inside the lock the caller already holds.
        """
        out = {}
        for layer in _paths.LAYERS:
            try:
                root = self._store_root_for(layer)
            except EngineError:
                continue  # a refused target: status says so beside this
            if not root:
                continue
            versions = _manifest.list_versions(root, layer)
            if not versions:
                continue
            newest = max(versions, key=lambda m: (m.get("sequence", 0),
                                                  m.get("wall_clock", 0)))
            out[layer] = {
                "version_id": newest["version_id"],
                "unreadable": len(_manifest.not_saved(
                    newest.get("unreadable"))),
            }
        return out

    # -- helpers --------------------------------------------------------

    def _capture_store_roots(self):
        """Configured stores to omit from sources, including a refused target.

        This is only an exclusion list. Reads and writes still require
        target_root's at-use check.
        """
        roots = [self.local_root]
        target = self.state.get("target") or {}
        if target.get("mountpoint"):
            roots.append(_paths.target_store_root(
                target["mountpoint"],
                directory_class=(target.get("class") == "directory")))
        return roots

    def _estimate_home_size(self):
        total = 0
        for dirpath, files in _userdata.estimate_directories(
                self.config.user_data_paths, self._capture_store_roots(),
                self.config.is_excluded):
            for fn in files:
                ap = os.path.join(dirpath, fn)
                if self.config.is_excluded(ap):
                    continue
                try:
                    total += os.lstat(ap).st_size
                except OSError:
                    pass
        return total


def _apply_meta(fd, entry):
    """The recorded mode and owner, set on the descriptor of the object the
    restore made or walked to (never by path, so never through a link). A
    process without CAP_CHOWN keeps its own ownership, as before; restore_apply
    escalates to the unit that holds it."""
    os.fchmod(fd, entry.get("mode", 0o644))
    try:
        os.fchown(fd, entry.get("uid", -1), entry.get("gid", -1))
    except PermissionError:
        pass


_READ_CHUNK = 1024 * 1024


def _read_stored_once(path, entry):
    """The bytes of a stored user-data file, read from ONE descriptor.

    The file is held with O_PATH (chronicle.held_open) before anything opens
    it: the held object must be a regular file owned by the uid this process
    runs as (the store's only writer: capture and restore run as the same
    account) with the manifest's size, and only then is that inode opened.
    Every byte returned comes from that descriptor, so a name swapped after
    the hold cannot change what is hashed or what is written.
    """
    def check(info):
        if info.st_uid != os.geteuid():
            return (f"stored file for {entry['path']} is owned by uid "
                    f"{info.st_uid}, not by the store's writer (uid "
                    f"{os.geteuid()}); refused")
        size = entry.get("size")
        if size is not None and info.st_size != size:
            return (f"stored file for {entry['path']} is {info.st_size} "
                    f"bytes, manifest says {size}; refused")
        return None

    # The stored file is held before it is opened: a FIFO or a device put in
    # the store is refused without being opened, and a link is never followed.
    try:
        fd, _info = _held.open_held(str(path), os.O_RDONLY, check)
    except FileNotFoundError:
        raise EngineError(f"stored file missing for {entry['path']}") from None
    except _held.HeldOpenRefused as refused:
        if refused.refusal == "link":
            raise EngineError(
                f"stored file for {entry['path']} is a symbolic link; refused"
            ) from None
        if refused.refusal == "kind":
            raise EngineError(f"stored file for {entry['path']} is not a regular file; refused") from None
        if refused.refusal == "check":
            raise EngineError(str(refused)) from None
        raise EngineError(
            f"stored file for {entry['path']} was not opened: {refused}"
        ) from None
    try:
        chunks = []
        for chunk in iter(lambda: os.read(fd, _READ_CHUNK), b""):
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def _sha256_stream(f):
    h = hashlib.sha256()
    for chunk in iter(lambda: f.read(_READ_CHUNK), b""):
        h.update(chunk)
    return h.hexdigest()


def _mkstemp_in(directory):
    import tempfile
    Path(directory).mkdir(parents=True, exist_ok=True)
    return tempfile.mkstemp(prefix=".tmp-", dir=str(directory))


def _silent_unlink(path):
    try:
        os.unlink(path)
    except OSError:
        pass
