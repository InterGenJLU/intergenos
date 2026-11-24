# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Exercise the packaged stop policy through a real user service manager."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid

import pytest


PROCESS = r"""
import json
from pathlib import Path
import signal
import subprocess
import sys
import time

root, mode, role = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
if role == 'child':
    deadline = None
    interrupted_again = False
    def stop(signum, frame):
        global deadline, interrupted_again
        with (root / 'signals').open('a') as out:
            out.write(str(signum) + '\n')
        if mode == 'orphan':
            return
        if deadline is None:
            deadline = time.monotonic() + 0.25
        else:
            interrupted_again = True
    signal.signal(signal.SIGTERM, stop)
    (root / 'child-ready').write_text('ready')
    while True:
        if deadline is not None and not interrupted_again and time.monotonic() >= deadline:
            sys.exit(0)
        time.sleep(0.01)
else:
    stopping = False
    def stop(signum, frame):
        global stopping
        stopping = True
    signal.signal(signal.SIGTERM, stop)
    child = subprocess.Popen([sys.executable, __file__, str(root), mode, 'child'])
    deadline = time.monotonic() + 5
    while not (root / 'child-ready').exists():
        assert child.poll() is None and time.monotonic() < deadline
        time.sleep(0.01)
    (root / 'ready').write_text(str(child.pid))
    while not stopping:
        time.sleep(0.01)
    if mode != 'orphan':
        time.sleep(0.05)
        child.terminate()
        try:
            child.wait(timeout=0.7)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=2)
    (root / 'result').write_text(json.dumps({'child_pid': child.pid, 'child_status': child.returncode}))
"""


def packaged_policy():
    source = Path(__file__).resolve().parents[2] / 'packages/ai/intergen/build.sh'
    if not source.is_file():
        pytest.skip('packaging source is not present in this installation')
    match = re.search(r"<<\s*'SERVICE'\n(.*?)\nSERVICE\b", source.read_text(), re.S)
    assert match, 'packaged user service was not found'
    values = {}
    for line in match.group(1).splitlines():
        key, separator, value = line.strip().partition('=')
        if separator and key in ('KillMode', 'SendSIGKILL'):
            values[key] = value
    return values


def stop_service(tmp_path, mode):
    systemctl = shutil.which('systemctl')
    systemd_run = shutil.which('systemd-run')
    if not systemctl or not systemd_run:
        pytest.skip('systemd user service tools are not installed')
    question = [systemctl, '--user', 'show', '--property=Version']
    # The suite's floor is asked first: under it the person's user manager is
    # refused, never asked (intergen/tests/private_session_bus.py).
    from intergen.tests import private_session_bus
    refused = private_session_bus.refuses(question)
    if refused is not None:
        pytest.skip('no user service manager is this run\'s to reach: ' + refused)
    probe = subprocess.run(question, capture_output=True, text=True, timeout=5)
    if probe.returncode:
        pytest.skip('no running user service manager: ' + probe.stderr.strip())
    script = tmp_path / 'process.py'
    script.write_text(PROCESS)
    unit = 'stop-policy-' + uuid.uuid4().hex + '.service'
    command = [systemd_run, '--user', '--collect', '--unit=' + unit,
               '--property=Type=exec', '--property=TimeoutStopSec=2s']
    command += ['--property=' + key + '=' + value
                for key, value in packaged_policy().items()]
    command += [sys.executable, str(script), str(tmp_path), mode, 'parent']
    started = False
    try:
        launch = subprocess.run(command, capture_output=True, text=True, timeout=10)
        assert launch.returncode == 0, launch.stdout + launch.stderr
        started = True
        deadline = time.monotonic() + 5
        while not (tmp_path / 'ready').exists():
            assert time.monotonic() < deadline, 'service did not become ready'
            time.sleep(0.01)
        policy = subprocess.run(
            [systemctl, '--user', 'show', unit, '--property=KillMode,SendSIGKILL'],
            capture_output=True, text=True, timeout=5)
        assert policy.returncode == 0, policy.stdout + policy.stderr
        stopped = subprocess.run([systemctl, '--user', 'stop', unit],
                                 capture_output=True, text=True, timeout=10)
        assert stopped.returncode == 0, stopped.stdout + stopped.stderr
        result = json.loads((tmp_path / 'result').read_text())
        result['policy'] = policy.stdout
        result['signals'] = (tmp_path / 'signals').read_text() if (tmp_path / 'signals').exists() else ''
        return result
    finally:
        if started:
            cleanup = subprocess.run([systemctl, '--user', 'stop', unit],
                                     capture_output=True, text=True, timeout=10)
            assert cleanup.returncode == 0 or 'not loaded' in cleanup.stderr, cleanup.stderr


def test_a_child_completes_cleanup_without_duplicate_stop_signals(tmp_path):
    result = stop_service(tmp_path, 'cleanup')
    assert result['child_status'] == 0, result
    assert len(result['signals'].splitlines()) == 1, result


def test_a_child_left_by_the_daemon_is_still_removed(tmp_path):
    result = stop_service(tmp_path, 'orphan')
    assert 'SendSIGKILL=yes' in result['policy'], result
    assert not Path('/proc', str(result['child_pid'])).exists(), result
