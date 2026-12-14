# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Lower blocking operations return through an owner-claimed result slot.

The worker receives an operation and its extracted values, without a copied
application context: its fresh context holds the action it runs
(http_deadline.StartedAction), which carries the turn's stop as its is_set,
plus row attribution for glass that grants no turn authority.
Cancellation unwinds the owner and never terminates a Python thread; before it
unwinds, the owner closes the action (its sockets shut, every process it
handed over stopped, every further outward request refused) and waits a
bounded time for its worker, so the reply says what the action did. The fixed limit includes workers still running after
abandonment.
"""

from __future__ import annotations

import logging
import subprocess
import threading
import time
import urllib.error
import urllib.request
from typing import Callable, NamedTuple

from intergen import glass, http_deadline, turn_work

MAX_WORKERS = 4
_POLL_S = 0.01
#: How long a turn's owner waits, once it has closed an action the turn
#: started, for that action's worker to end, so the reply can say whether it
#: did. An action stopped at an outward request ends as its socket is shut; an
#: action doing other work may not end in this time, and the reply says so.
ACTION_SETTLE_S = 2.0
#: How often an owner that waits for its closed action's worker looks at the work
#: that action left elsewhere (run's look).
LOOK_S = 0.25
_capacity = threading.BoundedSemaphore(MAX_WORKERS)
_workers_lock = threading.Lock()
_workers = set()
_EMPTY = object()
logger = logging.getLogger(__name__)


class WaitEnded(BaseException):
    """Internal cancellation handled only by the surface owning the turn.

Ordinary operation-error fallbacks must not turn an expired wait into a new
operation. Like task cancellation, this crosses their Exception handlers.
"""

    def __init__(self, label: str, *, may_complete: bool = False,
                 capacity: bool = False, timed_out: bool = False,
                 bound_s: float | None = None,
                 stopped_with_it: str | None = None):
        self.label = label
        self.capacity = capacity
        self.timed_out = timed_out
        self.bound_s = bound_s
        self.tool_results = ()
        # What an action the turn had started did, set by its owner (run)
        # before this is raised: None for a wait that started no action.
        self.action_report: ActionReport | None = None
        self.text = (f"{label} was not started: earlier operations are still finishing."
                     if capacity else
                     f"{label} did not finish within its own limit of {bound_s:g} seconds, so this request stopped waiting."
                     if timed_out and bound_s is not None else
                     f"{label} did not finish within this request's time limit, so this request stopped waiting."
                     if timed_out else f"{label} did not finish before this request was stopped.")
        # Work the stop itself ends says what became of it, in its owner's
        # words (stopped_with_it).
        if stopped_with_it and not capacity:
            self.text += f" {stopped_with_it}"
        elif may_complete and not capacity:
            self.text += " It may still complete; it has not been attempted again."
        self.text += " Any late result will be discarded."
        super().__init__(self.text)


# What a person reads when the turn's time limit ends a wait: the sentence the
# web panel says when its own routing deadline passes. The text a WaitEnded
# carries names the operation waited on; it goes to the log, not to the person.
TIME_LIMIT_WORDS = ("That one is taking me longer to work out than it should. "
                    "I've stopped rather than leave you waiting with nothing — "
                    "please try asking again.")


#: What a person reads when they stop a message that was still waiting its turn.
STOPPED_IN_THE_QUEUE = ("Stopped at your request. It was waiting behind another request, "
                        "so nothing had begun.")


def queue_stop_words(stop) -> str:
    """The words of a turn that ended in the queue: the person's stop, or its time."""
    return STOPPED_IN_THE_QUEUE if stop.reason == "stopped-by-user" else stop.text


def reply_words(ended: WaitEnded, stop_text: str) -> str:
    """The words a person reads for a wait that ended their turn.

    A wait the turn's time limit ended reads TIME_LIMIT_WORDS; a wait the
    person's own stop ended reads that stop's words, `stop_text`. A part past
    its own limit and a full cap keep the wait's text, and an ending that
    carries words of its own (a content check's refusal, ScanEnded in
    intergen.scanner.policy) keeps those. A wait on an action the turn had
    started reads what that action did (action_words)."""
    if type(ended) is not WaitEnded or ended.capacity:
        return ended.text
    if ended.action_report is not None:
        return action_words(ended)
    if ended.timed_out:
        return TIME_LIMIT_WORDS if ended.bound_s is None else ended.text
    return stop_text or ended.text


