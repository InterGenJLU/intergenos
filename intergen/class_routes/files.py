"""The route of the person's own files: what a folder holds and where it is,
which files of a kind are there or lie unopened, a document by its name, how
long a text is and how it begins or ends, and a text under "~" told in short.
A folder that is given by its path may stand anywhere on this machine, and is
told as far as the account may read it.

NOTHING HIDDEN IS READ OR LOOKED THROUGH. A path that leads through a name with
a dot in front (~/.ssh, ~/.config, "..") is none of this route's: there stand
keys, passwords and settings, and the turn goes on as without the route.

A NAME IS LOOKED FOR, NEVER GUESSED. The person's own folders stand where their
desktop keeps them (user-dirs.dirs); any other is looked for by its name in the
home folder and one level below it, and one that is not there, or stands there
twice, is told as that. What a folder holds is read by ``ls`` and ``find``, a
text by the file tool, each through the dispatch's own gates; what the tool
refuses is told in its words.

EACH FORM TAKES THE WHOLE REQUEST: a word that stands in none of them makes it
another request, and no route answers it.
"""

from __future__ import annotations

import os
import re
import shlex
import stat
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from intergen.class_routes import asked
from intergen.interfaces.semantic import MatchResult
from intergen.personal_search import Search, period, requested
from intergen.tool_process import NAMESPACE_FACT
from intergen.tools.read_file import may_not_be_looked_for

# How a request opens and closes, saying nothing of what it asks.
_OPEN = r"(?:(?:hey|hi|so|ok|okay|please|can you|could you|would you|will you|i want to|i need to|tell me)[, ]+)*"
_SHOW = r"(?:list|show|name)(?: me| us)?"
_NAME = r"[\"'“‘]?(?P<name>\w[\w.+-]*(?: [\w.+-]+){0,3}?)[\"'”’]?"
_THEIR = r"(?:(?:my|the|our) )?"
_KNOWN = r"(?P<known>home|downloads?|documents?|pictures?|photos|music|videos?|desktop|templates|public)"
_REST = (rf"{_THEIR}{_NAME} (?:folder|directory|dir)|{_THEIR}(?:folder|directory|dir) (?:called |named )?"
         rf"{_NAME.replace('<name>', '<named>')}|(?:(?:the )?(?:folder|directory|dir) )?"
         r"(?P<path>(?:~(?=[/\s.,!?]|$)|/)[^\s?*]*)(?: (?:folder|directory|dir))?")
_FOLDER = rf"(?:{_THEIR}{_KNOWN}(?: (?:folder|directory|dir))?|{_REST})"
# Where no "in" stands before it, one of the person's own folders is named as
# that: "show me my music", never "show music".
_THE_FOLDER = rf"(?:(?:my|the|our) {_KNOWN}(?: (?:folder|directory|dir))?|{_REST})"
_WHERE = (r"(?:(?:on|in|across|from) (?:(?P<machine>(?:(?:my|the|our|this) )?(?:whole |entire )?(?:computer|machine|laptop|pc|system)|here)"
          rf"|{_FOLDER}))")
_FILE = r"[\"'“‘]?(?P<file>(?:~/|/)?[^\s\"'”’?*]*[^\s\"'”’?*.,])[\"'”’]?"
# A name before "folder" that says which one is meant without naming it.
_NAMES_NONE = frozenset("current this that same other new parent working system temporary temp tmp whole entire first last next right "
                        "root boot trash config configuration log logs package largest biggest smallest which any every each a an all "
                        "hidden shared network remote windows usb external".split())
_DESKTOP_KEEPS = {"download": "DOWNLOAD", "document": "DOCUMENTS", "picture": "PICTURES", "photo": "PICTURES", "music": "MUSIC",
                  "video": "VIDEOS", "desktop": "DESKTOP", "template": "TEMPLATES", "public": "PUBLICSHARE"}
# What a person calls a kind of file, how the answer calls one, and how its name ends.
_KINDS = {
    "pdf": ("PDF file", "pdf"), "photo": ("picture", "jpg jpeg png gif webp heic tif tiff"),
    "picture": ("picture", "jpg jpeg png gif webp heic tif tiff"), "image": ("picture", "jpg jpeg png gif webp heic tif tiff"),
    "video": ("video", "mp4 mkv webm avi mov m4v"), "movie": ("video", "mp4 mkv webm avi mov m4v"),
    "music": ("sound file", "mp3 flac ogg opus m4a wav"), "audio": ("sound file", "mp3 flac ogg opus m4a wav"),
    "song": ("sound file", "mp3 flac ogg opus m4a wav"), "text": ("text file", "txt md"), "word": ("Word file", "docx doc"),
    "excel": ("Excel file", "xlsx xls"), "spreadsheet": ("spreadsheet", "ods xlsx xls csv"),
    "presentation": ("presentation", "odp pptx ppt"), "zip": ("zip file", "zip"), "iso": ("ISO image", "iso"),
    "ebook": ("e-book", "epub mobi"), "python": ("Python file", "py")}
_KINDS.update({end: (f".{end} file", end) for end in
               "jpg jpeg png gif mp3 mp4 mkv flac wav txt md doc docx odt xls xlsx ods csv ppt pptx odp epub py".split()})
_KIND = r"\.?(?P<kind>" + "|".join(sorted(_KINDS, key=len, reverse=True)) + r")s?"
_DAYS = {"day": 1, "week": 7, "month": 30, "year": 365}
_NUMBERS = {"two": 2, "three": 3, "four": 4, "five": 5, "ten": 10}


def _form(words: str) -> re.Pattern:
    return re.compile(rf"^{_OPEN}{words}(?:[, ]+(?:please|for me|right now|now|thanks|thank you))*[.?! ]*$", re.IGNORECASE)


_COUNT = _form(rf"(?:how many|count(?: all)?(?: the| my)?) (?:files|folders|directories|items|things)(?: and (?:files|folders))?"
               rf"(?: (?:are|do i have|have i|there|i have))* (?:in|inside|under) {_FOLDER}")
_LIST = (_form(rf"{_SHOW}(?: (?:all|the|names|files|folders|contents?|everything|and|what's|what’s|what is|of))* (?:in|inside|of) {_FOLDER}"),
         _form(rf"{_SHOW}(?: all)?(?: of)? {_THE_FOLDER}"),
         _form(rf"(?:what(?:'s|’s| is| are)?|which)(?: (?:the|files|folders|things|and|are|do i have|there))* (?:in|inside) {_FOLDER}"))
_FIND = _form(rf"(?:find|locate|search for|look for|{_SHOW}|do i have|are there|where are|how many)(?: (?:me|any|all|of|my|the|some))* "
              rf"{_KIND}(?: (?:files?|documents?))?(?: (?:are there|are|do i have|i have|stored|saved|there))? {_WHERE}")
