# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""InterGen semantic matcher — 4-layer intent resolution.

Ported from a prior internal AI assistant project. Enhanced with:
- Layer 1: regex/keyword matching (new in this implementation)
- Higher default thresholds (0.90 vs 0.85 — system commands are dangerous)
- Thread-safe registration via lock
"""

from __future__ import annotations

import logging
import re
import shlex
import threading
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable, NamedTuple

from intergen.interfaces.semantic import MatchResult, SemanticMatcherInterface
from intergen.request_frames import (
    command_frame_sub, read_request_frame, request_phrase, strip_command_frame)

if TYPE_CHECKING:  # numpy is a Layer-2-only dep — keep it out of the runtime import
    import numpy as np


def _np():
    """Import numpy lazily.

    numpy is needed only by the Layer-2 embedding paths (_embed,
    _match_embeddings, _cosine_similarity); Layer 0/1 keyword + regex matching
    needs none of it. Importing it at module level made
    ``from intergen.semantic import SemanticMatcher`` HARD-CRASH the daemon on a
    first-run system where numpy is not yet installed (it ships in the AI
    runtime deps installed by ``intergen setup``, not at image build). Loading
    it on demand keeps this module importable without numpy so the embedding
    layer degrades off instead of taking the whole daemon down.
    """
    import numpy as np
    return np

logger = logging.getLogger(__name__)


@dataclass
class _KeywordIntent:
    intent_id: str
    patterns: list[re.Pattern]
    tool_name: str | None
    # The -ing forms of the table's leading verbs, each to its verb: the
    # keyword stage claims by leading_forms, the builder reads both (see
    # register_keyword_pattern).
    leading_forms: dict[str, str] = field(default_factory=dict)
    read_forms: dict[str, str] = field(default_factory=dict)


@dataclass
class _EmbeddingIntent:
    intent_id: str
    embeddings: np.ndarray
    examples: list[str]
    threshold: float
    tool_name: str | None


# Bounded leading/trailing FILLER stripped in _normalize_input so a polite/soft
# imperative reaches the same keyword as the bare form. LONGEST-FIRST so a
# multi-word phrase is tried before a prefix of it. Conservative on purpose — only
# unambiguous request-framing filler, never content words.
_LEADING_FILLER = (
    "go ahead and", "why don't you", "why dont you", "i need you to",
    "i want you to", "i would like you to", "can you please", "could you please",
    "can you", "could you", "would you", "will you", "please", "just", "kindly",
)
_TRAILING_FILLER = (
    "for me please", "for me", "please", "already", "right now", "now", "thanks",
    "thank you",
)

# The URGENCY and TONE words a question can carry without changing what it asks
# about, set aside by set_aside_urgency_and_tone. A CLOSED list, read from the
# measured corpus ("production is DOWN, check nginx immediately", "oh great,
# another permission denied error, wonderful", "CRITICAL: disk is at 99%, need
# to free space NOW", "yo what's my host") and from the recorded battery's
# other turns ("UGH my disk is full AGAIN", "is the service even on?", "what the
# hell is going on", "this stupid thing"). Never a content word and never a
# name; case is ignored, so a word in capitals is the same word.
#
# A REMARK is a whole comma-separated part made only of these words; an EDGE
# word opens or closes the sentence; a WITHIN word is an intensifier that is
# never the object of a question, wherever it stands. None is set aside as part
# of a longer word ("critical-backup", "even-numbered", "yoda").
_TONE_REMARKS = frozenset({
    "production is down", "oh great", "wonderful", "ugh", "yo", "critical",
    "immediately",
})
_TONE_EDGE_WORDS = ("critical", "immediately", "again", "now", "ugh", "yo")
_TONE_WITHIN_WORDS = ("the hell", "stupid", "even")
_TONE_NOT_PART_OF_A_WORD = r"(?<![\w-]){}(?![\w-])"
_TONE_PART_PUNCT = " \t.!?:;"

# Layer 0's word readings (_normalize_input): a common contraction or a common
# misspelling of a system term is read as the word it stands for. Kept at module
# level so the reading of a word and the cut of a typed command from the text as
# typed (typed_command_spans) read one table.
_CONTRACTIONS = {
    "whats": "what's", "hows": "how's", "whos": "who's",
    "wheres": "where's", "thats": "that's", "dont": "don't",
    "doesnt": "doesn't", "isnt": "isn't", "cant": "can't",
    "wont": "won't", "im": "i'm", "ive": "i've",
    "youre": "you're", "theyre": "they're",
}

# Common system term misspellings
_TYPO_FIXES = {
    "hostnam": "hostname", "hostnme": "hostname",
    "servce": "service", "serivce": "service", "sevice": "service",
    "pacakge": "package", "packge": "package", "pakage": "package",
    "memroy": "memory", "memeory": "memory", "memmory": "memory",
    "stoarge": "storage", "storge": "storage",
    "netowrk": "network", "netwrok": "network",
    "kernal": "kernel", "kernl": "kernel",
    "direcotry": "directory", "directroy": "directory",
    "conifg": "config", "confg": "config",
    "systme": "system", "sytem": "system",
    "restrat": "restart", "restatr": "restart",
    "insatll": "install", "isntall": "install",
    "unisntall": "uninstall",
    "firwall": "firewall", "firewal": "firewall",
    # "is ssh runnign?" mis-routed to freeform and the 2B fabricated a
    # fake systemctl dump; the service-status pattern needs "running".
    "runnign": "running", "runing": "running", "runing": "running",
    "runnning": "running", "runnig": "running",
    "actvie": "active", "actie": "active", "enabld": "enabled",
    # What a person asks this machine about, one slip of the key off: "what is
    # the cpu tempeature" and "is bluetooh on" reached no reading, and the model
    # guessed. A word that is a word of its own ("painter", "professor",
    # "kennel") is left as it is typed.
    **{slip: word for word, slips in {
        "temperature": "tempeature temprature temperture tempature tempreature temperatur temparature temperatue",
        "processor": "procesor proccessor proccesor processer processr",
        "battery": "batery battry battary batterry baterry",
        "bluetooth": "bluetooh blutooth bluetoth bluetoooth blutooh bluethooth",
        "address": "adress addres adres addess", "connect": "conect connct conenct",
        "connected": "conected connectd conneted", "connection": "conection connecton conneciton",
        "update": "upadte udpate updaet updat updte", "updates": "upadtes udpates updaets updats updtes",
        "upgrade": "upgarde upgrad", "install": "instal instll intsall insall", "uninstall": "uninstal unistall uninstll",
        "password": "pasword passwrod passowrd", "screenshot": "screenshoot screnshot screeshot screenshto",
        "version": "verison versoin vesion", "computer": "computr comptuer compter computor",
        "keyboard": "keybord keybaord", "printer": "pritner priner", "volume": "volumn voulme",
        "brightness": "brightnes brigthness britness", "resolution": "resoultion resolutoin", "monitor": "moniter",
        "speakers": "speekers spekers", "microphone": "microphne micrphone", "browser": "broswer browsr",
        "folder": "foldr fodler", "download": "donwload downlaod dowload", "space": "sapce spce spcae",
        "disk": "dsik", "wireless": "wirless wireles", "internet": "internt intenet interent",
        "network": "nework newtork", "screen": "scren sceen", "settings": "setings settigns settngs",
        "program": "progam porgram", "application": "aplication", "calendar": "calender", "graphics": "grahpics",
        "weather": "waether weahter wheather", "change": "chnage chagne", "check": "chekc chcek",
        "what": "waht whta", "which": "whcih wich", "where": "wehre",
    }.items() for slip in slips.split()},
}

# The marks a word is read without: a corrected word loses them.
_WORD_CLOSE = "?!.,;:"


def _fixed_word(word: str) -> str:
    """One whitespace-delimited word as Layer 0 reads it: a contraction or a
    misspelling in the tables above is its correction, without the marks after
    it; any other word is itself."""
    lower = word.lower().rstrip(_WORD_CLOSE)
    if lower in _CONTRACTIONS:
        return _CONTRACTIONS[lower]
    elif lower in _TYPO_FIXES:
        return _TYPO_FIXES[lower]
    return word


def spelt(text: str) -> str:
    """The text as typed, with the misspelt words of _TYPO_FIXES corrected and
    everything else as it stands; a word inside a name ("procesor.txt") is the
    name's own."""
    return re.sub(r"(?<![\w./@~'’-])[A-Za-z]+(?![\w/@~'’-]|\.\w)",
                  lambda word: _TYPO_FIXES.get(word.group().lower(), word.group()), text)


