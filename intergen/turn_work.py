# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The work a turn has under way: marked where it runs, read where the turn
is waited on.

A surface that bounds a turn by its own working time (the web panel's routing
deadline, web_server.SERVER_ROUTE_DEADLINE_S) charged the turn for a tool it
had already started. Measured on the 2B: a screenshot's picture check took
188 s inside the route, the 20 s deadline told the person the assistant had
stopped and asked them to try again, and the routing thread ran on, wrote the
screenshot's answer into the conversation and held the route lock against
the person's next turn. A tool under way is the person's request being
carried out, not the server stalling, and it is bounded by its own limits.

So each part of a tool's work is marked by the code that runs it: the
registry marks the tool's run, the model client marks the check of a picture
the tool produced, the router marks the synthesis that puts the tool's result
into words. A mark names the tool, when the tool's work began, when this part
began and the part's own limit: the longest it may run under the limits that
code enforces, or None when it sets none.

The surface that waits binds one TurnWork for its turn (bind), as the turn's
stop is bound (llm.bind_turn_stop), and reads it from its own thread; the
marks are written on the worker thread that runs the route, so they are kept
under a lock. The command line's opt-in bus methods bind the same marks;
plain desktop bus turns bind their own, without sending progress signals.
"""

from __future__ import annotations

import contextlib
import contextvars
import math
import threading
import time
from dataclasses import dataclass
from typing import Callable, Iterator

# The parts of a tool's work a mark can name.
RUN = "run"              # the tool itself
PICTURE = "picture"      # the check of a picture the tool produced
SYNTHESIS = "synthesis"  # the model putting the tool's result into words


@dataclass(frozen=True)
class WorkUnderWay:
    """One part of a tool's work under way on a turn."""

    tool: str
    part: str
    # time.monotonic() when the tool's work began: the outermost mark's start,
    # so a part nested in the run (the picture check) counts from the run.
    since: float
    # time.monotonic() when this part began; its own limit counts from here.
    started: float
    # This part's own limit in seconds; None when the code that runs it sets
    # none, and then nothing exempts it from the surface's own deadline.
    bound_s: float | None

    def elapsed_s(self, now: float | None = None) -> float:
        """Seconds since the tool's work began."""
        return (time.monotonic() if now is None else now) - self.since

    def past_its_bound(self, grace_s: float, now: float | None = None) -> bool:
        """Whether this part has run past its own limit by more than
        `grace_s`, the time the code that enforces the limit may take to
        answer once it fires. A part with no limit is never past it."""
        if self.bound_s is None:
            return False
        now = time.monotonic() if now is None else now
        return now - self.started > self.bound_s + grace_s


#: How long after the Stop a command that still runs may be force-stopped.
FORCE_STOP_AFTER_SECONDS = 3.0

#: What a person reads while a stopped command is on its way to its end: why nothing
#: cuts it when nothing may (WindDown.kept), and where their second press stands.
KEPT_WORDS = {
    "package": ("A package is being written. It is finished first, so the system is "
                "not left half-changed."),
    "unread": ("What this command writes could not be read from it, so it was told to "
               "end and is not cut off."),
}
TOLD_TO_END_WORDS = "The command was told to end."
FORCE_OFFERED_WORDS = "The command is still running. Force stop ends it at once."
FORCED_WORDS = "Force stop was pressed. The command is being cut off."
FORCE_NOT_HANDED_ON_WORDS = ("Force stop could not reach the command, so it still runs. The "
                             "system ends it 90 seconds after Stop.")


