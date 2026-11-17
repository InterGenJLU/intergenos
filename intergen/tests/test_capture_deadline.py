# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The capture's connection, request and cleanup share its declared budget."""

import os
import socket
import subprocess
import sys
import textwrap
import threading
import time
from unittest import mock

import pytest

from intergen.tests import screenshot_portal_double as portal
from intergen.tools import take_screenshot as ts


def test_a_slow_close_cannot_start_a_new_portal_wait():
    class SlowClose(portal.PortalDouble):
        def _on_request(self, conn, sender, path, iface, method, params, invocation):
            self.closed.append(path)
            self.pending = invocation
            # Keep the call open, as an unresponsive portal can do. The case
            # releases it after measuring the caller, never a real dialog.

    bus = portal.PrivateBus()
    peer = SlowClose(bus)
    peer.start()
    client = bus.connect()
    peer.reset(portal.Answer(silent=True))
    try:
        with mock.patch.object(ts, '_session_bus', return_value=client), \
                mock.patch.object(ts, 'SCREENSHOT_TIMEOUT_MS', 300):
            started = time.monotonic()
            with pytest.raises(RuntimeError) as caught:
                ts._capture_screenshot_via_portal()
            elapsed = time.monotonic() - started
        assert elapsed < 0.5, elapsed
        assert len(peer.closed) == 1
        assert 'closing the request failed' in str(caught.value)
        assert 'may still be on screen' in str(caught.value)
    finally:
        if hasattr(peer, 'pending'):
            peer.pending.return_value(None)
        client.close_sync(None)
        peer.stop()
        bus.close()


def test_webcam_preparation_consumes_the_capture_budget(tmp_path):
    clock = [0.0]
    original = ts.tempfile.NamedTemporaryFile
    waits = []

    def prepare(**kwargs):
        clock[0] += 4.0
        return original(dir=tmp_path, **kwargs)

    def run(argv, **kwargs):
        waits.append(kwargs['timeout'])
        clock[0] += kwargs['timeout']
        raise subprocess.TimeoutExpired(argv, kwargs['timeout'])

    with mock.patch.object(ts.time, 'monotonic', side_effect=lambda: clock[0]), \
            mock.patch.object(ts.tempfile, 'NamedTemporaryFile', side_effect=prepare), \
            mock.patch.object(ts.subprocess, 'run', side_effect=run):
        with pytest.raises(subprocess.TimeoutExpired):
            ts._capture_webcam('fswebcam')
    assert waits == [6.0]
    assert clock[0] == ts.WEBCAM_TIMEOUT_SECONDS


def test_a_capture_naming_a_pipe_does_not_wait_for_its_writer(tmp_path):
    path = tmp_path / 'capture.png'
    os.mkfifo(path)
    with pytest.raises(RuntimeError, match='not a regular file'):
        ts._read_capture(path, time.monotonic() + 1)


def test_connecting_to_an_unresponsive_bus_has_the_same_deadline(monkeypatch):
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory(prefix='bus-') as directory:
        address = str(Path(directory) / 's')
        ready = threading.Event()
        release = threading.Event()

        def serve(listener):
            listener.settimeout(2)
            peer, _ = listener.accept()
            with peer:
                ready.set()
                release.wait(2)

        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(address)
            listener.listen(1)
            worker = threading.Thread(target=serve, args=(listener,))
            worker.start()
            monkeypatch.setenv('DBUS_SESSION_BUS_ADDRESS', 'unix:path=' + address)
            try:
                # Gio caches a shared connection in each process. Use a fresh
                # interpreter so an earlier case cannot supply that connection.
                code = textwrap.dedent("""\
                    import time
                    from gi.repository import GLib
                    from intergen.tools import take_screenshot as ts

                    started = time.monotonic()
                    try:
                        ts._session_bus(started + 0.2)
                    except GLib.Error:
                        elapsed = time.monotonic() - started
                        assert elapsed < 0.5, elapsed
                    else:
                        raise AssertionError('the unresponsive bus connected')
                """)
                environment = dict(os.environ)
                environment['PYTHONPATH'] = str(Path(ts.__file__).resolve().parents[2])
                result = subprocess.run(
                    [sys.executable, '-c', code], env=environment,
                    capture_output=True, text=True, timeout=5)
                assert result.returncode == 0, result.stdout + result.stderr
                assert ready.is_set()
            finally:
                release.set()
                worker.join(3)
            assert not worker.is_alive()