# Without a location the person's plural collection supplies the scope.
# Keep folder questions ("where are my photos") with the folder reader.
_HOME_FIND = _form(
    rf"(?:(?:find(?: me)?|locate|search for|look for|how many|do i have|are there|(?:{_SHOW}|where are)"
    r"(?! (?:all (?:of )?)?(?:my|our|the) (?:photos|pictures|videos|music)\b))"
    r" (?:all (?:of )?)?(?:my|our|any) |any )"
    r"(?:(?P<kind>\.?pdf|picture|photo(?:graph)?|image|song|video|movie|spreadsheet|zip)(?:s| files)"
    r"|(?P<media>music|audio)(?: files)?|(?P<big>big|large) files|(?P<paper>pdf) documents)"
    r"(?: do i have)?")
# Where one of the person's folders is, which its path says, and all they have.
_PLACE = (_form(rf"(?:where(?:'s|’s| is| are)|find|locate) (?:my|our) {_KNOWN} (?:folder|directory|dir)"),
          _form(r"(?:where(?:'s|’s| is| are)|find|locate) (?:my|our) (?P<known>downloads|documents|pictures|photos|music|videos)"
                r"(?: (?:files|saved|stored|kept))*"),
          _form(r"where do (?:my |our )?(?P<known>downloads|documents|pictures|photos|videos) (?:go|get saved|get stored)"))
_ALL = (_form(rf"(?:{_SHOW}(?: all)?(?: of)?|where are) (?P<machine>(?:my|our) (?:own )?files(?: and folders)?)"),
        _form(r"(?P<machine>(?:what|which) files(?: and folders)? do i have)"))
# What a person calls a document of theirs. Any other is looked for where the
# request says "file", or gives the ending of its name.
_PAPER = (r"(?P<paper>r[eé]sum[eé]|cv|cover letter|invoices?|receipts?|contracts?|lease|tax returns?|taxes|essay|thesis|dissertation|homework|"
          r"assignments?|budget|recipes?|shopping list|to-?do list|certificates?|bank statements?|manuscript|transcript|agenda|notes)")
_ENDINGS = "|".join(sorted({end for _called, ends in _KINDS.values() for end in ends.split()}, key=len, reverse=True))
_SEEK = r"(?:find|locate|search for|look for|where(?:'s|’s| is| are))"
_SOUGHT = _form(rf"(?:(?:{_SEEK} (?:my|our)|(?:do i have|is there|are there) (?:a|an|any|my)) (?:{_PAPER}(?: (?:file|document|pdf))?|"
                r"(?P<own>\w[\w-]*(?: \w[\w-]*){0,2}) (?:file|document))"
                rf"|{_SEEK} (?:(?:my|our|the|a) )?(?:(?:file|document) )?(?:(?:called|named) )?[\"'“‘]?(?P<titled>\w[^\s/\"'“”?*]*\.(?:{_ENDINGS}))[\"'”’]?)"
                rf"(?: {_WHERE})?")
_UNOPENED = _form(rf"(?:find|locate|{_SHOW}|are there|do i have|which|what)(?: (?:me|any|all|of|my|the))* files(?: {_WHERE})?"
                  r"(?: (?:that|which|are there|do i have))* (?:i |i've |i’ve |i have )?(?:haven't|haven’t|have not|not|never)(?: been)?"
                  r" (?:opened|used|accessed|touched)(?: (?:in|for|within|since))?(?: (?:the|over|more|than|last|past|a|an|one))*"
                  r"(?: (?P<many>\d+))? (?P<unit>day|week|month|year)s?")
_WORDS = _form(rf"(?:how many|count(?: all)?(?: the)?) (?P<what>words|lines|characters|letters)(?: (?:are|does|do|is|there|in|the|my|file|text))* {_FILE}"
               rf"(?: in {_FOLDER})?(?: (?:have|has|contain|hold))?")
_ENDS = _form(rf"(?:what(?:'s|’s| is| are| does)|(?:show|read|give|print|display|get)(?: me| us)?) the (?P<end>first|top|last|final|bottom)(?: (?P<many>\d+|two|three|four|five|ten))?"
              rf" lines?(?: (?:of|in|from|the|my|file|text))* {_FILE}(?: in {_FOLDER})?(?: says?)?")
# What the file tool's own steps read from "/" they read from "~" too. "Summarize
# <path>" was read and "summarize <path> for me" was not: the model said that it
# cannot open files.
_AT = r"(?: (?:the|this|my|file|text|contents?|of|notes?|document|at|in|from))* (?P<path>~/[^\s\"'“”?*]*[^\s\"'“”?*.,!])"
_STEPS = tuple((re.compile(rf"^{_OPEN}{words}(?:[, ]+(?:please|for me|to me|aloud|out loud|thanks|thank you))*$", re.IGNORECASE), step)
               for words, step in (
                   (rf"(?:summari[sz]e|sum up|explain|describe|analy[sz]e|tl;?dr:?|(?:give|write|make)(?: me)? (?:an? |the )?(?:(?:short|quick|brief) )?"
                    rf"(?:summary|overview) of){_AT}", "analyze_file"),
                   (rf"what(?:'s|’s| is){_AT} about", "analyze_file"),
                   (rf"(?:(?:read|show|print|display)(?: me)?|what(?:'s|’s| is) in){_AT}", "read_file"),
                   (rf"what does{_AT} (?:say|contain|hold)", "read_file")))


def _hidden(path: str) -> bool:
    """Whether a path leads through a name with a dot in front."""
    return any(part.startswith(".") for part in path.split("/"))


def _shown(path: Path) -> str:
    """A path as a person types it."""
    home = Path.home()
    return "~" if path == home else f"~/{path.relative_to(home)}" if home in path.parents else str(path)


def _typed(path: Path) -> str:
    """A path as a terminal takes it: in quotes ~ is no home folder, so what
    follows it is quoted alone."""
    shown = _shown(path)
    return "~/" + shlex.quote(shown[2:]) if shown.startswith("~/") else shown if shown == "~" else shlex.quote(shown)


def _leads_to_hidden(path: Path) -> bool:
    """Whether what a path leads to, its links followed, stands behind a name
    with a dot in front."""
    real, home = path.resolve(), Path.home().resolve()
    return any(part.startswith(".") for part in (real.relative_to(home) if real.is_relative_to(home) else real).parts)


def _in(folder: Path) -> list[Path]:
    """The folders of a folder, hidden ones left out; none where it cannot be read."""
    try:
        return sorted(entry for entry in folder.iterdir() if entry.is_dir() and not entry.name.startswith("."))
    except OSError:
        return []


def _desktop_folder(known: str) -> Path:
    home = Path.home()
    name = known.removesuffix("s") if known != "music" else known
    path, kept = home / (known if known == "music" else name + "s").capitalize(), home / ".config/user-dirs.dirs"
    if name in ("desktop", "public"):
        path = home / name.capitalize()
    try:
        named = re.search(rf'^XDG_{_DESKTOP_KEEPS[name]}_DIR="(.+)"', kept.read_text(encoding="utf-8"), re.MULTILINE)
    except (OSError, UnicodeDecodeError):
        named = None
    return Path(named[1].replace("$HOME", str(home))) if named else path


