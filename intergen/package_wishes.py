"""A wish read as a wish: what a person asks to have installed, searched for or
removed where their words name a kind of program or a job, and no package.

"install a web server" was answered that no package is named web, "remove the
file manager" offered to remove the package file, and a search for a pdf editor
ended at "there's no package named 'pdf editor'". What follows the verb is
looked up as a name first. Where no package has it, it is a wish, and what fits
it is read on this machine, with no list of programs here: the package index's
own descriptions, and the application entries of the desktop.

A description says what its package IS in the words before its first "for",
"with" or "that" ("Small, friendly text editor with syntax highlighting"): a
package fits a wish where those words end in the wish's own. An application
entry is the desktop's own line for a person who looks for a program, keywords
and all, so there every word of the wish may stand anywhere in it.
"""

from __future__ import annotations

import functools
import gzip
import json
import logging
import re
from typing import NamedTuple

log = logging.getLogger(__name__)


class Wish(NamedTuple):
    """``said``: the wish in the person's words ("a web server"); ``words``:
    what is looked for (("web", "server"), or the job's, ("edit", "photos"));
    ``job``: whether they are a thing to do with it; ``device``: what a driver
    is asked for ("printer"), "" for any other wish, None where the driver's
    device is not named."""
    said: str
    words: "tuple[str, ...]"
    job: bool = False
    device: "str | None" = ""


class Fit(NamedTuple):
    """A package or an application that fits a wish, and its own description."""
    name: str
    what: str


_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9+#.'_-]*")
_CLAUSE_END = re.compile(r"[?!;:,]|\.(?=\s|$)|\s+(?:and|then|but|or)\s+", re.I)
_ARTICLES = frozenset("a an the some any my our me us another one of this that these those".split())
_INDEFINITE = frozenset(("a", "an", "some", "any", "another", "one"))
# Words of praise ahead of a kind of program: what a person hopes for, never
# what a package is described as.
_PRAISE = frozenset("good nice decent great best better cool free new latest modern proper really very "
                    "simple easy fast light lightweight small".split())
_GENERIC = frozenset("app apps application applications program programs software tool tools utility "
                     "utilities package packages".split())
_VAGUE = frozenset("something anything stuff things".split())
# The words a wish ends before: what follows is its purpose, a clause of the
# person's own or a courtesy.
_HEAD_ENDS = frozenset("to for that which who i we you so on in at from with please now again too also instead "
                       "if because when while like via using today right as".split())
_NAMES_IT = frozenset(("called", "named"))
_JOB_OPENS = frozenset(("to", "for", "that", "which"))
_JOB_SKIPS = _ARTICLES | frozenset("can could will would lets let helps help do does is your it them".split())
_MACHINE = frozenset("laptop computer machine pc system box desktop".split())
_KIND = re.compile(r"(?:editor|browser|player|viewer|reader|client|manager|ide|terminal|emulator|launcher|"
                   r"recorder|server|suite|app|application|program|tool|utility)s?")
_DRIVER = re.compile(r"drivers?")
# What the person could do with what a search finds, behind it: no act asked
# for now ("search for a video editor I could install").
_COULD_INSTALL = re.compile(
    r"\s+(?:(?:that|which)\s+)?(?:i|we)\s+(?:can|could|might|may|should)\s+(?:install|get|download|use|try)\b"
    r"|\s+(?:that|which)\s+(?:can|could)\s+be\s+installed\b|\s+to\s+install(?=\s*[.?!]*$)", re.I)


def without_what_could_be_done(text: str) -> str:
    """``text`` without a closing clause on what the person could do with what
    a search finds, where the text asks for a search ahead of it."""
    m = _COULD_INSTALL.search(text or "")
    if m is None or not re.search(r"\b(?:search|find|look(?:ing)?\s+for)\b", text[:m.start()], re.I):
        return text
    return text[:m.start()] + text[m.end():]


