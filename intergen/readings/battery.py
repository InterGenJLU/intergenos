# SPDX-License-Identifier: GPL-3.0-or-later
"""Read battery capacity and charging state from power-supply attributes."""

from pathlib import Path


def read(root: str | Path = "/") -> dict:
    """Return available battery fields; an absent optional field is ``None``."""
    root = Path(root).resolve()
    readings = []
    errors = []

    def checked(path):
        if not path.resolve().is_relative_to(root):
            raise ValueError("path is outside the supplied root")
        return path

    def text(path):
        return checked(path).read_text(encoding="utf-8").strip()

    def optional(path):
        try:
            return text(path)
        except FileNotFoundError:
            return None

    def failed(path, error):
        errors.append({"path": path.relative_to(root).as_posix(), "error": str(error)})

    directory = root / "sys/class/power_supply"
    try:
        devices = sorted(checked(directory).iterdir())
    except FileNotFoundError:
        devices = []
    except (OSError, ValueError) as error:
        failed(directory, error)
        devices = []
    for device in devices:
        try:
            if text(device / "type") != "Battery":
                continue
            present = optional(device / "present")
            if present == "0":
                continue
            if present not in (None, "1"):
                raise ValueError("battery presence is not zero or one")
            capacity = optional(device / "capacity")
            if capacity is not None:
                capacity = int(capacity)
                if capacity < 0:
                    raise ValueError("battery capacity is negative")
            status = optional(device / "status")
            if status == "":
                raise ValueError("battery charging status is empty")
            if capacity is None and status is None:
                raise ValueError("battery capacity and charging status are unavailable")
            readings.append({"path": device.relative_to(root).as_posix(),
                             "name": device.name, "capacity_percent": capacity,
                             "charge_status": status, "scope": optional(device / "scope")})
        except (OSError, ValueError) as error:
            failed(device, error)

    status = "unavailable" if errors else "ok" if readings else "not present"
    return {"status": status, "readings": readings, "errors": errors}