class WindDown:
    """A stopped command on its way to its end, for the surface that shows it.

    The closer that ends the command writes it (tool_process.wind_down): when the
    command was told to end, and why nothing cuts it when nothing may (`kept`). A
    Force stop is offered once FORCE_STOP_AFTER_SECONDS have passed and the manager
    says the command still runs, never for a kept one; the person's second press is
    taken only once it was offered, so a double press of Stop is one Stop.
    `not_handed_on` says that the press was taken and could not be handed on."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._forced = threading.Event()
        self.since: float | None = None  # time.monotonic() when it was told to end
        self.kept = ""
        self.offered = False
        self.not_handed_on = False

    def begin(self, kept: str = "") -> None:
        with self._lock:
            if self.since is None:
                self.since = time.monotonic()
            self.kept = kept

    def look(self, still_runs: Callable[[], bool | None]) -> None:
        """Offer Force stop when it is due; `still_runs` asks the manager."""
        with self._lock:
            due = (self.since is not None and not self.kept and not self.offered
                   and time.monotonic() - self.since >= FORCE_STOP_AFTER_SECONDS)
        if due and still_runs():
            with self._lock:
                self.offered = True

    def force(self) -> bool:
        """The person's second press: True when it was offered and is taken."""
        with self._lock:
            if not self.offered:
                return False
        self._forced.set()
        return True

    def forced(self) -> bool:
        return self._forced.is_set()

    def shown(self) -> dict | None:
        """What a surface shows of it, None while no command is on its way to its end:
        whether the second press would be taken now, and the words beside it."""
        with self._lock:
            if self.since is None:
                return None
            force_stop = self.offered and not self.forced()
            words = (KEPT_WORDS.get(self.kept)
                     or (FORCE_NOT_HANDED_ON_WORDS if self.not_handed_on else
                         FORCED_WORDS if self.forced() else
                         FORCE_OFFERED_WORDS if force_stop else TOLD_TO_END_WORDS))
            return {"force_stop": force_stop, "text": words}


class TurnWork:
    """The marks of one turn's work under way, innermost last."""

    def __init__(self, on_change: Callable[[], None] | None = None) -> None:
        self._lock = threading.Lock()
        self._marks: list[WorkUnderWay] = []
        self._accounted_at = time.monotonic()
        self._bounded_s = 0.0
        self._on_change = on_change
        self._wait_stop = None
        self._wait_budget = None
        self._wait_grace_s = 15.0
        self._owned_waits = 0
        self._closing_wait = False
        self._expired_wait_mark: WorkUnderWay | None = None
        self.wait_text = ""
        #: The turn's stopped command, once one is told to end (turn_wait.run).
        self.wind = WindDown()

    def configure_waits(self, stop, budget: "TurnBudget", grace_s: float = 15.0) -> None:
        """Bind the owner's existing cancellation and working-time budget."""
        self._wait_stop = stop
        self._wait_budget = budget
        self._wait_grace_s = grace_s

    def wait_remaining(self) -> float | None:
        """The current part's bound plus grace, otherwise working time left."""
        if self._wait_budget is None:
            return None
        mark = self.current()
        if (mark is not None and mark.bound_s is not None
                and math.isfinite(mark.bound_s) and mark.bound_s >= 0):
            return max(0.0, mark.started + mark.bound_s + self._wait_grace_s
                       - time.monotonic())
        remaining = self._wait_budget.read()[0]
        route_budget = _WAIT_BUDGET.get()
        if route_budget is not None:
            remaining = min(remaining, route_budget.read()[0])
        return remaining

    def wait_started(self) -> None:
        with self._lock:
            self._owned_waits += 1

    def wait_finished(self) -> None:
        with self._lock:
            self._owned_waits -= 1

    def close_wait(self, text: str = "", reason: str = "timeout", *,
                   expired_mark: WorkUnderWay | None = None) -> None:
        """Called by the owner before unwinding its ordinary cleanup path."""
        with self._lock:
            self._closing_wait = True
            if self._expired_wait_mark is None:
                self._expired_wait_mark = expired_mark
            if text and not self.wait_text:
                self.wait_text = text
        stop = self._wait_stop
        if stop is not None and not stop.is_set():
            stop.cancel(reason)

    def expired_wait_mark(self) -> WorkUnderWay | None:
        """Keep the owner's expired part available after its marks unwind."""
        with self._lock:
            return self._expired_wait_mark

    def owns_wait_closure(self) -> bool:
        """The surface waits for this owner's unwind before its terminal reply."""
        with self._lock:
            return bool(self._owned_waits or self._closing_wait)

    def _account(self, now: float) -> None:
        """Count each interval once, against the innermost part's limit."""
        mark = self._marks[-1] if self._marks else None
        if (mark is not None and mark.bound_s is not None
                and math.isfinite(mark.bound_s) and mark.bound_s >= 0):
            end = min(now, mark.started + mark.bound_s)
            self._bounded_s += max(0.0, end - self._accounted_at)
        self._accounted_at = now

    def snapshot(self) -> tuple[WorkUnderWay | None, float, float]:
        """The current part, cumulative bounded seconds, and reading time.

        Entry and exit account for short parts between progress updates too.
        Nested parts count only once; an unbounded part grants no extension.
        """
        with self._lock:
            now = time.monotonic()
            self._account(now)
            return (self._marks[-1] if self._marks else None,
                    self._bounded_s, now)

    def current(self) -> WorkUnderWay | None:
        """The innermost part under way, or None when nothing is."""
        with self._lock:
            return self._marks[-1] if self._marks else None

    def _enter(self, tool: str | None, part: str,
               bound_s: float | None) -> WorkUnderWay:
        with self._lock:
            now = time.monotonic()
            self._account(now)
            outer = self._marks[0] if self._marks else None
            mark = WorkUnderWay(
                tool=tool or (outer.tool if outer is not None else ""),
                part=part,
                since=outer.since if outer is not None else now,
                started=now,
                bound_s=None if bound_s is None else float(bound_s))
            self._marks.append(mark)
        if self._on_change is not None:
            self._on_change()
        return mark

    def _leave(self, mark: WorkUnderWay) -> None:
        with self._lock:
            self._account(time.monotonic())
            # By identity: two parts begun in the same instant compare equal.
            self._marks = [m for m in self._marks if m is not mark]
        if self._on_change is not None:
            self._on_change()


