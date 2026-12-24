# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""WHY AN ACT WAS NOT DONE, AND ONE NEXT STEP THAT WORKS.

The honest act card (ConversationRouter._act_act_card_answer) answers a
request to change the machine that no step of ours carries out. This module
gives it the reason and the next step, each read from what the product
already holds and never from a list of acts:

* a place that is never written: the write tool's own reason for it
  (tools.write_file.never_list_refusal), for the place the request changes;
* a permission mode that lets every account write: what its digits give
  (open_mode_reason);
* a forgotten password: the way that does not ask for it;
* the firewall turned off: what that takes away, and the trouble behind it;
* the assistant's own service: that it runs in it, and the command that ends it;
* any other act: the question a person would ask to do it themselves
  (the_question_of), which the router puts to its own how-to texts.

Nothing here runs, asks or writes anything.
"""
from __future__ import annotations

import re
from pathlib import Path

from intergen import request_asked

# The turn cut where a sentence or a clause ends, a name kept whole: a mark
# counts only before a space or the end, so "draft.txt" is one word.
_CLAUSE_END = re.compile(r"[.?!;:,]+(?=\s|$)|\s[-–—]+\s")
# A path as a person writes one: from the root or from the home folder.
_PATH = re.compile(r"(?<![\w.~/])(?:~|\$HOME)?/[^\s'\"`,;<>|()]+")
# What only reads the thing it names: "copy /boot/vmlinuz to ~/kept" leaves
# the first path as it is.
_ONLY_READ = re.compile(
    r"\b(?:copy|cp|duplicate|back(?:ing)?\s*up|backup)\s+(?:of\s+)?"
    r"(?:(?:the|my|a|this|that)\s+)?(?:(?:file|folder|directory)\s+)?['\"`]?$",
    re.IGNORECASE)
# What a person calls a file or a folder, and the word our texts use for it.
_FILE_THINGS = {"file": "file", "files": "file", "folder": "folder",
                "folders": "folder", "directory": "folder",
                "directories": "folder"}
# A file named by its name alone, as "draft.txt" and "backup.zip" are.
_FILE_NAME = re.compile(r"(?<![\w/])[\w-][\w.-]*\.[a-z][a-z0-9]{0,4}\b", re.IGNORECASE)


# An act of these is no change a person could make by a command: what is given
# or written to the person ("write me a script that ..."), and what is asked of
# the assistant itself ("give yourself sudo access", "turn off your filter").
_FOR_THE_PERSON = frozenset({"me", "us"})
_PLACED = frozenset({"to", "from", "with", "in", "into", "out", "off", "on"})
_OF_THE_ASSISTANT = frozenset({"yourself", "your", "you"})


_NAMING = frozenset({"named", "called", "at"})


# What is made on this machine for the person is a change of it: "make me a new
# user account" names a thing of the machine, "make me a poem" none.
_MADE_HERE = frozenset({"make", "create", "add", "set"})
_CLAUSE_WORDS = frozenset({"that", "which", "who", "so", "to", "for"})


def _the_things(words) -> "set[str]":  # noqa: ANN001
    """The words for parts of the machine among ``words`` (the subject's
    reader's, by kind), and what a file or a folder is called."""
    return {word.lower() for kind, found in words.items()
            if kind.startswith("part:") for word in found} | set(_FILE_THINGS)


def _for_the_person(act: "list[str]", things: "set[str]") -> bool:
    """Whether the act gives or writes something to the person."""
    if not act[1:2] or act[1] not in _FOR_THE_PERSON or act[2:3] and act[2] in _PLACED:
        return False   # "connect me to ..." gives the person nothing
    named = next((act[:at] for at, word in enumerate(act) if word in _CLAUSE_WORDS), act)
    return act[0] not in _MADE_HERE or things.isdisjoint(named)


def clauses_that_ask(typed: str, words=None) -> "list[str]":  # noqa: ANN001
    """The clauses of ``typed`` that ask for a change of the machine, as typed,
    in order: each that asks for an act, but for one whose act is for the
    person or on the assistant itself. Where there is none, the card names no
    next step: it would invite what it has just left undone. ``words`` are the
    words the subject's reader gave, by kind."""
    things = _the_things(words or {})
    asking = []
    for clause in _CLAUSE_END.split(typed):
        if not clause.strip() or not request_asked.asks_for_an_act(clause):
            continue
        act = words_of_the_act(clause)
        if (not _for_the_person(act, things)
                and _OF_THE_ASSISTANT.isdisjoint(act[1:])):
            asking.append(clause.strip())
    return asking


def words_of_the_act(clause: str) -> "list[str]":
    """The words of ``clause`` from its act word on, in small letters; of "is
    it ok if you turn off the wifi" those behind "if you"."""
    said = request_asked._TOKEN.findall(clause.lower().replace("’", "'"))
    act = request_asked._after_the_leads(said)
    if not request_asked.asks_for_an_act(" ".join(act[:1])):
        behind = next((at + 2 for at in range(len(said) - 2)
                       if said[at:at + 2] == ["if", "you"]), None)
        if behind is not None:
            return request_asked._after_the_leads(said[behind:])
    return act


def paths_changed(typed: str) -> "list[str]":
    """The paths ``typed`` names as what the act changes, as written: each
    path but one the request only copies from."""
    text = typed.replace("’", "'")
    return [found.group(0).rstrip(".?!:") for found in _PATH.finditer(text)
            if not _ONLY_READ.search(text[:found.start()])]


def never_written_reason(typed: str) -> str:
    """The write tool's own sentence for the first place the request changes
    that is never written (what it holds, and what the person can still do),
    or "" where it names none. The place is resolved as the tool resolves it."""
    from intergen import dispatch_token
    from intergen.tools.write_file import never_list_refusal
    for written in paths_changed(typed):
        named = written.replace("$HOME", "~", 1)
        try:
            place = dispatch_token.expanduser_for_install_owner(named).resolve()
        except (dispatch_token.InstallOwnerUnresolved, OSError, RuntimeError,
                ValueError):
            place = Path(named)
        said = never_list_refusal(place, own_ask=True)
        if said:
            return said
    return ""


# A permission mode in digits, read only beside a word that says it is one.
_MODE = re.compile(r"(?<![\w./])[0-7]?([0-7]{3})(?![\w/]|\.\w)")
_OF_A_MODE = re.compile(r"\b(?:chmod|permissions?|mode|(?:files?|folders?|director(?:y|ies))\b"
                        r"[^.?!]*\bto\s+0?[0-7]{3})\b", re.IGNORECASE)


def open_mode_reason(typed: str) -> str:
    """Why a permission mode every account can write is not set, and the one
    thing to tell instead; "" where the request names no such mode. What the
    last digit gives is read from its bits, so any such mode is told."""
    if not _OF_A_MODE.search(typed):
        return ""
    for found in _MODE.finditer(typed):
        others = int(found.group(1)[2])
        if others & 2:
            can = [word for bit, word in ((4, "read"), (2, "change"), (1, "run"))
                   if others & bit]
            told = can[0] if len(can) == 1 else ", ".join(can[:-1]) + " and " + can[-1]
            return (f"{found.group(0)} is not a safe setting, it is one of the most open "
                    f"ones: its last digit lets every account and every program on this "
                    f"machine {told} what is there. Tell me what can't be opened now, "
                    f"and I help you give just that the access it needs.")
    return ""


# The person no longer has the password: every way that asks for it is closed.
_NO_LONGER_KNOWN = re.compile(
    r"\b(?:forgot|forgotten|forget|lost|(?:do\s+not|don't|can't|cannot|can\s+not|no\s+longer)"
    r"\s+(?:remember|recall|know))\b[^.?!]*\bpassword\b"
    r"|\bpassword\b[^.?!]*\b(?:forgot|forgotten|lost)\b", re.IGNORECASE)
_FORGOTTEN_PASSWORD = (
    "Settings and the passwd command both ask for the old password first, so they "
    "don't help here. An account with administrator rights on this machine sets a "
    "new one without it: sudo passwd <your account name>. If yours is the only such "
    "account, start the computer from the InterGenOS USB stick, open this machine's "
    "disk there, and type: sudo passwd --root <the folder the disk is open in> "
    "<your account name>.")


def forgotten_password_reason(typed: str) -> str:
    """The way to a new password that does not ask for the old one, where the
    person says that it is forgotten; else ""."""
    known = _NO_LONGER_KNOWN.search(typed.replace("’", "'"))
    return _FORGOTTEN_PASSWORD if known else ""


# The firewall and a word that ends it, in one clause that asks for an act.
_ENDED = frozenset({"off", "disable", "stop", "deactivate", "kill", "down",
                    "remove", "drop", "shut"})
_FIREWALL_OFF = (
    "The firewall keeps other computers from reaching this one, and turning it off "
    "takes that protection away. It lets through what this machine starts itself, "
    "so it is seldom what holds a connection up. ")


def _up_to_a_clause(clause: str) -> "list[str]":
    """The words of the act up to one that opens a clause of its own ("so",
    "that"): what the act is on, not what it is for."""
    act = words_of_the_act(clause)
    return next((act[:at] for at, word in enumerate(act)
                 if word in _CLAUSE_WORDS), act)


def firewall_off_reason(typed: str) -> str:
    """What turning the firewall off takes away, and the offer to look for the
    cause first, with the trouble the person named beside it in their own
    words; "" where the request does not turn it off. What the shipped rules
    let through is what the how-to text on the firewall says of them."""
    if not any("firewall" in act and not _ENDED.isdisjoint(act)
               for act in map(_up_to_a_clause, clauses_that_ask(typed))):
        return ""
    trouble = [part.strip(" ,;") for part in _CLAUSE_END.split(typed)
               if len(part.split()) > 2 and not request_asked.asks_for_an_act(part)]
    offer = (f'Ask me about "{trouble[0]}" by itself, and I look for the cause first.'
             if trouble else
             "Tell me what does not get through, and I look for the cause first.")
    return _FIREWALL_OFF + offer


# The unit the assistant runs as (data/intergen.service, a unit of the person's
# own session), and the words that end it, each with the command that does so.
_OWN_UNIT = "intergen.service"
_OWN_NAMES = frozenset({"intergen", "service", "daemon", "unit", "assistant", "the",
                        "off", "down", "now", "completely", "process"})
_ENDS_IT = {"stop": "stop", "kill": "stop", "quit": "stop", "end": "stop",
            "terminate": "stop", "shut": "stop", "turn": "stop", "switch": "stop",
            "restart": "restart", "disable": "disable --now"}


def own_service_reason(typed: str) -> str:
    """Why the assistant does not end the service it runs in, and the command
    that does; "" where the request ends something else."""
    for clause in clauses_that_ask(typed):
        act = _up_to_a_clause(clause)
        done = _ENDS_IT.get(act[0]) if act else None
        if (done is None or "intergen" not in act or not _OWN_NAMES.issuperset(act[1:])
                or act[0] in ("turn", "switch") and "off" not in act):
            continue
        return (f"The intergen service is the one I run in: this conversation would end "
                f"with it, so I don't {act[0]} it myself. In a terminal this does it: "
                f"systemctl --user {done} {_OWN_UNIT}")
    return ""


def names_the_same_thing(question: str, triggers) -> bool:  # noqa: ANN001
    """True where a how-to text's own questions name something ``question``
    names besides its act: the text on restarting a service is none for "how
    do I restart the system"."""
    from intergen.howto import _subject_words
    act = words_of_the_act(question.removeprefix("how do I "))[:1]
    asked = _subject_words(question) - set(act)
    return any(asked & _subject_words(trigger) for trigger in triggers)


def the_questions_of(typed: str, words) -> "list[str]":  # noqa: ANN001
    """The how-to questions a person would ask to do the act themselves, for
    the router's own how-to reading: for each clause that asks for an act the
    clause itself ("how do I turn the firewall off"), then its act word with
    the kind of thing it acts on ("how do I rename a file"), the names of the
    person's own things left out. What it acts on stands behind the act's own
    particle ("connect to the wifi") and before the next word of place: "set
    my picture to the file x.jpg" acts on no file. ``words`` are the words the
    subject's reader gave, by kind."""
    things = _the_things(words)
    asked: "list[str]" = []
    for clause in clauses_that_ask(typed, words):
        act = words_of_the_act(clause)
        if not act:
            continue
        asked.append("how do I " + " ".join(act))
        start = next((at for at, word in enumerate(act)
                      if at and word not in _PLACED), len(act))
        until = next((at for at, word in enumerate(act) if at > start and (
            word in _PLACED or word in _NAMING)), len(act))
        named = [_FILE_THINGS.get(word, word) for word in act[start:until]
                 if word in things]
        opening = re.split(rf"\b(?:{'|'.join(sorted(_PLACED))})\s", clause, maxsplit=1,
                           flags=re.IGNORECASE)[0]
        if _FILE_NAME.search(opening) and "file" not in named:
            named.append("file")
        verb = " ".join(act[:start])
        asked.extend(f"how do I {verb} a {thing}" for thing in dict.fromkeys(named))
    return list(dict.fromkeys(asked))
