# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The command's client and cleanup consume one declared elapsed budget."""

import subprocess
from unittest import mock

from intergen import tool_process
from intergen.tools.run_command import RunCommandTool


def test_cleanup_cannot_add_new_waits_after_the_declared_bound():
    now = [0.0]
    waits = []
    launch = ['owned-command-peer']

    def run(argv, **kwargs):
        limit = kwargs['timeout']
        waits.append((list(argv), limit))
        if argv == launch:
            now[0] += limit
            raise subprocess.TimeoutExpired(argv, limit)
        assert argv[0] == tool_process.SYSTEMCTL
        duration = 4.0
        now[0] += min(limit, duration)
        if limit < duration:
            raise subprocess.TimeoutExpired(argv, limit)
        output = ('LoadState=loaded\nActiveState=failed\nResult=timeout\n'
                  'ExecMainCode=1\nExecMainStatus=1\n') if 'show' in argv else ''
        return subprocess.CompletedProcess(argv, 0, output, '')

    tool = RunCommandTool()
    args = {'command': 'uname -a'}
    bound = tool.run_bound_s(args)
    with mock.patch('time.monotonic', side_effect=lambda: now[0]), \
            mock.patch.object(tool_process, 'launch_argv', return_value=launch), \
            mock.patch.object(subprocess, 'run', side_effect=run):
        result = tool.execute(args)
    assert not result.success
    assert bound == 40.0
    assert now[0] <= bound, (now[0], bound, waits)
    assert [argv[2] for argv, _ in waits[1:]] == ['stop', 'show', 'reset-failed']
    assert waits[-1][1] == 2.0


def test_a_completed_command_returns_its_output_without_cleanup():
    launch = ['owned-command-peer']
    answer = subprocess.CompletedProcess(launch, 0, 'Owned output.', '')
    with mock.patch.object(tool_process, 'launch_argv', return_value=launch), \
            mock.patch.object(tool_process, 'read_launch_report', return_value=(True, '')), \
            mock.patch.object(tool_process, 'stop_unit') as stop, \
            mock.patch.object(tool_process, 'service_end') as ended, \
            mock.patch.object(subprocess, 'run', return_value=answer):
        result = RunCommandTool().execute({'command': 'uname -a'})
    assert result.success
    assert result.content == 'Owned output.'
    stop.assert_not_called()
    ended.assert_not_called()


def test_time_spent_preparing_is_not_given_to_the_command_again():
    now = [0.0]
    waits = []

    def prepare(*args, **kwargs):
        now[0] = 20.0
        return ['owned-command-peer']

    def run(argv, **kwargs):
        waits.append(kwargs['timeout'])
        now[0] += kwargs['timeout']
        raise subprocess.TimeoutExpired(argv, kwargs['timeout'])

    with mock.patch('time.monotonic', side_effect=lambda: now[0]), \
            mock.patch.object(tool_process, 'launch_argv', side_effect=prepare), \
            mock.patch.object(subprocess, 'run', side_effect=run):
        result = RunCommandTool().execute({'command': 'uname -a'})
    assert waits == [20.0]
    assert now[0] == 40.0
    assert not result.success
    assert 'after 20 seconds' in result.content
