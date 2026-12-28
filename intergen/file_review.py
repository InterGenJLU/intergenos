# SPDX-License-Identifier: GPL-3.0-or-later
"""The files seen at review, kept apart from a tool's arguments."""

import os
from pathlib import Path
import stat


# All members stay immutable as the offer passes through the conversation.
Version = tuple[int, int, int, int]
FileReview = tuple[tuple[str, str, Version | None], ...]


def version(path: Path, *, owned: bool = False) -> Version | None:
    """None means an absent file. Other failures must stop the request."""
    if path.resolve() != path:
        raise ValueError("the file path has changed")
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if owned and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid()):
        raise ValueError("not a single regular file of yours")
    return info.st_dev, info.st_ino, info.st_size, info.st_ctime_ns


def changed_file(review: FileReview) -> str:
    """Check just before dispatch. A program still opens its operand by name."""
    for name, verb, expected in review:
        path = Path(name)
        try:
            if version(path) == expected:
                continue
        except (OSError, RuntimeError, ValueError):
            return (f"I couldn't verify {path.name}. Nothing was {verb}. "
                    "Ask me again if you still want it.")
        return (f"{path.name} has changed since I asked you. Nothing was {verb}. "
                "Ask me again if you still want it.")
    return ""
