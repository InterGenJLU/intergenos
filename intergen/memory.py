# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""InterGen memory manager — user-controlled persistent fact storage.

Ported from a prior internal AI assistant project (Phases 1 + 6 only).
Deliberately simple: explicit pattern extraction, text search,
full user transparency, soft deletes. No FAISS, no batch LLM
extraction, no proactive surfacing.

The user controls what InterGen remembers:
  "Remember that my backup drive is /dev/sdb1"
  "What do you know about me?"
  "Forget about my backup drive"

Design principle: the user owns the memory — transparent, inspectable,
deletable, with no silent profiling.
"""

from __future__ import annotations

import logging
import os
import re
import sqlite3
import contextlib
import threading
import time
import uuid
import weakref
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from intergen import glass
from intergen.private_state import private_dir, private_touch
from intergen.request_frames import WORDS_IN_FRONT, only_opens, opening_ends

# Imported HERE rather than inside the four functions that use it. Those
# functions run on the indexing worker thread, so the first indexed exchange
# on a machine paid for loading numpy and every later one did not: measured on
# this project's workstation on 2026-09-22, the first call took 166 ms and the
# next five took under a tenth of a millisecond each, with the whole of that
# difference being the import. Paying it when this module is imported moves the
# cost to daemon start, where nobody is waiting on an answer.
#
# Kept as a guarded import because this module's whole embedding path degrades
# to None rather than raising when it cannot do its work, and a machine without
# numpy is that case: `np` is None there, the four sites below return their own
# empty answer, and importing this module still succeeds.
try:
    import numpy as np
except ImportError:  # pragma: no cover — numpy is a declared dependency
    np = None

logger = logging.getLogger(__name__)


# A possessive or article standing in front of the subject the user named. It
# carries no part of WHICH fact this is — "my backup drive", "your backup drive"
# and "backup drive" are one subject — so it is removed before the subject
# becomes a key.
_LEADING_DETERMINER_RE = re.compile(r"^(?:my|your|our|the)\s+", re.IGNORECASE)


def fact_key(subject: str) -> str:
    """The one spelling of the key a stated fact is stored under.

    Every writer into the fact store names its key through here, so two writers
    cannot disagree about what the same subject is called. They used to: the
    extractor perspective-shifted "my backup drive" into "your backup drive"
    while the offer-acceptance path wrote the bare noun, and the two of them
    made twin rows for one fact across two turns.

    The form is the subject with the leading possessive or article removed,
    which is the form the recall matcher and the forget path already work in —
    :data:`_FACT_MATCH_STOPWORDS` in the router discards "my"/"your"/"the" from
    both sides of its overlap test, and :meth:`forget_forms` derives exactly
    this form as one of the three it looks for. Storing it is what makes those
    two agree with the store instead of compensating for it.

    Returns "" for a subject that is nothing but a determiner; the callers
    already decline an empty key.
    """
    key = MemoryManager._shift_perspective(subject or "")
    key = _LEADING_DETERMINER_RE.sub("", key.strip()).strip()
    return re.sub(r"\s+", " ", key)


def _written_at(row: Any) -> float:
    """When a stored row last had its value written.

    ``updated_at`` is NULL until the first update, so a restated fact and a
    never-restated one cannot be compared on that column alone.
    """
    return float(row["updated_at"] or row["created_at"] or 0.0)


# The escape character every LIKE given the user's own words declares with
# ``ESCAPE '\'``. Without a declared escape, SQLite has no way to read a ``%``
# or ``_`` in a pattern as itself: both are always wildcards.
_LIKE_ESCAPE = "\\"
# The clause that goes with :func:`_contains_pattern`, for one column.
_LIKE_AS_TEXT = "LIKE ? ESCAPE '\\'"


def _contains_pattern(text: str) -> str:
    """A LIKE pattern matching ``text`` anywhere in a column, as text.

    The user's words are a subject, not a pattern. Passed through unescaped,
    "forget _" became ``%_%`` — any key of one character or more — and took
    every stored fact with it, and "project_notes" also took "projectXnotes".
    So the escape character is doubled first, then ``%`` and ``_`` are each
    escaped, and every one of them then matches only itself. Use it with
    :data:`_LIKE_AS_TEXT` on the operator, or the escapes mean nothing.
    """
    escaped = (text.replace(_LIKE_ESCAPE, _LIKE_ESCAPE * 2)
                   .replace("%", _LIKE_ESCAPE + "%")
                   .replace("_", _LIKE_ESCAPE + "_"))
    return f"%{escaped}%"


# The case folding SQLite's LIKE applies: ASCII letters only. The word test below
# folds exactly as far, so it reads the same occurrences the LIKE clause matched.
_ASCII_FOLD = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                            "abcdefghijklmnopqrstuvwxyz")
_WORD_CHAR_RE = re.compile(r"\w")

# ANOTHER OWNER beside a noun: the "name" in "dog's name" and in "name of your dog"
# is the dog's. In front of the noun, with at most three words between, another
# owner is a possessive ("dog's", "parents'"), a third person's pronoun, or a person
# or a pet written without the apostrophe ("dogs name", "wife name", "doctors
# name"). Behind the noun it is "of" with a determiner or a proper name, or "of" or
# "for" with one of the family, a friend or a pet. A word that opens a phrase of its
# own ends the reach: the car in "my wife's birthday and my car" is the person's.
_SOMEONE = (
    r"(?:wife|husband|spouse|partner|fianc[eé]e?|girlfriend|boyfriend|son|daughter|"
    r"child|children|kid|baby|mother|mom|mum|father|dad|parent|brother|sister|sibling|"
    r"aunt|uncle|cousin|niece|nephew|friend|roommate|flatmate|neighbou?r|boss|"
    r"grand(?:mother|father|ma|pa|son|daughter|parent|child|children|kid)|"
    r"dog|cat|puppy|kitten|pet)(?:e?s)?(?:[\s-]in[\s-]laws?)?")
_SOMEONES = (  # without the "s" these name the person's own: "dentist appointment"
    r"(?:doctor|dentist|vet|teacher|landlord|colleague|co-?worker|manager|lawyer|therapist)s")
_OWN_PHRASE = (
    r"(?:my|your|our|the|an?|this|that|these|those|and|or|but|is|are|was|were|be|am|"
    r"has|have|had|do|does|did|in|on|at|to|for|from|with|by|of|near|beside|as|than|"
    r"when|where|which|who|if|i|you|he|she|it|we|they|not)")
_ANOTHERS_BEFORE_RE = re.compile(
    rf"(?:\w['\u2019]s|s['\u2019]|(?<!\w)(?:his|her|its|their|{_SOMEONE}|{_SOMEONES}))"
    rf"(?:\s+(?!{_OWN_PHRASE}\b)[\w-]+){{0,3}}\s+$", re.IGNORECASE)
_ANOTHERS_AFTER_RE = re.compile(
    rf"\s+(?:of|for)\s+(?:[\w-]+\s+){{0,2}}{_SOMEONE}\b"
    r"|\s+of\s+(?:my|your|our|the|his|her|its|their|this|that|an?)\s+\w"
    r"|\s+of(?-i:(?:\s+[A-Z][\w.-]*)+)\s*$", re.IGNORECASE)


# A STORED FACT ANSWERS THE QUESTION THAT ASKS FOR IT, and no other question about the
# same thing. "My printer is an HP LaserJet" once answered whatever held "my" and
# "printer": "is my printer on?", "why does my printer print blank pages?", and "can my dog
# eat grapes?" got "Dog is called Rex." (2026-12-27). A question that asks for what was
# told has no word left beside the thing's name, what was told of it and the words below,
# which only ask. A word left over ("slow", "old", "space") is what the question is about,
# and the store does not know it: the turn goes its own way, with the fact beside it.
_ONLY_ASKS = frozenset("""
what whats which who whos whose where wheres when whens a an the my mine our i im me we us you your is are am was were
be been do does did have has had got get of to in on at from it its that this again still now currently and or so ok
okay hey hi hello um well please thanks quick question one called named name use using used usually prefer preferred
preference like liked favorite favourite want choose chose chosen pick picked set default current usual normal normally
regular main own told tell said say gave give mentioned mention saved save stored store kept keep noted note remember
remembered recall know remind earlier before kind type sort model brand make thing
""".split())
_TOLD_WORD_RE = re.compile(r"[^\W_]+(?:[.-][^\W_]+)*")
_ASKS_OPENLY_RE = re.compile(
    r"\b(?:what|which|who|whose|where|when)(?:['’]?s)?\b|\b(?:remind|tell)\s+me\b|"
    r"\byou\s+(?:still\s+)?(?:know|remember|recall|have)\b|^\W*(?:recall|remember)\b", re.IGNORECASE)
_ASKS_ANOTHER_THING_RE = re.compile(
    r"\b(?:how|why)\b|\b(?:who|what)(?:['’]?s|\s+(?:is|has\s+been))?\s+(?:using|used|uses)\b", re.IGNORECASE)
_ASKS_KINDLY_RE = re.compile(
    r"\b(?:can|could|would|will)\s+you\s+(?=(?:please\s+)?(?:tell|remind|say|recall|remember)\b)", re.IGNORECASE)
_SAYS_A_PLACE_RE = re.compile(
    r"[/~]|\b(?:in|on|at|under|behind|beside|next|near|by|inside|above|below|room|floor|street|road)\b", re.IGNORECASE)
_SAYS_A_TIME_RE = re.compile(
    r"\d|\b(?:january|february|march|april|may|june|july|august|september|october|november|december|"
    r"(?:mon|tues|wednes|thurs|fri|satur|sun)day|noon|midnight|morning|evening|tomorrow|spring|summer|autumn|fall|winter)\b",
    re.IGNORECASE)


def _told_words(text: str) -> set[str]:
    """The words of a text, without a possessive's ending or a plural's."""
    words = _TOLD_WORD_RE.findall(re.sub(r"['’]s\b", "", text.lower()).replace("'", "").replace("’", ""))
    return {w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words}


def asks_for_what_was_told(question: str, facts: "list[tuple[str, str]]") -> bool:
    """Whether a question asks for these (key, value) facts themselves, the ones it names."""
    if not facts or _ASKS_ANOTHER_THING_RE.search(question):
        return False
    question = _ASKS_KINDLY_RE.sub("", question)
    asked = _told_words(re.sub(r"\bright\s+now\b", " ", question, flags=re.IGNORECASE))
    keys = set().union(*(_told_words(key) for key, _ in facts))
    values = set().union(*(_told_words(value) for _, value in facts))
    asking = {w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in _ONLY_ASKS}
    if asked - keys - values - asking - _ONLY_ASKS:
        return False
    if not _ASKS_OPENLY_RE.search(question):
        # "Is my dog called Rex?" is settled by what was told. "Is my wifi on?" is not.
        return bool((asked & values) - keys - asking)
    if re.match(r"\W*(?:\w+\W+){0,2}?where", question, re.IGNORECASE):
        return any(_SAYS_A_PLACE_RE.search(value) or _SAYS_A_PLACE_RE.search(key) for key, value in facts)
    if re.match(r"\W*(?:\w+\W+){0,2}?when", question, re.IGNORECASE):
        return any(_SAYS_A_TIME_RE.search(value) for _, value in facts)
    return True


def _is_anothers_fact(key: str) -> bool:
    """True when the fact held under ``key`` is another owner's: "son's school"."""
    head = key.rfind(" ") + 1
    return (_ANOTHERS_BEFORE_RE.search(key[:head]) is not None
            or _ANOTHERS_AFTER_RE.search(key) is not None)


def _names_as_words(text: str, subject: str) -> bool:
    """True when ``subject`` stands in ``text`` as a word, or as words, and is not
    another owner's there.

    An occurrence counts only where no letter, digit or underscore runs on from
    it at either end: "car" stands in "car insurance", "rental car" and
    "car-park pass" as a word, and does not in "carpet colour" or "carport". A
    subject of several words must appear as that run of words. An edge of the
    subject that is itself not a word character — "/dev/sdb1" begins with one —
    has no word to run on from, so nothing is asked of the text there.

    Containment alone is what made "forget my car" take "carpet colour" too: a
    word is not a substring.

    And the word alone is what made "forget my name" take the dog's: a subject
    names its own owner's fact, so an occurrence that another owner stands
    beside does not count. "forget my dog's name" names that owner itself.
    """
    needle = subject.translate(_ASCII_FOLD)
    if not needle:
        return False
    pattern = re.escape(needle)
    if _WORD_CHAR_RE.match(needle[0]):
        pattern = r"(?<!\w)" + pattern
    if _WORD_CHAR_RE.match(needle[-1]):
        pattern += r"(?!\w)"
    return any(not _ANOTHERS_BEFORE_RE.search(text[:found.start()])
               and not _ANOTHERS_AFTER_RE.match(text[found.end():])
               for found in re.finditer(pattern, text.translate(_ASCII_FOLD)))


def _first_names(names: list[str], most: int) -> str:
    """The first ``most`` of ``names``, and the number of the rest."""
    rest = len(names) - most
    return ", ".join(names[:most]) + (f" and {rest} more" if rest > 0 else "")


def fact_cache_text(key: str, value: str) -> str:
    """The one string a stored fact is known by wherever it is embedded.

    The router builds the ranker's candidate list from this, and the relevance
    index keys its fact-vector cache on it. Both used to spell it out
    separately, which meant a forget could only clear the cache by spelling it a
    third time and hoping all three agreed. One definition makes them agree by
    construction.
    """
    return f"{key}: {value}"


# ── Live relevance indexes ───────────────────────────────────────────────────
#
# A forget removes a fact from the store. The fact's verbatim text is also held
# in RAM by every SessionTurnIndex that has ranked it, because fact vectors are
# cached to avoid re-embedding a fact on every turn. Those indexes belong to
# conversations, not to the store, and neither side holds a reference to the
# other — so before this registry existed there was no path from a forget to
# the copies, and they outlived the forget by the life of the daemon.
#
# The set is weak so an index that IS collected leaves nothing behind. In
# practice an index is not collected while its background worker runs (the
# worker's target is a bound method, which holds it), and that is exactly the
# case this exists for: a conversation the user ended, whose cache they can no
# longer reach and can no longer clear.
#
# Process-wide, deliberately. A daemon serves one user from one store across
# every conversation, so "every live index" is the correct reach. A test process
# holding two stores can have a forget in one drop a cached vector an index of
# the other would have reused; the cost of that is one re-embed, never a wrong
# answer, and erring wide is the right direction for removing something the user
# asked to have removed.
_LIVE_INDEXES: "weakref.WeakSet[SessionTurnIndex]" = weakref.WeakSet()
_LIVE_INDEXES_LOCK = threading.Lock()


def _register_live_index(index: "SessionTurnIndex") -> None:
    """Record an index so a forget can reach the fact vectors it caches."""
    with _LIVE_INDEXES_LOCK:
        _LIVE_INDEXES.add(index)


def _live_indexes() -> list["SessionTurnIndex"]:
    """A snapshot, so an index built or collected mid-sweep cannot disturb it."""
    with _LIVE_INDEXES_LOCK:
        return list(_LIVE_INDEXES)


def forget_fact_vectors(texts) -> int:
    """Drop the cached vectors of named facts from every live index.

    Returns the number of cache entries actually removed, across all indexes —
    the number the turn record reports, so a reader can see that the in-memory
    copies went with the stored rows.
    """
    texts = list(texts)
    if not texts:
        return 0
    return sum(index.forget_facts(texts) for index in _live_indexes())


def forget_all_fact_vectors() -> int:
    """Empty every live index's fact-vector cache.

    For "clear all my memories": no stored fact remains, so no cached fact
    vector is legitimate.
    """
    return sum(index.forget_all_facts() for index in _live_indexes())


def _default_db_path() -> Path:
    """Per-user memory DB under XDG_DATA_HOME (fallback ~/.local/share).

    Memory is per-user state. intergen.service is a USER service hardened
    with ProtectSystem=strict, so the old /var/lib/intergen/data default is
    unwritable at runtime (root-owned + remounted read-only) — and a shared
    /var memory.db would leak one user's stored facts to every other user.
    XDG per-user storage is both the writable AND the security-correct
    location (per-user isolation). Mirrors session_manager / model_manager.
    """
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return base / "intergen" / "memory.db"


@dataclass
class Fact:
    fact_id: str
    key: str
    value: str
    category: str = "general"
    source: str = "explicit"
    confidence: float = 0.95
    created_at: float = 0.0
    updated_at: float = 0.0
    deleted: bool = False


# ── Pattern extraction ──

_REMEMBER_PATTERNS = [
    # "remember that X is Y"
    (r"(?:remember|save|store|note)\s+that\s+(.+?)\s+(?:is|are|was)\s+(.+)",
     lambda m: (m.group(1).strip(), m.group(2).strip())),

    # "remember X as Y"
    (r"(?:remember|save|store)\s+(.+?)\s+as\s+(.+)",
     lambda m: (m.group(1).strip(), m.group(2).strip())),

    # "my X is Y"
    (r"my\s+(.+?)\s+(?:is|are)\s+(.+)",
     lambda m: (m.group(1).strip(), m.group(2).strip())),

    # "X is at Y" / "X is on Y" (system locations)
    (r"(?:the\s+)?(\w+(?:\s+\w+)?)\s+is\s+(?:at|on|in)\s+(\/\S+)",
     lambda m: (m.group(1).strip(), m.group(2).strip())),

    # "I prefer X" / "I like X"
    (r"I\s+(?:prefer|like|use|want)\s+(.+)",
     lambda m: ("preference", m.group(1).strip())),
]

_COMPILED_PATTERNS = [(re.compile(p, re.IGNORECASE), ext) for p, ext in _REMEMBER_PATTERNS]
# "remember X as Y", the one reading of the table that is no sentence.
_KEPT_AS_RE = _COMPILED_PATTERNS[1][0]

# THE PRODUCT'S OWN TRIGGERS of a request to remember: is_remember_request
# reads them at the start of a message, remember_beside after a clause
# boundary too.
_REMEMBER_TRIGGERS = ("remember", "save that", "store that", "note that",
                      "don't forget", "keep in mind")
_TRIGGER_ALT = "|".join(re.escape(t) for t in _REMEMBER_TRIGGERS)
# A clause boundary: a comma, a full stop, a semicolon, a question or an
# exclamation mark before a space, a word that joins two requests, or both.
_JOINING_WORD = r"(?:and\s+then|and\s+also|and|then|also)"
_CLAUSE_BOUNDARY = (rf"(?:\s*[,;.!?]\s+(?:{_JOINING_WORD}\s+)?|"
                    rf"\s+{_JOINING_WORD}\s+)")
_CLAUSE_BOUNDARY_RE = re.compile(_CLAUSE_BOUNDARY, re.IGNORECASE)
# A trigger behind the words a request opens with, at the start of a message or
# behind another request, where a dash parts the two as well.
_OPENED_TRIGGER = rf"(?P<lead>{WORDS_IN_FRONT})(?=(?:{_TRIGGER_ALT})\b)"
_OPENED_TRIGGER_RE = re.compile(_OPENED_TRIGGER, re.IGNORECASE)
_TRIGGER_BEHIND_RE = re.compile(
    rf"(?P<joint>{_CLAUSE_BOUNDARY}|\s+[-–—]+\s+){_OPENED_TRIGGER}",
    re.IGNORECASE)
