# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A REQUEST TO ACT, READ IN THE FORM THE PACKAGE RULES READ.

Every keyword rule that names a package act reads the request's first words:
a verb of a closed list (install, remove, downgrade, ...), after one leading
filler (semantic._LEADING_FILLER) and the request frames (request_frames). A
request worded around that form is named by no rule, and the turn ends in a
model's own words where the act's card was owed:

* a lead-in or a clause before the verb ("hey", "quick one:", "don't look it
  up online,", "from this machine,");
* a frame or a word typed one letter off ("wouuld you", "need git insatlled");
* a clause after the object ("from the repo", "quickly");
* a verb the rules do not list ("put wine on this machine", "revert firefox");
* the object before the verb ("need git installed").

act_plain_form() reads such a request in the package rules' own words, from
the closed lists of data/act-plain-forms.json, so that the rules can be asked
once more. It sets aside each lead-in, clause and frame that opens the
request and each trailing entry that closes it. A word of four letters or more
in a frame, a clause or a mapped form may be typed one edit from the word
listed (a letter added, dropped or changed, or two neighbours swapped); a
lead-in, a trailing entry and the act's verb are read as written. A mapped
form (put X -> install X, revert X -> roll back X, need X installed ->
install X) is read only where ``holds`` accepts its object: a name the package
manager's read-only record holds. The object is never read as anything but
what was typed.

The result is a plain form only where something was set aside or mapped and
what remains opens with a verb of the package rules (act_verbs); anything
else gets None and is read as typed. Nothing here decides consent or runs
anything: the plain form goes to the same rules, and an act they claim goes to
its own card, where nothing runs before the person's yes.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Callable

logger = logging.getLogger(__name__)

LISTS_PATH = Path(__file__).with_name("data") / "act-plain-forms.json"

_OBJECT = "{object}"
# The package grammar's own form of a name (intents.GET_PACKAGE_REQUEST).
_NAME_RE = re.compile(r"[a-z][\w.+-]*\Z", re.IGNORECASE)
_TOKEN_RE = re.compile(r"[^\s,:;!?]+|[,:;!?]")
_PAUSES = frozenset({",", ":", ";"})
_ENDS = frozenset({"!", "?"})


@dataclass(frozen=True)
class ActPlainForm:
    """A request to act in the package rules' own words (``text``), the words
    set aside in the order they were read, and the mapped form's verb where a
    mapped form was read."""

    text: str
    set_aside: tuple[str, ...]
    mapped: "str | None" = None


@dataclass(frozen=True)
class _Lists:
    fold_min: int
    lead_ins: tuple[tuple[str, ...], ...]
    clauses: tuple[tuple[str, ...], ...]
    frames: tuple[tuple[str, ...], ...]
    trailing: tuple[tuple[str, ...], ...]
    not_objects: frozenset
    act_verbs: frozenset
    mapped: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...]


def _phrases(entries) -> tuple[tuple[str, ...], ...]:
    """Each entry as its words, the longest first ("would you please" is read
    before "would you")."""
    return tuple(sorted((tuple(entry.split()) for entry in entries),
                        key=len, reverse=True))


