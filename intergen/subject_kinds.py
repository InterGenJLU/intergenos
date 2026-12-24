# SPDX-License-Identifier: GPL-3.0-or-later
"""Look up a subject's kinds in held words and an explicit name inventory.

Name collection uses ordinary filesystem reads under the supplied root. Text
lookup neither runs a program nor refreshes the inventory; callers can reuse
one inventory across turns. Missing optional sources contribute no names,
while errors reading a source that is present are reported to the caller.
"""
from __future__ import annotations

import os
import re
import sqlite3
import stat
from collections import defaultdict
from collections.abc import Collection, Mapping
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_from_bytes

from intergen.howto import _subject_words

_FAMILIES = frozenset((
    "run", "sensor", "device", "resource", "storage", "network", "security", "identity", "whole",
))
_NAME_KINDS = ("package", "program", "unit", "device", "devclass", "mount", "dir", "user")
_PROGRAM_DIRS = ("usr/local/sbin", "usr/local/bin", "usr/sbin", "usr/bin", "sbin", "bin")
_UNIT_DIRS = (
    "usr/lib/systemd/system", "etc/systemd/system", "usr/lib/systemd/user", "etc/systemd/user",
)
_UNIT_SUFFIXES = (".service", ".socket", ".timer", ".target", ".mount", ".path")
_ASSISTANT = frozenset("you your yours yourself".split())
_FUNCTION = frozenset((
    "can could will would should may might shall must do does did you i we me us please "
    "is are was were am be been being isn't aren't has have had "
    "what which who where when why what's whats who's where's "
    "how how's the a an of in on to it its this that these those my mine and or for with "
    "not no at by from as if there here now then so just any some all very too also "
    "your yours yourself"
).split())
# Keep this token rule independent of the classifier that calls the lookup.
_TOKEN = re.compile(r"(?:[^\W_]|')+")
# These predicates are held data, like the subject table. No arbitrary word
# can occupy a modifier position; the repeated vowel is an explicit spelling.
_RUNNING_PREDICATES = (
    "running", "still running", "stiill running", "not running", "no longer running",
    "is running", "is still running", "is stiill running",
    "are running", "are still running", "was running", "was still running",
    "were running", "were still running", "isn't running", "aren't running",
    "is not running", "are not running", "is no longer running", "are no longer running",
)
_RUNNING_UPDATE = re.compile(
    r"\bupdates? (?:" + "|".join(re.escape(value) for value in _RUNNING_PREDICATES) + r")\b"
)

# WINDOWS, THE SYSTEM, IS NO WINDOW OF THE DESKTOP. "windows or linux" and "is
# this a windows machine" hold the name of a system, and the table's word is a
# part of the running desktop. The name is told by how it stands, in capitals or
# not. The windows of a desktop are counted, pointed at or handled ("which
# windows", "my open windows", "close all windows") with nothing behind them that
# a name would qualify ("which windows apps", "my windows laptop", "windows 11"),
# or are said to be open ("list windows open here"). Every other "windows" is the
# name: it stands bare and takes the singular ("is windows safer", "from
# windows"). One window is always the desktop's, but for a version of the system
# typed without its s ("window 11").
_SHOWN = r"(?:open(?:ed)?(?![\s-]+source)|active|running|minimi[sz]ed|maximi[sz]ed|focused|hidden|visible|showing)"
_COUNTED = (r"(?:which|what|whose|many|any|some|all|no|more|other|several|few|both|the|my|your|our|their|these|those|two|three|four"
            r"|\d+|open|active|visible|minimi[sz]ed|hidden|terminal|browser|app|application|desktop|(?:list|number|names|titles)\s+of"
            r"|list|show|display|count|close|minimi[sz]e|maximi[sz]e|hide|arrange|tile|move|resize|snap|stack|switch"
            r"|(?:switch|move|cycle|toggle|jump|drag|copy)\s+between)")
_AFTER_THEM = (r"(?:are|were|do|did|have|had|can|could|should|would|will|that|which|who|does|i|we|you|they|there|on|in|at|from|to|of|by|with"
               r"|for|and|or|but|if|so|when|while|side|behind|not|right|now|currently|still|already|again|please|today|here|only)")
_A_DESKTOPS_WINDOW = re.compile(
    r"\bwindow\b(?!\s+(?:1[01]|xp|vista)\b)"
    r"|(?<!\bis )\bwindows\s+(?:(?:that|which|are|were|(?:do\s+)?(?:i|we|you)\s+have|currently|still|now|right\s+now)\s+)*"
    + _SHOWN + r"\b"
    r"|\b" + _COUNTED + r"\s+windows\b(?!\s+(?:and|or|vs\.?|versus|to)\s+(?:linux|unix|mac\w*|android|chrome\s?os)\b)"
    r"(?=\s*(?:[^\w\s]|$)|\s+" + _AFTER_THEM + r"\b)")


@lru_cache(maxsize=1)
def _table():
    words = defaultdict(set)
    phrases = []
    seen = set()
    path = Path(__file__).with_name("data") / "subject-kinds.tsv"
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        columns = line.split("\t")
        if len(columns) != 2:
            raise ValueError(f"invalid subject-kind table row {number}")
        family, entry = columns
        if (family not in _FAMILIES or not entry or entry != entry.strip()
                or entry != entry.lower() or (family, entry) in seen):
            raise ValueError(f"invalid subject-kind table row {number}")
        seen.add((family, entry))
        if " " in entry or "-" in entry:
            phrases.append((re.compile(r"\b" + re.escape(entry) + r"\b"), family, entry))
        else:
            words[entry].add(family)
    return {word: frozenset(families) for word, families in words.items()}, tuple(phrases)


