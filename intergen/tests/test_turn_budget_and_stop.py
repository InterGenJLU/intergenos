# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Turn cancellation crosses the transport, daemon, and client boundaries."""
from __future__ import annotations

import json
import asyncio
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

from intergen.dbus_daemon import InterGenDaemon
from intergen.interfaces.types import HardwareTierLevel, Message, MessageRole
from intergen.llm import LLMRouter, bind_turn_stop, unbind_turn_stop
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher
from intergen.tests.fake_model_server import FakeModelServer
from intergen.tool_registry import ToolRegistry
from intergen.turn_wait import TIME_LIMIT_WORDS

pytestmark = pytest.mark.reaches_a_server_it_starts_itself
ASK = 'Describe a quiet river in one sentence.'


def _model_server(phase='headers'):
    server = FakeModelServer([{'latency_ms': 200000 if phase == 'headers' else 0}])
    server.item_sent = threading.Event()
    server.peer_closed = threading.Event()
    if phase == 'stream':
        # This instance owns its handler class. Hold the wire after one real
        # SSE item, and observe the client's close at the far socket.
        def completion(handler, payload, fault):
            handler.send_response(200)
            handler.send_header('Content-Type', 'text/event-stream')
            handler.end_headers()
            chunk = {'choices': [{'index': 0, 'delta': {'content': 'A quiet river'},
                                  'finish_reason': None}]}
            handler.wfile.write(b'data: ' + json.dumps(chunk).encode() + b'\n\n')
            handler.wfile.flush()
            server.item_sent.set()
            handler.connection.settimeout(5)
            if handler.connection.recv(1) == b'':
                server.peer_closed.set()
        server._server.RequestHandlerClass._completion = completion
    return server


def _wait_for_request(server, done):
    end = time.monotonic() + 5
    while not server.snapshot()['requests']:
        assert not done.is_set(), 'the caller finished without sending its request'
        assert time.monotonic() < end, 'the request never crossed the HTTP boundary'
        done.wait(0.01)


def _daemon(server, budget, *, names_held=False):
    daemon = InterGenDaemon()
    daemon._llm = LLMRouter({'endpoint': server.endpoint, 'request_timeout': 5,
                            'turn_budget_seconds': budget})
    daemon._tools = ToolRegistry()
    daemon._router = ConversationRouter(
        tool_registry=daemon._tools, semantic_matcher=SemanticMatcher(embedder=None),
        llm=daemon._llm, hardware_tier=HardwareTierLevel.TIER_1, lock_dispatch=True)
    if names_held:
        # A budget case proves the turn budget, not how long this machine takes to
        # list its names: its router holds them to an empty inventory. How many
        # reads a turn makes stays pinned in test_a_request_to_act_is_read_in_its_plain_form.py.
        daemon._router._subject_names = lambda: ({}, '')
    daemon._conversation = daemon._router.new_conversation()
    daemon._router.detach_conversation()
    daemon._review_callback_override = lambda *args, **kwargs: 'deny'
    return daemon


def test_a_stop_interrupts_the_200_second_wait_for_response_headers():
    stop, done = threading.Event(), threading.Event()
    tokens, errors = [], []
    with FakeModelServer([{'latency_ms': 200000}]) as server:
        llm = LLMRouter({'endpoint': server.endpoint, 'request_timeout': 5})

        def serve():
            token = bind_turn_stop(stop)
            try:
                tokens.extend(llm.stream([Message(role=MessageRole.USER, content=ASK)]))
            except Exception as exc:
                errors.append(exc)
            finally:
                unbind_turn_stop(token)
                done.set()

        worker = threading.Thread(target=serve)
        worker.start()
        _wait_for_request(server, done)
        stop.set()
        stopped_before_server_release = done.wait(1)
    worker.join(5)
    assert not worker.is_alive()
    assert stopped_before_server_release, 'STOP left the request waiting for response headers'
    assert not errors and not tokens
    assert llm.transport_error is None, 'a requested stop was reported as a transport failure'
    assert llm._model_slot.acquire(blocking=False), 'the stopped generation kept the model slot'
    llm._model_slot.release()