# No clause that states a fact is longer (facts_stated keeps no longer value).
_LONGEST_CLAUSE = 1000
# "Can you remember ...?": the mark at its end is the request's own.
_ASKED_AS_A_QUESTION_RE = re.compile(
    r"\b(?:can|could|will|would)\s+you\b", re.IGNORECASE)
# Behind "can you": "remember where I parked" may be a question about what is
# kept; "remember to ..." and "remember that ..." ask for a keeping.
_MAY_ASK_WHAT_IS_KEPT_RE = re.compile(
    r"remember\b(?!\s+(?:to|that)\b)", re.IGNORECASE)
# An act on what it only points at: "wipe it", "turn it off", "get rid of them",
# "delete that". A question ("is it"), a clause ("check that nginx runs") and a
# second remember ("note that ...") are none.
_POINTS_AT_RE = re.compile(
    rf"{WORDS_IN_FRONT}(?!(?:{_TRIGGER_ALT}|is|are|am|was|were|does|did|has|have|had|can|"
    r"could|should|would|will|shall|may|might|what|how|which|when|where|who|why|if|"
    r"that|because|but|well|so|now|then|also|and|just|oh)\b)[\w'-]+\s+"
    r"(?:(?:up|down|off|on|out|away|for|at|to|over|into|with|rid\s+of)\s+)?"
    r"(?P<word>it|them|(?:this|that|these|those)(?=\s*(?:$|[.!?,;])|"
    r"\s+(?:too|now|then|please|again|for|off|on|up|down|out|away|back|to|in|into|"
    r"from|with)\b))\b", re.IGNORECASE)
# A question that only closes the request in front of it: "..., ok?".
_CLOSING_TAG_RE = re.compile(
    r"\s*(?:ok(?:ay)?|alright|all\s+right|right|got\s+it|"
    r"(?:can|could|will|would)\s+you)\s*\??\s*", re.IGNORECASE)
# Words behind a remember that ask for nothing but the keeping: "write it down",
# "save it", "don't forget it". "Save it to a file" asks for something else.
_ASKS_FOR_THE_KEEPING_RE = re.compile(
    r"\s*(?:please\s+|(?:can|could|will|would)\s+you\s+(?:please\s+)?)?"
    r"(?:make\s+sure\s+(?:to\s+|(?:that\s+)?you\s+))?"
    r"(?:(?:write|jot|note)\s+(?:it|this|that)\s+down"
    r"|(?:remember|save|store|keep|record|add|put|commit)\s+(?:it|this|that)"
    r"(?:\s+(?:to|in|into)\s+(?:your\s+)?(?:memory|notes))?"
    r"|(?:repeat|read)\s+(?:it|that)\s+back(?:\s+to\s+me)?"
    r"|(?:do|confirm)\s+that"
    r"|(?:don['\u2019]?t|do\s+not|never)\s+forget\s+(?:it|this|that))"
    r"(?:\s+for\s+me)?(?:\s*,?\s*(?:please|thanks|thank\s+you|ok(?:ay)?))?"
    r"\s*[.?!,]*\s*", re.IGNORECASE)
# Words in front of a remember that point at a text behind them. What stands
# there may be words the person was sent and only pasted. "This" points at one
# where it names a text ("check this email"), where the question is what it says
# or whether it is genuine ("what does this mean", "is this a scam"), and where
# nothing follows it ("translate this"). It names a thing of the person's own in
# "show me this log", and a request behind it is theirs too.
_A_TEXT = (r"(?:e-?mails?|mails?|messages?|msgs?|texts?|sms|notes?|letters?|pages?|"
           r"paragraphs?|passages?|articles?|posts?|sentences?|quotes?|excerpts?|snippets?|"
           r"comments?|reply|replies|memos?|newsletters?|announcements?|notices?|invitations?|"
           r"contracts?|invoices?)")
_WORKS_ON_A_TEXT = (r"(?:translat\w*|proof-?read\w*|summari[sz]\w*|rewrit\w*|rephras\w*|"
                    r"paraphras\w*|shorten\w*|spell\w*|grammar|correct\w*|read)")
_POINTS_AT_A_TEXT_RE = re.compile(
    rf"\b(?:this|these)\s+(?:[\w'-]+\s+){{0,2}}?{_A_TEXT}\b"
    r"|\b(?:this|these)\s+(?:means?|says?|looks?|sounds?|seems?|reads?|tells?)\b"
    r"|\b(?:is|are|was|were)\s+(?:this|these)\s+(?:a|an|the|some|really|actually|even|from|about)\b"
    r"|(?<!what )(?<!which )(?<!where )(?<!why )(?<!how )\b(?:is|are|was|were)\s+(?:this|these)\s+[\w'-]+\s*(?:[?]|$)"
    rf"|\b{_WORKS_ON_A_TEXT}\s+(?:this|these)\s+(?:to|into|in|for|from|as|and|or|please|better|nicer|shorter|\w+ly)\b"
    r"|\b(?:this|these)\s*(?:[?]|$)|\bthe\s+(?:following|below)\b", re.IGNORECASE)
_A_COLON_RE = re.compile(r":(?:\s+|$)")
_OF_A_TEXT_RE = re.compile(rf"\b(?:{_A_TEXT}|{_WORKS_ON_A_TEXT}|says?|said|wrote|writes|received|sent)\b", re.IGNORECASE)
_SENTENCE_MARK_RE = re.compile(r"[.!?;]")
# What the opening leaves at a value's end when it takes a closing "thanks"
# off the request: the comma or the "and" that stood in front of it.
_LEFT_BEFORE_A_COURTESY_RE = re.compile(r"(?:\s*,|\s+and)+\s*$", re.IGNORECASE)
# An act and its object, as an imperative says them: "take A screenshot",
# "turn OFF the wifi", "set brightness TO 80". A value's own words behind an
# "and" do not stand so ("reading and lock picking", "fifty and change").
_ACT_AND_OBJECT_RE = re.compile(
    r"\s*[\w'-]+\s+(?:(?:the|an?|my|your|this|that|these|those|it|me|them|on|"
    r"off|up|down)\b|(?:[\w'-]+\s+){1,3}to\s)", re.IGNORECASE)
# A question that opens with a verb and its subject: "am I", "will it". Behind
# an "and" the verb alone goes on with the fact ("is old and was adopted").
_MODAL = r"(?:could|should|would|will|shall|may|might)"
_VERB_AND_SUBJECT_RE = re.compile(
    rf"\s*(?:(?:am|was|were|did|have|has|had|{_MODAL})\s+"
    r"(?:i|you|we|they|he|she|there)|"
    rf"{_MODAL}\s+(?:it|the|my|your|this|that))\b", re.IGNORECASE)
_REQUEST_START: "list[re.Pattern[str]]" = []


def _request_start() -> "re.Pattern[str]":
    """A request of its own at a clause's start, by its first words: the
    splitter's own interrogatives or action verbs (decomposer), or a trigger
    of this list, after an optional please or can you. Built at first use:
    the splitter's module imports modules that import this one."""
    if not _REQUEST_START:
        from intergen.decomposer import _ACTION_VERB_ALT, _INTERROGATIVES
        _REQUEST_START.append(re.compile(
            r"\s*(?:please\s+|(?:can|could|would|will)\s+you\s+)?"
            rf"(?:{_INTERROGATIVES}|{_ACTION_VERB_ALT}|{_TRIGGER_ALT})\b",
            re.IGNORECASE))
    return _REQUEST_START[0]


def _points_at_a_text(words: str, carried: "Callable[[str], bool] | None") -> bool:
    """Whether the words in front of a remember point at a text behind them
    (_POINTS_AT_A_TEXT_RE). So does a colon, unless what it opens is a request
    of the person's own ("check this: is sshd running?") or one word, a file's
    name. "Translate this: is the server running?" and "a mail says: ..." open
    a text."""
    opened = _A_COLON_RE.split(words, maxsplit=1)
    if len(opened) == 2:
        if _OF_A_TEXT_RE.search(opened[0]) or not (
                len(opened[1].split()) < 2 or _goes_on_as_a_request(opened[1], carried)):
            return True
        words = opened[1]
    return _POINTS_AT_A_TEXT_RE.search(words) is not None


def _asks_for_an_act(words: str) -> bool:
    """Whether ``words`` open with an act the act reader knows
    (request_asked.asks_for_an_act), read up to their first mark."""
    from intergen.request_asked import asks_for_an_act
    return asks_for_an_act(re.split(r"[.?!;:,]", words, maxsplit=1)[0])


def _goes_on_as_a_request(
        words: str, carried: "Callable[[str], bool] | None") -> bool:
    """Whether the words behind a boundary inside a request to remember are a
    request of their own, and no part of the fact's value: the first words of
    one (_request_start), a question by its verb and subject, a whole forget,
    or an act with its object that the act reader knows or that ``carried``
    says the router would carry out."""
    return bool(
        _request_start().match(words) or _VERB_AND_SUBJECT_RE.match(words)
        or MemoryManager.is_forget_request(words)
        not in (None, _FORGET_DECLINED)
        or (_ACT_AND_OBJECT_RE.match(words)
            and (_asks_for_an_act(words)
                 or (carried is not None and carried(words)))))


class PointsAt(str):
    """The request beside a remember, where what stands behind the remember acts
    on something it only points at (_POINTS_AT_RE). Asked alone it has lost what
    that is. ``word`` is the word that points."""

    def __new__(cls, request: str, word: str) -> "PointsAt":
        made = super().__new__(cls, request)
        made.word = word
        return made


def _on_one_line(message: str) -> str:
    """The message on one line. A line break ends what stands in front of it:
    a line without a closing mark gets its full stop."""
    lines = [line for line in map(" ".join, map(str.split, message.splitlines()))
             if line]
    return " ".join([line if line[-1] in ",;:.!?" else line + "."
                     for line in lines[:-1]] + lines[-1:])


def _ends_as_a_question(text: str, upto: int) -> bool:
    """Whether the words of ``text`` that end at ``upto`` close with a question
    mark, as the last of them does or the boundary behind them."""
    marks = (text[upto:upto + 2] if upto < len(text)
             else text[len(text.rstrip(".!?")):])
    return "?" in marks


def _end_of_the_clause(text: str, carried: "Callable[[str], bool] | None"
                       ) -> "tuple[int, int, bool] | None":
    """Where a request to remember that opens ``text`` ends: the start of the
    first boundary that a request of its own follows, and where that request
    starts; or a closing thanks, "ok?" or "write it down" (then True: nothing
    else is asked behind it). None where it runs to the end of ``text``.

    Behind a sentence's mark the words that only open the next one are set
    aside ("Also, what's my ip?"), and any question is a request of its own.
    Behind a comma or an "and" a question is one from three words on: a value
    may end so ("is old and has fleas"), never with a question mark."""
    joints = list(_CLAUSE_BOUNDARY_RE.finditer(text))
    for at, joint in enumerate(joints):
        start, end = joint.span()
        if start > _LONGEST_CLAUSE:
            break
        if (len(text) - end < 100
                and (MemoryManager.is_gratitude_or_closure(text[end:])
                     or _ASKS_FOR_THE_KEEPING_RE.fullmatch(text[end:]))):
            return start, end, True
        behind = joints[at + 1] if at + 1 < len(joints) else None
        upto = behind.start() if behind else len(text)
        if (_ends_as_a_question(text, upto)
                and _CLOSING_TAG_RE.fullmatch(text[end:upto])):
            return start, behind.end() if behind else upto, behind is None
        sentence = any(mark in joint[0] for mark in ".!?;")
        if sentence:
            end = opening_ends(text, end)
            if not _WORD_CHAR_RE.search(text, end):
                return start, end, True
            upto = next((j.start() for j in joints[at + 1:] if j.start() >= end),
                        len(text))
        words = text[end:upto]
        if _goes_on_as_a_request(words, carried) or (
                (sentence or len(words.split()) > 2)
                and _ends_as_a_question(text, upto)):
            return start, end, False
    return None

# Transparency patterns
_TRANSPARENCY_PATTERNS = [
    re.compile(p, re.IGNORECASE) for p in [
        r"what do you (?:know|remember) about me",
        r"what have you (?:learned|stored|saved|remembered)",
        r"show (?:me )?(?:my |your )?(?:memories|facts|knowledge)",
        r"what do you have on me",
        r"list (?:my |your )?(?:memories|facts)",
        # "show me everything you remember" / "tell me all you know" / "list all
        # you've stored": a dump-everything request whose object is the verb
        # (know/remember/stored), not the noun (memories/facts) the earlier
        # patterns require. High-precision: needs all|everything → you → a
        # knowledge verb, the transparency shape ("everything YOU REMEMBER").
        r"\b(?:everything|all)\b.{0,15}\byou(?:'ve| have)?\b.{0,12}"
        r"\b(?:know|remember|stored|saved|learned|got on me)\b",
        r"what (?:all )?do you (?:know|remember)\b",
        # The whole request alone: "do you remember me when I was at school" and
        # "list what you remember of the film" ask for something else.
        r"^\s*(?:what (?:have i (?:told|asked)|did i (?:tell|ask)) you to remember"
        r"|(?:please )?(?:list|show me|tell me) what you(?:'ve| have)? remember(?:ed)?"
        r"|do you (?:still )?remember (?:me|anything about me)"
        r"|what(?:'s| is| do you have) in your memory)\s*[?.!]*\s*$",
    ]
]

# HOW ITS MEMORY WORKS. "Will you remember this tomorrow" was taken as a request
# to remember, "do you forget everything when I close this" as one to forget, and
# the rest reached the model, which said that nothing is kept from one
# conversation to the next. The whole request is read: one named thing ("will you
# remember my car") is another question.
_WHAT_WAS_SAID = (
    r"(?:me|this|that|it|(?:any|all) of (?:this|it|that)|everything|anything|things"
    r"|(?:this|our|the) (?:conversation|chat|talk|session)s?"
    r"|(?:what|everything|anything) (?:i|we)(?: have|['’]ve)? (?:just )?(?:said?|say|told|tell|talked? about|discuss(?:ed)?|typed?|wrote|write)"
    r"(?: you)?(?: today| here| now)?)")
_LATER_ON = (
    r"(?:tomorrow|later(?: on)?|(?:for )?next time|next week|another day|in the future|from now on"
    r"|(?:the next time|when|once|if|after) (?:i|we) [\w'’ -]{2,40}|after (?:a |the )?(?:restart|reboot)"
    r"|between (?:our |my |different )?(?:conversations|chats|sessions))")
_HOW_IT_REMEMBERS_RE = re.compile(
    r"\s*(?:(?:so|and|but|hey|hi|hello|ok|okay|well)\b[\s,.!]*)*(?:"
    r"(?:(?:if|when|once|after) i [\w'’ -]{2,40}, ?)?(?:(?:will|would) you|are you going to) (?:still |always |even )?"
    rf"(?:(?:remember|recall|keep) {_WHAT_WAS_SAID}(?: {_LATER_ON})?"
    # "Would you forget everything?" alone may ask for it to be done.
    rf"|(?:forget|lose) (?:(?!everything|anything|things){_WHAT_WAS_SAID}(?: {_LATER_ON})?|{_WHAT_WAS_SAID} {_LATER_ON}))"
    rf"|(?:do|can|could) you (?:still |always |even )?(?:remember|recall|keep) {_WHAT_WAS_SAID} {_LATER_ON}"
    rf"|do you (?:always )?(?:forget|lose) (?:your memory|{_WHAT_WAS_SAID})(?: {_LATER_ON})?"
    r"|do you (?:have|keep) (?:a |any )?memor(?:y|ies) (?:between|across|of) (?:our |my |different |past )?(?:conversations|chats|sessions|talks)"
    r"|do you learn from (?:me|us|our (?:conversations|chats|talks)|what i (?:say|tell you|type))"
    r"|how long (?:do|can|will) you remember(?: (?:things|this|it|me|what i (?:say|tell you)))?"
    r"|how does your memory work|how do you remember(?: things)?"
    r"|(?:can|could) (?:you remember (?:something|things) for me|(?:i|we) (?:make|have|get) you (?:to )?remember (?:something|things))"
    r"|how (?:do|can) i (?:make|have|get) you (?:to )?(?:remember|forget) (?:something|things)"
    r")\s*[?.!]*\s*", re.IGNORECASE)

# "Do you have a memory?" asks whether what the assistant is told is kept, and
# the store is the one place that knows. Left to the model it was told that
# nothing is kept from one conversation to the next, on a machine whose store
# keeps facts. The whole request is read, by its shape: a memory leak, a memory
# stick, this computer's memory and one named fact are other questions.
_KEEPS_A_MEMORY_RE = re.compile(
    r"\s*(?:(?:so|and|but|hey|hi|hello|ok|okay|well)\b[\s,.!]*)*"
    r"(?:(?:(?:do|can|could|will|would)\s+you|are\s+you\s+able\s+to)\s+"
    r"(?:(?:actually|really|even|ever|still|always)\s+)?"
    r"(?:have\s+(?:a|your\s+own)\s+"
    r"(?:(?:long[- ]?term|persistent|permanent|lasting|real|good)\s+)?memory"
    r"|have\s+(?:long[- ]?term|persistent|permanent|lasting)\s+memory"
    r"|(?:have|keep)\s+(?:(?:a|any)\s+)?memor(?:y|ies)\s+of\s+"
    r"(?:me|(?:what|the\s+things|anything|everything)\s+i\s+(?:say|said|tell\s+you|told\s+you))"
    r"|(?:remember|keep|save|store)\s+(?:things|facts|"
    r"(?:what|(?:the\s+)?things|anything|everything)\s+i\s+(?:say|tell\s+you|told\s+you)))"
    r"|is\s+your\s+memory\s+(?:long[- ]?term|persistent|permanent|lasting))"
    # From one conversation to the next, or later: a time or a conversation is
    # named. "From my boss" and "between us" ask for a secret to be kept.
    r"(?:\s+(?:between|across|after)\s+"
    r"(?:(?:my|our|the|this|a|each|different|separate|all|two|i)\s+)*"
    r"(?:sessions?|chats?|conversations?|days|restart(?:s|ing)?|reboot(?:s|ing)?)"
    r"|\s+after\s+i\s+(?:close|restart|reboot|quit|exit|log\s+out|shut\s+down|turn\s+off)"
    r"(?:\s+[\w'-]+){0,3}"
    r"|\s+from\s+(?:one\s+(?:session|chat|conversation|day)\s+to\s+(?:the\s+next|another)"
    r"|last\s+(?:time|week|month|session|chat|conversation)|yesterday|before|earlier)"
    r"|\s+later|\s+at\s+all)?\s*[?.!]*\s*",
    re.IGNORECASE)

# Forget patterns
#
# Each verb starts at a word boundary, and the reset pattern's noun ends at one.
# The patterns are applied with ``re.search``, anywhere in a sentence, and
# without the anchors a verb or noun inside a longer word was a match: "tell me
# some nuclear facts" and "I have unclear memories" read as "clear facts" and
# "clear memories" and cleared every stored fact, "clear factsheets" did the
# same through "facts", and "undelete the memory about my car" deleted the car.
# A word is not a substring.
#
# Two of the patterns are named because ``is_forget_request`` reads more of the
# request around them than their own match: the request "don't remember X" is a
# forget only as an imperative, and the reset decides from the whole request.
_DONT_REMEMBER_RE = re.compile(
    r"\b(?:don't remember|do not remember|stop remembering) (.+)", re.IGNORECASE)

