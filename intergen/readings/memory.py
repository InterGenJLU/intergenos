# SPDX-License-Identifier: GPL-3.0-or-later
"""Read this machine's memory, its swap and what each running program holds,
from the kernel's own files under /proc."""

import os
from pathlib import Path
import re

_PAGE = os.sysconf("SC_PAGE_SIZE")
# A program run by one of these is named by its own process name, which is the
# script's: the first word of its command line is the interpreter.
_INTERPRETER = re.compile(r"(?:python|perl|ruby|node|bash|dash|zsh|sh)[0-9.]*")


def _name(process: Path) -> str:
    """What a person calls a process: the file it was started by, or its own
    name where that says more (a script's) or its command line is a title."""
    own = (process / "comm").read_text(encoding="utf-8", errors="replace").strip()
    line = (process / "cmdline").read_bytes().split(b"\0", 1)[0].decode("utf-8", "replace")
    started = line.split(" ", 1)[0].rsplit("/", 1)[-1].lstrip("-")
    if not started or started.endswith(":") or _INTERPRETER.fullmatch(started):
        return own
    return started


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
                held = programs.setdefault(_name(process), [0, 0])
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