def _only_marks(text: str) -> bool:
    return not any(char.isalnum() for char in text)


def _word_in_typed(typed: str, word: str, *, first: bool, last: bool
                   ) -> "tuple[int, int] | None":
    """Where ``word``, one word of a command read from normalized text, lies
    in ``typed``, the word as the person typed it: (start, end) offsets into
    it, or None when the typed word is not read as that word.

    The typed word is the word itself; or the word Layer 0 corrected to it,
    whole, except that a command's last word ends before the marks the
    correction dropped (the reader never saw them); or, at the command's edge
    only, the word with marks beside it that a reader strips from a request
    around its command (a closing "?", a quote or a backtick).
    """
    if typed == word:
        return 0, len(typed)
    if _fixed_word(typed) == word:
        return 0, len(typed.rstrip(_WORD_CLOSE)) if last else len(typed)
    if not (first or last):
        return None
    start = typed.find(word) if first else (0 if typed.startswith(word) else -1)
    while start >= 0:
        end = start + len(word)
        if (_only_marks(typed[:start]) and _only_marks(typed[end:])
                and (last or end == len(typed)) and (first or start == 0)):
            return start, end
        start = typed.find(word, start + 1) if first else -1
    return None


#: The characters a shell reads as a pattern (glob(7)). "?" is one of them, so
#: a "?" typed right after a word that holds one can be that word's own.
_PATTERN_CHARS = frozenset("*?[")
_CLOSING_QUOTES = "\"'`"


def typed_final_mark_readings(typed: str, command: str
                              ) -> "tuple[str, str] | None":
    """The two readings of ``command``, a command cut from ``typed``, when the
    "?" typed right after its last word can be that word's own as well as the
    question's: (the reading with the "?", the reading without it); else None.

    The typed cut reads a closing mark beside a command's last word as the
    request's (_word_in_typed), and a frame can keep it in the word instead
    ("run ls *.tx?" is cut with it, "can you run ls *.tx?" without it). Where
    the word without the mark holds a pattern character (* ? or [), a "?" is
    a pattern character too, so neither reading is more the one the person
    typed than the other. A word a quote closes ends before the mark
    ('ls "*.tx"?'), and braces, a leading tilde and every other mark are no
    pattern: those keep the closing-mark reading. A "?" a closing quote or
    backtick follows ("`ls *.tx?`") is inside the quoted command, the word's
    own: the reading with it is as typed, and only the reading without it
    is told both."""
    if typed is None or not (command or "").strip():
        return None
    if command.endswith("?"):
        with_mark, without = command, command[:-1]
    else:
        with_mark, without = command + "?", command
    words = re.findall(r"\S+", without)
    last = words[-1] if words else ""
    if not last or last[-1] in _CLOSING_QUOTES or not set(last) & _PATTERN_CHARS:
        return None
    at = typed.find(with_mark)
    while at >= 0:
        rest = typed[at + len(with_mark):]
        rest_of_word = rest.split(None, 1)[0] if rest[:1] and not rest[:1].isspace() else ""
        if ((at == 0 or typed[at - 1].isspace() or _only_marks(typed[at - 1]))
                and _only_marks(rest_of_word)):
            if rest_of_word and rest_of_word[0] in _CLOSING_QUOTES and command == with_mark:
                return None
            return with_mark, without
        at = typed.find(with_mark, at + 1)
    return None


