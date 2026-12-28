# SPDX-License-Identifier: GPL-3.0-or-later
"""Which programs crashed here, as recorded by the system's core dump service."""

from __future__ import annotations

from datetime import datetime, timedelta
import json
import re
from signal import Signals

from intergen.class_routes import asked

_COMMAND = "coredumpctl list --json=short --no-pager"
_MORE = "To see the full record, run `coredumpctl list` in a terminal."
_PROGRAMS = r"(?:apps?|applications?|programs?|process(?:es)?|executables?)"
_ANY = rf"(?:anything|something|any(?: of (?:my|the))? {_PROGRAMS}|an? {_PROGRAMS})"
_WHICH = rf"(?:(?:what|which)(?: (?:of (?:my|the) )?{_PROGRAMS})?|how many {_PROGRAMS})"
_CRASHES = rf"(?:(?:any|the|some|my|all|a|the last|the latest) )?(?:recent )?(?:{_PROGRAMS} )?crash(?:es)?"
_GENERAL = re.compile(
    rf"(?:{_WHICH} (?:ha(?:ve|s) )?(?:just )?(?:crashed|been crashing)"
    rf"|what's (?:just )?crashed|(?:the )?{_PROGRAMS} (?:that |which )(?:have )?crashed"
    rf"|did {_ANY} (?:just )?crash"
    rf"|(?:has|have) {_ANY} (?:just )?crashed|(?:has|have) there been {_CRASHES}"
    rf"|(?:(?:are|were|was|is) there )?{_CRASHES}"
    rf"|(?:how many|what|which) (?:{_PROGRAMS} )?crashes (?:were there|have there been|happened)"
    rf"|(?:what|which) {_PROGRAMS} (?:had|have had) a crash)"
)
_NAMED = re.compile(
    r"(?:(?:why |when )?did ([a-z0-9][a-z0-9_.+-]*) (?:last |just )?crash"
    r"|(?:when )?has ([a-z0-9][a-z0-9_.+-]*) (?:ever |just )?crashed"
    r"|when was (?:the )?(?:last|latest) ([a-z0-9][a-z0-9_.+-]*) crash"
    r"|(?:why|when) ([a-z0-9][a-z0-9_.+-]*) crashed)"
)
_OTHER = frozenset("it this that you we they i he she who what computer laptop machine system desktop pc server phone tablet market "
                   "someone everybody everything anyone things car plane stock stocks economy".split())
_PERIOD = re.compile(r" (today|yesterday|this week|recently|lately|(?:in |over )?the (?:last|past) (?:7|seven) days)$")
_HERE = re.compile(r" (?:here|on (?:here|(?:my|this|the|our) (?:computer|machine|system|pc|desktop|laptop)))$")


def question(words: str) -> tuple[str, str] | None:
    """Read the whole question. A program name is only a filter on the returned data."""
    words = words.removesuffix(" please").removeprefix("list ")
    words = _HERE.sub("", words)
    period = _PERIOD.search(words)
    when = period[1] if period else ""
    words = _HERE.sub("", words[:period.start()] if period else words)
    if _GENERAL.fullmatch(words):
        return "", when or "recently"
    if found := _NAMED.fullmatch(words):
        name = next(part for part in found.groups() if part)
        if name not in _OTHER:
            return name, when
    return None


def _read(router):  # noqa: ANN001, ANN202
    failures = []
    raw = router._run_fixed_command(_COMMAND, failures=failures)
    if raw is None:
        # With no matching entries coredumpctl exits 1. A failed or blocked
        # read without this exact diagnostic tells us nothing about crashes.
        if len(failures) == 1 and failures[0].split() == "[stderr] No coredumps found. [exit code: 1]".split():
            return []
        return None
    try:
        rows = json.loads(raw)
        if not isinstance(rows, list):
            return None
        records = []
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("exe"), str):
                return None
            name = row["exe"].rsplit("/", 1)[-1]
            stamp, sig = row["time"], row["sig"]
            if not name or type(stamp) is not int or type(sig) is not int:
                return None
            records.append((datetime.fromtimestamp(stamp / 1_000_000), name, sig))
        return sorted(records, key=lambda record: record[0], reverse=True)
    except (KeyError, TypeError, ValueError, OSError, OverflowError):
        return None


def _window(period: str, now: datetime):
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "today":
        return today, now, "today"
    if period == "yesterday":
        return today - timedelta(days=1), today, "yesterday"
    if period == "this week":
        return today - timedelta(days=today.weekday()), now, "this week"
    if period:
        return now - timedelta(days=7), now, "in the last seven days"
    return datetime.min, now, ""


def _entry(record, *, signal=False):  # noqa: ANN001
    when, name, sig = record
    line = f"{asked.quoted(name)} on {when:%B %-d, %Y at %H:%M}"
    if signal:
        try:
            line += f" (signal {sig}, {Signals(sig).name})"
        except ValueError:
            line += f" (signal {sig})"
    return line


def _tell(records, program: str, period: str, now: datetime) -> str:  # noqa: ANN001
    start, end, label = _window(period, now)
    seen = {}
    older = None
    for record in records:
        at, name, _sig = record
        if program and name.casefold() != program.casefold():
            continue
        if at < start:
            older = record
            break
        if at <= end and not (period == "yesterday" and at == end):
            seen.setdefault(name, record)
    if not seen:
        of = f" for {asked.quoted(program)}" if program else ""
        text = f"I found no crash{of} on record" + (f" {label}." if label else ".")
        if older:
            text += " The most recent earlier crash was " + _entry(older, signal=bool(program)) + "."
    elif program:
        text = "The latest recorded crash was " + _entry(next(iter(seen.values())), signal=True) + "."
        text += " The signal alone does not tell me the cause."
    else:
        count = len(seen)
        text = f"The record shows {count} program{'s' if count != 1 else ''} that crashed {label}."
        if count > 5:
            text += " Here are the five most recent."
        text += "".join("\n- " + _entry(row) for row in list(seen.values())[:5])
    return text + "\n" + _MORE


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    request = question(asked.in_short(typed))
    if request is None:
        return None
    told = asked.ran_nothing(router, "the record of program crashes")
    if told is None:
        records = _read(router)
        if records is None:
            return None
        told = _tell(records, *request, datetime.now())
    return asked.answered(router, turn, told, "crashes")
