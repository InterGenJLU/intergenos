# SPDX-License-Identifier: GPL-3.0-or-later
"""Activity ends with its request; refusing another send leaves it active."""

import asyncio
from unittest import mock

import pytest

from intergen.tests.test_console_pending_requests import hud, press_stop
from intergen.tests.test_console_says_what_it_did_not_send import (
    _RecordingClient, _shell, _settle,
)
from intergen.tests.test_web_pending_label import run_page_record
from intergen.tests.test_zz192_p2_21 import _chat_text


BUSY = {
    "type": "error", "code": "busy",
    "message": "I'm still working on your previous message — give me just a moment.",
}
SELECTORS = ("#thinking-indicator", "#streaming-container", "#btn-stop")


def page_start(phase):
    steps = [{"classes": {
        "#thinking-indicator": "hidden",
        "#streaming-container": "hidden",
        "#btn-stop": "primary-btn hidden",
    }}, {"type": "first"}, {"server": {"type": "turn_ack", "turn_id": "first"}}]
    if phase == "partial":
        steps += [{"server": {"type": "stream_start", "turn_id": "first"}},
                  {"server": {"type": "stream_token", "token": "partial "}}]
    return steps


def visible(seen):
    return "hidden" not in seen["classes"].split()


@pytest.mark.parametrize("event,phase,selector", [
    ("disconnected", "acknowledged", "#thinking-indicator"),
    ("disconnected", "acknowledged", "#btn-stop"),
    ("disconnected", "partial", "#streaming-container"),
    ("disconnected", "partial", "#btn-stop"),
    ("response", "partial", "#streaming-container"),
    ("busy", "acknowledged", "#thinking-indicator"),
    ("busy", "acknowledged", "#btn-stop"),
    ("busy", "partial", "#streaming-container"),
    ("busy", "partial", "#btn-stop"),
])
def test_the_page_matches_the_event_that_ended_or_refused_a_request(event, phase, selector):
    steps = page_start(phase) + [{"inspect": selector}]
    if event == "disconnected":
        steps += [{"close_from_server": True}]
    elif event == "response":
        steps += [{"server": {"type": "response", "content": "complete"}}]
    else:
        steps += [{"type": "second"}, {"server": BUSY}]
    steps += [{"inspect": selector}]
    if event == "busy":
        steps += [{"click": "#btn-stop"},
                  {"server": {"type": "stream_end", "full_response": "complete"}},
                  *[{"inspect": item} for item in SELECTORS]]
    logs = [["error", "InterGen error [busy]: " + BUSY["message"]]] if event == "busy" else []
    record = run_page_record(steps, expected_logs=logs)
    before, after = record["inspected"][:2]
    assert visible(before), (event, phase, selector, before)
    assert visible(after) == (event == "busy"), (event, phase, selector, after)
    if event == "disconnected":
        assert any("Connection to InterGen was lost before the reply finished." in item["text"]
                   for item in record["pane"])
        if phase == "partial":
            assert any("partial" in item["text"] for item in record["pane"])
    if event == "busy":
        assert {"type": "stop"} in record["sent"]
        assert not any(visible(item) for item in record["inspected"][2:])
        assert any(BUSY["message"] in item["text"] for item in record["pane"])


@pytest.mark.parametrize("phase", ["acknowledged", "partial"])
def test_a_console_busy_refusal_preserves_the_first_request_and_stop(phase):
    client = _RecordingClient()
    shell = _shell(client)

    async def run():
        await shell._on_user_input("first")
        await shell._process_server_message({"type": "turn_ack", "turn_id": "first"})
        if phase == "partial":
            await shell._process_server_message({"type": "stream_start", "turn_id": "first"})
            await shell._process_server_message({"type": "stream_token", "token": "partial "})
        assert "thinking..." in hud(shell)
        await shell._on_user_input("second")
        await shell._process_server_message(BUSY)
        assert "thinking..." in hud(shell)
        if phase == "partial":
            assert "partial █" in _chat_text(shell)
        assert shell._messages[-1]["content"] == BUSY["message"]
        app = mock.Mock()
        press_stop(shell, app)
        assert await _settle() == []
        app.exit.assert_not_called()
        assert client.frames[-1] == {"type": "stop"}
        await shell._process_server_message({"type": "stream_end", "full_response": "complete"})
        assert "thinking..." not in hud(shell)
        assert "partial █" not in _chat_text(shell)
        press_stop(shell, app)
        app.exit.assert_called_once_with()

    asyncio.run(run())


def test_a_busy_frame_alone_does_not_invent_an_active_console_request():
    shell = _shell(_RecordingClient())
    asyncio.run(shell._process_server_message(BUSY))
    assert "thinking..." not in hud(shell)
    app = mock.Mock()
    press_stop(shell, app)
    app.exit.assert_called_once_with()


def test_a_busy_frame_alone_does_not_invent_an_active_page_request():
    steps = [{"classes": {selector: "hidden" for selector in SELECTORS}},
             {"server": BUSY}, *[{"inspect": selector} for selector in SELECTORS]]
    record = run_page_record(steps, expected_logs=[[
        "error", "InterGen error [busy]: " + BUSY["message"],
    ]])
    assert not any(visible(item) for item in record["inspected"])