class OwnPattern(NamedTuple):
    """One row of OWN_PATTERNS: where ``programs`` take a pattern they match
    by themselves, so a word in that place is handed to them as it must be."""

    programs: "tuple[str, ...]"
    #: The options whose argument is the pattern, in each form the program
    #: reads: "--exclude PATTERN" and "--exclude=PATTERN" for a long option;
    #: "-I PATTERN", "-IPATTERN" and a cluster's last letter ("-lI PATTERN")
    #: for a short one; find's primaries ("-name") take the next word alone.
    options: "tuple[str, ...]" = ()
    #: Which operands are the pattern: "first" (grep's PATTERNS), "every"
    #: (locate's), or none.
    operands: str = ""
    #: The operands are the pattern only after one of these verbs, the first
    #: operand (systemctl status ssh*) ...
    after: "tuple[str, ...]" = ()
    #: ... only when one of these options is given (cpio's copy-in mode) ...
    given: "tuple[str, ...]" = ()
    #: ... and never when one of these is (grep's -e and -f name the patterns,
    #: and its operands are then all files).
    unless: "tuple[str, ...]" = ()
    #: Where operands are read: every other option that takes an argument,
    #: from the program's --help on this release (its short letters, then its
    #: long names), so an option's argument is never counted as an operand.
    takes: "tuple[str, str]" = ("", "")
    #: The first word after the program may be a signal (-HUP, -9), as pkill
    #: reads it, before its options.
    signal_first: bool = False
    #: The options are find's primaries: single-dash words, never clustered.
    primaries: bool = False


_GREP = ("grep", "egrep", "fgrep", "xzgrep", "xzegrep", "xzfgrep", "lzgrep",
         "lzegrep", "lzfgrep")
_GREP_TAKES = ("ABCDdefm", "after-context before-context binary-files context "
               "devices directories exclude exclude-dir exclude-from file "
               "group-separator include label max-count regexp")
_PGREP_TAKES = ("cgroup env euid group ns nslist older parent pgroup pid pidfile "
                "runstates session signal terminal uid")
_LS = ("ls", "dir", "vdir")
#: systemctl's verbs whose operands are unit patterns (systemctl(1): "start
#: PATTERN...": "unit glob patterns expand to names of units currently in
#: memory").
_SYSTEMCTL_PATTERN_VERBS = (
    "cat", "clean", "freeze", "help", "is-active", "is-failed", "kill",
    "list-automounts", "list-jobs", "list-machines", "list-paths",
    "list-sockets", "list-timers", "list-unit-files", "list-units", "reload",
    "reload-or-restart", "reset-failed", "restart", "show", "start", "status",
    "stop", "thaw", "try-reload-or-restart", "try-restart")

#: THE ONE TABLE of the programs that match by a pattern of their own and
#: where that pattern is in a command, from each program's manual on this
#: release (tests/test_a_programs_own_pattern_is_read_from_one_table.py holds
#: a case per kind of row). unexpanded_pattern_words, and so every surface
#: that reads it, never tells such a word it is not expanded: a shell would
#: have left it for the program too, or the person quoted it for that.
#: A program outside the table keeps the note on every pattern word.
OWN_PATTERNS: "tuple[OwnPattern, ...]" = (
    OwnPattern(("find",), ("-name", "-iname", "-path", "-ipath", "-wholename",
                           "-iwholename", "-lname", "-ilname", "-regex",
                           "-iregex"), primaries=True),
    OwnPattern(_GREP, ("-e", "--regexp", "--include", "--exclude", "--exclude-dir"),
               operands="first", unless=("-e", "--regexp", "-f", "--file"),
               takes=_GREP_TAKES),
    OwnPattern(("pcre2grep",), ("-e", "--regex", "--regexp", "--include",
                                "--exclude", "--exclude-dir", "--include-dir"),
               operands="first", unless=("-e", "--regex", "--regexp", "-f", "--file"),
               takes=("ABCDNOdefm", "after-context before-context binary-files "
                      "buffer-size context depth-limit devices directories exclude "
                      "exclude-dir exclude-from file file-list group-separator "
                      "heap-limit include include-dir include-from label locale "
                      "match-limit max-buffer-size max-count newline om-capture "
                      "om-separator output recursion-limit regex regexp")),
    OwnPattern(("pgrep",), operands="every",
               takes=("FGOPUdgprstu", "delimiter " + _PGREP_TAKES)),
    OwnPattern(("pkill",), operands="every", signal_first=True,
               takes=("FGOPUgpqrstu", "queue " + _PGREP_TAKES)),
    OwnPattern(("pidwait",), operands="every", takes=("FGOPUgprstu", _PGREP_TAKES)),
    OwnPattern(("locate",), operands="every",
               takes=("dl", "database limit regextype max-database-age")),
    OwnPattern(("cpio",), operands="every", given=("-i", "--extract"),
               takes=("CDEFHIMORW", "block-size directory file format io-size "
                      "message owner pattern-file rsh-command warning")),
    OwnPattern(("systemctl",), operands="every", after=_SYSTEMCTL_PATTERN_VERBS,
               takes=("CHMPnopst", "boot-loader-entry boot-loader-menu capsule "
                      "check-inhibitors drop-in host image image-policy job-mode "
                      "kill-subgroup kill-value kill-whom legend lines machine "
                      "message output preset-mode property reboot-argument root "
                      "signal state timestamp type what when")),
    OwnPattern(("networkctl",), operands="every", after=("list", "status", "lldp"),
               takes=("n", "drop-in json lines")),
    OwnPattern(("systemd-analyze",), ("--from-pattern", "--to-pattern"),
               operands="every", after=("dump", "dot"),
               takes=("AHM", "base-time debugger debugger-arguments drm-device "
                      "from-pattern fuzz host image image-policy instance "
                      "iterations json machine offline profile recursive-errors "
                      "root scale-svg security-policy threshold to-pattern unit")),
    OwnPattern(("journalctl",), ("-u", "--unit", "--user-unit", "-g", "--grep",
                                 "-i", "--file")),
    OwnPattern(("rsync",), ("--exclude", "--include")),
    OwnPattern(("tar",), ("--exclude", "--xattrs-exclude", "--xattrs-include")),
    OwnPattern(("du",), ("--exclude",)),
    OwnPattern(_LS, ("-I", "--ignore", "--hide")),
)

