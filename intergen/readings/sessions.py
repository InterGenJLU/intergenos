# SPDX-License-Identifier: GPL-3.0-or-later
"""Read recorded login sessions from a supplied utmp file."""
from pathlib import Path
import stat
import subprocess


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
