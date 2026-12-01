# SPDX-License-Identifier: GPL-3.0-or-later
"""Read whether a program name occurs in the supplied process filesystem."""
from pathlib import Path
import re


_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,254}\Z")


def read(root: str | Path = "/", name: str = "") -> dict:
    """Match a process name or argv[0] basename, never later arguments.

    This is an observation of process names, not executable authentication.
    Processes may exit during the scan; denied reads remain explicit errors.
    """
    readings, errors = [], []

    def result(status):
        return {"status": status, "readings": readings, "errors": errors}

    if not isinstance(name, str) or not _NAME.fullmatch(name):
        errors.append({"path": "name", "error": "invalid program name"})
        return result("unavailable")
    try:
        root = Path(root).resolve()
        proc = root / "proc"
        if not proc.resolve().is_relative_to(root):
            raise ValueError("path is outside the supplied root")
        processes = sorted(proc.iterdir(), key=lambda path: path.name)
    except FileNotFoundError:
        return result("not present")
    except (OSError, ValueError) as error:
        errors.append({"path": "proc", "error": str(error)})
        return result("unavailable")

    matches = []
    for process in processes:
        if not re.fullmatch(r"[1-9][0-9]*", process.name):
            continue
        path = process / "comm"
        try:
            if not path.resolve().is_relative_to(root):
                raise ValueError("path is outside the supplied root")
            command = path.read_text(encoding="utf-8").rstrip("\n")
            if command == name:
                matches.append(int(process.name))
                continue
            path = process / "cmdline"
            if not path.resolve().is_relative_to(root):
                raise ValueError("path is outside the supplied root")
            first = bytearray()
            with path.open("rb", buffering=0) as stream:
                for _ in range(4096):
                    byte = stream.read(1)
                    if byte in (b"", b"\0"):
                        break
                    first.extend(byte)
                else:
                    raise ValueError("first process argument exceeds the reading limit")
            if first.decode("utf-8").rsplit("/", 1)[-1] == name:
                matches.append(int(process.name))
        except (FileNotFoundError, ProcessLookupError):
            continue
        except (OSError, ValueError) as error:
            errors.append({"path": path.relative_to(root).as_posix(), "error": str(error)})
    if matches or not errors:
        readings.append({"name": name, "running": bool(matches), "pids": sorted(matches)})
    return result("unavailable" if errors else "ok")