# EVERY ORDINARY WAY OF ASKING FOR ALL OF IT TO GO IS THE RESET.
#
# WHY THIS EXISTS. The reset knew one wording, "clear all my memories". Every
# other was read as the name of ONE thing, or by another route: "forget
# everything" was answered "I don't have any memories about 'everything'." while
# every fact stayed stored, "delete my memories" was read as removing a package
# named memories, and "wipe your memory" was sent to the Settings application.
#
# The phrase is a verb that removes and a name for ALL of what is kept: my or
# your memories or facts, your memory, everything you know (remember, stored,
# have) about me, everything about me. "Everything" alone names it only behind
# "forget": behind another verb ("delete everything") it can mean the person's
# files. "Everything you know" with no "about me" is the phrase too, so that a
# subject behind it ("about my car") is read as a reset's subject is.
#
# A WORDING THAT LIMITS IT NEVER CLEARS IT, because a clear cannot be undone.
# The rules below read the whole request around the phrase: one subject behind
# it makes the request that subject's forget, and anything else behind it ("I
# just said", "except my car", "from last week") is declined and said.
_REMOVING = r"(?:clear|delete|erase|wipe|remove|forget|reset|purge|get\s+rid\s+of)"
_YOU_KEEP = (r"you(?:['\u2019]ve|\s+have)?\s+(?:know|remember|remembered|stored|"
             r"saved|kept|learned|learnt)")
_YOU_HAVE = r"you(?:['\u2019]ve|\s+have)(?:\s+got)?"
_KEPT_FACTS = r"(?:all\s+)?(?:of\s+)?(?:the\s+)?(?:facts|memories|information|info|data)"
_RESET_RE = re.compile(
    r"\b(?:clear\s+(?:all\s+)?(?:my\s+)?(?:memories|facts)"
    rf"|{_REMOVING}\s+(?:"
    r"(?:all\s+)?(?:of\s+)?(?:my|your)\s+(?:memories|facts)(?:\s+(?:of|about)\s+me)?"
    r"|all\s+(?:the\s+)?memories"
    r"|your\s+memory(?:\s+(?:of|about)\s+me)?"
    rf"|(?:everything|all|what|whatever|{_KEPT_FACTS})\s+(?:that\s+)?"
    rf"(?:{_YOU_KEEP}|{_YOU_HAVE})\s+(?:about|on)\s+me"
    r"|(?:everything|all)\s+about\s+me"
    rf"|(?:everything|all)\s+(?:that\s+)?{_YOU_KEEP})"
    r"|forget\s+everything)\b",
    re.IGNORECASE)

# "Clear my memory" names two things: what the assistant remembers about the
# person, and this computer's memory (RAM). It is never done on a guess. Only
# the whole request reads so; "how do i clear my memory" is a question about the
# computer and keeps its own answer.
_MY_MEMORY_RE = re.compile(
    r"\b(?:clear|delete|erase|wipe|reset|purge|empty)\s+my\s+memory\b", re.IGNORECASE)

# "Will you forget everything about me?" can ask whether it will be lost. A clear
# cannot be undone, so the question is answered with how to ask for the clear;
# with a "please" it is a request.
_WILL_YOU_FORGET_RE = re.compile(r"\b(?:will|would)\s+you\s+forget\b", re.IGNORECASE)

# A REMOVAL FROM WHAT IS KEPT IS A FORGET, whatever verb removes.
#
# WHY THIS EXISTS. "remove my car from your memory" and "remove what you know
# about my car" name the thing behind a verb no pattern below knows, so each was
# read as removing a package, named car or named what, and the fact stayed. They
# are read as "forget my car" and "forget what you know about my car", with every
# rule of a forget: everything from your memory is the reset, and a second
# request or a negation is read as it is behind "forget". Only "your memory" at
# the end of its clause says so: "your memory card" is another thing, and
# "memory" alone can be the computer's.
_FROM_YOUR_MEMORY_RE = re.compile(
    r"\sfrom\s+your\s+(?:memory|memories)(?=\s*(?:$|[.,;:!?&]|"
    r"(?:and|or|then|please|thanks|thank\s+you|now|about|except|but)\b))",
    re.IGNORECASE)
_REMOVING_RE = re.compile(rf"\b{_REMOVING}(?=\s)", re.IGNORECASE)
_REMOVING_WHAT_YOU_KEEP_RE = re.compile(
    rf"\b{_REMOVING}(?=\s+(?:what|whatever|anything|all|everything)\s+(?:that\s+)?"
    rf"(?:i(?:['\u2019]ve|\s+have)?\s+(?:told|said\s+to)\s+you|{_YOU_KEEP})"
    r"\s+about\s)", re.IGNORECASE)


def _said_as_a_forget(message: str) -> str:
    """``message`` with a removal from what is kept said as the forget it asks
    for; ``message`` itself when it holds none."""
    kept = _FROM_YOUR_MEMORY_RE.search(message)
    verb = _REMOVING_RE.search(message, 0, kept.start()) if kept else None
    if verb:
        return (f"{message[:verb.start()]}forget{message[verb.end():kept.start()]}"
                f"{message[kept.end():]}")
    return _REMOVING_WHAT_YOU_KEEP_RE.sub("forget", message, count=1)


# "Delete everything you saved" can also mean the files the assistant wrote for
# the person. Without "about me" it is said and not done.
_SAVED_WORDS = ("stored", "saved", "kept")

# The reset is read first: "forget everything" is the reset, never a forget of a
# thing named everything.
_FORGET_PATTERNS = [_RESET_RE] + [
    re.compile(p, re.IGNORECASE) for p in [
        r"\bforget (?:about |that )?(.+)",
        r"\bdelete (?:the )?(?:fact|memory) (?:about |for )?(.+)",
        r"\bremove (?:the )?(?:fact|memory) (?:about |for )?(.+)",
    ]
] + [_DONT_REMEMBER_RE]

# What ``is_forget_request`` answers for a forget request it will not carry out:
# one that carries the reset phrase and is more than the reset, or one whose
# subject names nothing. Nothing is forgotten or cleared, and the reply says so.
_FORGET_DECLINED = "__DECLINED__"


class _ForgetDeclined(str):
    """The declined verdict for a named forget whose request asks for more than
    the forget: a clause beside it, or a second subject joined to the first.

    It IS the declined verdict: it compares equal to ``_FORGET_DECLINED``, so
    every reader of the verdict reads a decline and nothing is forgotten. It
    also carries what the request named, so the reply can say what was not
    done: ``subjects``, the things it named to forget, and ``beside``, the rest
    of the request beside the forget ("" when there is none): the clause in
    front of it and the request behind a sentence's end inside its subject, as
    the parser reads them, or the clauses the route read behind it from the
    decomposer's split.
    """

    subjects: tuple
    beside: str
    two_meanings: bool

    def __new__(cls, subjects=(), beside: str = "",
                two_meanings: bool = False) -> "_ForgetDeclined":
        verdict = super().__new__(cls, _FORGET_DECLINED)
        verdict.subjects = tuple(subjects)
        verdict.beside = beside
        # "clear my memory": the assistant's memories, or the computer's memory.
        verdict.two_meanings = two_meanings
        return verdict

# The request's closing marks and closing courtesy: not part of the subject they
# end, and all that may follow the reset phrase's noun.
#
# WHY THIS EXISTS. A pattern's capture runs to the end of the sentence, so
# "forget my car." captured "my car." with its full stop, and "forget my car,
# please" captured "my car, please". No stored fact carries either as words, so
# nothing was forgotten and the reply told the person there was no such memory.
# A subject ends where the request's closing marks and courtesy begin.
_CLOSING_MARKS = ".!?,;:"
_CLOSING_COURTESY = ("please", "thanks", "thank you")
# What closes a request to forget ONE thing beside the courtesy: the words a
# bare reply may close with (_POLITE_TAIL), and how far or how soon it is to
# go. "forget my car then" captured "my car then", which no fact holds: nothing
# was forgotten, and the reply denied a memory the store kept. The reset is
# read by the courtesy alone: a clear cannot be undone.
_CLOSES_A_FORGET = _CLOSING_COURTESY + (
    "now", "already", "anyway", "sure", "ok", "okay", "then", "for me", "pls",
    "plz", "thx", "for now", "right now", "immediately", "asap", "again", "too",
    "as well", "at all", "anymore", "any more", "completely", "permanently",
    "entirely", "totally", "altogether", "forever", "for good",
    "will you", "would you", "can you", "could you")

# The words that name nothing on their own: articles, possessives,
# demonstratives and personal pronouns.
#
# WHY THIS EXISTS. A subject is matched against the store as a word or words,
# so "forget that", "forget it" and "forget my" took every fact holding "that",
# "it" or "my" (and "your", the perspective form of "my"), and "forget please"
# took the fact whose value ended "please". None of them names a fact. A subject
# made only of these words, or of nothing at all, names nothing.
_NAMES_NOTHING = frozenset((
    "a an the "
    "my your our his her their its mine yours ours hers theirs "
    "this that these those "
    "i me you he him she it we us they them "
    "myself yourself himself herself itself ourselves yourselves themselves"
).split())

# A subject named behind the reset phrase's noun, "clear all my facts ABOUT MY
# CAR", or in front of the phrase, "ABOUT MY CAR, clear all my facts".
#
# WHY THIS EXISTS. The reset pattern matched "clear all my facts" and the rest
# of the request was never read, so a request naming one subject cleared every
# stored fact and the reply said all of the person's memories were cleared. A
# reset phrase qualified by a subject is a forget of that subject, never a
# reset. Only words that say nothing but "the subject is" qualify: "on", "of"
# and "for" also name a place, a time or a courtesy ("on this machine", "for
# good", "for me"), so a request that uses them is not carried out at all.
# What the person said of it may stand between ("everything I told you about my
# car"); "just" may not, because it limits the request to what was said just now.
_RESET_SUBJECT_RE = re.compile(
    r"(?:\s+(?:that\s+)?i(?:['\u2019]ve|\s+have)?\s+(?:told|said\s+to)\s+you)?"
    r"\s+(?:about|regarding|concerning|related to|relating to|to do with|"
    r"involving|mentioning|that mention)\s+(\S.*)$",
    re.IGNORECASE,
)

# What may stand in front of "don't remember", or of the reset phrase, for the
# request to be one made to the assistant: nothing, or a lead such as "please"
# or "can you".
#
# WHY THIS EXISTS. The pattern is searched anywhere in the sentence, so it found
# "don't remember my password hint" inside "I don't remember my password hint",
# a sentence about the person not remembering, and the hint was deleted. A
# sentence that says someone does not remember something asks for nothing; the
# verb asks for a forget only as an imperative. The reset phrase is read the
# same way, and from both ends: "clear all my facts except my car" and "clear
# all my memories and start over" each cleared every stored fact.
_LEAD = (r"[\s,.;:!?-]*(?:(?:please|ok|okay|and|also|so|just|now|then|hey|oh|"
         r"well|actually|(?:can|could|would|will)\s+you)\b[\s,.;:!?-]*)*")
_IMPERATIVE_LEAD_RE = re.compile(_LEAD, re.IGNORECASE)

# What may stand in front of a NAMED forget: a lead (the words of _LEAD), the
# assistant's name said to it, and the plain frames a person asks with ("I want
# you to", "go ahead and"). Anything else in front of the verb is more than the
# forget. Read word by word, never by one pattern: a pattern of optional
# repeated groups backtracks without bound on a long run of separators.
_LEAD_WORDS = frozenset(
    "please ok okay and also so just now then hey oh well actually".split())
_ASKING_VERBS = frozenset("can could would will".split())
_REQUEST_FRAMES = (
    ("i", "want", "you", "to"), ("i", "need", "you", "to"),
    ("i'd", "like", "you", "to"), ("i\u2019d", "like", "you", "to"),
    ("i", "would", "like", "you", "to"), ("go", "ahead", "and"),
    ("you", "can"), ("you", "may"), ("you", "should"),
)
_FRONT_WORD_RE = re.compile(r"[^\s,.;:!?-]+")

# What joins a second subject to the first inside a named forget's subject:
# "forget my car and my editor" names two things.
_SUBJECT_JOINER_RE = re.compile(
    r"[,;&]|\b(?:and|or|plus|as\s+well\s+as|along\s+with)\b", re.IGNORECASE)

# The joining words a clause in front of the forget ends with: "tell me a joke
# AND forget my car".
_FRONT_JOINERS = ("and", "then", "also", "so", "now", "please", "just")


def _only_a_request_frame(front: str) -> bool:
    """True when ``front`` holds nothing but leads, the assistant's name and
    one plain request frame: the forget behind it is the whole request."""
    words = _FRONT_WORD_RE.findall(front.lower())
    i = 0

    def past_leads(i: int) -> int:
        while i < len(words):
            if words[i] in _LEAD_WORDS:
                i += 1
            elif (words[i] in _ASKING_VERBS and i + 1 < len(words)
                  and words[i + 1] == "you"):
                i += 2
            else:
                break
        return i

    i = past_leads(i)
    if i < len(words) and words[i] == "intergen":
        i = past_leads(i + 1)
    for frame in _REQUEST_FRAMES:
        if tuple(words[i:i + len(frame)]) == frame:
            i = past_leads(i + len(frame))
            break
    return i == len(words)


def _clause_in_front(front: str) -> str:
    """The clause that stood in front of a forget, without the separators and
    joining words it ended with ("tell me a joke and " -> "tell me a joke").
    Plain string tests in a loop, as in _closing_removed."""
    end = len(front)
    while True:
        last = end
        while end and (front[end - 1].isspace() or front[end - 1] in _CLOSING_MARKS
                       or front[end - 1] == "-"):
            end -= 1
        for word in _FRONT_JOINERS:
            start = end - len(word)
            if (start >= 0 and front[start:end].lower() == word
                    and (start == 0 or not _WORD_CHAR_RE.match(front[start - 1]))):
                end = start
                break
        if end == last:
            return front[:end].strip()
_LEADING_SUBJECT_RE = re.compile(
    _LEAD + r"(?:about|regarding|concerning|as for|as to)\s([^,;:]+)[,;:]" + _LEAD,
    re.IGNORECASE,
)


def _closing_removed(text: str, words: tuple = _CLOSING_COURTESY) -> str:
    """``text`` without the closing marks and closing ``words`` it ends with.

    Plain string tests in a loop rather than a pattern: a regular expression
    that strips a repeated tail backtracks without bound on a long run of
    separators."""
    end = len(text)
    while True:
        last = end
        while end and (text[end - 1].isspace() or text[end - 1] in _CLOSING_MARKS):
            end -= 1
        for word in words:
            start = end - len(word)
            if (start >= 0 and text[start:end].lower() == word
                    and (start == 0 or not _WORD_CHAR_RE.match(text[start - 1]))):
                end = start
                break
        if end == last:
            return text[:end]


# A sentence's end inside a captured subject: a full stop, a question mark, an
# exclamation mark or an ellipsis, then a space and more words.
#
# WHY THIS EXISTS. A pattern's capture runs to the end of the message, so
# "forget my car. what's my ip" captured "my car. what's my ip" as ONE subject:
# the verdict said the request was the forget alone, so the hold for a forget
# joined to a request could not see the second request; an entry above the
# memory entry answered it with the forget dropped, or the memory entry answered
# that no memory matched "my car. what's my ip" while the car stayed stored. The
# reset phrase's subject was read the same way ("clear all my facts about my
# car. what's my ip"). A subject ends at a sentence's end, and the words behind
# it are a second request: the request is more than the forget, and the verdict
# is the declined one, naming the subject in front of the end and the request
# behind it.
#
# NEVER A TRUNCATED SUBJECT. A full stop also ends a title ("dr. smith"), an
# initial ("j. smith") and dotted letters ("9 a.m. meeting"), where cutting the
# subject would forget part of what it names. A single full stop behind one of
# those ends no sentence. Any other is read as a sentence's end, and a subject
# read as cut there is DECLINED, never forgotten in part: a full stop read wrong
# costs the person a reply asking for the forget on its own, never a fact. A
# full stop inside a word (an address, a version, a decimal) has no space behind
# it and is no sentence's end.
_SENTENCE_END_MARKS = ".?!\u2026"
# A fact said in its own words: its name, "is", and its value.
_STATED_FACT_RE = re.compile(r"(\S.*?)\s+(?:is|are|was|were)\s+(\S.*)", re.IGNORECASE)
_TITLE_WORDS = frozenset("mr mrs ms mx dr prof rev fr sr jr st".split())
_DOTTED_LETTERS_RE = re.compile(r"(?:[^\W\d_]\.)+[^\W\d_]")


# "What I told you about my car" names the car: the words in front say only that
# it was told, kept or known. "just" is not among them: it limits the request.
_TOLD_ABOUT_RE = re.compile(
    r"(?:what|whatever|anything|all|everything|the\s+things?)\s+(?:that\s+)?"
    rf"(?:i(?:['\u2019]ve|\s+have)?\s+(?:told|said\s+to)\s+you|{_YOU_KEEP})\s+about\s+",
    re.IGNORECASE)


def _subject_alone(text: str) -> str:
    """A forget's subject without what closes the request (_CLOSES_A_FORGET);
    where nothing but such words stands there, without its courtesy alone."""
    return _closing_removed(text, _CLOSES_A_FORGET) or _closing_removed(text)


def _named_subject(text: str) -> str | None:
    """The subject a pattern captured, without the request's closing marks and
    words; None when what is left names nothing.

    A capture that runs on past a sentence's end, or joins a second subject to
    the first, is more than the forget: the answer is then the declined verdict,
    naming each subject (in front of the end; nothing when it names nothing)
    and, beside it, the request behind the end. Every reading of a subject comes
    here, so the rules hold wherever a subject is read. The end is found in one
    pass of plain string tests, as in _closing_removed."""
    def joined(words: str) -> list:
        """The subjects ``words`` joins, each stripped; ``words`` alone when it
        carries the reset phrase, which its readers decline as more than the
        reset (the phrase is a request, not a thing to forget)."""
        if _RESET_RE.search(words):
            return [words]
        return [part.strip() for part in _SUBJECT_JOINER_RE.split(words)
                if part.strip()] or [words]

    subject = _subject_alone(text.strip())
    told = _TOLD_ABOUT_RE.match(subject)
    if told is not None:
        subject = subject[told.end():]
    # The sentinels are answers, not subjects: "forget __ALL__" captured the
    # reset's own sentinel, and every stored fact was cleared.
    if subject in ("__ALL__", _FORGET_DECLINED):
        return None
    i, n = 0, len(subject)
    while i < n:
        if subject[i] not in _SENTENCE_END_MARKS:
            i += 1
            continue
        start = i
        while i < n and subject[i] in _SENTENCE_END_MARKS:
            i += 1
        behind = i
        while behind < n and subject[behind].isspace():
            behind += 1
        if behind == i or behind == n or not _WORD_CHAR_RE.match(subject[behind]):
            continue
        if subject[start:i] == ".":
            w = start
            while w and not subject[w - 1].isspace():
                w -= 1
            word = subject[w:start].lstrip("(\"'\u201c\u2018")
            if ((len(word) == 1 and word.isalpha()) or word.lower() in _TITLE_WORDS
                    or _DOTTED_LETTERS_RE.fullmatch(word)):
                continue
        head = _subject_alone(subject[:start].strip())
        names = head not in ("__ALL__", _FORGET_DECLINED) and not all(
            word in _NAMES_NOTHING for word in re.findall(r"\w+", head.lower()))
        return _ForgetDeclined(joined(head) if names else (), subject[behind:])
    if all(word in _NAMES_NOTHING for word in re.findall(r"\w+", subject.lower())):
        return None
    # A SUBJECT JOINED TO A SECOND NAMES TWO THINGS. "forget my car and my
    # editor" was once one subject, answered that no such memory existed, and
    # the reset phrase's subject was read the same way after the named one was
    # not: "clear all my facts about my car and my bike" was answered "I don't
    # have any memories about 'my car and my bike'." while both facts stayed
    # stored. Each subject is named in the declined verdict, wherever it is read.
    subjects = joined(subject)
    if len(subjects) > 1:
        return _ForgetDeclined(subjects)
    return subject

