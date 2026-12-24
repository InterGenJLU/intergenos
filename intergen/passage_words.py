# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The search of the manual's passages by a request's own words, beside the
search by meaning (intergen/wiki_retrieval.py).

A search by meaning finds what is near a request and cannot tell a passage
that names the thing asked for from its neighbour: "What button in the Welcome
screen lets me leave setup for another day?" found no page while one says
"Skip Setup". This is the ordinary ranking by words (BM25): a passage weighs by
the request's words that stand in it, a word that few passages hold weighing
more. It needs no model and no library, so it is there on every machine.

share() is the second question of the search: how much of what the request
asks for, by the same weights, stands anywhere on a passage's page. A word that
the manual uses nowhere weighs most, so a question about something the manual
does not know keeps a small share however near its meaning is. What only the way
of typing adds to a request is no such word (_asked_for).
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable

# Words that do not say what is asked for: the closed-class words of a request,
# the words a request is made with, and the system's own name, which stands on
# every page.
_NOT_ASKED_FOR = frozenset("""
a an and are as at be but by can could did do does for from had has have how i
if in into is it its me my of on or our should so some that the their them then
there these they this to up us was we were what when where which who why will
with would you your about am any please tell want need use using make get doesn
don t dont im m id ive intergenos intergen
isnt arent wasnt werent hasnt havent hadnt didnt doesnt couldnt wouldnt
shouldnt wont cant youre youve youll theyre theyve theyll weve itll whats thats
hows wheres whos theres heres
""".split())
# What only the way of typing adds to a request: a contraction, its apostrophe
# straight or curly (isn't, I've, what's), greetings, thanks and fillers.
_ADDED_RE = re.compile(
    r"\b[a-z]+n['’]t\b|(?<=[a-z0-9])['’](?:ve|ll|re|d|s|m)\b"
    r"|(?<![\w./-])(?:hello|hi|hey|thanks|thank you|thx|sorry|ok|okay|yes|yep|yeah|nope|huh|ugh|pls|plz|kindly|basically"
    r"|actually|seriously|maybe|myself)(?![\w/-]|\.\w)")
# Words joined by a hyphen that can as well stand apart: tpm-based, two-factor,
# 64-bit. A path, a version, a file's or a device's name is none.
_COMPOUND_RE = re.compile(r"(?:[a-z]+|[0-9]+)(?:-[a-z]+)+")
# A word, with what is written together kept together: a path, an option, a
# version. Its parts count beside it.
_WORD_RE = re.compile(r"[a-z0-9]+(?:[.\-_/][a-z0-9]+)*")
_JOINT_RE = re.compile(r"[.\-_/]")
_ENDINGS = ("ations", "ation", "ings", "ing", "ies", "ed", "es", "s", "ly")
# BM25's two constants, at their usual values: how soon a word said again stops
# counting, and how much a long passage is held back.
_K1 = 1.2
_B = 0.75


def _stem(word: str) -> str:
    """A word without its ending: installs, installed and installing are one."""
    for ending in _ENDINGS:
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            word = word[:-len(ending)] + ("y" if ending == "ies" else "")
            break
    return word[:-1] if len(word) > 4 and word.endswith("e") else word


def asked_words(text: str) -> list[str]:
    """The words of a text that can say what it is about, by their stems, in
    its order and as often as they stand."""
    found = []
    for word in _WORD_RE.findall(text.lower()):
        parts = _JOINT_RE.split(word)
        found += [_stem(part) for part in ([word] if len(parts) == 1 else [word, *parts])
                  if part not in _NOT_ASKED_FOR]
    return found


class PassageWords:
    """The words of a set of passages, each of a page, ready to be searched."""

    def __init__(self, passages: Iterable[tuple[str, str]]) -> None:
        held = [(page, Counter(asked_words(text))) for page, text in passages]
        lengths = [sum(words.values()) for _page, words in held]
        mean = sum(lengths) / len(lengths) if any(lengths) else 1.0
        among = Counter(word for _page, words in held for word in words)
        self._weight = {word: self._rare(len(held), n) for word, n in among.items()}
        self._weight_of_none = self._rare(len(held), 0)
        self._on_page: dict[str, set[str]] = {}
        # A word's passages, each with what the word adds to its score.
        self._adds: dict[str, list[tuple[int, float]]] = {}
        for at, (page, words) in enumerate(held):
            self._on_page.setdefault(page, set()).update(words)
            held_back = _K1 * (1 - _B + _B * lengths[at] / mean)
            for word, times in words.items():
                self._adds.setdefault(word, []).append(
                    (at, self._weight[word] * times * (_K1 + 1) / (times + held_back)))

    @staticmethod
    def _rare(passages: int, holding: int) -> float:
        """The weight of a word that ``holding`` of the passages hold."""
        return math.log(1 + (passages - holding + 0.5) / (holding + 0.5))

    def _asked_for(self, request: str) -> dict[str, float]:
        """The words that a typed request asks by, each with its weight.

        A word that no passage holds weighs most, since the manual does not know
        what it names. That is not so of the halves of a contraction ("isn't" is
        no word "isn"), of a greeting, and of the whole of a compound that no
        passage writes together, whose parts count on their own."""
        return {word: self._weight.get(word, self._weight_of_none)
                for word in asked_words(_ADDED_RE.sub(" ", request.lower()))
                if word in self._weight or not _COMPOUND_RE.fullmatch(word)}

    def ranked(self, request: str) -> list[int]:
        """The passages that hold a word of the request, best first; those of
        one score stand in the passages' order."""
        scores: Counter[int] = Counter()
        for word in self._asked_for(request):
            for at, adds in self._adds.get(word, ()):
                scores[at] += adds
        return sorted(scores, key=lambda at: (-scores[at], at))

    def share(self, request: str, page: str) -> float:
        """How much of the request's words, by weight, stands on the page:
        from 0 to 1, and 0 for a request that names nothing."""
        words = self._asked_for(request)
        on_page = self._on_page.get(page, frozenset())
        return (sum(weight for word, weight in words.items() if word in on_page)
                / sum(words.values())) if words else 0.0
