"""The route of the state of this machine: whether anything has failed, how it
is as a whole, and the errors its log holds. The units come from the service
manager (intergen.readings.unit), the memory from intergen.readings.memory, the
disks from the route of the disks, the load from the kernel, the updates that
wait from pkm's own daily check, and the errors from the journal, by a fixed
command that passes the router's own gates.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime
import json
import os
from pathlib import Path
import re

from intergen import router as walk
from intergen.class_routes import asked, disks, earlier_run, services
from intergen.readings import memory
from intergen.request_asked import asks_how_this_machine_went_off

_ROOT = Path("/")
_RESTART = asked.frames(
    r"(?:restart|reboot|boot|start)(?: up)?",
    r"(?:when|what time|how long ago) did (?:i|we|{machine}) (?:last )?{thing}(?: {machine})?",
    r"(?:when|what time|how long ago) was (?:my|the|our) last {thing}",
    r"(?:when|what time) was {machine} (?:last )?(?:restarted|rebooted|booted|started)(?: up)?",
    r"when was the last time (?:i|we|{machine}) (?:restarted|rebooted|booted|started)(?: up)?(?: {machine})?")


def _started() -> str:
    """The kernel records the current boot, not who initiated it."""
    try:
        lines = (_ROOT / "proc/stat").read_text(encoding="ascii").splitlines()
        entry, = (line for line in lines if line.startswith("btime "))
        stamp = int(entry.split(" ", 1)[1])
        when = datetime.fromtimestamp(stamp)
        if stamp > 0 and when <= datetime.now():
            return f"This computer last started on {when:%Y-%m-%d at %H:%M} local time."
    except (OSError, ValueError, OverflowError):
        pass
    return "I couldn't read the boot time, so check it in a terminal with `uptime -s`."


# Neither a part of the machine nor its security has a word here: no unit's
# state tells how a disk is, or that nobody has been at the machine.
_MACHINE = [f"{whose} {what}" for whose in ("my", "this", "the")
            for what in ("system", "machine", "computer", "laptop", "pc")]
_GOOD = ("ok", "okay", "alright", "all right", "fine", "good", "healthy")
_SUBJECTS = (
    ("errors", ("recent error", "system error", "error on this", "error on my", "errors on this", "errors on my",
                "errors on the", "any error", "error log", "for error",
                "errors lately", "last errors", "latest errors", "recent crash", "today's error", "error today",
                "error from today", "yesterday's error", "error yesterday", "error from yesterday"),
     "log journal system have been new were was did today yesterday happen happened occur occurred logged what which since midnight scan find look"),
    ("state", ("system status", "system health", "health check", "status overview", "anything wrong",
               "something wrong", "anything is wrong", "something is wrong", "any problem", "any issue", "any trouble",
               "for problem", "for issue", "for trouble", "having problem", "having issue", "having trouble",
               "diagnostic", "checkup", "check up", "system check",
               *(f"everything {good}" for good in _GOOD[:-1]),
               *(f"{asks} {what} is {good}" for asks in ("if", "whether", "sure", "that") for what in ("everything", *_MACHINE) for good in _GOOD),
               *(f"{what} {where} {machine}" for what in ("what's wrong", "matter", "problem", "problems", "issue", "issues", "trouble")
                 for where in ("with", "on", "in") for machine in _MACHINE),
               *(f"{verb} {machine}" for verb in ("check", "diagnose", "troubleshoot", "test") for machine in _MACHINE),
               *(form.format(machine) for machine in _MACHINE for form in (
                   "status of {}", "state of {}", "health of {}", "overview of {}", "how's {}",
                   "{} ok", "{} okay", "{} healthy", "{} health", "{}'s health", "{}'s status", "{}'s state"))),
     "doing running smoothly well fine good right full quick short general overall summary report what what's something make see run perform "
     "scan find look"),
    # Keep the words that describe a report separate from properties of a
    # running or working machine. A summary alone can be about a text.
    ("state", ("status", "status report", "health report",
               *(f"{request} {machine}" for machine in _MACHINE
                 for request in ("summary of", "summary on", "summarize", "check on"))),
     "quick short brief full general overall"),
    ("state", ("how's everything", "how are things", "is all well",
               *(f"{opening} {machine}" for machine in _MACHINE
                 for opening in ("how healthy is", "how", "how's", "how's it going with",
                                 "anything i should know about", "what shape is")),
               *(f"{machine} {condition}" for machine in _MACHINE
                 for condition in (*_GOOD, "in good shape", "need attention", "need any attention",
                                   "working properly", "working right", "working well",
                                   *(f"running {word}" for word in (*_GOOD, "smoothly", "well"))))),
     "doing looking going holding up"),
    ("failed", (*(f"{what} {how}" for what in ("anything", "something", "what's", "what has", "what", "service",
                                               "services", "unit") for how in ("failing", "failed", "broken")),
                "failed service", "failing service", "failed unit"), "which what's been"),
)
# "I have a problem with my computer" and "my computer is ok" tell; what they ask is still to come.
_A_REPORT = re.compile(r"^ (?:(?:hey|hi|so|ok|okay|well|but|and) )*(?:(?:i|we) (?:still )?(?:have|got|had)|there(?:'s| is| are| was| were)"
                       rf"|(?:{'|'.join(_MACHINE)}) (?:is|has|have)) ")
# "Is anything wrong with this?" asks of what was shown or said before.
_OF_ANOTHER_THING = re.compile(r" (?:with|in|about|of) (?:this|that|it|these|those|them) $")
# The newest first: what is cut from a long log is its oldest part.
_LOG = "journalctl -p err -n 30 -r --no-pager -o short-iso"
_DAYS = ((" since yesterday", " since yesterday", " --since yesterday"), (" yesterday", " of yesterday", " --since yesterday --until today"),
         (" today", " of today", " --since today"), (" since midnight", " of today", " --since today"))
_LOG_NOT_READ = " Its log was not read for this; ask me for the recent errors to see it."
_ENTRY = re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)\S* \S+ ([^:]+?)(?:\[\d+\])?: (.*)")


def _failed(units: dict[str, dict]) -> str:
    """What has failed, or that nothing has."""
    return services.failed(units) or (
        f"No system service has failed: {len(services.running(units))} are running, and nothing else of the system is "
        f"marked as failed.{_LOG_NOT_READ}")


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


def _of_today(router) -> str:  # noqa: ANN001
    """How many errors the log holds from today, and what wrote most of them."""
    log = router._run_fixed_command(_LOG.replace("-n 30", "-n 500") + " --since today")
    sources = Counter(found[2] for found in map(_ENTRY.match, (log or "").splitlines()) if found)
    if not sources:
        return " The part of its log that you can read holds no error from today." if "No entries" in (log or "") else _LOG_NOT_READ
    count, (most, often) = sum(sources.values()), sources.most_common(1)[0]
    return (f" The part of its log that you can read holds {'more than ' if count >= 500 or '... (truncated at ' in log else ''}{count} "
            f"error{'' if count == 1 else 's'} from today, {f'{often} of them ' if len(sources) > 1 else ''}from "
            f"{asked.quoted(most)}; ask me for today's errors to see {'it' if count == 1 else 'them'}.")


def _room() -> str:
    """Which file systems are nearly full, or what is free on the system's."""
    held = disks._file_systems()
    nearly = [f"{disks._called(place)} is {disks._percent(held[place])} percent full." for place in sorted(held)
              if disks._percent(held[place]) >= disks._NEARLY]
    if nearly:
        return " " + disks._sentences(nearly)
    return (f" No disk is nearly full: {asked.gib(held['/'].available)} of {asked.gib(held['/'].total)} is free on the system's."
            if "/" in held else "")