_SIGNAL = re.compile(r"-(?:[0-9]+|[A-Z][A-Z0-9+-]*)")
_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://")
#: An address's bracket: an IPv6 literal, with its zone ("[fe80::1%eth0]").
_ADDRESS = re.compile(r"\[(?=(?:[^\]]*:){2})[0-9A-Fa-f:.]+(?:%[0-9A-Za-z._~-]+)?\]")


# The blanks a command's words are split at: the run tool's own (its
# shlex.split, posix), so a word the tool hands a program whole is one word
# here too, a Unicode blank inside it among them. Read from shlex, so the
# reader and the tool cannot hold two rules.
_SHELL_BLANKS = frozenset(shlex.shlex(posix=True).whitespace)


def _shell_words(command: str) -> "list[tuple[str, str, bool]]":
    """The words of ``command`` as the run tool's shlex splits them (at its
    blanks alone, _SHELL_BLANKS): (as typed, without its quotes and
    backslashes, whether it holds * ? or [ outside quotes and not right after
    a backslash)."""
    words: "list[tuple[str, str, bool]]" = []
    chars: "list[str]" = []
    plain: "list[str]" = []
    holds = False
    quote = ""
    escaped = False
    for char in command or "":
        if escaped:
            chars.append(char)
            plain.append(char)
            escaped = False
        elif quote:
            chars.append(char)
            if char == quote:
                quote = ""
            elif char == "\\" and quote == '"':
                escaped = True
            else:
                plain.append(char)
        elif char in _SHELL_BLANKS:
            if chars:
                words.append(("".join(chars), "".join(plain), holds))
            chars, plain, holds = [], [], False
        else:
            chars.append(char)
            if char == "\\":
                escaped = True
            elif char in "\"'":
                quote = char
            else:
                plain.append(char)
                if char in _PATTERN_CHARS:
                    holds = True
    if chars:
        words.append(("".join(chars), "".join(plain), holds))
    return words


def _own_pattern_places(plain: "list[str]") -> "set[int]":
    """The indexes in ``plain``, a command's words without their quotes, of
    the words its program takes as its own pattern (OWN_PATTERNS)."""
    program = plain[0].rsplit("/", 1)[-1] if plain else ""
    rows = [row for row in OWN_PATTERNS if program in row.programs]
    if not rows:
        return set()
    patterns = {option for row in rows for option in row.options}
    shorts = ({letter for row in rows for letter in row.takes[0]}
              | {option[1] for option in patterns if len(option) == 2})
    longs = ({name for row in rows for name in row.takes[1].split()}
             | {option[2:] for option in patterns if option.startswith("--")})
    primaries = any(row.primaries for row in rows)
    own: "set[int]" = set()
    operands: "list[int]" = []
    given: "set[str]" = set()
    at, ended = 1, False
    if (any(row.signal_first for row in rows) and len(plain) > 1
            and _SIGNAL.fullmatch(plain[1])):
        at = 2
    while at < len(plain):
        word = plain[at]
        if ended or word == "-" or not word.startswith("-"):
            operands.append(at)
        elif word == "--":
            ended = True
        elif primaries:
            if word in patterns and at + 1 < len(plain):
                own.add(at + 1)
                at += 1
        elif word.startswith("--"):
            name, joined, _value = word.partition("=")
            given.add(name)
            if joined:
                if name in patterns:
                    own.add(at)
            elif name[2:] in longs and at + 1 < len(plain):
                if name in patterns:
                    own.add(at + 1)
                at += 1
        else:
            for place in range(1, len(word)):
                option = "-" + word[place]
                given.add(option)
                if word[place] not in shorts:
                    continue
                if place + 1 < len(word):
                    if option in patterns:
                        own.add(at)
                elif at + 1 < len(plain):
                    if option in patterns:
                        own.add(at + 1)
                    at += 1
                break
        at += 1
    for row in rows:
        if (not row.operands or (row.given and not given & set(row.given))
                or given & set(row.unless)):
            continue
        place = operands
        if row.after:
            if not place or plain[place[0]] not in row.after:
                continue
            place = place[1:]
        own.update(place[:1] if row.operands == "first" else place)
    return own


def _no_pattern(plain: str) -> bool:
    """Whether ``plain``, a word that holds a pattern character, is a URL, or
    holds one only in an address's bracket ("[::1]:/tmp/"): neither names
    files a shell would have put in its place."""
    return bool(_URL.match(plain)) or not set(_ADDRESS.sub("", plain)) & _PATTERN_CHARS


def unexpanded_pattern_words(command: str) -> "tuple[str, ...]":
    """The words of ``command`` that a shell would expand into file names,
    and that a command run without a shell hands to its program as typed:
    every word after the program's own that holds * ? or [ (_PATTERN_CHARS)
    outside quotes and not right after a backslash, except a word its program
    matches by itself (OWN_PATTERNS: "find . -name *.txt", "grep
    --include=*.py", "systemctl status ssh*"), a URL and a word whose only
    pattern is an address's bracket. Each word is given as typed (its quotes
    and backslashes kept), once, in the order typed; an empty tuple when
    there is none.

    A pattern character inside quotes or after a backslash is the person
    saying they mean the character itself, as it would be to a shell, so it
    makes no word of this list ("ls '*.txt'", "ls \\*.txt"). The program word
    is never one: a program named by a pattern is not this question."""
    words = _shell_words(command)
    own = _own_pattern_places([plain for _typed, plain, _holds in words])
    found: "list[str]" = []
    for at, (word, plain, pattern) in enumerate(words[1:], 1):
        if pattern and at not in own and not _no_pattern(plain) and word not in found:
            found.append(word)
    return tuple(found)