def test_the_daemon_budget_ends_the_200_second_model_turn_with_a_record(monkeypatch):
    from intergen import glass
    rows, replies, errors = [], [], []
    done = threading.Event()
    emit = glass.emit

    def record(stage, event, **kwargs):
        rows.append((stage, event, kwargs.get('detail', {})))
        return emit(stage, event, **kwargs)

    monkeypatch.setattr(glass, 'emit', record)
    with FakeModelServer([{'latency_ms': 200000}]) as server:
        daemon = _daemon(server, 0.2, names_held=True)

        def serve():
            try:
                replies.append(json.loads(daemon.ask(ASK)))
            except Exception as exc:
                errors.append(exc)
            finally:
                done.set()

        worker = threading.Thread(target=serve)
        worker.start()
        _wait_for_request(server, done)
        ended_before_server_release = done.wait(1)
    worker.join(5)
    assert not worker.is_alive()
    assert ended_before_server_release, 'the declared turn budget did not end the turn'
    assert not errors and len(replies) == 1
    reply = replies[0]
    assert reply['source'] == 'timeout'
    # The model request was waiting when the budget ended it (_wait_for_request
    # above): the person reads the plain sentence, never the wait's own text.
    assert reply['response'] == TIME_LIMIT_WORDS
    assert reply['answer_linkage']['kind'] == 'code'
    assert any(stage == 'delivery' and event == 'timeout' for stage, event, _ in rows)
    finals = [detail for stage, event, detail in rows if (stage, event) == ('delivery', 'final')]
    assert len(finals) == 1 and finals[0]['text'] == reply['response']
    assert daemon._conversation.transcript[-1] == (ASK, reply['response'])


def _bus_stop_scenario(client_key=False, phase='headers'):
    import gi
    gi.require_version('Gio', '2.0')
    from gi.repository import Gio, GLib
    from intergen.dbus_daemon import SERVICE_NAME, OBJECT_PATH, INTERFACE_NAME

    assert os.environ.get('TURN_STOP_PRIVATE_BUS') == '1'
    address = os.environ['DBUS_SESSION_BUS_ADDRESS']
    assert address.startswith('unix:')

    def connect():
        return Gio.DBusConnection.new_for_address_sync(
            address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT |
            Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)

    with _model_server(phase) as server:
        daemon = _daemon(server, 20)
        daemon._export_dbus()
        assert daemon._reg_id is not None
        loop = GLib.MainLoop()
        dispatch = threading.Thread(target=loop.run)
        dispatch.start()
        first, second, control = connect(), connect(), connect()
        finished = [threading.Event(), threading.Event()]
        answers, errors, workers = {}, [], []

        def ask(index, connection):
            try:
                reply = connection.call_sync(
                    SERVICE_NAME, OBJECT_PATH, INTERFACE_NAME, 'Ask',
                    GLib.Variant('(s)', (ASK,)), GLib.VariantType.new('(s)'),
                    Gio.DBusCallFlags.NONE, 10000, None)
                answers[index] = json.loads(reply.unpack()[0])
            except Exception as exc:
                errors.append(str(exc))
            finally:
                finished[index].set()

        def stop(connection, method='Stop'):
            reply = control.call_sync(
                SERVICE_NAME, OBJECT_PATH, INTERFACE_NAME, method,
                GLib.Variant('(s)', (connection.get_unique_name(),)),
                GLib.VariantType.new('(s)'), Gio.DBusCallFlags.NONE, 1000, None)
            return json.loads(reply.unpack()[0])

        try:
            end = time.monotonic() + 5
            while True:
                owned = control.call_sync(
                    'org.freedesktop.DBus', '/org/freedesktop/DBus',
                    'org.freedesktop.DBus', 'NameHasOwner',
                    GLib.Variant('(s)', (SERVICE_NAME,)), GLib.VariantType.new('(b)'),
                    Gio.DBusCallFlags.NONE, 1000, None)
                if owned.unpack()[0]:
                    break
                assert time.monotonic() < end
                time.sleep(0.01)
            if client_key:
                import signal
                from intergen.cli import try_dbus

                def press_control_c():
                    _wait_for_request(server, finished[0])
                    os.kill(os.getpid(), signal.SIGINT)

                key = threading.Thread(target=press_control_c)
                workers.append(key)
                key.start()
                try:
                    answer = try_dbus('Ask', ASK, timeout_ms=1500)
                except KeyboardInterrupt:
                    answer = None
                assert answer is not None, 'Control-C abandoned the Ask without a stop reply'
                assert json.loads(answer)['source'] == 'stopped-by-user'
                print('CLI_STOP_RESULT ' + answer, flush=True)
                return
            workers.append(threading.Thread(target=ask, args=(0, first)))
            workers[0].start()
            _wait_for_request(server, finished[0])
            if phase == 'stream':
                assert server.item_sent.wait(1)
            workers.append(threading.Thread(target=ask, args=(1, second)))
            workers[1].start()
            end = time.monotonic() + 5
            while daemon._llm._model_waiters != 1:
                assert not finished[1].is_set() and time.monotonic() < end
                time.sleep(0.01)
            assert stop(second)['stopped'] == 1
            assert finished[1].wait(1), 'the queued turn did not stop'
            assert not finished[0].is_set(), 'STOP cancelled another connection'
            # A model's answer has no command to cut: the second press is taken by
            # the bus and does nothing.
            assert stop(first, 'ForceStop') == {'forced': 0}
            assert not finished[0].is_set()
            assert stop(first)['stopped'] == 1
            assert finished[0].wait(1), 'the active turn did not stop'
            if phase == 'stream':
                assert server.peer_closed.wait(1), 'the model did not observe the stream close'
            assert stop(first)['stopped'] == 0
            assert len(server.snapshot()['requests']) == 1, 'the cancelled waiter sent a request'
            assert not errors, errors
            assert all(answer['source'] == 'stopped-by-user' for answer in answers.values())
            print('BUS_STOP_RESULT ' + json.dumps(answers), flush=True)
        finally:
            server._stop.set()  # release the owned fake's delay on a failing RED
            for worker in workers:
                worker.join(5)
            daemon._teardown_dbus()
            loop.quit()
            dispatch.join(5)
            for connection in (first, second, control):
                connection.close_sync(None)
            assert not dispatch.is_alive() and all(not w.is_alive() for w in workers)