class ActionReport(NamedTuple):
    """What an action the turn had started did once the turn's ending reached it.

    `state` is "stopped" when an outward request of the action was refused or
    its socket shut, or a process it handed over was stopped and seen to end
    (http_deadline.StartedAction.hand_over), and its worker then ended within
    ACTION_SETTLE_S; "finished" when an in-process action's worker ended
    within that time with nothing refused or shut and no process of its still
    running; "running" otherwise, which includes a handed-over process not
    seen to end and an action ended through its owner's close callback (a
    process killed), whose own end this side cannot see. `detail`, when an
    action's own answer was read (run's judge), or when a process it handed
    over said what became of it, is that sentence in place of the state's."""

    contacted: tuple[str, ...]  # each host a connection was made to, in order
    state: str
    detail: str = ""


def _names(hosts: tuple[str, ...]) -> str:
    return hosts[0] if len(hosts) == 1 else ", ".join(hosts[:-1]) + " and " + hosts[-1]


def action_words(ended: WaitEnded) -> str:
    """How the turn ended; whether the action was stopped, had finished, or was
    still running when the reply was sent; and what it had already contacted.
    Never that it stopped or finished when it did not."""
    report = ended.action_report
    if ended.timed_out and ended.bound_s is not None:
        opening = (f"{ended.label} went past its own limit of {ended.bound_s:g} seconds, "
                   "so this request stopped.")
    elif ended.timed_out:
        opening = "This request reached its time limit."
    else:
        opening = "Stopped at your request."
    if report.detail:
        state = " " + report.detail
    elif report.state == "stopped":
        state = " The action that was running was stopped, and nothing more was sent from it."
    elif report.state == "finished":
        state = " The action that was running finished before it could be stopped."
    else:
        state = (" The action that was running had not been seen to end when this "
                 "reply was sent and may still complete; it has not been attempted again.")
    sent = (" Before the stop it had already contacted " + _names(report.contacted) + "."
            if report.contacted else "")
    return opening + state + sent


class ResultSlot:
    """Exactly one result is claimed or discarded, under one lock."""

    def __init__(self, label: str):
        self._lock = threading.Lock()
        self.ready = threading.Event()
        self._result = _EMPTY
        self._error = None
        self._abandoned = False
        self._settled = False
        self._label = label
        self._turn_id = glass.current_turn_id()

    def _discard(self) -> None:
        # The sole late-result path handles errors and values. Its payload is
        # dropped before tracing and is never written to that trace.
        self._result = _EMPTY
        self._error = None
        self._settled = True

    def _trace_discard(self) -> None:
        glass.emit("work", "late_result_discarded",
                   detail={"operation": self._label}, turn_id=self._turn_id)

    def finish(self, value=_EMPTY, error=None) -> None:
        with self._lock:
            self._result, self._error = value, error
            discarded = self._abandoned
            if discarded:
                self._discard()
            self.ready.set()
        if discarded:
            self._trace_discard()

    def abandon(self) -> None:
        with self._lock:
            self._abandoned = True
            discarded = self.ready.is_set() and not self._settled
            if discarded:
                self._discard()
        if discarded:
            self._trace_discard()

    def peek(self):
        """The worker's value for the owner's settle to judge before it abandons
        the slot; None when there is no value (none yet, or an error)."""
        with self._lock:
            if (self._abandoned or self._settled or not self.ready.is_set()
                    or self._error is not None or self._result is _EMPTY):
                return None
            return self._result

    def claim(self):
        with self._lock:
            if self._abandoned or self._settled or not self.ready.is_set():
                raise RuntimeError("result slot is not claimable")
            self._settled = True
            value, error = self._result, self._error
            self._result, self._error = _EMPTY, None
        if error is not None:
            raise error
        return value


def worker_counts() -> dict[str, int]:
    """A conservative cap counts all live workers, including abandoned ones."""
    with _workers_lock:
        return {"active": len(_workers),
                "abandoned": sum(slot._abandoned for slot in _workers),
                "limit": MAX_WORKERS}


