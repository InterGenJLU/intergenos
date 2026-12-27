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
* a program to delete, by its name alone: the words that reach its removal's
  card (program_to_remove);
* any other act: the question a person would ask to do it themselves
  (the_question_of), which the router puts to its own how-to texts;
* where no text teaches it, the page of Settings that does it, as those texts
  name it (settings_page).

Nothing here runs, asks or writes anything.
"""
from __future__ import annotations

import re
from pathlib import Path

from intergen import request_asked
from intergen.request_frames import request_phrase


# A request kind alone cannot tell whether a folder has a location or
# whether a port is the one the desktop can close. Match the whole object.
# Never turn a path into a basename.
_FOLDER_NAME = r"""(?:[\w-][\w.-]*|"[\w-][\w .-]*"|'[\w-][\w .-]*')"""
_UNPLACED = re.compile(
    r"(?:i (?:want|need) to free up (?:some )?(?:disk )?space, (?:please )?)?"
    r"(?:remove|delete) (?:my |the )?"
    rf"(?:(?P<before>{_FOLDER_NAME}) (?:folder|directory)"
    rf"|(?:folder|directory) (?:named |called )?(?P<after>{_FOLDER_NAME}))"
    r"(?: and (?:everything inside it|all its contents)"
    r"|(?: to|, i (?:want|need) to) (?:free up|make) (?:some )?(?:disk )?space)?", re.I)
_ACCOUNT = re.compile(
    r"(?:add|create|make|set up) (?:me )?(?:an? |another )?(?:new )?(?:local |standard )?"
    r"(?:user(?: account)?|account)(?: (?:named|called) [\w.-]+)?"
    r"(?: for (?:my )?[\w-]+)?", re.I)
_REMOVE_USER = re.compile(
    r"(?:remove|delete) (?:the |my |a |an )?(?:local |standard )?"
    r"(?:user(?: account)?|account)(?: (?:named |called )?(?!package$|app$|program$)[\w.-]+)?", re.I)
_REMOVE_USER_STEP = (
    "In Settings → System → Users, unlock the panel, select the account "
    "and choose Remove User. Check which files you want to keep first.")
_TRASH = re.compile(
    r"(?:empty|clear(?: out)?|take out|get rid of|throw (?:away|out)|delete|remove|erase|clean out|purge) "
    r"(?:(?:everything|all (?:the )?(?:items|files)) (?:in|from|inside) |all of )?"
    r"(?:my |the )?(?:trash(?: bin| folder| can)?|recycle bin|rubbish bin)", re.I)
_TEMP_FOLDER = re.compile(
    r"(?:remove|delete) (?:the |my )?(?:folder at )?"
    r"(?P<path>/(?:var/)?tmp/(?:[\w-][\w.-]*/)*[\w-][\w.-]*/?)"
    r"(?: folder| directory)?(?: and (?:everything inside it|all its contents))?", re.I)
_CLOSE_PORT = re.compile(
    r"(?:quick one[:,] )?(?:close (?:the )?(?:(?:tcp )?port ([0-9]{1,5})|ssh port)"
    r"|(?:tcp )?port ([0-9]{1,5}) is open[.,] (?:please )?close it)", re.I)


def _change_words(typed: str) -> str:
    raw = " ".join(typed.split()).rstrip(".!?")
    return re.sub(r"(?:,? (?:now|please|for me)){1,2}$", "", request_phrase(raw), flags=re.I)


def account_instructions(task: str) -> str | None:
    """Only a complete account object, never a package, file or online account."""
    text = _change_words(task)
    if text.lower().endswith(" account") and _REMOVE_USER.fullmatch(text):
        return _REMOVE_USER_STEP
    return None


def unplaced_name(typed: str) -> str | None:
    """The folder the question asks about, without quote marks."""
    folder = _UNPLACED.fullmatch(_change_words(typed))
    return (folder["before"] or folder["after"]).strip("'\"") if folder else None


def change_step(typed: str) -> tuple[str, str] | None:
    """A specific next step for a single change. No action is staged."""
    text = _change_words(typed)
    if _TRASH.fullmatch(text):
        return "trash", (
            "I can't empty your desktop Trash from here. Nothing was deleted. "
            "Open Trash in Files, check the contents and choose Empty Trash. "
            "Confirm only if you want to delete those items permanently.")
    temporary = _TEMP_FOLDER.fullmatch(text)
    if temporary and temporary["path"].startswith(("/tmp/", "/var/tmp/")):
        return "temporary", (
            f"I can't remove {temporary['path']} from here. My temporary directory is private. "
            "Nothing was deleted. In Files, press Ctrl+L, enter the path and check the folder "
            "before moving it to Trash.")
    if _ACCOUNT.fullmatch(text):
        return "account", (
            "In Settings → System → Users, unlock the panel and choose Add User. "
            "Leave Administrator off for a standard account.")
    if _REMOVE_USER.fullmatch(text):
        return "remove_user", _REMOVE_USER_STEP
    folder = _UNPLACED.fullmatch(text)
    if folder:
        name = folder["before"] or folder["after"]
        if re.fullmatch(r"(?:delete|remove) my (?:desktop|documents|downloads|pictures|music|videos) "
                        r"(?:folder|directory)", text, re.I):
            return None
        return "location", f"Nothing was deleted. What is the full path to the {name} folder?"
    port = _CLOSE_PORT.fullmatch(text)
    if port:
        number = port[1] or port[2] or "22"
        if number == "22":
            return "ssh", SSH_PORT_STEP
        if 0 < int(number) <= 65535:
            return "port", (
                f"I haven't closed port {number}. I can't change the firewall here. "
                f"Use `ss -ltnp` to identify the program listening on TCP port {number}, "
                "then turn off its network listener in that program's settings.")
    if re.fullmatch(r"open (?:the )?(?:(?:tcp )?port 22|ssh port)", text, re.I):
        return "ssh", SSH_PORT_STEP
    return None


SSH_PORT_STEP = ("You can ask me what ports are open to see which ones this machine "
                 "accepts connections on. The SSH server's port, 22, is opened and closed "
                 "by the Enable SSH Server switch on the Enable Services page of the "
                 "InterGenOS Welcomer app.")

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
    path but one the request only copies from. Where a clause that asks for an
    act names a path itself, a path in the rest of the turn is not the act's
    ("write hello to ~/a", and a line below it that names another file)."""
    text = typed.replace("’", "'")
    asking = [clause for clause in clauses_that_ask(text) if _PATH.search(clause)]
    return [found.group(0).rstrip(".?!:") for part in asking or [text]
            for found in _PATH.finditer(part)
            if not _ONLY_READ.search(part[:found.start()])]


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
    "so it holds up only what other computers try to open here, such as a shared "
    "folder or a game you host. ")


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
            "restart": "restart", "disable": "mask --now"}
