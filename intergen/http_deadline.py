# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""One elapsed deadline for HTTP lookup, connection, headers and body reads."""

from __future__ import annotations

import contextlib
import contextvars
import http.client
import io
import math
import socket
import threading
import time
import urllib.request

# A host resolver cannot be interrupted by a socket timeout. Its worker holds
# only lookup arguments and its private result; a late lookup starts no request.
# Keep unresolved lookups bounded even if the host resolver never returns.
_LOOKUP_SLOTS = threading.BoundedSemaphore(4)


def _addresses(host, port, remaining):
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
        failure = None
        for family, kind, protocol, _, target in _addresses(host, port, remaining):
            remaining()
            sock = socket.socket(family, kind, protocol)
            try:
                sock.settimeout(remaining())
                if source_address:
                    sock.bind(source_address)
                sock.connect(target)
                sock.settimeout(remaining())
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
            if self.sock is None:
                self.connect()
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
