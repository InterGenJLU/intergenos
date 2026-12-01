# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Lower blocking operations return through an owner-claimed result slot.

The worker receives an operation and its extracted values, without a copied
application context. Cancellation unwinds the owner and never terminates a
Python thread. The fixed limit includes workers still running after abandonment.
"""

from __future__ import annotations

import http.client
import logging
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from typing import Callable

from intergen import glass, turn_work

MAX_WORKERS = 4
_POLL_S = 0.01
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
                 bound_s: float | None = None):
        self.label = label
        self.capacity = capacity
        self.timed_out = timed_out
        self.bound_s = bound_s
        self.tool_results = ()
        self.text = (f"{label} was not started: earlier operations are still finishing."
                     if capacity else
                     f"{label} did not finish within its own limit of {bound_s:g} seconds, so this request stopped waiting."
                     if timed_out and bound_s is not None else
                     f"{label} did not finish within this request's time limit, so this request stopped waiting."
                     if timed_out else f"{label} did not finish before this request was stopped.")
        if may_complete and not capacity:
            self.text += " It may still complete; it has not been attempted again."
        self.text += " Any late result will be discarded."
        super().__init__(self.text)


# What a person reads when the turn's time limit ends a wait: the sentence the
# web panel says when its own routing deadline passes. The text a WaitEnded
# carries names the operation waited on; it goes to the log, not to the person.
TIME_LIMIT_WORDS = ("That one is taking me longer to work out than it should. "
                    "I've stopped rather than leave you waiting with nothing — "
                    "please try asking again.")


def reply_words(ended: WaitEnded, stop_text: str) -> str:
    """The words a person reads for a wait that ended their turn.

    A wait the turn's time limit ended reads TIME_LIMIT_WORDS; a wait the
    person's own stop ended reads that stop's words, `stop_text`. A part past
    its own limit and a full cap keep the wait's text, and an ending that
    carries words of its own (a content check's refusal, ScanEnded in
    intergen.scanner.policy) keeps those."""
    if type(ended) is not WaitEnded or ended.capacity:
        return ended.text
    if ended.timed_out:
        return TIME_LIMIT_WORDS if ended.bound_s is None else ended.text
    return stop_text or ended.text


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


def _check(work: turn_work.TurnWork, label: str, may_complete: bool) -> None:
    remaining = work.wait_remaining()
    if work._wait_stop.is_set() or remaining is not None and remaining <= 0:
        mark = work.current()
        bound_s = (mark.bound_s if mark is not None
                   and mark.past_its_bound(work._wait_grace_s) else None)
        ended = WaitEnded(label, may_complete=may_complete,
                          bound_s=bound_s,
                          timed_out=(remaining is not None and remaining <= 0
                                     or getattr(work._wait_stop, "reason", "") == "timeout"))
        # The wait's own text goes to the log; the turn keeps the person's.
        if ended.timed_out:
            logger.warning("%s", ended.text)
        else:
            logger.info("%s", ended.text)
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


def run(operation: Callable, *args, label: str, may_complete: bool = False,
        close: Callable[[], None] | None = None, **kwargs):
    """Wait on a value-only operation; every consumer of its value stays here."""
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

    def perform():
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

    worker = threading.Thread(target=perform, name="turn-lower-wait", daemon=True)
    work.wait_started()
    try:
        try:
            worker.start()
        except BaseException:
            with _workers_lock:
                _workers.remove(slot)
            _capacity.release()
            raise
        try:
            while True:
                _check(work, label, may_complete)
                if slot.ready.wait(_POLL_S):
                    _check(work, label, may_complete)
                    return slot.claim()
        except WaitEnded:
            slot.abandon()
            if close is not None:
                close()
            raise
    finally:
        work.wait_finished()


class _Transport:
    """Only a request's sockets and response, with no model or manager state."""

    def __init__(self):
        self._lock = threading.Lock()
        self._sockets = []
        self._response = None
        self._reading = 0
        self._closed = False

    def connected(self, sock):
        with self._lock:
            self._sockets.append(sock)
            closed = self._closed
        if closed:
            self._shutdown(sock)

    @staticmethod
    def _shutdown(sock):
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        finally:
            sock.close()

    def close(self):
        with self._lock:
            self._closed = True
            sockets = tuple(self._sockets)
            response = self._response if not self._reading else None
            if response is not None:
                self._response = None
        for sock in sockets:
            self._shutdown(sock)
        # An in-flight read owns the buffered reader's lock. Its own finally
        # closes that reader; the turn owner never waits for that lock here.
        if response is not None:
            response.close()

    def open(self, request, timeout):
        transport = self

        class HTTPConnection(http.client.HTTPConnection):
            def connect(self):
                super().connect()
                transport.connected(self.sock)

        class HTTPSConnection(http.client.HTTPSConnection):
            def connect(self):
                super().connect()
                transport.connected(self.sock)

        class HTTPHandler(urllib.request.HTTPHandler):
            def http_open(self, req):
                return self.do_open(HTTPConnection, req)

        class HTTPSHandler(urllib.request.HTTPSHandler):
            def https_open(self, req):
                return self.do_open(HTTPSConnection, req)

        try:
            response = urllib.request.build_opener(HTTPHandler(), HTTPSHandler()).open(
                request, timeout=timeout)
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

    def __init__(self, cleanup):
        self._lock = threading.Lock()
        self._child = None
        self._closed = False
        self._cleanup = cleanup

    def close(self):
        with self._lock:
            self._closed = True
            child = self._child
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


def run_process(argv, *, input=None, timeout: float, label: str, cleanup=None):
    """Hand over extracted argv/input after the owner's launch checks."""
    if not configured():
        options = {"capture_output": True, "text": True, "check": False, "timeout": timeout}
        if input is not None:
            options["input"] = input
        return subprocess.run(argv, **options)
    process = _Process(cleanup)
    return run(process.run, tuple(argv), input, timeout, label=label,
               may_complete=True, close=process.close)
