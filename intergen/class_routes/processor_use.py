"""The route of the processor: how busy it is and which programs use it, which
programs use the most of this machine at all, and what makes it slow, by what
its programs had to wait for (intergen.readings.processor and memory)."""

from __future__ import annotations

from intergen.class_routes import asked, memory_use
from intergen.readings import memory, processor

_PROCESSOR = ("cpu", "processor")
_BUSY = ("busy", "usage", "load", "in use", "used", "utilization", "utilisation", "maxed out", "maxed", "overloaded", "pegged",
         "high", "use", "under load", "working hard", "at 100", "spiking")
_SLOW = ("slow", "slowly", "slower", "slowing", "slowed", "sluggish", "laggy", "lagging", "lags", "crawling")
_BESIDE = " ".join((*memory_use.BY_PROGRAM, *_BUSY, "what which what's why how so much most top something anything being right "
                    "percent time all than other running up down making makes"))
_SUBJECTS = (
    ("slow", _SLOW, _BESIDE + " everything run very really suddenly getting feel feels been lately today"),
    ("most", (*(f"{most} {what}" for most in ("top", "busiest", "heaviest", "biggest", "largest", "hungriest") for what in (
        "process", "processes", "program", "app", "application")), "resource"), _BESIDE + " by heaviest biggest"),
    ("processor", _PROCESSOR, _BESIDE + " by"),
)
_CALLED = {"processor": "the processor", "memory": "memory", "disk": "a disk"}
_TOO_MUCH = {"processor": "programs want more of it than there is", "memory": "too little of it is free",
             "disk": "programs read and write more than it can keep up with"}
_THE_WHOLE = tuple(f"{whose} {what}" for whose in ("my", "this", "the", "our") for what in (
    "system", "machine", "computer", "laptop", "pc", "desktop", "box")) + ("everything",)


def _most(programs: list[dict], count: int, busy: float) -> str:
    """The programs that use the processor most, three at the most; one that
    keeps whole processors busy, whose share of all looks small; and what of
    ``busy`` no program that was seen accounts for."""
    most = [row for row in programs if row["share"] >= 0.005][:3]
    told = "No program that I can see uses as much as 1 percent of the processor."
    if most:
        names = asked.listed([f"{row['name']} ({asked.share(row['share'])})" for row in most])
        told = f"The programs that use the processor most: {names}."
        whole = round(most[0]["share"] * count)
        if 0.9 <= most[0]["share"] * count and whole < count:
            told += f" {most[0]['name']} alone keeps {whole} of its {count} threads busy."
    rest = busy - sum(row["share"] for row in programs)
    if rest >= max(0.01, busy / 4):
        told += (f" What used {asked.share(rest)} of it cannot be seen from here: programs of another account or of the system, ones that "
                 "ended while I looked, or work for the machine's devices.")
    return told


def _waited(waits: list[dict], busy: float, free: str) -> str:
    """What the programs had to wait for in the last minute, and what is short:
    what they wait for longest, or a processor that has no time left."""
    if not waits:
        return free
    shares = [f"for {_CALLED[row['name']]} {asked.share(row['share'])}{'' if number else ' of the time'}"
              for number, row in enumerate(waits)]
    longest = max(waits, key=lambda row: row["share"])
    short = longest["name"] if longest["share"] >= 0.1 else "processor" if busy >= 0.9 else None
    said = f"In the last minute, programs had to wait {asked.listed(shares)}. "
    if short is None:
        return said + f"None of these is short now. If it is slow only at times, ask me again while it is slow. {free}"
    return f"{said}What slows it down most is {_CALLED[short]}: {_TOO_MUCH[short]}. {free}"


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    words = asked.said(typed)
    if not asked.holds(words, (*_PROCESSOR, *_SLOW, "resource", "process", "processes", "program", "app", "application")):
        return None
    held = memory.read("/")["readings"]
    named = next((row["name"] for row in held if row["kind"] == "program" and any(
        f" {word}{asked.said(row['name'])}" in words for word in ("is", "does", "by"))), None)
    about = asked.subject(typed, _SUBJECTS, (asked.said(named),) if named else ())
    if (about is None or (about == "slow" and not asked.holds(words, _THE_WHOLE))
            or (about == "processor" and not asked.holds(words, (*memory_use.BY_PROGRAM, *_BUSY)))):
        return None
    read = processor.read("/")["readings"]
    whole = next((row for row in read if row["kind"] == "processor"), None)
    of_memory = next((row for row in held if row["kind"] == "memory"), None)
    if whole is None or of_memory is None:
        return None
    programs = [row for row in read if row["kind"] == "program"]
    busy, most = f"{asked.share(whole['share'])} busy, measured over one second", _most(programs, whole["count"], whole["share"])
    free = f"{memory_use.pair(of_memory)} of memory is available."
    if about == "processor" and named:
        its = next((row["share"] for row in programs if row["name"] == named), 0.0)
        told = f"{named} uses {asked.share(its)} of the processor, which is {busy}."
    elif about == "processor" and asked.holds(words, (*memory_use.BY_PROGRAM, "why")) and not asked.yes_or_no(words):
        told = f"{most} The processor as a whole is {busy}."
    else:
        told = f"The processor is {busy}. {most}"
        if about != "processor":
            told = f"{told} {memory_use.most(held)}"
            told = f"{_waited([row for row in read if row['kind'] == 'wait'], whole['share'], free)} {told}" if about == "slow" else f"{told} {free}"
    return asked.answered(router, turn, told, "processor_use")
