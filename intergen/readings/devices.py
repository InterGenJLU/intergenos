# SPDX-License-Identifier: GPL-3.0-or-later
"""List the device entries of one named sysfs class without privilege."""

from pathlib import Path
import re
import stat


def read(class_name: str, root: str | Path = "/") -> dict:
    """Read one class beneath ``root`` and report failed enumeration explicitly."""
    readings = []
    errors = []
    if not isinstance(class_name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]*", class_name):
        return {"status": "unavailable", "readings": [], "errors": [
            {"path": "sys/class", "error": "device class must be one class name"}]}
    root = Path(root).resolve()

    def checked(path):
        if not path.resolve().is_relative_to(root):
            raise ValueError("path is outside the supplied root")
        return path

    def failed(path, error):
        errors.append({"path": path.relative_to(root).as_posix(), "error": str(error)})

    directory = root / "sys/class" / class_name
    try:
        devices = sorted(checked(directory).iterdir())
    except FileNotFoundError:
        devices = []
    except (OSError, ValueError) as error:
        failed(directory, error)
        devices = []
    for device in devices:
        try:
            if stat.S_ISDIR(checked(device).stat().st_mode):
                readings.append({"name": device.name, "path": device.relative_to(root).as_posix()})
        except (OSError, ValueError) as error:
            failed(device, error)

    status = "unavailable" if errors else "ok" if readings else "not present"
    return {"status": status, "class": class_name, "readings": readings, "errors": errors}
