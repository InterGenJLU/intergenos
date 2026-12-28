# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Restore-point layer — CAS of exactly a transaction's footprint (spec §2.3,
§2.4).

A pre-transaction restore point does NOT copy the whole system. pkm knows the
file set a transaction will touch and hands it to the engine through the
pre-transaction hook (pkm/pretxn.py): the outgoing package's currently-installed
files plus pkm.db. This layer captures the CURRENT bytes of exactly those paths
into the CAS, tagged with the transaction reason. It is small, fast, and
sufficient to reverse the transaction — pkm's own filesystem deploy is not
transactional and only its database side rolls back (spec §2.4), so this is what
makes a package transaction reversible at the filesystem level.

Paths in the footprint that do NOT exist at capture (a fresh install's not-yet-
created files) are recorded as absent, so a reversal knows to delete them.
"""

import time

from . import held_open as _held
from . import manifest as _manifest
from . import paths as _paths

#: The package database every restore point carries: pkm's own footprint names
#: it as db_path (pkm/pretxn.py, PKM_DB_RELPATH under the system's root).
PKM_DB_PATH = "/var/lib/igos/pkm.db"


class CallerGone(Exception):
    """Whoever asked for a restore point does not wait for it any more."""


class Waiting:
    """Whoever waits for the restore point of a pending transaction.

    The package manager that stopped waiting goes on and replaces the files,
    and a version finished then would be named "before" while it holds what
    came after. So `listening()` is asked between files, once more behind the
    last one, and again right before the version gets its name: every file of
    a named version was read while the package manager still waited.

    `tell(done, total)` is for one that asked how far it is. It is told once a
    second while files are saved, and also while the count stands still: in
    the middle of a large file, and while the copy goes to a backup disk.
    """

    #: Seconds between two lines. The last one, which says "all of them", may
    #: come right behind another: never more than two in a second.
    EVERY = 1.0

    def __init__(self, listening, tell=None, clock=time.monotonic):
        self._listening, self._tell, self._clock = listening, tell, clock
        self._done = self._total = 0
        self._due, self._told = clock() + self.EVERY, False

    def at(self, done, total):
        """`done` of `total` files are saved. Raises CallerGone."""
        self._done, self._total = done, total
        self.still_there()
        self.sign_of_life(last=done == total)

    def in_a_file(self):
        """A piece of a file was read or written. Raises CallerGone."""
        self.still_there()
        self.sign_of_life()

    def sign_of_life(self, last=False):
        now = self._clock()
        if self._tell is None or (now < self._due
                                  and not (last and self._told)):
            return
        self._due, self._told = now + self.EVERY, True
        self._tell(self._done, self._total)

    def still_there(self):
        if not self._listening():
            raise CallerGone(
                f"No restore point was saved: the program that asked for it "
                f"stopped waiting after {self._done:,} of {self._total:,} "
                f"files. Nothing was recorded.")


def on_demand_footprint(paths, reason, db_path=None):
    """The footprint of a restore point taken with no transaction pending.

    Restore points are taken before every pkm transaction and on demand (spec
    §10). A transaction hands its footprint over; an on-demand capture —
    `chronicle capture restore-point [PATH...]`, and the installer's restore
    point of the system as installed — has none, and until 2026-10-17 the
    engine refused it ("requires a footprint dict as scope"), so neither ever
    produced a restore point. Its footprint is the paths named, if any, plus
    the package database: the same shape pkm hands over for a fresh install,
    whose reversal is the database diff.

    Raises ValueError for anything but a list of absolute paths, so a
    malformed request is refused instead of capturing something else.
    """
    named = [] if paths is None else paths
    if not isinstance(named, (list, tuple)) or not all(
            isinstance(p, str) and p.startswith("/") for p in named):
        raise ValueError(
            "an on-demand restore point takes a list of absolute paths")
    return {
        "verb": "on-demand",
        "reason": reason or "on-demand restore point",
        "packages": [],
        "paths": sorted(set(named)),
        "db_path": db_path or PKM_DB_PATH,
    }


def capture_from_footprint(footprint, store_root, store, sequence, wall_clock,
                           confirm=None, waiting=None):
    """Capture a restore point from a pkm pre-transaction footprint.

    Args:
        footprint: the dict pkm's pretxn hook produces — keys verb, reason,
            packages, paths (absolute outgoing paths), db_path.
        store_root: the store root to commit under (local-first, spec §10).
        store: a ContentStore at store_root.
        sequence, wall_clock: version identity.
        confirm: stands right before the version gets its name
            (manifest.commit_manifest).
        waiting: a Waiting, asked between files, or None for a restore point
            no transaction waits for.

    Returns:
        the committed version_id.
    """
    paths = list(footprint.get("paths", []))
    db_path = footprint.get("db_path")
    if db_path and db_path not in paths:
        paths.append(db_path)

    entries = []
    absent = []
    unreadable = []
    for done, p in enumerate(paths):
        if waiting is not None:
            waiting.at(done, len(paths))
        # A path reached through a link, or a FIFO or a device, is recorded as
        # not captured; nothing opens it (capture_entry holds it first).
        try:
            e = _manifest.capture_entry(p, p, store)
        except _held.HeldOpenRefused as refused:
            unreadable.append(_manifest.refusal_record(p, refused))
            continue
        if e is None:
            absent.append(p)
        else:
            entries.append(e)
    if waiting is not None:
        waiting.at(len(paths), len(paths))

    reason = footprint.get("reason") or "pre-transaction restore point"
    m = _manifest.build_manifest(
        _paths.LAYER_RESTORE_POINT, sequence, wall_clock, reason, entries,
        unreadable
    )
    # Transaction metadata rides alongside the entries. It does not enter the
    # root hash (which covers file integrity); it records what the point is for
    # and which paths were absent (added by the transaction, so a reversal
    # deletes them rather than restoring bytes).
    m["restore_point"] = {
        "verb": footprint.get("verb"),
        "packages": footprint.get("packages", []),
        "db_path": db_path,
        "absent_paths": absent,
    }
    _manifest.commit_manifest(store_root, m, confirm)
    return m["version_id"]