def _a_bus_that_activates_nothing():
    """dbus-run-session's option for a bus of the scenario's own that can
    activate nothing: on the default session configuration a call to the
    assistant's name before the scenario's daemon owns it would start the
    installed one. Imported here, in the case's process only: the scenario's
    own child never builds a command."""
    from intergen.tests import private_session_bus
    return f'--config-file={private_session_bus.config_file()}'


@pytest.mark.parametrize('phase', ['headers', 'stream'])
def test_stop_crosses_a_second_bus_connection_and_names_only_its_ask(phase):
    command = ['/usr/bin/dbus-run-session', _a_bus_that_activates_nothing(), '--',
               sys.executable, '-u', '-m',
               'intergen.tests.test_turn_budget_and_stop',
               '--bus-stream-stop-scenario' if phase == 'stream' else '--bus-stop-scenario']
    result = subprocess.run(command, cwd=Path(__file__).resolve().parents[2],
                            env={**os.environ, 'TURN_STOP_PRIVATE_BUS': '1'},
                            capture_output=True, text=True, timeout=25)
    print('COMMAND', command)
    print(result.stdout, end='')
    print(result.stderr, end='')
    assert result.returncode == 0
    assert 'BUS_STOP_RESULT ' in result.stdout


def test_cli_control_c_reaches_stop_over_a_second_bus_connection():
    command = ['/usr/bin/dbus-run-session', _a_bus_that_activates_nothing(), '--',
               sys.executable, '-u', '-m',
               'intergen.tests.test_turn_budget_and_stop', '--cli-stop-scenario']
    result = subprocess.run(command, cwd=Path(__file__).resolve().parents[2],
                            env={**os.environ, 'TURN_STOP_PRIVATE_BUS': '1'},
                            capture_output=True, text=True, timeout=15)
    print('COMMAND', command)
    print(result.stdout, end='')
    print(result.stderr, end='')
    assert result.returncode == 0
    assert 'CLI_STOP_RESULT ' in result.stdout