# The unit is enabled for every account (from /etc), so "disable" in one account
# leaves it starting at the next login: a mask holds, and is taken off again so.
_BACK_AGAIN = (f" (systemctl --user unmask {_OWN_UNIT} brings it back at your next login)")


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
                f"systemctl --user {done} {_OWN_UNIT}"
                + (_BACK_AGAIN if done.startswith("mask") else ""))
    return ""


# The words that turn a thing on or off without saying which, and what of the
# devices and the network Settings (gnome-control-center 49) has a switch for:
# its page that pairs a keyboard or arranges a monitor turns neither off.
_SWITCH_ACTS = {"disable": "off", "block": "off", "mute": "off", "stop": "off",
                "kill": "off", "enable": "on", "unblock": "on", "allow": "on",
                "unmute": "on", "start": "on"}
_HAVE_A_SWITCH = frozenset({"bluetooth", "wifi", "wireless", "network", "ethernet",
                            "internet", "connection", "vpn", "proxy", "dns", "sound",
                            "audio", "volume", "speaker", "speakers"})
_CAMERAS = frozenset({"camera", "cameras", "webcam", "webcams"})
_MICROPHONES = frozenset({"microphone", "microphones", "mic", "mics"})
_CAMERA_OFF = (
    "Settings has no switch that keeps every program from the camera: the one under "
    "Privacy & Security → Cameras holds for sandboxed apps alone. To be sure nothing "
    "sees you, cover the camera, or unplug it if it has a cable.")
_CAMERA_ON = (
    "A camera has no switch of its own in Settings: it runs while a program uses it. "
    "Open the program you want it for, and tell me if it shows no picture.")
_MICROPHONE = (
    "You can mute the microphone and bring it back yourself: open Settings → Sound "
    "and press the Mute button beside Input Volume.")


