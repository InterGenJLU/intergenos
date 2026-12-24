# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Package questions answered from pkm's own record.

"Is Steam installed?", "check if htop is installed" and "do I have vlc
installed?" read the installed record and package index in code, including
the states where the package is not installed or the record is unreadable;
so does "checking if htop is installed", the form the package table reads as
"check".

"Is Steam app available?", "do you have htop?" and "is gimp in the repo?" are
the two reads ``pkm info`` makes, in its order: the installed record, then the
package index this machine last synced. The package is installed here (at its
release), offered by the index and not installed (at the release the index
lists), or neither. A question that names software or the index ("the steam
app", "packaged", "in the repo") is told the absence; one that does not ("is
wifi available?", "do you have a minute?") is answered only for a name pkm
knows, and any other is left to the stages after this one.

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
rollback cache by its listing and each candidate archive's metadata. A part
of the record that cannot be read is said as unread, never as an absence:
a cache the process cannot list is not
an empty cache, and an index pkm refused is not an index never synced.
Nothing is installed, downloaded or refreshed. ``PackageRecord`` is the one
boundary; a test stands a record of its own in its place.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from intergen.intents import (_NOT_A_PACKAGE, _ON_THIS_MACHINE, _REQUEST_END,
                              _SOFTWARE_NOUN,
                              PACKAGE_AVAILABLE_QUESTION,
                              PACKAGE_CURRENCY_QUESTION,
                              PACKAGE_HAVE_QUESTION,
                              PACKAGE_LEADING_FORMS,
                              PACKAGE_REQUEST_FRAME,
                              PACKAGE_ROLLBACK_REQUEST,
                              PACKAGE_THERE_QUESTION)

_CURRENCY = re.compile(PACKAGE_CURRENCY_QUESTION, re.IGNORECASE)
_ROLLBACK = re.compile(PACKAGE_ROLLBACK_REQUEST, re.IGNORECASE)
_AVAILABLE = re.compile(PACKAGE_AVAILABLE_QUESTION, re.IGNORECASE)
_HAVE = re.compile(PACKAGE_HAVE_QUESTION, re.IGNORECASE)
_THERE = re.compile(PACKAGE_THERE_QUESTION, re.IGNORECASE)
# The verbs that open a request to check a package's installed state ("check
# if htop is installed", "see whether vlc is installed"), each read with the
# -ing forms the package table claims as that verb
# (intents.PACKAGE_LEADING_FORMS). The keyword stage claims "checking if htop
# is installed" by that form, so the record answers it as it answers "check if
# htop is installed". The forms are the table's, never a list of this
# module's: a form the table read and this reader did not went on to the
# model, which had read nothing and told an installed state the record never
# held.
INSTALLED_CHECK_VERBS = ("check", "see")
INSTALLED_CHECK_FORMS = tuple(sorted(
    form for form, verb in PACKAGE_LEADING_FORMS.items()
    if verb in INSTALLED_CHECK_VERBS))
_INSTALLED_CHECK_LEAD = (r"(?:" + "|".join(
    map(re.escape, INSTALLED_CHECK_VERBS + INSTALLED_CHECK_FORMS)) + r")")
# What a person closes such a question with, asking it once more: "checking
# whether htop is installed, is it?", "is htop installed, or not?". A statement
# is this question only with one of them ("htop is installed, isn't it?").
_ASKED_AGAIN = (r"\s*,?\s+(?:is\s+it|isn['’]?t\s+it|is\s+that\s+(?:right|so)|"
                r"(?:am\s+i\s+)?right|correct|or\s+not|yet)")
_INSTALLED = tuple(re.compile(expression + r"(?:\s+" + _ON_THIS_MACHINE + r")?"
                              + r"(?:" + _ASKED_AGAIN + r")" + again
                              + _REQUEST_END, re.IGNORECASE)
                   for expression, again in (
    (r"^is\s+(?:the\s+)?([\w.+-]+)\s+(?:" + _SOFTWARE_NOUN + r"\s+)?installed", "?"),
    (r"^(?:i(?:['’]?m|\s+am)\s+(?:just\s+)?|just\s+)?" + _INSTALLED_CHECK_LEAD
     + r"\s+(?:if|whether)\s+(?:the\s+)?([\w.+-]+)\s+"
     r"(?:" + _SOFTWARE_NOUN + r"\s+)?is\s+installed", "?"),
    (r"^do\s+(?:i|we|you)\s+have\s+(?:the\s+)?([\w.+-]+)\s+"
     r"(?:" + _SOFTWARE_NOUN + r"\s+)?installed", "?"),
    (r"^(?:the\s+)?" + _NOT_A_PACKAGE + r"([\w.+-]+)\s+(?:" + _SOFTWARE_NOUN
     + r"\s+)?is\s+installed", ""),
))


def asked(text: str) -> "tuple[str, str] | None":
    """("currency", name) or ("rollback", name) for a question this module
    answers, the name "" for a roll-back of the last upgrade pkm recorded;
    ("availability", name) for an availability question that names software
    or the index, and ("availability_if_known", name) for one that does not;
    ("installed", name) for a question about an installed package;
    None for any other request."""
    t = (text or "").strip()
    found = _CURRENCY.match(t)
    if found:
        return "currency", found.group(1).lower()
    found = _ROLLBACK.match(t)
    if found:
        return "rollback", (found.group(1) or found.group(2) or "").lower()
    for expression in _INSTALLED:
        found = expression.match(t)
        if found:
            return "installed", found.group(1).lower()
    for expression in (_AVAILABLE, _HAVE, _THERE):
        found = expression.match(t)
        if found:
            parts = found.groupdict()
            # "the steam app", "packaged", "in the repo" and "to install" name
            # a package; "a pdf app" describes one, which is the search's.
            named = not parts.get("a") and any(
                parts.get(word) for word in ("kind", "index", "install"))
            return ("availability" if named else "availability_if_known",
                    parts["name"].lower())
    return None


# A read of one package asked for by its name: what it is ("tell me about the vlc
# package"), and whether its files are whole ("verify the integrity of the
# installed vlc package"). The words say that a package is meant: "tell me about
# vlc" and "verify the download" are not read here.
_NAMED = r"(?:the\s+|my\s+)?(?:installed\s+)?" + _NOT_A_PACKAGE + r"([a-z0-9][\w.+-]*)"
# "tell me about the best package" has the same shape. A name pkm knows is one
# whatever the word; of a name it does not know, these say which package is
# meant and are no name.
_WHICH_PACKAGE = frozenset(
    "the a an my your our their any some every each no one another other same right wrong best worst latest newest oldest "
    "new old first last next previous current main default required missing broken whole entire complete full "
    "biggest largest smallest big small good better free paid popular important installed available update "
    "care relief aid stimulus benefits holiday travel tour gift salary".split())
_READ_BY_NAME = tuple((act, re.compile(
    r"^(?:" + PACKAGE_REQUEST_FRAME + r")?" + expression + r"(?:\s+" + _ON_THIS_MACHINE + r")?" + _REQUEST_END,
    re.IGNORECASE)) for act, expression in (
    ("info", r"(?:(?:tell|show)\s+me\s+(?:(?:more|something|all|everything)\s+)?about|describe|"
             r"(?:(?:give|get|show)\s+me\s+)?(?:some\s+|the\s+|more\s+)?(?:info|information|details)\s+"
             r"(?:on|about|for|of)|what(?:['’]?s|\s+is))\s+" + _NAMED + r"\s+package"),
    ("info", r"what\s+does\s+" + _NAMED + r"\s+package\s+(?:do|contain|provide|include)"),
    ("verify", r"(?:verify|validate|check)\s+(?:the\s+)?(?:integrity|checksums?|files)\s+of\s+" + _NAMED
               + r"(?:\s+package)?"),
    ("verify", r"(?:verify|validate)\s+(?:the\s+|my\s+)?(?:installed\s+" + _NOT_A_PACKAGE
               + r"([a-z0-9][\w.+-]*)(?:\s+package)?|" + _NOT_A_PACKAGE + r"([a-z0-9][\w.+-]*)\s+package)"),
    ("verify", r"is\s+" + _NAMED + r"\s+package\s+(?:still\s+)?(?:intact|whole|damaged|corrupt(?:ed)?|broken)"),
))


def read_by_name(text: str, known) -> "tuple[str, str] | None":
    """("info", name) or ("verify", name) for a request that asks for that read
    of a package by its name; None for any other. ``known`` says whether pkm
    knows a name; one it does not know is read where the words call it a
    package or installed, so that the read says it is not there."""
    for act, expression in _READ_BY_NAME:
        found = expression.match((text or "").strip())
        if found:
            name = next(name for name in found.groups() if name).lower()
            called_one = re.search(r"\b(?:package|installed)\b", text, re.IGNORECASE)
            return (act, name) if known(name) or (called_one and name not in _WHICH_PACKAGE) else None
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
        try:
            from pkm.database import PackageDB
            return PackageDB(read_only=True, create_if_missing=False)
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
        first, and all of them: what an answer says of the last installation,
        or that there was none, holds for no part of the history."""
        db = self._database()
        try:
            return db.get_history(package_name=name or None, limit=-1)  # SQLite: no limit
        finally:
            db.close()

    def index_entry(self, name: str) -> "dict[str, Any] | None":
        """The package index's entry for ``name``, or None when the index has
        none. RecordUnreadable when pkm will not read the index at all."""
        try:
            from pkm.repo import RepoManager
            repo = RepoManager(make_cache_dirs=False)
            entry = repo.get_package(name)
            indexes = repo.indexes
        except Exception as exc:  # noqa: BLE001 — pkm's refusal is the reason
            raise RecordUnreadable(_first_sentence(exc)) from exc
        if entry is None and not indexes:
            raise RecordUnreadable(_why_no_index(repo))
        return entry

    def all_installed(self) -> "list[dict[str, Any]]":
        """The row of every installed package (name, version, release, tier,
        description), by name; ``application`` says whether it brings one that
        the desktop's menu starts."""
        db = self._database()
        try:
            started = {row[0] for row in db.conn.execute(
                "SELECT DISTINCT installed.name FROM files JOIN installed ON installed.id = files.package_id "
                "WHERE files.path GLOB 'usr/share/applications/*.desktop'")}
            return [{**row, "application": row["name"] in started} for row in db.list_installed()]
        finally:
            db.close()

    def compared_files(self, name: str) -> "tuple[int, int, int]":
        """Of the files of an installed package that are there: how many
        ``pkm verify`` compares with what it recorded, how many are its
        configuration, which it does not, and how many others it does not (a
        link, a file made anew on this machine), by the conditions of
        pkm.database.PackageDB.verify_package on the same rows."""
        db = self._database()
        try:
            from pkm.database import GENERATED_VERIFY_EXEMPT
            made = "is_generated" if "is_generated" in db._files_cols else "0"
            compared = settings = others = 0
            for path, is_config, is_made, recorded in db.conn.execute(
                    f"SELECT path, is_config, {made}, files.checksum FROM files JOIN installed "
                    "ON installed.id = files.package_id WHERE installed.name = ? AND is_dir = 0", (name,)):
                if not os.path.lexists(db.root / path):
                    continue
                if is_config:
                    settings += 1
                elif is_made or path in GENERATED_VERIFY_EXEMPT or not recorded:
                    others += 1
                else:
                    compared += 1
            return compared, settings, others
        finally:
            db.close()

    def all_offered(self) -> "list[dict[str, Any]]":
        """The entry of every package of the index this machine last synced,
        by name. RecordUnreadable when pkm will not read the index at all."""
        try:
            from pkm.repo import RepoManager
            repo = RepoManager(make_cache_dirs=False)
            offered = repo.list_available()
        except Exception as exc:  # noqa: BLE001 — pkm's refusal is the reason
            raise RecordUnreadable(_first_sentence(exc)) from exc
        if not offered:
            raise RecordUnreadable(_why_no_index(repo))
        return offered

    def install_plan(self, name: str) -> "dict[str, Any]":
        """What ``pkm install name`` would install now, from pkm's own resolver
        on the index kept here: ``packages``, the build of each by name in
        install order; ``sizes``, the number and the two sizes as pkm puts them
        above its own question; ``license``, the vendor's, for a package that
        downloads the vendor's own program ("" for any other); ``installed``,
        only for a package that is here and that the install would leave as it
        is, its state in words. RecordUnreadable when pkm cannot say."""
        db = self._database()
        try:
            from pkm.repo import RepoManager
            from pkm.txn import TransactionPlan
            repo = RepoManager(make_cache_dirs=False)
            asked = repo.get_package(name)
            if self._left_as_it_is(name, db, asked):
                return {"packages": {}, "sizes": "", "license": "",
                        "installed": currency_answer(name, self)}
            if asked is None and not repo.indexes:
                raise RecordUnreadable(_why_no_index(repo))
            found, names = repo.resolve_dependencies(name, db)
            if not found:
                raise RecordUnreadable(_first_sentence(names))
            plan = TransactionPlan(name, [(n, repo.get_package(n)) for n in names])
            return {"packages": plan.builds,
                    "sizes": plan.summary_line().replace(" · ", ", "),
                    "license": str(asked.get("payload_license") or "")}
        except RecordUnreadable:
            raise
        except Exception as exc:  # noqa: BLE001 — pkm's refusal is the reason
            raise RecordUnreadable(_first_sentence(exc)) from exc
        finally:
            db.close()

    @staticmethod
    def _left_as_it_is(name: str, db: Any, asked: "dict[str, Any] | None") -> bool:
        """Whether ``pkm install name`` would change nothing, by pkm's own test
        (pkm.cli.cmd_install): the package is here, no other took its place,
        its own install did not stop half way, and it fetches no program of a
        vendor's, which pkm would do again."""
        from pkm import journal
        from pkm.installer import is_download_helper
        here = db.get_installed(name)
        return bool(here and not here.get("superseded_by")
                    and not (asked or {}).get("payload_license")
                    and not is_download_helper(name)
                    and name != journal.stopped_install(db, db.root))

    def rollback_copies(self, name: str) -> "list[tuple[str, int, Path]]":
        """(version, release, path) for each copy of ``name``'s archive in
        pkm's rollback cache. A cache that is not there holds none; a cache
        the process cannot list or a candidate whose identity cannot be read
        is RecordUnreadable. File names select candidates; pkm's archive
        metadata reader identifies the package, version and release."""
        try:
            from pkm.repo import ArchiveReadError, RepoManager, _read_package_meta
            directory = Path(RepoManager(make_cache_dirs=False).rollback_dir())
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
            path = directory / entry
            try:
                meta = _read_package_meta(path)
            except (ArchiveReadError, ValueError) as exc:
                raise RecordUnreadable(
                    f"pkm's rollback archive {path} could not be read "
                    f"({_first_sentence(exc)})") from exc
            if (not meta or not meta.get("name") or not meta.get("version")
                    or not isinstance(meta.get("release"), int)):
                raise RecordUnreadable(
                    f"pkm's rollback archive {path} could not be read "
                    "(its package name, version or release is missing or invalid)")
            if meta["name"] == name:
                copies.append((meta["version"], meta["release"], path))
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
    if installed.get("payload_version"):
        return _by_its_maker(name, installed["payload_version"])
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


def _by_its_maker(name: str, build: str) -> str:
    """The currency of a program that a package fetched from its maker: the
    index lists that package's release, which says nothing of the program's."""
    from pkm.installer import APT_DOWNLOAD_HELPERS
    return (f"{name} {build} is installed, as pkm recorded when it fetched it "
            f"from its maker. Whether its maker has a newer one is not known "
            f"here: the package index lists only the package that fetches it."
            + (f" `sudo pkm upgrade {name}` asks its maker, and asks you "
               f"before it installs a newer one."
               if name in APT_DOWNLOAD_HELPERS else ""))


def availability_answer(name: str, record: PackageRecord, *,
                        said_absent: bool) -> "str | None":
    """Whether ``name`` is installed here, offered by the package index, or
    neither, read as ``pkm info`` reads it: the installed record, then the
    index this machine last synced. ``said_absent`` is the question's naming
    software, the index or an installed check, with which a name
    pkm knows neither installed nor in its index is said to be absent; without
    it ("is wifi available?") that name, and a record that cannot be read, are
    left to the stages after this one (None)."""
    try:
        installed = record.installed(name)
    except RecordUnreadable as exc:
        return (f"Whether {name} is installed or available is not known: "
                f"{exc}." if said_absent else None)
    if installed is not None:
        told = f"{name} {_release(installed)} is installed on this machine."
        # A download helper's own release is the helper's; pkm records the
        # build of the application it installed beside it (pkm info's
        # payload_version).
        if installed.get("payload_version"):
            told += (f" The application build it installed is "
                     f"{installed['payload_version']}.")
        return told
    try:
        entry = record.index_entry(name)
    except RecordUnreadable as exc:
        return (f"No installed package is named {name!r}. Whether the package "
                f"index offers it is not known: the package index could not be "
                f"read ({exc}). It was not refreshed for this question; pkm "
                f"sync refreshes it." if said_absent else None)
    if entry is None:
        return (f"No installed package is named {name!r}, and the package "
                f"index this machine last synced lists no package of that "
                f"name." if said_absent else None)
    return (f"{name} {_release(entry)} is available from the package index "
            f"this machine last synced, and it is not installed here. pkm "
            f"installs it with: sudo pkm install {name}")


def _last_upgrade(rows: "list[dict[str, Any]]") -> "dict[str, Any] | None":
    for row in rows:  # newest first
        if row.get("operation") == "upgrade" and row.get("success"):
            return row
    return None


def _upgrade_words(row: "dict[str, Any]") -> str:
    return (f"from {row.get('old_version')} to {row.get('new_version')} on "
            f"{str(row.get('timestamp') or '')[:10]}")


# WHAT PKM CAN AND CANNOT DO TO PUT A RELEASE BACK, as pkm's own parser
# states it (pkm.cli.build_parser; held in lockstep by
# test_a_request_to_act_is_read_in_its_plain_form.py): no command undoes or
# rolls back, install takes package names and no version, an older release
# replaces the installed one only with --allow-downgrade, and the rollback
# cache's clean deletes copies. It ends every answer that finds nothing to
# roll back, so the person is not left to a guess that removes the package,
# installs a version pkm does not take, or deletes the copies.
WHAT_PKM_CAN_DO = (
    "pkm has no undo or roll-back command, and pkm install takes package "
    "names, not versions: an earlier release goes back only with "
    "--allow-downgrade, onto the release the package index lists (pkm "
    "upgrade --allow-downgrade) or from an archive of it such as a copy in "
    "pkm's rollback cache (pkm upgrade --archive with that file), and pkm "
    "cache clean --rollback deletes copies from that cache rather than "
    "restoring one.")


def rollback_answer(name: str, record: PackageRecord) -> "str | None":
    """What pkm's history and rollback cache hold for putting ``name`` back
    to a release before the installed one; "" asks it of the package of the
    last upgrade pkm recorded. None for a name pkm knows neither installed
    nor in its index ("roll back my changes"), left to the stages after this
    one. An answer that finds nothing to roll back ends with what pkm can
    and cannot do (WHAT_PKM_CAN_DO)."""
    lead = ""
    try:
        if not name:
            row = _last_upgrade(record.history(""))
            if row is None:
                return ("pkm's history records no upgrade on this machine, so "
                        f"there is no upgrade to roll back. {WHAT_PKM_CAN_DO}")
            name = str(row.get("package_name"))
            lead = (f"The last upgrade pkm recorded is {name}, "
                    f"{_upgrade_words(row)}.")
        installed = record.installed(name)
        if installed is None:
            if _listed(name, record) is None:
                return None
            return (f"No installed package is named {name!r}, so there is "
                    f"nothing to roll back. {WHAT_PKM_CAN_DO}")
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
                f"release to roll back to. {WHAT_PKM_CAN_DO}")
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
                f"it back from. {WHAT_PKM_CAN_DO}")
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
