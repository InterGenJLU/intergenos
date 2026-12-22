# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""One elapsed deadline for HTTP lookup, connection, headers and body reads."""

from __future__ import annotations

import contextlib
import contextvars
import functools
import http.client
import io
import logging
import math
import os
import selectors
import socket
import ssl
import threading
import time
import urllib.request
from typing import Callable

logger = logging.getLogger(__name__)


class ActionStopped(BaseException):
    """An outward request a started action would make after its turn stopped.

    Raised before a name lookup, a connection or a send once the action's
    turn has stopped (StartedAction). Like turn_wait.WaitEnded it crosses
    ordinary Exception handlers, so a tool's own fallback cannot turn the
    refused request into another one: the worker its turn left unwinds."""


class StartedAction:
    """The outward requests of one action a turn started.

    turn_wait.run hands it to the action's worker, alone, in a fresh context:
    the worker holds the turn's stop as its is_set and nothing else of the
    turn. Once that stop is set, or the turn's owner closes the action, every
    name lookup, connection and send made through this module is refused, and
    every socket the action opened is shut. `contacted` names, in order, each
    host a connection was made to: what the reply can say was already sent.

    A process the action starts that outlives its own client (a tool's
    service) is handed over before it is started (hand_over): the close ends
    it, `processes` holds what each close saw of its process's end, and
    `words` each sentence a close gave for what it stopped.

    `name`, when the action has one, names the process it starts
    (tool_process.new_unit_name); `wind` is where a close that waits for a
    process's end says so, and reads the person's second press
    (turn_work.WindDown).
    """

    def __init__(self, stopped: Callable[[], bool] | None = None, *,
                 name: str = "", wind=None):
        self._stopped = stopped
        self.name = name
        self.wind = wind
        self._lock = threading.Lock()
        self._sockets = []
        self._closers = []
        self._closed = False
        self.contacted: list[str] = []
        self.processes: list[str] = []
        self.words: list[str] = []
        self.refused = 0
        self.shut = 0

    def stopped(self) -> bool:
        return self._closed or (self._stopped is not None and self._stopped())

    def check(self) -> None:
        if self.stopped():
            with self._lock:
                self.refused += 1
            raise ActionStopped("this action's turn has stopped, so nothing more is sent")

    def adopt(self, sock) -> None:
        """Shut `sock` when the action is closed; refuse it once stopped."""
        with self._lock:
            stopped = self.stopped()
            if not stopped:
                self._sockets.append(sock)
        if stopped:
            shut(sock)
            self.check()

    def begin_connect(self, sock, target) -> None:
        """Begin the adopted `sock`'s connection to `target` without waiting
        for it, under the lock close() takes: a stop that comes first refuses
        the connection before its first packet leaves, and one that comes once
        it has begun finds it among the sockets close() shuts. The caller
        waits on it (connect_socket)."""
        with self._lock:
            stopped = self.stopped()
            if not stopped:
                _begin(sock, target)
        if stopped:
            self.check()

    def contact(self, host: str) -> None:
        with self._lock:
            if host not in self.contacted:
                self.contacted.append(host)

    def hand_over(self, closer: Callable[[], str | tuple[str, str]],
                  not_begun: str = "") -> None:
        """Hand the action a process it is about to start: `closer`, called
        once when the action is closed, ends that process and answers what it
        saw of its end ("stopped", "finished" or "running"), or that and the
        sentence the reply says for what it stopped, as a pair. Refused once
        stopped, so a process the stop came before is never started; the reply
        then says `not_begun`."""
        with self._lock:
            stopped = self.stopped()
            if not stopped:
                self._closers.append(closer)
            elif not_begun:
                self.words.append(not_begun)
        if stopped:
            self.check()

    def close(self) -> None:
        """The turn's owner ends the action: every socket it opened is shut,
        then every process handed over is ended by its closer."""
        with self._lock:
            self._closed = True
            sockets, self._sockets = self._sockets, []
            closers, self._closers = self._closers, []
        shut_now = sum(shut(sock) for sock in sockets)
        with self._lock:
            self.shut += shut_now
        for closer in closers:
            try:
                seen = closer()
            except Exception:  # noqa: BLE001 — an end not seen is said as not seen
                logger.exception("a process this action started could not be ended")
                seen = "running"
            seen, words = seen if isinstance(seen, tuple) else (seen, "")
            with self._lock:
                self.processes.append(seen)
                if words:
                    self.words.append(words)