# A negation anywhere in front of a delete verb.
#
# WHY THIS EXISTS. The forget patterns above are applied with ``re.search``, so
# they match anywhere in a sentence, and the first of them matches the four
# words "forget my keyboard layout" inside "DON'T forget my keyboard layout".
# Without this guard that sentence deleted the very fact the user asked to
# keep — measured on the tree: both stored rows marked deleted and the reply
# "Done. I've forgotten 2 things about 'my keyboard layout'."
#
# It is searched for in the whole of the text BEFORE a pattern's match. It was
# once anchored to the end of that text, asking only whether the verb itself
# was negated, and "I never want you to clear all my facts" cleared every stored
# fact: the negation stood a few words further back than the anchor read. A
# request with a negation anywhere in front of its verb is not carried out. That
# leaves "don't remember X" — whose own pattern starts AT the negation, with
# nothing before it — working as the delete request it is.
_NEGATION_RE = re.compile(
    r"\b(?:not|never|cannot|no\s+need\s+to|\w+n['\u2019]t|"
    r"dont|doesnt|didnt|wont|wouldnt|cant|couldnt|shouldnt|mustnt|isnt|arent)\b",
    re.IGNORECASE,
)

# "don't forget X" / "never forget X" — a request to KEEP something, wherever it
# sits in the sentence. ``is_remember_request`` matches its triggers at the START
# of the message, which misses "please don't forget that ..."; this catches the
# same intent anywhere.
_NEGATED_FORGET_RE = re.compile(
    r"\b(?:don['\u2019]?t|do\s+not|never|didn['\u2019]?t|won['\u2019]?t|"
    r"can['\u2019]?t|cannot|shouldn['\u2019]?t|mustn['\u2019]?t|must\s+not|"
    r"no\s+need\s+to)"
    r"(?:\s+(?:ever|you|please|just|also|still|again))*\s+forget\b",
    re.IGNORECASE,
)

# ── Bare-declarative classification (no explicit "remember" trigger) ──
#
# A user can state a fact about themselves ("my editor is vim") or report a
# problem ("my screen is too bright") without ever saying "remember". The
# router never stores either silently — the user owns memory — but it can
# acknowledge and offer the right next step (store the preference / look into
# the complaint). These deterministic, high-precision signals decide WHICH:
# anything that is not clearly one or the other returns None so the caller
# falls through to the existing routing unchanged.

# "my X is Y" where Y reports a problem, not a stable value.
_COMPLAINT_TOKENS = frozenset([
    "slow", "broken", "frozen", "stuck", "laggy", "crashing", "crashed",
    "dead", "unresponsive", "overheating", "glitchy", "buggy", "lagging",
    "freezing", "failing", "failed", "hanging", "hangs", "noisy",
])
_COMPLAINT_PHRASES = (
    "not working", "won't ", "wont ", "won't.", "acting up", "out of",
    "keeps crashing", "keeps freezing", "keeps restarting", "too ",
)

_PREF_VERB_RE = re.compile(r"\bi\s+(?:prefer|like|use|want)\s+(.+)", re.IGNORECASE)
_MY_X_IS_Y_RE = re.compile(r"\bmy\s+(.+?)\s+(?:is|are)\s+(.+)", re.IGNORECASE)
# M7 leg 3: an imperative ADDRESSED TO THE ASSISTANT ("I want YOU to run it", "I
# want you- InterGen- to run the script") is a command, not a stored preference —
# the "want" verb captured it and the memory offer stole the turn twice (2026-07-08
# finding 2). The exclusion fires when the value after the preference verb is
# "you … to <verb>" (the assistant told to DO something): the object is the
# assistant, not a fact about the user. A genuine preference ("I want dark mode",
# "I prefer vim") does not begin by directing "you".
_IMPERATIVE_TO_ASSISTANT_RE = re.compile(
    r"^\s*you\b[\s\w,'’.-]*?\bto\s+\w+", re.IGNORECASE)

# An INTERROGATIVE turn — the user is ASKING, not stating. Measured defect: the
# preference verb in _PREF_VERB_RE matches just as happily inside a question as
# inside a statement, so "which shell do I use again?" was read as the
# declarative preference "I use <again?>" and the assistant offered to remember
# the literal word "again?" as the user's shell. Every recall question of that
# shape ("what do I use for editing again?", "remind me which shell I use
# again?") lost its answer the same way: the route to memory was RIGHT — the
# question is about a stored fact — but the parse turned a question into a
# statement, and what got stored was the tail of the sentence.
#
# Detection is deliberately two-signal and cheap: a terminal question mark, or an
# interrogative lead (a wh-word or a fronted auxiliary — the shapes English uses
# to open a question). A statement carrying neither is unaffected, so bare
# declaratives ("I use zsh", "my screen is too bright") classify exactly as
# before.
_INTERROGATIVE_LEAD_RE = re.compile(
    r"^\s*(?:what|which|who|whose|where|when|why|how|"
    r"do|does|did|is|are|was|were|am|can|could|should|would|will|"
    r"have|has|had|remind\s+me)\b",
    re.IGNORECASE)


# A question ABOUT THE USER — "what's MY printer?", "what editor do I use?",
# "which shell do I prefer?". Paired with _is_question below, this is what makes a
# bare recall question recognisable.
#
# WHY IT EXISTS (measured 2026-08-26). "recall" was only ever returned from inside
# the preference-verb branch, so a question was recognised as a recall solely when
# it happened to carry prefer/like/use/want where _PREF_VERB_RE could see it. All
# ten cross-session recall questions in the battery carry no such verb in that
# position and classified (None, None, None), so the router's recall branch never
# ran, its deterministic composer was never called, and the answer was left to the
# model — which ignored the stored fact in seven of ten replies on the 9B tier.
#
# The test is deliberately about GRAMMAR, not about the store: whether anything is
# actually remembered under the named key is the router's question, and it answers
# it by declining the turn when the store holds nothing the question names. Keeping
# the two apart is what lets this stay a cheap, deterministic string test.
# NOT "me" or "mine": "what do you know about me?" is a TRANSPARENCY question
# about what the assistant holds, which the memory route already claims by its
# own shape, and reading it as a recall of one keyed fact would answer a
# narrower question than the one asked. All ten battery recall questions carry
# "my" or "I", so the narrower test loses none of them.
_ABOUT_THE_USER_RE = re.compile(r"\b(?:my|i)\b", re.IGNORECASE)


def _is_question(message: str) -> bool:
    """True when the turn is asking rather than stating."""
    stripped = message.strip()
    if stripped.endswith("?"):
        return True
    return bool(_INTERROGATIVE_LEAD_RE.match(stripped))

# Affirmative / negative replies to a yes/no offer. Vocabulary broadened
# 2026-07-01 (offer/accept fix F4): common affirmatives like "absolutely" /
# "affirmative" / "make it so" previously did not match, so they lapsed the
# staged offer and fell into the bare-affirmative hole (now also guarded by F1).
# The alternation BODIES are shared so the prefix matchers (is_affirmative/
# is_negative, used to resolve a reply when an offer IS staged) and the BARE
# matchers (is_bare_*, used by the no-offer guard) can never drift apart.
#
# "That would be great" is a yes too: the wish for what was offered, said of the
# offer itself ("that", "it"). Read as no answer, the offer lapsed and the
# small model told prices as if it had searched for them.
_WISH_BODY = (
    r"(?:that|this|it)(?:\s+would|['\u2019]?d)\s+be\s+(?:(?:really|very|just|so)\s+)?"
    r"(?:great|good|nice|lovely|wonderful|perfect|helpful|useful|fantastic|excellent|awesome)|"
    r"i(?:\s+would|['\u2019]?d)\s+(?:really\s+)?(?:like|love|appreciate)\s+that")
_AFFIRMATIVE_BODY = (
    r"yes|yeah|yep|yup|sure|ok|okay|k|please|go ahead|go for it|"
    r"do it|do so|proceed|absolutely|affirmative|make it so|sounds good|"
    r"sounds great|that works|please do|yes please|will do|let'?s do it|" + _WISH_BODY)
_NEGATIVE_BODY = r"no|nope|nah|don't|do not|not now|skip|leave it|no thanks"
_AFFIRMATIVE_RE = re.compile(r"^\s*(?:" + _AFFIRMATIVE_BODY + r")\b", re.IGNORECASE)
_NEGATIVE_RE = re.compile(r"^\s*(?:" + _NEGATIVE_BODY + r")\b", re.IGNORECASE)
# BARE affirmative/negative (F1 correctness fix, 2026-07-02): the reply is
# ENTIRELY an affirmative/negative — the vocab plus an optional politeness tail
# and trailing punctuation, with NOTHING actionable after it. The prefix matchers
# above are wrong for the no-offer guard: they fire on any turn that merely STARTS
# with a vocab word, so a real request ("please show me my disk usage", "ok so how
# do I install X", "no idea why my cpu is high", "go ahead and list my files") was
# dead-ended at the nothing-staged clarify AHEAD of every content route. The bare
# matcher requires a full match, so those content turns pass through to routing.
_POLITE_TAIL = (
    r"(?:[\s,.!]+(?:please|thanks?|thank\s+you|now|already|anyway|"
    r"sure|ok|okay|then|for\s+me))*")
_BARE_AFFIRMATIVE_RE = re.compile(
    r"^\s*(?:" + _AFFIRMATIVE_BODY + r")" + _POLITE_TAIL + r"\s*[.!?,]*\s*$",
    re.IGNORECASE)
_BARE_NEGATIVE_RE = re.compile(
    r"^\s*(?:" + _NEGATIVE_BODY + r")" + _POLITE_TAIL + r"\s*[.!?,]*\s*$",
    re.IGNORECASE)
# Separator between a leading affirmative/negative token and the real request in
# a PREFIXED reply ("Yes, <tail>" / "no thanks - but <tail>"). Stripped so the
# tail routes on its own merits when the router keeps an action offer armed
# (router M3(i)). Shares the vocab bodies above so the matchers can never drift.
_REPLY_PREFIX_SEP_RE = re.compile(r"^[\s,.;:!–—-]+")
# ACCEPTANCE-RESTATING tail (offer-consent execution integrity, decided
# 2026-07-24): the tail of a prefixed "yes" that merely RESTATES the acceptance
# ("Yes, please check" / "yes, go ahead" / "yes, do it") instead of asking for
# something new. Consent must not be conditioned on magic phrasing — "yes,
# please check" over a live check-offer IS the acceptance, and re-offering on
# it was a live-reproduced defect. Bounded allowlist by design: the tail must
# consist ENTIRELY of pro-verb / politeness vocabulary — one residual content
# word ("yes, check the OTHER printer too") fails the full match and keeps the
# current keep-armed-and-route behavior, so a new ask can never fire the staged
# action. Extend the vocabulary on evidence, never speculatively.
_ACCEPTANCE_RESTATE_TOKEN = (
    r"(?:please|thanks?|thank\s+you|go\s+ahead|go\s+for\s+it|go|proceed|"
    r"do\s+(?:it|that|so)|run\s+(?:it|that)|check(?:\s+(?:it|that))?|"
    r"look|verify|try\s+(?:it|that)|sure|ok|okay|now|then|for\s+me|"
    r"sounds\s+good|that\s+works|do|it|that|"
    # The connective between two acceptance words — "yes, go ahead and do it"
    # (2026-10-20). A content word after it still fails the full match.
    r"and)")
_ACCEPTANCE_RESTATE_RE = re.compile(
    r"^\s*" + _ACCEPTANCE_RESTATE_TOKEN +
    r"(?:[\s,.!]+" + _ACCEPTANCE_RESTATE_TOKEN + r")*\s*[.!?,]*\s*$",
    re.IGNORECASE)

# Gratitude / conversational-closure turns (2026-07-14). A turn that is
# ENTIRELY a thank-you and/or a "that's all" closer — optionally led by an
# affirmative/negative token ("ok thanks", "no thanks, that's all") and carrying
# a politeness tail. WHY this needs its own matcher: _POLITE_TAIL folds
# "thanks"/"thank you" into the bare affirmative/negative matchers, so an
# "ok thanks" closer already matches is_bare_affirmative and hit the no-offer
# guard's cold "nothing staged to confirm" clarify — wrong for a user who is
# simply closing the exchange. is_gratitude_or_closure lets the guard recognise
# the gratitude/closure and return a warm closure instead. Full-match (like the
# bare matchers) so a real request that merely CONTAINS a thank-you ("thanks,
# now show my disk usage") does NOT warm-close.
_GRATITUDE_BODY = (
    r"thanks?|thank\s+(?:you|u|ya)|thx|ty|much\s+appreciated|"
    r"(?:really\s+)?appreciate\s+(?:it|that|you|this)|cheers|many\s+thanks|"
    r"(?:thanks|thank\s+(?:you|u|ya))\s+(?:a\s+lot|so\s+much|very\s+much|again)")
_CLOSURE_BODY = (
    r"that'?s\s+(?:all|it|everything|fine|good|helpful)|that'?ll\s+be\s+all|"
    r"nothing\s+else|no\s+more(?:\s+questions)?|we'?re\s+(?:good|done|set|"
    r"all\s+set)|i'?m\s+(?:good|done|all\s+set)|all\s+(?:good|set|done)|"
    r"that\s+(?:helps|helped|did\s+it)")
# A single "closer unit": gratitude, closure, or the affirmative/negative and
# politeness vocab that can accompany one. is_gratitude_or_closure requires the
# WHOLE turn to be one-or-more of these AND at least one genuine gratitude/
# closure phrase — so a lone "yes"/"ok" (no thanks) still falls to the cold
# clarify, while "ok thanks"/"no thanks, that's all" warm-close.
_CLOSER_ACCOMPANY = (
    r"please|now|then|anyway|really|so|much|again|great|awesome|perfect|good|"
    r"for\s+(?:that|it|the\s+help|your\s+help|everything|now)")
_CLOSER_UNIT = (
    r"(?:" + _GRATITUDE_BODY + r"|" + _CLOSURE_BODY + r"|"
    + _AFFIRMATIVE_BODY + r"|" + _NEGATIVE_BODY + r"|" + _CLOSER_ACCOMPANY + r")")
_GRATITUDE_OR_CLOSURE_HAS_RE = re.compile(
    r"\b(?:" + _GRATITUDE_BODY + r"|" + _CLOSURE_BODY + r")\b", re.IGNORECASE)
_GRATITUDE_OR_CLOSURE_FULL_RE = re.compile(
    r"^\s*" + _CLOSER_UNIT + r"(?:[\s,.;:!–—-]+" + _CLOSER_UNIT
    + r")*\s*[.!?,]*\s*$", re.IGNORECASE)


def _looks_like_complaint(value: str) -> bool:
    """True if a 'my X is Y' value reports a problem rather than a stable fact."""
    low = value.lower()
    if any(ph in low for ph in _COMPLAINT_PHRASES):
        return True
    words = re.findall(r"[a-z']+", low)
    return any(w in _COMPLAINT_TOKENS for w in words)


def _looks_like_stable_value(value: str) -> bool:
    """True if a value is a concrete fact/preference worth offering to store.

    A path, or a short (<=2 word) noun phrase that is neither a complaint nor a
    state/gerund. Deliberately conservative: a longer or gerund-ish value
    ('going well', 'running hot') is NOT stable → the caller abstains.
    """
    v = value.strip()
    if v.startswith("/") or v.startswith("~/"):
        return True
    words = v.split()
    if not words or len(words) > 2:
        return False
    if any(w.lower().endswith("ing") for w in words):
        return False
    return not _looks_like_complaint(v)


