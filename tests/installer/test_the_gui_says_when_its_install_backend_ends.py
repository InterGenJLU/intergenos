# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The graphical installer says so when its install backend ends without a result.

The install runs in the backend service; the Progress page learns of it only
through the backend's Progress and Complete signals. A backend that ends
before its Complete (killed, crashed, its unit stopped) sends neither again,
so a client that watches nothing else leaves the page on its last progress
line for good: Next stays off and Cancel fails. The client now watches the
backend's bus name once StartInstall has returned, and the page answers a
loss before the Complete with a failure that names the furthest phase the
backend reported and, from the partition phase on, that the disk may be
partly written; a loss after the Complete changes nothing.

The client cases run the real client on a private bus of this run's own, a
stand-in process owning the backend's name. The page cases run the real
Progress page on the real toolkit under a private headless display (the GTK
broadway backend, its socket in this run's own runtime directory), in a
subprocess, its client a stand-in; a machine without gtk4-broadwayd skips
them and says so.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

from installer.frontend.gui import dbus_client  # noqa: E402
from intergen.tests import private_session_bus as floor  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]

# --------------------------------------------------------------------------
# The real client, on a private bus
# --------------------------------------------------------------------------

_OWNER = r'''
import sys, time
from gi.repository import Gio, GLib
conn = Gio.DBusConnection.new_for_address_sync(
    sys.argv[1], Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
    | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
reply = conn.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                       "RequestName", GLib.Variant("(su)", (sys.argv[2], 4)),
                       GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, -1, None)
print(f"OWNED {reply.unpack()[0]}", flush=True)
time.sleep(60)
'''


def _iterate(seconds, until=lambda: False):
    """Run the main loop for the given time, or until until() holds."""
    loop = GLib.MainLoop()
    end = time.monotonic() + seconds

    def check():
        if until() or time.monotonic() >= end:
            loop.quit()
            return False
        return True
    GLib.timeout_add(20, check)
    loop.run()


@pytest.fixture
def bus():
    try:
        with floor.PrivateSessionBus() as b:
            yield b
    except floor.PrivateBusUnavailable as exc:
        pytest.skip(str(exc))


