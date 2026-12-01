# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A TERM stops a transaction between packages, never inside a package's write.

A package half written is damage: some of its files on disk, its record
missing or stale, its hooks not run. So while a transaction's loop runs
(packages), a TERM that lands inside a package's write (writing, begin_write:
from the old version's removal to the new version's install returning) is
held, and the transaction stops at the next point between packages, with
that package whole. A TERM anywhere else in the loop, a download among them,
stops it where it lands: Stopped is raised there, and what is on disk is
whole packages and at most a partial download, which is kept to be resumed
and never installed.

Stopped is a BaseException, so no handler of an ordinary error inside the
loop turns it into a failure; pkm's main says what was done and what was not
(report): a sentence for the person and, last, one line for a caller.

For the whole of a command that changes the system (command()), a TERM is
never its default, which would end the command where it landed and say
nothing: outside a transaction's loop it is held, the loop's first point then
stops the transaction before its first package, and a command that reaches
no further point runs to its end. An index refresh is such a loop over the
repositories it reads: a TERM in an index download stops it at once, and one
in the replacement of the cached index is held until that is whole.
"""

from __future__ import annotations

import contextlib
import json
import os
import signal

#: The exit status of a transaction a TERM stopped (EX_TEMPFAIL: it may be
#: run again; what it had done stays done).
STOPPED_EXIT = 75

#: The prefix of the last line a stopped transaction prints, for its caller.
STOPPED_PREFIX = "pkm stopped: "

#: Set in the environment of the pkm that a self-upgrade re-executes when a
#: TERM was held as it did (hand_on): the new pkm stops at its first point.
_HANDED_ON_ENV = "PKM_STOP_HELD"


class Stopped(BaseException):
    """A TERM stopped the transaction at a point between packages.

    `finished` names the package whose write the TERM came in, which was then
    finished; None when the TERM came between packages or in a download."""

    def __init__(self, finished: str | None = None):
        super().__init__("the transaction was stopped by a TERM")
        self.finished = finished


class _State:
    in_command = False
    active = False
    requested = False
    writing: str | None = None
    finished: str | None = None
    verb = ""
    planned: list = []
    done: list = []


_state = _State()


def _on_term(signum, frame):
    _state.requested = True
    if _state.writing is not None:
        _state.finished = _state.writing
    elif _state.active:
        raise Stopped(_state.finished)


@contextlib.contextmanager
def command():
    """The run of a command that changes the system: a TERM is held as above
    from its start to its end, never its default."""
    previous = signal.signal(signal.SIGTERM, _on_term)
    _state.in_command = True
    _state.requested = False
    _state.writing = _state.finished = None
    try:
        yield
    finally:
        _state.in_command = False
        signal.signal(signal.SIGTERM, previous)


def check() -> None:
    """A point between packages: a TERM already held stops the transaction."""
    if _state.active and _state.requested and _state.writing is None:
        raise Stopped(_state.finished)


def begin_write(name: str) -> None:
    """A package's write begins: a TERM is held until the next point between
    packages in packages(), or until writing()'s block ends."""
    _state.writing = name


def end_write() -> None:
    _state.writing = None


@contextlib.contextmanager
def writing(name: str):
    """One package's write as one block, a TERM held across it. The block ends
    without stopping: the next point between packages does that, after the
    caller has recorded what the block did (done)."""
    begin_write(name)
    try:
        yield
    finally:
        end_write()


def done(name: str, verb: str | None = None) -> None:
    """Record a package the transaction has finished, for report: by the
    transaction's own verb, or another (a new dependency an upgrade installs)."""
    _state.done.append((name, verb or _state.verb))


def hand_on(env: dict) -> None:
    """Carry a held TERM into the environment of a pkm about to be executed."""
    if _state.active and _state.requested:
        env[_HANDED_ON_ENV] = "1"


def packages(items, *, verb: str, name=lambda item: item):
    """A transaction's packages, a TERM handled as above while they run, with a
    point between packages before each one and after the last. `verb` is what
    the transaction does to each ("installed", "upgraded", "removed")."""
    items = list(items)
    previous = signal.signal(signal.SIGTERM, _on_term)
    _state.active = True
    # A TERM held since the command began (command()) stops the loop at its
    # first point, as one carried across pkm's own re-exec does.
    handed_on = os.environ.pop(_HANDED_ON_ENV, "") == "1"
    _state.requested = (_state.requested and _state.in_command) or handed_on
    _state.writing = _state.finished = None
    _state.verb, _state.planned, _state.done = verb, [name(i) for i in items], []
    try:
        for item in items:
            end_write()
            check()
            yield item
        end_write()
        check()
    finally:
        _state.active = False
        _state.writing = None
        signal.signal(signal.SIGTERM, previous)


def report(stopped: Stopped) -> int:
    """Say what the stopped transaction did and did not do, the facts only, and
    return its exit status."""
    verb = _state.verb or "done"
    by_verb: dict[str, list[str]] = {}
    for name, its_verb in _state.done:
        if name not in by_verb.setdefault(its_verb, []):
            by_verb[its_verb].append(name)
    finished_names = by_verb.pop(verb, [])
    not_done = [n for n in _state.planned if n not in finished_names]
    words = "Stopped."
    if stopped.finished:
        words += (f" {stopped.finished} was being written when the stop came, "
                  f"and was finished.")
    words += (f" {verb.capitalize()}: {', '.join(finished_names)}." if finished_names
              else f" Nothing was {verb}.")
    for other, names in by_verb.items():
        words += f" {other.capitalize()}: {', '.join(names)}."
    if not_done:
        words += f" Not {verb}: {', '.join(not_done)}."
    print(words, flush=True)
    print(STOPPED_PREFIX + json.dumps({"verb": verb, "done": finished_names,
                                       "also": by_verb, "not_done": not_done,
                                       "finished": stopped.finished},
                                      sort_keys=True), flush=True)
    return STOPPED_EXIT
