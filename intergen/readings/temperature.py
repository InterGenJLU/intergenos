# SPDX-License-Identifier: GPL-3.0-or-later
"""Read thermal-zone and hardware-monitor temperatures without privilege."""

from pathlib import Path
import re


def read(root: str | Path = "/") -> dict:
    """Return Celsius readings, absence, or explicit errors from ``root``."""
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

    for device in entries(root / "sys/class/thermal"):
        if not re.fullmatch(r"thermal_zone[0-9]+", device.name):
            continue
        path = device / "temp"
        try:
            value = int(text(path)) / 1000
            label = optional(device / "type", device.name)
            readings.append({"path": path.relative_to(root).as_posix(),
                             "label": label, "celsius": value})
        except (OSError, ValueError, OverflowError) as error:
            failed(path, error)

    for device in entries(root / "sys/class/hwmon"):
        if not re.fullmatch(r"hwmon[0-9]+", device.name):
            continue
        for path in entries(device):
            if not re.fullmatch(r"temp[1-9][0-9]*_input", path.name):
                continue
            try:
                value = int(text(path)) / 1000
                sensor = path.name.removesuffix("_input")
                label = optional(device / (sensor + "_label"), sensor)
                chip = optional(device / "name", device.name)
                readings.append({"path": path.relative_to(root).as_posix(),
                                 "label": chip + ": " + label, "celsius": value})
            except (OSError, ValueError, OverflowError) as error:
                failed(path, error)

    status = "unavailable" if errors else "ok" if readings else "not present"
    return {"status": status, "readings": readings, "errors": errors}