@pytest.mark.parametrize('cause', ['stopped-by-user', 'timeout'])
@pytest.mark.parametrize('phase', ['headers', 'stream'])
def test_a_panel_turn_stops_over_its_websocket(cause, phase, tmp_path, monkeypatch):
    from aiohttp import web, ClientSession
    from intergen.web_server import WebServer
    from intergen.session_manager import SessionManager
    from intergen import glass

    monkeypatch.setenv('XDG_STATE_HOME', str(tmp_path / 'state'))
    rows = []
    emit = glass.emit

    def record(stage, event, **kwargs):
        rows.append((stage, event, kwargs.get('detail', {})))
        return emit(stage, event, **kwargs)

    monkeypatch.setattr(glass, 'emit', record)

    async def scenario():
        with _model_server(phase) as model:
            daemon = _daemon(model, 0.3 if cause == 'timeout' else 20,
                             names_held=cause == 'timeout')
            panel = WebServer(router=daemon._router, llm=daemon._llm,
                              tools=daemon._tools, governance=None)
            panel._sessions = SessionManager(sessions_dir=tmp_path / 'sessions')
            panel._ready = panel._running = True
            monkeypatch.setattr(panel, '_load_auth_token', lambda: 'test-stop-token')
            app = web.Application()
            app.router.add_get('/ws', panel._handle_websocket)
            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, '127.0.0.1', 0)
            await site.start()
            port = site._server.sockets[0].getsockname()[1]
            frames = []
            try:
                async with ClientSession() as client:
                    async with client.ws_connect(
                            f'http://127.0.0.1:{port}/ws',
                            protocols=('intergen', 'bearer.test-stop-token')) as ws:
                        await ws.send_json({'type': 'message', 'content': ASK})
                        end = time.monotonic() + 5
                        while not model.snapshot()['requests']:
                            assert time.monotonic() < end
                            await asyncio.sleep(0.01)
                        if phase == 'stream':
                            while True:
                                frame = await asyncio.wait_for(ws.receive_json(), 1)
                                frames.append(frame)
                                if frame.get('type') == 'stream_token':
                                    break
                        if cause == 'stopped-by-user':
                            await ws.send_json({'type': 'stop'})
                        deadline = time.monotonic() + 1
                        while True:
                            frame = await asyncio.wait_for(ws.receive_json(),
                                                           max(0.01, deadline - time.monotonic()))
                            frames.append(frame)
                            if frame.get('type') in ('stream_end', 'response', 'error'):
                                break
                        final = frames[-1]
                        assert final.get('source') == cause, frames
                        assert final['used_llm'], 'the stopped generation was reported as unused'
                        assert 'stopp' in final.get('full_response', final.get('content', '')).lower()
                        assert any(stage == 'delivery' and event == cause
                                   for stage, event, _ in rows)
                        assert len(model.snapshot()['requests']) == 1
                        if phase == 'stream':
                            assert model.peer_closed.wait(1)
                        assert daemon._llm._model_slot.acquire(blocking=False)
                        daemon._llm._model_slot.release()
            finally:
                model._stop.set()
                await runner.cleanup()

    asyncio.run(scenario())


def test_console_control_c_sends_stop_and_waits_for_the_terminal_frame():
    from prompt_toolkit.keys import Keys
    from intergen.tests.test_console_says_what_it_did_not_send import (
        _RecordingClient, _shell, _press, _settle)

    async def scenario():
        client = _RecordingClient()
        shell = _shell(client)
        shell._is_streaming = True
        shell._streaming_buffer = 'Partial answer'
        _press(shell, Keys.ControlC)
        assert not await _settle()
        assert client.frames == [{'type': 'stop'}]
        assert shell._is_streaming, 'the console claimed completion before the server replied'
        assert shell._streaming_buffer == 'Partial answer'

    asyncio.run(scenario())


def test_a_stopped_turn_starts_no_tool_at_the_dispatch_boundary():
    from intergen.interfaces.types import ToolCall, ToolResult
    from intergen.interfaces.provenance import Provenance
    from intergen.tools.run_command import RunCommandTool

    registry = ToolRegistry()
    tool = RunCommandTool()
    executed = []

    def execute(arguments):
        executed.append(arguments)
        return ToolResult(call_id='', name='run_command', content='test-host')

    tool.execute = execute
    registry.register(tool)
    stop = threading.Event()
    stop.set()
    token = bind_turn_stop(stop)
    try:
        result = registry.execute(ToolCall(
            name='run_command', arguments={'command': 'hostname'},
            source_of_request=Provenance.USER_DIRECT))
    finally:
        unbind_turn_stop(token)
    assert not executed, 'the ended turn started a tool'
    assert not result.executed and not result.success
    assert result.outcome == 'turn_stopped'
    assert result.refusal and not result.blocked


