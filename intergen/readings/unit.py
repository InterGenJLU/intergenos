# SPDX-License-Identifier: GPL-3.0-or-later
"""Read one named system unit through a root's explicit system-bus endpoint."""
from pathlib import Path
import re
import subprocess
from urllib.parse import quote


_NAME = re.compile(r"(?:[A-Za-z0-9_.@:-]|\\x[0-9A-Fa-f]{2})+\Z")
_SUFFIXES = frozenset((
    "service", "socket", "device", "mount", "automount", "swap", "target",
    "path", "timer", "slice", "scope",
))
_PROPERTIES = "Id,LoadState,ActiveState,SubState,UnitFileState"


def read(root: str | Path = "/", name: str = "") -> dict:
    """Return manager states unchanged, absence, or an explicit reading error.

    A suffix-free name denotes a service. Only the supplied system bus is
    passed to the fixed child command; session and display variables are absent.
    """
    readings, errors = [], []

    def result(status):
        return {"status": status, "readings": readings, "errors": errors}

    if (not isinstance(name, str) or not _NAME.fullmatch(name) or len(name) > 255
            or (name[0] in "-." and name != "-.mount")):
        errors.append({"path": "name", "error": "invalid unit name"})
        return result("unavailable")
    if "." not in name:
        name += ".service"
    if name.rsplit(".", 1)[-1] not in _SUFFIXES or len(name) > 255:
        errors.append({"path": "name", "error": "invalid unit name or suffix"})
        return result("unavailable")
    relative = "run/dbus/system_bus_socket"
    try:
        root = Path(root).resolve()
        bus = root / relative
        if not bus.resolve().is_relative_to(root):
            raise ValueError("path is outside the supplied root")
        bus.stat()
    except FileNotFoundError:
        return result("not present")
    except (OSError, ValueError) as error:
        errors.append({"path": relative, "error": str(error)})
        return result("unavailable")
    try:
        command = ["/usr/bin/systemctl", "--system", "--no-pager", "--all", "show",
                   "--property=" + _PROPERTIES, "--", name]
        completed = subprocess.run(
            command, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=5,
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C",
                 "DBUS_SYSTEM_BUS_ADDRESS": "unix:path=" + quote(str(bus), safe="/")},
        )
        if completed.returncode:
            raise ValueError(completed.stderr.strip() or "systemctl could not read the unit")
        values = {}
        for line in completed.stdout.splitlines():
            if not line:
                continue
            key, separator, value = line.partition("=")
            if not separator or key in values:
                raise ValueError("invalid or duplicate unit property")
            values[key] = value
        if values.get("LoadState") == "not-found":
            return result("not present")
        if not all(values.get(key) for key in ("Id", "LoadState", "ActiveState", "SubState")):
            raise ValueError("unit reading is missing a required property")
        readings.append({"name": values["Id"], "load_state": values["LoadState"],
                         "active_state": values["ActiveState"], "sub_state": values["SubState"],
                         "unit_file_state": values.get("UnitFileState")})
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        errors.append({"path": relative, "error": str(error)})
        return result("unavailable")
    return result("ok")