def layer0_words(text: str) -> "list[str]":
    """The words of ``text`` as Layer 0 reads them, one for one
    (_fixed_word)."""
    return [_fixed_word(word) for word in re.findall(r"\S+", text or "")]


def typed_command_read_as(typed: str, command: str) -> bool:
    """Whether ``typed``, a command a reader cut from the text as typed, is,
    word for word, ``command``, the command the same reader cut from Layer
    0's text: each typed word as Layer 0 reads it (_fixed_word), or as the
    typed cut reads it (typed_command_spans, _word_in_typed). So a mark
    beside the command's first or last word that a reader strips from a
    request around its command (a closing "?", a quote or a backtick) is not
    the command's: "ls  -la?" as typed is Layer 0's "ls -la"."""
    have, want = re.findall(r"\S+", typed or ""), re.findall(r"\S+", command or "")
    return len(have) == len(want) and all(
        _fixed_word(word) == _fixed_word(made)
        or _word_in_typed(word, made, first=k == 0, last=k == len(want) - 1) is not None
        for k, (word, made) in enumerate(zip(have, want)))


def typed_command_spans(command: str, typed: str) -> "frozenset[str]":
    """Every span of ``typed`` that Layer 0 and the command readers read as
    ``command``: the command as the person typed it.

    ``command`` is a command a reader cut from normalized text (Layer 0
    corrects words and collapses whitespace outside a typed command's quoted
    operands, so an operand can reach the reader altered); ``typed`` is the
    text before normalization. A span is a run of the typed text's words that
    are, one for one, the command's words (_word_in_typed), taken from the
    first word's start to the last word's end, so the whitespace, the case and
    the spelling between and inside them are the person's; a command read with
    blanks after its last word (an unclosed operand runs through the end of the
    request, its blanks with it) runs on through the person's blanks there.
    Empty when no run of words is read as the command: it was not cut from
    this text. More than one span when the text holds the command typed two
    different ways.
    """
    want = re.findall(r"\S+", command or "")
    words = list(re.finditer(r"\S+", typed or ""))
    blanks_after = bool(command) and command[-1].isspace()
    spans = set()
    for i in range(len(words) - len(want) + 1 if want else 0):
        cuts = [_word_in_typed(words[i + k].group(0), want[k], first=k == 0,
                               last=k == len(want) - 1)
                for k in range(len(want))]
        if all(cut is not None for cut in cuts):
            end = words[i + len(want) - 1].start() + cuts[-1][1]
            if blanks_after:
                end += len(typed[end:]) - len(typed[end:].lstrip())
            spans.add(typed[words[i].start() + cuts[0][0]:end])
    return frozenset(spans)