def read_subject_kinds(
    text: str, *, names: Mapping[str, Collection[str]],
) -> dict[str, frozenset[str]]:
    """Return each matched kind and its words; an unmatched subject returns {}.

    ``names`` is a lowercase inventory, as returned by read_subject_names.
    Table entries take precedence over machine names. An assistant reference
    has its own kind, so callers can exclude it when counting machine kinds.
    """
    table_words, phrases = _table()
    low = text.lower()
    tokens = set(_TOKEN.findall(low))
    words = (tokens | _subject_words(text)) - _FUNCTION
    if "window" in words and not _A_DESKTOPS_WINDOW.search(" ".join(low.split())):
        words.discard("window")
    found = defaultdict(set)
    for word in words:
        for family in table_words.get(word, ()):
            found["part:" + family].add(word)
    for pattern, family, entry in phrases:
        if pattern.search(low):
            found["part:" + family].add(entry)
    if ("update" in found.get("part:security", ())
            and _RUNNING_UPDATE.search(" ".join(low.split()))):
        found["part:security"].remove("update")
        if not found["part:security"]:
            del found["part:security"]
        found["part:run"].add("update")
    tabled = {word for matched in found.values() for word in matched} | set(table_words)
    for kind, known in names.items():
        for word in words:
            if len(word) >= 3 and word in known and word not in tabled:
                found[kind].add(word)
    if tokens & _ASSISTANT:
        found["assistant"].add("you")
    return {kind: frozenset(matched) for kind, matched in sorted(found.items())}


def _under(root: Path, relative: str | Path) -> Path:
    """The resolved path of ``relative`` under the resolved ``root``; a path that
    resolves outside it raises. Containment is a plain string-prefix test on the
    two resolved paths (the root itself, or the root and a separator before
    anything else), not a walk of the path's parents."""
    path = (root / relative).resolve()
    held, inside = str(path), str(root)
    if held != inside and not held.startswith(inside.rstrip(os.sep) + os.sep):
        raise ValueError("a subject-name source resolves outside the supplied root")
    return path


def _entries(root: Path, relative: str | Path):
    try:
        return tuple(_under(root, relative).iterdir())
    except FileNotFoundError:
        return ()


def _text(root: Path, relative: str) -> str:
    try:
        return _under(root, relative).read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def read_subject_names(root: str | Path) -> dict[str, frozenset[str]]:
    """Read names under an explicit root without programs, buses or privilege.

    The package database is read as an immutable snapshot: no lock or journal
    file is written, and the inventory does not claim transaction freshness.
    Symlinks outside a supplied fixture root are refused before opening data.
    """
    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(str(root))
    names = {kind: set() for kind in _NAME_KINDS}

    def add(kind: str, name: str) -> None:
        if not isinstance(name, str) or not name or "\t" in name or "\n" in name:
            raise ValueError(f"invalid subject name in {kind}")
        names[kind].add(name.lower())

    database = _under(root, "var/lib/igos/pkm.db")
    try:
        database.stat()
    except FileNotFoundError:
        pass
    else:
        uri = "file:" + quote_from_bytes(os.fsencode(database)) + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            for (name,) in connection.execute("SELECT name FROM installed"):
                add("package", name)

    for directory in _PROGRAM_DIRS:
        for path in _entries(root, directory):
            resolved = _under(root, path.relative_to(root))
            try:
                mode = resolved.stat().st_mode
            except FileNotFoundError:
                continue
            if stat.S_ISREG(mode) and os.access(resolved, os.X_OK):
                add("program", path.name)
    for directory in _UNIT_DIRS:
        for path in _entries(root, directory):
            for suffix in _UNIT_SUFFIXES:
                if path.name.endswith(suffix):
                    add("unit", path.name[:-len(suffix)].rstrip("@"))
    for directory in ("sys/class/net", "sys/class/block"):
        for path in _entries(root, directory):
            add("device", path.name)
    for path in _entries(root, "sys/class"):
        add("devclass", path.name)
    for line in _text(root, "proc/self/mounts").splitlines():
        columns = line.split()
        if len(columns) < 2:
            raise ValueError("invalid subject-name mount row")
        point = columns[1]
        add("mount", point)
        if point.strip("/"):
            add("mount", point.rstrip("/").rsplit("/", 1)[-1])
    for path in _entries(root, "."):
        resolved = _under(root, path.name)
        try:
            is_directory = stat.S_ISDIR(resolved.stat().st_mode)
        except FileNotFoundError:
            continue
        if is_directory:
            add("dir", path.name)
    for line in _text(root, "etc/passwd").splitlines():
        if not line or line.startswith("#"):
            continue
        columns = line.split(":")
        if len(columns) < 3 or not columns[2].isdigit():
            raise ValueError("invalid subject-name account row")
        uid = int(columns[2])
        if uid == 0 or 1000 <= uid < 65000:
            add("user", columns[0])
    return {kind: frozenset(matched) for kind, matched in names.items()}