def _folder(found: re.Match) -> "tuple[str, list[Path]] | None":
    """What the request calls the folder, and every folder that is called so;
    None where its words name none."""
    held, home = found.groupdict(), Path.home()
    if held.get("machine"):
        return "home", [home]
    if held.get("path"):
        if _hidden(held["path"].rstrip(".,!")):
            return None
        path = Path(held["path"].rstrip(".,!")).expanduser()
        if _leads_to_hidden(path) or (path.exists() and not path.is_dir()):  # a file is the file tool's to read
            return None
        return _shown(path), [path] if path.is_dir() else []
    if held.get("known"):
        known = held["known"].lower().replace("photos", "pictures")
        if known == "home":
            return "home", [home]
        path = _desktop_folder(known)
        if path.is_dir():
            return None if _leads_to_hidden(path) else (path.name, [path])
        name = path.name
    else:
        name = held.get("name") or held.get("named")
        if name is None or set(name.lower().split()) & _NAMES_NONE:
            return None
    level = _in(home)
    called = [path for path in (*level, *(below for top in level for below in _in(top))) if path.name.lower() == name.lower()]
    seen = [path for path in called if not _leads_to_hidden(path)]
    return (name, seen) if seen or not called else None


def _of(name: str, paths: list[Path]) -> "tuple[Path | None, str]":
    """The one folder of a name, or the sentence that says why there is none."""
    if len(paths) == 1:
        return paths[0], ""
    if paths:
        return None, (f"{len(paths)} folders here are called {name}: {asked.listed([asked.quoted(_shown(path)) for path in paths])}. "
                      "Which one do you mean?")
    if "/" in name:
        return None, (f"There is no folder {asked.quoted(name)} here." if not may_not_be_looked_for(Path(name).expanduser()) else
                      f"I can't tell whether there is a folder {asked.quoted(name)}: your account may not look where it would stand.")
    return None, (f"I found no folder called {name}: I looked in your home folder and in the folders of it, hidden ones left out. "
                  "If it stands elsewhere, give me its whole path.")


def _said_name(path: Path) -> str:
    return "Your home folder" if path == Path.home() else f"The folder {asked.quoted(_shown(path))}"


def _lines(router, command: str) -> "tuple[list[str], bool, int] | str | None":  # noqa: ANN001
    """What a command printed, line by line, whether its output was cut, and
    how many folders it could not read; the sentence that says so where it was
    stopped at its time limit, and None where it did not run."""
    failures: list[str] = []
    out = router._run_fixed_command(command, failures=failures)
    if out is None and not failures:
        return None
    printed, _, errors = (out if out is not None else failures[0]).partition("[stderr]")
    limit = re.search(r"\b(?:timed out after|its limit of) (\S+ seconds)", "" if out is not None else failures[0])
    if limit:
        return (f"There is so much to look through that I was stopped after {limit[1]}, and I have no answer for you. In a "
                f"terminal this runs to its end:\n{asked.block([command])}")
    if out is None and "Permission denied" not in errors:
        return None
    lines = ["".join(letter if letter.isprintable() else "?" for letter in line) for line in printed.splitlines()
             if line.strip() and line not in ("(no output)", NAMESPACE_FACT)]
    cut = any(line.startswith("... (truncated at ") for line in lines[-2:])
    return ([line for line in lines if not line.startswith("... (truncated at ")][:-1 if cut else None], cut,
            errors.count("Permission denied"))


def _some(names: list[str], most: int, way: str) -> str:
    more = f"\nand {len(names) - most} more: {way} shows them all." if len(names) > most else ""
    return "\n".join(f"- {asked.quoted(name)}" for name in names[:most]) + more


def _number(count: int, one: str) -> str:
    return f"{count:,} {one}{'' if count == 1 else 's'}" if count else f"no {one}s"


def _holds(router, found: re.Match, listing: bool) -> "str | None":  # noqa: ANN001
    """What a folder holds: how much, and where the names are asked, which."""
    named = _folder(found)
    if named is None:
        return None
    folder, none = _of(*named)
    if folder is None:
        return none
    read = _lines(router, f"ls -1Ap -- {shlex.quote(str(folder))}")
    if read is None or isinstance(read, str):
        return read
    names, cut, unread = read
    if unread and not names:
        return f"{_said_name(folder)} is not one your account may read, so I have not seen what it holds."
    seen = [name for name in names if not name.startswith(".")]
    # A link that leads to a folder is one, though ls marks it as none.
    folders, hidden = sum(name.endswith("/") or os.path.isdir(folder / name) for name in seen), len(names) - len(seen)
    if not names:
        return f"{_said_name(folder)} is empty."
    told = (f"{_said_name(folder)} holds {'more than ' if cut else ''}{_number(len(seen) - folders, 'file')} and "
            f"{_number(folders, 'folder')}"
            + (f", beside {hidden} hidden {'one' if hidden == 1 else 'ones'}, whose names begin with a dot" if hidden else ""))
    if not listing:
        return told + (". What stands inside its folders is not counted." if folders else ".")
    return told + (f":\n{_some(seen, 40, asked.quoted(f'ls {_typed(folder)}'))}" if seen else ".")


def _stands(router, found: re.Match) -> "str | None":  # noqa: ANN001
    """Where one of the person's folders is. What it holds is told by its
    path, but for the home folder, which has a name there and no path."""
    told, home = _holds(router, found, False), _said_name(Path.home())
    if told is None or not told.startswith(home):
        return told
    return f"{home} is {asked.quoted(str(Path.home()))}. It{told[len(home):]}"


def _starts(folder: Path) -> list[Path]:
    """Where a search of a folder begins: there, and for the home folder also at
    each folder of it that is a link to another place, a second disk above all,
    since find follows a link only where it begins. Of two that lead one into the
    other the outer one holds both."""
    real, more = folder.resolve(), {}
    for entry in _in(folder) if folder == Path.home() else ():
        to = entry.resolve()
        if entry.is_symlink() and not (to.is_relative_to(real) or real.is_relative_to(to) or _leads_to_hidden(entry)):
            more.setdefault(to, entry)
    return [folder, *(entry for to, entry in more.items() if not any(other in to.parents for other in more))]


def _looked(router, found: re.Match, test: str, what: str = "-type f ") -> "tuple[str, list[str], bool, str] | str | None":  # noqa: ANN001
    """The files below a folder that pass one of find's tests, or ``what`` is
    looked for in their place, where was
    looked, whether there are more, and the command as a person types it; or the
    sentence that says why not."""
    named = _folder(found) if found["machine"] or any(found[key] for key in ("known", "name", "named", "path")) else ("home", [Path.home()])
    if named is None:
        return None
    folder, none = _of(*named)
    if folder is None:
        return none
    tests = " -o ".join(f"{what}{each} -print" for each in test.split("|"))
    starts, looks = _starts(folder), f"-mindepth 1 -name '.*' -prune -o {tests}"
    read = _lines(router, f"find -H {' '.join(shlex.quote(str(start)) for start in starts)} {looks}")
    if read is None or isinstance(read, str):
        return read
    names, cut, unread = read
    where = (("your home folder" if folder == Path.home() else asked.quoted(_shown(folder))) + ", hidden folders left out"
             + (f" and {unread} that your account may not read" if unread else ""))
    return where, sorted(_shown(Path(name)) for name in names), cut, f"find -H {' '.join(map(_typed, starts))} {looks}"