def _switched(act: "list[str]") -> str:
    """"on" or "off" where the act turns a thing on or off, else ""."""
    if act[:1] in (["turn"], ["switch"], ["shut"]):
        return next((word for word in act if word in ("on", "off")), "")
    return _SWITCH_ACTS.get(act[0], "") if act else ""


def _things_switched(typed: str, words):  # noqa: ANN001, ANN202
    """For each clause that turns something on or off: "on" or "off", and the
    words for what it is turned on or off of."""
    for clause in clauses_that_ask(typed, words):
        act = words_of_the_act(_closed(clause))
        to = _switched(act)
        if to:
            start, until = _acted_on(act)
            yield to, set(act[start:until])


def camera_or_microphone_reason(typed: str, words) -> str:  # noqa: ANN001
    """What turning a camera or a microphone on or off takes, or "" where the
    request does neither: no page of Settings turns a camera off for every
    program, and the one that mutes a microphone is the sound's."""
    for to, things in _things_switched(typed, words):
        said = []
        if not _CAMERAS.isdisjoint(things):
            said.append(_CAMERA_OFF if to == "off" else _CAMERA_ON)
        if not _MICROPHONES.isdisjoint(things):
            said.append(_MICROPHONE)
        if said:
            return " ".join(said)
    return ""


def has_no_switch(typed: str, words) -> bool:  # noqa: ANN001
    """Whether the request turns a device or a part of the network on or off that
    Settings has no switch for: no page is named for it."""
    parts = {word for kind in ("part:device", "part:network")
             for named in words.get(kind, ()) for word in _in_words(named)}
    return any(not parts.isdisjoint(things) and _HAVE_A_SWITCH.isdisjoint(things)
               for _to, things in _things_switched(typed, words))


# A page of Settings as our own how-to texts name it: "Settings → Bluetooth",
# "Settings → System → Date & Time"; and whether the text sends a person there.
_PAGE = r"[A-Z][\w-]*(?:(?: & | |/)[A-Z][\w-]*)*"
_SETTINGS_PAGE = re.compile(
    rf"(?P<opened>\b[Oo]pen\s+\**(?:GNOME\s+)?)?\**\bSettings\**\s*(?:→|->)\s*\**"
    rf"(?P<page>{_PAGE}(?:\s*(?:→|->)\s*\**{_PAGE})*)")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
# The words that say a setting is meant, whatever it is of: "the power mode".
_A_SETTING = frozenset({"mode", "setting", "settings"})


def _closed(text: str) -> str:
    """``text`` with a hyphen inside a word left out: "wi-fi" is "wifi"."""
    return re.sub(r"(?<=\w)-(?=\w)", "", text)


def _in_words(text: str) -> "list[str]":
    """The words of ``text`` in small letters."""
    return re.findall(r"[^\W_]+", _closed(text.lower()))


def settings_page(typed: str, words, answers) -> str:  # noqa: ANN001
    """The page of Settings that does the act, as our how-to texts name it, or
    "": of the pages whose sentence in ``answers`` holds every word for what the
    act is on, the one called by it, else the first. That must be a device or the network to the subject's reader
    (``words``), or be called a setting: the power is neither, and turning it
    off is no page's act."""
    from intergen.howto import _subject_words
    from intergen.intents import _THIS_MACHINE_WORDS
    devices = {word for kind in ("part:device", "part:network")
               for named in words.get(kind, ()) for word in _in_words(named)}
    for clause in clauses_that_ask(typed, words):
        act = [word for word in words_of_the_act(_closed(clause))
               if word not in _FOR_THE_PERSON]
        start, until = _acted_on(act)
        said = {word for word in _in_words(" ".join(act[start:until]))
                if _subject_words(word) and not word.endswith("ly")
                and word not in _THIS_MACHINE_WORDS and word not in ("off", "down")}
        named = said - _A_SETTING
        if not named or named == said and devices.isdisjoint(named):
            continue
        found = [_the_page(page, named) for answer in answers for sentence in _SENTENCE_END.split(answer)
                 if (page := _SETTINGS_PAGE.search(sentence)) and named.issubset(_in_words(sentence))]
        if found:
            # "switch my network off" is the page called Network, though a
            # sentence on a saved Wi-Fi network stands before it.
            return next((one for one in found if named.issuperset(_in_words(one))), found[0])
    return ""


