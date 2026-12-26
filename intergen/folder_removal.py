# SPDX-License-Identifier: GPL-3.0-or-later
"""Read one folder from the person's request and compare it with a proposal.

This module never dispatches a command. The router must check the plain
command with the command classifier before handing it to normal review.
"""

import re
import shlex
import stat
from pathlib import Path

from intergen.request_frames import request_phrase

# The whole request must identify the folder. Neither a command supplied by
# the person nor a sentence containing another instruction is a folder request.
_LOCATION = r"(?:Desktop|Documents|Downloads|Music|Pictures|Videos)"
_PATH = r"""(?:~?/[\w./-]+|"~?/[\w./ -]+"|'~?/[\w./ -]+')"""
_REQUEST = re.compile(
    r"(?:remove|delete) (?:my |the )?(?:folder at |directory at )?"
    rf"(?P<path>{_PATH})(?: folder| directory)?"
    r"(?: and (?:everything inside it|all its contents))?", re.I)
_IN = re.compile(
    rf"(?:remove|delete) (?:my |the )?(?P<name>[\w.-]+) (?:folder|directory) "
    rf"in (?:my )?(?P<place>{_LOCATION})(?: folder)?", re.I)
_REPLY = re.compile(rf"(?:it['’]s |it is )?in (?:my )?(?P<place>{_LOCATION})(?: folder)?", re.I)


def requested(text: str) -> str | None:
    """One path as typed, preserving case, spaces and a trailing slash."""
    text = request_phrase(text)
    if found := _IN.fullmatch(text):
        return f"~/{found['place'].capitalize()}/{found['name']}"
    if found := _REQUEST.fullmatch(text):
        path = found["path"]
        return path[1:-1] if path[0] in "'\"" else path
    return None


def located(name: str, reply: str) -> str | None:
    """The next reply can locate only the folder the person just named."""
    if place := _REPLY.fullmatch(reply):
        return f"~/{place['place'].capitalize()}/{name}"
    path = requested(reply) or reply
    if path.rstrip("/").rsplit("/", 1)[-1] == name:
        return path
    return None


def _own_path(path: str) -> str | None:
    if not re.fullmatch(r"~?/[\w./ -]+", path) or path != path.strip():
        return None
    if any(p in ("", ".", "..") for p in path.removesuffix("/").split("/")[1:]):
        return None
    try:
        home = Path.home()
        target = Path(path).expanduser()
        if home == Path("/") or home not in target.parents:
            return None
        # Refuse links in any component, even when the leaf is absent.
        # A missing leaf in an otherwise ordinary path is for rm to report.
        for part in (*reversed(target.parents), target):
            try:
                if stat.S_ISLNK(part.lstat().st_mode):
                    return None
            except FileNotFoundError:
                break
    except (OSError, RuntimeError, ValueError):
        return None
    return str(target) + ("/" if path.endswith("/") else "")


def plain(path: str) -> str | None:
    own = _own_path(path)
    return shlex.join(["rm", "-r", "--", own]) if own else None


def proposal(command: str, text: str) -> str | None:
    """Only recursive plus force, one matching operand, no shell syntax."""
    if not command.startswith("rm ") or not re.fullmatch(r"""[\w~/.'"\- ]+""", command):
        return None
    try:
        words = shlex.split(command)
    except ValueError:
        return None
    if len(words) < 3 or words[0] != "rm":
        return None
    flags = words[1:-1]
    if flags[-1] == "--":
        flags.pop()
    switches = {"--recursive": "-r", "--force": "-f", "-R": "-r"}
    options = [switches.get(word, word) for word in flags]
    if options not in (["-rf"], ["-fr"], ["-Rf"], ["-fR"], ["-r", "-f"], ["-f", "-r"]):
        return None
    # Quoted tilde is a literal on this executor. Do not reinterpret it.
    if words[-1].startswith("~") and not command.rstrip().endswith(" " + words[-1]):
        return None
    asked = requested(text)
    if not asked:
        return None
    # Compare spellings before consulting the filesystem on the model's
    # behalf. The final slash, if present, remains in the reviewed operand.
    try:
        home = str(Path.home())
    except (OSError, RuntimeError):
        return None
    given, proposed = (s.replace("~/", home + "/", 1) if s.startswith("~/") else s
                       for s in (asked, words[-1]))
    if given.removesuffix("/") != proposed.removesuffix("/"):
        return None
    return plain(words[-1])