def _client_on(bus_address):
    client = dbus_client.ForgeInstallerClient()
    client._bus = Gio.DBusConnection.new_for_address_sync(
        bus_address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
        | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
    return client


def _owner(bus_address):
    proc = subprocess.Popen([sys.executable, "-I", "-B", "-c", _OWNER, bus_address, dbus_client.BUS_NAME],
                            stdout=subprocess.PIPE, text=True)
    line = proc.stdout.readline().strip()
    assert line == "OWNED 1", line  # 1: the primary owner
    return proc


def test_the_client_reports_the_backend_ending_once(bus):
    owner = _owner(bus.address)
    client = _client_on(bus.address)
    lost = []
    try:
        client.watch_backend(lambda: lost.append(time.monotonic()))
        _iterate(0.5)
        assert lost == [], "a live backend was reported lost"
        owner.kill()
        owner.wait(timeout=5)
        _iterate(5, until=lambda: lost)
        _iterate(0.3)
        assert len(lost) == 1, lost
    finally:
        if owner.poll() is None:
            owner.kill()
            owner.wait(timeout=5)
        owner.stdout.close()


def test_a_backend_already_gone_when_the_watch_starts_is_reported(bus):
    client = _client_on(bus.address)
    lost = []
    client.watch_backend(lambda: lost.append(1))
    _iterate(5, until=lambda: lost)
    assert lost == [1]


def test_an_unwatched_backend_is_not_reported(bus):
    owner = _owner(bus.address)
    client = _client_on(bus.address)
    lost = []
    try:
        client.watch_backend(lambda: lost.append(1))
        _iterate(0.3)
        client.unwatch_backend()
        owner.kill()
        owner.wait(timeout=5)
        _iterate(1)
        assert lost == []
    finally:
        if owner.poll() is None:
            owner.kill()
            owner.wait(timeout=5)
        owner.stdout.close()


# --------------------------------------------------------------------------
# The real Progress page, on the real toolkit
# --------------------------------------------------------------------------

_PAGE = r'''
import json, sys, time
from unittest import mock
sys.path.insert(0, sys.argv[1])
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk
Adw.init()
from installer.backend.install import PHASE_ORDER
from installer.frontend.gui.screens import progress
from installer.frontend.gui.state import InstallerState

def run_loop(seconds):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        ctx.iteration(False)
        time.sleep(0.005)

class Client:
    """Stands in for ForgeInstallerClient: keeps the page's callbacks and
    the callback it gives watch_backend."""
    def subscribe(self, on_progress=None, on_integrity_warning=None, on_complete=None):
        self.on_progress, self.on_complete = on_progress, on_complete
    def start_install(self, yaml_content, install_io, dry_run=False):
        return "install-1"
    def watch_backend(self, on_lost):
        self.on_lost = on_lost
    def unwatch_backend(self):
        self.on_lost = None
    def cancel_install(self, install_id):
        raise GLib.Error("GDBus.Error:org.freedesktop.DBus.Error.ServiceUnknown: no owner")

class Window:
    dry_run = False
    def close(self):
        pass

def page_after(phases, complete=False):
    with mock.patch("installer.frontend.gui.dbus_client.ForgeInstallerClient", Client), \
         mock.patch.object(progress.ProgressPage, "_start_backend_log_tail", lambda self: None), \
         mock.patch.object(progress.ProgressPage, "_serialize_state_yaml", staticmethod(lambda s: "stub: yaml\n")):
        state = InstallerState()
        state.to_install_io = lambda: {"disk": "/dev/vdz"}
        page = progress.ProgressPage(window=Window())
        nav = Adw.NavigationView()
        nav.add(page)
        win = Adw.Window(default_width=960, default_height=720, content=Adw.ToastOverlay(child=nav))
        win.present()
        run_loop(0.2)
        page.on_load(state)
        client = page._client
        # the callback the page armed, kept here: a loss the bus had already
        # queued when the Complete came is still delivered to it
        on_lost = getattr(client, "on_lost", None)
        total = len(PHASE_ORDER)
        for phase in phases:
            client.on_progress("install-1", phase, PHASE_ORDER.index(phase), total, f"{phase} entered")
        if complete:
            client.on_complete("install-1", {"success": True, "phase_completed": "cleanup", "warnings": [],
                                             "error_message": None, "package_fail_count": 0,
                                             "failed_packages": []})
        run_loop(0.2)
        armed = on_lost is not None
        if armed:
            on_lost()
        run_loop(0.3)
        row = {"armed": armed, "status": page._status_label.get_label(),
               "next": page.next_button.get_sensitive(),
               "failed": bool(state.install_failed), "completed": bool(getattr(state, "install_completed", False)),
               "error": state.install_error_message}
        win.destroy()
        return row

order = PHASE_ORDER
report = {
    "partition": page_after(order[:order.index("partition") + 1]),
    "packages": page_after(order[:order.index("packages") + 1]),
    "verify": page_after(order[:order.index("verify") + 1]),
    "after-complete": page_after(order, complete=True),
}
print("REPORT " + json.dumps(report), flush=True)
'''


class _Broadway:
    """gtk4-broadwayd on a display of this run's own, its socket in a fresh
    runtime directory; never a display the person may be logged into."""

    def __init__(self):
        self.proc = None
        self._runtime = None

    def __enter__(self):
        exe = shutil.which("gtk4-broadwayd")
        if exe is None:
            pytest.skip("gtk4-broadwayd is not installed here, so the Progress "
                        "page cannot be built headlessly on this machine")
        self._runtime = tempfile.mkdtemp(prefix="igos-bw-")
        os.chmod(self._runtime, 0o700)
        self.proc = subprocess.Popen(
            [exe, "--unixsocket", os.path.join(self._runtime, "http.sock"), ":60"],
            env={**os.environ, "XDG_RUNTIME_DIR": self._runtime},
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        socket = Path(self._runtime) / "broadway61.socket"
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and self.proc.poll() is None:
            if socket.is_socket():
                return self
            time.sleep(0.05)
        self.__exit__()
        raise RuntimeError("gtk4-broadwayd did not start on :60")

    def __exit__(self, *exc):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
        if self._runtime is not None:
            shutil.rmtree(self._runtime, ignore_errors=True)
            self._runtime = None

    def env(self):
        env = dict(os.environ)
        env.update({"GDK_BACKEND": "broadway", "BROADWAY_DISPLAY": ":60",
                    "XDG_RUNTIME_DIR": self._runtime, "GSK_RENDERER": "cairo"})
        env.pop("WAYLAND_DISPLAY", None)
        env.pop("DISPLAY", None)
        return env


@pytest.fixture(scope="module")
def pages():
    with _Broadway() as bw:
        run = subprocess.run([sys.executable, "-I", "-B", "-c", _PAGE, str(ROOT)],
                             env=bw.env(), capture_output=True, text=True, timeout=120)
    lines = [line for line in run.stdout.splitlines() if line.startswith("REPORT ")]
    assert run.returncode == 0 and len(lines) == 1, (
        f"the page harness did not report (rc {run.returncode}):\n{run.stdout}\n{run.stderr}")
    return json.loads(lines[0][len("REPORT "):])


def test_the_page_watches_the_backend_once_the_install_has_started(pages):
    assert all(row["armed"] for row in pages.values()), pages


@pytest.mark.parametrize("phase", ["partition", "packages"])
def test_a_backend_lost_from_the_partition_phase_on_fails_the_page_naming_a_partly_written_disk(pages, phase):
    row = pages[phase]
    assert row["failed"] and row["next"], row
    assert f"during the {phase} phase" in row["error"], row
    assert "may be partly written" in row["error"], row


def test_a_backend_lost_before_the_partition_phase_fails_the_page_without_a_disk_claim(pages):
    row = pages["verify"]
    assert row["failed"] and row["next"], row
    assert "before it reported the partition phase" in row["error"], row
    assert "partly written" not in row["error"] and "No changes" not in row["error"], row


def test_a_backend_that_ends_after_its_complete_changes_nothing(pages):
    row = pages["after-complete"]
    assert row["completed"] and not row["failed"], row
