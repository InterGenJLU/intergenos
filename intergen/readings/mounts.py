# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the mounted filesystems in a process's mount table without probing targets."""
import os
from pathlib import Path
import re


def _unescape(value):
    def replace(match):
        token = match[0][1:]
        if len(token) != 3 or any(byte not in b"01234567" for byte in token):
            raise ValueError("unrecognized mount-table escape")
        number = int(token, 8)
        if number > 255:
            raise ValueError("mount-table escape is not a byte")
        return bytes((number,))

    return os.fsdecode(re.sub(rb"\\(?:[0-7]{3}|.|$)", replace, os.fsencode(value)))

def read(root: str | Path = "/") -> dict:
    """Return source-labelled table records, named absence or explicit failures."""
    root = Path(root).resolve()
    source = "proc/self/mounts"
    readings, errors = [], []
    try:
        path = (root / source).resolve()
        if not path.is_relative_to(root):
            raise ValueError("path is outside the supplied root")
        data = os.fsdecode(path.read_bytes())
    except FileNotFoundError:
        data = ""
    except (OSError, ValueError) as error:
        return {"status": "unavailable", "readings": [],
                "errors": [{"path": source, "error": str(error)}]}
    for number, line in enumerate(data.split("\n"), 1):
        if not line:
            continue
        try:
            fields = line.split(" ")
            if len(fields) != 6 or not all(fields):
                raise ValueError("expected six mount-table fields")
            device, target, filesystem = map(_unescape, fields[:3])
            if not target.startswith("/") or not all(field.isdecimal() for field in fields[4:]):
                raise ValueError("invalid mount target or numeric field")
            options = [_unescape(option) for option in fields[3].split(",")]
            if ("ro" in options) == ("rw" in options) or not all(options):
                raise ValueError("missing or conflicting mount access mode")
            readings.append({"path": source, "label": "Mounted filesystem visible to this process",
                             "device": device, "mount_point": target,
                             "filesystem": filesystem, "options": options,
                             "read_only": "ro" in options})
        except ValueError as error:
            errors.append({"path": source, "line": number, "error": str(error)})
    present = bool(readings)
    if not present and not errors:
        readings.append({"path": source, "label": "Mounts visible to this process", "status": "not present"})
    status = "unavailable" if errors else "ok" if present else "not present"
    return {"status": status, "readings": readings, "errors": errors}
