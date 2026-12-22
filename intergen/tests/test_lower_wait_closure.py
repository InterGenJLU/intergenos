# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Owner closure, late values, resource release, and finite worker occupancy."""
import ast
import asyncio
import contextlib
import http.server
import json
import os
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from intergen import glass, turn_wait, turn_work
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import Message, MessageRole, ToolCall, ToolResult
from intergen.llama_manager import LlamaManager
from intergen.llm import LLMRouter, TurnStop, bind_turn_stop, unbind_turn_stop
from intergen.tests.fake_model_server import FakeModelServer
from intergen.tool_registry import ToolRegistry, CallOrigin
from intergen.tools.read_file import ReadFileTool

pytestmark = pytest.mark.reaches_a_server_it_starts_itself


@contextlib.contextmanager
def owner(seconds=0.05, grace=0.01):
    stop = TurnStop()
    work = turn_work.TurnWork()
    work.configure_waits(stop, turn_work.TurnBudget(work, seconds), grace)
    wt, st = turn_work.bind(work), bind_turn_stop(stop)
    try:
        yield work
    finally:
        stop.set()
        unbind_turn_stop(st)
        turn_work.unbind(wt)


def settled(predicate, seconds=3):
    end = time.monotonic() + seconds
    while not predicate() and time.monotonic() < end:
        time.sleep(0.005)
    assert predicate()


def test_late_tool_result_reaches_neither_cache_nor_picture_admission(tmp_path, monkeypatch):
    release = threading.Event()
    hold = threading.Event()
    entered = threading.Event()
    events = []
    turn_id = glass.new_turn_id()
    monkeypatch.setattr(glass, 'emit', lambda phase, event, **kw: events.append((event, kw)))
    registry = ToolRegistry()

    class Tool(ReadFileTool):
        def run_bound_s(self, arguments):
            return None

        def execute(self, arguments):
            if hold.is_set():
                entered.set()
                assert release.wait(3)
            return ToolResult(call_id='', name='read_file', content='late private fixture',
                              success=True, image_data='late image fixture')

    registry.register(Tool())
    admissions = []

    def admit(result, *args):
        admissions.append(result)
        return result

    monkeypatch.setattr(registry, '_gate_tool_picture', admit)
    arguments = {'path': str(tmp_path / 'owned')}
    call = ToolCall(name='read_file', arguments=arguments, call_id='owned',
                    source_of_request=Provenance.USER_DIRECT)
    # A normal call proves the observers can see a result and completes cold
    # owner setup before the short lower-wait observation begins.
    with owner(2):
        assert registry.execute(call, origin=CallOrigin.CODE).success
    assert len(admissions) == 1
    assert registry._cache.get('read_file', arguments, os.getuid()) is not None
    registry._cache.invalidate_for_write('write_file', arguments, os.getuid())
    assert registry._cache.get('read_file', arguments, os.getuid()) is None
    admissions.clear()
    hold.set()
    try:
        with glass.turn(turn_id, 'test'), owner(), pytest.raises(turn_wait.WaitEnded):
            registry.execute(call, origin=CallOrigin.CODE)
        assert entered.is_set(), 'the deadline expired before the held operation started'
        assert registry._cache.get('read_file', arguments, os.getuid()) is None
    finally:
        release.set()
    settled(lambda: turn_wait.worker_counts()['active'] == 0)
    assert registry._cache.get('read_file', arguments, os.getuid()) is None
    assert admissions == []
    discards = [detail for event, detail in events
                if event == 'late_result_discarded' and detail.get('turn_id') == turn_id]
    assert len(discards) == 1
    assert 'private fixture' not in json.dumps(discards)


def test_abandoned_workers_fill_the_cap_and_refuse_a_new_dispatch():
    release = threading.Event()
    called = []
    try:
        for _ in range(turn_wait.MAX_WORKERS):
            with owner(0.02), pytest.raises(turn_wait.WaitEnded):
                turn_wait.run(release.wait, 3, label='owned hold')
        assert turn_wait.worker_counts() == {'active': 4, 'abandoned': 4, 'limit': 4}
        with owner(), pytest.raises(turn_wait.WaitEnded) as ended:
            turn_wait.run(lambda: called.append(True), label='new call')
        assert ended.value.capacity and called == []
    finally:
        release.set()
    settled(lambda: turn_wait.worker_counts()['active'] == 0)
    with owner():
        assert turn_wait.run(lambda: 'available again', label='next call') == 'available again'


def test_a_declared_part_uses_its_bound_and_grace():
    with owner(0.01, grace=0.02):
        with turn_work.under_way('owned part', 0.08):
            assert turn_wait.run(lambda: (time.sleep(0.04), 'done')[1], label='part') == 'done'


def test_readiness_has_an_explicit_timeout_outcome():
    manager = LlamaManager()
    with owner(0.03), pytest.raises(turn_wait.WaitEnded, match='Embedding readiness'):
        manager._await_ready(2)
    with owner(1):
        assert manager._await_ready(0.01) is False


