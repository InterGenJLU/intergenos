"""The route of the memory: how much there is and how much is free, the swap,
and which programs hold the most (intergen.readings.memory)."""

from __future__ import annotations

from intergen.class_routes import asked
from intergen.readings import memory

_OTHER = ("your memory", "memory card", "memory stick", "vram", "gpu", "graphics", "video memory", "remember",
          "enough", "slot", "ddr", "ddr3", "ddr4", "ddr5", "type", "kind", "add", "upgrade", "expand", "install",
          "faulty", "bad", "test", "memtest", "leak")
_SUBJECTS = (("swap", ("swap", "swap space", "swap file"), _OTHER + ("swap out", "keys")),
             ("memory", ("memory", "ram"), _OTHER))
_BY_PROGRAM = ("using", "uses", "eating", "eats", "hogging", "hogs", "hog", "taking", "takes", "consuming",
               "consumes", "holding", "process", "processes", "program", "app", "application")
_IS_IT_SHORT = ("maxed out", "maxed", "full", "low", "out of", "short", "used up", "running out", "eating all",
                "using all", "taking all", "all my")
_USED = ("used", "in use", "usage", "am i using", "do i use")


def _pair(row: dict) -> str:
    return f"{asked.gib(row['free_bytes'])} of {asked.gib(row['total_bytes'])}"


def _swap(words: str, row: dict, whole: dict) -> str:
    """The swap, and where it is asked whether it is full, that first."""
    if not row["total_bytes"]:
        return "This machine has no swap space: nothing is moved out of its memory to a disk."
    used = row["total_bytes"] - row["free_bytes"]
    share = round(100 * used / row["total_bytes"])
    told = (f"This machine has {asked.gib(row['total_bytes'])} of swap; {asked.gib(used)} of it is in use "
            f"({share} percent).")
    if not asked.holds(words, _IS_IT_SHORT):
        return told
    opening = "Yes. " if share >= 98 else "Nearly. " if share >= 80 else "No. "
    return opening + told + (f" That is no shortage by itself: {_pair(whole)} of memory is available."
                             if share >= 80 and whole["free_bytes"] * 10 >= whole["total_bytes"] else "")


def _whole(words: str, row: dict) -> str:
    """The memory as a whole, and where it is asked whether it is short, that first."""
    share = row["free_bytes"] / row["total_bytes"]
    if asked.holds(words, _IS_IT_SHORT) and asked.yes_or_no(words):
        opening = "Yes. Only " if share < 0.05 else "Nearly. Only " if share < 0.15 else "No. "
        return f"{opening}{_pair(row)} of memory is available for programs."
    if asked.holds(words, _USED):
        return (f"{asked.gib(row['total_bytes'] - row['free_bytes'])} of {asked.gib(row['total_bytes'])} of memory "
                f"is in use; {asked.gib(row['free_bytes'])} is available for programs.")
    return (f"This machine has {asked.gib(row['total_bytes'])} of memory; {asked.gib(row['free_bytes'])} of it is "
            "available for programs.")


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    about = asked.subject(typed, _SUBJECTS)
    if about is None:
        return None
    words = asked.said(typed)
    result = memory.read("/")
    whole, swap = ([row for row in result["readings"] if row["kind"] == kind][:1] for kind in ("memory", "swap"))
    if not whole or not swap or not whole[0]["total_bytes"]:
        return None
    if about == "swap":
        return asked.answered(router, turn, _swap(words, swap[0], whole[0]), "memory_use")
    told = _whole(words, whole[0])
    programs = [row for row in result["readings"] if row["kind"] == "program"]
    named = next((row for row in programs if any(
        f" {word}{asked.said(row['name'])}" in words for word in ("is", "does", "by"))), None)
    if named:
        told = f"{named['name']} holds {asked.gib(named['memory_bytes'])} of memory. {told}"
    elif asked.holds(words, _BY_PROGRAM) and not asked.holds(words, _USED):
        if not programs:
            return None
        most = [f"{row['name']} ({asked.gib(row['memory_bytes'])})" for row in programs[:5]]
        most = f"The programs that hold the most memory: {asked.listed(most)}."
        told = f"{told} {most}" if asked.yes_or_no(words) else f"{most} {told}"
    return asked.answered(router, turn, told, "memory_use")
