# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Read action and state words from a request."""

import re

from intergen.request_frames import read_request_frame
from intergen.verb_forms import ACTION_VERB_FORMS, LEADING_FORMS, READ_FORMS


_ACT = frozenset(
    "stop start restart kill close open enable disable turn switch install uninstall remove delete "
    "update upgrade downgrade set change make create add block allow unblock mount unmount connect "
    "disconnect reboot shutdown suspend lock unlock clear clean fix repair run launch quit mute unmute "
    "pair reset format wipe rename move copy save write edit put give grant revoke".split()
)
_STATE = frozenset(
    "running active inactive enabled disabled on off up down open closed installed connected "
    "mounted listening pending available logged free used full left exposed encrypted working "
    "charging playing locked blocked allowed healthy current latest outdated update lock".split()
)
_BE = frozenset("is are was were am be been being isn't aren't".split())

# The classifier's token rule stays local so this reader can be imported by it.
_TOKEN = re.compile(r"(?:[^\W_]|')+")


def read_request_asked(text: str) -> str:
    """Return action A and state S flags, in that order, or the empty string.

    A word on both lists reads as state when a form of be occurs among its
    three preceding tokens, and as action otherwise. Other listed words
    contribute their flag wherever they occur in the request.
    """
    tokens = _TOKEN.findall(text.lower())
    acts = states = False
    for at, word in enumerate(tokens):
        if word in _ACT and word in _STATE:
            if any(before in _BE for before in tokens[max(0, at - 3):at]):
                states = True
            else:
                acts = True
        elif word in _ACT:
            acts = True
        elif word in _STATE:
            states = True
    return ("A" if acts else "") + ("S" if states else "")


# A REQUEST TO ACT, read over the whole turn (asks_for_an_act). The turn is cut
# into parts at a full stop, a question or exclamation mark, a semicolon, a
# colon and a comma. A part asks for an act where, after a run of entries of
# _LEADS, its first word is an act word (_ACT) or a command word (_COMMANDS), or
# where "if you" is followed, after the same run, by one. A question about the
# machine, a how or why question, a word's meaning, a place and a remark open
# with no such word, so they ask for no act; a request that follows a question
# in the same turn is a part of its own and asks for one. Both lists are closed
# and read as whole words.
_LEADS = tuple(sorted((tuple(lead.split()) for lead in (
    "hey", "hi", "so", "ok", "okay", "well", "and", "but", "also", "um",
    "yes", "yeah", "please", "kindly", "just", "then", "now", "quick one",
    "go ahead and", "can you", "could you", "would you", "will you",
    "i'd like you to", "i would like you to", "i want you to", "i need you to",
    "you can", "you could", "let's", "lets")), key=len, reverse=True))
_COMMANDS = frozenset(
    "rm rmdir mv cp chmod chown mkdir dd mkfs shred killall pkill systemctl".split())
_PARTS = re.compile(r"[.?!;:,]+")


def _after_the_leads(words: list[str]) -> list[str]:
    """``words`` after the run of entries of _LEADS that opens them."""
    at = 0
    while True:
        lead = next((lead for lead in _LEADS if tuple(words[at:at + len(lead)]) == lead), None)
        if lead is None:
            return words[at:]
        at += len(lead)


def request_openings(text: str) -> list[str]:
    """Each part of ``text`` in its plain words, after the run of entries of
    _LEADS that opens it: where a request's own verb stands."""
    return [" ".join(_after_the_leads(_TOKEN.findall(part)))
            for part in _PARTS.split(text.lower().replace("’", "'"))]


def asks_for_an_act(text: str) -> bool:
    """True where a part of ``text`` asks for an act: after the run of entries
    of _LEADS that opens the part, its first word is an act word or a command
    word, or "if you" in it is followed by one."""
    for part in _PARTS.split(text.lower().replace("’", "'")):
        words = _TOKEN.findall(part)
        first = _after_the_leads(words)[:1]
        if first and (first[0] in _ACT or first[0] in _COMMANDS):
            return True
        for at in range(len(words) - 1):
            if words[at:at + 2] == ["if", "you"]:
                after = _after_the_leads(words[at + 2:])[:1]
                if after and (after[0] in _ACT or after[0] in _COMMANDS):
                    return True
    return False