@lru_cache(maxsize=1)
def _lists() -> "_Lists | None":
    """The lists as shipped, or None when the file cannot be read: that is
    logged as a warning, and every request is then read as typed."""
    try:
        data = json.loads(LISTS_PATH.read_text(encoding="utf-8"))
        return _Lists(
            fold_min=int(data["fold_min_letters"]),
            lead_ins=_phrases(data["lead_ins"]),
            clauses=_phrases(data["clauses"]),
            frames=_phrases(data["frames"]),
            trailing=_phrases(data["trailing"]),
            not_objects=frozenset(data["not_objects"]),
            act_verbs=frozenset(data["act_verbs"]),
            mapped=tuple((tuple(entry["typed"]), tuple(entry["reads"]))
                         for entry in data["mapped"]),
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logger.warning("the act plain forms at %s could not be read (%s): "
                       "every request to act is read as typed", LISTS_PATH, exc)
        return None


def one_edit(typed: str, listed: str) -> bool:
    """True when ``typed`` is ``listed``, or ``listed`` with one letter added,
    dropped or changed, or two neighbouring letters swapped."""
    if typed == listed:
        return True
    if abs(len(typed) - len(listed)) > 1:
        return False
    if len(typed) == len(listed):
        diff = [i for i, (a, b) in enumerate(zip(typed, listed)) if a != b]
        return len(diff) == 1 or (
            len(diff) == 2 and diff[1] == diff[0] + 1
            and typed[diff[0]] == listed[diff[1]]
            and typed[diff[1]] == listed[diff[0]])
    longer, shorter = (typed, listed) if len(typed) > len(listed) else (listed, typed)
    return any(longer[:i] + longer[i + 1:] == shorter for i in range(len(longer)))


def _word_is(typed: str, listed: str, fold_min: int, fold: bool) -> bool:
    return typed == listed or (fold and len(listed) >= fold_min
                               and one_edit(typed, listed))


def _opens_with(low: list, phrase: tuple, fold_min: int, fold: bool) -> bool:
    """The words open with ``phrase`` and something follows it."""
    return len(low) > len(phrase) and all(
        _word_is(word, entry, fold_min, fold) for word, entry in zip(low, phrase))


def _closes_with(low: list, phrase: tuple) -> bool:
    """The words close with ``phrase`` as written and something comes before."""
    return len(low) > len(phrase) and tuple(low[-len(phrase):]) == phrase


def _joined(tokens: list) -> str:
    return "".join(t if t in _PAUSES or t in _ENDS else " " + t for t in tokens).strip()


def act_plain_form(text: str, *, holds: "Callable[[str], bool] | None" = None
                   ) -> "ActPlainForm | None":
    """``text`` as a request to act in the package rules' own words, or None
    where it is read as typed (see the module's docstring)."""
    lists = _lists()
    if lists is None or not text:
        return None
    typed = _TOKEN_RE.findall(text.replace("’", "'"))
    while typed and typed[-1] in _ENDS:
        typed.pop()
    if typed:
        typed[-1] = typed[-1].rstrip(".")
    typed = [t for t in typed if t]
    low = [t.lower() for t in typed]
    set_aside: list = []

    # What opens the request: a clause, a frame or a lead-in, as often as one
    # opens what is left, each with the pause mark after it.
    opened = True
    while opened:
        opened = False
        for phrases, fold in ((lists.clauses, True), (lists.frames, True),
                              (lists.lead_ins, False)):
            phrase = next((p for p in phrases
                           if _opens_with(low, p, lists.fold_min, fold)), None)
            if phrase is None:
                continue
            set_aside.append(" ".join(typed[:len(phrase)]))
            typed, low = typed[len(phrase):], low[len(phrase):]
            if len(low) > 1 and low[0] in _PAUSES:
                typed, low = typed[1:], low[1:]
            opened = True
            break

    # What closes it: a trailing entry, as often as one closes what is left,
    # with the pause mark before it.
    closed = True
    while closed:
        closed = False
        if len(low) > 1 and low[-1] in _PAUSES:
            typed, low = typed[:-1], low[:-1]
        phrase = next((p for p in lists.trailing if _closes_with(low, p)), None)
        if phrase is not None:
            set_aside.append(" ".join(typed[-len(phrase):]))
            typed, low = typed[:-len(phrase)], low[:-len(phrase)]
            closed = True

    # A mapped form, read only for an object the package manager's record
    # holds; a mapped form whose object it does not hold is read as typed.
    mapped = None
    for form, reads in lists.mapped:
        if len(form) != len(low):
            continue
        name = None
        for word, token, entry in zip(low, typed, form):
            if entry == _OBJECT:
                if not _NAME_RE.match(token) or word in lists.not_objects:
                    break
                name = token
            elif not _word_is(word, entry, lists.fold_min, True):
                break
        else:
            if name is None:
                continue
            if holds is None or not holds(name):
                return None
            mapped = next(entry for entry in form if entry not in ("i", _OBJECT))
            typed = [name if entry == _OBJECT else entry for entry in reads]
            low = [t.lower() for t in typed]
            break

    if len(low) < 2 or low[0] not in lists.act_verbs:
        return None
    if not set_aside and mapped is None:
        return None
    return ActPlainForm(text=_joined(typed), set_aside=tuple(set_aside),
                        mapped=mapped)
