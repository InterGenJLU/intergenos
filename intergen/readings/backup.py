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


def last_capture(root: Path, *, restore_point: bool = False) -> str:
    """A restore point belongs to the system, a home backup to the chosen drive."""
    layer = "restore-point" if restore_point else "user-data"
    subject = "restore point" if restore_point else "home backup"
    try:
        status = _status(root)
        captures = status["last_capture"]
        if not isinstance(captures, dict):
            raise ValueError("invalid capture record")
        notes = []
        if not restore_point:
            target, present = status["target"], status["target_present"]
            if not isinstance(present, bool) or (target is not None and not isinstance(target, dict)):
                raise ValueError("invalid drive status")
            if status.get("target_refused"):
                return "Chronicle couldn't check the backup drive, so open Chronicle to check its status."
            if target is None and not present:
                return "Chronicle has no backup drive selected for home files."
            if not present:
                notes.append("the backup drive is disconnected")
        if layer in status.get("backup_failures", {}):
            notes.append("the latest attempt failed")
        if layer not in captures:
            told = f"Chronicle has no {subject} recorded"
            if not restore_point:
                told += " for the selected drive"
        else:
            stamp = captures[layer]
            if type(stamp) is not int or stamp <= 0:
                raise ValueError("invalid time")
            when = datetime.fromtimestamp(stamp)
            now = datetime.now()
            if when > now:
                raise ValueError("future capture")
            day = f"today ({when:%Y-%m-%d})" if when.date() == now.date() else f"on {when:%Y-%m-%d}"
            told = f"Chronicle recorded the last {subject} {day} at {when:%H:%M}"
            if status["newest_unreadable"].get(layer, {}).get("unreadable"):
                notes.append("that copy was incomplete")
        return told + (", but " + " and ".join(notes) if notes else "") + "."
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
        return f"I couldn't read the last {subject} time, so check the history in Chronicle."
