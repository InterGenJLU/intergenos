# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Read action and state words from a request."""

import re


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