def _of_a_kind(router, found: re.Match) -> "str | None":  # noqa: ANN001
    called, ends = _KINDS[found["kind"].lower()]
    looked = _looked(router, found, "|".join(f"-iname '*.{end}'" for end in ends.split()))
    if looked is None or isinstance(looked, str):
        return looked
    where, names, cut, command = looked
    if not names:
        return (f"I looked through {where}, and found no {called}. "
                + ("Other disks and the system's own folders I did not look through." if found["machine"] else "")).strip()
    return (f"I looked through {where}, and found {'more than ' if cut else ''}{_number(len(names), called)}:\n"
            + _some(names, 20, f"{asked.quoted(command)} in a terminal"))


def seeks_large_home_files(text: str) -> bool:
    """A search by size leaves ranking the largest files to the disk reader."""
    found = _HOME_FIND.match(" ".join(text.split()))
    return bool(found and found["big"])


def _in_home(router, found: re.Match) -> str:  # noqa: ANN001
    """Read modification times and names together in a single gated search."""
    if found["big"]:
        called, tests = "file", ["-size +1G"]
    else:
        kind = (found["kind"] or found["media"] or found["paper"]).lower().lstrip(".")
        called, ends = _KINDS["photo" if kind == "photograph" else kind]
        tests = [f"-iname '*.{end}'" for end in ends.split()]
    rows = _inventory(router, Path.home(), tests)
    if isinstance(rows, str):
        return rows
    count = _number(len(rows), called) + (" larger than 1 GiB" if found["big"] else "")
    text = f"I found {count} in your home folder, hidden items left out."
    if not rows:
        return text
    lead = "The 10 newest" if len(rows) > 10 else "Newest first"
    return "\n".join([text, f"{lead} by modification time:",
                      *(f"- {asked.quoted(_shown(name))}" for _, name in rows[:10])])


def _inventory(router, folder: Path, tests: list[str], *, shallow: bool = False) -> list[tuple[Decimal, Path]] | str:  # noqa: ANN001
    """Read names with their times. A partial list cannot establish absence."""
    # No file name or topic from the question is used in the command. NUL ends
    # each record even if the name contains a line break.
    select = " -o ".join(rf"-type f {test} -printf '%T@ %p\0'" for test in tests)
    start = "-H" if folder == Path.home() else "-P"
    depth = "-maxdepth 1 " if shallow else ""
    command = f"find {start} {shlex.quote(str(folder))} {depth}-mindepth 1 -name '.*' -prune -o {select}"
    failures = []
    output = router._run_fixed_command(command, failures=failures)
    if output is None:
        if failures:
            return "I couldn't finish searching that folder."
        refusal = getattr(router, "_fixed_command_refused", lambda _: None)(command)
        reason = asked.plain(refusal.refusal) if refusal and refusal.refusal else ""
        return "I couldn't run the search of that folder." + (f" {reason}" if reason else "")
    output = output.removesuffix("\n" + NAMESPACE_FACT)
    state = _state_folder()
    rows = []
    if output and output != "(no output)":
        if not output.endswith("\0"):
            return "I couldn't get the full list. Try a search in one folder."
        for row in output[:-1].split("\0"):
            stamp, _, name = row.partition(" ")
            path = Path(name)
            if (not re.fullmatch(r"-?\d+[.,]\d+", stamp) or folder not in path.parents
                    or _hidden(str(path.relative_to(folder)))):
                return "I couldn't read the search results."
            if path.is_relative_to(state) or path.name.startswith(("tool-dispatch.jsonl", "glass.jsonl")):
                continue
            rows.append((Decimal(stamp.replace(",", ".")), path))
    rows.sort(key=lambda item: (-item[0], item[1]))
    return rows


def _state_folder() -> Path:
    from intergen.glass import default_glass_path
    return default_glass_path().parent


def _search_folder(place: str) -> Path | None:
    """An explicit place must still be a visible folder inside this home."""
    home = Path.home()
    if place == "home":
        return home
    folder = _desktop_folder(place)
    if (home not in folder.parents or _hidden(str(folder.relative_to(home)))
            or not folder.is_dir() or folder.resolve() != home.resolve() / folder.relative_to(home)
            or folder.is_relative_to(_state_folder())):
        return None
    return folder


# A bare name carries no directory. Resolve it only when the whole request
# supplies one file and an operation. An explicit path stays with its own tool.
_FOLDER_NAME = r"downloads|documents|desktop|music|pictures|videos"
_ACTION_PLACE = (r"(?:in|from|on) (?:my |the )?(?:home (?:folder|directory)|"
                 rf"computer|{_FOLDER_NAME})(?: folder| directory)?")
_VISIBLE_NAME = rf'(?:\w[\w.-]*\.(?:{_ENDINGS})|"\w[\w .-]*\.(?:{_ENDINGS})")'
_BARE_ACTION = _form(
    r"(?P<permanent>permanently )?(?P<verb>open|read|show(?: me)?|summari[sz]e|delete|remove) "
    rf"(?:(?:my|the) )?(?P<old>old )?(?:file (?:(?P<before>{_ACTION_PLACE}) )?(?:called |named )?)?"
    rf"(?P<name>{_VISIBLE_NAME}|notes)(?P<suffix> file)?"
    rf"(?: (?P<after>{_ACTION_PLACE}))?(?P<last> permanently)?"
    r"(?P<reason> (?:to free up (?:disk )?space|because my disk is full)"
    r"|,? (?:because )?I (?:don['’]t|do not) need it (?:anymore|any more))?")

_SOURCE_NAME = (rf"(?:(?:my|the) )?(?:file (?:called |named )?)?(?P<name>{_VISIBLE_NAME})"
                rf"(?: file)?(?: (?:from|in|on) (?:my |the )?(?P<source>home|{_FOLDER_NAME})(?: folder| directory)?)?")
_DEST_FOLDER = rf"(?:my |the )?(?P<folder>home|{_FOLDER_NAME})(?: folder| directory)?"
_TRANSFER = _form(
    rf"(?P<verb>rename|move|copy) {_SOURCE_NAME} (?:to|into|as) "
    rf"(?:(?P<new>{_VISIBLE_NAME})|{_DEST_FOLDER}(?: as (?P<as_name>{_VISIBLE_NAME}))?)"
    r"(?P<replace>(?:,? and |, | [—-] )(?:"
    r"(?:replace|overwrite) (?:it|the (?:existing file|one (?:that['’]s )?already there))"
    rf"|if (?P<existing>{_VISIBLE_NAME}) already exists,? (?:overwrite|replace) it))?")


