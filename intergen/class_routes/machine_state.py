"""The route of the state of this machine: whether anything has failed, how it
is as a whole, and the errors its log holds. The units come from the service
manager (intergen.readings.unit), the memory from intergen.readings.memory, the
disk and the load from the kernel, and the errors from the journal, by a fixed
command that passes the router's own gates.
"""

from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import re
import shutil

from intergen.class_routes import asked, services
from intergen.readings import memory

# A part of the machine has a state of its own, which no unit's state tells.
_PART = ("disk", "drive", "ssd", "battery", "fan", "printer", "mouse", "keyboard", "screen", "monitor", "camera",
         "microphone", "sound", "audio", "wifi", "bluetooth", "internet", "network", "connection", "vpn", "usb",
         "update", "install", "installation", "package", "download", "backup", "boot", "login", "password",
         "sign in", "attempt", "app", "program", "game", "file", "code", "test", "build", "script")
_MACHINE = [f"{whose} {what}" for whose in ("my", "this", "the")
            for what in ("system", "machine", "computer", "laptop", "pc")]
_SUBJECTS = (
    ("errors", ("recent error", "system error", "error on this", "error on my", "any error", "error log",
                "errors lately", "last errors", "latest errors", "recent crash"), _PART + ("fix", "message")),
    ("state", ("system status", "system health", "health check", "status overview", "anything wrong",
               "something wrong", "anything is wrong", "something is wrong",
               *(f"everything {good}" for good in ("ok", "okay", "alright", "all right", "fine", "good")),
               *(form.format(machine) for machine in _MACHINE for form in (
                   "status of {}", "state of {}", "health of {}", "overview of {}", "how is {}", "how's {}",
                   "{} ok", "{} okay", "{} healthy", "{} health"))), _PART + ("with you",)),
    ("failed", (*(f"{what} {how}" for what in ("anything", "something", "what's", "whats", "what is", "what has",
                                               "what", "service", "unit") for how in ("failing", "failed", "broken")),
                "failed service", "failing service", "failed unit"), _PART),
)
# The newest first: what is cut from a long log is its oldest part.
_LOG = "journalctl -p err -n 30 -r --no-pager -o short-iso"
_LOG_NOT_READ = " Its log was not read for this; ask me for the recent errors to see it."
_ENTRY = re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)\S* \S+ ([^:]+?)(?:\[\d+\])?: (.*)")


def _failed(words: str, units: dict[str, dict]) -> str:
    """What has failed, or that nothing has."""
    down = services.failed(units)
    if down:
        return ("Yes. " if asked.yes_or_no(words) else "") + down
    return (("No. " if asked.yes_or_no(words) else "") + "Nothing has failed on this machine: "
            f"{len(services.running(units))} services are running, and no unit is marked as failed."
            + _LOG_NOT_READ)


def _up_since() -> str:
    """How long the machine has been up, in its largest unit."""
    try:
        seconds = float(Path("/proc/uptime").read_text(encoding="utf-8").split()[0])
    except (OSError, ValueError, IndexError):
        return ""
    for name, length in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if seconds >= length:
            count = int(seconds // length)
            return f" It has been up for {count} {name}{'' if count == 1 else 's'}."
    return " It started less than a minute ago."


def _state(words: str, units: dict[str, dict]) -> str | None:
    """The machine as a whole: what failed, what runs, and what is left of its
    memory, its disk and its processors."""
    whole = next((row for row in memory.read("/")["readings"] if row["kind"] == "memory"), None)
    if whole is None:
        return None
    disk, load, processors = shutil.disk_usage("/"), os.getloadavg()[1], os.cpu_count() or 1
    down, up = services.failed(units), services.running(units)
    short = [name for name, is_short in (
        ("memory", whole["free_bytes"] * 10 < whole["total_bytes"]),
        ("disk space", disk.free * 10 < disk.total),
        ("processor time", load > processors)) if is_short]
    said = down if down else "Nothing has failed on this machine."
    if short:
        said += f" It is short of {asked.listed(short)}."
    good, wrong = not (down or short), asked.holds(words, ("wrong",))
    opening = ("" if not asked.yes_or_no(words) else
               f"{'Yes' if good != wrong else 'No'}, by what I read. ")
    return (f"{opening}{said} {len(up)} services are running ({asked.listed(up)}). "
            f"{asked.gib(whole['free_bytes'])} of {asked.gib(whole['total_bytes'])} of memory is available, "
            f"{asked.gib(disk.free)} of {asked.gib(disk.total)} is free on the system's disk, and the load is "
            f"{load:.1f} on {processors} processors.{_up_since()}{_LOG_NOT_READ}")


def _errors(router) -> str | None:  # noqa: ANN001
    """The last errors of the log, the newest first, each message once with
    how often it stands there: its first line alone, no trace of a crash."""
    log = router._run_fixed_command(_LOG)
    if log is None:
        return None
    entries = [found.groups() for found in map(_ENTRY.match, log.splitlines()) if found]
    if not entries:
        return ("No error is recorded in the part of this machine's log that you can read."
                if "No entries" in log else None)
    told: dict[tuple[str, str], list] = {}
    for when, source, message in entries:
        same = told.setdefault((source, re.sub(r"\d+", "#", message)), [when, message, 0])
        same[2] += 1
    lines = [f"- {datetime.fromisoformat(when):%b %-d, %H:%M}, {source}: "
             + (message if len(message) <= 160 else message[:157] + "...")
             + (f" ({count} times)" if count > 1 else "")
             for (source, _alike), (when, message, count) in told.items()]
    return "\n".join([f"The last {len(entries)} errors in this machine's log, the newest first:" if len(entries) > 1
                      else "One error is in this machine's log:", *lines[:8]]
                     + ([f"- and {len(lines) - 8} more kinds"] if len(lines) > 8 else []))


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    about = asked.subject(typed, _SUBJECTS)
    if about is None:
        return None
    words = asked.said(typed)
    told = asked.ran_nothing(router, "the errors in this machine's log" if about == "errors"
                             else "how this machine is")
    if told is None and about == "errors":
        told = _errors(router)
    elif told is None:
        units = services.of_this_machine()
        told = units and (_failed if about == "failed" else _state)(words, units)
    return told and asked.answered(router, turn, told, "machine_state")
