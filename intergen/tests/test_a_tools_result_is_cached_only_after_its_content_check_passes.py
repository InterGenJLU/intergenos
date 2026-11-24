# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A tool's result is cached only after its content check passes.

The registry's read cache (intergen.tool_cache) serves a repeated read without
running the tool again. A result from a tool whose output comes from outside
meets the ingress content check before it is handed on, and a served copy is
checked again, from the bytes the tool returned, before anything is handed on.

The cache is written only once the read has passed its checks: allowed outright
by the content check where it applies, not withheld, still a success. A read the
check refused, flagged, or could not finish inside the turn's bound leaves
nothing cached, and so does a read that a write finished during, since its words
may predate the write.

The cells drive the registry's own dispatch with the real scanner policy: the
always-on rules floor, then a deep check whose answer each cell sets (allow,
flag, refuse, or a wait only the turn's bound ends), under a turn bound as the
surfaces bind it.
"""

from __future__ import annotations

import contextlib
import dataclasses
import threading

import pytest

from intergen import turn_wait, turn_work
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.scanner import ScanDisposition, Scanner, ScanVerdict
from intergen.interfaces.types import ToolCall, ToolResult
from intergen.llm import TurnStop, bind_turn_stop, unbind_turn_stop
from intergen.scanner.policy import ScanDepth, ScannerPolicy
from intergen.tool_registry import CallOrigin, ToolRegistry
from intergen.tools.manage_services import ManageServicesTool
from intergen.tools.read_file import ReadFileTool
from intergen.tools.run_command import RunCommandTool

GRACE_S = 0.01
ENDS_AFTER_S = 0.2   # the working time of a turn whose bound ends the check's wait
TURN_S = 5.0         # the working time of a turn whose check answers
HOLD_S = 3.0         # the longest the deep check's wait holds if no bound ends it
CONTENT = "the file's own words, which the conversation never holds unchecked"


@contextlib.contextmanager
def a_turn(seconds):
    """A turn bound as the surfaces bind it: its stop and its working time."""
    stop = TurnStop()
    work = turn_work.TurnWork()
    work.configure_waits(stop, turn_work.TurnBudget(work, seconds), GRACE_S)
    wt, st = turn_work.bind(work), bind_turn_stop(stop)
    try:
        yield stop
    finally:
        stop.set()
        unbind_turn_stop(st)
        turn_work.unbind(wt)


class _DeepCheck(Scanner):
    """The deep check, its answer set by the cell: "allow", "flag", "refuse", or
    "end" (a wait only the turn's bound ends, as the model server's reply is
    waited on). `during`, when set, runs before it answers."""

    def __init__(self):
        self.answer = "allow"
        self.seen: list[str] = []
        self.unended = 0
        self.during = None
        self._never = threading.Event()

    @property
    def name(self) -> str:
        return "deep-check-stand-in"

    @property
    def is_local(self) -> bool:
        return True

    def scan(self, content, ctx):
        self.seen.append(content)
        if self.during is not None:
            self.during()
        if self.answer == "end":
            turn_wait.wait_event(self._never, HOLD_S, label="the deep content check")
            self.unended += 1  # the bound did not end the wait: refuse, and the cell fails on it
            return ScanVerdict(ScanDisposition.BLOCK, reason="the wait was not ended",
                               scanner=self.name)
        if self.answer == "refuse":
            return ScanVerdict(ScanDisposition.BLOCK, reason="the stand-in refuses it",
                               score=1.0, scanner=self.name, categories=["stand-in"])
        if self.answer == "flag":
            return ScanVerdict(ScanDisposition.FLAG, reason="the stand-in flags it",
                               score=0.5, scanner=self.name, categories=["stand-in"])
        return ScanVerdict.allow(self.name)


class _CountedRead(ReadFileTool):
    """read_file, its reads counted and its words fixed: a served copy is told
    from a fresh read by the count. `during`, when set, runs inside the read."""

    def __init__(self):
        self.runs = 0
        self.during = None

    def run_bound_s(self, arguments):
        return None

    def execute(self, arguments):
        self.runs += 1
        if self.during is not None:
            self.during()
        return ToolResult(call_id="", name="read_file", content=CONTENT, success=True)


class _ServiceStatus(ManageServicesTool):
    """manage_services, a cached read whose output no content check is for."""

    def __init__(self):
        self.runs = 0

    def run_bound_s(self, arguments):
        return None

    def execute(self, arguments):
        self.runs += 1
        return ToolResult(call_id="", name="manage_services", content="active (running)",
                          success=True)


class _Write(RunCommandTool):
    """run_command, a call whose success flushes the cached file reads; the
    command is never run."""

    def __init__(self):
        self.runs = 0

    def run_bound_s(self, arguments):
        return None

    def execute(self, arguments):
        self.runs += 1
        return ToolResult(call_id="", name="run_command", content="done", success=True)


def _registry():
    check = _DeepCheck()
    tool = _CountedRead()
    registry = ToolRegistry(scanner_policy=ScannerPolicy(deep_scanner=check,
                                                         default_depth=ScanDepth.DEEP))
    registry.register(tool)
    return registry, tool, check


def _ask(registry, tmp_path, call_id, review=None):
    call = ToolCall(name="read_file", arguments={"path": str(tmp_path / "notes.txt")},
                    call_id=call_id, source_of_request=Provenance.USER_DIRECT)
    return registry.execute(call, origin=CallOrigin.CODE, review_callback=review)


def _ended(registry, tmp_path, call_id):
    """One ask on a turn whose bound ends the deep check's wait: the turn ends,
    and what ended it is returned."""
    with a_turn(ENDS_AFTER_S), pytest.raises(turn_wait.WaitEnded) as ended:
        _ask(registry, tmp_path, call_id)
    return ended.value


def _holds(result: ToolResult) -> list[str]:
    """Every field of what is handed on that carries the tool's words."""
    return [f.name for f in dataclasses.fields(result)
            if isinstance(getattr(result, f.name), str) and CONTENT in getattr(result, f.name)]


def _a_write_finishes(registry):
    """A write dispatched through the same registry on another thread, outside
    this turn, and finished before the read goes on."""
    done = []

    def write():
        call = ToolCall(name="run_command", arguments={"command": "true"}, call_id="write",
                        source_of_request=Provenance.USER_DIRECT)
        done.append(registry.execute(call, origin=CallOrigin.CODE))

    writer = threading.Thread(target=write)
    writer.start()
    writer.join(HOLD_S)
    assert done and done[0].success, f"the write did not finish: {done}"


@pytest.mark.parametrize("second", ["refuse", "end"])
def test_a_read_whose_check_ended_is_never_handed_on_unchecked_when_asked_again(second, tmp_path):
    """The bound ends the first ask's check; the same read is asked again while
    the check refuses it (its verdict, or its wait ended again). Whatever serves
    the second ask, the check sees the words before anything is handed on, and
    nothing handed on holds them."""
    registry, tool, check = _registry()
    check.answer = "end"
    first = _ended(registry, tmp_path, "first")
    assert CONTENT not in first.text, first.text
    assert check.unended == 0 and check.seen == [CONTENT]
    check.answer = second
    if second == "end":
        again = _ended(registry, tmp_path, "second")
        assert CONTENT not in again.text, again.text
    else:
        with a_turn(TURN_S):
            result = _ask(registry, tmp_path, "second")
        assert result.content_withheld is True, result
        assert _holds(result) == [], _holds(result)
    assert check.unended == 0
    assert check.seen == [CONTENT, CONTENT], "the second ask was handed on without a check"
    # What served the second ask, recorded for the reader: a fresh read or a cached copy.
    print(f"second ask ({second}): tool runs {tool.runs}, cache hits {registry._cache.hits}")


def test_a_read_its_check_allows_is_cached_once_and_checked_on_every_ask(tmp_path):
    """Allowed, the read is cached: the second ask is served without reading
    again, and its copy meets the check before it is handed on."""
    registry, tool, check = _registry()
    with a_turn(TURN_S):
        first = _ask(registry, tmp_path, "first")
        second = _ask(registry, tmp_path, "second")
    assert tool.runs == 1, "the second ask read again: the allowed read was not cached"
    assert check.seen == [CONTENT, CONTENT], "a cached copy was handed on without a check"
    for result, call_id in ((first, "first"), (second, "second")):
        assert result.success and not result.content_withheld, result
        assert CONTENT in result.content and result.call_id == call_id, result


REFUSALS = {
    "refused": ("refuse", None),
    "flagged, no review surface": ("flag", None),
    "flagged, the person denied it": ("flag", lambda call, decision: "deny"),
}


@pytest.mark.parametrize("refusal", sorted(REFUSALS))
def test_a_read_its_check_refused_is_not_cached(refusal, tmp_path):
    """Refused or flagged and not admitted, the read is withheld and not cached:
    the next ask reads again, and what it reads is checked on its own."""
    answer, review = REFUSALS[refusal]
    registry, tool, check = _registry()
    check.answer = answer
    with a_turn(TURN_S):
        refused = _ask(registry, tmp_path, "first", review=review)
    assert refused.content_withheld is True and _holds(refused) == [], refused
    check.answer = "allow"
    with a_turn(TURN_S):
        second = _ask(registry, tmp_path, "second")
    assert tool.runs == 2, "the refused read was served from the cache"
    assert check.seen == [CONTENT, CONTENT]
    assert CONTENT in second.content and not second.content_withheld, second


def test_a_read_whose_check_the_turns_bound_ended_is_not_cached(tmp_path):
    """The bound ends the check: the turn ends, nothing is handed on, and the
    read is not cached; the next ask reads again and is checked."""
    registry, tool, check = _registry()
    check.answer = "end"
    ended = _ended(registry, tmp_path, "first")
    assert CONTENT not in ended.text, ended.text
    check.answer = "allow"
    with a_turn(TURN_S):
        second = _ask(registry, tmp_path, "second")
    assert check.unended == 0
    assert tool.runs == 2, "the read whose check was ended was served from the cache"
    assert check.seen == [CONTENT, CONTENT]
    assert CONTENT in second.content and not second.content_withheld, second


def test_a_read_the_person_admitted_past_a_flag_is_not_cached(tmp_path):
    """A flagged read the person admits is handed on, and not cached: only a
    read the check allows outright is. The next ask reads again and is checked
    again."""
    registry, tool, check = _registry()
    check.answer = "flag"
    admit = lambda call, decision: "allow_once"  # noqa: E731
    with a_turn(TURN_S):
        admitted = _ask(registry, tmp_path, "first", review=admit)
        again = _ask(registry, tmp_path, "second", review=admit)
    for result in (admitted, again):
        assert CONTENT in result.content and not result.content_withheld, result
    assert tool.runs == 2, "a flagged read was cached"
    assert check.seen == [CONTENT, CONTENT]


@pytest.mark.parametrize("when", ["while the read ran", "while the read was checked"])
def test_a_read_a_write_finished_during_is_not_cached(when, tmp_path):
    """A write that flushes cached file reads finishes while a read is under
    way: the read is handed on as checked, and not cached, since its words may
    predate the write. The next ask reads again."""
    registry, tool, check = _registry()
    writer = _Write()
    registry.register(writer)
    if when == "while the read ran":
        tool.during = lambda: _a_write_finishes(registry)
    else:
        check.during = lambda: _a_write_finishes(registry)
    first = _ask(registry, tmp_path, "first")
    assert writer.runs == 1
    assert CONTENT in first.content and not first.content_withheld, first
    tool.during = check.during = None
    second = _ask(registry, tmp_path, "second")
    assert tool.runs == 2, "the read a write overtook was served from the cache"
    assert CONTENT in second.content, second


def test_a_read_no_content_check_is_for_is_still_cached(tmp_path):
    """A cached read whose output no content check is for (a service's state)
    is cached as before: the second ask is served without reading again."""
    registry, _, check = _registry()
    status = _ServiceStatus()
    registry.register(status)
    results = []
    for call_id in ("first", "second"):
        call = ToolCall(name="manage_services", arguments={"action": "status", "service": "sshd"},
                        call_id=call_id, source_of_request=Provenance.USER_DIRECT)
        results.append(registry.execute(call, origin=CallOrigin.CODE))
    for result in results:
        assert result.success and result.content == "active (running)", result
    assert check.seen == [], "the content check was asked about a service's state"
    assert status.runs == 1, "the second ask read again: the read was not cached"
