# SPDX-License-Identifier: GPL-3.0-or-later
"""Read this machine's memory, its swap and what each running program holds,
from the kernel's own files under /proc."""

import os
from pathlib import Path
import re

_PAGE = os.sysconf("SC_PAGE_SIZE")
# What one of these runs is named by the script, not by the interpreter.
_INTERPRETER = re.compile(r"(?:python|perl|ruby|node|bash|dash|zsh|sh)[0-9.]*")


def _script(words: list[str]) -> str:
    """The script or the module on an interpreter's command line, or "" where
    it runs a text of the line itself, or nothing that the line names."""
    words = iter(words)
    for word in words:
        if re.fullmatch(r"-[A-Za-z]*[ce]", word):
            return ""
        if word == "-m":
            return next(words, "")
        if word in ("-W", "-X"):
            next(words, "")
        elif word and not word.startswith("-"):
            return word.rsplit("/", 1)[-1]
    return ""


def program_name(process: Path) -> str:
    """What a person calls a process: the file it was started by, the script
    where that file is an interpreter, or its own name where neither says."""
    own = (process / "comm").read_text(encoding="utf-8", errors="replace").strip()
    words = (process / "cmdline").read_bytes().decode("utf-8", "replace").split("\0")
    started = words[0].split(" ", 1)[0].rsplit("/", 1)[-1].lstrip("-")
    if _INTERPRETER.fullmatch(started):
        return _script(words[1:]) or own
    return own if not started or started.endswith(":") else started


def read(root: str | Path = "/") -> dict:
    """Report the memory and the swap, each with its size and what is free of
    it, and each running program with the memory it holds for itself.

    A program is its processes together. What it holds for itself is what no
    other program shares, as the desktop's own system monitor counts it. The
    kernel's own threads are no program. A process that ended while it was
    read is left out.
    """
    root = Path(root).resolve()
    readings, errors = [], []
    proc = root / "proc"
    try:
        if not proc.resolve().is_relative_to(root):
            raise ValueError("path is outside the supplied root")
        lines = (proc / "meminfo").read_text(encoding="utf-8").splitlines()
        sizes = {key: int(value.split()[0]) * 1024
                 for key, _, value in (line.partition(":") for line in lines) if value.split()}
        for kind, total, free in (("memory", "MemTotal", "MemAvailable"),
                                  ("swap", "SwapTotal", "SwapFree")):
            readings.append({"kind": kind, "name": kind, "total_bytes": sizes[total],
                             "free_bytes": sizes[free]})
        processes = [entry for entry in proc.iterdir() if entry.name.isdecimal()]
    except FileNotFoundError:
        return {"status": "not present", "readings": [], "errors": []}
    except (OSError, ValueError, KeyError) as error:
        return {"status": "unavailable", "readings": [],
                "errors": [{"path": "proc/meminfo", "error": f"{type(error).__name__}: {error}"}]}
    programs: dict[str, list[int]] = {}
    for process in processes:
        try:
            size, resident, shared = map(int, (process / "statm").read_text().split()[:3])
            if size:
                held = programs.setdefault(program_name(process), [0, 0])
                held[0] += 1
                held[1] += max(resident - shared, 0) * _PAGE
        except (FileNotFoundError, ProcessLookupError):
            continue
        except (OSError, ValueError) as error:
            errors.append({"path": f"proc/{process.name}", "error": str(error)})
    readings += [{"kind": "program", "name": name, "processes": count, "memory_bytes": held}
                 for name, (count, held) in sorted(programs.items(),
                                                   key=lambda row: (-row[1][1], row[0]))]
    return {"status": "unavailable" if errors else "ok", "readings": readings, "errors": errors}