def _updates() -> str:
    """How many updates pkm's own daily check found; empty where none has run."""
    try:
        told = json.loads(walk._PKM_ADVISORY.read_text(encoding="utf-8"))
        count, when = int(told["count"]), datetime.fromtimestamp(int(told["checked_at"]))
        apart = int(told.get("skipped_count") or 0)
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    return f" {count or 'No'} update{'' if count == 1 else 's'} {'was' if count == 1 else 'were'} waiting at pkm's check of {when:%B %-d}" + (
        f"; it could not compare {apart} package{'' if apart == 1 else 's'}." if apart else ".")


def _state(router, units: dict[str, dict]) -> str | None:  # noqa: ANN001
    """The machine as a whole: what failed, the errors of today, a disk that is
    nearly full, what is left of the memory and the processors, and the updates
    that wait."""
    whole = next((row for row in memory.read("/")["readings"] if row["kind"] == "memory"), None)
    if whole is None:
        return None
    load, processors = os.getloadavg()[1], os.cpu_count() or 1
    short = [name for name, is_short in (("memory", whole["free_bytes"] * 10 < whole["total_bytes"]),
                                         ("processor time", load > processors)) if is_short]
    return ((services.failed(units) or "No system service has failed.")
            + (f" It is short of {asked.listed(short)}." if short else "")
            + f" {len(services.running(units))} services are running.{_of_today(router)}{_room()} "
            f"{asked.gib(whole['free_bytes'])} of {asked.gib(whole['total_bytes'])} of memory is available, and the load is "
            f"{load:.1f} on {processors} processors.{_updates()}{_up_since()}")


