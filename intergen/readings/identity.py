# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the configured login shell and the process's desktop environment."""
from pathlib import Path


def read(root: str | Path = "/") -> dict:
    """Return source-labelled values; no running-program claim is inferred."""
    root = Path(root).resolve()
    readings, errors = [], []

    def data(relative):
        path = (root / relative).resolve()
        if not path.is_relative_to(root):
            raise ValueError("path is outside the supplied root")
        return path.read_bytes()

    shell_row = {"path": "etc/passwd", "uid_path": "proc/self/status",
                 "label": "Configured login shell", "status": "not present"}
    source = "proc/self/status"
    try:
        rows = [line.split()[1:] for line in data(source).decode("utf-8").splitlines()
                if line.startswith("Uid:")]
        if len(rows) != 1 or len(rows[0]) != 4 or not all(word.isdecimal() for word in rows[0]):
            raise ValueError("invalid process user identifiers")
        uid = int(rows[0][1])
        source = "etc/passwd"
        shells = set()
        for line in data(source).decode("utf-8").splitlines():
            if not line or line.startswith("#"):
                continue
            fields = line.split(":")
            if len(fields) != 7 or not fields[2].isdecimal():
                raise ValueError("invalid account record")
            if int(fields[2]) == uid and fields[6]:
                if not fields[6].startswith("/"):
                    raise ValueError("configured shell is not an absolute path")
                shells.add(fields[6])
        if len(shells) > 1:
            raise ValueError("conflicting configured shells for the effective user")
        if shells:
            shell_row.pop("status")
            shell_row["shell"] = shells.pop()
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as error:
        errors.append({"path": source, "error": str(error)})
    readings.append(shell_row)

    source = "proc/self/environ"
    desktop_row = {"path": source, "label": "Desktop session (environment)",
                   "status": "not present"}
    keys = (b"XDG_CURRENT_DESKTOP", b"XDG_SESSION_DESKTOP", b"DESKTOP_SESSION")
    try:
        selected = {}
        for entry in data(source).split(b"\0"):
            key, separator, value = entry.partition(b"=")
            if separator and key in keys:
                if key in selected:
                    raise ValueError("duplicate desktop environment key")
                selected[key] = value.decode("utf-8")
        for key in keys:
            if selected.get(key):
                desktop_row.pop("status")
                desktop_row.update(variable=key.decode("ascii"), desktop=selected[key])
                break
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as error:
        errors.append({"path": source, "error": str(error)})
    if desktop_row.get("status") == "not present":
        desktop_row["message"] = "not reported in this process's environment"
    readings.append(desktop_row)
    present = any(row.get("status") != "not present" for row in readings)
    status = "unavailable" if errors else "ok" if present else "not present"
    return {"status": status, "readings": readings, "errors": errors}
