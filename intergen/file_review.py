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


def write_review(name: str) -> FileReview:
    """Keep the same resolved target the write card describes, including absence."""
    from intergen import dispatch_token
    target = dispatch_token.resolved_for_a_write(dispatch_token.expanduser_for_install_owner(name))
    return ((str(target), "written", version(target)),)


def changed_file(review: FileReview, *, write_path: str | None = None) -> str:
    """Check just before dispatch. A program still opens its operand by name."""
    for name, verb, expected in review:
        path = Path(name)
        try:
            # A link in the requested path can now resolve to another file
            # while the original target still has exactly the same version.
            if write_path is not None:
                if write_review(write_path) == review:
                    continue
            elif version(path) == expected:
                continue
        except (OSError, RuntimeError, ValueError):
            return (f"I couldn't verify {path.name}. Nothing was {verb}. "
                    "Ask me again if you still want it.")
        return (f"{path.name} has changed since I asked you. Nothing was {verb}. "
                "Ask me again if you still want it.")
    return ""