def shut(sock) -> bool:
    """Shut both directions; the socket's own holder closes it. A TLS socket
    is shut beneath its TLS layer, which its holder may be using in another
    thread: that holder's TLS call then ends on the shut connection. A socket
    whose connection is still being made is ended there."""
    try:
        if isinstance(sock, ssl.SSLSocket):
            socket.socket.shutdown(sock, socket.SHUT_RDWR)
        else:
            sock.shutdown(socket.SHUT_RDWR)
        return True
    except OSError:
        return False


def _begin(sock, target) -> None:
    """Begin `sock`'s connection to `target` without waiting for it."""
    sock.setblocking(False)
    try:
        sock.connect(target)
    except BlockingIOError:
        pass  # the connection is being made; connect_socket waits on it


class HeldSockets:
    """The sockets of a request whose transport carries its own stop, held
    as a started action holds its own (StartedAction): each socket from
    before its connection begins and its TLS socket from before the
    handshake, so the transport's stop shuts a connection still being made
    as well as one made, and is looked at again before the request's first
    bytes are sent.

    `lock` and `sockets` are the transport's own record (its stop takes the
    lock, then shuts what the record holds), `stopped` is its stop, and
    `refused()` makes the error a refused socket raises."""

    def __init__(self, lock, sockets: list, stopped: Callable[[], bool],
                 refused: Callable[[], BaseException]):
        self._lock = lock
        self._sockets = sockets
        self._stopped = stopped
        self._refused = refused

    def check(self) -> None:
        if self._stopped():
            raise self._refused()

    def adopt(self, sock) -> None:
        """Record `sock` (the TLS socket a wrap made, before its handshake);
        once stopped it is shut and refused."""
        with self._lock:
            stopped = self._stopped()
            if not stopped:
                self._sockets.append(sock)
        if stopped:
            shut(sock)
            raise self._refused()

    def begin_connect(self, sock, target) -> None:
        """Record `sock` and begin its connection to `target` without waiting,
        under the record's lock: a stop that comes first refuses it before its
        first packet, and one that comes after finds it recorded."""
        with self._lock:
            stopped = self._stopped()
            if not stopped:
                self._sockets.append(sock)
                _begin(sock, target)
        if stopped:
            raise self._refused()


_ACTION: "contextvars.ContextVar[StartedAction | None]" = contextvars.ContextVar(
    "intergen_started_action", default=None)


def run_as_action(action: StartedAction, operation: Callable[[], object]) -> object:
    """Run `operation` in a fresh context that holds `action` and nothing else."""
    def bound():
        _ACTION.set(action)
        return operation()
    return contextvars.Context().run(bound)


def current_action() -> StartedAction | None:
    """The started action this context runs for, or None outside one: an
    action that runs a process of its own looks at its stopped() between
    that process's steps."""
    return _ACTION.get()


def hand_over(closer: Callable[[], str | tuple[str, str]], not_begun: str = "") -> None:
    """Hand the started action in this context a process it is about to start
    (StartedAction.hand_over): ActionStopped once its turn has stopped, so the
    process is not started; nothing outside a started action."""
    action = _ACTION.get()
    if action is not None:
        action.hand_over(closer, not_begun)


def check_action() -> None:
    """Refuse an outward request of a started action whose turn has stopped."""
    action = _ACTION.get()
    if action is not None:
        action.check()


def adopt_socket(sock, host: str | None = None) -> None:
    """A socket of a started action, shut when its turn stops (refused and
    shut once it has); `host`, when given, is named as contacted."""
    action = _ACTION.get()
    if action is None:
        return
    try:
        action.adopt(sock)
    except ActionStopped:
        sock.close()
        raise
    if host is not None:
        action.contact(host)


def contacted(host: str) -> None:
    action = _ACTION.get()
    if action is not None:
        action.contact(host)


#: How often a started action's connection that is still being made looks at
#: the action's stop while connect_socket waits on it.
CONNECT_STOP_CHECK_S = 0.05


