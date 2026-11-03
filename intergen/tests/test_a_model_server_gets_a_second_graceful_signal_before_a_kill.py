# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A child gets another graceful signal without extending the stop budget."""

from contextlib import contextmanager
from pathlib import Path
import signal
import subprocess
import sys
import time
from unittest import mock

from intergen import llama_manager


CHILD = r"""
from pathlib import Path
import signal
import sys

record, ready, mode = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
received = 0

def stop(signum, frame):
    global received
    received += 1
    with record.open('a') as out:
        out.write(str(signum) + '\n')
    if mode == 'first' or (mode == 'second' and received > 1):
        sys.exit(0)

signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)
ready.write_text('ready')
while True:
    signal.pause()
"""


@contextmanager
def child_manager(tmp_path: Path, mode: str):
    record = tmp_path / 'signals'
    ready = tmp_path / 'ready'
    child = subprocess.Popen(
        [sys.executable, '-u', '-c', CHILD, str(record), str(ready), mode],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    manager = llama_manager.LlamaManager()
    manager._process = child
    deadline = time.monotonic() + 5
    try:
        while not ready.exists():
            assert child.poll() is None, 'stand-in exited before readiness'
            assert time.monotonic() < deadline, 'stand-in never became ready'
            time.sleep(0.01)
        with mock.patch.object(llama_manager, 'SHUTDOWN_TIMEOUT', 0.4), \
                mock.patch.object(llama_manager, 'GPU_TEARDOWN_BUDGET_S', 1):
            yield manager, child, record
    finally:
        if child.poll() is None:
            child.kill()
        child.wait(timeout=2)


def test_a_child_that_ignores_its_first_signal_exits_without_a_kill(tmp_path):
    with child_manager(tmp_path, 'second') as (manager, child, record):
        manager.stop()
        assert child.returncode == 0
        received = [int(line) for line in record.read_text().splitlines()]
        assert len(received) == 2
        assert all(s in (signal.SIGTERM, signal.SIGINT) for s in received)
        assert manager._process is None


def test_a_child_that_exits_on_the_first_signal_gets_no_retry(tmp_path):
    with child_manager(tmp_path, 'first') as (manager, child, record):
        manager.stop()
        assert child.returncode == 0
        assert len(record.read_text().splitlines()) == 1


def test_a_child_that_ignores_both_signals_is_still_reaped(tmp_path):
    with child_manager(tmp_path, 'never') as (manager, child, record):
        started = time.monotonic()
        manager.stop()
        assert child.returncode == -signal.SIGKILL
        assert time.monotonic() - started < 2
        assert record.read_text()
        assert manager._process is None