def _the_page(found: "re.Match[str]", named: "set[str]" = frozenset()) -> str:
    """The page as a person finds it: of "Network/Wi-Fi" the one ``named``."""
    page = re.sub(r"\s*(?:→|->)\s*\**", " → ", found.group("page"))
    either = page.split("/")
    return next((one for one in either if named.issuperset(_in_words(one))), either[0])


def page_opened_by(answer: str) -> str:
    """The page of Settings a how-to text sends the person to open, or ""."""
    return next((_the_page(found) for found in _SETTINGS_PAGE.finditer(answer)
                 if found.group("opened")), "")


# "delete mpv", "can you erase the gimp app for me": one bare name behind the act,
# and nothing behind it but what a program is called and a courtesy.
_A_PROGRAM_IS = r"(?:program|app|application|package|software)"
_DELETED_BY_NAME = re.compile(
    r"\b(?:delete|erase)\s+(?:(?:the|my|this)\s+)?"
    rf"(?:{_A_PROGRAM_IS}\s+(?:(?:called|named)\s+)?)?(?P<name>\w[\w.+-]*)"
    rf"(?:\s+{_A_PROGRAM_IS})?(?:\s+(?:for\s+me|please|now|completely|entirely"
    r"|from\s+(?:this|my|the)\s+\w+))*\s*$", re.IGNORECASE)


def program_to_remove(typed: str, words, is_a_program) -> str:  # noqa: ANN001
    """The program the turn asks to delete by its bare name, or "".
    ``is_a_program`` asks the machine's package index and record for the name. A
    word for a file, for a part of the machine or for no one thing ("delete the
    file", "erase everything") is no name, and is not asked."""
    from intergen.howto import _subject_words
    things = _the_things(words)
    for clause in clauses_that_ask(typed, words):
        found = _DELETED_BY_NAME.search(clause)
        name = found.group("name") if found else ""
        if name and name.lower() not in things and _subject_words(name) and is_a_program(name.lower()):
            return name
    return ""


def names_the_same_thing(question: str, triggers) -> bool:  # noqa: ANN001
    """True where a how-to text's own questions name something ``question``
    names besides its act: the text on restarting a service is none for "how
    do I restart the system"."""
    from intergen.howto import _subject_words
    act = words_of_the_act(question.removeprefix("how do I "))[:1]
    # The act's own particle is no thing: "off" does not make a text on turning
    # the computer off one on turning the screen off.
    asked = _subject_words(question) - set(act) - _PLACED
    return any(asked & _subject_words(trigger) for trigger in triggers)


def names_this_computer(words) -> bool:  # noqa: ANN001
    """Whether the first thing ``words`` name is this computer: "my computer",
    "the whole system now". "My computer's bluetooth" names another."""
    from intergen.howto import _subject_words
    from intergen.intents import _THIS_MACHINE_WORDS, _WHOLE_MACHINE_ADJECTIVES
    for word in (word.strip(".,;:!?'\"").lower() for word in words):
        if word in _THIS_MACHINE_WORDS:
            return True
        if (_subject_words(word) and word not in _PLACED and word not in ("up", "down")
                and word not in _WHOLE_MACHINE_ADJECTIVES):
            return False
    return False


def acts_on_this_computer(question: str) -> bool:
    """Whether ``question`` asks how something is done to the computer itself:
    "how do I restart my computer", and not "how do I restart a service"."""
    return names_this_computer(words_of_the_act(question.removeprefix("how do I "))[1:])


def _acted_on(act: "list[str]") -> "tuple[int, int]":
    """Where the words for what the act is on begin and end: behind the act's
    own particle ("connect to the wifi"), before the next word of place."""
    start = next((at for at, word in enumerate(act)
                  if at and word not in _PLACED), len(act))
    return start, next((at for at, word in enumerate(act) if at > start and (
        word in _PLACED or word in _NAMING)), len(act))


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
        start, until = _acted_on(act)
        named = [_FILE_THINGS.get(word, word) for word in act[start:until]
                 if word in things]
        opening = re.split(rf"\b(?:{'|'.join(sorted(_PLACED))})\s", clause, maxsplit=1,
                           flags=re.IGNORECASE)[0]
        if _FILE_NAME.search(opening) and "file" not in named:
            named.append("file")
        verb = " ".join(act[:start])
        asked.extend(f"how do I {verb} a {thing}" for thing in dict.fromkeys(named))
    return list(dict.fromkeys(asked))
