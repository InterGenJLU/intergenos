# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""pkm transaction record — what a stopped install or removal was doing,
written down before its first file moves.

pkm places a package's files, or unlinks them, BEFORE the database
transaction that records the change. A stop in between (a kill, a Ctrl-C, a
crash) left files on disk that no record owned, or a package recorded as
installed with part of its files gone, and nothing anywhere said that a
transaction had been under way: `pkm list` and `pkm verify` answered for a
state nobody had asked for.

THE RECORD is one file beside the package database. It is written, flushed
to the disk and renamed into place before the first file is placed or
removed, and it is removed straight after the database commit. While it
stands, a transaction did not reach its commit, and the record says which
one: the operation, the package, its version, the files it was placing or
removing, and which of them were on the disk before it began.

THE DATABASE HAS THE LAST WORD. A stop can also fall between the commit and
the removal of the record. `standing` therefore reads the record against the
package's row: an install whose package has a row, or a removal whose
package has none, DID commit, and its record is a leftover that the next
command which changes the system clears.

K.I.S.S. One file, plain JSON, one transaction at a time (pkm's lock makes
it so), nothing to replay. The repair is the person's own command, run
again; this module makes sure the state is known and said.

PROVEN AGAINST A STOPPED PROCESS, NOT AGAINST A POWER CUT. The flush and the
directory sync are what a power cut would need, and nothing here has been
run against one.
"""

import json
import os
import shlex
from datetime import datetime, timezone

from . import rootpaths
from .database import is_unfinished_install

FORMAT = 1
INSTALL = "install"
REMOVE = "remove"

# The command line a person typed, set once by pkm's command line so the
# record can name what was asked without every caller passing it down.
_typed = {"command": None, "verb": None}


class TransactionStands(Exception):
    """Another package's transaction did not reach its commit: its record
    stands, and nothing else is placed or removed until it is dealt with."""

    def __init__(self, record, root):
        super().__init__("\n".join(statement(record, root)))
        self.record = record


def set_command(argv, verb):
    """Remember the command line as typed (``argv`` without the program
    name) and its subcommand, for the records this process writes."""
    _typed["command"] = shlex.join(["pkm", *argv])
    _typed["verb"] = verb


def path(root=None):
    """The record's file under `root`."""
    return rootpaths.transaction_record_path(root)