@pytest.mark.parametrize('surface', ['branded', 'zenity'])
def test_a_pending_review_receives_the_turns_stop(surface, monkeypatch):
    from types import SimpleNamespace
    from intergen import consent_dialog, review_modal
    from intergen.interfaces.types import ToolCall
    from intergen.interfaces.provenance import Provenance
    from intergen.tool_registry import REVIEW_ENDED

    stop = threading.Event()
    call = ToolCall(name='run_command', arguments={'command': 'hostname'},
                    source_of_request=Provenance.USER_DIRECT)
    decision = SimpleNamespace(effective_provenance=Provenance.USER_DIRECT,
                               reason='test review', needs_pkexec=False)

    def wait(*args, **kwargs):
        stopped = kwargs.get('should_stop')
        assert callable(stopped), 'the review was not given its turn cancellation'
        assert not stopped()
        stop.set()
        assert stopped()
        return consent_dialog.WITHDRAWN if surface == 'branded' else None

    token = bind_turn_stop(stop)
    try:
        if surface == 'branded':
            monkeypatch.setattr(consent_dialog, '_run_dialog', wait)
            result = consent_dialog.run_review_dialog(call, decision)
        else:
            monkeypatch.setattr(review_modal.shutil, 'which', lambda name: '/test/zenity')
            monkeypatch.setattr(review_modal, '_format_modal_body', lambda *args: 'Test')
            monkeypatch.setattr(review_modal, 'review_header', lambda *args: 'Test')
            monkeypatch.setattr(consent_dialog, 'run_bounded', wait)
            result = review_modal._prompt_review_zenity(call, decision, '', '', '')
    finally:
        unbind_turn_stop(token)
    assert result == REVIEW_ENDED


def test_the_shipped_page_stop_button_sends_stop_and_waits_for_the_reply():
    from intergen.tests.web_page_harness import NODE, connected, pane_texts, run_page
    if not NODE:
        pytest.skip('node is required to run the shipped page')
    record = run_page(connected() + [
        {'type': ASK},
        {'server': {'type': 'turn_ack', 'turn_id': 'stop-turn'}},
        {'server': {'type': 'stream_start', 'turn_id': 'stop-turn'}},
        {'server': {'type': 'stream_token', 'turn_id': 'stop-turn', 'token': 'Partial answer'}},
        {'inspect': '#btn-stop'},
        {'click': '#btn-stop'},
        {'mark': 'stop sent'},
        {'server': {'type': 'stream_end', 'turn_id': 'stop-turn',
                    'source': 'stopped-by-user', 'full_response': 'Stopped at your request.'}},
        {'inspect': '#btn-stop'},
    ])
    assert {'type': 'stop'} in record['sent']
    assert 'hidden' not in record['inspected'][0]['classes']
    assert pane_texts(record['marks'][0]['pane']) == [ASK]
    assert pane_texts(record['pane']) == [ASK, 'Stopped at your request.']
    assert 'hidden' in record['inspected'][1]['classes']


def test_stopping_a_turn_keeps_an_unrelated_review_open():
    from intergen.llm import TurnStop
    from intergen.web_server import ConnectionContext, WebServer

    async def scenario():
        active, unrelated = TurnStop(), TurnStop()
        ctx = ConnectionContext(client_id='review-ownership', source_interface='web', ws=None)
        ctx.turn_stop = active
        own = asyncio.get_running_loop().create_future()
        other = asyncio.get_running_loop().create_future()
        ctx.open_gates.update(own=own, other=other)
        ctx.gate_stops.update(own=active, other=unrelated)
        assert WebServer()._request_turn_stop(ctx, 'stopped-by-user')
        assert own.result() == 'deny'
        assert not other.done() and not unrelated.is_set()
        other.cancel()

    asyncio.run(scenario())