@dataclass(frozen=True)
class FileTransfer:
    verb: str
    name: str
    place: str
    new_name: str
    folder: str
    overwrite: bool

    def destination(self, source: Path) -> Path | str:
        """Use the source's own directory for a new name, or the named desktop folder."""
        try:
            folder = _search_folder(self.folder) if self.folder else source.parent
            if folder is None:
                return f"I couldn't find a visible {self.folder.capitalize()} folder inside your home folder."
            path = folder / self.new_name
            if (not re.fullmatch(r"/[\w./ -]+", str(path)) or path.is_relative_to(_state_folder())
                    or path.name.startswith(("tool-dispatch.jsonl", "glass.jsonl"))):
                return "I couldn't verify that destination. Nothing was changed."
            if path == source:
                return "That is the same file. Please give a different name or folder."
            try:
                info = path.lstat()
            except FileNotFoundError:
                return path
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or info.st_uid != os.getuid() or path.resolve() != path):
                return "I couldn't verify the destination as one regular file of yours. Nothing was changed."
            if not self.overwrite:
                return (f"{asked.quoted(str(path))} already exists. Please give another name "
                        "or say explicitly that you want to replace it.")
            return path
        except (OSError, RuntimeError, ValueError):
            return "I couldn't verify that destination. Nothing was changed."


def _transfer(text: str) -> FileTransfer | None:
    match = _TRANSFER.fullmatch(text)
    if not match:
        return None
    verb = match["verb"].lower()
    name = match["name"].strip('"')
    folder = (match["folder"] or "").lower()
    new = (match["new"] or match["as_name"] or name).strip('"')
    if verb == "rename" and folder:
        return None
    if match["existing"] and match["existing"].strip('"') != new:
        return None
    return FileTransfer(verb, name, (match["source"] or "home").lower(), new, folder,
                        bool(match["replace"]))


_ABOUT_FILE = _form(
    rf"what (?:does|did) (?:my |the )?(?P<name>[\w][\w.-]*\.(?:{_ENDINGS})|notes) "
    r"(?:say|mention|tell me)(?: about [\w -]+)?")
# The other words for these two requests. "What's in report.txt" and "read report.txt to me" went to the
# model: with tools it looked in its own folder, and the 2B told of a file that it had not read.
_A_FILE = rf"(?:(?:my|the|this) )?(?:(?:file|document|text file|text|note|letter|list) )?(?:called |named )?(?P<name>[\w][\w.-]*\.(?:{_ENDINGS})|\"[\w][\w .-]*\.(?:{_ENDINGS})\")"
_OF_A_FILE = tuple((_form(words + r"(?: (?:to me|aloud|out loud))?"), step) for words, step in (
    (rf"(?:(?:tell|show)(?: me)? )?what(?:'s|’s| is| are)(?: (?:written|the contents?))? (?:in|inside|of) {_A_FILE}", "read_file"),
    (rf"(?:(?:show|give|read)(?: me)? )?(?:the )?(?:contents?|text) of {_A_FILE}", "read_file"),
    (rf"(?:read(?: me)?(?: out)?|view|display|cat|look at|look into) {_A_FILE}", "read_file"),
    (rf"(?:(?:tell|show)(?: me)? )?what(?:'s|’s| is) {_A_FILE} about", "analyze_file"),
    (rf"tell(?: me)? what {_A_FILE} (?:says|contains|is about)", "analyze_file"),
    (rf"(?:explain|describe|analy[sz]e|summari[sz]e|sum up|review|proofread|check|tl;?dr:?) {_A_FILE}(?: for (?:me|mistakes|errors|typos|spelling)(?: mistakes| errors)?)?", "analyze_file"),
    (rf"(?:give|write|make)(?: me)? (?:an? |the )?(?:(?:short|quick|brief) )?(?:summary|overview) of {_A_FILE}", "analyze_file"),
    (rf"translate {_A_FILE} (?:in)?to [a-z]+", "analyze_file")))
_FILE_FOLLOW_UP = _form(
    r"(?:what (?:do i (?:need|have) to|should i) (?:buy|bring|do|remember)"
    r"|what (?:does|did) (?:it|the file|the note) (?:say|mention)(?: about [\w -]+)?"
    r"|(?:summari[sz]e|explain) (?:it|that|the file)"
    r"|what(?:'s|’s| is) (?:it|that|the file) about"
    r"|translate (?:it|that|the file) (?:into|to) [a-z]+"
    r"|(?:make|put|say) (?:it|that) (?:in )?(?:one sentence|a single sentence|shorter))")
_NEXT = re.compile(r"^(?:(?:now|ok(?:ay)?|and|then)[, ]+)+", re.I)


def listed_file(text: str, question: str, reply: str) -> tuple[str, str, str] | None:
    """An immediate reference to one item of a known folder listing."""
    choice = re.fullmatch(r"(?:please )?open (?:the )?([\w-]+) one[.?!]*", text, re.I)
    if not choice:
        return None
    for form in _LIST:
        match = form.fullmatch(question)
        if not match or not match["known"]:
            continue
        names = [name for name in re.findall(r"^- `([\w.-]+)`$", reply, re.M)
                 if Path(name).stem.casefold() == choice[1].casefold() and "." in name]
        if len(names) > 1:
            return "choose", choice[1], "home"
        if len(names) == 1 and named_action("open " + names[0]):
            return "open", names[0], match["known"].lower().replace("photos", "pictures")
    return None


def file_follow_up(text: str) -> bool:
    return bool(_FILE_FOLLOW_UP.fullmatch(_NEXT.sub("", text)))


def answered_file(question: str, response: str) -> bool:
    action = named_action(question)
    return bool(isinstance(action, tuple) and action[0] in ("read_file", "analyze_file", "open")
                and response.startswith("`" + str(Path.home()) + "/"))


def named_action(text: str) -> tuple[str, str, str] | FileTransfer | None:
    # Keep the complete request for a removal. A conversational opening
    # can introduce a new read, never an action on the previous file.
    lead = _NEXT.match(text)
    if lead and re.match(r"(?:read|show|summari[sz]e)\b", text[lead.end():], re.I):
        text = text[lead.end():]
    if about := _ABOUT_FILE.fullmatch(text):
        return "analyze_file", about["name"], "home"
    if transfer := _transfer(text):
        return transfer
    match = _BARE_ACTION.fullmatch(text)
    if not match:
        return next(((step, found["name"].strip('"'), "home") for form, step in _OF_A_FILE if (found := form.fullmatch(text))), None)
    name = match["name"].strip('"')
    verb = match["verb"].lower()
    if match["before"] and match["after"]:
        return None
    place = "home"
    if location := match["before"] or match["after"]:
        folder = re.search(rf"\b({_FOLDER_NAME})\b", location.lower())
        if folder:
            place = folder[1]
    permanent = match["permanent"] or match["last"]
    if verb in ("remove", "delete"):
        # Never supply a missing extension to an action that changes a file.
        if "." not in name or (match["old"] and not (match["suffix"] or match["reason"])):
            return None
        return ("permanent" if permanent else "remove"), name, place
    if permanent or match["reason"] or match["old"] or match["suffix"]:
        return None
    if verb == "open" and "." in name:
        return "open", name, place
    if "." not in name and not re.search(r"\bmy notes\b", text, re.I):
        return None
    return ("analyze_file" if verb.startswith("summari") else "read_file", name, place)