def connect_socket(sock, target, remaining: Callable[[], float], owner=None) -> None:
    """Connect `sock` to `target` within `remaining()`.

    `owner` holds the socket and carries the stop: the started action in this
    context unless a transport that carries its own stop hands in its
    HeldSockets. With neither, this is the socket's own connect, given the
    time remaining. Otherwise the connection is begun without waiting, under
    the owner's lock (begin_connect), then waited on with the owner's stop
    looked at every CONNECT_STOP_CHECK_S and once more when the connection is
    made: a stop that comes before the connection begins refuses it before its
    first packet, one that comes while it is being made ends it there, and one
    that comes as it is made refuses the socket before anything is sent on it.
    A refused socket, or one whose wait failed, is closed here; a connected
    one is left with the time remaining as its timeout."""
    if owner is None:
        owner = _ACTION.get()
    if owner is None:
        sock.settimeout(remaining())
        sock.connect(target)
        return
    try:
        owner.begin_connect(sock, target)
        with selectors.DefaultSelector() as selector:
            selector.register(sock, selectors.EVENT_WRITE)
            while not selector.select(min(CONNECT_STOP_CHECK_S, remaining())):
                owner.check()
        owner.check()
    except BaseException:
        sock.close()
        raise
    error = sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
    if error:
        raise OSError(error, os.strerror(error))
    sock.settimeout(remaining())


def _attempt(timeout):
    """remaining() for one connection attempt of `timeout` seconds, as
    socket.create_connection gives each address; None sets no limit."""
    if timeout is None:
        return lambda: CONNECT_STOP_CHECK_S
    end = time.monotonic() + timeout

    def remaining():
        seconds = end - time.monotonic()
        if seconds <= 0:
            raise TimeoutError("timed out")
        return seconds
    return remaining


def create_connection(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT,
                      source_address=None, *, held: HeldSockets):
    """socket.create_connection for a request `held` holds: its lookup, its
    address order, each attempt's timeout, the socket's timeout once it is
    connected and the last error raised, with each socket connected through
    connect_socket with `held` as its owner. A refusal ends the attempts."""
    host, port = address
    if timeout is socket._GLOBAL_DEFAULT_TIMEOUT:
        timeout = socket.getdefaulttimeout()
    failure = None
    for family, kind, protocol, _, target in socket.getaddrinfo(
            host, port, 0, socket.SOCK_STREAM):
        held.check()
        sock = socket.socket(family, kind, protocol)
        try:
            if source_address:
                sock.bind(source_address)
            connect_socket(sock, target, _attempt(timeout), held)
            sock.settimeout(timeout)
            return sock
        except OSError as error:
            failure = error
            sock.close()
    if failure is not None:
        raise failure
    raise OSError("getaddrinfo returns an empty list")


def open_held(request, *, timeout, held: HeldSockets, handlers=(),
              response_class=None):
    """Open `request` with urllib's own checks, redirects and TLS, every
    connection made through create_connection with `held`, each TLS socket
    recorded by `held` before its handshake, and `held`'s stop looked at
    before each send; urllib's response is returned. `handlers` join the
    opener as urllib's build_opener takes them, so one that is a kind of a
    default handler stands in its place (a redirect handler that follows no
    redirect, say), and `response_class`, when given, is each connection's
    reply class."""
    connect = functools.partial(create_connection, held=held)

    class HeldConnection:
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._create_connection = connect
            if response_class is not None:
                self.response_class = response_class

        def send(self, data):
            held.check()
            if self.sock is None:
                self.connect()
                # Making the connection takes time: the stop is looked at
                # again before its first bytes are sent.
                held.check()
            return super().send(data)

    class HTTPConnection(HeldConnection, http.client.HTTPConnection):
        pass

    class HTTPSConnection(HeldConnection, http.client.HTTPSConnection):
        def connect(self):
            http.client.HTTPConnection.connect(self)
            host = self._tunnel_host or self.host
            self.sock = self._context.wrap_socket(
                self.sock, server_hostname=host, do_handshake_on_connect=False)
            # The wrap detaches the socket `held` recorded: the TLS socket is
            # recorded in its place before its handshake sends anything.
            held.adopt(self.sock)
            self.sock.do_handshake()

    class HTTPHandler(urllib.request.HTTPHandler):
        def http_open(self, req):
            return self.do_open(HTTPConnection, req)

    class HTTPSHandler(urllib.request.HTTPSHandler):
        def https_open(self, req):
            return self.do_open(HTTPSConnection, req, context=self._context)

    return urllib.request.build_opener(*handlers, HTTPHandler(), HTTPSHandler()).open(
        request, timeout=timeout)


# A host resolver cannot be interrupted by a socket timeout. Its worker holds
# only lookup arguments and its private result; a late lookup starts no request.
# Keep unresolved lookups bounded even if the host resolver never returns.
_LOOKUP_SLOTS = threading.BoundedSemaphore(4)