def configured() -> bool:
    work = turn_work.current()
    return work is not None and work.wait_remaining() is not None


def _check(work: turn_work.TurnWork, label: str, may_complete: bool,
           settle: Callable[["WaitEnded"], None] | None = None,
           stopped_with_it: str | None = None) -> None:
    remaining = work.wait_remaining()
    if work._wait_stop.is_set() or remaining is not None and remaining <= 0:
        mark = work.current()
        bound_s = (mark.bound_s if mark is not None
                   and mark.past_its_bound(work._wait_grace_s) else None)
        ended = WaitEnded(label, may_complete=may_complete,
                          bound_s=bound_s, stopped_with_it=stopped_with_it,
                          timed_out=(remaining is not None and remaining <= 0
                                     or getattr(work._wait_stop, "reason", "") == "timeout"))
        # The wait's own text goes to the log; the turn keeps the person's.
        if ended.timed_out:
            logger.warning("%s", ended.text)
        else:
            logger.info("%s", ended.text)
        if settle is not None:
            # The owner ends the action it started before the words are set.
            settle(ended)
        work.close_wait(reply_words(ended, getattr(work._wait_stop, "text", "")),
                        expired_mark=mark if bound_s is not None else None)
        raise ended


def check(label: str) -> None:
    work = turn_work.current()
    if work is not None and work.wait_remaining() is not None:
        _check(work, label, False)


def wait_event(event: threading.Event, timeout: float, *, label: str) -> bool:
    """Readiness stays with its owner and checks cancellation between waits."""
    if not configured():
        return event.wait(timeout=timeout)
    end = time.monotonic() + max(0.0, timeout)
    while True:
        check(label)
        if event.is_set():
            return True
        remaining = end - time.monotonic()
        if remaining <= 0:
            return False
        event.wait(min(_POLL_S, remaining))


def _ended_within(ready: threading.Event, seconds: float,
                  look: Callable[[], None] | None) -> bool:
    """Wait for a closed action's worker, calling `look` while it is waited for. A
    look that fails is logged and ends nothing."""
    if look is None:
        return ready.wait(seconds)
    end = time.monotonic() + seconds
    while True:
        try:
            look()
        except Exception:  # noqa: BLE001 — the wait is the floor
            logger.exception("the work a stopped action left could not be looked at")
        if ready.wait(max(0.0, min(LOOK_S, end - time.monotonic()))):
            return True
        if time.monotonic() >= end:
            return False


