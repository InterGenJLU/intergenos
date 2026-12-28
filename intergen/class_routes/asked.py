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
# Words that are not ours, for every route: a block, a name as it stands, a name in a sentence.
from intergen.outside_words import block, plain, quoted  # noqa: F401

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



# Only a local machine can fill the place in a reading. An extra clause,
# another device or a question about how to do something must stay outside.
_MACHINE = r"(?:this|my|the|our) (?:computer|pc|laptop|machine|system|desktop|notebook|box)"
_HERE = rf"(?: (?:on |in |to )?(?:here|{_MACHINE}))?"
HAVE = (r"(?:do (?:i|we)|does {machine}) have {thing}{here}",
        r"(?:have (?:i|we)|has {machine}) got {thing}{here}",
        r"is there {thing}{here}")


def frames(thing: str, *questions: str) -> re.Pattern:
    """Compile the ways to ask about one subject, for fullmatch on in_short."""
    patterns = [q.replace("{thing}", f"(?:{thing})").replace("{machine}", _MACHINE)
                .replace("{here}", _HERE) for q in questions]
    return re.compile("(?:" + "|".join(patterns) + r")(?: please)?")



def local_route(typed: str) -> str | None:
    """Which reader answers this entire question if the kind classifier abstained.

    Keep the same frames here and in the routes. A broad subject match could
    mistake an instruction, another machine or another program for a local fact.
    """
    from intergen.class_routes import account, attached_devices, crashes, machine_state, packages, this_system

    words = in_short(typed)
    if crashes.question(words) is not None:
        return "crashes"
    for route, forms in (
        ("this_system", (this_system._BACKUP, this_system._RESTORE, this_system._LANGUAGE, this_system._COMPUTER)),
        ("account", (account._USERS, account._GUEST, account._GROUPS)),
        ("attached_devices", (attached_devices._MIC,)),
        ("machine_state", (machine_state._RESTART,)),
        ("packages", (packages._PRESENT, packages._EDITION)),
    ):
        if any(form.fullmatch(words) for form in forms):
            return route
    if packages.dated_package(words):
        return "packages"
    return None


def said(typed: str) -> str:
    """The words of a request in lower case, a space at each side."""
    text = typed.lower().replace("’", "'")
    for spelled, word in _SPELLINGS:
        text = spelled.sub(word, text)
    return " " + " ".join(_WORD.findall(text)) + " "


_OPENS = re.compile(
    r"^(?:(?:hey|hi|so|and|but|then|also|ok|okay|well|oh|ah|cool|great|nice|good|thanks|thank you|please|now|just|yes|yeah|"
    r"(?:can|could|would|will) you(?: please)?(?= (?:tell|show|check|verify|say|look))|tell me|show me|check|say|do you know|"
    r"any idea|i (?:want|need|would like|'d like) to know|i'd like to know|i wonder|let me know) )+")


def in_short(typed: str) -> str:
    """A request in lower case without its marks, and without the words that
    only open it."""
    text = " ".join(re.sub(r"[?!,;:]+|\.(?=\s|$)", " ", typed.lower().replace("’", "'")).split())
    return _OPENS.sub("", f"{text} ").strip()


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


def answered(router: walk.ConversationRouter, turn: walk._LadderTurn, text: str,
             reading: str, *names: tuple[str, str]) -> walk.RouteResult:
    """The answer, given as the direct answer gives one: composed by code from
    a reading of this machine, with no model. ``names`` is what it names, as
    (kind, name) pairs, which "it" means in the turn behind it."""
    return router._direct_answer_result(
        turn.user_input, text, reading, "local", turn.t0,
        linkage=walk.AnswerLinkage(kind="code", renderer=reading),
        **({"names": names} if names else {}))