def without_praise(words: str) -> str:
    """The words of a search without the praise that opens them: "good code
    editor" searches code editor."""
    kept = words.split()
    while len(kept) > 1 and kept[0].lower() in _PRAISE:
        kept.pop(0)
    return " ".join(kept)


def _stem(word: str) -> str:
    """A word for comparing: plural and singular, and a thing's doing and its
    doer, are one ("edit", "editing", "editors"); a word for any program is
    one word."""
    w = word.lower().strip(".'")
    if w in _GENERIC:
        return "app"
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        w = w[:-1]
    if len(w) > 3 and w.endswith(("ie", "y")):
        return w[:-2] + "i" if w.endswith("ie") else w[:-1] + "i"
    for end in ("ing", "or", "er", "e"):
        if w.endswith(end) and len(w) - len(end) >= 3:
            return w[:-len(end)]
    return w


def _stems(words) -> "list[str]":
    return [_stem(w) for w in words]


# ── what this machine says of its packages and applications ─────────────────
_DESCRIPTIONS: "dict[str, object]" = {}


def descriptions() -> "dict[str, str]":
    """Every package of the synced indexes with its own description, by the
    name the index writes; empty when no index can be read."""
    from intergen import safety
    try:
        paths = sorted(p for p in safety.PKM_INDEX_DIR.glob("*.db") if p.is_file())
        key = tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in paths)
    except OSError:
        return {}
    if _DESCRIPTIONS.get("key") == key:
        return _DESCRIPTIONS["told"]  # type: ignore[return-value]
    told: "dict[str, str]" = {}
    for path in paths:
        try:
            with gzip.open(path, "rt", encoding="utf-8") as f:
                packages = json.load(f).get("packages") or {}
            for name, entry in packages.items():
                told.setdefault(str(name).lower(), " ".join(str((entry or {}).get("description") or "").split()))
        except (OSError, EOFError, ValueError, AttributeError):
            continue
    _DESCRIPTIONS.update(key=key, told=told)
    return told


def applications() -> "list[dict[str, str]]":
    """The application entries a person sees on this machine: the keys of each
    that say what it is. An entry that cannot be read is left out."""
    from intergen.tools.open_application import _entry_bytes, application_dirs
    found: "dict[str, dict[str, str]]" = {}
    for directory in application_dirs():
        try:
            files = sorted(directory.glob("*.desktop"))
        except OSError:
            continue
        for path in files:
            if path.name in found:
                continue
            try:
                lines = _entry_bytes(path).decode("utf-8", "replace").splitlines()
            except OSError:
                continue
            keys: "dict[str, str]" = {}
            group = ""
            for line in lines:
                if line.startswith("["):
                    group = line.strip()
                elif group == "[Desktop Entry]" and "=" in line:
                    key, value = line.split("=", 1)
                    keys.setdefault(key.strip(), value.strip())
            found[path.name] = keys
    return [k for k in found.values() if k.get("Type") == "Application" and k.get("Name")
            and "true" not in (k.get("NoDisplay", "").lower(), k.get("Hidden", "").lower())]


# ── what a description says its package is ──────────────────────────────────
_HELPER = re.compile(r"^helper\s+to\s+(?:download\s+and\s+)?install\s+(?:an?\s+|the\s+)?", re.I)
_SENTENCE_ENDS = re.compile(r"\.\s|\s(?:--|—|–|-)\s|;|:\s")
_IS_ENDS = re.compile(r"(?<!^)\b(?:for|that|which|to|with|of|from|in|on|by|using|via|including|as|at|used|"
                      r"written|providing|needed|built)\b(?!-)", re.I)
_JOINED = re.compile(r"\s*(?:,|/|&|\+|\band\b|\bor\b)\s*", re.I)