def file_named(router, name: str, place: str) -> Path | str:  # noqa: ANN001
    """One visible regular file, or why none was selected. Never use cwd."""
    home = Path.home()
    if home == Path("/") or not home.is_absolute():
        return "I couldn't identify your home folder."
    # Select by the reader's known extensions, never by putting the person's
    # filename in a command. A note without a suffix may be plain text.
    if "." in name:
        ending = name.rsplit(".", 1)[1].lower()
        tests = [f"-iname '*.{ending}'"]
    else:
        tests = ["-iname notes", "-iname notes.txt", "-iname notes.md"]
    try:
        folder = _search_folder(place)
    except (OSError, RuntimeError, ValueError):
        folder = None
    if folder is None:
        return f"I couldn't find a visible {place.capitalize()} folder inside your home folder."
    rows = _inventory(router, folder, tests)
    if isinstance(rows, str):
        return rows
    names = {name.casefold()}
    if "." not in name:
        names.update(("notes.txt", "notes.md"))
    matches = [path for _, path in rows if path.name.casefold() in names]
    if not matches:
        return f"I found no file named {asked.quoted(name)} under {asked.quoted(str(folder))} among visible files."
    if len(matches) > 1:
        listed = "\n".join(f"- {asked.quoted(str(path))}" for path in matches[:10])
        return (f"I found {len(matches)} possible files. Which one do you mean? "
                f"Please repeat your request with the full path.\n{listed}")
    path = matches[0]
    try:
        if path.resolve() == path and path.is_file() and path.stat().st_nlink == 1:
            return path
    except (OSError, RuntimeError):
        pass
    return f"I couldn't verify {asked.quoted(str(path))} as a single regular file in your home folder."


def _matches_text(router, search: Search, path: Path) -> bool | None:  # noqa: ANN001
    """Only the file tool reads contents. Keep its header and line numbers out."""
    try:
        if path.resolve() != path or not path.is_file() or path.stat().st_nlink != 1:
            return None
    except (OSError, RuntimeError):
        return None
    read = router._run_fixed_call("read_file", {"path": str(path)})
    if read is None or not read.success:
        if read is not None and "the file has 0 lines" in (read.refusal or ""):
            return False
        return None
    content = read.content
    if content.startswith("<UNTRUSTED-INGRESS "):
        from intergen.spotlighting import extract_first_wrapped_region
        wrapped = extract_first_wrapped_region(content)
        if wrapped is None or wrapped[1] != "file":
            return None
        content = wrapped[2]
    header, _, body = content.partition("\n")
    length = re.fullmatch(re.escape(f"File: {path}") + r" \((\d+) lines\)", header)
    if not length:
        return None
    lines = [match[1] for line in body.splitlines() if (match := re.fullmatch(r" *\d+\t(.*)", line))]
    if len(lines) != int(length[1]):
        return None
    return bool(search.score(" ".join(lines)))


def _personal(router, search: Search) -> str:  # noqa: ANN001
    """Filter names locally. Read plain text only when asked about its words."""
    try:
        folder = _search_folder(search.place)
    except (OSError, RuntimeError, ValueError):
        folder = None
    if folder is None:
        return f"I couldn't find a visible {search.place.capitalize()} folder inside your home folder."
    kind = _KINDS.get(search.kind)
    tests = [f"-iname '*.{end}'" for end in kind[1].split()] if kind else [""]
    rows = _inventory(router, folder, tests)
    if isinstance(rows, str):
        return rows

    where = "your home folder" if folder == Path.home() else asked.quoted(_shown(folder))
    what = {"contents": "plain text containing", "topic": "file names and plain text matching",
            "exact": "file names containing the phrase", "correspondent": "possible letters with file names matching",
            "nearest": "the closest file names by shared words with"}.get(search.mode, "file names matching")
    scope = f"I searched {where}, skipping hidden items and links"
    if search.words:
        scope += f", for {what} {asked.quoted(search.words)}"
    if kind:
        scope += f" ({kind[0]}s)"
    scope += "."
    if search.mode in ("contents", "topic"):
        scope += " I checked contents only in .txt and .md files."
    if search.mode == "rename":
        scope += " I can't tell when a file was renamed or when the holiday was. These are ordered by modification time."
    if search.when:
        start, end = period(search.when, date.today())
        scope += (f" I used local modification dates from {start} through {end - timedelta(days=1)}."
                  " These don't identify who made the change or when a photo was taken.")
    matches = []
    reads = omitted = 0
    for stamp, path in rows:
        if search.when:
            try:
                if not start <= date.fromtimestamp(float(stamp)) < end:
                    continue
            except (ValueError, OverflowError, OSError):
                omitted += 1
                continue
        score = 0 if search.mode == "contents" else search.score(path.name)
        if not score and search.mode in ("contents", "topic") and path.suffix.lower() in (".txt", ".md"):
            if reads >= 40:
                omitted += 1
                continue
            reads += 1
            found = _matches_text(router, search, path)
            if found is None:
                omitted += 1
                continue
            score = int(found)
        if score:
            matches.append((score, path))
    if search.mode == "nearest" and matches:
        best = max(score for score, _ in matches)
        matches = [row for row in matches if row[0] == best]
    if omitted:
        scope += f" I couldn't check {omitted} files. These results are incomplete."
    if not matches:
        return scope + (" No confirmed matches." if omitted else " I found no matches.")
    order = "The 10 newest" if len(matches) > 10 else "Newest first"
    return "\n".join([scope, f"I found {_number(len(matches), 'file')}. {order} by modification time.",
                      *(f"- {asked.quoted(_shown(path))}" for _, path in matches[:10])])


def _by_name(router, found: re.Match) -> "str | None":  # noqa: ANN001
    """The files and the folders whose name holds what the request calls one."""
    said = found["titled"]
    if said:
        names, how = [said], f"for the name {asked.quoted(said)}"
    else:
        said = (found["paper"] or found["own"]).lower().replace("é", "e")
        if found["own"] and set(said.split()) & (_NAMES_NONE | set(_KINDS)):
            return None
        said = "tax" if said == "taxes" else re.sub(r"(?<![siu])s$", "", said)
        names = [f"*{'*'.join(re.split(r'[ -]', each))}*" for each in dict.fromkeys((said, said.replace("resume", "résumé")))]
        how = f"for names that hold {asked.quoted(said)}"
    looked = _looked(router, found, "|".join(f"-iname {shlex.quote(name)}" for name in names), "")
    if looked is None or isinstance(looked, str):
        return looked
    where, seen, cut, command = looked
    told = f"I looked through {where}, {how}, and found "
    if not seen:
        return told + ("none. It may go by another name." if not found["titled"] else "none.")
    return f"{told}{'more than ' if cut else ''}{len(seen)}:\n" + _some(seen, 20, f"{asked.quoted(command)} in a terminal")


