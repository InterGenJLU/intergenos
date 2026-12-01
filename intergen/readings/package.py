# SPDX-License-Identifier: GPL-3.0-or-later
"""Read a package's recorded facts from an immutable database snapshot."""
from contextlib import closing
import os
from pathlib import Path
import re
import sqlite3
import stat
from urllib.parse import quote_from_bytes


_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,254}\Z")
_DETAILS = (
    "release", "description", "license", "tier", "install_date", "install_method",
    "payload_version", "held", "install_reason", "degraded", "reboot_required",
    "superseded_by", "superseded_at", "uncompressed_size", "compressed_size",
)


def read(root: str | Path = "/", name: str = "") -> dict:
    """Return recorded metadata; the package and payload versions stay separate.

    No journal or lock file is created. A transaction side file makes this
    immutable snapshot unavailable; concurrent database freshness is not claimed.
    """
    readings, errors = [], []

    def result(status):
        return {"status": status, "readings": readings, "errors": errors}

    if not isinstance(name, str) or not _NAME.fullmatch(name):
        errors.append({"path": "name", "error": "invalid package name"})
        return result("unavailable")
    relative = "var/lib/igos/pkm.db"
    try:
        root = Path(root).resolve()
        path = root / relative
        if not path.resolve().is_relative_to(root):
            raise ValueError("path is outside the supplied root")
        if not stat.S_ISREG(path.stat().st_mode):
            raise ValueError("package database is not a regular file")
        for suffix in ("-wal", "-journal"):
            side = Path(str(path) + suffix)
            if not side.resolve().is_relative_to(root):
                raise ValueError("path is outside the supplied root")
            try:
                side.stat()
            except FileNotFoundError:
                continue
            raise ValueError("a transaction side file prevents an immutable package snapshot")
        uri = "file:" + quote_from_bytes(os.fsencode(path)) + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute("SELECT * FROM installed WHERE name = ? LIMIT 2", (name,)).fetchall()
        if not rows:
            return result("not present")
        if len(rows) != 1:
            raise ValueError("package record is not unique")
        row = dict(rows[0])
        if not isinstance(row.get("version"), str) or not row["version"]:
            raise ValueError("package record has no version")
        facts = {"name": row["name"], "package_version": row["version"]}
        for field in _DETAILS:
            if field in row:
                if row[field] is not None and not isinstance(row[field], (str, int, float)):
                    raise ValueError("package fact has an invalid type: " + field)
                facts[field] = row[field]
        readings.append(facts)
    except FileNotFoundError:
        return result("not present")
    except (OSError, ValueError, sqlite3.Error) as error:
        errors.append({"path": relative, "error": str(error)})
        return result("unavailable")
    return result("ok")
