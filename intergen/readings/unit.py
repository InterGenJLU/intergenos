# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the system's units, one by its name or all that are loaded, through a
root's explicit system-bus endpoint."""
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
_BUS = "run/dbus/system_bus_socket"


def _bus(root: str | Path) -> Path:
    """The system bus of a root; FileNotFoundError where it has none."""
    root = Path(root).resolve()
    bus = root / _BUS
    if not bus.resolve().is_relative_to(root):
        raise ValueError("path is outside the supplied root")
    bus.stat()
    return bus


def _systemctl(bus: Path, *words: str) -> list[str]:
    """The lines that systemctl prints for fixed words, asked over ``bus``.

    Only that bus is passed on; session and display variables are absent.
    """
    completed = subprocess.run(
        ["/usr/bin/systemctl", "--system", "--no-pager", "--all", *words],
        stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=5,
        env={"PATH": "/usr/bin:/bin", "LC_ALL": "C",
             "DBUS_SYSTEM_BUS_ADDRESS": "unix:path=" + quote(str(bus), safe="/")},
    )
    if completed.returncode:
        raise ValueError(completed.stderr.strip() or "systemctl could not read the unit")
    return completed.stdout.splitlines()


def listed(root: str | Path = "/") -> dict:
    """Return every unit the manager has loaded, a row a unit, its states
    unchanged. A unit that is installed and was never loaded is not among
    them: read() asks for one by its name."""
    def without(status, *errors):
        return {"status": status, "readings": [], "errors": [
            {"path": _BUS, "error": str(error)} for error in errors]}

    try:
        bus = _bus(root)
    except FileNotFoundError:
        return without("not present")
    except (OSError, ValueError) as error:
        return without("unavailable", error)
    try:
        rows = [line.split(None, 4) for line in _systemctl(
            bus, "--plain", "--no-legend", "--full", "list-units") if line.strip()]
        if not rows or any(len(row) < 4 for row in rows):
            raise ValueError("the manager gave no list of its units")
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        return without("unavailable", error)
    return {"status": "ok", "errors": [], "readings": [
        {"name": row[0], "load_state": row[1], "active_state": row[2], "sub_state": row[3],
         "description": row[4].strip() if len(row) > 4 else ""} for row in rows]}


def read(root: str | Path = "/", name: str = "") -> dict:
    """Return manager states unchanged, absence, or an explicit reading error.

    A suffix-free name denotes a service.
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
    try:
        bus = _bus(root)
    except FileNotFoundError:
        return result("not present")
    except (OSError, ValueError) as error:
        errors.append({"path": _BUS, "error": str(error)})
        return result("unavailable")
    try:
        values = {}
        for line in _systemctl(bus, "show", "--property=" + _PROPERTIES, "--", name):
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
        errors.append({"path": _BUS, "error": str(error)})
        return result("unavailable")
    return result("ok")
