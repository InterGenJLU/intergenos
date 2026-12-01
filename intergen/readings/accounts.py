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
