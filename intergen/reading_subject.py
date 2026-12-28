# SPDX-License-Identifier: GPL-3.0-or-later
"""Complete the missing object of a request about the preceding reading.

The previous question supplies the scope. A reply can select a file from a
listing, but prose in an answer never supplies a command, path or service.
Return ordinary requests to the router. This module has no tools or offers.
"""

from __future__ import annotations

import re
from typing import NamedTuple

from intergen.interfaces.types import Message, MessageRole


class Resolution(NamedTuple):
    request: str = ""
    question: str = ""
    action: str = ""


_POINT = r"(?:it|that(?: one)?|this one|them|those(?: ones)?)"
_MACHINE = r"(?:(?:this|my|the) )?(?:computer|machine|pc|laptop|system)"
_UPDATES = re.compile(
    r"(?:(?:are there|do (?:i|we) have|show me|list|check for) "
    r"(?:(?:any|new|the|available|pending|system|software) )*updates(?: available| pending)?"
    r"|(?:what|which) updates (?:are (?:pending|available)|do i have))")
_COMPUTER = re.compile(
    rf"(?:how (?:old is {_MACHINE}|long has {_MACHINE} been (?:on|up|running))"
    rf"|when (?:did {_MACHINE} (?:start|boot)|was {_MACHINE} (?:started|booted))"
    r"|(?:what's|what is) (?:my |the )?uptime|uptime)")
_CONTENTS = re.compile(
    r"(?:what(?:'s| is| files are) (?:in|inside)|list(?: the contents of)?|show(?: me)?(?: what's in)?) "
    r"(?:(?:the|my) )?(?P<place>trash|recycle bin|documents|downloads|desktop|pictures|music|videos)"
    r"(?: folder| directory)?")
_STATUS = re.compile(
    r"(?:is|are) (?:the )?([\w-]+)(?: (?:and|or) ([\w-]+))?(?: services?)? (?:running|active|up)")
_SWITCH = re.compile(rf"(?:turn|switch) (?:{_POINT} (on|off)|(on|off) {_POINT})")
_SETTING = re.compile(
    r"how (?:do|can) i ((?:set|change) (?:my|the) (?:desktop )?(?:background|wallpaper))")
_FILES = re.compile(
    r"(?:do i have|are there|show me|find|list) (?:any |my |all )?([a-z0-9]+?)s?(?: files?)?"
    r"(?: on (?:this|my) (?:computer|machine))?")


def _plain(text: str) -> str:
    words = " ".join(text.lower().replace("’", "'").split()).rstrip("!?.")
    words = re.sub(r"^(?:and |then )?(?:please,? )?", "", words)
    return re.sub(r",? please$", "", words)


def _selected(folder: str, selector: str | None, answer: str) -> Resolution:
    """Only use an item from a complete listing in the folder asked for."""
    header, _, body = answer.partition("\n")
    count = re.fullmatch(rf"The folder `~/{folder.capitalize()}` holds (\d+) files? and no folders:", header)
    entries = body.splitlines()
    if not count or str(len(entries)) != count[1]:
        return Resolution()
    matches = []
    for line in entries:
        entry = re.fullmatch(r"- `([A-Za-z0-9][A-Za-z0-9_-]*)\.([a-zA-Z0-9]{1,10})`", line)
        if not entry:
            return Resolution()
        if not selector or entry[1].lower() == selector:
            matches.append(f"{entry[1]}.{entry[2]}")
    if len(matches) > 1:
        return Resolution(question="Which file do you mean? Please give its full name.")
    if matches:
        return Resolution(f"open the file {matches[0]} in my {folder} folder")
    return Resolution()


_TOPIC = re.compile(
    r"(?:what(?: is|'s)|tell me about|how (?:do i|can i|to) "
    r"(?:install|use|open|set up|enable|disable|change|turn on|turn off|connect to)) "
    r"(?P<noun>[a-z0-9][a-z0-9-]*(?: [a-z0-9][a-z0-9-]*){0,3})")
