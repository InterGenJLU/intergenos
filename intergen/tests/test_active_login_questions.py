# SPDX-License-Identifier: GPL-3.0-or-later
"""An unreadable session source must not invite a guess about the current users."""

from unittest.mock import Mock

import pytest

from intergen.class_routes import logins, this_system
from intergen.tests.test_requested_changes import machine
from intergen.tests.test_what_this_system_is_and_who_is_logged_in_is_told_in_words import _session


@pytest.fixture
def records(monkeypatch):
    absent = {"status": "not present", "readings": [], "errors": []}
    record, manager = Mock(return_value=absent), Mock(return_value=absent)
    monkeypatch.setattr(this_system.sessions, "read", record)
    monkeypatch.setattr(this_system.sessions, "managed", manager)
    return record, manager


@pytest.mark.parametrize("question", [
    "Who is logged in?", "Who's signed in?", "Who else is logged in?",
    "Is anyone else logged in?", "Who is using this computer?",
    "Who is logged in right now?", "List logged in users",
    "Who is signed in to this machine?", "Is anybody logged in?",
    "Show me who's logged in", "Who else is using my computer?",
    "Which users are logged in?",
])
def test_unavailable_and_current_sessions(machine, records, question):
    machine._fresh("")
    reply = machine.router.route(question)
    assert "couldn't read" in reply.text and "loginctl list-sessions" in reply.text
    assert not machine.calls and not machine.model_calls["n"]
    machine._fresh("")
    records[1].return_value = {"status": "ok", "errors": [], "readings": [
        _session("guest"), _session("ending", state="closing"), _session("service", kind="manager")]}
    reply = machine.router.route(question)
    assert "guest" in reply.text and "ending" not in reply.text and "service" not in reply.text
    assert not machine.calls and not machine.model_calls["n"]


def test_person_can_forbid_the_session_query(machine, records):
    machine._fresh("")
    answer = machine.router.route("Who is logged in? Don't run any commands.")
    for source in records:
        source.assert_not_called()
    assert "ran nothing" in answer.text and not machine.calls


def test_a_history_reading_can_still_identify_a_missing_snapshot(machine, records, monkeypatch):
    absent = {"status": "not present", "readings": [], "errors": []}
    service = Mock(return_value=absent)
    monkeypatch.setattr(logins.unit, "read", service)
    monkeypatch.setattr(logins.ssh, "read", Mock(return_value=absent))
    monkeypatch.setattr(logins.logins, "read", Mock(return_value=absent))
    machine._fresh("")
    reply = machine.router.route("Is anyone trying to log in?")
    service.assert_called_once_with("/", "sshd.service")
    assert "Who is logged in now I have not read." in reply.text
    assert this_system._logins(machine.router) is None
