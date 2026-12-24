# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Add means add: a write the model built on a turn that asks to add to a file.

Asked to add a line to a file, a model calls write_file with the new line alone, and that call replaces the
file: what stood there is lost. The tool has an append, and only the model's call does not say so. What the
turn asks is read here from its own words, and what the file holds from the file, before any card is drawn:
a write that would leave out what stands there becomes the append of what it adds. What any other write
leaves out of the file it replaces is read here for its card (lines_left_out).
"""

from __future__ import annotations

import os
import re
from collections import Counter
from typing import Any

from intergen import dispatch_token

#: The most bytes of a file that are read here: far more than a text a card shows may hold.
MOST_READ = 1024 * 1024

_ADDS = frozenset(("add", "append", "insert"))
_WRITES = frozenset(("write", "save", "create", "put", "overwrite", "replace"))
_QUOTED = re.compile(r"\"[^\"]*\"|“[^”]*”|`[^`]*`")
_NEXT_PART = re.compile(r"[.;:!?,]+(?=\s)|\n|\s(?=(?:and|then)\s)", re.IGNORECASE)
_AT_ITS_END = re.compile(r"\b(?:end|bottom)\s+of\b", re.IGNORECASE)
# What may stand before the verb of a request: "ok, could you please just add ...".
_LEADS = re.compile(
    r"\s*(?:(?:and|then|also|now|so|just|next|ok(?:ay)?|hey|hi|hello|please|kindly"
    r"|(?:can|could|would|will)\s+you|let['’]?s|help\s+me(?:\s+to)?"
    r"|i(?:['’]d|\s+would)?\s+(?:like|want|need)(?:\s+you)?\s+to)\b[\s,]*)*", re.IGNORECASE)
# "save it to ...", "and save to ...": what is saved is what was just spoken of.
_OF_WHAT_WAS_SAID = re.compile(r"\w+\s+(?:it|this|that|them|to|in|into)\b", re.IGNORECASE)


def asked_to_add_to(path: str, asked: str) -> bool:
    """Whether ``asked``, the words the model was handed, ask to add to the file at ``path``: a part of them
    opens on a verb that adds or says "the end of", and no part with a write of its own names this file.
    Quoted words are what is added, never a request."""
    name = re.compile(rf"(?<![\w.-]){re.escape(os.path.basename(path))}(?![\w-]|\.\w)", re.IGNORECASE)
    adds, writes = False, False
    for part in _NEXT_PART.split(_QUOTED.sub("_", asked)):
        words = part[_LEADS.match(part).end():]
        verb = (re.match(r"\w*", words)[0]).lower()
        if verb in _ADDS or _AT_ITS_END.search(words):
            adds, writes = True, False
        elif verb in _WRITES and not _OF_WHAT_WAS_SAID.match(words):
            writes = True
        if writes and name.search(part):
            adds = False
    return adds


def as_an_addition(arguments: dict[str, Any], asked: str) -> "dict[str, Any] | None":
    """The arguments with which a write_file call adds, or None when it may go as it was built: the turn asks
    for no addition to this file, nothing stands in it, or everything that stands there is in the new text.

    Where only some of the file's lines are in the new text, it is the file edited in place if they are more
    than half of them, alone or inside a longer line, and it goes as built: its card shows the whole text. A
    line the person typed is never such an edit: it is added."""
    path, text = arguments.get("path"), arguments.get("content")
    if not isinstance(path, str) or not isinstance(text, str) or not asked_to_add_to(path, asked):
        return None
    try:
        named = dispatch_token.expanduser_for_install_owner(path)
        if not named.is_absolute():
            return None
        held = _held(dispatch_token.resolved_for_a_write(named), "replace")
    except (PermissionError, _TooLarge):
        # Not to be seen from here: whatever stands there stays.
        return _appending(arguments, text)
    except (OSError, dispatch_token.InstallSecretRefused, dispatch_token.InstallOwnerUnresolved):
        # Nothing is there, or the registry and the tool refuse the write in their own words.
        return None
    there = [line.strip() for line in held.splitlines() if line.strip()]
    lines = {line.strip() for line in text.splitlines() if line.strip()}
    if lines.issuperset(there):
        return None
    new = lines.difference(there)
    said = " ".join(asked.split()).lower()
    if not all(" ".join(line.split()).lower() in said for line in new):
        body = [line for line in there if not line.startswith("#!")]
        if len(body) < 2 * len(lines) and 2 * sum(_stands(line, lines) for line in body) > len(body):
            return None
    added = "".join(line for line in text.splitlines(keepends=True) if not line.strip() or line.strip() in new)
    return _appending(arguments, added.lstrip("\r\n") or text)


def lines_left_out(path: object, text: str) -> "tuple[int, list[tuple[int, str]]] | None":
    """(how many lines of text the file at ``path`` holds, those that ``text`` leaves out, each with its number
    in the file), or None where the file cannot be read as text here. A blank line is no line of text, blanks
    at the end of a line are no difference, and a line is left out as often as ``text`` lacks it."""
    try:
        held = _held(path, "strict")
    except (OSError, UnicodeDecodeError, _TooLarge, dispatch_token.InstallSecretRefused,
            dispatch_token.InstallOwnerUnresolved):
        return None
    lines = [(number, line.rstrip()) for number, line in enumerate(held.split("\n"), 1) if line.strip()]
    stays = Counter(line.rstrip() for line in text.split("\n"))
    gone = []
    for number, line in lines:
        if stays[line]:
            stays[line] -= 1
        else:
            gone.append((number, line))
    return len(lines), gone


class _TooLarge(Exception):
    """A file holds more than MOST_READ bytes."""


def _held(path: object, errors: str) -> str:
    """The text the file at ``path`` holds."""
    fd = dispatch_token.opened_refusing_install_secrets(path, os.O_RDONLY | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as handle:
        held = handle.read(MOST_READ + 1)
    if len(held) > MOST_READ:
        raise _TooLarge
    return held.decode("utf-8", errors)


def _stands(line: str, lines: "set[str]") -> bool:
    """Whether a line stands in a text's ``lines``, alone or as whole words of a longer one."""
    inside = re.compile(rf"(?<!\w){re.escape(line)}(?!\w)")
    return any(inside.search(other) for other in lines)


def _appending(arguments: dict[str, Any], text: str) -> dict[str, Any]:
    """The same write as an append of ``text``; a create refuses a file that is there, so it is no create."""
    return {**{key: value for key, value in arguments.items() if key != "create_only"},
            "content": text, "append": True}
