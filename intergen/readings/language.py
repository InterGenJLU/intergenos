# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the system default or the message language inherited by this session."""

import json
from pathlib import Path
import re
import shlex


def _locale(root: Path, session: bool) -> str:
    path = root / ("proc/self/environ" if session else "etc/locale.conf")
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("language source outside root")
    values = {}
    for entry in path.read_bytes().split(b"\0" if session else b"\n"):
        key, sep, raw = entry.partition(b"=")
        if not sep or key not in (b"LANG", b"LC_MESSAGES", b"LANGUAGE", b"LC_ALL"):
            continue
        if key in values:
            raise ValueError("duplicate language setting")
        value = raw.decode("utf-8")
        if not session:
            value, = shlex.split(value, comments=True)
        values[key] = value
    code = values.get(b"LC_ALL") or values.get(b"LC_MESSAGES") or values.get(b"LANG")
    if not code:
        raise ValueError("missing language setting")
    if values.get(b"LANGUAGE") and code not in ("C", "POSIX"):
        code = values[b"LANGUAGE"].partition(":")[0]
    if not re.fullmatch(r"(?:[a-z]{2,3}(?:_[A-Z]{2})?|C|POSIX)(?:\.[a-zA-Z0-9-]+)?(?:@[a-zA-Z0-9-]+)?", code):
        raise ValueError("invalid locale")
    return code


def display(root: Path, *, session: bool) -> str | None:
    try:
        code = _locale(root, session)
    except (ValueError, OSError, RuntimeError):
        return None
    # The optional ISO names only translate the code. Never change the process locale.
    catalog = root / "usr/share/iso-codes/json/iso_639-2.json"
    language = re.split(r"[_@.]", code)[0]
    try:
        if catalog.resolve().is_relative_to(root.resolve()):
            for row in json.loads(catalog.read_text(encoding="utf-8"))["639-2"]:
                if language in (row.get("alpha_2"), row.get("alpha_3")) and row.get("name"):
                    return f"{row['name']} ({code})"
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError):
        return code
    return code
