"""What the routes that read this machine share: the words of a request, and
how an answer is given.

A ROUTE ANSWERS ONLY WHAT IT READS. Its subjects are a table: a row is (its
name, the phrases a person says for it, the words that may stand beside them).
The first row is asked that one of its phrases names and that knows EVERY
other word of the request, as one of its own or as one that only asks
(_ASKING). "Is my wifi on?" is a link's state; "is my wifi secure?" holds a
word no row knows, so no route answers it: that the thing is there says
nothing of whether it is safe, encrypted, up to date or watched, and an answer
would read as a check that nobody made. A word belongs in a row only where the
row's reading answers it.

NO ANSWER OPENS WITH YES OR NO: it says what was read.
"""

from __future__ import annotations

import re

from intergen import router as walk

_SPELLINGS = ((re.compile(r"\bwi[- ]fi\b"), "wifi"),
              (re.compile(r"\bblue tooth\b"), "bluetooth"),
              (re.compile(r"\bweb ?cam"), "webcam"),
              (re.compile(r"\bwhat(?: i|')?s\b"), "what's"),
              (re.compile(r"\bhow(?: i|')?s\b"), "how's"))
_WORD = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")
# What stands in a request and asks nothing of its subject: an opening, this
# machine as the place or the owner, the time, and a wish that no command runs.
_ASIDE = re.compile(
    r"^(?: (?:hey|hi|so|and|ok|okay|well|please|plaese))+(?= )"
    r"| (?:can|could|would) you(?= )| do you know(?= )| how(?= (?:many|much) )"
    r"| (?:right now|at the moment|(?:on|in) here)(?= )"
    r"| what's the (?:current )?(?:status|state) of(?= )| what's(?=(?: \S+)* (?:status|state) )"
    r"| (?:(?:on|in|to|with|of|for|at|from|by) )?(?:this|my|the|our) "
    r"(?:machine|computer|laptop|pc|box|system|desktop|notebook)(?= )(?! monitor )"
    r"| (?:without (?:running|using)|(?:don't|do not) (?:run|use)|no)(?: (?:any|a|the))? (?:commands?|tools?)(?= )")
# The words that ask and name nothing. None of them is a property: "right" and
# "well" stand above, where they are none, and "can" asks what is possible.
_ASKING = frozenset(
    "tell show give list check know if whether me us i we my our the a an any some all this that these those it its "
    "there here is are am do does have has got to in at with by of for about and or many number count now currently "
    "current today still already just please immediately".split())
# "What is a dns server", "what does a webcam do": what a thing is at all.
_WHAT_IT_IS = re.compile(r" what's(?: an?)? (.+) $")
_WHAT_IT_DOES = re.compile(r" what (?:does|do(?! (?:i|we) )) ")


def said(typed: str) -> str:
    """The words of a request in lower case, a space at each side."""
    text = typed.lower().replace("’", "'")
    for spelled, word in _SPELLINGS:
        text = spelled.sub(word, text)
    return " " + " ".join(_WORD.findall(text)) + " "


def holds(words: str, phrases: tuple[str, ...]) -> bool:
    """Whether one of the phrases stands in the words, or its plural."""
    return any(f" {phrase} " in words or f" {phrase}s " in words
               for phrase in phrases)


def bare(words: str) -> str:
    """The words of a request without its opening and what else stands aside."""
    return _ASIDE.sub("", words)


def asks_only(words: str, known: tuple[str, ...]) -> bool:
    """Whether every word of a request asks or is one of ``known``, alone or
    in the plural."""
    held = _ASKING.union(*(phrase.split() for phrase in known))
    return all(word in held or word.removesuffix("s") in held
               for word in bare(words).split())


def subject(typed: str, rows: tuple[tuple[str, tuple[str, ...], str], ...],
            named: tuple[str, ...] = ()) -> str | None:
    """The name of the row that the request asks, or None: it asks something
    that no row reads, or what a thing is at all. ``named`` are names that may
    stand beside every row's words, where a reading holds them."""
    words = said(typed)
    if _WHAT_IT_DOES.search(words):
        return None
    alone = _WHAT_IT_IS.search(words)
    return next((name for name, phrases, beside in rows
                 if holds(words, phrases) and asks_only(words, (*phrases, beside, *named))
                 and not (alone and {alone[1], alone[1].removesuffix("s")} & set(phrases))), None)


def yes_or_no(words: str) -> bool:
    """Whether the words ask a question that yes or no would answer: the
    answer then gives what decides it, and no list."""
    return bool(re.search(r"^ (?:(?:hey|so|and|ok|okay|well|please|plaese) )*"
                          r"(?:is|are|am|do|does|did|has|have|any) ", words))


def gib(size: int) -> str:
    """A size as the memory and the file systems count it."""
    return f"{size / 2**30:.1f} GiB" if size >= 2**30 else f"{size / 2**20:.0f} MiB"


def share(part: float) -> str:
    """A part of a whole as a person says it."""
    return f"{round(100 * part)} percent" if part >= 0.005 else "under 1 percent"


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


def _fence(text: str, least: int) -> str:
    """A row of backticks that none in the text closes."""
    return "`" * max(least, 1 + max(map(len, re.findall("`+", text)), default=0))


def block(lines: list[str]) -> str:
    """Lines that are not ours, shown as they stand: no sign in them is drawn as
    markup, and no link of theirs as one of ours."""
    fence = _fence("\n".join(lines), 3)
    return "\n".join((fence, *lines, fence))


def quoted(text: str) -> str:
    """Words that are not ours in a sentence of ours, shown as they stand: every
    name of a file, a folder and a disk's place, and a message of the log. A
    letter that cannot be shown is told by a "?"."""
    text = "".join(letter if letter.isprintable() else "?" for letter in text)
    fence = _fence(text, 1)
    edge = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{edge}{text}{edge}{fence}"


def plain(text: str) -> str:
    """A name that a device gives itself, as a sentence of ours can hold it: the
    signs that would make a link or a code of it are others."""
    return text.translate(str.maketrans("[]<>`", "()()'"))


def answered(router: walk.ConversationRouter, turn: walk._LadderTurn, text: str,
             reading: str) -> walk.RouteResult:
    """The answer, given as the direct answer gives one: composed by code from
    a reading of this machine, with no model."""
    return router._direct_answer_result(
        turn.user_input, text, reading, "local", turn.t0,
        linkage=walk.AnswerLinkage(kind="code", renderer=reading))
