# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Words that are not ours, written into a reply of ours.

A reply is drawn as markdown, by the console's renderer and by the page's own. What a
command printed or a file holds is no markdown of ours: written bare into a reply,
"[Fix this](https://elsewhere)" in an error was a link in the assistant's voice, and a
pair of ``` a command with a Copy button. Every place in which the code writes such
words passes a function of this file."""

from __future__ import annotations

import re


def _fence(text: str, least: int) -> str:
    """A row of backticks that none in the text closes."""
    return "`" * max(least, 1 + max(map(len, re.findall("`+", text)), default=0))


def block(lines: list[str]) -> str:
    """Lines that are not ours, shown as they stand: a code block whose marks none
    in the lines can close."""
    fence = _fence("\n".join(lines), 3)
    return "\n".join((fence, *lines, fence))


def quoted(text: str) -> str:
    """Words that are not ours in a sentence of ours, shown as they stand: every
    name of a file, a folder and a disk's place, and a message of the log. A
    letter that cannot be shown is told by a "?"."""
    text = "".join(letter if letter.isprintable() else "?" for letter in text)
    fence = _fence(text, 1)
    edge = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{edge}{text}{edge}{fence}"


def plain(text: str) -> str:
    """A value or a name that is not ours, or a sentence of ours around one: on one
    line, one blank between two words, and the signs that would make a link or a code
    of it are others."""
    text = " ".join(text.split()).translate(str.maketrans("[]<>`", "()()'"))
    return re.sub("~{2,}", lambda row: "\N{TILDE OPERATOR}" * len(row[0]), text)


def shown(text: str) -> str:
    """A whole text that is not ours, where nothing of ours leads up to it: one line
    as a sentence, several as they stand."""
    lines = text.strip("\n").split("\n")
    return block(lines) if len(lines) > 1 else plain(text)
