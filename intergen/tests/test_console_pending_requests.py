# SPDX-License-Identifier: GPL-3.0-or-later
"""The console shows a request until it ends and sends Stop while pending."""

import asyncio
from types import SimpleNamespace
from unittest import mock

from prompt_toolkit.keys import Keys
import pytest

from intergen.tests.test_console_says_what_it_did_not_send import (
    _RecordingClient, _shell, _settle, CLOSING, GATE_PROMPT,
)


def hud(shell):
    return "".join(part[1] for part in shell._render_hud())


def press_stop(shell, app):
    for binding in shell._app.key_bindings.get_bindings_for_keys((Keys.ControlC,)):
        binding.handler(SimpleNamespace(app=app))


@pytest.mark.parametrize("entry", ["send", "ack"])
def test_a_pending_request_is_visible_before_content(entry):
    shell = _shell(_RecordingClient())

    async def run():
        if entry == "send":
            await shell._on_user_input("hello")
        else:
            await shell._process_server_message({"type": "turn_ack", "turn_id": "t1"})
        assert "thinking..." in hud(shell)

    asyncio.run(run())


@pytest.mark.parametrize("terminal", [
    {"type": "response", "content": "done"},
    {"type": "stream_end", "full_response": "done"},
    {"type": "error", "code": "route_timeout", "message": "Please try again."},
    {"type": "disconnected"},
    {"type": "buffer_cleared"},
])
def test_each_terminal_frame_ends_the_pending_mark(terminal):
    shell = _shell(_RecordingClient())

    async def run():
        await shell._on_user_input("hello")
        await shell._process_server_message({"type": "turn_ack", "turn_id": "t1"})
        assert "thinking..." in hud(shell)
        await shell._process_server_message(terminal)
        assert "thinking..." not in hud(shell)
        app = mock.Mock()
        press_stop(shell, app)
        app.exit.assert_called_once_with()

    asyncio.run(run())


def test_control_c_sends_stop_during_the_acknowledged_wait():
    client = _RecordingClient()
    shell = _shell(client)

    async def run():
        await shell._on_user_input("hello")
        await shell._process_server_message({"type": "turn_ack", "turn_id": "t1"})
        app = mock.Mock()
        press_stop(shell, app)
        assert await _settle() == []
        assert client.frames == [{"type": "message", "content": "hello"}, {"type": "stop"}]
        app.exit.assert_not_called()
        assert "thinking..." in hud(shell)

    asyncio.run(run())


def test_a_failed_send_leaves_no_pending_mark():
    shell = _shell(_RecordingClient(fail=CLOSING))
    asyncio.run(shell._on_user_input("hello"))
    assert "thinking..." not in hud(shell)
    app = mock.Mock()
    press_stop(shell, app)
    app.exit.assert_called_once_with()


def test_stream_and_tool_text_still_reach_the_indicator():
    shell = _shell(_RecordingClient())

    async def run():
        await shell._process_server_message({"type": "stream_start"})
        assert "thinking..." in hud(shell)
        await shell._process_server_message({"type": "tool_progress", "text": "Reading the device"})
        assert "Reading the device" in hud(shell)
        await shell._process_server_message({"type": "stream_end", "full_response": "done"})
        assert "Reading the device" not in hud(shell)

    asyncio.run(run())


def test_a_consent_wait_keeps_the_request_pending():
    client = _RecordingClient()
    shell = _shell(client)

    async def run():
        await shell._on_user_input("hello")
        await shell._process_server_message(dict(GATE_PROMPT))
        assert "thinking..." in hud(shell)
        app = mock.Mock()
        press_stop(shell, app)
        assert await _settle() == []
        assert client.frames[-1] == {"type": "stop"}
        app.exit.assert_not_called()

    asyncio.run(run())


@pytest.mark.parametrize("terminal", [
    {"type": "response", "content": "done"},
    {"type": "disconnected"},
])
def test_partial_text_has_no_live_cursor_after_the_request_ends(terminal):
    from intergen.tests.test_zz192_p2_21 import _chat_text

    shell = _shell(_RecordingClient())

    async def run():
        await shell._process_server_message({"type": "stream_start"})
        await shell._process_server_message({"type": "stream_token", "token": "partial "})
        assert "partial █" in _chat_text(shell)
        await shell._process_server_message(terminal)
        assert "partial" in _chat_text(shell)
        assert "partial █" not in _chat_text(shell)

    asyncio.run(run())