def test_a_turn_stopped_while_waiting_for_the_router_starts_no_route(monkeypatch):
    from intergen.llm import TurnStop
    from unittest.mock import Mock
    router = ConversationRouter(
        tool_registry=ToolRegistry(), semantic_matcher=SemanticMatcher(embedder=None),
        llm=LLMRouter(), hardware_tier=HardwareTierLevel.TIER_1, lock_dispatch=True)
    route = Mock(side_effect=AssertionError('an ended turn entered the route'))
    monkeypatch.setattr(router, '_route_impl', route)
    stop = TurnStop()
    stop.cancel('stopped-by-user')
    token = bind_turn_stop(stop)
    try:
        reply = router.route('what is my hostname', conversation=router.new_conversation())
    finally:
        unbind_turn_stop(token)
    assert not route.called
    assert reply.source == 'stopped-by-user' and reply.handled


def test_a_stop_keeps_the_receipt_of_a_tool_that_already_finished():
    from unittest.mock import MagicMock, patch
    from intergen.interfaces.types import RouteResult, ToolCall
    from intergen.interfaces.provenance import Provenance
    from intergen.llm import bound_turn_stop
    from intergen.web_server import ConnectionContext, WebServer
    from intergen.tests.test_zz192_p1_05b_conversation_transition_ends_consent import (
        _OneTool, _RecordingWS, _model_router)

    class Model(LLMRouter):
        def stream_with_tools(self, *args, **kwargs):
            yield ToolCall(name='system_info', arguments={}, call_id='finished-tool',
                           source_of_request=Provenance.USER_DIRECT)

    class Tools(_OneTool):
        def get_tool(self, _name):
            # The call reads this machine, and its tool declares so.
            from intergen.tests.declared_tools import STAYS
            return STAYS

        def execute(self, call, **kwargs):
            result = super().execute(call, **kwargs)
            bound_turn_stop().cancel('stopped-by-user')
            return result

    async def scenario():
        llm = Model()
        router = _model_router(llm)
        tools = Tools()
        # The router's gate reads the panel's registry, as the daemon hands both
        # the one registry: its tools declare whether a call leaves the machine.
        router._tools = tools
        panel = WebServer(router=router, llm=llm, tools=tools, governance=None)
        panel._sessions = MagicMock()
        panel._sessions.list_sessions.return_value = []
        ctx = ConnectionContext(client_id='finished-tool', source_interface='web',
                                ws=_RecordingWS(), conversation=router.new_conversation())

        async def serve(tab, data):
            await panel._stream_llm_response(
                tab, 'finished-tool', data['content'],
                RouteResult(source='llm_tools', handled=False))

        panel._handle_client_message = serve
        await panel._run_turn(ctx, {'type': 'message', 'content': 'how much memory is free?'})
        frames = ctx.ws.sent
        receipts = [frame for frame in frames if frame.get('type') == 'tool_executed']
        assert len(receipts) == 1, 'STOP discarded the receipt of an executed tool'
        assert receipts[0]['success'] and _OneTool.OUTPUT in receipts[0]['summary']
        end = next(frame for frame in frames if frame.get('type') == 'stream_end')
        assert end['source'] == 'stopped-by-user'
        assert frames.index(receipts[0]) < frames.index(end)

    # The stand-in answers the one tool call above and nothing else. Every other
    # request of the model client is refused at the client's transport and
    # recorded, so a change in the turn's path fails this case instead of
    # reaching a model server on the default endpoint. The record is read
    # first, even when the scenario fails: a model call names the change.
    requests = []

    def refuse(request, *, timeout):
        requests.append(request.full_url)
        raise AssertionError('unexpected model call to ' + request.full_url)

    with patch('intergen.llm._open_model_request', refuse):
        try:
            asyncio.run(scenario())
        finally:
            assert requests == [], (
                'the turn made a model call the stand-in does not answer: %r' % requests)


if __name__ == '__main__':
    assert sys.argv[1:] in (['--bus-stop-scenario'], ['--cli-stop-scenario'],
                            ['--bus-stream-stop-scenario'])
    _bus_stop_scenario(client_key=sys.argv[1] == '--cli-stop-scenario',
                       phase='stream' if sys.argv[1] == '--bus-stream-stop-scenario'
                       else 'headers')