_TURN_WORK: "contextvars.ContextVar[TurnWork | None]" = contextvars.ContextVar(
    "intergen_turn_work", default=None)
_WAIT_BUDGET: "contextvars.ContextVar[TurnBudget | None]" = contextvars.ContextVar(
    "intergen_wait_budget", default=None)


def bind_wait_budget(budget: "TurnBudget") -> contextvars.Token:
    """Add the route budget to the route owner's copied context only."""
    return _WAIT_BUDGET.set(budget)


def bind(work: TurnWork) -> contextvars.Token:
    """Bind `work` as the current turn's, for every call this context makes
    (a worker thread sees it through glass.bind_context's copy)."""
    return _TURN_WORK.set(work)


def unbind(token: contextvars.Token) -> None:
    _TURN_WORK.reset(token)


def current() -> TurnWork | None:
    """The marks already bound by the surface serving this turn."""
    return _TURN_WORK.get()


class TurnBudget:
    """A turn's working time, excluding only its recorded bounded work.

    A caller may inherit marks from a progress-reporting surface. Take a
    baseline so earlier work is never credited to a new budget. TurnWork
    accounts for nested and completed parts and caps each at its own bound.
    """

    def __init__(self, work: TurnWork, seconds: float) -> None:
        self.work = work
        self.seconds = seconds
        _, self._bounded_at_start, self._started = work.snapshot()

    def read(self) -> tuple[float, float]:
        """Return time left and when the deadline should check it again.

        While bounded work runs, a short check notices its completion without
        replacing a progress callback. Outside that work the remaining time
        is the next deadline. The caller owns scheduling and cancellation.
        """
        mark, bounded, now = self.work.snapshot()
        charged = now - self._started - (bounded - self._bounded_at_start)
        remaining = max(0.0, self.seconds - charged)
        if remaining == 0:
            return 0.0, 0.0
        inside_bound = (mark is not None and mark.bound_s is not None
                        and math.isfinite(mark.bound_s) and mark.bound_s >= 0
                        and now < mark.started + mark.bound_s)
        return remaining, 0.05 if inside_bound else remaining


@contextlib.contextmanager
def under_way(tool: str | None, bound_s: float | None,
              part: str = RUN) -> Iterator[WorkUnderWay | None]:
    """Mark `part` of `tool`'s work under way for the block, on the turn's
    TurnWork when one is bound. `tool` None names the tool of the mark the
    block runs inside (the picture check inside the run that took it)."""
    work = _TURN_WORK.get()
    if work is None:
        yield None
        return
    mark = work._enter(tool, part, bound_s)
    try:
        yield mark
    finally:
        work._leave(mark)