def run(operation: Callable, *args, label: str, may_complete: bool = False,
        close: Callable[[], None] | None = None,
        judge: Callable[[object], tuple[str, str] | None] | None = None,
        settle_s: float | Callable[[], float] = ACTION_SETTLE_S,
        look: Callable[[], None] | None = None,
        stopped_with_it: str | None = None, **kwargs):
    """Wait on a value-only operation; every consumer of its value stays here.

    `judge`, for an action that answers its own Stop, reads the worker's value
    once the turn has ended (None when the worker had not ended within
    `settle_s` or raised) and returns the action's (state, detail), or None
    for the state this side can see. `look` is called every LOOK_S while the
    worker is waited for then."""
    work = turn_work.current()
    if work is None or work.wait_remaining() is None:
        return operation(*args, **kwargs)
    _check(work, label, False)
    if not _capacity.acquire(blocking=False):
        glass.emit("work", "capacity", detail=worker_counts())
        ended = WaitEnded(label, capacity=True)
        work.close_wait(ended.text, "work_capacity")
        raise ended
    slot = ResultSlot(label)
    with _workers_lock:
        _workers.add(slot)
    # The action is handed the turn's stop alone, as its is_set.
    stop = getattr(work, "_wait_stop", None)
    action = http_deadline.StartedAction(stop.is_set if stop is not None else None,
                                         wind=getattr(work, "wind", None))
    observation = glass.observation_context()

    def perform():
        with glass.bind_observation(observation):
            try:
                try:
                    value = operation(*args, **kwargs)
                except BaseException as error:
                    slot.finish(error=error)
                else:
                    slot.finish(value)
            finally:
                with _workers_lock:
                    _workers.remove(slot)
                _capacity.release()

    def settle(ended: WaitEnded) -> None:
        # The turn has ended this wait: the action is ended before the owner
        # unwinds (its sockets shut, every further outward request refused),
        # then, for an action that may complete, its worker is given a bounded
        # time to end, and what it did rides on `ended` for the reply.
        # An action that answers its own Stop (judge) keeps its slot until
        # that answer is read, and is abandoned after it.
        if judge is None:
            slot.abandon()
        try:
            try:
                action.close()
            finally:
                if close is not None:
                    close()
            if stopped_with_it:
                # The close above ended the work itself: its owner's words are
                # what the person reads (action_words).
                ended.action_report = ActionReport(
                    contacted=tuple(action.contacted), state="stopped",
                    detail=stopped_with_it)
            elif may_complete:
                worker_ended = _ended_within(
                    slot.ready, settle_s() if callable(settle_s) else settle_s, look)
                verdict = judge(slot.peek()) if judge is not None else None
                if verdict is not None:
                    ended.action_report = ActionReport(
                        contacted=tuple(action.contacted), state=verdict[0],
                        detail=verdict[1])
                else:
                    # A process the action handed over says what its close saw
                    # of its end (StartedAction.hand_over): one not seen to end
                    # keeps the action running, one seen to end once stopped
                    # counts as a stop, and the sentence its close gave for
                    # what it stopped is what a stopped action's reply says.
                    processes = action.processes
                    stopped = bool(action.refused or action.shut or "stopped" in processes)
                    state = ("running" if "running" in processes else
                             "stopped" if worker_ended and stopped else
                             "finished" if worker_ended and close is None else "running")
                    ended.action_report = ActionReport(
                        contacted=tuple(action.contacted), state=state,
                        detail=" ".join(action.words) if state != "finished" else "")
        finally:
            if judge is not None:
                slot.abandon()

    worker = threading.Thread(target=http_deadline.run_as_action, args=(action, perform),
                              name="turn-lower-wait", daemon=True)
    work.wait_started()
    try:
        try:
            worker.start()
        except BaseException:
            with _workers_lock:
                _workers.remove(slot)
            _capacity.release()
            raise
        # A WaitEnded raised here was settled first (settle, above).
        while True:
            _check(work, label, may_complete, settle, stopped_with_it)
            if slot.ready.wait(_POLL_S):
                _check(work, label, may_complete, settle, stopped_with_it)
                return slot.claim()
    finally:
        work.wait_finished()


class _Transport:
    """Only a request's sockets and response, with no model or manager state.

    Its sockets are held from before each connection begins, and a TLS socket
    from before its handshake (http_deadline.HeldSockets), so close() ends a
    connection still being made as well as one made; close() is the
    transport's stop. A socket is shut there, never closed under the worker
    that holds it: its holder closes it."""

    def __init__(self):
        self._lock = threading.Lock()
        self._sockets = []
        self._response = None
        self._reading = 0
        self._closed = False
        self._held = http_deadline.HeldSockets(
            self._lock, self._sockets, lambda: self._closed,
            lambda: http_deadline.ActionStopped(
                "this request's transport is closed, so nothing more is sent"))

    def close(self):
        with self._lock:
            self._closed = True
            sockets = tuple(self._sockets)
            response = self._response if not self._reading else None
            if response is not None:
                self._response = None
        for sock in sockets:
            http_deadline.shut(sock)
        # An in-flight read owns the buffered reader's lock. Its own finally
        # closes that reader; the turn owner never waits for that lock here.
        if response is not None:
            response.close()

    def open(self, request, timeout):
        try:
            response = http_deadline.open_held(request, timeout=timeout, held=self._held)
        except urllib.error.HTTPError as error:
            # Its body is also a lower wait: return the resource to the owner
            # so the HTTPError handed upward reads through the same wrapper.
            response = error
        with self._lock:
            self._response = response
            closed = self._closed
        if closed:
            self.close()
        return response

    def read(self, operation, *args):
        with self._lock:
            if self._closed:
                raise OSError("request transport is closed")
            self._reading += 1
        try:
            return operation(*args)
        finally:
            with self._lock:
                self._reading -= 1
                closed = self._closed
            if closed:
                self.close()