class HeldReply:
    def __init__(self, value):
        self.release = threading.Event()
        self.closed = threading.Event()
        self.value = value

    def read(self, *args):
        assert self.release.wait(3)
        return self.value

    def __iter__(self):
        return self

    def __next__(self):
        return self.read()

    def close(self):
        self.closed.set()


def hold_first_open(monkeypatch, held):
    original = turn_wait._Transport.open
    count = []

    def open_(transport, request, timeout):
        count.append(request.full_url)
        if len(count) == 1:
            with transport._lock:
                transport._response = held
            return held
        return original(transport, request, timeout)

    monkeypatch.setattr(turn_wait._Transport, 'open', open_)
    return count


def test_model_slot_is_released_while_the_abandoned_read_is_still_open(monkeypatch):
    held = HeldReply(b'data: late private result\n')
    hold_first_open(monkeypatch, held)
    ask = [Message(role=MessageRole.USER, content='Describe a quiet river.')]
    try:
        with FakeModelServer() as peer:
            model = LLMRouter({'endpoint': peer.endpoint, 'request_timeout': 5})
            with owner(), pytest.raises(turn_wait.WaitEnded):
                list(model.stream(ask))
            assert not held.closed.is_set() and not held.release.is_set()
            assert model._model_slot.acquire(blocking=False)
            model._model_slot.release()
            with owner(2):
                assert list(model.stream(ask))
            assert len(peer.snapshot()['requests']) == 1
            notes = (model._last_prompt_tokens, model._last_completion_tokens)
            held.release.set()
            settled(held.closed.is_set)
            assert notes == (model._last_prompt_tokens, model._last_completion_tokens)
    finally:
        held.release.set()
    settled(lambda: turn_wait.worker_counts()['active'] == 0)


def test_embedding_slot_and_next_request_survive_an_abandoned_read(monkeypatch):
    held = HeldReply(b'{"data":[{"embedding":[99.0],"index":0}]}')
    hold_first_open(monkeypatch, held)
    requests = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            requests.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
            data = b'{"data":[{"embedding":[1.0],"index":0}]}'
            self.send_response(200)
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    peer = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    serving = threading.Thread(target=peer.serve_forever)
    serving.start()
    manager = LlamaManager()
    manager._config = SimpleNamespace(port=peer.server_port, context_size=2048)
    manager._process = SimpleNamespace(poll=lambda: None)
    manager._ready.set()
    manager._key, manager._key_shown = 'a-key', True
    try:
        with owner(), pytest.raises(turn_wait.WaitEnded):
            manager.embed(['first'])
        assert manager.embedding_slot_free and not held.closed.is_set()
        with owner(2):
            assert manager.embed(['next']) == [[1.0]]
        assert requests == [{'input': ['next'], 'model': 'embedding'}]
        held.release.set()
        settled(held.closed.is_set)
        assert manager.embedding_slot_free
    finally:
        held.release.set()
        peer.shutdown()
        peer.server_close()
        serving.join(3)
    settled(lambda: turn_wait.worker_counts()['active'] == 0)


def test_process_client_is_closed_and_its_existing_cleanup_runs_once(tmp_path):
    marker = tmp_path / 'started'
    cleaned = threading.Event()
    command = [sys.executable, '-c',
               'import pathlib,time;pathlib.Path(__import__("sys").argv[1]).write_text("once");time.sleep(30)',
               str(marker)]
    with owner(0.15), pytest.raises(turn_wait.WaitEnded):
        turn_wait.run_process(command, timeout=25, label='owned process', cleanup=cleaned.set)
    settled(cleaned.is_set)
    assert marker.read_text() == 'once'
    settled(lambda: turn_wait.worker_counts()['active'] == 0)


def test_worker_module_has_no_application_state_imports():
    banned = {'router', 'conversation', 'memory', 'cache', 'tool_cache', 'tool_registry'}

    def forbidden(source):
        names = []
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names.extend(alias.name for alias in node.names)
                if isinstance(node, ast.ImportFrom) and node.module:
                    names.append(node.module)
        return {part for name in names for part in name.split('.')} & banned

    assert forbidden('from intergen import router') == {'router'}
    assert forbidden(Path(turn_wait.__file__).read_text()) == set()


def test_progress_frames_continue_while_the_lower_wait_is_owned():
    from intergen.web_server import WebServer, ConnectionContext
    release, entered = threading.Event(), threading.Event()
    frames = []

    class Socket:
        async def send_json(self, frame):
            frames.append(frame)

    def hold():
        entered.set()
        return release.wait(3)

    def operation():
        with turn_work.under_way('owned read', 1):
            return turn_wait.run(hold, label='owned read')

    async def scenario():
        with owner(2) as work:
            ctx = ConnectionContext(client_id='owned', source_interface='web', ws=Socket())
            ctx.turn_work = work
            server = WebServer()
            worker = asyncio.create_task(asyncio.to_thread(operation))
            try:
                while not entered.is_set():
                    await asyncio.sleep(0.005)
                asyncio.get_running_loop().call_later(0.2, release.set)
                assert await server._await_route_within_deadline(ctx, worker, turn_id='owned')
            finally:
                release.set()
                await worker

    asyncio.run(scenario())
    assert any(frame.get('type') == 'work_under_way' for frame in frames), frames