def _addresses(host, port, remaining):
    # A lookup names the host to the resolver: an outward request of its own.
    check_action()
    if not _LOOKUP_SLOTS.acquire(blocking=False):
        raise TimeoutError('HTTP name lookup capacity is occupied')
    done = threading.Event()
    abandoned = threading.Event()
    result = []
    errors = []

    def lookup():
        try:
            value = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
            if not abandoned.is_set():
                result.extend(value)
        except BaseException as error:
            if not abandoned.is_set():
                errors.append(error)
        finally:
            _LOOKUP_SLOTS.release()
            done.set()

    worker = threading.Thread(target=contextvars.Context().run, args=(lookup,),
                              name='http-name-lookup', daemon=True)
    try:
        worker.start()
    except BaseException:
        _LOOKUP_SLOTS.release()
        raise
    try:
        if not done.wait(remaining()):
            raise TimeoutError('HTTP name lookup exceeded the request deadline')
        remaining()
        if errors:
            raise errors[0]
        return result
    finally:
        abandoned.set()


class _DeadlineReader(io.RawIOBase):
    def __init__(self, sock, remaining):
        self._sock = sock
        self._remaining = remaining
        self._raw = sock.makefile('rb', buffering=0)

    def readable(self):
        return True

    def readinto(self, buffer):
        self._sock.settimeout(self._remaining())
        return self._raw.readinto(buffer)

    def close(self):
        try:
            self._raw.close()
        finally:
            super().close()


@contextlib.contextmanager
def open_url(request, *, timeout: float, deadline: float | None = None):
    """Keep urllib's URL, proxy, redirect and TLS checks under one deadline.

    ``timeout`` bounds this request; an earlier caller deadline also applies.
    Redirects and every socket receive consume the original elapsed budget.
    The resolver's bounded worker never receives a tool, router or conversation.
    """
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError('HTTP timeout must be finite and positive')
    end = time.monotonic() + timeout
    if deadline is not None:
        end = min(end, deadline)

    def remaining():
        seconds = end - time.monotonic()
        if seconds <= 0:
            raise TimeoutError('HTTP request exceeded its elapsed deadline')
        return seconds

    def connect(address, timeout=None, source_address=None):
        host, port = address
        check_action()
        failure = None
        for family, kind, protocol, _, target in _addresses(host, port, remaining):
            remaining()
            sock = socket.socket(family, kind, protocol)
            adopt_socket(sock)
            try:
                sock.settimeout(remaining())
                if source_address:
                    sock.bind(source_address)
                connect_socket(sock, target, remaining)
                sock.settimeout(remaining())
                contacted(host)
                return sock
            except OSError as error:
                failure = error
                sock.close()
        if failure is not None:
            raise failure
        raise OSError('HTTP name lookup returned no addresses')

    def response(sock, *args, **kwargs):
        value = http.client.HTTPResponse(sock, *args, **kwargs)
        value.fp.close()
        value.fp = io.BufferedReader(_DeadlineReader(sock, remaining))
        return value

    class DeadlineConnection:
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._create_connection = connect
            self.response_class = response

        def send(self, data):
            check_action()
            if self.sock is None:
                self.connect()
                # Making the connection takes time: the stop is looked at
                # again before its first bytes are sent.
                check_action()
            self.sock.settimeout(remaining())
            return super().send(data)

    class HTTPConnection(DeadlineConnection, http.client.HTTPConnection):
        pass

    class HTTPSConnection(DeadlineConnection, http.client.HTTPSConnection):
        def connect(self):
            http.client.HTTPConnection.connect(self)
            host = self._tunnel_host or self.host
            self.sock = self._context.wrap_socket(
                self.sock, server_hostname=host, do_handshake_on_connect=False)
            # The wrap detaches the socket the action adopted: the TLS socket
            # is adopted in its place before its handshake sends anything, so
            # a Stop shuts it during the handshake and after.
            adopt_socket(self.sock)
            self.sock.settimeout(remaining())
            self.sock.do_handshake()

    class HTTPHandler(urllib.request.HTTPHandler):
        def http_open(self, req):
            return self.do_open(HTTPConnection, req)

    class HTTPSHandler(urllib.request.HTTPSHandler):
        def https_open(self, req):
            return self.do_open(HTTPSConnection, req, context=self._context)

    opener = urllib.request.build_opener(HTTPHandler(), HTTPSHandler())
    value = opener.open(request, timeout=remaining())
    try:
        yield value
        remaining()
    finally:
        value.close()