class _Reply:
    def __init__(self, response, transport, label):
        self._response, self._transport, self._label = response, transport, label

    def __getattr__(self, name):
        return getattr(self._response, name)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        self._transport.close()

    def read(self, *args):
        return run(self._transport.read, self._response.read, *args,
                   label=self._label, close=self.close)

    def readline(self, *args):
        return run(self._transport.read, self._response.readline, *args,
                   label=self._label, close=self.close)

    def __iter__(self):
        iterator = iter(self._response)
        while True:
            try:
                value = run(self._transport.read, next, iterator,
                            label=self._label, close=self.close)
            except StopIteration:
                return
            yield value


def open_http(request, *, timeout: float, label: str):
    """Open and read below model parsing, with owner-held transport cleanup."""
    if not configured():
        return urllib.request.urlopen(request, timeout=timeout)
    request = urllib.request.Request(request.full_url, data=request.data,
                                     headers=dict(request.header_items()),
                                     method=request.get_method())
    transport = _Transport()
    try:
        response = run(transport.open, request, timeout, label=label,
                       close=transport.close)
    except BaseException:
        transport.close()
        raise
    reply = _Reply(response, transport, label)
    if isinstance(response, urllib.error.HTTPError):
        raise urllib.error.HTTPError(response.url, response.code, response.msg,
                                     response.headers, reply)
    return reply


class _Process:
    """The wait client's resources; the dispatched unit retains its own record."""

    def __init__(self, cleanup, on_stop=None):
        self._lock = threading.Lock()
        self._child = None
        self._closed = False
        self._cleanup = cleanup
        self._on_stop = on_stop
        self._deciding = threading.Lock()
        self._keep = None

    def _keeps_its_client(self) -> bool:
        """Asked once, whoever closes first: True when the owner's on_stop has
        handed the Stop to the action itself, whose answer the client carries
        back; False (the client is killed) otherwise, and when on_stop fails."""
        with self._deciding:
            if self._keep is None:
                keep = False
                if self._on_stop is not None:
                    try:
                        keep = not self._on_stop()
                    except Exception:  # noqa: BLE001 — the old close is the floor
                        logger.exception("the action's stop could not be handed on; "
                                         "its client is killed")
                self._keep = keep
            return self._keep

    def close(self):
        with self._lock:
            self._closed = True
            child = self._child
        if self._keeps_its_client():
            return
        if child is not None and child.poll() is None:
            try:
                child.kill()
            except ProcessLookupError:
                pass

    def run(self, argv, input, timeout):
        child = subprocess.Popen(argv, stdin=subprocess.PIPE if input is not None else None,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        with self._lock:
            self._child = child
            closed = self._closed
        if closed:
            self.close()
        try:
            try:
                stdout, stderr = child.communicate(input=input, timeout=timeout)
            except subprocess.TimeoutExpired:
                child.kill()
                child.communicate()
                raise
            return subprocess.CompletedProcess(argv, child.returncode, stdout, stderr)
        finally:
            with self._lock:
                closed = self._closed
            if closed and self._cleanup is not None:
                self._cleanup()


def run_process(argv, *, input=None, timeout: float, label: str, cleanup=None,
                on_stop=None, judge=None, settle_s: float | Callable[[], float] = ACTION_SETTLE_S,
                look: Callable[[], None] | None = None,
                stopped_with_it: str | None = None):
    """Hand over extracted argv/input after the owner's launch checks.

    `on_stop`, called once when the turn ends the wait, hands the Stop to the
    action itself and returns True when the client may then be killed, False
    when the client must stay to carry the action's own answer; `judge`,
    `settle_s` and `look` are run's. `stopped_with_it` is the owner's words for what a
    stop does to the process's own work when the stop ends it too (the
    cleanup stops its unit)."""
    if not configured():
        options = {"capture_output": True, "text": True, "check": False, "timeout": timeout}
        if input is not None:
            options["input"] = input
        return subprocess.run(argv, **options)
    process = _Process(cleanup, on_stop)
    return run(process.run, tuple(argv), input, timeout, label=label,
               may_complete=stopped_with_it is None, close=process.close,
               judge=judge, settle_s=settle_s, look=look, stopped_with_it=stopped_with_it)
