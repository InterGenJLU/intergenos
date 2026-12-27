# SPDX-License-Identifier: GPL-3.0-or-later
"""The process reading remains available without a system service manager."""

from unittest.mock import patch

import pytest

from intergen.class_routes import memory_use, services
from intergen.tests.test_requested_changes import machine


@pytest.mark.parametrize("question", [
    "What's running?", "What programs are running?", "Show my running processes",
    "What apps are running?", "What is running on this computer?",
    "Which applications are open?", "What is running in the background?",
    "List running programs", "What's running right now?", "What processes are running?",
    "Show me what is running", "What do I have open?",
])
def test_program_names_are_available_without_services(machine, question):
    machine._fresh("")
    sample = {"readings": [{"kind": "memory", "total_bytes": 1000, "free_bytes": 200},
                           {"kind": "program", "name": "editor", "processes": 3, "memory_bytes": 64},
                           {"kind": "program", "name": "calendar", "processes": 1, "memory_bytes": 32}],
              "errors": []}
    with patch.object(services, "of_this_machine", return_value=None), \
            patch.object(memory_use.memory, "read", return_value=sample):
        result = machine.router.route(question)
    assert "editor" in result.text and "calendar" in result.text
    if "open" in question or "background" in question:
        assert "window" in result.text
    assert not machine.model_calls["n"] and not machine.calls


def test_no_guess_when_processes_are_unreadable(machine):
    machine._fresh("")
    with patch.object(services, "of_this_machine", return_value=None), \
            patch.object(memory_use.memory, "read", return_value={"readings": [], "errors": ["denied"]}):
        result = machine.router.route("What programs are running?")
    assert "couldn't read" in result.text and "System Monitor" in result.text
    assert not machine.model_calls["n"] and not machine.calls


@pytest.mark.parametrize("text", [
    "What's running on port 443?", "Are my apps safe?", "What apps are installed?",
    "Which services are running?", "What is running slowly?", "What is running late?",
    "What processes are using the most memory?", "Stop the running programs",
])
def test_other_readings_keep_their_subject(text):
    assert memory_use.running_programs(text) is None