# A look at how the machine is, though an act word opens it ("give me a status
# overview of my system"). The words are the whole request: with anything
# beside them it is none, so no act passes for a look.
_LOOK = re.compile(
    r"(?:(?:hey|hi|so|ok|okay|please|just|can you|could you|would you|will you) )*"
    r"(?:give|get|show|tell|send) (?:me|us) (?:(?:a|an|the|my|quick|short|brief|full|complete|current|general|"
    r"overall|system|machine|computer|health) )*"
    r"(?:status|state|health|overview|summary|report)(?: (?:overview|summary|report))?"
    r"(?: (?:of|on|for|about) (?:my|this|the) (?:system|machine|computer|laptop|pc))"
    r"(?: (?:please|now|right now|today))*")


def asks_for_a_look(text: str) -> bool:
    """True where the whole of ``text`` asks to be told how this machine is."""
    return bool(_LOOK.fullmatch(" ".join(_TOKEN.findall(text.lower().replace("’", "'")))))


# Whether the person who types may use sudo here. Every word of the request
# stands in this list, so nothing beside the question passes for it; it names
# sudo or root's rights, and the person or their account as the one who has them.
_OF_THE_OWN_SUDO = frozenset(
    "hey hi so ok okay please tell me if whether and or do does can could may am is are have has had been i i'm my "
    "user account login name able allowed permitted need use run using running execute sudo sudoer sudoers root admin "
    "administrator superuser rights right access privileges permission permissions as a an the to for of in on with "
    "without typing entering giving any this that it here machine computer laptop system pc commands command things "
    "something anything password passwordless ask asks asked now right currently still file group".split())
_THE_OWN = re.compile(r"\b(?:i|my (?:user|account|login))\b")
_SUDO = re.compile(r"\bsudo(?:er|ers)?\b|\broot (?:rights?|access|privileges|permissions?)\b"
                   r"|\b(?:as|need) root\b")
# Whether a thing runs without it, whether this runs as root now, and what root
# may do with the person's own are other questions in the same words.
_NOT_THE_OWN_SUDO = re.compile(r"\bwithout (?:using |any )?(?:sudo|root)\b|\b(?:am i|is (?:my|this|it)\b.*) running as root\b"
                               r"|\broot (?:have )?access (?:my|this|the)\b")


def asks_after_the_own_sudo(text: str) -> bool:
    """True where the whole of ``text`` asks whether the person who types may
    use sudo here, or whether it asks them for a password: never what the
    assistant may do, how sudo is used, or for an act."""
    words = _TOKEN.findall(text.lower().replace("’", "'"))
    said = " ".join(words)
    return (bool(words) and set(words) <= _OF_THE_OWN_SUDO and _THE_OWN.search(said) is not None
            and _SUDO.search(said) is not None and _NOT_THE_OWN_SUDO.search(said) is None
            and not asks_for_an_act(text))


_MEANS = frozenset("mean meaning means meant".split())
_MEANS_PAIRS = frozenset((("short", "for"), ("stand", "for"), ("stands", "for")))
_DOING = frozenset(
    "blocking causing consuming doing draining eating filling happening hogging "
    "holding keeping making slowing taking using".split()
)
_DOING_S = frozenset(
    "blocks causes consumes drains eats fills happens hogs holds keeps makes slows takes uses".split()
)
_WHAT_DO = frozenset("can could did do does should will would".split())
_WHAT = frozenset(("what", "what's", "whats"))
_FRAME_SKIP = frozenset(
    "can could will would should may might shall must do does did you i we me us please".split()
)
# Read verb forms from the same held data as the classifier, without importing it.
_FRAME_VERBS = frozenset(
    word for verb, forms in ACTION_VERB_FORMS.items() for word in (verb, *forms)
) | frozenset(
    word for families in (LEADING_FORMS, READ_FORMS) for forms in families.values()
    for form, verb in forms.items() for word in (form, verb)
)
_OTHER_FRAMES = _BE | _FRAME_VERBS | frozenset(
    "has have had which who where when why who's where's how how's".split()
)


def read_what_form(text: str) -> str:
    """Return means, doing, is, do or noun when the first frame word is what.

    Read the normalized request with the same leading-word and verb tables
    as the classifier. Other frames and requests with no frame return the
    empty string. Meaning words take precedence over the bounded doing words.
    """
    tokens = _TOKEN.findall(read_request_frame(text).text.lower())
    for at, word in enumerate(tokens):
        if word in _FRAME_SKIP:
            continue
        if word in _WHAT:
            rest = tokens[at + 1:]
            if _MEANS.intersection(rest) or _MEANS_PAIRS.intersection(zip(rest, rest[1:])):
                return "means"
            if (_DOING | _DOING_S).intersection(rest[:5]):
                return "doing"
            if word != "what" or (rest and rest[0] in _BE):
                return "is"
            if rest and rest[0] in _WHAT_DO:
                return "do"
            return "noun"
        if word in _OTHER_FRAMES:
            return ""
    return ""
