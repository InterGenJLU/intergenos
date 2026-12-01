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
