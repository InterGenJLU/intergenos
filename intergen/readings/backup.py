# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the last home backup from Chronicle's local status response."""

from datetime import datetime
import json
from pathlib import Path
import socket


def _status(root: Path) -> dict:
    # The same read-only request as the Chronicle window. Never open the
    # private store or start an engine if the service is unavailable.
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
        peer.settimeout(2)
        peer.connect(str(root / "run/chronicle/engine.sock"))
        peer.sendall(b'{"verb":"status","args":{}}\n')
        with peer.makefile("rb") as stream:
            line = stream.readline(1024 * 1024)
    if not line.endswith(b"\n"):
        raise ValueError("incomplete status")
    reply = json.loads(line)
    if not isinstance(reply, dict) or reply.get("ok") is not True:
        raise ValueError("status unavailable")
    return reply["result"]


def last_home_backup(root: Path) -> str:
    """Only user-data refers to home files, even on a disk with newer system backups."""
    try:
        status = _status(root)
        target = status["target"]
        present = status["target_present"]
        captures = status["last_capture"]
        if (not isinstance(captures, dict) or not isinstance(present, bool)
                or (target is not None and not isinstance(target, dict))):
            raise ValueError("invalid status")
        if status.get("target_refused"):
            return "Chronicle couldn't check the backup drive, so open Chronicle to check its status."
        if target is None and not present:
            return "Chronicle has no backup drive selected for home files."
        notes = []
        if not present:
            notes.append("the backup drive is disconnected")
        if "user-data" in status.get("backup_failures", {}):
            notes.append("the latest attempt failed")
        if "user-data" not in captures:
            told = "Chronicle has no home backup recorded for the selected drive"
        else:
            stamp = captures["user-data"]
            if type(stamp) is not int or stamp <= 0:
                raise ValueError("invalid time")
            when = datetime.fromtimestamp(stamp)
            now = datetime.now()
            if when > now:
                raise ValueError("future backup")
            today = "today, " if when.date() == now.date() else ""
            told = f"Chronicle recorded the last home backup {today}on {when:%Y-%m-%d at %H:%M}"
            if status["newest_unreadable"].get("user-data", {}).get("unreadable"):
                notes.append("that backup was incomplete")
        return told + (", but " + " and ".join(notes) if notes else "") + "."
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
        return "I couldn't read the last home backup time, so check the backup history in Chronicle."
