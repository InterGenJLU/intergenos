# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The graphical installer takes its install signals from the install backend alone.

The Progress page learns of the install only through the backend's Progress,
IntegrityWarning and Complete signals. A client that subscribes with no sender
takes them from any connection on the bus: a program that owns no name can
send a Complete carrying the install's id, and the page then says the install
is complete, Next on, while the backend is still partitioning; or an
IntegrityWarning, and the page asks the person to override a check the backend
never failed. The client now subscribes with the backend's bus name, so the bus
routes it only the name owner's signals and GDBus drops any other sender's,
broadcast or sent to the client alone.

The client cases run the real client on a private bus of this run's own: a
connection that takes the backend's name, and a connection that owns no name
and sends the same three signals with the same install id, broadcast and sent
to the client. A further case takes the name only after the client has
subscribed, as the backend does when StartInstall starts it, and its first
signal must still arrive. The page case runs the real Progress page with the
real client on that bus under a private headless display (the GTK broadway
backend, its socket in this run's own runtime directory), in a subprocess; a
machine without gtk4-broadwayd skips it and says so.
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
FLAGS = (Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
         | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION)
MEMBERS = ("Progress", "IntegrityWarning", "Complete")


def _params(member, marker):
    """The member's arguments for the install 'install-1', the marker in a text field."""
    if member == "Progress":
        return GLib.Variant("(ssiis)", ("install-1", "packages", 7, 13, marker))
    if member == "IntegrityWarning":
        return GLib.Variant("(ssss)", ("install-1", marker, "a" * 64, "b" * 64))
    return GLib.Variant("(sa{sv})", ("install-1", {
        "success": GLib.Variant("b", True), "phase_completed": GLib.Variant("s", marker)}))


def _marker(member, args):
    if member == "Progress":
        return args[4]
    if member == "IntegrityWarning":
        return args[1]
    return args[1]["phase_completed"]


# --------------------------------------------------------------------------
# The real client, on a private bus
# --------------------------------------------------------------------------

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


def _connection(address):
    return Gio.DBusConnection.new_for_address_sync(address, FLAGS, None, None)


def _take_name(conn):
    reply = conn.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                           "RequestName", GLib.Variant("(su)", (dbus_client.BUS_NAME, 4)),
                           GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, -1, None)
    assert reply.unpack()[0] == 1, "the backend's stand-in is not the name's primary owner"


def _emit(conn, member, marker, destination=None):
    conn.emit_signal(destination, dbus_client.OBJECT_PATH, dbus_client.INTERFACE, member,
                     _params(member, marker))
    conn.flush_sync(None)


def _subscribed_client(address):
    client = dbus_client.ForgeInstallerClient()
    client._bus = _connection(address)
    got = []
    client.subscribe(
        on_progress=lambda *args: got.append(("Progress", args)),
        on_integrity_warning=lambda *args: got.append(("IntegrityWarning", args)),
        on_complete=lambda *args: got.append(("Complete", args)),
    )
    return client, got


@pytest.mark.parametrize("to_client", [False, True], ids=["broadcast", "sent-to-the-client"])
@pytest.mark.parametrize("member", MEMBERS)
def test_a_signal_from_a_connection_that_owns_no_name_reaches_no_callback(bus, member, to_client):
    backend = _connection(bus.address)
    _take_name(backend)
    forger = _connection(bus.address)
    client, got = _subscribed_client(bus.address)
    _iterate(0.3)
    _emit(forger, member, "forged", client._bus.get_unique_name() if to_client else None)
    _iterate(0.5)
    assert got == [], f"the client took a {member} from a connection that owns no name: {got}"
    # the control: the same signal from the name's owner arrives
    _emit(backend, member, "backend")
    _iterate(5, until=lambda: got)
    _iterate(0.2)
    assert [(m, _marker(m, args)) for m, args in got] == [(member, "backend")], got


def test_the_backends_first_signal_after_it_takes_its_name_reaches_the_client(bus):
    """The page subscribes before StartInstall starts the backend, so the name
    has no owner yet; the backend's first signal after it takes the name must
    still arrive."""
    client, got = _subscribed_client(bus.address)
    _iterate(0.3)
    backend = _connection(bus.address)
    _take_name(backend)
    _emit(backend, "Progress", "first")
    _iterate(5, until=lambda: got)
    _iterate(0.2)
    assert [(m, _marker(m, args)) for m, args in got] == [("Progress", "first")], got


# --------------------------------------------------------------------------
# The real Progress page, on the real toolkit
# --------------------------------------------------------------------------

