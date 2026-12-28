# SPDX-License-Identifier: GPL-3.0-or-later
"""Use the manual's embedding index to select an existing local reading.

Only a fixed question from this module reaches a reader. Neither a neighbour's
wording nor words from the request are used as a command or a program name.
"""
from __future__ import annotations

from functools import lru_cache
import json
import logging
import math
from pathlib import Path
import re

from intergen import howto
from intergen.class_routes import asked, disks
from intergen.intents import own_account_arm

logger = logging.getLogger(__name__)
DATA = Path(__file__).resolve().parent / "data" / "reading-questions.json"

ROUTES = {
    "home-backup": ("this_system", "when was my last backup"),
    "restore-point": ("this_system", "when was the last restore point made"),
    "microphone": ("attached_devices", "do i have a microphone"),
    "internal-microphone": ("attached_devices", "is there a built-in microphone"),
    "external-microphone": ("attached_devices", "is there a mic plugged in"),
    "local-users": ("account", "list local user accounts"),
    "other-users": ("account", "who else has an account here"),
    "user-count": ("account", "how many users are on this computer"),
    "guest-account": ("account", "is there a guest account"),
    "my-groups": ("account", "what groups is my user in"),
    "administrator": ("account", "does my user have sudo on this machine"),
    "system-language": ("this_system", "what is my system language"),
    "session-locale": ("this_system", "what's my locale"),
    "menu-language": ("this_system", "what language are my menus set to"),
    "last-boot": ("machine_state", "when did i last restart"),
    "last-shutdown": ("earlier_run", "when was the last shutdown"),
    "root-encryption": ("disks", "is my disk encrypted"),
}

# A strong subject match tells us what to read, never what the value is.
_BACKUPS = "I couldn't read the backup history, so check the timeline in Chronicle."
_SOUND = "I couldn't read the microphone inputs, so check Settings → Sound → Input Device."
_USERS = "I couldn't read the local accounts, so check Settings → System → Users."
_LANGUAGE = "I couldn't read the language setting, so check Settings → System → Region & Language."
_UNAVAILABLE = {
    "home-backup": _BACKUPS,
    "restore-point": "I couldn't read the restore point history, so check the timeline in Chronicle.",
    "microphone": _SOUND,
    "internal-microphone": _SOUND,
    "external-microphone": _SOUND,
    "local-users": _USERS,
    "other-users": _USERS,
    "user-count": _USERS,
    "guest-account": _USERS,
    "my-groups": "I couldn't read your groups, so run `id` in a terminal to list them.",
    "administrator": "I couldn't read your account's groups, so run `id -nG` in a terminal and look for wheel.",
    "system-language": _LANGUAGE,
    "session-locale": "I couldn't read the current locale, so run `locale` in a terminal to check it.",
    "menu-language": _LANGUAGE,
    "last-boot": "I couldn't read the last start time, so check it in a terminal with `uptime -s`.",
    "last-shutdown": "I couldn't read the last shutdown time, so check the record with `last -x shutdown` in a terminal.",
    "root-encryption": "I couldn't read the root drive's encryption status, so check its layout with `lsblk -f`.",
}

# Instructions, explanations and compound requests cannot be selected by
# resemblance. The remaining words must belong to the named subject.
_ASK = re.compile(
    r"(?:(?:please |hey )?(?:can you |could you )?)"
    r"(?:is|are|am|has|have|did|was|were|does|do|who|what|which|when|show|list|tell|check|count|"
    r"can (?:i|my|this|the)|how (?:many|long|old|recent))\b")
_MARKS = re.compile(r"[^a-z0-9' -]|-(?![a-z])")


def _phrases(terms: str) -> tuple[str, ...]:
    return tuple(f" {term} " for term in terms.split("|") if term)


@lru_cache(maxsize=1)
def _rules():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    common = set(data["common"].split())
    rules, entries = {}, []
    for row in data["readings"]:
        name = row["id"]
        examples = tuple(row["triggers"])
        if name in rules or name not in ROUTES or not 8 <= len(set(examples)) == len(examples) <= 10:
            raise ValueError("invalid local reading examples")
        must = [_phrases(group) for group in row["must"]]
        avoid = _phrases(row["exclude"])
        if not must or not all(must) or not avoid:
            raise ValueError("missing local reading scope")
        words = set(" ".join(examples).replace("-", " ").split())
        for group in must:
            words.update(" ".join(group).split())
        rules[name] = (must, avoid, words | common)
        entries.append(howto.HowtoEntry(name, "local", examples, "", ""))
    if rules.keys() != ROUTES.keys():
        raise ValueError("incomplete reading index")
    return _phrases(data["exclude"]), rules, tuple(entries)


def candidates(text: str) -> set[str]:
    words = " ".join(text.casefold().replace("’", "'").strip(" .?!").split())
    if not _ASK.match(words) or _MARKS.search(words):
        return set()
    tokens = words.replace("-", " ").split()
    phrase = " " + " ".join(tokens) + " "
    excluded, rules, _ = _rules()
    if any(term in phrase for term in excluded):
        return set()
    return {name for name, (must, avoid, vocabulary) in rules.items()
            if all(any(term in phrase for term in group) for group in must)
            and not any(term in phrase for term in avoid)
            and vocabulary.issuperset(tokens)}


def match(manual: howto.HowtoCorpus | None, text: str) -> str | None:
    """Both retrievals must use the same valid vector and the manual wins ties."""
    if not isinstance(manual, howto.HowtoCorpus) or manual._embeddings is None or not manual._embedder:
        return None
    try:
        allowed = candidates(text)
        if not allowed or manual.own_question(text) is not None:
            return None
        index = getattr(manual, "_local_readings", None)
        if index is None:
            index = howto.HowtoCorpus(embedder=manual._embedder, entries=_rules()[2])
            if index._embeddings is None:
                return None
            manual._local_readings = index
        vectors = manual._embedder([text])
        if vectors is None or len(vectors) != 1:
            return None
        vector = vectors[0]
        if (len(vector) != index._embeddings.shape[1] or len(vector) != manual._embeddings.shape[1]
                or not all(map(math.isfinite, vector)) or not any(vector)):
            return None
        entry, score = index.retrieve(text, strong=True, vector=vector, accept=lambda e: e.id in allowed)
        if not entry or not math.isfinite(score) or score <= howto.STRONG_THRESHOLD:
            return None
        _, book = manual.retrieve(text, strong=True, vector=vector)
        return entry.id if math.isfinite(book) and score > book else None
    except (OSError, ValueError, TypeError, IndexError, KeyError, RuntimeError) as exc:
        logger.warning("Local reading comparison unavailable (%s)", type(exc).__name__)
        return None


def answer(router, turn, text):  # noqa: ANN001, ANN201
    if (getattr(router, "_turn_forbids_tools", False) or own_account_arm(text)
            or getattr(turn, "change_step", None) or getattr(turn, "at_risk", None)):
        return None
    name = match(getattr(router, "_howto", None), text)
    if name is None:
        return None
    route, question = ROUTES[name]
    if route == "disks":
        state = disks.encryption(question)
        if state:
            return asked.answered(router, turn, state, route)
    else:
        result = router._class_route(route, turn, question)
        if result is not None:
            return result
    return asked.answered(router, turn, _UNAVAILABLE[name], route)
