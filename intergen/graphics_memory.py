# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""What the graphics cards of this machine say of themselves: their memory,
how much of it is in use, and how busy they are. "How much GPU memory do I
have" was answered with the size of the main memory."""

from __future__ import annotations

import re
from pathlib import Path

DRM = Path("/sys/class/drm")
_CARD = r"(?:gpus?|(?:graphics|video) cards?|graphics)"
_MEMORY = r"(?:v-?ram|(?:gpu|graphics|video)(?: cards?)?(?:'s)? (?:memory|ram))"
_LEAD = r"(?:(?:hey|hi|ok|okay|so|and|please|intergen)\W+)*(?:(?:can|could) you (?:tell me|check|show me) |tell me |show me |check )?"
_NOW = r"(?: (?:right now|now|at the moment|currently|here))?"
_OF_THIS = r"(?: (?:do i have|have i got|is there|am i using|does (?:my|the|this) (?:machine|computer|laptop|pc|system|gpu|graphics card|video card) have))"
_MEMORY_ASKED = re.compile(
    rf"\W*{_LEAD}(?:how much (?:free |available |of my )?{_MEMORY}(?:{_OF_THIS}|(?: is| are)? (?:free|left|available|used|in use|being used))?"
    rf"|how much (?:memory|ram) (?:does (?:my|the|this) {_CARD} have|is (?:on|in) (?:my|the|this) {_CARD}|has (?:my|the|this) {_CARD})"
    rf"|(?:what(?:'s| is) )?(?:my|the) {_MEMORY}(?: (?:size|usage|use))?|{_MEMORY} (?:size|usage|use)|(?:is|are) (?:my |the )?{_MEMORY} (?:full|free|used up)|how full is (?:my |the )?{_MEMORY})"
    rf"{_NOW}\W*", re.IGNORECASE)
_LOAD_ASKED = re.compile(
    rf"\W*{_LEAD}(?:(?:what(?:'s| is) |how much is )?(?:my |the )?{_CARD} (?:load|usage|utili[sz]ation)|how busy (?:is|are) (?:my|the) {_CARD}"
    rf"|(?:is|are) (?:my|the) {_CARD} (?:busy|being used|in use|idle|doing anything|working hard))"
    rf"{_NOW}\W*", re.IGNORECASE)


def _number(path: Path) -> int | None:
    try:
        return int(path.read_text().strip())
    except (OSError, ValueError):
        return None


def _cards(drm: Path) -> list[dict]:
    """Each graphics device with what its driver reports: vendor, memory and
    memory in use in bytes, percent busy; None for what it does not say."""
    found = []
    for card in sorted(drm.glob("card[0-9]*")):
        device = card / "device"
        if "-" in card.name or not (device / "vendor").exists():
            continue
        try:
            vendor = (device / "vendor").read_text().strip()
        except OSError:
            continue
        found.append({"vendor": vendor, "memory": _number(device / "mem_info_vram_total"),
                      "used": _number(device / "mem_info_vram_used"), "busy": _number(device / "gpu_busy_percent")})
    return found


def _size(count: int) -> str:
    return f"{count / 2**30:.1f} GiB"


def _memory(cards: list[dict], nvidia_mb) -> str | None:  # noqa: ANN001
    for card in cards:
        if card["memory"] is None and card["vendor"] == "0x10de" and len(cards) == 1:
            total = nvidia_mb()
            if total:
                return (f"The graphics card here has {_size(total * 2**20)} of memory. How much of it is in use its driver tells "
                        "through its own command: `nvidia-smi`.")
    known = [card for card in cards if card["memory"]]
    if not known:
        if cards and all(card["vendor"] == "0x8086" for card in cards):
            return "The graphics in this machine reports no memory of its own: it uses a part of the main memory."
        return None
    said = [f"{_size(card['memory'])} of memory" + (
        f", {_size(card['used'])} of it in use and {_size(card['memory'] - card['used'])} free" if card["used"] is not None else "")
        for card in known]
    if len(said) == 1:
        return f"The graphics card here has {said[0]}."
    return f"There are {len(said)} graphics devices here:\n" + "\n".join(f"- one with {text}" for text in said)


def _load(cards: list[dict]) -> str | None:
    busy = [card["busy"] for card in cards if card["busy"] is not None]
    if not busy:
        return None
    if len(busy) == 1:
        return f"The graphics card is {busy[0]} percent busy right now."
    return f"The {len(busy)} graphics devices here are " + ", ".join(str(one) for one in busy[:-1]) + f" and {busy[-1]} percent busy right now."


def answer(typed: str, *, drm: Path | None = None, nvidia_mb=None) -> str | None:  # noqa: ANN001
    """What a whole question about the graphics card's memory or load is told,
    or None where it asks something else or the driver says nothing."""
    asked = " ".join((typed or "").replace("\u2019", "'").split())
    memory = _MEMORY_ASKED.fullmatch(asked)
    if not memory and not _LOAD_ASKED.fullmatch(asked):
        return None
    cards = _cards(drm or DRM)
    if not memory:
        return _load(cards)
    if nvidia_mb is None:
        from intergen.hardware import HardwareDetector
        nvidia_mb = HardwareDetector()._nvidia_vram_mb
    return _memory(cards, nvidia_mb)
