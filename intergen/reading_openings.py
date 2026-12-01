# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The openings a reading sets aside before it reads a sentence.

A person often opens a question with a clause that says how to answer it
("without going online, is secure boot on?", "from this machine, what ports
are open?") or types a word of the opening one key off ("plaese is the
firewall running now", "tlel me how much memory is in use"). Neither is part
of what the sentence asks. The lists are closed and live in
data/reading-openings.json:

  * a clause is matched as whole words and set aside only where a comma or a
    colon closes it, so a sentence that merely starts with the same words
    ("locally installed packages") keeps them;
  * a typed-off word is read as the word it stands for only where the list
    names it. No edit rule reads an opening: an ordinary word one edit from an
    opening's word ("go" and "do", "that" and "what", "won't" and "don't")
    would be read as that word, and no entry of the list is an English word.

The state-question gate (router._state_question) reads every sentence through
these two, and the request-to-act reader reads the same clauses, so the act
side and the state side set aside one list. A list that cannot be read is
logged at WARN and read as empty: the readers then see the sentence as typed.
"""

from __future__ import annotations

import json
import logging
import re
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger(__name__)

_PATH = Path(__file__).with_name("data") / "reading-openings.json"
# A word and the punctuation around it, as a sentence is typed.
_TOKEN_RE = re.compile(r"^(?P<lead>[\"'(]*)(?P<core>.*?)(?P<trail>[,:;.!?\"')]*)$")
# How many words of a sentence its opening may hold: a lead-in, a modal and a
# person, a reading verb ("could you please tell me"), never the subject's own
# words far into the sentence.
OPENING_WORDS = 6


@lru_cache(maxsize=1)
def _lists() -> "tuple[tuple[tuple[str, ...], ...], dict[str, str]]":
    try:
        data = json.loads(_PATH.read_text())
        clauses = tuple(sorted({tuple(c.split()) for c in data["clauses"]},
                               key=len, reverse=True))
        typed = {str(k): str(v) for k, v in data["typed_off"].items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        logger.warning("reading-openings.json unreadable (%s): the opening "
                       "readers see every sentence as typed (%s)", e, _PATH)
        return (), {}
    return clauses, typed


def clauses() -> "tuple[tuple[str, ...], ...]":
    """The clauses of the list, each as its words, the longest first."""
    return _lists()[0]


def typed_off(word: str) -> str:
    """The word a typed-off opening word stands for, or the word as typed."""
    return _lists()[1].get(word.lower(), word)


def plain_opening(sentence: str) -> str:
    """The sentence with each word of its opening that the list names as
    typed off read as the word it stands for; the rest as typed."""
    typed = _lists()[1]
    if not typed:
        return sentence
    parts = (sentence or "").split(" ")
    seen = 0
    for i, part in enumerate(parts):
        if not part:
            continue
        if seen >= OPENING_WORDS:
            break
        seen += 1
        m = _TOKEN_RE.match(part)
        core = m.group("core")
        word = typed.get(core.lower())
        if word is not None:
            parts[i] = m.group("lead") + word + m.group("trail")
    return " ".join(parts)


def without_opening_clause(sentence: str) -> str:
    """The sentence without a clause of the list that opens it and the comma
    or colon that closes the clause, or the sentence as it was."""
    s = (sentence or "").strip()
    tokens = s.split()
    for clause in clauses():
        n = len(clause)
        if len(tokens) <= n:
            continue
        words = []
        for tok in tokens[:n]:
            m = _TOKEN_RE.match(tok)
            words.append(typed_off(m.group("core").lower().replace("’", "'")))
        last = _TOKEN_RE.match(tokens[n - 1]).group("trail")
        if tuple(words) == clause and (last.startswith(",") or last.startswith(":")):
            return " ".join(tokens[n:]).strip()
    return sentence
