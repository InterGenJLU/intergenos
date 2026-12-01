# SPDX-License-Identifier: GPL-3.0-or-later
"""Read configured printer queues through one fixed local lpstat invocation."""

import os
from pathlib import Path
import re
import subprocess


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
    empty_notice = reason == "lpstat: No destinations added." and not readings
    if reason and not empty_notice:
        errors.append({"path": "lpstat", "error": reason})
    elif returncode and not empty_notice:
        errors.append({"path": "lpstat", "error": "command exited with status " + str(returncode)})
    status = "unavailable" if errors else "ok" if readings or default else "not present"
    return {"status": status, "readings": readings, "default": default, "errors": errors}


def read(root: str | Path = "/") -> dict:
    """Run lpstat -p -d once against the local socket, with no input or terminal."""
    root = Path(root).resolve()
    executable = root / "usr/bin/lpstat"
    server = root / "run/cups/cups.sock"

    def unavailable(error):
        return {"status": "unavailable", "readings": [], "default": None,
                "errors": [{"path": "usr/bin/lpstat", "error": str(error)}]}

    try:
        if not all(path.resolve().is_relative_to(root) for path in (executable, server)):
            raise ValueError("path is outside the supplied root")
        executable.stat()
    except FileNotFoundError:
        return {"status": "not present", "readings": [], "default": None, "errors": []}
    except (OSError, ValueError) as error:
        return unavailable(error)
    environment = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "CUPS_SERVER": str(server),
                   "HOME": os.environ.get("HOME", str(root / "no-printer-home"))}
    for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME",
                 "XDG_RUNTIME_DIR", "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY",
                 "DBUS_SESSION_BUS_ADDRESS", "DBUS_SYSTEM_BUS_ADDRESS", "GDK_BACKEND",
                 "BROADWAY_DISPLAY", "LPDEST", "PRINTER"):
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