class SemanticMatcher(SemanticMatcherInterface):
    """4-layer semantic matching for intent resolution.

    Layer 1: Regex/keyword (<1ms)
    Layer 2: Embedding similarity (10-50ms)
    Layer 3: LLM tool calling (handled by router, not here)
    Layer 4: LLM free response (handled by router, not here)
    """

    def __init__(self,
                 embedder: Callable[[list[str]], list[list[float]] | None] | None = None,
                 *, model_name: str = "nomic-ai/nomic-embed-text-v1.5"):
        """AI-12: embeddings come from the local llama.cpp /embedding server,
        NOT sentence-transformers/torch/huggingface.

        `embedder` is a callable list[str] -> list[list[float]] | None — e.g.
        a started embedding LlamaManager's .embed method. If it is None or the
        embedding server is unavailable, Layer-2 embedding matching is skipped
        gracefully (Layer 0/1 keyword matching + the router's LLM layers still
        work). `model_name` is retained for provenance/logging only — the model
        is served as GGUF by the llama-server, not loaded in-process.
        """
        self._keyword_intents: list[_KeywordIntent] = []
        self._embedding_intents: dict[str, _EmbeddingIntent] = {}
        # Embedding intents whose examples could NOT be embedded at registration
        # time because the embed backend was down (the GDM-greeter cold-boot port
        # collision, or the first-boot provisioning window). Retained here as
        # (examples, threshold, tool_name) rather than dropped, so that when the
        # embedder recovers, refresh_pending_intents() can build their vectors and
        # promote them into _embedding_intents — making the embed server's
        # self-heal recover the FULL intent corpus, not just the live server.
        self._pending_embedding_intents: dict[
            str, tuple[list[str], float, str | None]] = {}
        self._lock = threading.Lock()
        self._embedder = embedder
        self._model_name = model_name

    def _embed(self, texts: list[str]) -> np.ndarray | None:
        """Embed texts via the injected llama.cpp embedder.

        Returns an (n, dim) float32 array, or None when no embedder is
        configured, the embedding server is unavailable, OR the returned vectors
        are not a well-formed numeric matrix — callers degrade gracefully rather
        than crash.
        """
        if self._embedder is None:
            return None
        # Guard the embedder CALL itself, not just the shape conversion below: a
        # live embedder can RAISE (a transient connection error, or a malformed
        # non-shape response from a server that is up), and an unguarded raise
        # would propagate out of a per-query match() and, at startup, make intent
        # registration raise into the keyword-only fallback with Layer-2 dead for
        # the session. Degrade any embedder exception to None — identical to a
        # cleanly-down embedder — so registration, match, and refresh are all
        # uniformly safe (recovery-path red-team).
        try:
            vectors = self._embedder(list(texts))
        except Exception as e:
            logger.warning("semantic._embed: embedder raised (%s); degrading to "
                           "None", type(e).__name__)
            return None
        if not vectors:
            return None
        # Do not trust the embedder's SHAPE: a ragged (uneven-length) or
        # non-numeric response (version mismatch / error envelope / proxy — the
        # shapes the embed path explicitly distrusts) makes np.asarray(float32)
        # raise. Degrade to None like every other malformed case rather than
        # letting it propagate to the caller (startup intent registration / a
        # per-query match()). Robust regardless of the embedder's own guarantees.
        try:
            np = _np()
            return np.asarray(vectors, dtype=np.float32)
        except (ValueError, TypeError) as e:
            logger.warning("semantic._embed: malformed embedding shape (%s); "
                           "degrading to None", type(e).__name__)
            return None

    def register_keyword_pattern(self, intent_id: str, patterns: list[str], *,
                                 tool_name: str | None = None,
                                 leading_forms: dict[str, str] | None = None,
                                 read_forms: dict[str, str] | None = None) -> None:
        """Register regex patterns for Layer 1 matching.

        ``leading_forms`` maps the -ing form of a verb that leads these
        patterns to the verb ("executing": "execute"): a request that opens
        with the form, and that no table claims as written, is read as the
        verb by these patterns, and the builder of their tool is handed it so
        (base_form). ``read_forms`` are read as the verb by that builder alone,
        for a request a later stage claimed for the tool; the keyword stage
        does not claim by them. Both are bounded tables written out by hand,
        never free stemming.
        """
        compiled = [re.compile(p, re.IGNORECASE) for p in patterns]
        with self._lock:
            self._keyword_intents.append(
                _KeywordIntent(intent_id=intent_id, patterns=compiled,
                               tool_name=tool_name,
                               leading_forms=dict(leading_forms or {}),
                               read_forms=dict(read_forms or {}))
            )
        logger.debug("Registered keyword intent: %s (%d patterns)",
                      intent_id, len(patterns))

    def register_intent(self, intent_id: str, examples: list[str], *,
                        threshold: float = 0.90,
                        tool_name: str | None = None) -> None:
        """Register embedding-based intent for Layer 2 matching."""
        if not examples:
            raise ValueError(f"Intent {intent_id} has no examples")

        embeddings = self._embed(examples)
        if embeddings is None:
            # No embedding backend (server down / not configured) at registration.
            # Do NOT drop the intent: retain it as PENDING so the embed watchdog's
            # recovery (refresh_pending_intents) can register it once the embedder
            # comes back, instead of leaving Layer-2 permanently short for a
            # session that started with the embedder down. The router still
            # resolves the query via its LLM layers until then.
            with self._lock:
                self._pending_embedding_intents[intent_id] = (
                    list(examples), threshold, tool_name)
            logger.warning(
                "Embedding intent %s PENDING — no embedding backend at "
                "registration (llama.cpp /embedding server not up); will register "
                "on embedder recovery", intent_id,
            )
            return

        with self._lock:
            self._embedding_intents[intent_id] = _EmbeddingIntent(
                intent_id=intent_id,
                embeddings=embeddings,
                examples=examples,
                threshold=threshold,
                tool_name=tool_name,
            )
            # Registered live — clear any stale pending entry for this id.
            self._pending_embedding_intents.pop(intent_id, None)

        logger.debug("Registered embedding intent: %s (%d examples, threshold=%.2f)",
                      intent_id, len(examples), threshold)

    def refresh_pending_intents(self) -> int:
        """Re-register embedding intents skipped when the embed backend was down
        at registration. Called by the embedding watchdog on a restart-success,
        so the embed server's self-heal recovers the FULL intent corpus (not just
        a live embed callable with no vectors behind it).

        Returns the number of intents promoted from pending to active this call.

        Robust by design (red-teamed):
        - Retry-safe: an intent leaves pending ONLY once its embedding actually
          succeeds; a still-down or transient-empty embed keeps it pending so a
          subsequent recovery retries it, so the skip-on-failure bug cannot just
          move down a level.
        - Thread-safe: the (slow) embed calls run OUTSIDE the lock; the lock is
          held only for the snapshot of pending and for the atomic merge into
          _embedding_intents — so a concurrent match() never sees a half-built
          set. match() snapshots _embedding_intents under the same lock.
        - Best-effort: never raises into the watchdog thread; a per-intent embed
          failure is contained and the rest still proceed.
        """
        with self._lock:
            pending = dict(self._pending_embedding_intents)
        if not pending:
            return 0

        recovered: dict[str, _EmbeddingIntent] = {}
        for intent_id, (examples, threshold, tool_name) in pending.items():
            try:
                embeddings = self._embed(examples)
            except Exception as e:  # never let one bad intent abort recovery
                logger.warning("refresh_pending_intents: embed failed for %s "
                               "(%s); kept pending", intent_id,
                               type(e).__name__)
                continue
            if embeddings is None:
                # Embedder still not returning vectors — kept pending, retried
                # on a subsequent recovery.
                continue
            recovered[intent_id] = _EmbeddingIntent(
                intent_id=intent_id,
                embeddings=embeddings,
                examples=examples,
                threshold=threshold,
                tool_name=tool_name,
            )

        if not recovered:
            return 0

        with self._lock:
            for intent_id, intent in recovered.items():
                self._embedding_intents[intent_id] = intent
                self._pending_embedding_intents.pop(intent_id, None)

        logger.info("refresh_pending_intents: re-registered %d embedding intent(s) "
                    "after embedder recovery (%d still pending)",
                    len(recovered), len(self._pending_embedding_intents))
        return len(recovered)

    def match(self, query: str) -> MatchResult:
        """Match query through Layer 0 (normalize) → Layer 1 (keyword) → Layer 2 (embedding).

        Returns the best match. intent_id is None if below threshold.
        """
        normalized = self._normalize_input(query)

        result = self._match_keywords(normalized)
        if result.intent_id is not None:
            return result

        # Try fragments — expand bare words into implicit queries
        expanded = self._expand_fragment(normalized)
        if expanded != normalized:
            result = self._match_keywords(expanded)
            if result.intent_id is not None:
                return result

        return self._match_embeddings(normalized)

    @staticmethod
    def _normalize_input(query: str) -> str:
        """Layer 0: clean up messy user input before matching.

        Handles: contractions, common misspellings, stray punctuation,
        case normalization. Real users type 'whats my hostnam?' not
        'What is my hostname?'
        """
        q = request_phrase(query)
        if not q:
            return q

        result = command_frame_sub(re.compile(r"\S+"),
                                   lambda match: _fixed_word(match.group(0)), q)
        result = strip_command_frame(command_frame_sub(re.compile(r"\s+"), " ", result))
        # Strip bounded leading/trailing FILLER so a polite/soft imperative reaches
        # the same ^verb keyword as the bare form: "just remove docker already" ->
        # "remove docker", "could you pull up the processes" -> "pull up the
        # processes". Bounded phrase sets only — never content words — and stripping
        # trailing filler keeps arg extraction clean (package='docker', not
        # 'already'). Teaching carries the prior INSIDE ("could you tell me how to
        # X" -> "tell me how to X" still hits the explain prior), so it is unaffected.
        low = result.lower()
        for lead in _LEADING_FILLER:  # longest-first
            if low.startswith(lead + " ") and len(result) > len(lead) + 1:
                result = result[len(lead) + 1:]
                low = result.lower()
                break
        for trail in _TRAILING_FILLER:
            if low.endswith(" " + trail) and len(result) > len(trail) + 1:
                result = command_frame_sub(re.compile(" " + re.escape(trail) + "$",
                                                     re.IGNORECASE), "", result)
                break
        return strip_command_frame(result) or q

    @staticmethod
    def set_aside_urgency_and_tone(text: str) -> str:
        """The question with its urgency and tone words set aside, or "" when
        nothing else is left.

        Only the closed lists above are removed, and nothing else is: a remark
        that is a whole part of the sentence ("production is DOWN", "oh great",
        "wonderful"), an edge word that opens or closes it ("CRITICAL:",
        "immediately", "again"), and an intensifier wherever it stands ("even",
        "the hell", "stupid"). The words left keep their order and spelling, so
        the unit a status question names is the unit its plain form names, and
        the mark that closes the question is kept.
        """
        s = (text or "").strip()
        if not s:
            return ""
        pieces = re.split(r"(,\s*|[?!.]+\s+)", s)
        kept = []
        for i in range(0, len(pieces), 2):
            part = pieces[i]
            after = pieces[i + 1] if i + 1 < len(pieces) else ""
            if part.strip(_TONE_PART_PUNCT).lower() in _TONE_REMARKS:
                continue
            kept.append(part + after)
        s = "".join(kept).strip().rstrip(",").strip()
        edge = "|".join(re.escape(w) for w in _TONE_EDGE_WORDS)
        lead = re.compile(_TONE_NOT_PART_OF_A_WORD.format(f"(?:{edge})")
                          + r"[\s:,!.]*", re.IGNORECASE)
        while (m := lead.match(s)) and m.end() > 0:
            s = s[m.end():]
        body, close = re.match(r"^(.*?)([\s?!.]*)$", s, re.DOTALL).groups()
        trail = re.compile(r"[\s,]+" + _TONE_NOT_PART_OF_A_WORD.format(f"(?:{edge})")
                           + r"$", re.IGNORECASE)
        while (m := trail.search(body)):
            body = body[:m.start()]
        for word in _TONE_WITHIN_WORDS:
            body = re.sub(_TONE_NOT_PART_OF_A_WORD.format(re.escape(word)), "",
                          body, flags=re.IGNORECASE)
        body = re.sub(r"\s{2,}", " ", body).strip(" ,")
        return (body + close.strip()) if body else ""

    @staticmethod
    def _expand_fragment(query: str) -> str:
        """Expand bare fragments into implicit system queries.

        'hostname?' → 'what is my hostname'
        'disk' → 'show disk usage'
        'services' → 'list services'
        """
        q = query.lower().strip().rstrip("?!.")

        _FRAGMENT_MAP = {
            "hostname": "what is my hostname",
            "kernel": "what kernel am I running",
            "ip": "what is my ip address",
            "disk": "show disk usage",
            "memory": "show memory usage",
            "ram": "show memory usage",
            "cpu": "show cpu info",
            "uptime": "show uptime",
            "services": "list running services",
            "packages": "list installed packages",
            "network": "show network interfaces",
            "gpu": "what is my gpu",
            "os": "os version",
            "storage": "show disk usage",
            "firewall": "show firewall status",
        }

        if q in _FRAGMENT_MAP:
            return _FRAGMENT_MAP[q]

        # Single word + question mark pattern: "disk?" → expand
        if len(q.split()) == 1 and q in _FRAGMENT_MAP:
            return _FRAGMENT_MAP[q]

        return query

    def _match_keywords(self, query: str) -> MatchResult:
        """Layer 1: regex/keyword matching.

        Tries the raw query AND its fragment expansion ("storage?" -> "show disk
        usage"). The router's P1 calls this directly (not match()), so without
        the expansion here a bare-noun fragment misses every keyword pattern and
        falls to the LLM tool path — where the 2B may decline to call the tool
        and fabricate incapability (the lex_disk_terse "storage?" defect). The
        matched INTENT is returned; tool execution still runs on the raw query,
        whose fragment word (disk/storage/ram/...) is itself a command selector.
        """
        query = read_request_frame(query).text
        for q in (query, self._expand_fragment(query)):
            for intent in self._keyword_intents:
                for pattern in intent.patterns:
                    found = pattern.search(q)
                    if found:
                        return MatchResult(
                            intent_id=intent.intent_id,
                            score=1.0,
                            layer="keyword",
                            tool_name=intent.tool_name,
                            keyword_evidence={"rule": pattern.pattern,
                                              "flags": pattern.flags,
                                              "words": found.group(0),
                                              "matched_input": q,
                                              "intent": intent.intent_id},
                        )
        # A request no table claims as written may open with the -ing form of
        # a leading verb: each table that lists the form reads it as the verb,
        # in registration order, so "executing uname -r" is claimed as
        # "execute uname -r" is. The builder reads it the same way (base_form).
        lead, sep, rest = query.partition(" ")
        for intent in self._keyword_intents:
            verb = intent.leading_forms.get(lead.lower())
            if verb is None:
                continue
            for pattern in intent.patterns:
                found = pattern.search(verb + sep + rest)
                if found:
                    return MatchResult(
                        intent_id=intent.intent_id,
                        score=1.0,
                        layer="keyword",
                        tool_name=intent.tool_name,
                        keyword_evidence={"rule": pattern.pattern,
                                          "flags": pattern.flags,
                                          "words": found.group(0),
                                          "matched_input": verb + sep + rest,
                                          "intent": intent.intent_id},
                    )
        return MatchResult(intent_id=None, score=0.0, layer="keyword")

    def base_form(self, query: str, tool_name: str) -> str:
        """``query`` as the builder of ``tool_name`` reads it: a leading -ing
        form that a keyword table of that tool lists, as its verb; any other
        request as written."""
        query = read_request_frame(query).text
        lead, sep, rest = query.partition(" ")
        form = lead.lower()
        for intent in self._keyword_intents:
            if intent.tool_name != tool_name:
                continue
            verb = intent.leading_forms.get(form) or intent.read_forms.get(form)
            if verb is not None:
                return verb + sep + rest
        return query

    def _match_embeddings(self, query: str) -> MatchResult:
        """Layer 2: embedding similarity matching."""
        # Snapshot the intent set under the lock so a concurrent
        # refresh_pending_intents() on the watchdog thread (promoting pending
        # intents mid-query) can never mutate the dict we iterate — the dict
        # changing size mid-iteration would otherwise raise. The slow query embed
        # and the similarity loop then run on this immutable snapshot, off-lock.
        with self._lock:
            intents = list(self._embedding_intents.values())
        if not intents:
            return MatchResult(intent_id=None, score=0.0, layer="embedding")

        query_arr = self._embed([query])
        if query_arr is None:
            # Embedding backend unavailable — degrade to no Layer-2 match.
            return MatchResult(intent_id=None, score=0.0, layer="embedding")
        query_emb = query_arr[0]

        np = _np()
        # SELECT THE BEST ELIGIBLE CANDIDATE, AND REPORT ITS OWN SCORE.
        #
        # These were once one running pair: `best_score` advanced for any candidate
        # that beat it, while the intent name and tool advanced only for a candidate
        # that ALSO cleared its own threshold. Per-intent thresholds differ across
        # the shipped corpus, so a higher-scoring INELIGIBLE candidate could raise
        # the reported score while the reported name and tool still belonged to a
        # different, lower-scoring one. The caller's admission gate (score >= 0.85)
        # was then satisfied by a number that did not belong to the intent being
        # admitted, and — with the ineligible candidate registered first — an
        # eligible candidate could be dropped entirely, which made this layer
        # depend on registration order.
        #
        # Selection is now an argmax over the candidates that clear their OWN
        # threshold, which is order-free, and the returned name, tool and score all
        # describe that one candidate.
        best_intent = None
        best_tool = None
        best_eligible_score = 0.0
        # Observability, not selection. `top_score` is the highest similarity any
        # candidate reached regardless of eligibility, so a near-miss under an
        # intent's own bar stays visible; `runner_up_score` is the best score among
        # the candidates that were NOT selected, which is the top1-top2 ambiguity
        # gap the decision trace records at the P2 seam.
        top_score = 0.0
        scores: list[float] = []

        for intent in intents:
            sims = self._cosine_similarity(query_emb, intent.embeddings)
            max_sim = float(np.max(sims))
            scores.append(max_sim)
            if max_sim > top_score:
                top_score = max_sim
            if max_sim >= intent.threshold and max_sim > best_eligible_score:
                best_eligible_score = max_sim
                best_intent = intent.intent_id
                best_tool = intent.tool_name

        if best_intent is None:
            # Nothing cleared its own threshold. Report no intent and no borrowed
            # score; the near-miss remains visible in top_score.
            return MatchResult(
                intent_id=None,
                score=0.0,
                layer="embedding",
                tool_name=None,
                runner_up_score=0.0,
                top_score=top_score,
            )

        others = sorted((s for s in scores if s != best_eligible_score),
                        reverse=True)
        # A tie on the winning score still leaves a genuine runner-up.
        if scores.count(best_eligible_score) > 1:
            others.insert(0, best_eligible_score)
        runner_up = others[0] if others else 0.0

        return MatchResult(
            intent_id=best_intent,
            score=best_eligible_score,
            layer="embedding",
            tool_name=best_tool,
            runner_up_score=runner_up,
            top_score=top_score,
        )

    @staticmethod
    def _cosine_similarity(vec1: np.ndarray, vec2: np.ndarray) -> np.ndarray:
        """Cosine similarity between a query vector and a batch of vectors."""
        np = _np()
        if vec2.ndim == 1:
            vec2 = vec2.reshape(1, -1)
        dot = np.dot(vec2, vec1)
        norm1 = np.linalg.norm(vec1)
        norm2 = np.linalg.norm(vec2, axis=1)
        return dot / (norm1 * norm2 + 1e-8)

    def get_intent_count(self) -> int:
        """Return total number of registered intents."""
        return len(self._keyword_intents) + len(self._embedding_intents)