@functools.lru_cache(maxsize=8192)
def says_it_is(description: str) -> "tuple[list[str], ...]":
    """The things a description says its package is, each as its words by stem:
    its first sentence, brackets out, up to the first word that opens what it
    is for or made with, taken apart where two are joined."""
    text = _HELPER.sub("", re.sub(r"\([^)]*\)", " ", description or ""))
    text = _IS_ENDS.split(_SENTENCE_ENDS.split(text + " ", maxsplit=1)[0], maxsplit=1)[0]
    return tuple(stems for stems in (_stems(_WORD.findall(part)) for part in _JOINED.split(text)) if stems)


def _ends_in(thing: "list[str]", words: "list[str]", job: bool) -> bool:
    tail = thing[-len(words):]
    return tail == words or (job and len(words) > 1 and sorted(tail) == sorted(words))


def packages_for(words, job: bool = False, index=None) -> "list[Fit]":
    """The packages the index describes as ``words``, by name; ``index`` limits
    them to the names it holds."""
    stems = _stems(words)
    return [Fit(name, what) for name, what in sorted(descriptions().items())
            if (index is None or name in index) and any(_ends_in(t, stems, job) for t in says_it_is(what))]


def applications_for(words) -> "list[Fit]":
    """The applications on this machine whose own entry holds ``words``: every
    one anywhere in what the entry says of it; where no entry does, with the
    last word of its name too ("Visual Studio Code" is a code editor, "File
    Roller" no file manager). A single one only as that last word
    ("Calculator")."""
    stems = _stems(words)
    if not stems:
        return []

    def told(entry, keys):
        return _stems(_WORD.findall(" ".join(entry.get(k, "") for k in keys).replace(";", " ")))

    def holds(have):
        return all(any(h == w or (len(w) >= 4 and h.startswith(w)) for h in have) for w in stems)
    entries = applications()
    if len(stems) == 1:
        rows = [e for e in entries if e["Name"].lower().split()[-1:] == [words[0].lower()]]
    else:
        about = ("GenericName", "Comment", "Keywords", "Categories")
        rows = ([e for e in entries if holds(told(e, about))]
                or [e for e in entries if holds(told(e, ("Name",))[-1:] + told(e, about))])
    return [Fit(e["Name"], e.get("Comment") or e.get("GenericName") or "") for e in rows]


def nearest(words, index=None) -> "list[Fit]":
    """Where nothing fits a kind of program: the packages named for the word
    ahead of the kind, or described as that or opening on it ("a video
    editor": a video transcoder), three at most; no library is one."""
    stems = _stems(words)
    if len(stems) < 2 or stems[-2] == "app":
        return []
    word, rows = stems[-2], []
    for name, what in sorted(descriptions().items()):
        things = says_it_is(what)
        if ((index is not None and name not in index) or name.startswith("lib") or not things
                or re.search(r"\b(?:librar(?:y|ies)|bindings?|api)\b", what, re.I)):
            continue
        named = _stem(name) == word
        if named or things[0][0] == word or any(t[-1] == word and "your" not in t for t in things):
            rows.append((not named, name, what))
    return [Fit(name, what) for _other, name, what in sorted(rows)[:3]]


def fits(asked: Wish, index=None) -> "tuple[list[Fit], list[Fit], tuple[str, ...]]":
    """(the packages that fit a wish, the applications on this machine that
    do, the words they fit): the whole wish, else its last words, two at
    least ("an open source video editor" is a video editor)."""
    words = asked.words
    while True:
        packages = packages_for(words, asked.job, index) if len(words) > 1 or _KIND.fullmatch(words[0]) else []
        here = applications_for(words)
        if packages or here or asked.job or len(words) < 3:
            return packages, here, words if packages or here else asked.words
        words = words[1:]


# ── the person's words ──────────────────────────────────────────────────────
def _in_the_index(words: "list[str]", index) -> bool:
    return any(joint.join(words) in index for joint in ("-", "", "_"))