@pytest.mark.parametrize('policy_state', ['loaded', 'absent', 'raise', 'untrusted'])
def test_policy_load_precedes_the_worker_and_failures_start_nothing(tmp_path, monkeypatch, policy_state):
    from intergen.tools import write_file
    owner_id = threading.get_ident()
    loads, workers = [], []

    def load_policy():
        loads.append(threading.get_ident())
        if policy_state == 'raise':
            raise RuntimeError('owned loader failure')
        write_file._policy_untrusted = policy_state == 'untrusted'
        return object() if policy_state == 'loaded' else None

    class Tool(ReadFileTool):
        def execute(self, arguments):
            workers.append(threading.get_ident())
            return ToolResult(call_id='', name=self.name, content='owned value', success=True)

    monkeypatch.setattr(write_file, '_manifest_policy', load_policy)
    monkeypatch.setattr(write_file, '_policy_untrusted', False)
    registry = ToolRegistry()
    registry.register(Tool())
    call = ToolCall(name='read_file', arguments={'path': str(tmp_path / 'owned')},
                    call_id='owner-policy', source_of_request=Provenance.USER_DIRECT)
    with owner(2):
        result = registry.execute(call, origin=CallOrigin.CODE)
    assert loads == [owner_id]
    if policy_state in {'raise', 'untrusted'}:
        assert not result.success and not result.executed
        assert result.outcome == 'policy_unavailable'
        assert result.call_id == call.call_id
        assert workers == []
    else:
        assert result.success
        assert len(workers) == 1 and workers[0] != owner_id


def test_synchronous_execution_does_not_add_a_worker_policy_preflight(tmp_path, monkeypatch):
    from intergen.tools import write_file
    assert not turn_wait.configured()
    owner_id = threading.get_ident()
    calls = []

    def unexpected_policy_load():
        raise AssertionError('no worker handover is configured')

    class Tool(ReadFileTool):
        def execute(self, arguments):
            calls.append(threading.get_ident())
            return ToolResult(call_id='', name=self.name, content='owned value', success=True)

    monkeypatch.setattr(write_file, '_manifest_policy', unexpected_policy_load)
    registry = ToolRegistry()
    registry.register(Tool())
    call = ToolCall(name='read_file', arguments={'path': str(tmp_path / 'owned')},
                    call_id='owner-only', source_of_request=Provenance.USER_DIRECT)
    assert registry.execute(call, origin=CallOrigin.CODE).success
    assert calls == [owner_id]


@pytest.mark.parametrize("release_during_notice", [False, True])
def test_a_queued_expiry_is_retained_when_owner_cleanup_releases_the_lock(
        monkeypatch, release_during_notice):
    from intergen import web_server
    frames = []

    class Socket:
        async def send_json(self, frame):
            frames.append(frame)

    async def scenario():
        server = web_server.WebServer()
        server._route_lock = asyncio.Lock()
        await server._route_lock.acquire()
        ctx = web_server.ConnectionContext(client_id='queued', source_interface='web', ws=Socket())
        acquiring = asyncio.Event()
        original_acquire = server._route_lock.acquire

        async def announced_acquire():
            acquiring.set()
            return await original_acquire()

        monkeypatch.setattr(server._route_lock, 'acquire', announced_acquire)
        notice_started = asyncio.Event()
        notice_released = asyncio.Event()
        original_send = server._send_work_under_way

        async def hold_notice(*args, **kwargs):
            await original_send(*args, **kwargs)
            notice_started.set()
            await notice_released.wait()

        if release_during_notice:
            monkeypatch.setattr(server, '_send_work_under_way', hold_notice)
        monkeypatch.setattr(web_server, '_ROUTE_DEADLINE_TICK_S',
                            0.001 if release_during_notice else 1.0)
        with owner(1, grace=0.01) as work:
            with turn_work.under_way('held', 0.01):
                server._route_holder = (ctx, work)
                queued = asyncio.create_task(server._acquire_route_lock_within_deadline(ctx, 'queued'))
                await acquiring.wait()
                if release_during_notice:
                    await notice_started.wait()
                await asyncio.sleep(0.03)
                with pytest.raises(turn_wait.WaitEnded):
                    turn_wait.check('held')
            server._route_holder = None
            server._route_lock.release()
            notice_released.set()
            charged = await queued
        assert charged is None
        assert [frame.get('code') for frame in frames if frame.get('type') == 'error'] == ['queued_timeout']
        assert not server._route_lock.locked()
        assert await server._acquire_route_lock_within_deadline(ctx, 'next') == 0
        server._route_lock.release()

    asyncio.run(scenario())