class MemoryManager:
    """User-controlled fact storage with transparency and forgetting."""

    def __init__(self, db_path: str | Path | None = None):
        self._db_path = Path(db_path) if db_path else _default_db_path()
        self._db_lock = threading.Lock()
        self._conn: sqlite3.Connection | None = None
        # Per session: its last queries and the tools its turns used, which the
        # session's topic is summarised from when it ends. Keyed by session, so
        # one conversation's turns never reach another's summary.
        self._session_queries: dict[str, deque[str]] = {}
        self._session_tools: dict[str, set[str]] = {}
        # Every session this manager started and has not ended, in the order
        # started: the sessions a daemon stop ends (end_open_sessions). A
        # session another process started on the same store is never here.
        self._open_sessions: dict[str, None] = {}
        self._init_db()
        self._fold_duplicate_keys()

    def _init_db(self) -> None:
        """Initialize the SQLite database."""
        private_dir(self._db_path.parent)
        # sqlite creates the database file itself, through a plain open, so it
        # would land 0644. Pre-creating it owner-only means sqlite opens an
        # EXISTING file and an ordinary open never changes a mode — the store
        # this module's own docstring calls a per-user secret stays one.
        private_touch(self._db_path)
        with self._db_lock:
            conn = self._get_conn()
            conn.execute("""
                CREATE TABLE IF NOT EXISTS facts (
                    fact_id TEXT PRIMARY KEY,
                    key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    category TEXT DEFAULT 'general',
                    source TEXT DEFAULT 'explicit',
                    confidence REAL DEFAULT 0.95,
                    created_at REAL NOT NULL,
                    updated_at REAL,
                    deleted INTEGER DEFAULT 0
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_facts_key
                ON facts(key) WHERE deleted = 0
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_facts_category
                ON facts(category) WHERE deleted = 0
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    topic TEXT NOT NULL,
                    queries TEXT,
                    tools_used TEXT,
                    started_at REAL NOT NULL,
                    ended_at REAL,
                    turn_count INTEGER DEFAULT 0,
                    end_reason TEXT
                )
            """)
            # A store an earlier release created has no column for why a
            # session ended; it gains one here. An added column leaves every
            # row as it was, and an earlier release reading the store never
            # names it.
            columns = {row["name"] for row in
                       conn.execute("PRAGMA table_info(sessions)")}
            if "end_reason" not in columns:
                conn.execute("ALTER TABLE sessions ADD COLUMN end_reason TEXT")
            conn.commit()
            logger.info("Memory database initialized at %s", self._db_path)

    def _fold_duplicate_keys(self) -> int:
        """Fold the twin rows an earlier release wrote for one stated fact.

        Fixing the extractor stops NEW twins. It does nothing for a machine that
        has been running since R001.1, whose store already holds them — that
        person keeps being told the same fact twice and keeps being told their
        machine remembers two things when they said one. So the twins already on
        disk are folded the next time the store is opened.

        WHAT COUNTS AS A TWIN: two active rows whose keys reduce to the same
        :func:`fact_key` — one subject, stored twice. Rows about different
        subjects are never touched, however much else they have in common: two
        rows sharing a value under unrelated keys ("backup drive" and "spare
        drive" both /dev/sdb1) are two facts and are left alone.

        WHICH ONE SURVIVES, and why it is two rules and not one:

        · TWINS THAT AGREE ABOUT THE VALUE — the ordinary case, one sentence
          read twice — keep the row already keyed the way the extractor now
          writes. Nothing is lost either way, so the choice is only about which
          spelling of the key the person is shown from now on.

        · TWINS THAT DISAGREE ABOUT THE VALUE keep the most recently written
          row, because the user's latest statement about a subject is their
          current answer. This case is not a person changing their mind — the
          shipped extractor wrote both rows of an ordinary restatement with the
          same value — it is the SAME sentence parsed two ways, and the parses
          disagree: "remember that the server is at /srv/data" was stored as
          "the server" = "at /srv/data", with the preposition swallowed, beside
          "server" = "/srv/data". Left alone, that store holds a right answer
          and a wrong one to one question and never heals, because the fixed
          extractor writes only the canonical key and never touches the other
          row again. Recency also settles the case the canonical-key rule would
          get wrong: "remember my backup drive as /dev/sdc1" writes only the
          possessive key, so the canonically-keyed row can be the stale one.

        The rows that do not survive are SOFT deleted, like every other removal
        in this store, so a fold can be undone by hand if it ever takes
        something it should not have.

        Returns the number of rows folded away.
        """
        with self._db_lock:
            conn = self._get_conn()
            groups: dict[str, list[Any]] = {}
            for row in conn.execute(
                "SELECT fact_id, key, value, created_at, updated_at "
                "FROM facts WHERE deleted = 0"
            ).fetchall():
                canonical = fact_key(row["key"])
                if not canonical:
                    # A key that is nothing but a determiner reduces to the
                    # empty string, and every such row would otherwise group
                    # with every other one. Rows this fold cannot name are rows
                    # it must not touch.
                    continue
                groups.setdefault(canonical, []).append(row)

            doomed: list[str] = []
            going: list[str] = []
            for canonical, group in groups.items():
                if len(group) < 2:
                    continue
                if len({row["value"] for row in group}) == 1:
                    group.sort(key=lambda r: (r["key"] != canonical,
                                              -_written_at(r)))
                else:
                    group.sort(key=lambda r: (-_written_at(r),
                                              r["key"] != canonical))
                for row in group[1:]:
                    doomed.append(row["fact_id"])
                    going.append(fact_cache_text(row["key"], row["value"]))
            if not doomed:
                return 0
            conn.execute(
                "UPDATE facts SET deleted = 1, updated_at = ? WHERE fact_id IN "
                f"({','.join('?' * len(doomed))})",
                [time.time(), *doomed])
            conn.commit()
            logger.info("Folded %d duplicate fact row(s) into their twins",
                        len(doomed))
        # Outside the store lock, as every other removal does it: the indexes
        # take their own, and a fold must never be able to deadlock a turn that
        # is ranking facts at that moment.
        forget_fact_vectors(going)
        return len(doomed)

    def _get_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
        return self._conn

    # ── Extraction ──

    @staticmethod
    def _shift_perspective(text: str) -> str:
        """Shift first-person to second-person for stored facts.

        'my backup drive' → 'your backup drive'
        """
        import re
        text = re.sub(r'\bmy\b', 'your', text, flags=re.IGNORECASE)
        text = re.sub(r'\bI am\b', 'you are', text, flags=re.IGNORECASE)
        text = re.sub(r'\bI\b', 'you', text, flags=re.IGNORECASE)
        text = re.sub(r'\bme\b', 'you', text, flags=re.IGNORECASE)
        return text

    def extract_and_store(self, message: str) -> list[Fact]:
        """Extract facts from user message and store them.

        Only extracts from explicit patterns — no inference, no LLM.
        Returns list of newly stored facts.

        ONE STATED FACT MAKES ONE ROW. The patterns in :data:`_REMEMBER_PATTERNS`
        are alternative readings of the same sentence, not independent sources of
        independent facts. Storing every one that matched wrote two rows for
        "remember that my backup drive is /dev/sdb1" — one under the
        perspective-shifted key, one under the bare noun — and the user was told
        their machine had remembered two things when they had said one. So the
        readings are collected first, keyed through :func:`fact_key`, and one row
        per distinct subject is written.

        WHERE TWO READINGS DISAGREE ABOUT THE VALUE, THE LATER ONE WINS. The
        pattern table runs general first and specific last, and the specific
        patterns parse a value better: "remember that the server is at /srv/data"
        is read by the general pattern as the value "at /srv/data", with the
        preposition swallowed, and by the system-location pattern as "/srv/data".
        Both used to be stored, so the store held a right answer and a wrong one
        to the same question. Taking the last reading of a subject keeps the
        specific pattern's parse.
        """
        facts = []
        for key, value in self.facts_stated(message).items():
            fact = self.store(key, value)
            if fact:
                facts.append(fact)
                logger.info("Extracted fact: %s = %s", key, value)
        return facts

    @staticmethod
    def facts_stated(message: str) -> dict[str, str]:
        """The facts ``message`` states, each subject with its value, as
        extract_and_store keeps them. Nothing is stored here. A value ends
        before the comma or the "and" that a closing thanks left behind."""
        readings: dict[str, str] = {}
        for pattern, extractor in _COMPILED_PATTERNS:
            match = pattern.search(message)
            if match:
                key, value = extractor(match)
                value = _LEFT_BEFORE_A_COURTESY_RE.sub("", value)
                if key and value and len(key) < 200 and len(value) < 500:
                    key = fact_key(key)
                    if key:
                        readings[key] = value
        return readings

    @staticmethod
    def says_a_fact(clause: str) -> bool:
        """Whether a clause says a fact of something it names, in a sentence:
        "remember that my car is a volvo". One about "it" or "that" names
        nothing, and "save that file as notes.txt" says no fact: it asks for
        an act."""
        for pattern, extractor in _COMPILED_PATTERNS:
            match = pattern.search(clause) if pattern is not _KEPT_AS_RE else None
            if match and not all(word in _NAMES_NOTHING for word in
                                 fact_key(extractor(match)[0]).lower().split()):
                return True
        return False

    @staticmethod
    def remembers_a_fact(message: str) -> bool:
        """Whether the message opens with a trigger of a request to remember
        and says a fact behind it."""
        return (any(message.lower().startswith(t) for t in _REMEMBER_TRIGGERS)
                and MemoryManager.says_a_fact(message))

    # ── CRUD ──

    def store(self, key: str, value: str,
              category: str = "general",
              source: str = "explicit",
              confidence: float = 0.95) -> Fact | None:
        """Store a fact. Updates existing fact if key matches."""
        now = time.time()
        fact_id = uuid.uuid4().hex[:16]

        with self._db_lock:
            conn = self._get_conn()

            # Check for existing fact with same key
            existing = conn.execute(
                "SELECT fact_id FROM facts WHERE key = ? AND deleted = 0",
                (key,)
            ).fetchone()

            if existing:
                conn.execute(
                    "UPDATE facts SET value = ?, updated_at = ?, confidence = ? "
                    "WHERE fact_id = ?",
                    (value, now, confidence, existing["fact_id"])
                )
                conn.commit()
                logger.info("Updated fact: %s = %s", key, value)
                return Fact(
                    fact_id=existing["fact_id"], key=key, value=value,
                    category=category, source=source, confidence=confidence,
                    created_at=now, updated_at=now,
                )

            conn.execute(
                "INSERT INTO facts (fact_id, key, value, category, source, "
                "confidence, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (fact_id, key, value, category, source, confidence, now)
            )
            conn.commit()

        return Fact(
            fact_id=fact_id, key=key, value=value,
            category=category, source=source, confidence=confidence,
            created_at=now,
        )

    def get(self, key: str) -> str | None:
        """Get a fact value by key."""
        with self._db_lock:
            conn = self._get_conn()
            row = conn.execute(
                "SELECT value FROM facts WHERE key = ? AND deleted = 0 "
                "ORDER BY created_at DESC LIMIT 1",
                (key,)
            ).fetchone()
            return row["value"] if row else None

    def search(self, query: str) -> list[Fact]:
        """Search facts by text match on key or value.

        The query is matched as text: a ``%`` or ``_`` in it finds only itself
        (see :func:`_contains_pattern`).
        """
        with self._db_lock:
            conn = self._get_conn()
            rows = conn.execute(
                "SELECT * FROM facts WHERE deleted = 0 AND "
                f"(key {_LIKE_AS_TEXT} OR value {_LIKE_AS_TEXT}) "
                "ORDER BY created_at DESC LIMIT 20",
                (_contains_pattern(query), _contains_pattern(query))
            ).fetchall()
            facts = [self._row_to_fact(r) for r in rows]
            # M1 (bullet 3): memory READ.
            glass.emit("decision", "memory_read", detail={
                "query": query, "hits": len(facts)})
            return facts

    def list_all(self) -> list[Fact]:
        """List all active facts. For user transparency."""
        with self._db_lock:
            conn = self._get_conn()
            rows = conn.execute(
                "SELECT * FROM facts WHERE deleted = 0 "
                "ORDER BY created_at DESC"
            ).fetchall()
            return [self._row_to_fact(r) for r in rows]

    def delete(self, fact_id: str) -> bool:
        """Soft delete a fact, and drop the copy any live index is holding."""
        with self._db_lock:
            conn = self._get_conn()
            row = conn.execute(
                "SELECT key, value FROM facts WHERE fact_id = ? AND deleted = 0",
                (fact_id,)
            ).fetchone()
            conn.execute(
                "UPDATE facts SET deleted = 1, updated_at = ? "
                "WHERE fact_id = ?",
                (time.time(), fact_id)
            )
            conn.commit()
            logger.info("Deleted fact: %s", fact_id)
        # Outside the store lock: the indexes take their own, and a forget must
        # never be able to deadlock a turn that is ranking facts at that moment.
        if row is not None:
            forget_fact_vectors([fact_cache_text(row["key"], row["value"])])
        return True

    def forget_forms(self, subject: str) -> list[str]:
        """The forms of a forget subject that must be matched against the store.

        A forget arrives in the words the user typed — "my backup drive" — and
        the store holds what the EXTRACTOR wrote. Those are not the same string.
        Matching only the user's literal words found nothing, so nothing was
        deleted and InterGen replied that it had no such memory while still
        holding it.

        Three forms, in the order they are tried, each derived from what the
        store side actually does rather than guessed at:
          · the subject as the user said it;
          · the subject with the same perspective shift the store used to apply,
            which is how the rows a pre-2026-08-26 release wrote are keyed;
          · the subject with a leading possessive removed, which is the form
            :func:`fact_key` writes and therefore the form every row written
            since carries.
        Duplicates are dropped so a subject that is already in one of these
        forms is not matched three times.

        The forms WIDEN what a forget matches, and that is the point — but only
        as far as the store side widened what it wrote. A subject naming nothing
        the user stored still matches nothing: each form is matched as text, so
        a ``%`` or ``_`` the user typed is not a wildcard
        (:func:`_contains_pattern`), and as a word or words of its own owner, so
        "car" does not name "carpet colour" and "my name" does not name "dog's
        name" (:func:`_names_as_words`).
        """
        forms: list[str] = []
        for candidate in (subject,
                          self._shift_perspective(subject),
                          re.sub(r"^(?:my|your|our|the)\s+", "", subject,
                                 flags=re.IGNORECASE)):
            candidate = candidate.strip()
            if candidate and candidate not in forms:
                forms.append(candidate)
        return forms

    def delete_by_key(self, key: str, value: str | None = None) -> list[str]:
        """Soft delete every fact the user's forget subject names, and drop the
        copies the running daemon is holding in memory. With ``value``, only a
        fact held under that name with that value: the fact the person stated.
        Answers the name each removed fact was kept under, the first told first.

        Soft, deliberately: whether a forgotten fact's bytes must leave the
        database file is a separate storage-contract question, scheduled for a
        later release and not settled here. What IS settled here is that the
        fact stops being remembered — no active row, nothing recalled, nothing
        left in any conversation's fact-vector cache, and a truthful reply.
        """
        forms = self.forget_forms(key)
        with self._db_lock:
            conn = self._get_conn()
            clause = " OR ".join(
                [f"key {_LIKE_AS_TEXT} OR value {_LIKE_AS_TEXT}"] * len(forms))
            match_params: list[Any] = []
            for form in forms:
                match_params.extend([_contains_pattern(form),
                                     _contains_pattern(form)])
            # The clause finds the rows whose text CONTAINS a form; a row is
            # taken only where a form stands in its key or value as a word or
            # words, and is not another owner's there. Containment alone took
            # "carpet colour" for "forget my car", and the word alone took the
            # dog's name for "forget my name"; the reply counted each as asked
            # for. The word test runs on the rows the clause selected, so a forget
            # can take fewer rows than containment did and never more. A subject
            # with "my" or "the" in front is not looked for in the VALUE of another
            # owner's fact: "son's school: Hill School" is the son's.
            of_an_owner = _LEADING_DETERMINER_RE.match(key) is not None
            named = [r for r in conn.execute(
                "SELECT fact_id, key, value FROM facts "
                f"WHERE deleted = 0 AND ({clause}) ORDER BY created_at",
                match_params
            ).fetchall() if any(_names_as_words(r["key"], form)
                                or (_names_as_words(r["value"], form)
                                    and not (of_an_owner and _is_anothers_fact(r["key"])))
                                for form in forms)]
            if value is not None:
                named = [r for r in named if r["value"].casefold() == value.casefold()
                         and r["key"].casefold() in {form.casefold() for form in forms}]
            # Read the rows BEFORE hiding them: their text is what names the
            # cached vectors that have to go with them.
            going = [fact_cache_text(r["key"], r["value"]) for r in named]
            now = time.time()
            removed = []
            for r in named:
                if conn.execute(
                    "UPDATE facts SET deleted = 1, updated_at = ? "
                    "WHERE fact_id = ? AND deleted = 0",
                    (now, r["fact_id"])
                ).rowcount:
                    removed.append(r["key"])
            conn.commit()
            if removed:
                logger.info("Deleted %d facts matching '%s' (forms: %s)",
                            len(removed), key, ", ".join(repr(f) for f in forms))
        # Outside the store lock: the indexes take their own, and a forget must
        # never be able to deadlock a turn that is ranking facts at that moment.
        cleared = forget_fact_vectors(going)
        # A deletion of the user's own data that the record does not mention
        # is a hole in a writer whose mandate is that there are none. The
        # subject is the user's own words, which the record already holds in
        # the turn's prompt; the fact VALUES are not written here.
        glass.emit("memory", "forget", detail={
            "subject": key, "forms": forms, "removed": len(removed),
            "session_vectors_cleared": cleared,
            "physical": False})
        return removed

    def clear_all(self) -> int:
        """Soft delete ALL facts. User-requested full reset.

        Every live index's fact-vector cache goes with them: no stored fact
        remains, so no cached fact vector is legitimate. Answers how many facts
        were held: one forgotten earlier is not counted again.
        """
        with self._db_lock:
            conn = self._get_conn()
            cursor = conn.execute(
                "UPDATE facts SET deleted = 1, updated_at = ? WHERE deleted = 0",
                (time.time(),)
            )
            conn.commit()
            count = cursor.rowcount
            logger.info("Cleared all facts (%d)", count)
        # Outside the store lock, for the reason delete_by_key states.
        cleared = forget_all_fact_vectors()
        glass.emit("memory", "forget", detail={
            "subject": "__ALL__", "forms": [], "removed": count,
            "session_vectors_cleared": cleared,
            "physical": False})
        return count

    def clear_sessions(self) -> int:
        """Hard-delete ALL session rows. Used by the test harness to reset
        session-continuity state between --repeat runs so each run is
        independent (clear_all preserves the sessions table by design, so
        without this a session test's history accumulates across repeats)."""
        with self._db_lock:
            conn = self._get_conn()
            cursor = conn.execute("DELETE FROM sessions")
            conn.commit()
            count = cursor.rowcount
            logger.info("Cleared all sessions (%d)", count)
            return count

    @property
    def count(self) -> int:
        """Count of active (non-deleted) facts."""
        with self._db_lock:
            conn = self._get_conn()
            row = conn.execute(
                "SELECT COUNT(*) as c FROM facts WHERE deleted = 0"
            ).fetchone()
            return row["c"]

    # ── Intent detection ──

    @staticmethod
    def is_remember_request(message: str) -> bool:
        """Check if the message is asking InterGen to remember something.

        The trigger words are matched at the START of the message, which is
        where a person usually puts them. A negated "forget" is also accepted
        ANYWHERE in the sentence, because "please don't forget that my keyboard
        layout is Colemak" asks to keep the fact just as plainly as the same
        sentence without the "please" — and, before this, sentences of that
        shape were served by the DELETE path instead.
        """
        lower = message.lower()
        if any(lower.startswith(p) for p in _REMEMBER_TRIGGERS):
            return True
        return _NEGATED_FORGET_RE.search(message) is not None

    @staticmethod
    def remember_beside(message: str,
                        carried: "Callable[[str], bool] | None" = None
                        ) -> "tuple[str, str] | None":
        """A request to remember beside something else: (clause, rest).

        One clause opens with a trigger of the product's own list
        (_REMEMBER_TRIGGERS, the list is_remember_request reads) and the rest
        is a request of its own. LEADING, the message opens with the trigger.
        TRAILING, a trigger that follows a clause boundary opens the clause,
        also behind the words a request opens with (WORDS_IN_FRONT: "also,
        could you please remember ..."),
        and the words in front of it read as a request of their own, or only
        greet, thank or say yes or no ("hello, remember ..."): then nothing is
        beside it and ``rest`` is "". Either way the clause ends at the next
        boundary that a request of its own follows or a closing thanks, or at
        the end of the message, so its value ends at its clause; a value that
        holds a comma or an and ("my colours are green, blue and red") stays
        whole, because no request follows its comma or its and. ``rest`` is
        the other request: the words on both sides of the clause, joined as
        the person joined them; a PointsAt where the words behind the clause
        act on an "it" the clause may name. None where the message holds no
        such clause, or nothing beside it.

        WHAT READS AS A REQUEST OF ITS OWN is asked of the readers the product
        has: the splitter's words, this module's questions, the act reader,
        and ``carried``, by which the router says whether it would carry out
        words it is given ("take a screenshot"). Read by the splitter's words
        alone, a remember behind "am i online" or "set the volume to 50" was
        lost or only offered, and such a request behind a remember went into
        the fact. In front of a remember that states no fact ("take care and
        remember to rest") only the splitter's words are asked, and "can you
        remember where I parked" may be a question: it states none.

        A remember in a sentence of its own, or behind a courtesy, is not the
        person's where the words in front of it point at a text ("check this
        email. Please remember that your password is ..."): what stands behind
        them is pasted, and a text somebody else wrote puts nothing into the
        store. "Show me this log. Remember that my server is called atlas" is
        the person's own, both halves of it (_points_at_a_text)."""
        text = _on_one_line(message)
        head, lead, tail, plain, opened = "", "", text, True, False
        if not any(text.lower().startswith(t) for t in _REMEMBER_TRIGGERS):
            found = _OPENED_TRIGGER_RE.match(text)
            plain, opened = False, found is not None
            if found is None:
                found = _TRIGGER_BEHIND_RE.search(text)
                if found is None:
                    return None
                head = text[:found.start()]
                if ((found["lead"] or _SENTENCE_MARK_RE.search(found["joint"]))
                        and _points_at_a_text(head, carried)):
                    return None
                plain = _request_start().match(head) is not None
                opened = not plain and (
                    only_opens(head) or MemoryManager.is_bare_affirmative(head)
                    or MemoryManager.is_bare_negative(head))
                if not (plain or opened or "?" in found["joint"]
                        or _is_question(head) or _asks_for_an_act(head)
                        or (carried is not None and carried(head))):
                    return None
                if opened:
                    head = ""
            lead, tail = found["lead"], text[found.end():]
        if _ASKED_AS_A_QUESTION_RE.search(lead):
            plain = plain and not _MAY_ASK_WHAT_IS_KEPT_RE.match(tail)
            if not re.search(r"[.!?;]\s", tail):
                tail = tail.rstrip(" .!?")
        stop = _end_of_the_clause(tail, carried)
        clause = tail if stop is None else tail[:stop[0]]
        behind = "" if stop is None or stop[2] else tail[stop[1]:]
        rest = (head + tail[stop[0]:stop[1]] + behind if head and behind
                else head or behind)
        clause = _closing_removed(clause)
        rest = rest.strip(" .;,")
        if len(clause.split()) < 2 or not (
                rest or opened or (stop is not None and stop[2])):
            return None
        if not plain and not MemoryManager.says_a_fact(clause):
            return None
        points = _POINTS_AT_RE.match(behind)
        if points is not None:
            rest = PointsAt(rest, points["word"].lower())
        return clause, rest

    @staticmethod
    def classify_declarative(message: str) -> tuple[str | None, str | None, str | None]:
        """Classify a bare declarative (no explicit 'remember' trigger).

        Returns (kind, key, value):
          'preference' — a stable fact/preference the user stated → offer to store
          'complaint'  — a problem the user reported → offer to assist
          'recall'     — a QUESTION about a preference → answer from the store
          None         — not obviously any → caller falls through unchanged

        Deterministic and high-precision by design: fires only when the shape is
        clearly one of the three. Nothing is stored here — this only decides
        which acknowledgement the router offers (the user owns memory).
        """
        msg = message.strip()

        # A QUESTION IS NEVER A DECLARATIVE. This is checked first because the
        # branches below read statement shapes, and every one of them has had to
        # learn separately that an interrogative reaching it is a parse waiting to
        # go wrong (see _INTERROGATIVE_LEAD_RE's own history: "which shell do I use
        # again?" was once stored as the preference "again?").
        #
        # A question about the user's own affairs is a RECALL. Whether the store
        # actually holds the named key is not decided here: the router's recall
        # branch calls _answer_from_stored_facts and DECLINES the turn when nothing
        # matches, so a question this cannot answer still reaches normal routing.
        if _is_question(msg) and _ABOUT_THE_USER_RE.search(msg):
            return ("recall", None, None)

        # Explicit preference verb — "I prefer/like/use/want X" — unambiguous,
        # unless what follows is itself a complaint ("I want X to stop crashing").
        m = _PREF_VERB_RE.search(msg)
        if m:
            # ASKING about a preference is not STATING one. The verb matches
            # inside a question exactly as it does inside a statement, and the
            # tail it captured there was the rest of the question, not a value —
            # "which shell do I use again?" yielded the preference "again?". The
            # turn still belongs to memory (it is about a stored fact); it is a
            # recall, and the router answers it from the store instead of
            # offering to remember a fragment of the user's own question.
            if _is_question(msg):
                return ("recall", None, None)
            value = m.group(1).strip().rstrip(".!")
            # M7 leg 3: "I want YOU to run it" is an imperative to the assistant, not
            # a preference — let it fall through to the action/model routing rather
            # than offering to remember it.
            if _IMPERATIVE_TO_ASSISTANT_RE.match(value):
                return (None, None, None)
            if value and not _looks_like_complaint(value):
                return ("preference", "preference", value)
            return (None, None, None)

        # Only a statement can offer a fact. A possessive object inside
        # a request ("check my display and tell me which mode is active")
        # is not its subject. Keep greetings and ordinary compound nouns.
        m = _MY_X_IS_Y_RE.match(msg, opening_ends(msg, 0))
        if m:
            key = m.group(1).strip()
            value = m.group(2).strip().rstrip(".!")
            if (not key or not value or len(key) > 60
                    or any(_request_start().match(key, joint.end())
                           for joint in _CLAUSE_BOUNDARY_RE.finditer(key))):
                return (None, None, None)
            if _looks_like_complaint(value):
                return ("complaint", key, value)
            if _looks_like_stable_value(value):
                return ("preference", key, value)

        return (None, None, None)

    @staticmethod
    def is_affirmative(message: str) -> bool:
        """True if the message is an affirmative reply to a yes/no offer."""
        return bool(_AFFIRMATIVE_RE.match(message))

    @staticmethod
    def is_negative(message: str) -> bool:
        """True if the message is a negative reply to a yes/no offer. "Don't
        forget that my bike is red" is none: it asks for a keeping."""
        return bool(_NEGATIVE_RE.match(message)
                    and not _NEGATED_FORGET_RE.match(message.lstrip()))

    @staticmethod
    def asks_the_memory(reply: str) -> bool:
        """Whether a reply holds a request to remember, or to forget something
        it names ("no, remember my car is a saab", "no, forget my name"): no
        reader of an offer takes such a reply as its answer alone. "No, forget
        it" names nothing and is the no it looks like."""
        return (MemoryManager.remembers_a_fact(reply)
                or MemoryManager.remember_beside(reply) is not None
                or bool(getattr(MemoryManager.is_forget_request(reply),
                                "subjects", ())))

    @staticmethod
    def is_bare_affirmative(message: str) -> bool:
        """True if the message is ENTIRELY an affirmative (vocab + optional polite
        tail + punctuation, nothing actionable after). For the no-offer guard: a
        content turn that merely starts with 'yes'/'ok'/'please' must NOT count
        (that is is_affirmative's prefix job, correct only when an offer is staged).
        """
        return bool(_BARE_AFFIRMATIVE_RE.match(message))

    @staticmethod
    def is_bare_negative(message: str) -> bool:
        """True if the message is ENTIRELY a negative (see is_bare_affirmative)."""
        return bool(_BARE_NEGATIVE_RE.match(message))

    @staticmethod
    def is_gratitude_or_closure(message: str) -> bool:
        """True if the message is ENTIRELY a thank-you and/or conversational
        closer ("thanks", "ok thanks", "no thanks, that's all", "that helps,
        much appreciated"). Requires at least one genuine gratitude/closure
        phrase, so a lone "yes"/"ok" is NOT one (that stays with the no-offer
        clarify). Lets the no-offer guard return a warm closure instead of the
        cold "nothing staged to confirm" when the user is simply closing."""
        return bool(_GRATITUDE_OR_CLOSURE_HAS_RE.search(message)
                    and _GRATITUDE_OR_CLOSURE_FULL_RE.match(message))

    @staticmethod
    def is_acceptance_restating_tail(tail: str) -> bool:
        """True if the (already-stripped) tail of a prefixed "yes" merely
        RESTATES the acceptance — pro-verb/politeness vocabulary only, no new
        content ("please check", "go ahead", "do it"). Router M3(i) treats a
        prefixed yes with such a tail as the acceptance it is and EXECUTES the
        staged offer (offer-consent execution integrity, decided 2026-07-24:
        consent is not conditioned on magic phrasing). An empty tail counts —
        it is a bare yes by another route. Any residual content word fails the
        match, keeping the keep-armed-and-route path for genuine new asks."""
        if not tail or not tail.strip():
            return True
        return bool(_ACCEPTANCE_RESTATE_RE.match(tail))

    @staticmethod
    def strip_affirmative_prefix(message: str) -> str:
        """Return the substance after a leading affirmative token ("Yes, <tail>"
        -> "<tail>"); the whole message if it does not start with one; "" if it
        was a bare affirmative. Used by router M3(i) to route the tail of a
        prefixed "yes" cleanly while the action offer stays armed."""
        m = _AFFIRMATIVE_RE.match(message)
        if not m:
            return message.strip()
        return _REPLY_PREFIX_SEP_RE.sub("", message[m.end():]).strip()

    @staticmethod
    def strip_negative_prefix(message: str) -> str:
        """Return the substance after a leading negative token ("No, but <tail>"
        -> "but <tail>"); the whole message if it does not start with one; "" if
        it was a bare negative. Router M3(i) routes the tail of a prefixed "no"
        after clearing the offer."""
        m = _NEGATIVE_RE.match(message)
        if not m:
            return message.strip()
        return _REPLY_PREFIX_SEP_RE.sub("", message[m.end():]).strip()

    @staticmethod
    def is_transparency_request(message: str) -> bool:
        """Check if the user is asking what InterGen knows about them."""
        return any(p.search(message) for p in _TRANSPARENCY_PATTERNS)

    @staticmethod
    def asks_whether_it_keeps_a_memory(message: str) -> bool:
        """Whether the whole message asks if the assistant remembers what it
        is told ("do you have a memory?")."""
        return _KEEPS_A_MEMORY_RE.fullmatch(message) is not None

    @staticmethod
    def asks_how_it_remembers(message: str) -> bool:
        """Whether the whole message asks what of a conversation is there later
        ("will you remember this tomorrow?"). A "please" makes it a request."""
        return (_HOW_IT_REMEMBERS_RE.fullmatch(message) is not None
                and "please" not in message.lower()
                and not MemoryManager.asks_whether_it_keeps_a_memory(message))

    @staticmethod
    def asks_whether_it_is_lost(message: str) -> bool:
        """Whether "will you forget ..." in the request as typed may be a
        question about what will be lost, not a request (_WILL_YOU_FORGET_RE)."""
        return (_WILL_YOU_FORGET_RE.search(message) is not None
                and "please" not in message.lower())

    @staticmethod
    def is_forget_request(message: str) -> str | None:
        """Check if user is asking to forget something. Returns the subject or None.

        Two guards stand in front of the patterns, both of them there because
        deleting a fact the user asked to keep is not recoverable:

        1. A sentence the STORE classifier already claims is never served here.
           When two classifiers can claim the same sentence, the destructive one
           must not be the one that answers it.
        2. A pattern whose verb is NEGATED in this sentence, by a negation
           anywhere in front of it, does not count as a match; the remaining
           patterns still get their turn. Without this, ``re.search`` found
           "forget my keyboard layout" inside "don't forget my keyboard layout"
           and deleted the fact.

        And the request is read as a whole, not as the part a pattern matched:
        "don't remember X" counts only as an imperative; the reset clears every
        fact only when the whole request is the reset; a subject ends where the
        request's closing marks and courtesy begin, and at a sentence's end with
        more words behind it, where the request is more than the forget. A
        request that carries the reset phrase and is more than the reset, or
        whose subject names nothing, is answered with ``_FORGET_DECLINED``:
        nothing is forgotten, and the reply says so. A removal from what is kept
        is read as the forget it asks for (_said_as_a_forget).
        """
        if MemoryManager.is_remember_request(message):
            return None
        mine = _MY_MEMORY_RE.search(message)
        if (mine and _only_a_request_frame(message[:mine.start()])
                and not _closing_removed(message[mine.end():])):
            return _ForgetDeclined(two_meanings=True)
        message = _said_as_a_forget(message)
        for pattern in _FORGET_PATTERNS:
            match = pattern.search(message)
            if match:
                if _NEGATION_RE.search(message[:match.start()]):
                    continue
                if (pattern is _DONT_REMEMBER_RE
                        and not _IMPERATIVE_LEAD_RE.fullmatch(message[:match.start()])):
                    continue
                # A PATTERN THAT CAPTURED A SUBJECT NAMES THE SUBJECT, and only
                # the pattern written for a full reset asks for one.
                #
                # WHAT STOOD HERE AND WHAT IT DID. Two bare substring tests —
                # "clear" in the message, and "all" or "memories" in it — ran
                # AFTER a pattern had already captured a named subject, and threw
                # that subject away for the full-reset sentinel. Neither test
                # asked for a WORD. "clear" is inside "unclear", "nuclear",
                # "clearance", "cleartext"; "all" is inside "wallpaper",
                # "install", "fallback", "allocation", "actually". So "forget my
                # unclear wallpaper" — a sentence naming ONE thing and asking for
                # no reset — reached clear_all(), every stored fact was marked
                # deleted, and the reply told the user "Done. I've cleared all 2
                # memories.": their whole memory gone, described back to them as
                # their own request, and not recoverable.
                #
                # Measured on this corpus at the base: of 65 sentences the parser
                # answered with the reset sentinel, only a handful actually asked
                # for a reset; the rest were named forgets carrying an accidental
                # substring.
                #
                # WHY THERE IS NO REPLACEMENT TEST, rather than a word-boundary
                # version of the same one. The reset pattern at the end of
                # _FORGET_PATTERNS already recognises a reset request, and it does
                # so by STRUCTURE — the verb, the optional "all", the optional
                # "my", and then the noun — not by hunting for words anywhere in
                # the sentence. It captures nothing, which is exactly how a reset
                # is distinguished from a named forget here: no capture means no
                # subject was named, so the request is the whole sentence. A
                # second test standing in front of it could only ever disagree
                # with it, and the way it disagreed was to delete everything.
                # Making it stricter would have left the same shape in place for
                # the next sentence that slipped through it.
                #
                # THE RESET DECIDES FROM THE WHOLE REQUEST. "No capture means no
                # subject was named" held only for the words the pattern matched:
                # "clear all my facts about my car" matched as "clear all my
                # facts", the rest was never read, and the request that named the
                # car cleared every stored fact; "clear all my facts except my
                # car" cleared the car it asked to keep. Every stored fact goes
                # only when the request is a lead, the phrase, and after its noun
                # nothing but a closing courtesy. One subject named in front of
                # the phrase or behind its noun makes the request that subject's
                # forget. Anything else is not carried out.
                if pattern is _RESET_RE:
                    before = message[:match.start()]
                    after = message[match.end():]
                    in_front = _LEADING_SUBJECT_RE.fullmatch(before)
                    behind = _RESET_SUBJECT_RE.match(after)
                    if (in_front is None and not _IMPERATIVE_LEAD_RE.fullmatch(before)
                            and not _only_a_request_frame(before)):
                        return _FORGET_DECLINED
                    if in_front is None and behind is None:
                        if _closing_removed(after):
                            return _FORGET_DECLINED
                        if (MemoryManager.asks_whether_it_is_lost(message)
                                or match.group(0).lower().endswith(_SAVED_WORDS)):
                            return _FORGET_DECLINED
                        return "__ALL__"
                    if in_front is not None and (behind is not None
                                                 or _closing_removed(after)):
                        return _FORGET_DECLINED
                    subject = _named_subject((behind or in_front).group(1))
                    if subject is None or _RESET_RE.search(subject):
                        return _FORGET_DECLINED
                    return subject
                # A REQUEST CARRYING THE RESET PHRASE IS NOT CARRIED OUT IN PART.
                # "forget my editor and clear all my memories" captured "my editor
                # and clear all my memories" as one subject. The request asks for
                # two things, one of them every stored fact: neither is done, and
                # the reply says so.
                if _RESET_RE.search(message):
                    return _FORGET_DECLINED
                # A NAMED FORGET IS CARRIED OUT ONLY WHEN IT IS THE WHOLE
                # REQUEST. The decomposer reads "tell me a joke and forget my
                # car" and "forget my car and my editor" as one request, so each
                # reached this parser whole: the first forgot the car and the
                # joke was dropped without a word, and the second took "my car
                # and my editor" as one subject and answered that there was no
                # such memory, saying nothing of either. A forget with a clause
                # in front of it (anything but a lead or a plain request frame),
                # or with a second subject joined to the first, is declined:
                # nothing is forgotten, and the reply names what was not done.
                front = message[:match.start()]
                beside = ""
                if not _only_a_request_frame(front):
                    beside = _clause_in_front(front) or front.strip()
                subject = _named_subject(match.group(1))
                if subject is None:
                    return _ForgetDeclined((), beside) if beside else _FORGET_DECLINED
                # A subject joined to a second, or run past a sentence's end,
                # comes back declined from _named_subject, naming each subject
                # and the request behind the end: the clause in front of the
                # forget is named beside it too.
                if isinstance(subject, _ForgetDeclined):
                    return _ForgetDeclined(subject.subjects, "; ".join(
                        clause for clause in (beside, subject.beside) if clause))
                if beside:
                    return _ForgetDeclined([subject], beside)
                return subject
        return None

    # ── Response formatting ──

    def format_transparency_response(self) -> str:
        """Format all facts for user inspection."""
        facts = self.list_all()
        if not facts:
            return "I don't have any stored memories about you yet."

        lines = [f"I remember {len(facts)} thing{'s' if len(facts) != 1 else ''} about you:\n"]
        for fact in facts:
            lines.append(f"- **{fact.key}**: {fact.value}")
        return "\n".join(lines)

    def format_keeps_a_memory_response(self) -> str:
        """The answer to "do you have a memory?": what is kept and until when,
        then what is held now."""
        return ("Yes. What you ask me to remember, I remember in every "
                "conversation until you ask me to forget it. It is stored on this "
                "machine.\n\n" + self.format_transparency_response())

    def format_how_it_remembers_response(self) -> str:
        """The answer to "will you remember this tomorrow?": what goes from one
        conversation to the next and what stays, then what is held now."""
        return ("What you ask me to remember, I keep for every conversation "
                "until you ask me to forget it. Say \"Remember that my printer "
                "is in the study\", or later \"Forget my printer\".\n\n"
                "Everything else stays in the conversation it was said in: a "
                "new one begins without it. The old one is saved on this "
                "machine. To go on with it, open **Sessions** (☰) in the "
                "browser panel and select its title.\n\n"
                + self.format_transparency_response())

    def format_forget_response(self, subject: str) -> str:
        """Execute a forget request and return the response."""
        if getattr(subject, "two_meanings", False):
            return ("I haven't cleared anything, because that can mean two "
                    "things. To clear what I remember about you, say \"clear all "
                    "my memories\". If you mean this computer's memory (RAM), "
                    "ask \"how do I free up memory\".")
        if subject == _FORGET_DECLINED:
            # Nothing was forgotten or cleared: the reply says so, and how to ask
            # for what the request did not make plain. A request that asked for
            # more than the forget is answered with what it asked for, by name.
            named = getattr(subject, "subjects", ())
            beside = getattr(subject, "beside", "")
            if beside:
                what = (" or ".join(f"\"{s}\"" for s in named) if named
                        else "anything")
                example = f", like \"forget {named[0]}\"" if named else ""
                return (f"I haven't forgotten {what}, and I haven't done the "
                        f"rest of that request either (\"{beside}\"): it asked "
                        f"for more than the forget. Ask for the forget on its "
                        f"own{example}, and for the rest separately.")
            if len(named) > 1:
                return ("I haven't forgotten anything: that names more than one "
                        "thing to forget (" + ", ".join(f"\"{s}\"" for s in named)
                        + f"). Ask me to forget them one at a time, like "
                        f"\"forget {named[0]}\".")
            return ("I haven't forgotten or cleared anything: I couldn't tell "
                    "exactly what to forget from that. Name the one thing to "
                    "forget, or say \"clear all my memories\" on its own to "
                    "clear everything.")
        if subject == "__ALL__":
            count = self.clear_all()
            if count:
                return f"Done. I've cleared all {count} memories."
            return "I don't have any memories to clear."

        gone = self.delete_by_key(subject)
        if not gone:
            # "forget that my car is a blue honda" says the fact in its own
            # words, its name and its value: that one fact goes, and only when
            # the store holds it with that value.
            stated = _STATED_FACT_RE.fullmatch(subject)
            if stated is not None:
                gone = self.delete_by_key(stated.group(1), value=stated.group(2))
        if gone:
            # WHAT WENT IS SAID, by the name each fact was kept under: "forget my
            # name" also takes "company name", and the count alone never said so.
            return (f"Done. I've forgotten {len(gone)} thing{'s' if len(gone) != 1 else ''} "
                    f"about '{subject}': {_first_names(gone, 10)}.")
        reply = f"I don't have any memories about '{subject}'."
        held = [fact.key for fact in self.list_all()]
        if not held:
            return reply
        # NOTHING MATCHED, AND THE PERSON IS TOLD WHAT STAYS. Without it the
        # reply reads as if nothing were held, whatever wording the request
        # used for all of it.
        return (f"{reply} Nothing was forgotten: I still remember {len(held)} "
                f"thing{'s' if len(held) != 1 else ''} about you ({_first_names(held, 5)}). To "
                "clear everything, say \"clear all my memories\".")

    # ── Session awareness ──

    # How many sessions' summary state is held in memory. end_session releases
    # a session's, and a conversation's session is ended at its reset; a
    # conversation that closes without one (a browser tab closed) is not ended
    # until the daemon stops, so without a bound every such conversation would
    # stay held until then.
    _SESSIONS_HELD = 64

    def _hold_session(self, session_id: str) -> None:
        """Room for a session's summary state. Called with ``_db_lock`` held."""
        if session_id in self._session_queries:
            return
        self._session_queries[session_id] = deque(maxlen=10)
        self._session_tools[session_id] = set()
        while len(self._session_queries) > self._SESSIONS_HELD:
            oldest = next(iter(self._session_queries))
            del self._session_queries[oldest]
            self._session_tools.pop(oldest, None)

    def start_session(self) -> str:
        """Start a new session and return its id.

        Every conversation is given a session of its own — the router keeps the
        id on ``ConversationState.memory_session_id`` — and names it on each
        turn it records. ``_current_session_id`` is only the session started
        last, the one a caller that names no session records into.
        """
        session_id = uuid.uuid4().hex[:16]
        with self._db_lock:
            conn = self._get_conn()
            conn.execute(
                "INSERT INTO sessions (session_id, topic, started_at, turn_count) "
                "VALUES (?, ?, ?, 0)",
                (session_id, "", time.time())
            )
            conn.commit()
            self._hold_session(session_id)
            self._open_sessions[session_id] = None
        self._current_session_id = session_id
        logger.info("Session started: %s", session_id)
        return session_id

    def record_turn(self, query: str, tools_used: list[str] | None = None,
                    session_id: str | None = None) -> None:
        """Record a turn in a session, for topic tracking.

        ``session_id`` is the session of the conversation the turn was served
        for, which the router passes on every turn. One manager serves every
        conversation the daemon holds — the desktop bus's and each browser
        connection's — and a turn counted against the session started LAST was
        counted on whichever conversation began most recently: two live
        conversations' turns all landed on one of them. A caller that names no
        session records into the session started last.

        A session that has ENDED takes no more turns. A turn can still arrive
        after its session's end — a routing thread that runs on after its
        browser connection closed, or after the daemon's stop ended the
        sessions — and counting it would change a record that is closed, and
        hold its text for a summary that is never written again. Such a turn
        is not counted, and is reported by the session's name.
        """
        sid = session_id if session_id is not None else getattr(
            self, "_current_session_id", None)
        if sid is None:
            return
        # The beginning of it is kept, without the passwords and keys the record
        # leaves out: read before it is cut, for one cut in two has lost its form.
        query = glass.redact_secret_shapes(query)[:200]
        with self._db_lock:
            conn = self._get_conn()
            ended = conn.execute(
                "SELECT ended_at, end_reason FROM sessions "
                "WHERE session_id = ? AND ended_at IS NOT NULL",
                (sid,)
            ).fetchone()
            if ended is None:
                self._hold_session(sid)
                self._session_queries[sid].append(query)
                if tools_used:
                    self._session_tools[sid].update(tools_used)
                conn.execute(
                    "UPDATE sessions SET turn_count = turn_count + 1 "
                    "WHERE session_id = ?",
                    (sid,)
                )
                conn.commit()
        if ended is not None:
            logger.warning("A turn for the memory session %s was not counted: "
                           "the session ended at %s (%s) before the turn was "
                           "recorded", sid, ended["ended_at"],
                           ended["end_reason"] or "no reason given")
            return
        # M1 (bullet 3): memory WRITE (session turn record).
        glass.emit("decision", "memory_turn", detail={
            "query": query, "tools_used": tools_used or [],
            "session_id": sid})

    def end_session(self, topic_summary: str | None = None,
                    session_id: str | None = None,
                    reason: str | None = None) -> bool:
        """End a session with an optional topic summary.

        ``session_id`` names the session; with none, the session started last.
        If no summary is given, one is generated from that session's own turns.
        ``reason`` is recorded with the end: why the session ended ("reset",
        "daemon stop").

        A session is ended ONCE. The end is written only to a session that has
        not ended, so a second end leaves the first end's time, topic and
        reason as they were. Returns True when this call ended the session, False when it
        had already ended or was never recorded.

        An end the store refuses raises, and the turns the session's topic is
        summarised from are released only once the end is written. Released
        before the write, a refused end left the next end nothing to summarise,
        and that end recorded a session about nothing.
        """
        sid = session_id if session_id is not None else getattr(
            self, "_current_session_id", None)
        if sid is None:
            return False

        if topic_summary is None:
            topic_summary = self._auto_summarize_session(sid)

        with self._db_lock:
            queries = list(self._session_queries.get(sid, ()))
            tools = self._session_tools.get(sid, set())
            conn = self._get_conn()
            try:
                ended = conn.execute(
                    "UPDATE sessions SET topic = ?, queries = ?, tools_used = ?, "
                    "ended_at = ?, end_reason = ? "
                    "WHERE session_id = ? AND ended_at IS NULL",
                    (
                        topic_summary,
                        "\n".join(queries[-10:]),
                        ",".join(tools),
                        time.time(),
                        reason,
                        sid,
                    )
                ).rowcount == 1
                conn.commit()
            except sqlite3.Error:
                # Nothing of the refused end stays open on the connection every
                # other write of this manager shares.
                conn.rollback()
                raise
            self._session_queries.pop(sid, None)
            self._session_tools.pop(sid, None)
            self._open_sessions.pop(sid, None)
        if ended:
            logger.info("Session ended: %s (%s) — topic: %s", sid,
                        reason or "no reason given", topic_summary)
        else:
            logger.info("Session %s not ended again: it has already ended or "
                        "was never recorded", sid)
        return ended

    def end_open_sessions(
            self, reason: str) -> tuple[list[str], list[tuple[str, Exception]]]:
        """End every session this manager started and has not ended.

        The daemon calls this when it stops, so every conversation it served
        has its session ended with ``reason``, each with its own topic. A
        session another process started on the same store is not this
        manager's to end and is left as it is.

        Returns the sessions ended, and each session the store refused with the
        error it raised, for the caller to report; a refused session stays
        open, here and on the store.
        """
        with self._db_lock:
            still_open = list(self._open_sessions)
        ended: list[str] = []
        refused: list[tuple[str, Exception]] = []
        for session_id in still_open:
            try:
                if self.end_session(session_id=session_id, reason=reason):
                    ended.append(session_id)
            except sqlite3.Error as e:
                refused.append((session_id, e))
        return ended, refused

    def get_last_session(self) -> dict | None:
        """Get the most recent completed session for cross-session awareness."""
        with self._db_lock:
            conn = self._get_conn()
            row = conn.execute(
                "SELECT * FROM sessions WHERE ended_at IS NOT NULL "
                "AND topic != '' ORDER BY ended_at DESC LIMIT 1"
            ).fetchone()
            if row:
                return {
                    "session_id": row["session_id"],
                    "topic": row["topic"],
                    "queries": row["queries"],
                    "tools_used": row["tools_used"],
                    "started_at": row["started_at"],
                    "ended_at": row["ended_at"],
                    "turn_count": row["turn_count"],
                }
            return None

    def format_saved_name(self) -> str:
        """Answer only from the person's own name, never another subject's name."""
        try:
            # The extractor preserves key case. A later correction can
            # update an older row, so creation order alone is insufficient.
            with self._db_lock:
                row = self._get_conn().execute(
                    "SELECT value FROM facts WHERE deleted = 0 AND key = 'name' COLLATE NOCASE "
                    "ORDER BY COALESCE(updated_at, created_at) DESC LIMIT 1"
                ).fetchone()
        except sqlite3.Error:
            return "I couldn't read my memory to check your name. Please try again."
        if row:
            return f"I have your name saved as {row['value']}."
        return ("I don't have your name saved. To save it, say "
                "“Remember that my name is …” with your name at the end.")

    def format_welcome_back(self) -> str | None:
        """Format a welcome-back message with context from last session.

        Returns None if no prior session exists.
        """
        last = self.get_last_session()
        if not last or not last["topic"]:
            return None

        elapsed = time.time() - last["ended_at"]
        if elapsed < 60:
            return None

        if elapsed < 3600:
            time_ago = f"{int(elapsed / 60)} minutes ago"
        elif elapsed < 86400:
            time_ago = f"{int(elapsed / 3600)} hours ago"
        else:
            days = int(elapsed / 86400)
            time_ago = f"{days} day{'s' if days != 1 else ''} ago"

        return (f"Welcome back. Last time ({time_ago}) you were "
                f"{last['topic']}. What can I help with?")

    def _auto_summarize_session(self, session_id: str | None = None) -> str:
        """Generate a topic summary from a session's recorded queries."""
        sid = session_id if session_id is not None else getattr(
            self, "_current_session_id", None)
        queries = list(self._session_queries.get(sid, ()))[-5:]
        if not queries:
            return ""

        topics = set()
        for q in queries:
            lower = q.lower()
            if any(w in lower for w in ["disk", "storage", "space"]):
                topics.add("checking disk space")
            elif any(w in lower for w in ["memory", "ram"]):
                topics.add("checking memory usage")
            elif any(w in lower for w in ["service", "systemctl", "restart", "start", "stop"]):
                topics.add("managing services")
            elif any(w in lower for w in ["install", "package", "pkm"]):
                topics.add("managing packages")
            elif any(w in lower for w in ["network", "ip", "dns"]):
                topics.add("checking network")
            elif any(w in lower for w in ["file", "read", "config", "log"]):
                topics.add("working with files")
            elif any(w in lower for w in ["hostname", "kernel", "uptime", "system"]):
                topics.add("checking system info")

        if topics:
            return " and ".join(sorted(topics))
        return "general queries"

    # ── Internal ──

    @staticmethod
    def _row_to_fact(row: sqlite3.Row) -> Fact:
        return Fact(
            fact_id=row["fact_id"],
            key=row["key"],
            value=row["value"],
            category=row["category"],
            source=row["source"],
            confidence=row["confidence"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            deleted=bool(row["deleted"]),
        )


# ── M2b: retrieval-over-verbatim session memory ──────────────────────────────

# Headroom left below the embedding server's reported context, in CHARACTERS.
#
# The comparison is sound one-sided without any margin at all: a token is at
# least one character, so a text of N characters is at most N tokens and a text
# shorter than the context in characters cannot exceed it in tokens. The margin
# exists for the special tokens the model adds around the input, which are not
# in the text being measured. It mirrors llama_manager.EMBED_TOKEN_MARGIN and is
# declared here rather than imported: memory.py does not depend on the manager
# module, and this path must keep working for any embedder callable, including
# one that is not a LlamaManager at all.
EMBED_CHUNK_MARGIN = 8

# How much each chunk repeats of the one before it, in characters.
#
# A hard split can land in the middle of the very sentence a later question is
# about, leaving its two halves in different chunks and its meaning in neither.
# Overlapping the boundary means any span shorter than the overlap survives
# whole in at least one chunk. The cost is bounded and small: one extra chunk
# per ~30 chunks of text at the default budget.
EMBED_CHUNK_OVERLAP = 128


@dataclass
class _IndexedTurn:
    """One completed exchange, embedded for relevance retrieval.

    `vectors` is a LIST of 1-D float32 numpy arrays — one per chunk the exchange
    was split into for embedding. A short exchange has exactly one. A turn is
    scored by its BEST chunk (see retrieve), so a long exchange stays findable by
    anything it said, not only by its opening.

    `user_input`/`response` are the VERBATIM turn and are never chunked,
    shortened or otherwise altered: chunking governs what is EMBEDDED, and the
    verbatim-only invariant (design D2) governs what is stored and quoted back.
    """
    turn_no: int
    vectors: Any  # list[np.ndarray (dim,), float32] — one per embedded chunk
    user_input: str
    response: str


class SessionTurnIndex:
    """M2b Stage B/C — retrieval-over-verbatim session memory (MemGPT, adapted).

    The raw 20-message history window binds only the last ~10 exchanges; an
    antecedent older than that is simply gone (the truncation-lottery), and
    everything inside the window rides along whether relevant or not. This index
    closes the gap WITHOUT the fabrication risk of generative extraction: after
    each completed turn it embeds the verbatim exchange via the dedicated :8081
    embedder and keeps it in an in-memory, session-scoped list; at turn start the
    router asks for the single most relevant PAST exchange the window has already
    lost, and re-presents it VERBATIM as inert quoted context. Because the store
    only ever quotes what was actually said, it CANNOT fabricate memory by
    construction (design D1) — it is verified input, never model output.

    Security/behaviour invariants (design §1.1):
      * Verbatim only — no truncation of turn content anywhere (D2).
      * The retrieved excerpt is handed to the router for LEAST-TRUST, USER-role,
        inert-quoted placement; this class never emits instruction-shaped text (D3).
      * Every index/retrieve/inject/skip/degrade decision emits a glass event (D4).
      * Embedder-down degrades LOUD: retrieve returns None (router falls back to
        the raw window) and `degraded` is surfaced in Status — never a silent
        trust-nothing, never a crash (D5).
      * Indexing runs on ONE bounded worker (depth-1 slot, drop-oldest with a
        glass event) — never thread-per-turn, and the only added inference is a
        milliseconds embed on :8081, zero contention with the chat server (D6).
      * Relevance-selected + threshold-gated + dedup-per-window + capped — no
        standing full dump; a wrong retrieval's blast radius is one turn (D8).

    Not persisted across sessions (cross-session recall stays the explicit-fact
    store); ResetConversation clears it via clear().
    """

    def __init__(self, embedder, *, threshold: float = 0.60,
                 window_turns: int = 10):
        # embedder: Callable[[list[str]], "list[list[float]] | None"] | None —
        # the SAME nomic :8081 client the semantic matcher uses. A None return
        # (server down / malformed) is the degrade signal; this class also guards
        # the call itself so a transient raise degrades identically (never
        # propagates into a turn). None embedder = memory disabled, loudly.
        self._embedder = embedder
        self._threshold = threshold
        # A turn is "outside the raw window" (and thus a valid injection
        # candidate) once at least this many turns have occurred since it — kept
        # in lockstep with the router's raw-history window so injection fires ONLY
        # for material the window has lost, never duplicating what is already in
        # the prompt.
        self._window_turns = max(1, window_turns)
        self._turns: list[_IndexedTurn] = []
        self._surfaced: set[int] = set()   # dedup: never inject the same past turn twice
        self._turn_seq = 0                 # count of turns handed to index_turn()
        # Cache of explicit-fact embeddings, keyed by the verbatim "key: value"
        # text (fact_cache_text — the same string the router builds the ranker's
        # candidate list from). Facts change rarely and persist across
        # conversations, so their vectors are embedded once and reused (a changed
        # fact has new text -> a new key; stale entries are simply never
        # queried). NOT cleared on conversation reset — facts are cross-session,
        # and dropping them every reset would pay to embed them again.
        #
        # A FORGET IS THE EXCEPTION, and it is why this index registers itself
        # below. The cache holds the fact in the user's own words, as the
        # dictionary key; a fact the user has asked InterGen to forget must not
        # still be sitting here, in this conversation or in any other, so the
        # store reaches every live index through the module registry.
        self._fact_vecs: dict[str, Any] = {}
        self._degraded = False             # loud embedder-down flag (Status)
        # Whether the embedder has ever actually ANSWERED. Distinct from
        # _degraded, which only becomes True once an attempt has FAILED, and
        # from the index object merely existing.
        #
        # Without this there is no way to tell "the embedder is up" from "the
        # embedder has never been asked": both read as not-degraded, and the
        # user surface reported "session recall active" on the strength of an
        # index object having been constructed. On a machine where the embedder
        # never came up at all, that sentence was shown until the first recall
        # was attempted and failed — which is precisely the window in which a
        # user is deciding whether to trust it.
        self._verified = False
        # Wall time of the last successful index write, or None. With the two
        # counts (turns_seen / indexed_count) this is what the status surface
        # renders: what the index MEASURED, never a cause it did not observe
        # (status once blamed an embedder that had answered scores of requests
        # for an index that had simply never been asked).
        self._last_indexed_at: float | None = None
        self._lock = threading.Lock()
        # The numeric library this worker needs is imported when this MODULE is
        # imported, not on the worker's first call, so the first indexed
        # exchange on a machine costs what every later one costs (see the
        # guarded import at the top of this file and the numbers beside it).
        #
        # Bounded worker: ONE daemon thread drains a bounded FIFO queue. The
        # design specified a depth-1 drop-oldest slot; measured, that dropped 26
        # of 30 turns under a burst faster than the embed (which would break the
        # truncation-lottery recovery this exists for, and the rapid-fire battery),
        # so this uses a small bounded FIFO instead — still ONE bounded worker,
        # still off the hot path, but it preserves turns under normal + moderate
        # load and drops OLDEST (favouring recency) only past a pathological cap
        # that human-paced turns never approach. daemon=True so it never blocks
        # process exit.
        self._queue: deque = deque()
        self._cv = threading.Condition(self._lock)
        self._stopped = False
        self._worker = threading.Thread(target=self._drain, name="m2b-index",
                                        daemon=True)
        self._worker.start()
        # Last, so a half-built index is never handed a forget: everything the
        # drop methods touch exists by this line.
        _register_live_index(self)

    # Bounded backlog cap. Turns are human-paced (seconds apart) and the embed is
    # milliseconds, so the queue sits near-empty in practice; this only bounds a
    # pathological burst so the index can never grow without limit.
    _QUEUE_MAX = 256

    @property
    def degraded(self) -> bool:
        """True once an embed attempt found the embedder unreachable/malformed.
        Surfaced in daemon Status so a degraded memory path is never silent."""
        with self._lock:
            return self._degraded

    @property
    def verified(self) -> bool:
        """True once the embedder has actually answered at least once.

        This is the difference between "session recall works" and "session
        recall is configured". Only a MEASURED success sets it, so a status
        surface can say what it observed rather than what it hoped.
        """
        with self._lock:
            return self._verified

    @property
    def indexed_count(self) -> int:
        """How many exchanges this index holds — successful embeds only."""
        with self._lock:
            return len(self._turns)

    @property
    def turns_seen(self) -> int:
        """How many exchanges were handed to :meth:`index_turn`. The
        difference from :attr:`indexed_count` is what is pending or failed."""
        with self._lock:
            return self._turn_seq

    @property
    def last_indexed_at(self) -> float | None:
        """Wall time (``time.time()``) of the last successful index write."""
        with self._lock:
            return self._last_indexed_at

    def _embed_one(self, text: str):
        """Embed a single text -> 1-D float32 np.ndarray, or None (degrade).

        Mirrors semantic._embed's fail-to-None discipline so a down or malformed
        embedder degrades this whole path rather than raising into a turn."""
        if self._embedder is None:
            return None
        try:
            vectors = self._embedder([text])
        except Exception as e:  # transient conn error / malformed server response
            logger.warning("SessionTurnIndex: embedder raised (%s); degrading",
                           type(e).__name__)
            return None
        if not vectors:
            return None
        if np is None:
            return None
        try:
            arr = np.asarray(vectors, dtype=np.float32)
        except (ValueError, TypeError) as e:
            logger.warning("SessionTurnIndex: malformed embedding shape (%s); "
                           "degrading", type(e).__name__)
            return None
        if arr.ndim != 2 or arr.shape[0] < 1 or arr.shape[1] < 1:
            return None
        return arr[0]

    def _embed_budget(self) -> int:
        """Characters this embedding server can take, or 0 for 'do not bound'.

        The number comes from the SERVER, not from this module: the router is
        wired with a LlamaManager's bound `.embed` method (dbus_daemon.py passes
        `self._embed_llama.embed`), so the manager — and its `context_size`, the
        value it started llama-server with — is reachable through the callable's
        `__self__`. Asking it is the difference between a bound that is true of
        the machine in front of us and a constant that happens to be right.

        Returns 0 when there is nothing to ask (a plain function embedder, a
        manager that has never started, a non-integer answer). 0 means the text
        is handed over whole, which is the behaviour that shipped: this method
        can make the path stricter, never more fragile than it was.
        """
        owner = getattr(self._embedder, "__self__", None)
        if owner is None:
            return 0
        try:
            limit = owner.context_size
        except Exception:  # noqa: BLE001 — a property that raises is 'no answer'
            return 0
        if not isinstance(limit, int) or isinstance(limit, bool) or limit <= 0:
            return 0
        return max(1, limit - EMBED_CHUNK_MARGIN)

    @staticmethod
    def _chunks(text: str, budget: int) -> list[str]:
        """Split `text` into overlapping pieces that each fit `budget`.

        `budget <= 0` means no bound was available, so the text is returned as
        one piece exactly as it was handed in. A text already inside the budget
        is likewise returned untouched — the common case, and it must stay a
        single embed of the exact string the shipped code sent.
        """
        if budget <= 0 or len(text) <= budget:
            return [text]
        # Overlap can never consume the whole budget, or the window would stop
        # advancing and this would not terminate.
        overlap = min(EMBED_CHUNK_OVERLAP, budget // 2)
        step = budget - overlap
        out: list[str] = []
        start = 0
        while start < len(text):
            out.append(text[start:start + budget])
            start += step
        return out

    def _embed_chunks(self, texts: list[str]) -> list | None:
        """Embed several texts in ONE call -> list of 1-D float32 arrays, or None.

        Same fail-to-None discipline as _embed_one: a down or malformed embedder
        degrades this whole path rather than raising into a turn. One call rather
        than one per chunk keeps a long exchange at the same single round trip a
        short one costs.
        """
        if self._embedder is None or not texts:
            return None
        try:
            vectors = self._embedder(list(texts))
        except Exception as e:  # transient conn error / malformed server response
            logger.warning("SessionTurnIndex: embedder raised (%s); degrading",
                           type(e).__name__)
            return None
        if not vectors:
            return None
        if np is None:
            return None
        try:
            arr = np.asarray(vectors, dtype=np.float32)
        except (ValueError, TypeError) as e:
            logger.warning("SessionTurnIndex: malformed embedding shape (%s); "
                           "degrading", type(e).__name__)
            return None
        # Distrust the shape as _embed_one does, and additionally require one
        # vector per text: a server that answered a 6-chunk request with 2
        # vectors has not embedded this turn, and silently indexing the two would
        # make part of the exchange unfindable without saying so.
        if arr.ndim != 2 or arr.shape[0] != len(texts) or arr.shape[1] < 1:
            logger.warning("SessionTurnIndex: embedder returned %s vectors for "
                           "%d chunks; degrading",
                           getattr(arr, "shape", "?"), len(texts))
            return None
        return [arr[i] for i in range(arr.shape[0])]

    def index_turn(self, user_input: str, response: str) -> None:
        """Stage B: queue a completed exchange for background embedding.

        Assigns the turn its monotonic number NOW (so ordering is stable even if
        the embed lands later), then appends it to the bounded FIFO worker queue
        (cap _QUEUE_MAX; only once the cap is reached is the OLDEST pending turn
        dropped — favouring recency — with a glass event, so a burst never piles
        up unboundedly). Returns immediately; the embed happens off the hot path.

        (The design's literal depth-1 slot dropped 26/30 turns under a rapid-fire
        burst, breaking both the out-of-window recovery the index exists for and
        the reset-enabled battery; the bounded FIFO is the evidence-grounded
        deviation recorded in the package.yml r33 changelog.)"""
        if self._embedder is None:
            return
        # The worker thread does not inherit the turn's ContextVars, so the
        # rows it writes for this exchange — indexed, index_chunked,
        # index_degraded, recovered — carried the placeholder identifier and
        # could not be joined to the turn that produced them: one unjoinable
        # row per served turn in the user's record, refused by the installed
        # trace-integrity gate (measured 2026-09-11 on the validation laptop
        # on the run AFTER the one that wrote it). The turn is named HERE,
        # where it is known, and carried with the exchange to the worker.
        turn_id = glass.current_turn_id()
        iface = glass._current_iface.get() or ""
        with self._cv:
            self._turn_seq += 1
            turn_no = self._turn_seq
            dropped = None
            if len(self._queue) >= self._QUEUE_MAX:
                dropped = self._queue.popleft()  # drop OLDEST — favour recency
            self._queue.append((turn_no, user_input, response, turn_id, iface))
            self._cv.notify()
        if dropped is not None:
            glass.emit("memory", "index_drop_oldest", detail={
                "dropped_turn_no": dropped[0], "queued_turn_no": turn_no,
                "queue_cap": self._QUEUE_MAX})
        glass.emit("memory", "index_enqueue", detail={"turn_no": turn_no})

    def _drain(self) -> None:
        """Bounded worker loop: embed the pending exchange and append it.

        A stop DRAINS what is already queued rather than dropping it. An
        exchange handed to index_turn() before the stop is an exchange the
        caller was told would be indexed, and discarding it silently at
        shutdown would make the index's own count untrue with nothing in the
        record to say so. stop() bounds the wait and says so when it expires,
        so the drain can never hold a shutdown open indefinitely; clear() is
        how a caller actually throws queued work away.
        """
        while True:
            with self._cv:
                while not self._queue and not self._stopped:
                    self._cv.wait()
                if not self._queue:
                    return
                turn_no, user_input, response, turn_id, iface = self._queue.popleft()
            # Every row this exchange writes names the turn it came from (see
            # index_turn). Outside any turn the scope is a no-op binding of "".
            with glass.scope(turn_id, iface) if turn_id else contextlib.nullcontext():
                self._index_one(turn_no, user_input, response)

    def _index_one(self, turn_no: int, user_input: str, response: str) -> None:
        """Embed one exchange and append it; the caller has bound the turn."""
        # Embed OUTSIDE the lock (the :8081 round-trip must not block
        # index_turn / retrieve). Index user + response together so a turn is
        # retrievable by either side of the exchange.
        #
        # Bounded by what the SERVER said it can take. Handing over more than
        # that does not fail loudly: the embedding client shortens it and
        # drops the tail, so everything past the context becomes unfindable
        # while the turn still reports as indexed — the truncation-lottery
        # this index exists to close, one layer down. Splitting here instead
        # keeps every part of a long exchange retrievable, and the verbatim
        # text stored below is untouched by the split (design D2).
        combined = f"{user_input}\n{response}"
        pieces = self._chunks(combined, self._embed_budget())
        vecs = self._embed_chunks(pieces)
        with self._lock:
            if not vecs:
                self._degraded = True
                glass.emit("memory", "index_degraded", detail={
                    "turn_no": turn_no,
                    "reason": "embedder unavailable/malformed"})
                return
            was_degraded = self._degraded
            self._degraded = False
            # A success here is the only proof the embedder is actually up.
            self._verified = True
            self._turns.append(_IndexedTurn(
                turn_no=turn_no, vectors=vecs,
                user_input=user_input, response=response))
            self._last_indexed_at = time.time()
            indexed = len(self._turns)
        if len(pieces) > 1:
            glass.emit("memory", "index_chunked", detail={
                "turn_no": turn_no, "chars": len(combined),
                "chunks": len(pieces), "budget": self._embed_budget()})
        if was_degraded:
            glass.emit("memory", "recovered", detail={
                "reason": "embed succeeded after a degraded window",
                "stage": "index"})
        glass.emit("memory", "indexed", detail={
            "turn_no": turn_no, "indexed_total": indexed})

    def retrieve(self, query: str, query_vector=None):
        """Stage C: the single most relevant PAST exchange the raw window lost.

        Returns an _IndexedTurn (verbatim) above threshold and not yet surfaced
        this session, else None. `query_vector` (a 1-D float32 array) may be
        passed to REUSE the vector the semantic matcher already computed for this
        turn — making the marginal cost zero on that path; otherwise the query is
        embedded here. Embedder down / no candidates / below threshold all return
        None (the router falls back to the raw window), each glass-logged."""
        with self._lock:
            # Candidates: turns far enough back to have left the raw window, and
            # not already injected this session (dedup).
            cutoff = self._turn_seq - self._window_turns
            candidates = [t for t in self._turns
                          if t.turn_no <= cutoff and t.turn_no not in self._surfaced]
        if not candidates:
            glass.emit("memory", "skip", detail={"reason": "no_candidates_outside_window"})
            return None
        qv = query_vector
        if qv is None:
            qv = self._embed_one(query)
        if qv is None:
            with self._lock:
                self._degraded = True
            glass.emit("memory", "degraded", detail={
                "reason": "query embed unavailable", "stage": "retrieve"})
            return None
        # Self-healing: a successful embed is live proof the embedder is back, so
        # it CLEARS the flag here exactly as the indexer does on its own success
        # path. Without this the flag was write-only on this route — set on
        # failure, never reset — so one cold-start timeout during model warm-up
        # latched the Status banner for the life of the daemon while every
        # subsequent embed returned 200. Reported against r109. The direction is
        # truthful state, not quieter state: the next genuine failure sets it
        # again just as loudly.
        elif query_vector is None:
            self._note_embed_success("retrieve")
        if np is None:
            return None
        try:
            q = np.asarray(qv, dtype=np.float32).reshape(-1)
            qn = float(np.linalg.norm(q))
            if qn == 0.0:
                glass.emit("memory", "skip", detail={"reason": "zero_query_vector"})
                return None
            best = None
            best_score = -1.0
            for t in candidates:
                # A turn is scored by its BEST chunk. A long exchange was split
                # to fit the embedding server, and the part that answers this
                # question may live in any one piece; taking the maximum makes
                # the turn findable by anything it said. It does NOT make it
                # easier to match overall — each chunk is compared on its own
                # merits against the same threshold, so a turn that never
                # discussed the subject still has no chunk that scores.
                for v in t.vectors:
                    vn = float(np.linalg.norm(v))
                    if vn == 0.0:
                        continue
                    score = float(np.dot(q, v) / (qn * vn))
                    if score > best_score:
                        best_score, best = score, t
        except Exception as e:
            # Numpy math must never take down a turn — degrade to raw window.
            logger.warning("SessionTurnIndex.retrieve: scoring failed (%s); "
                           "degrading", type(e).__name__)
            glass.emit("memory", "degraded", detail={
                "reason": f"scoring_error:{type(e).__name__}", "stage": "retrieve"})
            return None
        if best is None or best_score < self._threshold:
            glass.emit("memory", "skip", detail={
                "top_score": round(best_score, 4),
                "threshold": self._threshold,
                "candidates": len(candidates)})
            return None
        with self._lock:
            self._surfaced.add(best.turn_no)
        glass.emit("memory", "inject", detail={
            "turn_no": best.turn_no, "score": round(best_score, 4),
            "threshold": self._threshold})
        return best

    def embed_query(self, query: str):
        """Embed the incoming query ONCE so both the turn-retrieve and the
        fact-retrieve can share the vector — one :8081 call per turn, not two
        (design §3 budget). Returns a 1-D float32 array, or None on embedder-down
        (sets the loud degraded flag + a glass event; the router then falls back
        to the raw window for both)."""
        qv = self._embed_one(query)
        if qv is None:
            with self._lock:
                self._degraded = True
            glass.emit("memory", "degraded", detail={
                "reason": "query embed unavailable", "stage": "embed_query"})
        else:
            # The per-turn embed runs on EVERY turn, so it is the route that
            # actually observes recovery first; clearing here is what makes
            # Status self-heal without waiting for a background index drain.
            self._note_embed_success("embed_query")
        return qv

    def _note_embed_success(self, stage: str) -> None:
        """Record a live successful embed, clearing the loud degraded flag.

        Only emits the recovery event on an actual transition, so a healthy
        daemon does not spam the glass log every turn.
        """
        with self._lock:
            was = self._degraded
            self._degraded = False
            # A success here is the only proof the embedder is actually up.
            self._verified = True
        if was:
            glass.emit("memory", "recovered", detail={
                "reason": "embed succeeded after a degraded window",
                "stage": stage})

    def retrieve_facts(self, query_vector, facts, *, max_facts: int = 2):
        """The `max_facts` explicitly-stored facts most relevant to the query,
        above threshold — relevance-selected + capped, never a standing dump (D8).

        `facts`: list of (fact_id, text) where text is the VERBATIM "key: value"
        the user stored, spelled by fact_cache_text so the cache, the candidate
        list and a forget all name a fact the same way. Fact vectors are embedded
        lazily and cached; the query vector is REUSED (no extra query embed). Returns list[str] of the verbatim
        fact texts (<= max_facts), or [] on embedder-down / nothing relevant."""
        if query_vector is None or not facts:
            return []
        if np is None:
            return []
        try:
            q = np.asarray(query_vector, dtype=np.float32).reshape(-1)
            qn = float(np.linalg.norm(q))
            if qn == 0.0:
                return []
            scored = []
            best_all = None
            for _fid, text in facts:
                with self._lock:
                    v = self._fact_vecs.get(text)
                if v is None:
                    v = self._embed_one(text)
                    if v is None:
                        continue  # transient embed miss on this fact — stay robust
                    with self._lock:
                        self._fact_vecs[text] = v
                vn = float(np.linalg.norm(v))
                if vn == 0.0:
                    continue
                score = float(np.dot(q, v) / (qn * vn))
                if best_all is None or score > best_all:
                    best_all = score
                if score >= self._threshold:
                    scored.append((score, text))
        except Exception as e:
            logger.warning("SessionTurnIndex.retrieve_facts: scoring failed (%s); "
                           "degrading", type(e).__name__)
            glass.emit("memory", "facts_degraded", detail={"reason": type(e).__name__})
            return []
        scored.sort(key=lambda x: x[0], reverse=True)
        chosen = [t for _, t in scored[:max(1, max_facts)]]
        if chosen:
            glass.emit("memory", "facts_inject", detail={
                "count": len(chosen), "top_score": round(scored[0][0], 4),
                "threshold": self._threshold})
        else:
            glass.emit("memory", "facts_skip", detail={
                "candidates": len(facts),
                "top_score": (round(best_all, 4) if best_all is not None else None),
                "threshold": self._threshold})
        return chosen

    def forget_facts(self, texts) -> int:
        """Drop the cached vectors of facts the user asked InterGen to forget.

        Named exactly, never by resemblance: `texts` are the "key: value"
        strings of the rows the store just removed, so a fact the user did NOT
        name keeps its vector and the next turn does not pay to embed it again.
        Returns the number of entries this index actually held."""
        dropped = 0
        with self._lock:
            for text in texts:
                if self._fact_vecs.pop(text, None) is not None:
                    dropped += 1
        return dropped

    def forget_all_facts(self) -> int:
        """Drop every cached fact vector (the user cleared all their memories).
        Returns the number of entries this index was holding."""
        with self._lock:
            count = len(self._fact_vecs)
            self._fact_vecs.clear()
        return count

    def clear(self) -> None:
        """Drop the whole session index + dedup set (ResetConversation). The
        worker thread stays alive across conversations.

        `verified` and `degraded` are NOT touched. They record what the
        embedder was last observed to do, which is a fact about the machine,
        not about the conversation, and a reset performs no embed. This used
        to set both as if an embed had just answered: on a machine whose
        embedder had never come up, ending one conversation made Status
        report it verified and the CLI print "session recall active"; on one
        whose embedder had answered once and then gone down, the reset turned
        "MEMORY DEGRADED" back into "session recall active". The next real
        embed still settles both, as it always did (_index_one and
        _note_embed_success).

        The fact-vector cache is deliberately KEPT: facts are cross-session, so
        ending a conversation is not a reason to pay to embed them again. What
        the user forgets leaves through forget_facts(), which is a different
        question from ending a conversation."""
        with self._lock:
            n = len(self._turns)
            self._turns.clear()
            self._surfaced.clear()
            self._turn_seq = 0
            self._queue.clear()
        glass.emit("memory", "index_cleared", detail={"dropped": n})

    def stop(self, timeout: float = 5.0) -> None:
        """Stop the worker thread and WAIT for it (clean shutdown / tests).

        WAITING IS THE POINT. This used to set the flag, wake the worker and
        return, which left a worker that was mid-embed still running with rows
        left to write. Where those rows landed was decided by whatever the
        trace pointed at by the time they were written — the record of a
        conversation that had already been torn down, or, in a test process,
        the next test's record. Measured 2026-09-18 on a full
        suite run at tree 3e394c54c executing concurrently with a second suite
        run: one memory test read two "indexed" rows where one exchange had
        been indexed, the extra row belonging to an index whose test had
        already finished.

        The wait is BOUNDED by `timeout` seconds and LOUD when it expires: an
        embedder that never answers costs a stated timeout and a glass row
        naming it, never a shutdown that will not finish. Calling stop() from
        the worker itself returns at once rather than waiting on the thread it
        is running in.
        """
        with self._cv:
            self._stopped = True
            self._cv.notify_all()
        worker = self._worker
        if worker is threading.current_thread():
            return
        worker.join(timeout)
        if worker.is_alive():
            glass.emit("memory", "index_stop_timeout", detail={
                "timeout_s": timeout,
                "reason": "the index worker was still running when the stop "
                          "gave up waiting; anything it has left to write "
                          "lands after this point"})
