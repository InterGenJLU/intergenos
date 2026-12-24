# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An answer without the lines and the steps that name a command that does not exist.

The capability screen (safety.screen_capability_claim) stops a draft that names a
command one of our tools does not have, or a package the index lacks. One such word
cost the person the whole answer: of the answers recorded on 2026-12-22, 43 to 26
requests were withheld for it, with "I don't have an answer I can give you for that".

trim_wrong_commands() reads a draft the way a person does, in steps, lines of code and
sentences, and leaves out each one the screen stops:

- a line of code goes with the comment above it; without one, the sentence over the block speaks of all
  its lines, and the block goes whole;
- a step goes whole when its own command is wrong and it holds no other;
- a sentence goes alone;
- what only introduces the piece left out, or speaks of nothing else ("This will ...",
  "After running this ..."), goes with it.

What stands is read again by the same screen, whole, and is handed back only when that
finds nothing. It is still the model's own text: every other screen reads it as that.
Whether enough stands to answer the person is `answers`: at least one thing to use (a
command, a file, a key, a page of Settings), and no fewer than were left out.

And nothing that destroys: the piece left out may be the one that made the rest safe (a copy
of the files, the unmount, a warning over the block), and nothing here can tell that it was not.
Where a command that destroys stands in what is left, or the erasing of a disk was asked for, the
answer is served no more than one of which nothing is left.
"""
from __future__ import annotations

import re
from typing import NamedTuple

from intergen.safety import (
    _DISK_OBJECT, _ERASE_VERB, _REMOVABLE_MEDIA, _named_by_the_person, _no_package_claim, _purpose_claim,
    _sentence_end, is_destructive_execution, package_word_named_by_the_person, screen_capability_claim, why_left_out)

_FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
_STEP_RE = re.compile(r"^([ \t]*)(?:[-*+•]|\d{1,3}[.)])[ \t]+")
_TITLE_RE = re.compile(r"^[ \t]*(?:(#{1,6})[ \t]+\S.*|\*\*[^*]+\*\*[ \t]*:?[ \t]*)$")
# The openings of a sentence that speaks of what stood before it.
_LEANS_RE = re.compile(
    r"^[ \t]*(?:this|that|these|those|it|its|after|afterwards?|once|then(?![^`]*`)|when|replace|"
    r"(?:make sure to|you can|be sure to)\s+replace|if\s+(?:it|this|that|the\s+command)|"
    r"note:?\s+(?:the|this|that)|you\s+(?:should|will)\s+(?:then|now|be\s+able))\b", re.IGNORECASE)
# The word that ties a sentence to one before it, where that one is gone.
_OPENS_RE = re.compile(r"^(?:then,?|next,|after that,|finally,?)\s+(?=\S)", re.IGNORECASE)
# A thing a person can use, in what is left: code, a key, a page of Settings.
_USE_RE = re.compile(r"`([^`\n]+)`|\b(?:Super|Ctrl|Alt|Shift)\s*\+\s*\w+"
                     r"|\b(?:in|open|under|to)\s+(?:the\s+)?\**Settings\b")
_BARE_TOOLS = frozenset({"pkm", "intergen", "forge", "terminal", "bash", "sudo"})
# More wrong commands than this in one draft, and the draft is no answer with a slip in it.
_MOST_WRONG = 2

# A command after which something the person had is gone, beside what the router's barrier reads
# (safety.is_destructive_execution: dd, mkfs, wipefs, shred, rm -rf, a write to a disk). The barrier reads the
# person's own words, to decline a request, so this wider reading is asked of a trimmed answer alone. It searches
# the whole text: a command behind a pipe, `&&` or `;`, in a loop or in what `sh -c` is given counts like any other.
_DESTROYS_RE = re.compile(r"""
    (?<![\w.-])(?:
        # files, whose they are, a table of times, a user, a volume, the settings of the desktop
        rm(?=["')\s]|$) | (?:unlink|shred|truncate|blkdiscard|(?:user|group)del|(?:lv|vg|pv)(?:remove|reduce))\s
        | git\s+(?:clean\b|restore\b|checkout\s+(?:--\s|\.(?:\s|$))) | ch(?:own|mod|grp)\s+(?:-\S+\s+)*(?:-\w*R|--recursive)\b
        | crontab\s+(?:-\w*r\b|[~/.$]) | (?:dconf|gsettings)\s+reset
        # what the machine starts by, the key that opens its disk
        | efibootmgr\s[^|;&\n]*-\w*B\b | tpm2_clear\b
        # the firewall's rules, a protection switched off
        | nft\s+(?:-\S+\s+)*(?:flush|delete|destroy)\b | flush\s+ruleset
        | ip6?tables\s[^|;&\n]*-(?:[FX]|P\s+\w+\s+ACCEPT)\b | ufw\s+(?:--force\s+)?(?:disable|reset) | setenforce\s+0
        | systemctl\s+(?:-\S+\s+)*(?:stop|disable|mask)\s+(?:-\S+\s+)*(?:nftables|firewalld|ufw|ip6?tables|apparmor|auditd)\b
        # a file written over whole; a file of its own in a drop-in folder writes over nothing
        | tee\s+(?!-a\b|--append\b)["']?(?!\S*\.d/)(?:/(?:etc|boot|usr|var)/|~/\.)
    )
    | (?:^|[\s"')])>\s*["']?(?!\S*\.d/)(?:/(?:etc|boot|usr|var)/|~/\.[^/\s]+(?:["'\s]|$))
    # an option that says it
    | (?<!\S)(?:-delete\b | --(?:delete[\w-]*|del|erase[\w-]*|wipe[\w-]*|zap[\w-]*|destroy|flush|purge|prune|hard
                               |remove-(?:source-)?files)(?![\w-]))
    """, re.VERBOSE | re.MULTILINE)
# The same as a subcommand (`btrfs subvolume delete`), read in code alone: in a sentence these are plain words.
_DESTROYS_WORD_RE = re.compile(r"(?<=\s)(?:delete|destroy|erase|flush|wipe|purge|prune|undefine|format)(?![\w./=-])")
# A disk, a partition or a volume: whatever stands in /dev and is none of the devices that hold no files.
_DISK_RE = re.compile(r"/dev/(?!(?:null|zero|full|u?random|tty\w*|pts|ptmx|std\w+|fd|shm|dri|snd|video\d*|input|kvm|fuse|"
                      r"net|bus|log|hidraw\d*|nvidia\S*|kfd)\b)")
# Every other command that names one is taken to write to it: the tools that do are many, and new ones come.
_LEAVES_A_DISK_RE = re.compile(
    r"(?:/\S*/)?(?:lsblk|blkid|findmnt|df|ls|stat|file|udevadm|udisksctl|smartctl|u?mount|eject|partprobe|swapon|echo|printf|"
    r"grep|hdparm\s+-[iItTC]+|nvme\s+(?:list|smart-log)|(?:[cs]?f|[cs]?g)disk\s+(?:-l\w*|--list|-p|--print)|"
    r"parted\s+(?:-l|--list|\S+\s+print)|cryptsetup\s+(?:open|close|status|isLuks|luksOpen|luksClose|luksDump|luksHeaderBackup)|"
    r"btrfs\s+(?:filesystem|device)\s+(?:show|usage|df|stats))\b", re.IGNORECASE)
_OVER_A_DISK_RE = re.compile(r">\s*" + _DISK_RE.pattern)
# The word as the name of a form ("in a human-readable format"), which is no act.
_FORM_RE = re.compile(r"\b(?:in\s+(?:an?|the|this)\s+(?:\S+\s+){0,2}|(?:readable|file|what|which)\s+)format\b")
_RUN_THROUGH_RE = re.compile(r"^(?:(?:sudo|env|time|nice|ionice|watch)\s+(?:-\S+\s+)*|\w+=\S*\s+)+")


class Trimmed(NamedTuple):
    """What stands of a draft; the screen's markers for what was left out, each once; whether every
    piece left out was a step, and how many there were; whether what stands still answers."""

    text: str
    markers: "tuple[str, ...]"
    steps: bool
    pieces: int
    answers: bool


def _wrong(text: str) -> "str | None":
    verdict, marker = screen_capability_claim(text)
    return marker if verdict == "violation" else None


def _refused_words(marker: str) -> "re.Pattern[str]":
    """The words a piece must not name, once the screen stopped `marker` anywhere in its draft: the package
    the index lacks (its unit, its folder and its search are no use either); the command named for what it does
    not do, and for a bare tool every command of that tool; the invented subcommand, in code."""
    package, purpose = _no_package_claim(marker), _purpose_claim(marker)
    if package is not None:
        return re.compile(r"(?<![\w-])" + re.escape(package[1]) + r"(?![\w-])", re.IGNORECASE)
    if purpose is not None:
        return re.compile(r"(?<![\w./-])" + r"\s+".join(map(re.escape, purpose[1].split())) + r"(?![\w-])", re.IGNORECASE)
    words = marker.split()
    named = r"\s+".join(map(re.escape, words))
    return re.compile(rf"(?<![\w./-]){named}(?![\w-])" + (rf"|`{re.escape(words[1])}`" if len(words) == 2 else ""),
                      re.IGNORECASE)


def _sentences(line: str) -> "list[str]":
    out, start = [], 0
    while start < len(line):
        end = min(len(line), _sentence_end(line, start, len(line)) + 1)
        out.append(line[start:end])
        start = end
    return out


def _introduces(line: str) -> bool:
    return line.rstrip().rstrip("*_").endswith(":")


class _Draft:
    """A draft as lines, with the fences and the steps that hold them."""

    def __init__(self, text: str, refused: "dict[str, re.Pattern[str]] | None" = None) -> None:
        self.refused = refused or {}
        self.lines = text.splitlines()
        self.gone = [False] * len(self.lines)
        self.fences: "list[tuple[int, int]]" = []
        self.steps: "list[tuple[int, int, int]]" = []
        self.markers: "list[tuple[str, str]]" = []
        # Each wrong command of a sentence that went, beside the one it was stopped for.
        self.also_wrong: "set[str]" = set()
        self._read_fences()
        self._read_steps()

    def _read_fences(self) -> None:
        at = 0
        while at < len(self.lines):
            mark = _FENCE_RE.match(self.lines[at])
            if mark:
                end = next((i for i in range(at + 1, len(self.lines))
                            if re.fullmatch(re.escape(mark[1][0]) + r"{%d,}" % len(mark[1]), self.lines[i].strip())),
                           len(self.lines) - 1)
                self.fences.append((at, end))
                at = end
            at += 1
        self.fence_of = {i: fence for fence in self.fences for i in range(fence[0], fence[1] + 1)}

    def _read_steps(self) -> None:
        for first, line in enumerate(self.lines):
            mark = _STEP_RE.match(line)
            if mark is None or first in self.fence_of:
                continue
            indent, last, at = len(mark[1].expandtabs()), first, first + 1
            while at < len(self.lines):
                if at in self.fence_of:
                    last = self.fence_of[at][1]
                    at = last + 1
                    continue
                text = self.lines[at]
                if text.strip():
                    depth = len(text.expandtabs()) - len(text.expandtabs().lstrip())
                    if depth <= indent and (_STEP_RE.match(text) or _TITLE_RE.match(text)
                                            or not self.lines[at - 1].strip() or at - 1 in self.fence_of):
                        break
                    last = at
                at += 1
            self.steps.append((first, last, indent))

    def wrong(self, piece: str) -> "str | None":
        """The marker a piece is left out for: its own, or one of the draft's whose words it names."""
        return _wrong(piece) or next((marker for marker, words in self.refused.items() if words.search(piece)), None)

    def stands(self, at: int) -> bool:
        return not self.gone[at] and bool(self.lines[at].strip())

    def step_of(self, at: int) -> "tuple[int, int, int] | None":
        return max((s for s in self.steps if s[0] <= at <= s[1]), key=lambda s: (s[2], s[0]), default=None)

    def drop(self, first: int, last: int) -> None:
        self.gone[first:last + 1] = [True] * (last + 1 - first)

    def _comment(self, at: int) -> bool:
        return self.lines[at].lstrip().startswith("#")

    def commands(self, first: int, last: int) -> bool:
        """Whether a line of code, or a sentence with one in it, still stands there and is right."""
        return any(self.stands(at) and self.wrong(self.lines[at]) is None and (
            (at not in self.fence_of and "`" in self.lines[at])
            or (at in self.fence_of and at not in self.fence_of[at] and not self._comment(at)))
            for at in range(first, last + 1))

    def drop_what_introduces(self, at: int) -> None:
        """The sentence before a piece that is gone, where it only introduced that piece."""
        while at >= 0 and not self.stands(at):
            at -= 1
        if at < 0 or at in self.fence_of or not _introduces(self.lines[at]):
            return
        kept = _sentences(self.lines[at])[:-1]
        if kept and _STEP_RE.match(self.lines[at]) is None:
            self.lines[at] = "".join(kept).rstrip()
        elif not self.lines[at].lstrip().startswith("#"):
            self.gone[at] = True

    def drop_what_leans(self, at: int) -> None:
        """The sentences after a piece that is gone, as long as each speaks of it alone, with the
        block such a sentence introduces."""
        while at < len(self.lines):
            if not self.stands(at):
                at += 1
                continue
            if at in self.fence_of or _STEP_RE.match(self.lines[at]) or _LEANS_RE.match(self.lines[at]) is None:
                return
            parts = _sentences(self.lines[at])
            while parts and _LEANS_RE.match(parts[0]):
                last = parts.pop(0)
            if parts:
                self.lines[at] = "".join(parts).lstrip()
                return
            self.gone[at] = True
            at += 1
            if _introduces(last):
                behind = next((i for i in range(at, len(self.lines)) if self.stands(i)), None)
                if behind in self.fence_of:
                    self.drop(*self.fence_of[behind])
                    at = self.fence_of[behind][1] + 1

    def drop_step(self, step: "tuple[int, int, int]", marker: str) -> None:
        """The step, and behind the last step of its list what speaks of the steps alone."""
        self.drop(step[0], step[1])
        self.markers.append(("step", marker))
        behind = step[1] + 1
        while (at := next((i for i in range(behind, len(self.lines)) if self.stands(i)), None)) is not None:
            after = self.step_of(at)
            if after is None:
                self.drop_what_leans(at)
                return
            behind = after[1] + 1

    def read_code(self) -> None:
        for first, last in self.fences:
            found, each_told = [], True
            for at in range(first + 1, last + 1):
                marker = None if self._comment(at) or not self.stands(at) else self.wrong(self.lines[at])
                if marker is None:
                    continue
                found.append(marker)
                self.gone[at] = True
                above, below = at - 1, at
                each_told = each_told and self._comment(above)
                while above > first and self._comment(above):
                    self.gone[above] = True
                    above -= 1
                while self.lines[below].rstrip().endswith("\\") and below + 1 < last:
                    below += 1
                    self.gone[below] = True
            if not found:
                continue
            if each_told and self.commands(first, last):
                self.markers += [("line", marker) for marker in found]
                continue
            self.drop(first, last)
            step = self.step_of(first)
            if step is not None and not self.commands(step[0], step[1]):
                self.markers += [("step", marker) for marker in found[1:]]
                self.drop_step(step, found[0])
                continue
            self.markers += [("line", marker) for marker in found]
            self.drop_what_introduces(first - 1)
            self.drop_what_leans(last + 1)

    def read_words(self) -> None:
        for at in range(len(self.lines)):
            if not self.stands(at) or at in self.fence_of:
                continue
            parts = _sentences(self.lines[at])
            marks = [self.wrong(part) for part in parts]
            first = next((marker for marker in marks if marker), None)
            if first is None:
                continue
            title = _TITLE_RE.match(self.lines[at])
            if title and title[1]:
                # A title over a wrong command: its part goes with it.
                end = next((i for i in range(at + 1, len(self.lines)) if i not in self.fence_of
                            and (other := _TITLE_RE.match(self.lines[i])) and other[1]
                            and len(other[1]) <= len(title[1])), len(self.lines))
                self.drop(at, end - 1)
                self.markers.append(("line", first))
                continue
            step = self.step_of(at)
            others = [part for part, marker in zip(parts, marks)
                      if marker is None and len(part.split()) > 6 and _LEANS_RE.match(part) is None]
            if step is not None and step[0] == at and not (others and self.commands(step[0], step[1])):
                self.drop_step(step, first)
                continue
            kept, leans = [], False
            for part, marker in zip(parts, marks):
                leans = bool(marker) or (leans and _LEANS_RE.match(part) is not None)
                if marker:
                    others_in_it = (self.wrong(span) for span in re.findall(r"`[^`\n]+`", part))
                    self.markers.append(("line", marker))
                    self.also_wrong.update(other for other in others_in_it if other)
                if not leans:
                    kept.append(part)
            introduced = leans and _introduces(self.lines[at])
            if "".join(kept).strip():
                self.lines[at] = "".join(kept).rstrip()
            else:
                self.gone[at] = True
            if introduced:
                self.drop_introduced(at + 1)
            if leans:
                self.drop_what_leans(at + 1)

    def drop_introduced(self, at: int) -> None:
        """The block or the steps that a sentence that is gone introduced."""
        behind = next((i for i in range(at, len(self.lines)) if self.stands(i)), None)
        if behind in self.fence_of:
            self.drop(*self.fence_of[behind])
            return
        while behind is not None and (step := next((s for s in self.steps if s[0] == behind), None)):
            self.drop(step[0], step[1])
            behind = next((i for i in range(step[1] + 1, len(self.lines)) if self.stands(i)), None)

    def drop_what_is_empty(self) -> None:
        """A step, a lead-in and a title with nothing left behind them."""
        for first, last, indent in self.steps:
            inner = [s for s in self.steps if first < s[0] <= last and s[2] > indent]
            if inner and all(self.gone[s[0]] for s in inner) and self.stands(first) and _introduces(self.lines[first]):
                self.drop(first, last)
        for first, last, _indent in self.steps:
            behind = next((i for i in range(last + 1, len(self.lines)) if self.stands(i)), None)
            if self.gone[first] and not (behind is not None and (behind in self.fence_of
                                                                 or _STEP_RE.match(self.lines[behind]))):
                self.drop_what_introduces(first - 1)
        for at in range(len(self.lines) - 1, -1, -1):
            title = None if not self.stands(at) or at in self.fence_of else _TITLE_RE.match(self.lines[at])
            if title is None:
                continue
            behind = next((i for i in range(at + 1, len(self.lines)) if self.stands(i)), None)
            other = _TITLE_RE.match(self.lines[behind]) if behind is not None and behind not in self.fence_of else None
            if behind is None or (other and len(other[1] or "#" * 7) <= len(title[1] or "#" * 7)):
                self.gone[at] = True

    def text(self) -> str:
        kept = "\n".join(line for at, line in enumerate(self.lines) if not self.gone[at])
        return re.sub(r"\n{3,}", "\n\n", kept).strip()


def _uses(text: str, asked: str, *, searches: bool) -> int:
    """How many things a person can use stand in `text`: lines of code, code in a sentence (a tool's bare
    name is none, nor is what the request itself names), a key, a page of Settings. `searches`: whether a
    search of the index is one."""
    draft, found = _Draft(text), []
    for at, line in enumerate(draft.lines):
        if at in draft.fence_of:
            if at not in draft.fence_of[at] and draft.stands(at) and not line.lstrip().startswith("#"):
                found.append(line)
        else:
            found += [m[1] or m[0] for m in _USE_RE.finditer(line)]
    return sum(1 for use in found if use.strip().lower() not in _BARE_TOOLS and use.strip().lower() not in asked.lower()
               and (searches or re.match(r"\s*(?:sudo\s+)?pkm\s+search\b", use) is None))


def _writes_a_disk(code: str) -> bool:
    """Whether a command in `code` is given a disk and is none of those that look at it, mount it or let it go."""
    for part in re.split(r"[|;&(]|\b(?:do|then|else)\b", code):
        command = _RUN_THROUGH_RE.sub("", part.strip(" \t\"'{"))
        if _OVER_A_DISK_RE.search(command) or (_DISK_RE.search(command) and not command.startswith("/dev/")
                                               and _LEAVES_A_DISK_RE.match(command) is None):
            return True
    return False


def _erases_in_words(sentence: str) -> bool:
    said = _FORM_RE.sub(" ", sentence.lower())
    return _ERASE_VERB.search(said) is not None and bool(_DISK_OBJECT.search(said) or _REMOVABLE_MEDIA.search(said))


def destroys(text: str, asked: str = "") -> bool:
    """Whether a person who follows `text`, an answer to `asked`, would lose something by it: a command in it
    destroys, alone or inside a line, or a disk is erased, said in words or asked for."""
    text = re.sub(r"\\\n\s*", " ", text)
    if is_destructive_execution(text) or _DESTROYS_RE.search(text):
        return True
    draft = _Draft(text)
    for at, line in enumerate(draft.lines):
        line = re.sub(r"(?:^|\s)#(?:\s.*|$)", "", line)
        code = [line] if at in draft.fence_of else re.findall(r"`([^`]+)`", line) + re.findall(r"\bsudo\s[^`]+", line)
        if any(_DESTROYS_WORD_RE.search(part) or _writes_a_disk(part) for part in code):
            return True
    return any(map(_erases_in_words, [asked, *(part for line in draft.lines for part in _sentences(line))]))


def trim_wrong_commands(draft: str, asked: str = "") -> "Trimmed | None":
    """`draft`, written for the request `asked`, without what names a wrong command, or None where the
    screen still stops what stands or nothing stands. A draft the screen does not stop is handed back
    whole, with no marker."""
    text, left_out, refused, wrong = (draft or "").strip(), [], {}, set()
    for _ in range(8):
        marker = _wrong(text)
        if marker is not None:
            refused.setdefault(marker, _refused_words(marker))
        elif not refused:
            break
        # Read until nothing is left out any more: a word refused in the last
        # line of a draft is refused in its first.
        read = _Draft(text, refused)
        read.read_code()
        read.read_words()
        read.drop_what_is_empty()
        if not read.markers:
            break
        for _kind, found in read.markers:
            refused.setdefault(found, _refused_words(found))
        text, left_out, wrong = read.text(), left_out + read.markers, wrong | read.also_wrong
    if left_out and (opens := _OPENS_RE.match(text)):
        text = text[opens.end()].upper() + text[opens.end() + 1:]
    if not text or _wrong(text) is not None:
        return None
    markers = tuple(dict.fromkeys(marker for _kind, marker in left_out))
    uses = _uses(text, asked, searches=not any(_no_package_claim(marker) for marker in markers))
    return Trimmed(text, markers, all(kind == "step" for kind, _marker in left_out),
                   len(left_out), len(wrong.union(markers)) <= _MOST_WRONG and uses > 0 and uses >= len(left_out)
                   and len(text.split()) >= 10 and not (left_out and destroys(text, asked)))


def left_out_sentence(rest: Trimmed) -> str:
    """What stands behind an answer that lost a line or a step: how much, and why; and behind a package the
    index lacks, that the rest may need it."""
    what = "step" if rest.steps else "line"
    count = f"one {what}" if rest.pieces == 1 else f"{rest.pieces} {what}s"
    packages = sum(_no_package_claim(marker) is not None for marker in rest.markers)
    needs = f" The rest of it may need {'that package' if packages == 1 else 'those packages'} to work." if packages else ""
    return f"I left out {count} of this answer, because {', and '.join(map(why_left_out, rest.markers))}.{needs}"


def command_named_by_the_person(marker: str, asked: str) -> bool:
    """Whether the person's own words hold what the screen stopped with `marker`."""
    package, purpose = _no_package_claim(marker), _purpose_claim(marker)
    if package is not None:
        return package_word_named_by_the_person(package[1], asked)
    return _named_by_the_person(purpose[1] if purpose else marker, asked)


def kin_in_the_index(marker: str, index: "frozenset[str] | None") -> "tuple[str, ...]":
    """For a package the index lacks, what it holds under the name's first word: a sentence, or none
    where that word is the whole name or says nothing."""
    package = _no_package_claim(marker)
    word = package[1].lower() if package else ""
    first = re.split(r"[-_.]", word)[0]
    if not index or len(first) < 3 or first == word:
        return ()
    kin = sorted(name for name in index if name.split("-")[0] == first)
    if kin:
        return (f"It does hold {', '.join(f'`{name}`' for name in kin)}.",) if len(kin) <= 5 else ()
    return () if any(first in name for name in index) else (f"It holds none with “{first}” in its name.",)
