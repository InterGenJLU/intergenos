# SPDX-License-Identifier: GPL-3.0-or-later
"""Read how busy this machine's processor is and which programs use it, from
the kernel's own counters under /proc, read twice, and for what of it the
programs had to wait in the last minute (the kernel's pressure figures)."""

from pathlib import Path
import re
import time

from intergen.readings import memory

KERNEL = "the kernel itself"
_KERNEL_THREAD = 0x00200000  # PF_KTHREAD of the kernel's sched.h
_WAITED_FOR = (("processor", "cpu"), ("memory", "memory"), ("disk", "io"))


def _spent(proc: Path) -> tuple[int, int, int]:
    """The time all processors had, what of it they were busy, and how many
    processors there are."""
    first, *others = (proc / "stat").read_text(encoding="utf-8").splitlines()
    kinds = [int(word) for word in first.split()[1:9]]
    if len(kinds) < 8:
        raise ValueError("the processors' times are not all there")
    return sum(kinds), sum(kinds) - kinds[3] - kinds[4], sum(bool(re.match(r"cpu\d", line)) for line in others)


def _used(proc: Path) -> dict[tuple[str, str], tuple[int, bool]]:
    """The time each process has used and whether it is a thread of the
    kernel, by its number and its start, since a number is given anew."""
    used = {}
    for process in proc.iterdir():
        if process.name.isdecimal():
            try:
                said = (process / "stat").read_text(encoding="utf-8", errors="replace").rpartition(")")[2].split()
            except (FileNotFoundError, ProcessLookupError):
                continue
            used[process.name, said[19]] = int(said[11]) + int(said[12]), bool(int(said[6]) & _KERNEL_THREAD)
    return used


def _waits(proc: Path) -> list[dict]:
    """The share of the last minute in which some program waited for each
    thing; nothing where this kernel does not count it."""
    waits = []
    for name, file in _WAITED_FOR:
        try:
            said = (proc / "pressure" / file).read_text(encoding="utf-8")
        except OSError:
            continue
        share = re.search(r"^some .*\bavg60=([\d.]+)", said, re.MULTILINE)
        if share:
            waits.append({"kind": "wait", "name": name, "share": float(share[1]) / 100})
    return waits


def read(root: str | Path = "/", seconds: float = 1.0) -> dict:
    """Report how much of the processor was in use over ``seconds``, each
    running program with its share of the whole processor, the largest first,
    and the waits of the last minute.

    A program is its processes together, by the name intergen.readings.memory
    gives it, and the kernel's own threads are one. A process that ended while
    it was read is left out.
    """
    root = Path(root).resolve()
    proc = root / "proc"
    try:
        if not proc.resolve().is_relative_to(root):
            raise ValueError("path is outside the supplied root")
        had, was_busy, _ = _spent(proc)
        before = _used(proc)
        time.sleep(seconds)
        has, is_busy, count = _spent(proc)
        after = _used(proc)
        if has <= had:
            raise ValueError("the processors' times did not go on")
    except FileNotFoundError:
        return {"status": "not present", "readings": [], "errors": []}
    except (OSError, ValueError, IndexError) as error:
        return {"status": "unavailable", "readings": [],
                "errors": [{"path": "proc/stat", "error": f"{type(error).__name__}: {error}"}]}
    programs: dict[str, int] = {}
    for (number, start), (used, of_the_kernel) in after.items():
        try:
            name = KERNEL if of_the_kernel else memory.program_name(proc / number)
        except (FileNotFoundError, ProcessLookupError):
            continue
        programs[name] = programs.get(name, 0) + used - before.get((number, start), (0, False))[0]
    return {"status": "ok", "errors": [], "readings": [
        {"kind": "processor", "name": "processor", "count": count, "share": (is_busy - was_busy) / (has - had)},
        *({"kind": "program", "name": name, "share": used / (has - had)}
          for name, used in sorted(programs.items(), key=lambda row: (-row[1], row[0]))), *_waits(proc)]}
