"""The route of the run before this one: whether this machine was shut down in
order the last time it went off, and the errors its log holds of that run. The
starts and the shutdowns stand in the record that last reads
(intergen.readings.starts), the errors in the journal, where it still holds
that run.
"""

from __future__ import annotations

from datetime import datetime
import json
import re

from intergen.class_routes import asked, machine_state
from intergen.readings import starts

_ENDED = ("crash", "crashed", "crashing", "freeze", "froze", "frozen", "freezing", "hang", "hung", "restart", "restarted", "restarting",
          "reboot", "rebooted", "rebooting", "shutdown", "shut down", "shut off", "turn off", "turned off", "switch off", "switched off",
          "go off", "went off", "last boot", "previous boot", "last run", "previous run")
_SUBJECTS = (("ended", _ENDED,
              "why what what's which when was were did does keep keeps had been last previous latest time night yesterday today before "
              "error log go goes went wrong happen happened caused properly proper cleanly clean correctly normally normal ok okay fine right well "
              "one unexpectedly unexpected suddenly randomly itself own on order just earlier boot start run up after again computer machine laptop pc"),)
# "Restart my computer" and "when should I reboot" are no question of what was.
_WAS = re.compile(r" (?:did|does|was|were|has|had|crashed|froze|went|errors?|happened|caused|keeps) | why $")
# Of the machine, or of its last run; "what crashed" and "why did firefox crash" are of a program.
_OF_THE_MACHINE = re.compile(r" (?:computer|machine|laptop|pc|system|desktop|notebook|box|it|last|previous|before) ")
_WITH_ITS_LOG = re.compile(r" (?:why|what|what's|errors?|wrong|log|happened|crash\w*|freez\w+|froze|frozen|hang|hung|keeps?) ")
_SINCE_THEN = "Ask me for the recent errors to see those since then."


def _at(when: datetime) -> str:
    return f"{when:%B %-d at %H:%M}"


def _log(router, cut_off: bool) -> str:  # noqa: ANN001
    """The errors of the run before this one, or that the log holds none, or
    nothing of it; where the run was cut off, also where its log ends."""
    try:
        boots = {int(row["index"]): row for row in json.loads(
            router._run_fixed_command("journalctl --list-boots -o json -n 2 --no-pager") or "")}
        oldest, last = (datetime.fromtimestamp(row[end] / 1e6) for row, end in (
            (boots[min(boots)], "first_entry"), (boots[min(boots)], "last_entry")))
    except (ValueError, KeyError, TypeError):
        return " Its log was not read."
    if -1 not in boots:
        return f" This machine's log goes back to {_at(oldest)} and holds nothing of that run. {_SINCE_THEN}"
    errors = machine_state.errors_of(router, " of that run", " -b -1")
    if errors is None:
        return " Its log was not read."
    return (f" Its log ends on {_at(last)}." if cut_off else "") + f"\n{errors}\n{_SINCE_THEN}"


def _told(router, words: str) -> str | None:  # noqa: ANN001
    """How the last run ended, and where it is asked why, the errors of it."""
    read = starts.read("/")
    rows = [(row["kind"], datetime.fromisoformat(row["at"]).astimezone()) for row in read["readings"]]
    if read["status"] != "ok" or not rows or rows[0][0] != "start":
        return None
    (_start, begun), *before = rows
    if not before:
        return (f"This machine's record of its starts holds only this one, of {_at(begun)}: how a run before it ended is not known.")
    kind, at = before[0]
    if cut_off := kind == "start":
        told = ("The last time this machine went off it was not shut down in order: it crashed, lost its power or was switched off by "
                f"force. That run began on {_at(at)}, and this one on {_at(begun)}.")
        runs, ended_so = sum(kind == "start" for kind, _when in before), sum(
            one[0] == other[0] == "start" for one, other in zip(rows, before))
        if ended_so > 1:
            told += f" {ended_so} of the {runs} runs before this one on record ended so."
    else:
        told = (f"The last time this machine went off it was shut down in order, on {_at(at)}. It was started again on {_at(begun)} and "
                "has run since.")
    if not _WITH_ITS_LOG.search(words):
        return told + " Ask me for the errors of the last run to see what its log holds."
    return told + _log(router, cut_off)


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    words = asked.said(typed)
    if not (_WAS.search(words) and _OF_THE_MACHINE.search(words) and asked.subject(typed, _SUBJECTS)):
        return None
    told = asked.ran_nothing(router, "how this machine's last run ended") or _told(router, words)
    return told and asked.answered(router, turn, told, "earlier_run")
