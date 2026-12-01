# SPDX-License-Identifier: GPL-3.0-or-later
"""Count the home trash without reading contents or following entry links."""
import os
from pathlib import Path
import stat
import time

# Match the existing disk-usage reader's traversal bounds.
_BUDGET_SECONDS = 4.0
_MAX_DEPTH = 12
_DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
_COVERAGE = "Other volumes are not inspected."


def _open_directory(root, relative):
    """Open each directory relative to its parent without following links."""
    fd = os.open(root, _DIRECTORY_FLAGS)
    try:
        for component in Path(relative).parts:
            child = os.open(component, _DIRECTORY_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def _count(fd, row, failures):
    device = os.fstat(fd).st_dev
    deadline = time.monotonic() + _BUDGET_SECONDS

    def fail(message, code=None):
        key = (message, code)
        failures[key] = failures.get(key, 0) + 1

    def visit(parent, depth):
        if time.monotonic() >= deadline:
            fail("Trash measurement time budget reached")
            return
        try:
            with os.scandir(parent) as entries:
                for entry in entries:
                    if time.monotonic() >= deadline:
                        fail("Trash measurement time budget reached")
                        return
                    if depth == 0:
                        row["items"] += 1
                    try:
                        item = entry.stat(follow_symlinks=False)
                        if item.st_dev != device:
                            fail("Another filesystem inside home trash was not inspected")
                        elif stat.S_ISREG(item.st_mode):
                            row["regular_files"] += 1
                            row["apparent_bytes"] += item.st_size
                        elif stat.S_ISLNK(item.st_mode):
                            row["symlinks"] += 1
                        elif stat.S_ISDIR(item.st_mode):
                            row["directories"] += 1
                            if depth >= _MAX_DEPTH:
                                fail("Trash measurement depth limit reached")
                                continue
                            child = os.open(entry.name, _DIRECTORY_FLAGS, dir_fd=parent)
                            try:
                                opened = os.fstat(child)
                                if (opened.st_dev, opened.st_ino) != (item.st_dev, item.st_ino):
                                    fail("A trash directory changed during measurement")
                                else:
                                    visit(child, depth + 1)
                            finally:
                                os.close(child)
                        else:
                            row["other_entries"] += 1
                    except OSError as error:
                        fail("Trash metadata could not be read", error.errno)
        except OSError as error:
            fail("A trash directory could not be listed", error.errno)

    visit(fd, 0)


def read(root: str | Path = "/") -> dict:
    """Return a home-only count, named absence or explicit sanitized failures."""
    row = {"path": "proc/self/environ", "label": "Home trash", "message": _COVERAGE}
    errors = []

    def result(status):
        row["status"] = status
        return {"status": status, "readings": [row], "errors": errors}

    try:
        root = Path(root).resolve()
        environ = (root / "proc/self/environ").resolve()
        if not environ.is_relative_to(root):
            raise ValueError("Process environment source is outside the supplied root")
        selected = {}
        for record in environ.read_bytes().split(b"\0"):
            key, separator, value = record.partition(b"=")
            if separator and key in (b"HOME", b"XDG_DATA_HOME"):
                if key in selected:
                    raise ValueError("duplicate home environment key")
                selected[key] = os.fsdecode(value)
    except FileNotFoundError:
        row["message"] = "Home trash location is not reported in this process's environment. " + _COVERAGE
        return result("not present")
    except (OSError, ValueError) as error:
        errors.append({"path": row["path"], "error": str(error) if isinstance(error, ValueError)
                       else "Process environment could not be read", "errno": getattr(error, "errno", None)})
        return result("unavailable")

    data = selected.get(b"XDG_DATA_HOME", "")
    if data.startswith("/"):
        row["path"] = "XDG_DATA_HOME/Trash/files"
    else:
        home = selected.get(b"HOME", "")
        if not home.startswith("/"):
            row["message"] = "Home trash location is not reported in this process's environment. " + _COVERAGE
            return result("not present")
        data = home + "/.local/share"
        row["path"] = "HOME/.local/share/Trash/files"
    relative = os.path.normpath(data + "/Trash/files").lstrip("/")
    try:
        fd = _open_directory(root, relative)
    except FileNotFoundError:
        return result("not present")
    except OSError as error:
        errors.append({"path": row["path"], "error": "Home trash directory could not be opened",
                       "errno": error.errno})
        return result("unavailable")

    row.update(items=0, regular_files=0, directories=0, symlinks=0,
               other_entries=0, apparent_bytes=0,
               size_kind="Regular-file apparent bytes summed per entry; not reclaimable disk space",
               bounds={"seconds": _BUDGET_SECONDS, "depth": _MAX_DEPTH})
    failures = {}
    try:
        _count(fd, row, failures)
    except OSError as error:
        failures[("Trash metadata could not be read", error.errno)] = 1
    finally:
        os.close(fd)
    errors.extend({"path": row["path"], "error": message, "errno": code, "count": count}
                  for (message, code), count in failures.items())
    row["complete"] = not errors
    if errors:
        row["message"] = "The reported counts and sizes are incomplete. " + _COVERAGE
    return result("unavailable" if errors else "ok")
