# SPDX-License-Identifier: GPL-3.0-or-later
"""Read Bluetooth controller presence and radio-block state from sysfs."""

from pathlib import Path
import re
import stat


def read(root: str | Path = "/") -> dict:
    """Report controllers and block switches without inferring adapter power."""
    root = Path(root).resolve()
    readings = []
    errors = []

    def checked(path):
        if not path.resolve().is_relative_to(root):
            raise ValueError("path is outside the supplied root")
        return path

    def text(path):
        return checked(path).read_text(encoding="utf-8").strip()

    def optional(path, fallback):
        try:
            return text(path) or fallback
        except FileNotFoundError:
            return fallback

    def flag(path):
        value = text(path)
        if value not in ("0", "1"):
            raise ValueError("radio block flag is not zero or one")
        return value == "1"

    def failed(path, error):
        errors.append({"path": path.relative_to(root).as_posix(), "error": str(error)})

    def entries(path):
        try:
            return sorted(checked(path).iterdir())
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as error:
            failed(path, error)
            return []

    for device in entries(root / "sys/class/bluetooth"):
        if not re.fullmatch(r"hci[0-9]+", device.name):
            continue
        try:
            if not stat.S_ISDIR(checked(device).stat().st_mode):
                raise ValueError("controller entry is not a directory")
            readings.append({"kind": "controller", "name": device.name,
                             "path": device.relative_to(root).as_posix()})
        except (OSError, ValueError) as error:
            failed(device, error)
    for device in entries(root / "sys/class/rfkill"):
        if not re.fullmatch(r"rfkill[0-9]+", device.name):
            continue
        try:
            if text(device / "type") != "bluetooth":
                continue
            soft, hard = flag(device / "soft"), flag(device / "hard")
            readings.append({"kind": "radio", "name": optional(device / "name", device.name),
                             "path": device.relative_to(root).as_posix(),
                             "soft_blocked": soft, "hard_blocked": hard,
                             "blocked": soft or hard})
        except (OSError, ValueError) as error:
            failed(device, error)

    status = "unavailable" if errors else "ok" if readings else "not present"
    return {"status": status, "readings": readings, "errors": errors}