def wish(phrase: str, index) -> "Wish | None":
    """The wish the words behind an install, a search or a removal are
    (``phrase``: everything behind the verb), or None where they name a package
    of ``index``, name something this machine cannot tell from a name, or say
    nothing."""
    clause = _CLAUSE_END.split(" " + (phrase or "").strip() + " ", maxsplit=1)[0].strip()
    found = list(_WORD.finditer(clause))
    typed = [m.group(0) for m in found]
    low = [w.lower().rstrip(".") for w in typed]
    if _NAMES_IT & set(low):
        return None
    start = 0
    while start < len(low) and low[start] in _ARTICLES:
        start += 1
    end = next((i for i in range(start, len(low)) if low[i] in _HEAD_ENDS), len(low))
    head = low[start:end]
    if not head:
        return None

    def said(last):
        shown = " ".join(clause[found[0].start():found[last].end()].split())
        return re.sub(r"\bmy\b", "your", shown, flags=re.I)
    if _DRIVER.fullmatch(head[-1]) and not any(w in index for w in head):
        rest = [w for w in low[end + 1:] if w not in _ARTICLES]
        device = " ".join(head[:-1]) or (" ".join(rest[:3]) if low[end:end + 1] == ["for"] else "")
        return Wish(said(len(low) - 1 if device and not head[:-1] else end - 1), tuple(head), device=device or None)
    kind = [w for w in head if w not in _PRAISE]
    if end < len(low) and low[end] in _JOB_OPENS and all(w in _VAGUE | _GENERIC for w in kind):
        job, last = [], end
        for i in range(end + 1, len(low)):
            if low[i] in _JOB_SKIPS and not job:
                continue
            if low[i] in _HEAD_ENDS:
                break
            if low[i] not in _ARTICLES:
                job.append(low[i])
            last = i
        return Wish(said(last), tuple(job[:3]), job=True) if job else None
    if (not kind or kind[0] in _GENERIC or all(w in _VAGUE for w in kind)
            or _in_the_index(head, index) or _in_the_index(kind, index)):
        return None
    # A name with its kind behind it ("the steam app", "the file utility",
    # "firefox browser") is the name: the package's own words hold the kind.
    held = next((w for w in kind if w in index), None)
    if held is not None:
        own = set(_stems(_WORD.findall(descriptions().get(held, "")))) | {"app"}
        if all(w == held or _stem(w) in own for w in kind):
            return None
    asked = Wish(said(end - 1), tuple(kind))
    packages, here, _words = fits(asked, index)
    if packages or (held is None and here):
        return asked
    return asked if len(kind) > 1 and low[0] in _INDEFINITE and _KIND.fullmatch(kind[-1]) else None


# ── what the person is told ─────────────────────────────────────────────────
WISH_WORDS = {
    "driver": ("A driver goes by the maker and model of the device, and I can't tell yours from here. Which "
               "{device} do you have, by maker and model?"),
    "printers": ("You can see this machine's printers in Settings under Printers, and add one there with Add "
                 "Printer."),
    "one": "The package index on this machine describes {names} {that}.",
    "removal": "On this machine, {names} are described {that}. Which one would you like removed?",
    "here": "{names}, on this machine already, {be} described {that}, so nothing has to be installed.",
    "application": "{names} {be} on this machine already, and {its} own description{s} cover{fit} that.",
    "none": "No package in this machine's index is described {that}.",
    "nearest": "The nearest to it: {names}.",
    "look": "`pkm search {word}` lists every package that holds that word in its name or description.",
    "which": "Which one would you like?",
    "another": "If you'd like one that isn't here yet, the index also describes {names} {that}: tell me which.",
}