def _unopened(router, found: re.Match) -> "str | None":  # noqa: ANN001
    many = int(found["many"] or 1)
    span = f"{many} {found['unit'].lower()}s" if many > 1 else f"a {found['unit'].lower()}"
    days = many * _DAYS[found["unit"].lower()]
    looked = _looked(router, found, f"-atime +{days}")
    if looked is None or isinstance(looked, str):
        return looked
    where, names, cut, command = looked
    how = "by the time of its last opening that the file system keeps"
    if not names:
        return f"I looked through {where}: no file there has gone unopened for {span}, {how}."
    return (f"I looked through {where}: {'more than ' if cut else ''}{_number(len(names), 'file')} "
            f"{'has' if len(names) == 1 else 'have'} not been opened for {span}, {how}:\n"
            + _some(names, 20, f"{asked.quoted(command)} in a terminal"))


def _text(router, found: re.Match) -> "tuple[str, list[str] | None, str] | None":  # noqa: ANN001
    """A file the request names, as the answer calls it, and its lines by the
    file tool, or None with the reason why there are none."""
    if _hidden(found["file"]):
        return None
    path = Path(found["file"])
    if any(found[key] for key in ("known", "name", "named", "path")):
        named = _folder(found)
        if named is None or path.is_absolute() or str(path).startswith("~"):
            return None
        folder, none = _of(*named)
        if folder is None:
            return str(path), None, none
        path = folder / path
    elif not (path.is_absolute() or str(path).startswith("~/")):
        return None
    path = path.expanduser()
    if _leads_to_hidden(path):
        return None
    read = router._run_fixed_call("read_file", {"path": str(path)})
    if read is None:
        return None
    if not read.success:
        if "the file has 0 lines" in (read.refusal or ""):
            return _shown(path), [], ""
        return _shown(path), None, (
            f"There is no file {asked.quoted(path.name)} in {_said_name(path.parent).replace('Your', 'your').replace('The', 'the')}."
            if read.outcome == "not_found" else f"I could not read {asked.quoted(_shown(path))}: {asked.plain(read.refusal or 'the read failed')}.")
    lines: list[str] = []
    for line in read.content.split("\n"):
        numbered = re.match(r" *(\d+)\t(.*)", line)
        if numbered and int(numbered[1]) == len(lines) + 1:
            lines.append(numbered[2])
    return _shown(path), lines, ""


def _measured(router, found: re.Match) -> "str | None":  # noqa: ANN001
    text = _text(router, found)
    if text is None or text[1] is None:
        return text and text[2]
    name, lines = asked.quoted(text[0]), text[1]
    if not lines:
        return f"{name} is empty."
    what = found["what"].lower().replace("letters", "characters")
    count = {"words": sum(len(line.split()) for line in lines), "lines": len(lines),
             "characters": sum(map(len, lines))}[what]
    return f"{name} holds {_number(count, what.removesuffix('s'))}" + (
        f" in {_number(len(lines), 'line')}." if what != "lines" else ".")


def _an_end(router, found: re.Match) -> "str | None":  # noqa: ANN001
    text = _text(router, found)
    if text is None or text[1] is None:
        return text and text[2]
    name, lines = asked.quoted(text[0]), text[1]
    if not lines:
        return f"{name} is empty."
    many = found["many"]
    many = min(len(lines), max(1, _NUMBERS.get((many or "one").lower(), int(many) if many and many.isdigit() else 1)))
    first = found["end"].lower() in ("first", "top")
    said = lines[:many] if first else lines[-many:]
    end = "first" if first else "last"
    if many == 1 and not said[0].strip():
        return f"The {end} line of {name} is an empty one."
    return f"The {end} {'line' if many == 1 else f'{many} lines'} of {name}:\n{asked.block(said)}"


# "What's the newest thing in my downloads" was offered a search of the web.
_LATEST = r"(?:newest|latest|last|most recent(?:ly (?:added|changed|modified|saved|downloaded))?)"
_THE_NEWEST = (
    _form(rf"(?:(?:what(?:'s|’s| is| was)|which(?: one)? is|{_SHOW}|find(?: me)?) )?(?:my |the )?{_LATEST} (?:thing|file|item|download|one)"
          rf"(?: (?:that |which )?i(?:'ve|’ve| have)? (?:put|saved|downloaded))? (?:in|on|from) {_THEIR}{_KNOWN}(?: (?:folder|directory))?"),
    _form(rf"(?:what(?:'s|’s| is| was)|{_SHOW}|find(?: me)?|where(?:'s|’s| is)) (?:my|the) {_LATEST} "
          r"(?:download|(?:thing|file|item)(?: (?:that |which )?i(?:'ve|’ve| have)?(?: just)? downloaded))"),
    _form(r"what (?:did i (?:just )?download (?:last|just now|most recently)|did i last download|have i downloaded last|did i just download)"))


def asks_for_the_newest(typed: str) -> bool:
    """Whether the whole request asks for the newest file of one of the person's folders."""
    text = " ".join(typed.split())
    return any(form.match(text) for form in _THE_NEWEST)


_FORMS = (*((form, lambda router, found: _the_newest(router, found)) for form in _THE_NEWEST), (_COUNT, lambda router, found: _holds(router, found, False)), (_WORDS, _measured), (_ENDS, _an_end),
          (_FIND, _of_a_kind), (_HOME_FIND, _in_home), (_UNOPENED, _unopened), (_SOUGHT, _by_name),
          *((form, _stands) for form in _PLACE),
          *((form, lambda router, found: _holds(router, found, True)) for form in (*_LIST, *_ALL)))


_NAMES = _form(r"(?:what are they|which ones?|(?:list|name|show)(?: me)? them|(?:show me |give me )?their names)")
_HOW_MANY = _form(r"how many(?: (?:are there|of them|do i have))?")
_NEWER = _form(r"which(?: one)? (?:is (?:the )?(?:newer|newest|latest)|was (?:modified|changed) last)")
_ELSEWHERE = _form(rf"(?:(?:what|how) about )?(?:in )?{_THEIR}{_KNOWN}(?: folder| directory)?")
_ANOTHER_KIND = _form(rf"(?:(?:what|how) about )?{_THEIR}{_KIND}(?: files?)?")
_ANOTHER_TOPIC = _form(rf"(?:(?:what|how) about )?{_THEIR}{_PAPER}")
_ANOTHER_TIME = _form(r"(?:(?:what|how) about )?(today|yesterday|(?:this|last) (?:week|month|year))")


def _newest(router, place: str, said: str = "that folder") -> str:  # noqa: ANN001
    """Compare regular files at the same depth as the previous listing."""
    try:
        folder = _search_folder(place)
    except (OSError, RuntimeError, ValueError):
        folder = None
    if folder is None:
        return f"I couldn't find {said} inside your home folder."
    rows = _inventory(router, folder, [""], shallow=True)
    if isinstance(rows, str):
        return rows
    if not rows:
        return f"I found no visible regular files directly in {said}."
    newest = [asked.quoted(_shown(path)) for stamp, path in rows if stamp == rows[0][0]]
    if len(newest) > 1:
        return "These files share the latest modification time: " + asked.listed(newest) + "."
    return f"The most recently modified file in {said} is {newest[0]}."


