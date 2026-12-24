"""What the routes that read this machine share: the words of a request, and
how an answer is given.

A route's subjects are a table: a row is (its name, the phrases a person says
for it, the words beside it that make it another subject). The first row that
one of its phrases names, and none of its other words, is what is asked. A
phrase is read by whole words, and a plural s is tried on its last word.
"""

from __future__ import annotations

import re

from intergen import router as walk
from intergen.intents import another_place_named

_SPELLINGS = ((re.compile(r"\bwi[- ]fi\b"), "wifi"),
              (re.compile(r"\bblue tooth\b"), "bluetooth"),
              (re.compile(r"\bweb ?cam"), "webcam"))
_WORD = re.compile(r"[a-z0-9]+(?:['’][a-z]+)?")
# A request that holds one of these asks for advice, a purchase, a cause or a
# way, which no reading answers.
_NO_READING = ("should", "best", "better", "recommend", "buy", "why", "how to",
               "how do i", "how can i", "how do you", "how would", "driver",
               "what is a", "what's a", "what does", "mean")
# A closing phrase that is read as another place and names a part of this one:
# "over bluetooth", "at the back".
_OF_THIS_MACHINE = ("bluetooth", "usb", "wifi", "cable", "port", "back", "front", "side")


def said(typed: str) -> str:
    """The words of a request in lower case, a space at each side."""
    text = typed.lower()
    for spelled, word in _SPELLINGS:
        text = spelled.sub(word, text)
    return " " + " ".join(_WORD.findall(text)) + " "


def holds(words: str, phrases: tuple[str, ...]) -> bool:
    """Whether one of the phrases stands in the words, or its plural."""
    return any(f" {phrase} " in words or f" {phrase}s " in words
               for phrase in phrases)


def open_words(typed: str) -> str | None:
    """The words of a request that a reading of this machine may answer, or
    None: one for advice, a cause or a way, or about another machine or place."""
    words, place = said(typed), another_place_named(typed)
    # "without running any commands" closes a request as a place does.
    if holds(words, _NO_READING) or (
            place is not None and not place.startswith("without ")
            and not holds(said(place), _OF_THIS_MACHINE)):
        return None
    return words


def subject(typed: str, rows: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...]
            ) -> str | None:
    """The name of the row that the request asks about, or None: no row, or a
    request that no reading answers."""
    words = open_words(typed)
    return None if words is None else next(
        (name for name, phrases, others in rows
         if holds(words, phrases) and not holds(words, others)), None)


def yes_or_no(words: str) -> bool:
    """Whether the words ask a question that yes or no opens the answer to."""
    return bool(re.search(r"^ (?:(?:hey|so|and|ok|okay|well|please|plaese) )*"
                          r"(?:is|are|am|do|does|did|has|have|any) ", words))


def gib(size: int) -> str:
    """A size as the memory and the file systems count it."""
    return f"{size / 2**30:.1f} GiB" if size >= 2**30 else f"{size / 2**20:.0f} MiB"


def ran_nothing(router: walk.ConversationRouter, what: str) -> str | None:
    """Where the request forbids running a command: that ``what`` was not read
    and how to have it. None where it forbids nothing."""
    if not getattr(router, "_turn_forbids_tools", False):
        return None
    return (f"As you asked, I ran nothing, so I have not read {what}. Ask again without "
            "that and I will read it.")


def listed(names: list[str]) -> str:
    """Names as a sentence holds them: one, two and three, or the first eight
    and how many more."""
    if len(names) > 8:
        names = names[:8] + [f"{len(names) - 8} more"]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def answered(router: walk.ConversationRouter, turn: walk._LadderTurn, text: str,
             reading: str) -> walk.RouteResult:
    """The answer, given as the direct answer gives one: composed by code from
    a reading of this machine, with no model."""
    return router._direct_answer_result(
        turn.user_input, text, reading, "local", turn.t0,
        linkage=walk.AnswerLinkage(kind="code", renderer=reading))