def _listed(found: "list[Fit]", most: int = 6) -> str:
    """The names, each with its own description, six at most and the rest
    counted: never a list cut without a word."""
    what = [re.split(r"\s--\s|\s\(|\.\s", f.what, maxsplit=1)[0].rstrip(". ") for f in found[:most]]
    shown = [f"{f.name} ({w})" if w else f.name for f, w in zip(found, what)]
    if len(found) > most:
        shown.append(f"{len(found) - most} more")
    return shown[0] if len(shown) == 1 else ", ".join(shown[:-1]) + " and " + shown[-1]


def _that(asked: Wish, words: "tuple[str, ...]") -> str:
    """How the answer points to the wish: "as one" for the kind asked for, the
    words themselves where only the last of them fit."""
    if asked.job:
        return "for that"
    if words != asked.words:
        return "as " + ("an " if words[0][0] in "aeiou" else "a ") + " ".join(words)
    return "as one"


def _no_fit(asked: Wish, index) -> "list[str]":
    near = [] if asked.job else nearest(asked.words, index)
    word = asked.words[-1] if asked.job or len(asked.words) == 1 else asked.words[-2]
    return ([WISH_WORDS["none"].format(that=_that(asked, asked.words))]
            + ([WISH_WORDS["nearest"].format(names=_listed(near))] if near else [])
            + [WISH_WORDS["look"].format(word=word.rstrip("s") if len(word) > 3 else word)])


def _here_line(here: "list[Fit]") -> str:
    one = len(here) == 1
    return WISH_WORDS["application"].format(names=_listed(here, 3), be="is" if one else "are",
                                            its="its" if one else "their", s="" if one else "s",
                                            fit="s" if one else "")


def told_for_install(asked: Wish, index, installed) -> "tuple[str, str]":
    """(what the person is told of an install's wish, the one package an offer
    is made for, or ""): what is on this machine already first (``installed``
    says so of a package), then what the index holds, else that it holds none."""
    if asked.device != "":
        device = asked.device if asked.device and asked.device not in _MACHINE else "device"
        lines = [WISH_WORDS["driver"].format(device=device)]
        return " ".join(lines + ([WISH_WORDS["printers"]] if device.endswith("printer") else [])), ""
    packages, applications_here, words = fits(asked, index)
    that = _that(asked, words)
    here = [f for f in packages if installed(f.name)]
    other = [f for f in packages if f not in here]
    lines = []
    if here:
        lines.append(WISH_WORDS["here"].format(names=_listed(here), be="is" if len(here) == 1 else "are", that=that))
        if other:
            lines.append(WISH_WORDS["another"].format(names=_listed(other), that=that))
        return " ".join(lines), ""
    if applications_here:
        lines.append(_here_line(applications_here))
    if not other:
        near = _no_fit(asked, index)
        return " ".join(lines + (near[1:-1] if lines else near)), ""
    if applications_here:
        return " ".join(lines + [WISH_WORDS["another"].format(names=_listed(other), that=that)]), ""
    lines.append(WISH_WORDS["one"].format(names=_listed(other), that=that))
    if len(other) > 1:
        lines.append(WISH_WORDS["which"])
    return " ".join(lines), other[0].name if len(other) == 1 else ""


def told_for_search(query: str, index) -> str:
    """What a search that matched no package adds for a person who looks for a
    kind of program: what fits the words by its own description, on this
    machine or in the index; "" for a search of one name."""
    asked = Wish(query, tuple(w.lower() for w in _WORD.findall(query)))
    if not asked.words or (len(asked.words) == 1 and not _KIND.fullmatch(asked.words[0])):
        return ""
    packages, here, words = fits(asked, index)
    lines = [_here_line(here)] if here else []
    if packages:
        lines.append(WISH_WORDS["one"].format(names=_listed(packages), that=_that(asked, words)))
    else:
        near = _no_fit(asked, index)
        lines += near[1:-1] if here else near[1:]
    return " ".join(lines)


def told_for_removal(found: "list[Fit]") -> str:
    """The question where several packages installed here fit a removal's wish."""
    return WISH_WORDS["removal"].format(names=_listed(found), that="as one")