def errors_of(router, of_the_day: str, since: str) -> str | None:  # noqa: ANN001
    """The last errors of the log, the newest first, each message once with
    how often it stands there: its first line alone, no trace of a crash.
    ``of_the_day`` says which part of the log, and ``since`` asks for it."""
    log = router._run_fixed_command(_LOG + since)
    if log is None:
        return None
    entries = [found.groups() for found in map(_ENTRY.match, log.splitlines()) if found]
    if not entries:
        return (f"I found no error{of_the_day} in the part of this machine's log that you can read."
                if "No entries" in log else None)
    told: dict[tuple[str, str], list] = {}
    for when, source, message in entries:
        same = told.setdefault((source, re.sub(r"\d+", "#", message)), [when, message, 0])
        same[2] += 1
    lines = [f"- {datetime.fromisoformat(when):%b %-d, %H:%M}, {asked.quoted(source)}: "
             + asked.quoted(message if len(message) <= 160 else message[:157] + "...")
             + (f" ({count} times)" if count > 1 else "")
             for (source, _alike), (when, message, count) in told.items()]
    return "\n".join([f"The last {len(entries)} errors{of_the_day} in this machine's log, the newest first:" if len(entries) > 1
                      else f"One error{of_the_day} is in this machine's log:", *lines[:8]]
                     + ([f"- and {len(lines) - 8} more kinds"] if len(lines) > 8 else []))


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    if _RESTART.fullmatch(asked.in_short(typed)):
        # "When was the last reboot" is told whole where the record can be read: how it went off, and when it was started again.
        whole = (earlier_run.answer(router, turn, typed)
                 if asks_how_this_machine_went_off(typed, getattr(router, "_said_before", tuple)()) else None)
        if whole is not None:
            return whole
        told = asked.ran_nothing(router, "the boot time") or _started()
        return asked.answered(router, turn, told, "machine_state")
    about = asked.subject(typed, _SUBJECTS)
    if about is None or _OF_ANOTHER_THING.search(asked.said(typed)) or _A_REPORT.search(asked.said(typed)):
        return None
    told = asked.ran_nothing(router, "the errors in this machine's log" if about == "errors"
                             else "how this machine is")
    if told is None and about == "errors":
        told = errors_of(router, *next((row[1:] for row in _DAYS if row[0] in asked.said(typed)), ("", "")))
    elif told is None:
        units = services.of_this_machine()
        told = units and (_failed(units) if about == "failed" else _state(router, units))
    return told and asked.answered(router, turn, told, "machine_state")
