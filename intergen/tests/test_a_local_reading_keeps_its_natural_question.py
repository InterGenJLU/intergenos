# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Existing value questions retain their code-owned reading."""
import pytest
from unittest import mock
from intergen.tests.test_a_declined_foreign_object_is_answered_by_the_code import _Elsewhere

QUESTIONS = ('what time is it exactly', 'what time is it anyway', 'what time is it then', "what's the date exactly", "what's the date anyway", "what's the date then", "what's today's date exactly", "what's today's date anyway", "what's today's date then", 'show me the time', 'show me the time, please', 'show me the time, thanks', 'show me the time please', 'show me the time exactly', 'show me the time anyway', 'show me the time on this machine', 'show me the time on my computer', 'show me the time then', 'current memory usage on this machine', 'current memory usage on my computer', 'am I running low on disk space', 'am I running low on disk space, please', 'am I running low on disk space, thanks', 'am I running low on disk space please', 'am I running low on disk space exactly', 'am I running low on disk space on this machine', 'am I running low on disk space on my computer', 'am I running low on memory on this machine', 'am I running low on memory on my computer', 'room left on my disk', 'room left on my disk, please', 'room left on my disk, thanks', 'room left on my disk please', 'room left on my disk exactly', 'room left on my disk on this machine', 'room left on my disk on my computer', 'is there room left on my disk', 'is there room left on my disk, please', 'is there room left on my disk, thanks', 'is there room left on my disk please', 'is there room left on my disk exactly', 'is there room left on my disk on this machine', 'is there room left on my disk on my computer', 'any updates available on this machine', 'any updates available on my computer', 'what time is it, please?', "what's my boot time?", 'list the printers configured on this machine')

@pytest.mark.parametrize('question', QUESTIONS)
def test_the_value_question_keeps_its_code_answer(question):
    case = _Elsewhere()
    with mock.patch.dict('intergen.tests.test_a_declined_foreign_object_is_answered_by_the_code._PRINTS', {
        'df -h': 'Filesystem Size Used Avail Use% Mounted on\n/dev/sda1 100G 40G 60G 40% /\n',
        'lpstat -p': 'printer office is idle. enabled since Thu\n',
    }):
        result = case._asked_once(question)
    if 'printers' in question:
        # This listing uses the model to present the read result at the control
        # tree; preserve the read rather than requiring a new renderer.
        assert case.dispatched == [('run_command', {'command': 'lpstat -p'})]
    else:
        assert not case.asked, (question, case.dispatched, result.text)
    assert result.handled
