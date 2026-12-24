# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An active HTTP peer cannot renew a tool's declared elapsed-time bound."""

import contextlib
import http.server
import json
import socket
import threading
import time
import types
from unittest import mock

import pytest

from intergen import http_deadline
from intergen.tools import analyze_file, web_search

pytestmark = pytest.mark.reaches_a_server_it_starts_itself


@contextlib.contextmanager
def peer(kind, phase):
    release = threading.Event()
    entered = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers.get('Content-Length', '0')))
            body = (json.dumps({'choices': [{'message': {'content': 'Read complete.'}}]}).encode()
                    if kind == 'analysis' else b'<html><div class="serp__results">No result links.</div></html>')
            try:
                if phase == 'headers':
                    self.wfile.write(b'HTTP/1.0 200 OK\r\nX-Wait: ')
                else:
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json')
                    self.end_headers()
                self.wfile.flush()
                entered.set()
                while phase != 'complete' and not release.wait(0.01):
                    self.wfile.write(b' ')
                    self.wfile.flush()
                if phase == 'headers':
                    self.wfile.write(b'\r\n\r\n')
                self.wfile.write(body)
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass

    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}/', entered, release
    finally:
        release.set()
        server.shutdown()
        server.server_close()
        thread.join(2)
        assert not thread.is_alive()


@contextlib.contextmanager
def operation(kind, endpoint):
    if kind == 'analysis':
        tool = analyze_file.AnalyzeFileTool()
        tool.use_engine(types.SimpleNamespace(get_endpoint=lambda: endpoint, headers_for=lambda _url: {}))
        with mock.patch.object(analyze_file, 'MODEL_REQUEST_TIMEOUT_SECONDS', 0.15):
            yield lambda: tool._call_llm('Owned fixture.'), 0.15
    else:
        with mock.patch.object(web_search, 'DDG_URL', endpoint), \
                mock.patch.object(web_search, '_SEARCH_REQUEST_TIMEOUT', 0.05), \
                mock.patch.object(web_search, '_PAGE_TIMEOUT', 0.05):
            yield lambda: web_search.WebSearchTool()._search_ddg('owned fixture', 1), 0.15


@pytest.mark.parametrize('kind', ['search', 'analysis'])
@pytest.mark.parametrize('phase', ['headers', 'body'])
def test_fresh_bytes_do_not_extend_the_elapsed_bound(kind, phase):
    with peer(kind, phase) as (endpoint, entered, release), operation(kind, endpoint) as (call, bound):
        finished = threading.Event()
        outcomes = []
        errors = []

        def invoke():
            try:
                outcomes.append(call())
            except BaseException as error:
                errors.append(error)
            finally:
                finished.set()

        worker = threading.Thread(target=invoke)
        worker.start()
        try:
            assert entered.wait(2)
            assert finished.wait(bound + 0.15), 'fresh bytes kept the helper waiting past its bound'
            assert not errors, errors
        finally:
            release.set()
            worker.join(2)
            assert not worker.is_alive()
        assert outcomes[0] is None if kind == 'analysis' else not outcomes[0].success


@pytest.mark.parametrize('kind', ['search', 'analysis'])
def test_a_complete_response_is_still_returned(kind):
    with peer(kind, 'complete') as (endpoint, entered, release), operation(kind, endpoint) as (call, bound):
        result = call()
        assert result == 'Read complete.' if kind == 'analysis' else result.success


@pytest.mark.parametrize('kind', ['search', 'analysis'])
def test_name_lookup_cannot_keep_the_helper_waiting(kind):
    entered = threading.Event()
    release = threading.Event()
    finished = threading.Event()
    real_lookup = socket.getaddrinfo
    outcomes = []
    errors = []

    def held_lookup(*args, **kwargs):
        entered.set()
        release.wait()
        return real_lookup(*args, **kwargs)

    with peer(kind, 'complete') as (endpoint, peer_entered, peer_release), \
            operation(kind, endpoint) as (call, bound), \
            mock.patch.object(socket, 'getaddrinfo', side_effect=held_lookup):
        def invoke():
            try:
                outcomes.append(call())
            except BaseException as error:
                errors.append(error)
            finally:
                finished.set()

        worker = threading.Thread(target=invoke)
        worker.start()
        try:
            assert entered.wait(2)
            assert finished.wait(bound + 0.15), 'name lookup kept the helper waiting past its bound'
            assert not errors, errors
            assert not peer_entered.is_set(), 'a request was sent after the lookup deadline'
        finally:
            release.set()
            worker.join(2)
            assert not worker.is_alive()
        assert outcomes[0] is None if kind == 'analysis' else not outcomes[0].success


def test_abandoned_lookups_have_a_cap_and_release_their_slots():
    release = threading.Event()
    workers = []
    real_lookup = socket.getaddrinfo

    def held_lookup(*args, **kwargs):
        workers.append(threading.current_thread())
        release.wait()
        return real_lookup(*args, **kwargs)

    try:
        with mock.patch.object(socket, 'getaddrinfo', side_effect=held_lookup):
            for _ in range(4):
                deadline = time.monotonic() + 0.03

                def remaining():
                    return max(0.0, deadline - time.monotonic())

                with pytest.raises(TimeoutError, match='deadline'):
                    http_deadline._addresses('127.0.0.1', 80, remaining)
            assert len(workers) == 4
            with pytest.raises(TimeoutError, match='capacity'):
                http_deadline._addresses('127.0.0.1', 80, lambda: 1.0)
            assert len(workers) == 4
    finally:
        release.set()
        for worker in workers:
            worker.join(2)
            assert not worker.is_alive()
    assert http_deadline._addresses('127.0.0.1', 80, lambda: 1.0)


def test_an_expired_outer_deadline_starts_no_lookup():
    with mock.patch.object(socket, 'getaddrinfo') as lookup:
        with pytest.raises(TimeoutError, match='elapsed deadline'):
            with http_deadline.open_url('http://127.0.0.1/', timeout=10,
                                        deadline=time.monotonic() - 1):
                pytest.fail('expired request was opened')
        lookup.assert_not_called()
