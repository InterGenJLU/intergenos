# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the login sessions of a root: the ones recorded in its utmp file, and
the ones its login manager holds."""
import json
from pathlib import Path
import stat
import subprocess
from urllib.parse import quote

from intergen.readings.unit import _BUS, _bus

_OF_A_SESSION = ("Id", "Name", "Timestamp", "Remote", "RemoteHost", "Class", "State")


def read(root: str | Path = "/") -> dict:
    """Keep the native decoder's complete records without assuming a layout.

    This reads utmp records, not every session a separate login manager may
    know. Record times are rendered in UTC by the fixed child command.
    """
    readings, errors = [], []
    relative = "run/utmp"

    def result(status):
        return {"status": status, "readings": readings, "errors": errors}

    try:
        root = Path(root).resolve()
        for relative in ("run/utmp", "var/run/utmp"):
            path = root / relative
            if not path.resolve().is_relative_to(root):
                raise ValueError("path is outside the supplied root")
            try:
                mode = path.stat().st_mode
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(mode):
                raise ValueError("session source is not a regular file")
            break
        else:
            return result("not present")
        completed = subprocess.run(
            ["/usr/bin/who", "--", str(path)], stdin=subprocess.DEVNULL,
            capture_output=True, encoding="utf-8", timeout=5,
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TZ": "UTC"},
        )
        if completed.returncode:
            raise ValueError(completed.stderr.strip() or "who could not read the session source")
        readings.append({"path": relative, "records": completed.stdout.splitlines(), "time_zone": "UTC"})
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        errors.append({"path": relative, "error": str(error)})
        return result("unavailable")
    return result("ok")


def _loginctl(bus: Path, *words: str) -> str:
    """What loginctl prints for fixed words, asked over ``bus``, times in UTC."""
    completed = subprocess.run(
        ["/usr/bin/loginctl", "--no-pager", *words], stdin=subprocess.DEVNULL,
        capture_output=True, encoding="utf-8", timeout=5,
        env={"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TZ": "UTC",
             "DBUS_SYSTEM_BUS_ADDRESS": "unix:path=" + quote(str(bus), safe="/")},
    )
    if completed.returncode:
        raise ValueError(completed.stderr.strip() or "loginctl could not read the sessions")
    return completed.stdout


def managed(root: str | Path = "/") -> dict:
    """The sessions the login manager holds, a row a session, its own words
    unchanged.

    It holds a session for every login, also for one without a terminal (a
    command, a file copy or a forwarded port over ssh), which stands in no
    record that read() decodes; and sessions that are no person's login (the
    login screen, a service's own), which its Class tells.
    """
    def result(status, readings=(), error=None):
        return {"status": status, "readings": list(readings),
                "errors": [] if error is None else [{"path": _BUS, "error": str(error)}]}

    try:
        bus = _bus(root)
    except FileNotFoundError:
        return result("not present")
    except (OSError, ValueError) as error:
        return result("unavailable", error=error)
    failed = None
    for _again in range(2):  # a session may end between the two questions: its second one then fails
        try:
            names = [row["session"] for row in json.loads(_loginctl(bus, "--json=short", "list-sessions"))]
            said = _loginctl(bus, "show-session", *(f"--property={name}" for name in _OF_A_SESSION), "--", *names) if names else ""
            rows = [dict(line.partition("=")[::2] for line in part.splitlines()) for part in said.strip().split("\n\n") if part]
            if [row.get("Id") for row in rows] != names or any(set(row) != set(_OF_A_SESSION) for row in rows):
                raise ValueError("loginctl gave no whole answer")
        except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
            failed = error
        else:
            return result("ok", rows)
    return result("unavailable", error=failed)