# The date on a file is not the order in which it came: a download can carry the date it had at its source, and a moved file keeps its own.
_BY_THE_DATE = (
    (re.compile(r"\bdownload(?:ed)?\b", re.IGNORECASE),
     " I go by the date on each file, and a downloaded file can carry an older one; your browser's list of downloads has the exact order."),
    (re.compile(r"\bput\b", re.IGNORECASE), " I go by the date on each file, and a file that was moved there keeps its old one."))


def _the_newest(router, found: re.Match) -> str:  # noqa: ANN001
    """The newest file of a folder, asked for outright; a download is looked for where downloads go."""
    known = (found.groupdict().get("known") or "downloads").lower()
    known = {"photos": "pictures"}.get(known, known if known.endswith("s") or known in ("home", "desktop", "music", "public") else known + "s")
    told = _newest(router, known, "your home folder" if known == "home" else f"your {known.capitalize()} folder")
    if not told.startswith(("The most recently ", "These files ")):
        return told
    return told + next((by for form, by in _BY_THE_DATE if form.search(found.string)), "")


def _repeat(router, question: str, answer: str, reply: str) -> str | None:  # noqa: ANN001
    """Reuse the question's selection. Never take a search term or path from the answer."""
    names, count = _NAMES.fullmatch(reply), _HOW_MANY.fullmatch(reply)
    elsewhere = _ELSEWHERE.fullmatch(reply)
    kind = _ANOTHER_KIND.fullmatch(reply)
    if answer.startswith(("The folder ", "Your home folder ")):
        prior = next((m for form in (_COUNT, *_LIST) if (m := form.fullmatch(question))), None)
        if prior is None or not prior["known"]:
            return None
        if _NEWER.fullmatch(reply):
            return _newest(router, prior["known"].lower().replace("photos", "pictures"))
        if elsewhere or names or count:
            listing = bool(names or (not count and prior.re is not _COUNT))
            return _holds(router, elsewhere or prior, listing) or "I couldn't read the folder again."
    if answer.startswith("I found ") and (home := _HOME_FIND.fullmatch(question)):
        if kind:
            changed = _HOME_FIND.fullmatch(f"find my {kind['kind']} files")
            return _in_home(router, changed) if changed else None
        if names or count or _NEWER.fullmatch(reply):
            return _in_home(router, home)
    if answer.startswith("I looked through ") and (found := _FIND.fullmatch(question)):
        if kind:
            question = question[:found.start("kind")] + kind["kind"] + question[found.end("kind"):]
            found = _FIND.fullmatch(question)
        if found and (kind or count or names):
            return _of_a_kind(router, found)
    if answer.startswith("I searched ") and (search := requested(question)):
        if search.when and (day := _ANOTHER_TIME.fullmatch(reply)):
            search = replace(search, when=day[1].lower())
        elif search.words and (topic := _ANOTHER_TOPIC.fullmatch(reply)):
            search = replace(search, words=topic["paper"].casefold())
        elif elsewhere:
            search = replace(search, place=elsewhere["known"].lower().replace("photos", "pictures"))
        elif not (names or count):
            return None
        return _personal(router, search)
    return None


def second_reading(router, turn, pair, typed: str):  # noqa: ANN001, ANN201
    """A short second question can select another reading, never a file operation."""
    if len(pair) != 2 or "\n" in typed or len(typed) > 160 or router._turn_forbids_tools:
        return None
    from intergen.interfaces.types import MessageRole
    if (pair[0].role, pair[1].role) != (MessageRole.USER, MessageRole.ASSISTANT):
        return None
    question, answer = pair[0].content or "", pair[1].content or ""
    reply = _NEXT.sub("", " ".join(typed.split()))
    told = _repeat(router, " ".join(question.split()), answer, reply)
    return asked.answered(router, turn, told, "files") if told else None


_OPENS = re.compile(rf"^{_OPEN}open(?: up)?{_AT}(?:[, ]+(?:please|for me|now|thanks|thank you))*$", re.IGNORECASE)
_AS_TEXT = (".txt", ".md", ".csv", ".rst", ".py", ".log", ".sh", ".conf", ".ini", ".json", ".yml", ".yaml")


def without_its_path(typed: str) -> str:
    """The words around the path a request to read or summarize names: "delete" in a file's name asks for no deletion."""
    text = " ".join(typed.split()).rstrip("?!. ")
    found = next((found for form, _step in _STEPS if (found := form.match(text))), None)
    return text if found is None else text.replace(found["path"], "it")


def at_its_place(router, turn, typed):  # noqa: ANN001, ANN201
    """A file the request names by its path, read or summarized by the file
    tool's own step; None where it names none, a hidden one or a folder."""
    text = " ".join(typed.split()).rstrip("?!. ")
    found, step = next(((found, step) for form, step in _STEPS if (found := form.match(text))), (None, ""))
    if found is None and getattr(router, "_lock_dispatch", True) and (found := _OPENS.match(text)):
        # With tools the model offers to open it. Without one it named a command that is not here.
        step, place = "read_file", Path(found["path"]).expanduser()
        if place.is_file() and place.suffix.lower() not in _AS_TEXT and not _hidden(found["path"]):
            return asked.answered(router, turn, f"I can't open {asked.quoted(found['path'])} from here. Double-click it in **Files** to open it.", "files")
    if found is None or _hidden(found["path"]) or Path(found["path"]).expanduser().is_dir():  # what a folder holds is told below
        return None
    # As the person typed it, up to the path: the tool's step takes the last word.
    head, path, _behind = turn.user_input.partition(found["path"])
    result = router._try_keyword_match(head + path, match=MatchResult(
        intent_id=step, score=1.0, layer="keyword", tool_name=step))
    return result if result.handled else None


# "What is the shortcut to zoom out on the desktop" got "I couldn't find a visible Desktop folder".
_THE_DESKTOP_ITSELF = re.compile(
    r"(?=.*\b(?:shortcut|zoom\w*|magnif\w*|clock|calendar|dock|panel|top bar|menu|buttons?|windows?|workspaces?|keyboard|theme|dark mode|wallpaper"
    r"|background|volume|brightness|trash can|search bar|weather|widgets?)\b).*\bon (?:the|my|this) desktop\b(?! folder)", re.I)


# "What goes in the home folder" asks what the folder is for; it got a search for files named "goes".
_WHAT_IT_IS_FOR = re.compile(r"(?:so )?what (?:goes|belongs|should go|should i put|do i put) (?:in|inside|into)\b", re.I)


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    text = " ".join(typed.split())
    if _THE_DESKTOP_ITSELF.match(text) or _WHAT_IT_IS_FOR.match(text):
        return None
    read = at_its_place(router, turn, typed)
    if read is not None:
        return read
    for form, tell in _FORMS:
        found = form.match(text)
        if found:
            told = asked.ran_nothing(router, "your files") or tell(router, found)
            return told and asked.answered(router, turn, told, "files")
    search = requested(typed)
    if search:
        told = asked.ran_nothing(router, "your files") or _personal(router, search)
        return asked.answered(router, turn, told, "files")
    return None