_SINGLE = r"(?:it|that|this one|that one|one)"
_STATE = re.compile(
    rf"(?:is {_SINGLE}|do i have {_SINGLE}) ((?:turned |switched )?(?:on|off|enabled|disabled|running|installed))")
_HOW = re.compile(
    rf"(how (?:do i|can i|to) (?:open|use|change|enable|disable|install|configure|set up|turn|switch)) "
    rf"{_SINGLE}( on| off)?")
_CHECK = re.compile(
    rf"how (?:do|can) i (?:check|see|tell) (?:that |if |whether )?"
    rf"{_SINGLE}(?: is|'s) (?:actually )?(?:turned |switched )?(on|off|enabled|disabled)")
_SHARED_FOLDER = re.compile(
    r"how (?:do|can) i (?:pick|choose|select) (?:which |a )(single )?folder "
    r"(?:(?:gets|is) shared|to share)( (?:to|with) (?:the|my) tv)?")
_THROUGH = re.compile(r"(?:which things|what) (?:should|can) i (?:actually )?(?:allow|let) through")
_FIREWALL = ("firewall", "the firewall", "my firewall")


def _topic(asked: str) -> str:
    """Take a single noun from the person's question, excluding a purpose clause."""
    if " sharing so " in asked:
        subject, _, purpose = asked.partition(" so ")
        if not re.fullmatch(r"(?:my|the) (?:other )?(?:computer|tv|laptop|pc) can (?:see|play|open|read) "
                            r"(?:this one|files|videos|music)(?: from here)?", purpose):
            return ""
        asked = subject
    topic = _TOPIC.fullmatch(asked.removesuffix(" on a new install"))
    if not topic or re.search(r"\b(?:and|or|then|it|that|one|this|them|not|so)\b", topic["noun"]):
        return ""
    return topic["noun"]


def _question(asked: str, reply: str, earlier: str) -> str:
    """Carry a subject from the person's words into a whole information request."""
    if re.fullmatch(r"how much (?:disk |storage )?space (?:do i have left|is left|is free)", asked):
        if re.fullmatch(r"what(?:'s| is) (?:taking|using) (?:up )?the most(?: space)?", reply):
            return "what's filling up my drive?"
    if re.fullmatch(rf"what(?:'s| is) (?:{_MACHINE}'s name|the name of {_MACHINE}|my hostname)", asked):
        if re.fullmatch(rf"how (?:do|can) i change {_SINGLE}", reply):
            return "how do I change my hostname?"
    noun = _topic(asked)
    # An intervening question about what to let through still refers to the
    # firewall. No other exchange can be skipped to find an older subject.
    if _THROUGH.fullmatch(asked) and (prior := _topic(_plain(earlier))) in _FIREWALL:
        noun = prior
    if not noun:
        return ""
    if noun in _FIREWALL and _THROUGH.fullmatch(reply):
        return f"{reply} {noun}?"
    if folder := _SHARED_FOLDER.fullmatch(reply):
        which = "a single folder" if folder[1] else "a folder"
        if noun == "file sharing" and not folder[2]:
            return f"how do i choose {which} for file sharing?"
        if noun == "media sharing" and (folder[2] or " tv " in asked):
            return f"how do i share files from {which} with my tv?"
    if re.fullmatch(r"(?:my |the )?(?:wi-?fi|wireless)(?: network)?", noun):
        if re.fullmatch(r"(?:what if i (?:forgot|forget)|i forgot) (?:the|my|its) password", reply):
            return "what is my wifi password?"
    if state := _STATE.fullmatch(reply):
        return f"is {noun} {state[1]}?"
    if check := _CHECK.fullmatch(reply):
        return f"how do i check if {noun} is {check[1]}?"
    if how := _HOW.fullmatch(reply):
        return f"{how[1]} {noun}{how[2] or ''}?"
    return ""


