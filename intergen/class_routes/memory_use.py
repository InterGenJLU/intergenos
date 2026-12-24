"""The route of the memory: how much there is and how much is free, the swap,
and which programs hold the most (intergen.readings.memory)."""

from __future__ import annotations

from intergen.class_routes import asked
from intergen.readings import memory

BY_PROGRAM = ("using", "uses", "eating", "eats", "hogging", "hogs", "hog", "taking", "takes", "consuming",
               "consumes", "holding", "process", "processes", "program", "app", "application")
_IS_IT_SHORT = ("maxed out", "maxed", "full", "low", "low on", "out of", "short", "short on", "used up", "running out",
                "eating all", "using all", "taking all", "all my")
_USED = ("used", "in use", "usage", "am i using", "do i use")
_BESIDE = " ".join((*BY_PROGRAM, *_IS_IT_SHORT, *_USED, "much free available left total size what which what's "
                    "something anything most top biggest largest more than being"))
_SUBJECTS = (("swap", ("swap", "swap space", "swap file"), _BESIDE + " on enabled"),
             ("memory", ("memory", "ram"), _BESIDE))


def pair(row: dict) -> str:
    """What is free of the memory or the swap, and how much there is."""
    return f"{asked.gib(row['free_bytes'])} of {asked.gib(row['total_bytes'])}"


def most(held: list[dict]) -> str:
    """The three programs that hold the most memory, each with its share."""
    whole = next(row["total_bytes"] for row in held if row["kind"] == "memory")
    told = [f"{row['name']} ({asked.gib(row['memory_bytes'])}, {asked.share(row['memory_bytes'] / whole)})"
            for row in held if row["kind"] == "program"][:3]
    return f"The programs that hold the most memory: {asked.listed(told)}."


def _swap(words: str, row: dict, whole: dict) -> str:
    """The swap, and where it is asked whether it is full, what that means."""
    if not row["total_bytes"]:
        return "This machine has no swap space: nothing is moved out of its memory to a disk."
    used = row["total_bytes"] - row["free_bytes"]
    share = round(100 * used / row["total_bytes"])
    told = (f"This machine has {asked.gib(row['total_bytes'])} of swap; {asked.gib(used)} of it is in use "
            f"({share} percent).")
    if not asked.holds(words, _IS_IT_SHORT):
        return told
    return told + (f" That is no shortage by itself: {pair(whole)} of memory is available."
                   if share >= 80 and whole["free_bytes"] * 10 >= whole["total_bytes"] else "")


def _whole(words: str, row: dict) -> str:
    """The memory as a whole, and where it is asked whether it is short, what is
    left of it alone."""
    if asked.holds(words, _IS_IT_SHORT) and asked.yes_or_no(words):
        only = "Only " if row["free_bytes"] < 0.15 * row["total_bytes"] else ""
        return f"{only}{pair(row)} of memory is available for programs."
    if asked.holds(words, _USED):
        return (f"{asked.gib(row['total_bytes'] - row['free_bytes'])} of {asked.gib(row['total_bytes'])} of memory "
                f"is in use; {asked.gib(row['free_bytes'])} is available for programs.")
    return (f"This machine has {asked.gib(row['total_bytes'])} of memory; {asked.gib(row['free_bytes'])} of it is "
            "available for programs.")


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    words = asked.said(typed)
    if not asked.holds(words, ("memory", "ram", "swap")) or asked.holds(words, ("free up",)):
        return None  # "free up some memory" asks for a deed, not for the reading
    result = memory.read("/")
    whole, swap = ([row for row in result["readings"] if row["kind"] == kind][:1] for kind in ("memory", "swap"))
    if not whole or not swap or not whole[0]["total_bytes"]:
        return None
    programs = [row for row in result["readings"] if row["kind"] == "program"]
    named = next((row for row in programs if any(
        f" {word}{asked.said(row['name'])}" in words for word in ("is", "does", "by"))), None)
    about = asked.subject(typed, _SUBJECTS, (asked.said(named["name"]),) if named else ())
    if about is None:
        return None
    if about == "swap":
        return asked.answered(router, turn, _swap(words, swap[0], whole[0]), "memory_use")
    told = _whole(words, whole[0])
    if named:
        told = f"{named['name']} holds {asked.gib(named['memory_bytes'])} of memory. {told}"
    elif asked.holds(words, BY_PROGRAM) and not asked.holds(words, _USED):
        if not programs:
            return None
        largest = most(result["readings"])
        told = f"{told} {largest}" if asked.yes_or_no(words) else f"{largest} {told}"
    return asked.answered(router, turn, told, "memory_use")
