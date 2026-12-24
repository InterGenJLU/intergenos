# SPDX-License-Identifier: GPL-3.0-or-later
"""Read when this machine was started and when it was shut down, from the
record that last decodes (var/log/wtmp)."""
from pathlib import Path
import re
import stat
import subprocess

_ROW = re.compile(r"(reboot|shutdown) +system (?:boot|down) +(\d{4}-\S+T\S+)")


def read(root: str | Path = "/") -> dict:
    """Report each start and each shutdown on record, the newest first, with
    its time in UTC.

    The shutdown is written as the system stops, so two starts with none
    between them are a run that ended without one.
    """
    relative = "var/log/wtmp"

    def result(status, readings=(), error=None):
        return {"status": status, "readings": list(readings),
                "errors": [] if error is None else [{"path": relative, "error": str(error)}]}

    try:
        root = Path(root).resolve()
        path = root / relative
        if not path.resolve().is_relative_to(root):
            raise ValueError("path is outside the supplied root")
        if not stat.S_ISREG(path.stat().st_mode):
            raise ValueError("the record of the starts is not a regular file")
        completed = subprocess.run(
            ["/usr/bin/last", "-x", "--time-format", "iso", "--nohostname", "-f", str(path), "reboot", "shutdown"],
            stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=5,
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TZ": "UTC"},
        )
        if completed.returncode:
            raise ValueError(completed.stderr.strip() or "last could not read the record of the starts")
    except FileNotFoundError:
        return result("not present")
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        return result("unavailable", error=error)
    return result("ok", ({"kind": "start" if found[1] == "reboot" else "shutdown", "at": found[2]}
                         for found in map(_ROW.match, completed.stdout.splitlines()) if found))
