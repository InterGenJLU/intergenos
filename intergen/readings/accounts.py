# SPDX-License-Identifier: GPL-3.0-or-later
"""Read local account-file records without querying other name services."""
from pathlib import Path
import re


def read(root: str | Path = "/") -> dict:
    """Return local passwd records, absence or explicit source errors.

    Password and descriptive fields are not returned. Remote or synthesized
    name-service accounts are outside this file reading.
    """
    readings, errors = [], []
    relative = "etc/passwd"
    try:
        root = Path(root).resolve()
        path = root / relative
        if not path.resolve().is_relative_to(root):
            raise ValueError("path is outside the supplied root")
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return {"status": "not present", "readings": [], "errors": []}
    except (OSError, ValueError) as error:
        return {"status": "unavailable", "readings": [],
                "errors": [{"path": relative, "error": str(error)}]}

    seen = set()
    for number, line in enumerate(lines, 1):
        if not line or line.startswith("#"):
            continue
        location = relative + ":" + str(number)
        try:
            if line.startswith(("+", "-")):
                raise ValueError("external account directive is not resolved by the local file reader")
            fields = line.split(":")
            if (len(fields) != 7 or not fields[0]
                    or not re.fullmatch(r"[0-9]+", fields[2])
                    or not re.fullmatch(r"[0-9]+", fields[3])):
                raise ValueError("invalid local account row")
            row = {"path": relative, "name": fields[0], "uid": int(fields[2]),
                   "gid": int(fields[3]), "home": fields[5], "shell": fields[6]}
            readings.append(row)
            if fields[0] in seen:
                errors.append({"path": location, "error": "duplicate local account name"})
            seen.add(fields[0])
        except ValueError as error:
            errors.append({"path": location, "error": str(error)})
    status = "unavailable" if errors else "ok" if readings else "not present"
    return {"status": status, "readings": readings, "errors": errors}


def _lines(root: Path, name: str) -> list[str]:
    path = (root / "etc" / name).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("path is outside the supplied root")
    return path.read_text(encoding="utf-8").splitlines()


def local_users(root: Path, *, excluding: int | None) -> list[str]:
    """Use the local range for ordinary accounts instead of guessing a cutoff."""
    limits = {}
    for line in _lines(root, "login.defs"):
        parts = line.partition("#")[0].split()
        if parts and parts[0] in ("UID_MIN", "UID_MAX"):
            key, value = parts
            if not value.isdecimal() or key in limits:
                raise ValueError("invalid account range")
            limits[key] = int(value)
    low, high = limits.get("UID_MIN"), limits.get("UID_MAX")
    if low is None or high is None or not 0 < low <= high:
        raise ValueError("missing account range")
    result = read(root)
    if result["status"] != "ok":
        raise ValueError("unreadable accounts")
    return [row["name"] for row in result["readings"]
            if low <= row["uid"] <= high and row["uid"] != excluding]


def local_groups(root: Path, uid: int) -> list[str]:
    """Read the primary group from passwd and additional memberships from group."""
    result = read(root)
    if result["status"] != "ok":
        raise ValueError("unreadable accounts")
    user, = (row for row in result["readings"] if row["uid"] == uid)
    primary, others, seen = [], [], set()
    for line in _lines(root, "group"):
        if not line or line.startswith("#"):
            continue
        name, _, gid, members = line.split(":")
        if (not name or name.startswith(("+", "-")) or name in seen
                or not re.fullmatch(r"[0-9]+", gid)):
            raise ValueError("invalid group record")
        seen.add(name)
        if int(gid) == user["gid"]:
            primary.append(name)
        elif user["name"] in members.split(","):
            others.append(name)
    if len(primary) != 1:
        raise ValueError("ambiguous primary group")
    return primary + others
