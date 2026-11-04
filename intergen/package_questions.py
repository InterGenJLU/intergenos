# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Two questions about one package answered from pkm's own record.

"Is htop up to date?" is the installed record against the package index: the
release pkm installed, compared by pkm's own comparison (the one ``pkm list
upgradable`` makes) with the release the index this machine last synced
lists. pkm's record of the installed package alone cannot answer it, and the
index is never refreshed to answer a question: an index pkm will not read
(none synced, too old, expired, unverified) leaves the answer unknown and is
said to.

"Roll back htop" and "downgrade htop" have no pkm command of their own. What
the machine holds is pkm's history (the upgrade that brought the installed
release, from which version) and its rollback cache (a copy of the archive
each upgrade replaced, kept so it can be put back), so the answer says what
those hold: no upgrade, an upgrade whose replaced release has a copy (named,
with pkm's own command that puts it back), or an upgrade with none.

Everything is read without root through pkm's own read paths, the way the
router's ``_package_in_index`` reads the index: the database opened read-only,
the index through pkm's repository manager (which checks its signature with
gpgv and its age as ``pkm search`` does, and keeps its record of the
generation it accepted, which pkm's state directory lets only root write), the
rollback cache by its listing. A part of the record that cannot be read is
said as unread, never as an absence: a cache the process cannot list is not
an empty cache, and an index pkm refused is not an index never synced.
Nothing is installed, downloaded or refreshed. ``PackageRecord`` is the one
boundary; a test stands a record of its own in its place.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from intergen.intents import (PACKAGE_CURRENCY_QUESTION,
                              PACKAGE_ROLLBACK_REQUEST)

_CURRENCY = re.compile(PACKAGE_CURRENCY_QUESTION, re.IGNORECASE)
_ROLLBACK = re.compile(PACKAGE_ROLLBACK_REQUEST, re.IGNORECASE)


def asked(text: str) -> "tuple[str, str] | None":
    """("currency", name) or ("rollback", name) for a question this module
    answers, the name "" for a roll-back of the last upgrade pkm recorded;
    None for any other request."""
    t = (text or "").strip()
    found = _CURRENCY.match(t)
    if found:
        return "currency", found.group(1).lower()
    found = _ROLLBACK.match(t)
    if found:
        return "rollback", (found.group(1) or found.group(2) or "").lower()
    return None


class RecordUnreadable(Exception):
    """A part of pkm's record could not be read; the message says which and
    why, in pkm's own words where pkm gave them."""


def _first_sentence(text: str) -> str:
    sentence = re.split(r"(?<=[.;])\s", str(text).strip(), maxsplit=1)[0]
    return sentence.rstrip(".;")


class PackageRecord:
    """pkm's record of the machine, read-only."""

    def _database(self):
        from pkm.database import PackageDatabase
        try:
            return PackageDatabase(read_only=True, create_if_missing=False)
        except Exception as exc:  # noqa: BLE001 — an unread record is said
            raise RecordUnreadable(
                f"pkm's database could not be read ({_first_sentence(exc)})"
            ) from exc

    def installed(self, name: str) -> "dict[str, Any] | None":
        """The installed package's row (version, release, install_date), or
        None when no installed package has the name."""
        db = self._database()
        try:
            return db.get_installed(name)
        finally:
            db.close()

    def history(self, name: str) -> "list[dict[str, Any]]":
        """pkm's history rows for ``name`` (every package's for ""), newest
        first."""
        db = self._database()
        try:
            return db.get_history(package_name=name or None, limit=200)
        finally:
            db.close()

    def index_entry(self, name: str) -> "dict[str, Any] | None":
        """The package index's entry for ``name``, or None when the index has
        none. RecordUnreadable when pkm will not read the index at all."""
        try:
            from pkm.repo import RepoManager
            repo = RepoManager()
            entry = repo.get_package(name)
            indexes = repo.indexes
        except Exception as exc:  # noqa: BLE001 — pkm's refusal is the reason
            raise RecordUnreadable(_first_sentence(exc)) from exc
        if entry is None and not indexes:
            raise RecordUnreadable(_why_no_index(repo))
        return entry

    def rollback_copies(self, name: str) -> "list[tuple[str, int, Path]]":
        """(version, release, path) for each copy of ``name``'s archive in
        pkm's rollback cache. A cache that is not there holds none; a cache
        the process cannot list is RecordUnreadable (a glob of it answers an
        empty list, which is why it is listed by name)."""
        try:
            from pkm.repo import RepoManager
            directory = Path(RepoManager().rollback_dir())
        except Exception as exc:  # noqa: BLE001 — an unread cache is said
            raise RecordUnreadable(
                f"pkm's rollback cache could not be read "
                f"({_first_sentence(exc)})") from exc
        try:
            names = sorted(os.listdir(directory))
        except FileNotFoundError:
            return []
        except OSError as exc:
            raise RecordUnreadable(
                f"pkm's rollback cache {directory} could not be read "
                f"({exc.strerror or _first_sentence(exc)})") from exc
        suffix = ".igos.tar.gz"
        copies = []
        for entry in names:
            if not (entry.startswith(f"{name}-") and entry.endswith(suffix)):
                continue
            # <name>-<version>-<release>.igos.tar.gz, the name pkm gives each
            # copy; a longer name that begins with this one has a version
            # that does not start with a digit, and is another package's.
            stem = entry[len(name) + 1:-len(suffix)]
            version, _, release = stem.rpartition("-")
            if version[:1].isdigit() and release.isdigit():
                copies.append((version, int(release), directory / entry))
        return copies


def _why_no_index(repo: Any) -> str:
    """Why pkm loaded no package index: none synced, or a synced index pkm
    refused (its signature, its age, its expiry, its format), which pkm
    names in its own words as ``pkm search`` runs."""
    try:
        cache = Path(repo.db_cache())
        held = [n for n in repo.repos if (cache / f"{n}.db").exists()]
    except Exception:  # noqa: BLE001 — which of the two is not known
        return "pkm loaded no package index on this machine"
    if not held:
        return "no package index has been synced on this machine"
    return ("pkm refused the package index synced on this machine, and "
            "pkm search names why")


def _release(row: "dict[str, Any]") -> str:
    return f"{row.get('version')}-{int(row.get('release') or 1)}"


def _compare(a: Any, b: Any) -> int:
    """pkm's own order of two releases (a dict or a (version, release) pair):
    -1, 0 or 1."""
    from pkm.version import compare
    return compare(a, b)


def _listed(name: str, record: PackageRecord) -> "dict[str, Any] | None":
    """The index's entry for a name no installed package has, or None (the
    index has none, or could not be read)."""
    try:
        return record.index_entry(name)
    except RecordUnreadable:
        return None


def currency_answer(name: str, record: PackageRecord) -> "str | None":
    """Whether ``name``'s installed release is the one the index lists; None
    for a name pkm knows neither installed nor in its index ("is the weather
    up to date?"), which is left to the stages after this one."""
    try:
        installed = record.installed(name)
    except RecordUnreadable as exc:
        return f"Whether {name} is up to date is not known: {exc}."
    if installed is None:
        entry = _listed(name, record)
        if entry is None:
            return None
        return (f"No installed package is named {name!r}; the package index "
                f"lists {name} {_release(entry)}, which is not installed "
                f"here.")
    here = _release(installed)
    try:
        entry = record.index_entry(name)
    except RecordUnreadable as exc:
        return (f"{name} {here} is installed. Whether a newer release exists "
                f"is not known: the package index could not be read ({exc}). "
                f"It was not refreshed for this question; pkm sync refreshes "
                f"it.")
    if entry is None:
        return (f"{name} {here} is installed, and the package index has no "
                f"entry for {name}, so there is nothing to compare it with.")
    listed = _release(entry)
    order = _compare(installed, entry)
    if order < 0:
        return (f"{name} {here} is installed, and the package index lists "
                f"{listed}, a newer release: an upgrade is available.")
    if order > 0:
        return (f"{name} {here} is installed, newer than the {listed} the "
                f"package index lists, so the index holds nothing newer.")
    return (f"{name} {here} is installed, and it is the release the package "
            f"index lists, so it is up to date as of the index this machine "
            f"last synced.")


def _last_upgrade(rows: "list[dict[str, Any]]") -> "dict[str, Any] | None":
    for row in rows:  # newest first
        if row.get("operation") == "upgrade" and row.get("success"):
            return row
    return None


def _upgrade_words(row: "dict[str, Any]") -> str:
    return (f"from {row.get('old_version')} to {row.get('new_version')} on "
            f"{str(row.get('timestamp') or '')[:10]}")


def rollback_answer(name: str, record: PackageRecord) -> "str | None":
    """What pkm's history and rollback cache hold for putting ``name`` back
    to a release before the installed one; "" asks it of the package of the
    last upgrade pkm recorded. None for a name pkm knows neither installed
    nor in its index ("roll back my changes"), left to the stages after this
    one."""
    lead = ""
    try:
        if not name:
            row = _last_upgrade(record.history(""))
            if row is None:
                return ("pkm's history records no upgrade on this machine, so "
                        "there is no upgrade to roll back.")
            name = str(row.get("package_name"))
            lead = (f"The last upgrade pkm recorded is {name}, "
                    f"{_upgrade_words(row)}.")
        installed = record.installed(name)
        if installed is None:
            if _listed(name, record) is None:
                return None
            return (f"No installed package is named {name!r}, so there is "
                    f"nothing to roll back.")
        here = _release(installed)
        row = _last_upgrade(record.history(name))
    except RecordUnreadable as exc:
        return (f"What {name or 'the last upgrade'} could be rolled back to is "
                f"not known: {exc}.")
    if row is None:
        since = str(installed.get("install_date") or "")[:10]
        return (f"{name} {here} has been on this machine since it was "
                f"installed{' on ' + since if since else ''}, and pkm's "
                f"history records no upgrade of it, so there is no earlier "
                f"release to roll back to.")
    lead = lead or f"{name} was upgraded {_upgrade_words(row)}."
    lead += f" {name} {here} is installed."
    try:
        earlier = [c for c in record.rollback_copies(name)
                   if _compare(installed, (c[0], c[1])) > 0]
    except RecordUnreadable as exc:
        return (f"{lead} Whether a copy of an earlier release is on this "
                f"machine is not known: {exc}.")
    if not earlier:
        return (f"{lead} pkm's rollback cache holds no copy of an earlier "
                f"release of {name}, so this machine has no archive to put "
                f"it back from.")
    from functools import cmp_to_key
    version, release, path = sorted(earlier, key=cmp_to_key(
        lambda a, b: _compare((a[0], a[1]), (b[0], b[1]))))[-1]
    kept = (f"{lead} pkm kept a copy of {version}-{release} in its rollback "
            f"cache ({path}).")
    command = f"pkm upgrade --archive {path} --allow-downgrade"
    # pkm's default trust (strict) installs a named archive only when the
    # signed index carries that exact archive (cli._explicit_archive_trust),
    # and an index that has moved on lists the release that replaced the copy.
    try:
        entry = record.index_entry(name)
        listed = (f"the package index lists {name} {_release(entry)}"
                  if entry is not None else
                  f"the package index has no entry for {name}")
    except RecordUnreadable as exc:
        entry, listed = None, f"the package index could not be read ({exc})"
    if entry is not None and _compare(entry, (version, release)) == 0:
        return (f"{kept} pkm puts it back with this command, which runs as "
                f"root and first checks the copy against the package index's "
                f"entry for {version}-{release}: {command} {name}")
    return (f"{kept} pkm's default check installs such an archive only when "
            f"the package index carries that exact build, and {listed}, so "
            f"pkm refuses this copy unless --archive-trust loose skips that "
            f"check. The command, which runs as root: {command} "
            f"--archive-trust loose {name}")
