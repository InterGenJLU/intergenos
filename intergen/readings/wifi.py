# SPDX-License-Identifier: GPL-3.0-or-later
"""Read wireless interface state and radio blocks from sysfs."""

from pathlib import Path
import re
import stat


def read(root: str | Path = "/") -> dict:
    """Report kernel interface state and block switches without network probes."""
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

    for device in entries(root / "sys/class/net"):
        try:
            if not stat.S_ISDIR(checked(device).stat().st_mode):
                continue
            markers = [path for path in entries(device) if path.name in {"wireless", "phy80211"}]
            if not any(stat.S_ISDIR(checked(path).stat().st_mode) for path in markers):
                continue
            state = text(device / "operstate")
            if not state:
                raise ValueError("wireless interface operating state is empty")
            readings.append({"kind": "interface", "name": device.name,
                             "path": device.relative_to(root).as_posix(), "operstate": state})
        except (OSError, ValueError) as error:
            failed(device, error)
    for device in entries(root / "sys/class/rfkill"):
        if not re.fullmatch(r"rfkill[0-9]+", device.name):
            continue
        try:
            if text(device / "type") != "wlan":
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