_PAGE = r'''
import json, sys, time
from unittest import mock
sys.path.insert(0, sys.argv[1])
address = sys.argv[2]
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk
Adw.init()
from installer.backend.install import PHASE_ORDER
from installer.frontend.gui import dbus_client, integrity_dialog
from installer.frontend.gui.screens import progress
from installer.frontend.gui.state import InstallerState

FLAGS = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
TOTAL = len(PHASE_ORDER)

def connection():
    return Gio.DBusConnection.new_for_address_sync(address, FLAGS, None, None)

def run_loop(seconds):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        ctx.iteration(False)
        time.sleep(0.005)

backend = connection()
forger = connection()  # owns no name

def take_name():
    reply = backend.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                              "RequestName", GLib.Variant("(su)", (dbus_client.BUS_NAME, 4)),
                              GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, -1, None)
    assert reply.unpack()[0] == 1

class Client(dbus_client.ForgeInstallerClient):
    """The real client on this run's bus. StartInstall alone is answered
    here: it takes the backend's name, as the activated service does, and
    returns the install's id."""
    def __init__(self):
        super().__init__()
        self._bus = connection()
    def start_install(self, yaml_content, install_io, dry_run=False):
        take_name()
        return "install-1"

class Window:
    dry_run = False
    def close(self):
        pass

def emit(conn, member, args, destination=None):
    sig = {"Progress": "(ssiis)", "IntegrityWarning": "(ssss)", "Complete": "(sa{sv})"}[member]
    conn.emit_signal(destination, dbus_client.OBJECT_PATH, dbus_client.INTERFACE, member, GLib.Variant(sig, args))
    conn.flush_sync(None)
    run_loop(0.4)

opened = []
done = {"success": GLib.Variant("b", True), "phase_completed": GLib.Variant("s", "cleanup")}
with mock.patch.object(dbus_client, "ForgeInstallerClient", Client), \
     mock.patch.object(integrity_dialog, "open_integrity_dialog_async",
                       lambda window, package, *rest: opened.append(package)), \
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
    run_loop(0.3)
    look = lambda: {"status": page._status_label.get_label(), "next": page.next_button.get_sensitive(),
                    "completed": bool(getattr(state, "install_completed", False)),
                    "failed": bool(state.install_failed), "opened": list(opened)}
    report = {"client": type(page._client).__name__}
    me = page._client._bus.get_unique_name()
    emit(backend, "Progress", ("install-1", "partition", PHASE_ORDER.index("partition"), TOTAL, "partition entered"))
    report["backend progress"] = look()
    for to in (None, me):
        how = "broadcast" if to is None else "sent to the client"
        emit(forger, "Progress", ("install-1", "cleanup", TOTAL, TOTAL, "forged"), to)
        report[f"forged Progress, {how}"] = look()
        emit(forger, "IntegrityWarning", ("install-1", "forged-package", "a" * 64, "b" * 64), to)
        report[f"forged IntegrityWarning, {how}"] = look()
        emit(forger, "Complete", ("install-1", done), to)
        report[f"forged Complete, {how}"] = look()
    emit(backend, "Complete", ("install-1", done))
    report["backend complete"] = look()
    win.destroy()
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
            [exe, "--unixsocket", os.path.join(self._runtime, "http.sock"), ":62"],
            env={**os.environ, "XDG_RUNTIME_DIR": self._runtime},
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        socket = Path(self._runtime) / "broadway63.socket"
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and self.proc.poll() is None:
            if socket.is_socket():
                return self
            time.sleep(0.05)
        self.__exit__()
        raise RuntimeError("gtk4-broadwayd did not start on :62")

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
        env.update({"GDK_BACKEND": "broadway", "BROADWAY_DISPLAY": ":62",
                    "XDG_RUNTIME_DIR": self._runtime, "GSK_RENDERER": "cairo"})
        env.pop("WAYLAND_DISPLAY", None)
        env.pop("DISPLAY", None)
        return env


@pytest.fixture(scope="module")
def page():
    try:
        private = floor.PrivateSessionBus()
    except floor.PrivateBusUnavailable as exc:
        pytest.skip(str(exc))
    with private as b, _Broadway() as bw:
        run = subprocess.run([sys.executable, "-I", "-B", "-c", _PAGE, str(ROOT), b.address],
                             env=bw.env(), capture_output=True, text=True, timeout=120)
    lines = [line for line in run.stdout.splitlines() if line.startswith("REPORT ")]
    assert run.returncode == 0 and len(lines) == 1, (
        f"the page harness did not report (rc {run.returncode}):\n{run.stdout}\n{run.stderr}")
    return json.loads(lines[0][len("REPORT "):])


def test_the_page_runs_the_real_client(page):
    assert page["client"] == "Client", page


def test_the_backends_progress_reaches_the_page(page):
    row = page["backend progress"]
    assert "partition — partition entered" in row["status"] and not row["next"], row


@pytest.mark.parametrize("how", ["broadcast", "sent to the client"])
@pytest.mark.parametrize("member", MEMBERS)
def test_a_forged_signal_changes_nothing_on_the_page(page, member, how):
    before, row = page["backend progress"], page[f"forged {member}, {how}"]
    assert row == before, f"a {member} {how} by a connection that owns no name changed the page: {row}"


def test_the_backends_complete_reaches_the_page(page):
    row = page["backend complete"]
    assert row["completed"] and row["next"] and not row["failed"] and row["opened"] == [], row
