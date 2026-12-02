# SPDX-License-Identifier: GPL-3.0-or-later
"""Read printer queues from local CUPS with D-Bus discovery disabled."""

import os
from pathlib import Path
import re
import subprocess


# lpstat's words where the scheduler cannot be reached (printing not turned on: cups.socket is off by default), and what
# the reader says then: the print service's state and the switch that turns printing on.
_NOT_RUNNING = "lpstat: Scheduler is not running."
_NOT_RUNNING_MESSAGE = ("The print service is not running, so no printer could be read. Enable Print Services on the "
                        "Enable Services page of the InterGenOS Welcomer app turns printing on.")


def parse(stdout: str, stderr: str = "", returncode: int = 0) -> dict:
    """Read C-locale printer rows and the default destination, preserving errors."""
    readings = []
    errors = []
    default = None
    default_seen = False
    last = None
    for raw in stdout.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("system default destination:") or line == "no system default destination":
            if default_seen:
                errors.append({"path": "lpstat", "error": "multiple default-destination lines"})
            default_seen = True
            last = None
            if line == "no system default destination":
                default = None
            else:
                default = line.partition(":")[2].strip()
                if not re.fullmatch(r"\S+", default):
                    errors.append({"path": "lpstat", "error": "invalid default destination"})
        elif match := re.fullmatch(r"printer (\S+) (.+)", line):
            last = {"name": match.group(1), "state": match.group(2), "details": []}
            readings.append(last)
        elif raw[0].isspace() and last is not None:
            last["details"].append(line)
        else:
            errors.append({"path": "lpstat", "error": "unrecognized output: " + line})
    reason = stderr.strip()
    if reason == _NOT_RUNNING and not readings:
        # lpstat prints its default-destination line without reaching the scheduler: that line is no reading. The
        # one reading is the print service's own state, with where printing is turned on.
        return {"status": "unavailable", "errors": [],
                "readings": [{"label": "Print service", "message": _NOT_RUNNING_MESSAGE}]}
    empty_notice = reason == "lpstat: No destinations added." and not readings
    if reason and not empty_notice:
        errors.append({"path": "lpstat", "error": reason})
    elif returncode and not empty_notice:
        errors.append({"path": "lpstat", "error": "command exited with status " + str(returncode)})
    status = "unavailable" if errors else "ok" if readings or default else "not present"
    if default_seen:
        reading = {"label": "Default destination"}
        if default is None:
            reading["message"] = "No system default destination is set."
        else:
            reading["destination"] = default
        readings.append(reading)
    return {"status": status, "readings": readings, "errors": errors}


def read(root: str | Path = "/") -> dict:
    """Query the local CUPS socket without usable bus or display addresses."""
    root = Path(root).resolve()
    executable = root / "usr/bin/lpstat"
    server = root / "run/cups/cups.sock"

    def unavailable(error):
        return {"status": "unavailable", "readings": [],
                "errors": [{"path": "usr/bin/lpstat", "error": str(error)}]}

    try:
        if not all(path.resolve().is_relative_to(root) for path in (executable, server)):
            raise ValueError("path is outside the supplied root")
        executable.stat()
    except FileNotFoundError:
        return {"status": "not present", "readings": [], "errors": []}
    except (OSError, ValueError) as error:
        return unavailable(error)
    environment = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "CUPS_SERVER": str(server),
                   "HOME": os.environ.get("HOME", str(root / "no-printer-home")),
                   "DBUS_SYSTEM_BUS_ADDRESS": "unix:path=/dev/null/intergen-printer-system-bus",
                   "DBUS_SESSION_BUS_ADDRESS": "unix:path=/dev/null/intergen-printer-session-bus"}
    for name in ("LPDEST", "PRINTER"):
        if name in os.environ:
            environment[name] = os.environ[name]
    try:
        result = subprocess.run([str(executable), "-p", "-d"], stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, encoding="utf-8",
                                env=environment, timeout=3, start_new_session=True,
                                check=False)
    except subprocess.TimeoutExpired:
        return unavailable("lpstat timed out after 3 seconds")
    except (OSError, UnicodeError) as error:
        return unavailable(error)
    return parse(result.stdout, result.stderr, result.returncode)
