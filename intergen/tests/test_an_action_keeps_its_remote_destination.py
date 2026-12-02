# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Destination words must not turn a remote request into a local action."""
import pytest
from intergen.tests.test_a_declined_foreign_object_is_answered_by_the_code import _Elsewhere


@pytest.mark.parametrize('closing', ('onto that server', 'to that server',
    'into that server', 'over there', 'there', 'remotely', 'remote',
    'elsewhere', 'somewhere else', 'on it', 'on 192.0.2.5', 'at 192.0.2.5',
    'on this next machine'))
@pytest.mark.parametrize('action', ('install nginx', 'run uptime'))
def test_the_named_destination_prevents_a_local_install(closing, action):
    case = _Elsewhere()
    router = case._router()
    result = case._turn(router, action + ' ' + closing)
    assert not case.dispatched, (closing, case.dispatched, result.text)
    assert router._pending_action_offer is None


def test_a_file_request_elsewhere_does_not_offer_a_local_file():
    case = _Elsewhere()
    router = case._router()
    result = case._turn(router, 'create a file called a.txt on that server')
    assert not case.dispatched
    assert router._pending_action_offer is None
    assert "I'll create" not in result.text


@pytest.mark.parametrize('question', ('Write me a web server in Python',
    'find reviews of the framework laptop online',
    'Run `pkm install firefox` — that fetches it from the mirror.'))
def test_a_content_subject_does_not_become_an_action_destination(question):
    case = _Elsewhere()
    result = case._asked_once(question)
    assert 'I only act on and read this machine' not in result.text
    assert result.source not in ('file_lifecycle', 'direct_answer')
