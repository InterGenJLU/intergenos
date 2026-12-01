# SPDX-License-Identifier: GPL-3.0-or-later
"""Clients show the error message, retain its code in logs, and keep the entry."""

import asyncio
import json
import logging
from pathlib import Path
import subprocess
import tempfile

import pytest

from intergen.tests.test_console_says_what_it_did_not_send import _RecordingClient, _shell
from intergen.tests.web_page_harness import APP_JS, HARNESS, NODE, connected

MESSAGE = "Please try asking again."
FRAME = {"type": "error", "code": "route_timeout", "message": MESSAGE}
LOG = "InterGen error [route_timeout]: " + MESSAGE


@pytest.mark.parametrize("message", [MESSAGE, ""])
def test_console_shows_the_message_without_a_code_prefix(message):
    shell = _shell(_RecordingClient())
    asyncio.run(shell._process_server_message({**FRAME, "message": message}))
    assert shell._messages[-1]["content"] == (message or "An error occurred")


def test_console_logs_the_error_code(caplog):
    shell = _shell(_RecordingClient())
    with caplog.at_level(logging.ERROR, logger="intergen.console.shell"):
        asyncio.run(shell._process_server_message(dict(FRAME)))
    assert [record.getMessage() for record in caplog.records
            if record.name == "intergen.console.shell"] == [LOG]


def error_page(wait=0):
    # Read the existing whole-page instrument's complete record. Each case
    # checks its visible fact first, then the exact expected diagnostic.
    assert NODE, "node is required to run the shipped page"
    steps = connected() + [{"type": "hello"}, {"server": FRAME},
                           {"wait": wait}, {"inspect": "#banner-container"}]
    with tempfile.TemporaryDirectory(prefix="client-error-") as directory:
        plan = Path(directory) / "plan.json"
        plan.write_text(json.dumps({"steps": steps, "token": "fixture-token"}))
        result = subprocess.run([NODE, str(HARNESS), str(APP_JS), str(plan)],
                                text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_web_error_message_is_still_in_the_pane_after_the_banner_fade():
    record = error_page(wait=10400)
    texts = [line["text"] for line in record["pane"]]
    assert MESSAGE in texts
    assert "hello" in texts
    assert not any("route_timeout" in text for text in texts)
    assert record["logged"] == [["error", LOG]]


def test_web_error_code_is_logged_without_entering_the_notice():
    record = error_page()
    assert record["logged"] == [["error", LOG]]
    visible = [line["text"] for line in record["pane"]] + [line["text"] for line in record["banners"]]
    assert MESSAGE in visible
    assert not any("route_timeout" in text for text in visible)