def resolve(typed: str, previous: list[Message], services: tuple[str, ...], *,
            questions_only: bool = False, earlier: str = "") -> Resolution:
    """Read only complete questions and replies, never part of a compound."""
    words = _plain(typed)
    if not questions_only and re.fullmatch(r"is (?:my|the) (?:disk|drive) (?:nearly|almost) full", words):
        return Resolution("how much disk space do I have?")
    if not questions_only and re.fullmatch(rf"(?:and )?the name of {_MACHINE}", words):
        return Resolution("what is the name of this computer?")
    if ([m.role for m in previous] != [MessageRole.USER, MessageRole.ASSISTANT]
            or not previous[1].content):
        return Resolution()
    asked = _plain(previous[0].content)
    if question := _question(asked, words, earlier):
        return Resolution(question)
    if questions_only:
        return Resolution()
    reply = re.sub(r"^(?:can|could|would|will) you (?:please )?", "", words)
    reply = reply.removesuffix(" for me")
    place = re.fullmatch(r"(?:in|(?:what|how) about(?: in)?) ([\w ,'-]+)", reply)
    if place and re.fullmatch(r"(?:what time is it|what(?:'s| is) the time)(?: in [\w ,'-]+)?", asked):
        # Only the local clock's own place table can complete this request.
        from intergen.router import _zone_named
        if _zone_named(place[1]):
            return Resolution(f"what time is it in {place[1]}?")
    if not re.search(r"\b(?:it|them|this|that|those|one)\b", reply):
        return Resolution()

    if re.fullmatch(r"(?:what(?:'s| is)|tell me about) intergenos", asked):
        author = re.fullmatch(r"who (makes|made|created|built|develops|maintains|owns|is behind) it", reply)
        if author:
            return Resolution(f"who {author[1]} InterGenOS?")
    if _UPDATES.fullmatch(asked) and re.fullmatch(r"(?:install|apply) (?:them|those(?: ones)?)", reply):
        if len(previous[1].names) > 1:
            return Resolution(question="Which updates do you want to install?")
        return Resolution(action="install the updates")
    if _COMPUTER.fullmatch(asked):
        if re.fullmatch(rf"(?:restart|reboot) {_POINT}", reply):
            return Resolution("restart my computer")
        hardware = re.fullmatch(rf"(what (?:processor|cpu)|how much (?:memory|ram)) does {_POINT} have", reply)
        if hardware:
            return Resolution(f"{hardware[1]} does this computer have?")
    status = _STATUS.fullmatch(asked)
    switch = _SWITCH.fullmatch(reply)
    if switch and status:
        if status[2] or len(previous[1].names) > 1:
            return Resolution(question="Which service do you mean? Please give its name.")
        if status[1] in services and status[1] != "bluetooth":
            action = "start" if "on" in switch.groups() else "stop"
            return Resolution(action=f"{action} {status[1]}")
    radio = re.fullmatch(r"(?:what is|what's|tell me about) (bluetooth|wi-fi|wifi)", asked)
    state = re.fullmatch(rf"is {_POINT} ((?:turned |switched )?(?:on|off|enabled|disabled))", reply)
    if radio and state:
        return Resolution(f"is {radio[1]} {state[1]}?")
    setting = _SETTING.fullmatch(asked)
    if setting and re.fullmatch(rf"do {_POINT}", reply):
        return Resolution(f"can you {setting[1]} for me?")

    contents = _CONTENTS.fullmatch(asked)
    if contents:
        place = contents["place"]
        if place in ("trash", "recycle bin"):
            if re.fullmatch(rf"(?:empty|clear) {_POINT}", reply):
                return Resolution("empty the trash")
            return Resolution()
        if re.fullmatch(r"(?:which|what) (?:one|of them) is (?:the )?(?:biggest|largest)", reply):
            return Resolution(f"what are the largest files in my {place} folder?")
        chosen = re.fullmatch(rf"open (?:the ([a-z0-9_-]+) one|{_POINT})", reply)
        if chosen:
            return _selected(place, chosen[1], previous[1].content)
    if re.fullmatch(rf"(?:where (?:is|are)|where's) {_POINT}(?: saved| located)?", reply):
        from intergen.class_routes import files
        found = _FILES.fullmatch(asked)
        if found and found[1] in files._KINDS:
            return Resolution(f"where are my {found[1]} files on this computer?")
    return Resolution()
