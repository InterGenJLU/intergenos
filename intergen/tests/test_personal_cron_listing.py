# SPDX-License-Identifier: GPL-3.0-or-later
"""The assistant can read timers, which are distinct from the user's cron table."""

from unittest.mock import patch

import pytest

from intergen.interfaces.types import ToolResult
from intergen.safety import SafetyTier, classify_command
from intergen.tests.test_requested_changes import machine


@pytest.mark.parametrize("question", [
    "List my cron jobs", "Show me my crontab.", "Please list my scheduled cron jobs",
    "Can you show my cron entries?", "Could you list my cron jobs, please?",
])
def test_listing(machine, question):
    machine._fresh("")
    with patch.object(machine.router, "_readonly_available", return_value=True):
        reply = machine.router.route(question)
    assert machine.calls == [["run_command", {"command": "systemctl list-timers --no-pager"}]]
    assert "crontab -l" in reply.text and "terminal" in reply.text
    assert "separate" in reply.text and "ok" in reply.text and not machine.model_calls["n"]
    assert reply.answer_linkage.kind == "dispatch"
    assert reply.tool_calls[0].call_id == reply.answer_linkage.call_id


def test_absent(machine):
    machine._fresh("")
    with patch.object(machine.router, "_readonly_available", return_value=False):
        reply = machine.router.route("List my cron jobs")
    assert "find a cron tool" in reply.text and "systemctl list-timers" in reply.text
    assert not machine.calls and not machine.model_calls["n"]


def test_no_access_is_not_an_empty_schedule(machine):
    machine._fresh("")
    failed = ToolResult("id", "run_command", "access denied", success=False)
    with patch.object(machine.router, "_readonly_available", return_value=True), \
            patch.object(machine.router._tools, "execute", return_value=failed):
        reply = machine.router.route("List my cron jobs")
    assert "couldn't read" in reply.text and "crontab -l" in reply.text
    assert not machine.model_calls["n"]


def test_the_schedule_stays_protected():
    assert classify_command("systemctl list-timers --no-pager") is SafetyTier.AUTO
    for name in ("crontab", "fcrontab"):
        for tail in (" -l", " -e", " -r", " -l other", " -u other -l"):
            assert classify_command(name + tail) is not SafetyTier.AUTO