def _sync_directory(directory):
    fd = os.open(str(directory), os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def begin(root, operation, package, version, files, release=None,
          pre_existing=(), replacing=None):
    """Write the record of a transaction that is about to place or remove
    its first file, and return it. It is on the disk, under its own name,
    when this returns.

    Raises TransactionStands when another package's record stands. The same
    package's own record is replaced: running its command again is how a
    stopped transaction is finished.
    """
    before = read(root)
    if before is not None and before.get("package") != package:
        raise TransactionStands(before, root)
    record = {
        "format": FORMAT,
        "operation": operation,
        "package": package,
        "version": None if version is None else str(version),
        "release": release,
        "began": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "command": _typed["command"],
        "verb": _typed["verb"],
        "replacing": replacing,
        "files": [str(entry) for entry in files],
        "pre_existing": [str(entry) for entry in pre_existing],
    }
    target = path(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".new")
    with open(partial, "w", encoding="utf-8") as handle:
        json.dump(record, handle)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(partial, target)
    _sync_directory(target.parent)
    return record


def clear(root):
    """Remove the record: its transaction is committed, or its repair is
    done. True when a record was there."""
    target = path(root)
    try:
        target.unlink()
    except FileNotFoundError:
        return False
    _sync_directory(target.parent)
    return True


def read(root):
    """The record under `root` as written, or None when there is none. A
    record that cannot be read is returned with ``unreadable`` set to the
    reason: it still stands, and it is said rather than passed over."""
    target = path(root)
    try:
        with open(target, encoding="utf-8") as handle:
            record = json.load(handle)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        return {"unreadable": f"{type(error).__name__}: {error}",
                "operation": None, "package": None}
    if (not isinstance(record, dict)
            or record.get("operation") not in (INSTALL, REMOVE)
            or not record.get("package")
            or not isinstance(record.get("files"), list)):
        return {"unreadable": "it does not name an operation, a package and "
                              "its files",
                "operation": None, "package": None}
    return record


def standing(db, root):
    """The record of a transaction that did NOT reach its commit, or None.

    The package's row decides: an install's package has a row without the
    unfinished mark only once its install committed, and a removal's package
    has none only once its removal committed. The row an install writes
    before its first file, and the row a replacement (pkm upgrade, pkm
    reinstall) takes the old payload off disk under, carry the unfinished
    mark (pkm/database.py) until that step's last work has ended, so neither
    is an install's commit. A record whose transaction committed is a
    leftover and is not returned.
    """
    record = read(root)
    if record is None or record.get("unreadable"):
        return record
    row = db.get_installed(record["package"])
    if record["operation"] == INSTALL:
        committed = bool(row) and not is_unfinished_install(
            row.get("degraded"))
    else:
        committed = not row
    return None if committed else record


def file_entries(record):
    """The record's files, without its directories (a trailing slash)."""
    return [entry for entry in record.get("files", [])
            if not entry.endswith("/")]


def counts(record, root):
    """(files on the disk now, files the record names)."""
    base = rootpaths.under(root, "")
    entries = file_entries(record)
    present = sum(1 for entry in entries
                  if os.path.lexists(os.path.join(base, entry.lstrip("/"))))
    return present, len(entries)


def subject(record):
    """NAME VERSION-RELEASE as the record states them."""
    text = record["package"]
    if record.get("version"):
        text += f" {record['version']}"
        if record.get("release") is not None:
            text += f"-{record['release']}"
    return text


def _pkm(root):
    resolved = str(rootpaths.under(root, "")).rstrip("/") or "/"
    return "sudo pkm" if resolved == "/" else f"sudo pkm --root {resolved}"


def finish_command(record, root):
    """The one command that finishes the stopped transaction."""
    name = record["package"]
    if record["operation"] == REMOVE:
        return f"{_pkm(root)} remove {name}"
    if record.get("verb") == INSTALL and record.get("command"):
        return f"sudo {record['command']}"
    return f"{_pkm(root)} install {name}"


def other_command(record, root):
    """The other way out: a stopped install taken back out, a stopped
    removal put back."""
    name = record["package"]
    if record["operation"] == REMOVE:
        return f"{_pkm(root)} reinstall {name}"
    return f"{_pkm(root)} remove {name}"


def statement(record, root):
    """What pkm says while the record stands, as lines: what was asked, what
    state it left, and the commands that end it."""
    where = path(root)
    if record.get("unreadable"):
        return [
            f"pkm: a record of a stopped install or removal stands at "
            f"{where}, and it cannot be read ({record['unreadable']}).",
            f"     Check what is installed with: {_pkm(root)[5:]} verify",
            f"     Then remove the record with:  sudo rm {where}",
            "     Until then pkm installs, removes and upgrades nothing.",
        ]
    name = record["package"]
    present, total = counts(record, root)
    # The command is named where it is not the operation's own (an upgrade
    # that was removing the installed build): the finishing command below
    # already spells out an install or a removal that was typed as one.
    asked = ""
    if record.get("command") and record.get("verb") != record["operation"]:
        asked = f" (the command was: {record['command']})"
    if record["operation"] == REMOVE:
        return [
            f"pkm: the removal of {subject(record)} was stopped before it "
            f"finished{asked}.",
            f"     {total - present:,} of its {total:,} files are gone, and "
            f"{name} is still recorded as installed.",
            f"     Finish the removal with:  {finish_command(record, root)}",
            f"     Or put {name} back with:  {other_command(record, root)}",
            "     Until then pkm installs, removes and upgrades nothing else.",
        ]
    state = (f"     {present:,} of its {total:,} files are in place, and "
             f"{name} is not installed.")
    replacing = record.get("replacing")
    if replacing:
        state = (f"     {replacing} was removed to make room for it; "
                 f"{present:,} of the new build's {total:,} files are in "
                 f"place, and {name} is not installed.")
    return [
        f"pkm: the install of {subject(record)} was stopped before it "
        f"finished{asked}.",
        state,
        f"     Finish the install with:   {finish_command(record, root)}",
        f"     Or take it back out with:  {other_command(record, root)}",
        "     Until then pkm installs, removes and upgrades nothing else.",
    ]
