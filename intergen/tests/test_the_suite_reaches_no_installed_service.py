# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The suite's cases reach no installed service through the session bus or
the system bus.

The bus a run's cases reach is asked, by the bus itself, what it can activate
and whose bases its daemon runs on; the display a run's cases are handed is
shown to be none, the default name included; the checks that say so are shown
to refuse a bus that can activate the assistant and a display left at its
default, on the Python side the conftests use and on the shell side a runner
sources; and the reading of the account's state a runner takes around a run is
shown to see a change. The system bus a run's cases reach is the suite's own,
whose manager is a stand-in that answers reads as systemd does and refuses
every change. A GnuPG program a case starts with no home of its own takes the
run's, never the person's agent socket, and the run's agent and its socket
directory end with the run; the runner piece hands its command a home of its own
the same way. The mechanism is in intergen/tests/private_session_bus.py,
private_session_bus.sh, system_manager_double.py and state_isolation.py.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

import pytest

from intergen.tests import state_isolation

_HERE = Path(__file__).resolve().parent
_SHELL_PIECE = _HERE / "private_session_bus.sh"
_TREE = _HERE.parents[1]
ASSISTANT = "com.intergenos.InterGen"

needs_dbus = pytest.mark.skipif(
    shutil.which("dbus-daemon") is None or shutil.which("dbus-send") is None,
    reason="dbus-daemon and dbus-send are not installed, so no bus can be started or asked")


def _module():
    # Imported where it is used, so this file's first case, which asks the bus
    # with dbus-send alone, reads the same on a tree without the module.
    from intergen.tests import private_session_bus
    return private_session_bus


def _ask(address: str, method: str, *args: str) -> str:
    done = subprocess.run(
        ["dbus-send", f"--bus={address}", "--print-reply", "--dest=org.freedesktop.DBus",
         "/org/freedesktop/DBus", f"org.freedesktop.DBus.{method}", *args],
        capture_output=True, text=True, timeout=10)
    assert done.returncode == 0, f"the bus at {address} did not answer {method}: {done.stderr}"
    return done.stdout


def _shell(script: str, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", "-c", f'. "$0" && {script}', str(_SHELL_PIECE), *args],
                          capture_output=True, text=True, timeout=120,
                          env=env if env is not None else dict(os.environ))


@needs_dbus
def test_the_session_bus_this_run_reaches_can_activate_nothing():
    address = os.environ.get("DBUS_SESSION_BUS_ADDRESS")
    assert address, "no session bus address is set, so a client reads the account's own bus"
    names = re.findall(r'string "([^"]+)"', _ask(address, "ListActivatableNames"))
    assert names == ["org.freedesktop.DBus"], (
        f"the session bus this run's cases reach, {address}, can activate "
        f"{sorted(set(names) - {'org.freedesktop.DBus'})}")
    pid = int(re.findall(r"uint32 (\d+)", _ask(
        address, "GetConnectionUnixProcessID", "string:org.freedesktop.DBus"))[0])
    environ = dict(entry.partition("=")[::2] for entry in
                   Path(f"/proc/{pid}/environ").read_bytes().decode(errors="replace").split("\0")
                   if "=" in entry)
    for variable, _ in state_isolation.PER_USER_BASES:
        assert state_isolation.base_is_private(environ.get(variable)), (
            f"the bus daemon of this run (pid {pid}) runs with {variable}="
            f"{environ.get(variable)!r}, the account's state")


def test_the_display_this_run_reaches_is_none():
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    display = os.environ.get("DISPLAY")
    if display:
        number = display.partition(":")[2].partition(".")[0]
        assert not os.path.exists(f"/tmp/.X11-unix/X{number}"), (
            f"DISPLAY={display} names an X server's socket")
    assert "WAYLAND_SOCKET" not in os.environ
    wayland = os.environ.get("WAYLAND_DISPLAY")
    if wayland is None:
        assert not os.path.exists(os.path.join(runtime, "wayland-0")), (
            "WAYLAND_DISPLAY is unset, so the Wayland library's default name, "
            f"{os.path.join(runtime, 'wayland-0')}, reaches the person's display")
    else:
        target = wayland if os.path.isabs(wayland) else os.path.join(runtime, wayland)
        assert not os.path.exists(target), f"WAYLAND_DISPLAY={wayland} names a display"


@needs_dbus
def test_the_bus_a_case_reaches_is_the_runs_own():
    psb = _module()
    assert psb.STOOD_ASIDE is None and psb.UNAVAILABLE is None
    assert os.environ["DBUS_SESSION_BUS_ADDRESS"] == psb.ADDRESS
    assert psb.refusal(psb.ADDRESS) is None
    assert "can activate nothing" in psb.header()
    assert "DISPLAY" not in os.environ
    assert os.environ["WAYLAND_DISPLAY"] == psb.NO_DISPLAY
    assert os.path.isabs(psb.NO_DISPLAY) and not os.path.exists(psb.NO_DISPLAY)
    assert "display: not the person's" in psb.header()
    if psb.DISPLAY is not None:
        assert os.environ["GDK_BACKEND"] == "broadway"
        assert os.environ["BROADWAY_DISPLAY"] == f":{psb.DISPLAY.number}"
        assert psb.DISPLAY.socket.exists()


def test_the_configuration_names_nothing_to_activate():
    psb = _module()
    assert not psb.config_activates(psb.config_text("/tmp/x"))
    for added in ("<standard_session_servicedirs/>", "<servicedir>/tmp/s</servicedir>",
                  "<includedir>session.d</includedir>", "<include>a.conf</include>"):
        text = psb.config_text("/tmp/x").replace("<auth>", added + "\n  <auth>")
        assert psb.config_activates(text), added
    stock = Path("/usr/share/dbus-1/session.conf")
    if stock.is_file():
        assert psb.config_activates(stock.read_text()), "the stock configuration reads as activating"


def test_the_shell_piece_writes_the_same_configuration():
    done = _shell('igos_bus__config "$1"', "/tmp/igos-bus-x")
    assert done.returncode == 0, done.stderr
    assert done.stdout == _module().config_text("/tmp/igos-bus-x")


@needs_dbus
def test_a_bus_that_can_activate_the_assistant_is_refused_by_name(tmp_path):
    psb = _module()
    services = tmp_path / "services"
    services.mkdir()
    (services / f"{ASSISTANT}.service").write_text(
        f"[D-BUS Service]\nName={ASSISTANT}\nExec=/bin/false\n")
    sockets = Path(psb._socket_directory())
    try:
        config = sockets / "activating.conf"
        config.write_text(psb.config_text(sockets).replace(
            "<auth>", f"<servicedir>{services}</servicedir>\n  <auth>"))
        daemon = subprocess.Popen(["dbus-daemon", f"--config-file={config}", "--nofork",
                                   "--print-address=1"],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            address = daemon.stdout.readline().strip()
            assert address, daemon.stderr.read()
            why = psb.refusal(address)
            assert why is not None and ASSISTANT in why, why
        finally:
            daemon.terminate()
            daemon.wait(timeout=10)
            daemon.stdout.close()
            daemon.stderr.close()
    finally:
        shutil.rmtree(sockets, ignore_errors=True)
    with psb.PrivateSessionBus() as bus:
        assert psb.refusal(bus.address) is None
        assert psb.activatable_names(bus.address) == ["org.freedesktop.DBus"]


@needs_dbus
def test_the_runner_piece_refuses_a_standard_bus_and_passes_a_private_one():
    done = _shell("igos_bus_positive_control")
    assert done.returncode == 0, done.stdout + done.stderr
    for arm in ("control 1 PASS", "control 2 PASS", "control 3 PASS", "control 4 PASS", "control 5 PASS",
                "control 6 PASS"):
        assert arm in done.stdout, done.stdout
    assert ASSISTANT in done.stdout


@needs_dbus
def test_the_runner_piece_refuses_alike_under_a_long_temporary_directory(tmp_path):
    # Control 4 binds a wayland-0 socket in its scratch directory; under a
    # temporary directory longer than 63 bytes that path passed the 107-byte
    # limit of a unix socket, the bind failed and the control failed falsely.
    deep = tmp_path / ("t" * max(1, 70 - len(str(tmp_path))))
    deep.mkdir()
    assert len(str(deep)) > 63
    done = _shell("igos_bus_positive_control", env={**os.environ, "TMPDIR": str(deep)})
    assert done.returncode == 0, done.stdout + done.stderr
    assert "control 4 PASS" in done.stdout, done.stdout


@needs_dbus
def test_the_entry_check_refuses_the_persons_runtime_directory():
    # A run on a private bus with no display variable naming a display, but
    # handed the person's own runtime directory, where their session bus and
    # user manager are found by name: the check must not pass it.
    scratch = Path(tempfile.mkdtemp(prefix="igos-rt-probe-", dir="/tmp"))
    try:
        for name in ("home", "config", "data", "state", "cache", "bus"):
            (scratch / name).mkdir(mode=0o700)
        (scratch / "session.conf").write_text(_module().config_text(scratch / "bus"))
        env = {"PATH": os.environ["PATH"], "HOME": str(scratch / "home"),
               "XDG_CONFIG_HOME": str(scratch / "config"), "XDG_DATA_HOME": str(scratch / "data"),
               "XDG_STATE_HOME": str(scratch / "state"), "XDG_CACHE_HOME": str(scratch / "cache"),
               "XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}",
               "WAYLAND_DISPLAY": str(scratch / "no-display"),
               # The run's own system bus, so the runtime directory is the one thing wrong.
               "DBUS_SYSTEM_BUS_ADDRESS": os.environ["DBUS_SYSTEM_BUS_ADDRESS"]}
        done = subprocess.run(["dbus-run-session", f"--config-file={scratch / 'session.conf'}", "--",
                               "bash", "-c", '. "$0" && igos_bus_entry_check', str(_SHELL_PIECE)],
                              capture_output=True, text=True, timeout=60, env=env)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    assert done.returncode != 0, done.stderr
    assert "is the person's runtime directory" in done.stderr, done.stderr


@needs_dbus
def test_the_runner_piece_runs_a_command_on_a_bus_that_activates_nothing():
    done = _shell('igos_bus_private_run bash -c \'echo "ADDRESS=$DBUS_SESSION_BUS_ADDRESS HOME=$HOME"; '
                  'echo "DISPLAY=${DISPLAY-unset} WAYLAND_DISPLAY=$WAYLAND_DISPLAY"; '
                  'echo "RUNTIME=$XDG_RUNTIME_DIR $(stat -c %a:%u "$XDG_RUNTIME_DIR")"\'',
                  env={**os.environ, "DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0",
                       "XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}"})
    assert done.returncode == 0, done.stdout + done.stderr
    assert "igos_bus_entry_check: PASS" in done.stderr
    # The command's runtime directory is its own, and the proof says so and
    # names each path of the person's session refused, a line each.
    runtime, mode = [x for x in done.stdout.splitlines() if x.startswith("RUNTIME=")][0].partition("=")[2].split(" ")
    assert mode == f"700:{os.getuid()}", (runtime, mode)
    assert not runtime.startswith(f"/run/user/{os.getuid()}"), runtime
    assert "entry proof, the runtime directory by its variable" in done.stderr, done.stderr
    for what in ("the session bus", "the user manager", "the person's Wayland display", "the person's X display"):
        assert f"igos_bus_entry_check: entry proof, {what} by its path" in done.stderr, done.stderr
    assert "igos_bus_private_run: environment handed on:" in done.stderr
    shown = [x for x in done.stdout.splitlines() if x.startswith("DISPLAY=")][0]
    assert shown.startswith("DISPLAY=unset WAYLAND_DISPLAY=/"), shown
    assert not os.path.exists(shown.rpartition("=")[2]), shown
    assert re.search(r"account state (UNCHANGED|CHANGED)", done.stderr), done.stderr
    line = [x for x in done.stdout.splitlines() if x.startswith("ADDRESS=")][0]
    address, home = (word.partition("=")[2] for word in line.split(" ", 1))
    assert home == os.environ["HOME"], "the command did not get the caller's own HOME back"
    assert address and address != os.environ.get("DBUS_SESSION_BUS_ADDRESS"), (
        "the command ran on the caller's bus, not a bus of its own")


def test_the_account_state_reading_sees_a_change(tmp_path):
    home = tmp_path / "home"
    (home / ".local/share/intergen").mkdir(parents=True)
    (home / ".local/state/intergen").mkdir(parents=True)
    (home / ".local/share/intergen/memory.db").write_bytes(b"one")
    (home / ".local/state/intergen/intergen.log").write_text("a\n")
    first, second, third = (tmp_path / name for name in ("first", "second", "third"))
    for reading in (first, second):
        done = _shell('igos_account_state_read "$1" "$2"', str(reading), str(home))
        assert done.returncode == 0, done.stderr
    assert "glass.jsonl absent" in first.read_text()
    assert _shell('igos_account_state_compare "$1" "$2"', str(first), str(second)).returncode == 0
    with open(home / ".local/state/intergen/intergen.log", "a") as log:
        log.write("b\n")
    _shell('igos_account_state_read "$1" "$2"', str(third), str(home))
    compared = _shell('igos_account_state_compare "$1" "$2"', str(first), str(third))
    assert compared.returncode == 1
    assert "intergen.log" in compared.stdout and "lines=2" in compared.stdout


def test_a_start_that_names_the_persons_session_is_named():
    psb = _module()
    refused = ["/usr/bin/systemd-run", "--user", "--wait", "--quiet", "--", "/usr/bin/printf", "x"]
    assert "a real start through the person's user manager" in psb.start_refusal(refused)
    assert psb.start_refusal("systemd-run --user --wait -- printf x") is not None
    for allowed in (["/usr/bin/systemd-run", "--system", "--", "/usr/bin/true"],
                    ["/usr/bin/printf", "--user"], ["/usr/bin/systemd-run", "--", "x", "--user"],
                    ["systemctl", "is-active", "x"], ["/usr/bin/env", "-i", "A=b", "/usr/bin/true", "--user"],
                    ["/usr/bin/busctl", "--address=unix:path=/tmp/igos-bus-x/dbus-y", "list"]):
        assert psb.start_refusal(allowed) is None, allowed
    account = f"/run/user/{os.getuid()}/bus"
    named = ["/usr/bin/busctl", f"--address=unix:path={account}", "get-property", "x"]
    assert "names the account's own session bus" in psb.start_refusal(named)
    assert psb.start_refusal(["/usr/bin/busctl", f"--address=unix:path={account}y"]) is None
    handed = psb.start_refusal(["/usr/bin/true"], {"DBUS_SESSION_BUS_ADDRESS": f"unix:path={account}"})
    assert "the account's own session bus, the person's user manager or the runner's bus" in handed
    assert psb.start_refusal(["/usr/bin/true"], {b"DBUS_SESSION_BUS_ADDRESS": f"unix:path={account}".encode()})
    assert psb.start_refusal(["/usr/bin/true"], {"DBUS_SESSION_BUS_ADDRESS": os.environ["DBUS_SESSION_BUS_ADDRESS"]}) is None


def test_a_call_to_the_persons_user_manager_is_named():
    # Measured: the suite's own probe asked the person's manager with
    # systemctl --user is-system-running in a run whose bus address and display
    # variables named nothing of the person's; the manager's clients find it by
    # the runtime directory.
    psb = _module()
    for refused in (["systemctl", "--user", "is-system-running"],
                    ["/usr/bin/systemctl", "show", "--user", "--property=Version"],
                    ["/usr/bin/env", "-i", "PATH=/usr/bin", "/usr/bin/systemctl", "--user", "stop", "x"],
                    ["/usr/bin/env", "-u", "HOME", "systemd-analyze", "--user", "unit-paths"],
                    "systemctl --user list-units"):
        assert "reaches the person's user manager" in psb.start_refusal(refused), refused
    manager = f"/run/user/{os.getuid()}/systemd/private"
    named = ["/usr/bin/busctl", f"--address=unix:path={manager}", "list"]
    assert "names the person's user manager" in psb.start_refusal(named)
    assert psb.start_refusal(["/usr/bin/true"], {"DBUS_SESSION_BUS_ADDRESS": f"unix:path={manager}"})


def test_a_stand_in_a_case_wrote_for_a_manager_client_is_the_cases_own():
    # Measured: the floor refused a case's own held program named systemctl,
    # written under the run's temporary directory, as if it were the installed
    # client of the person's manager; the installed client is still refused.
    psb = _module()
    with tempfile.TemporaryDirectory(prefix="a-stand-in-") as here:
        stand_in = Path(here) / "systemctl"
        stand_in.write_text("#!/bin/sh\nexit 0\n")
        stand_in.chmod(0o755)
        assert psb.start_refusal([str(stand_in), "--user", "show-environment"]) is None
        assert psb.start_refusal(["systemctl", "--user", "show-environment"], {"PATH": here}) is None
        assert psb.start_refusal([str(Path(here) / "systemd-run"), "--user", "--", "x"]) is None
    refused = psb.start_refusal(["systemctl", "--user", "show-environment"], {"PATH": "/usr/bin:/bin"})
    assert "reaches the person's user manager" in refused


def test_a_connection_this_process_makes_to_the_persons_session_is_refused():
    # A path built from the uid reaches the person's bus and manager whatever
    # address the run hands on; the event is raised here without a connection.
    psb = _module()
    uid = os.getuid()
    assert "the account's own session bus" in psb.connect_refusal(f"/run/user/{uid}/bus")
    assert "the person's user manager" in psb.connect_refusal(f"/run/user/{uid}/systemd/private".encode())
    for allowed in (("127.0.0.1", 9), "\0an-abstract-name", "/tmp/igos-bus-x/dbus-y", None, ""):
        assert psb.connect_refusal(allowed) is None, allowed
    # The floor's own hook, called as the audit event calls it: a runner may
    # hold a refusal of its own ahead of it for the same path.
    for path in (f"/run/user/{uid}/bus", f"/run/user/{uid}/systemd/private"):
        with pytest.raises(psb.PrivateBusRefused, match="by its path"):
            psb._refuse_what_reaches_the_persons_session("socket.connect", (None, path))
    # And it is the hook this run holds: the audit event itself is refused by it.
    with pytest.raises(psb.PrivateBusRefused, match="reaches the person's user manager"):
        sys.audit("subprocess.Popen", "/usr/bin/systemctl",
                  ["/usr/bin/systemctl", "--user", "is-system-running"], None, None)


def test_a_connection_to_the_persons_display_is_refused():
    # The person's Wayland display in their runtime directory, and any X
    # server's socket, as a file or by its abstract name: the run's own display
    # is a broadway one in its own runtime directory.
    psb = _module()
    uid = os.getuid()
    for path in (f"/run/user/{uid}/wayland-0", f"/run/user/{uid}/wayland-1", "/tmp/.X11-unix/X0",
                 "/tmp/.X11-unix/X12", "\0/tmp/.X11-unix/X0"):
        assert "reaches the person's display by its path" in (psb.connect_refusal(path) or ""), path
    for allowed in (f"/run/user/{uid}/pipewire-0", "/tmp/.X11-unix", "/tmp/igos-runtime-x/wayland-0",
                    "\0/tmp/.X11-unix/X0x", "\0an-abstract-name"):
        assert psb.connect_refusal(allowed) is None, allowed


def test_the_runtime_directory_rule(tmp_path):
    psb = _module()
    uid = os.getuid()
    assert "is the person's runtime directory" in psb.runtime_directory_refusal(f"/run/user/{uid}")
    assert "is the person's runtime directory" in psb.runtime_directory_refusal(f"/run/user/{uid}/inside")
    assert "so a client takes the person's" in psb.runtime_directory_refusal(None)
    shared = tmp_path / "shared"
    shared.mkdir()
    shared.chmod(0o755)
    assert "not a directory of this account's alone" in psb.runtime_directory_refusal(str(shared))
    own = tmp_path / "own"
    own.mkdir()
    own.chmod(0o700)
    assert psb.runtime_directory_refusal(str(own)) is None


def test_this_run_proved_at_entry_its_runtime_directory_and_each_path_refused():
    psb = _module()
    proof = "\n".join(psb.entry_proof_lines())
    assert "entry proof, the runtime directory by its variable" in proof, proof
    for what in ("the session bus", "the user manager", "the person's Wayland display", "the person's X display",
                 "the person's X display (its abstract name)", "the machine's system bus"):
        assert f"entry proof, {what} by its path" in proof, proof
    assert "entry proof, the system bus by its variable" in proof, proof
    assert psb.runtime_directory_refusal(os.environ["XDG_RUNTIME_DIR"]) is None


def test_a_start_that_names_the_persons_session_is_refused_before_it_is_made():
    psb = _module()
    with pytest.raises(psb.PrivateBusRefused, match="real start through the person's user manager"):
        subprocess.run(["/usr/bin/systemd-run", "--user", "--wait", "--", "/usr/bin/true"],
                       capture_output=True, timeout=10)
    with pytest.raises(psb.PrivateBusRefused, match="names the account's own session bus"):
        subprocess.run(["/usr/bin/busctl", f"--address=unix:path=/run/user/{os.getuid()}/bus", "list"],
                       capture_output=True, timeout=10)


def test_a_refusal_is_a_failure_pytest_names_for_every_case_it_stops():
    # Measured: raised as a bare BaseException in a unittest class's setUpClass,
    # the refusal named the first case of the class only, and pytest reported
    # every later case with an AssertionError of its own. As pytest's failure
    # outcome it is kept and re-raised for each case; it is still no Exception,
    # so a product's broad handler cannot turn it into an ordinary result.
    psb = _module()
    assert issubclass(psb.PrivateBusRefused, pytest.fail.Exception)
    assert not issubclass(psb.PrivateBusRefused, Exception)
    assert str(psb.PrivateBusRefused("a reason")) == "a reason"


def test_a_case_on_the_runners_bus_or_on_none_is_refused(monkeypatch):
    psb = _module()
    monkeypatch.setattr(psb, "RUNNER_ADDRESS", "unix:path=/tmp/igos-runners-bus,guid=0")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/tmp/igos-runners-bus")
    with pytest.raises(psb.PrivateBusRefused, match="never put the runner's back"):
        psb.check_case("a-case", marked=False)
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS")
    with pytest.raises(psb.PrivateBusRefused):
        psb.check_case("a-case", marked=False)


def test_a_case_on_the_machines_system_bus_or_on_none_is_refused(monkeypatch):
    psb = _module()
    monkeypatch.setattr(psb, "RUNNER_ADDRESS", None)
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/tmp/igos-bus-a-case/bus")
    for system in ("unix:path=/run/dbus/system_bus_socket", "unix:path=/var/run/dbus/system_bus_socket"):
        monkeypatch.setenv("DBUS_SYSTEM_BUS_ADDRESS", system)
        with pytest.raises(psb.PrivateBusRefused, match="machine's system bus"):
            psb.check_case("a-case", marked=False)
    monkeypatch.delenv("DBUS_SYSTEM_BUS_ADDRESS")
    with pytest.raises(psb.PrivateBusRefused, match="DBUS_SYSTEM_BUS_ADDRESS is None"):
        psb.check_case("a-case", marked=False)


def test_gtk_draws_on_the_runs_own_display():
    psb = _module()
    if psb.DISPLAY is None:
        pytest.skip(f"the run has no display of its own: {psb.DISPLAY_UNAVAILABLE}")
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    from gi.repository import Gdk, Gtk
    Gtk.init_check()
    display = Gdk.Display.get_default()
    assert type(display).__name__ == "GdkBroadwayDisplay", type(display).__name__
    assert Gtk.Button(label="x") is not None


def test_a_gtk_case_fails_by_name_when_the_run_has_no_display(monkeypatch):
    psb = _module()
    monkeypatch.setattr(psb, "DISPLAY", None)
    monkeypatch.setattr(psb, "DISPLAY_UNAVAILABLE", "gtk4-broadwayd is not installed")
    gtk_module = type("m", (), {})()
    gtk_module.__dict__["Gtk"] = object()
    why = psb.display_refusal("a-case", gtk_module)
    assert why is not None and "gtk4-broadwayd is not installed" in why
    assert psb.display_refusal("a-case", type("m", (), {})()) is None


def test_a_marked_case_fails_by_name_when_the_run_has_no_bus(monkeypatch):
    psb = _module()
    monkeypatch.setattr(psb, "UNAVAILABLE", "dbus-daemon is not installed")
    with pytest.raises(pytest.fail.Exception, match="dbus-daemon is not installed"):
        psb.check_case("a-case", marked=True)
    psb.check_case("an-unmarked-case", marked=False)


requires_the_stand_in = pytest.mark.skipif(
    shutil.which("systemctl") is None or shutil.which("busctl") is None,
    reason="systemctl and busctl are not installed, so the stand-in has no client to answer")


@needs_dbus
def test_the_system_bus_this_run_reaches_is_its_own():
    psb = _module()
    address = os.environ.get("DBUS_SYSTEM_BUS_ADDRESS")
    assert address and address == psb.SYSTEM_ADDRESS, (address, psb.SYSTEM_ADDRESS, psb.SYSTEM_UNAVAILABLE)
    socket = address.split("path=", 1)[1].split(",", 1)[0]
    assert os.path.realpath(socket) != os.path.realpath(psb.MACHINE_SYSTEM_BUS)
    assert re.findall(r'string "([^"]+)"', _ask(address, "ListActivatableNames")) == ["org.freedesktop.DBus"]
    for variable, value in ((v, psb.daemon_environment(address).get(v)) for v, _ in state_isolation.PER_USER_BASES):
        assert state_isolation.base_is_private(value), (variable, value)
    pid = int(re.findall(r"uint32 (\d+)", _ask(
        address, "GetConnectionUnixProcessID", "string:org.freedesktop.systemd1"))[0])
    assert "system_manager_double.py" in Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace")


def _systemctl(*argv: str) -> subprocess.CompletedProcess:
    return subprocess.run(list(argv), capture_output=True, text=True, timeout=30)


@needs_dbus
@requires_the_stand_in
def test_the_stand_in_answers_reads_as_systemd_does_and_refuses_a_change():
    # The real clients, on the run's own system bus: the answers the cases read.
    assert _systemctl("systemctl", "show", "-p", "LoadState", "--value", "sshd.service").stdout.strip() == "loaded"
    active = _systemctl("systemctl", "is-active", "NetworkManager")
    assert (active.returncode, active.stdout.strip()) == (0, "active"), active
    assert _systemctl("systemctl", "show", "-p", "LoadState", "--value", "status.service").stdout.strip() == "not-found"
    assert _systemctl("systemctl", "is-active", "libvirtd").returncode != 0
    template = _systemctl("systemctl", "show", "-p", "NeedDaemonReload", "--value", "--", "a-template@.service")
    assert template.returncode != 0 and "neither a valid invocation ID nor unit name" in template.stderr, template
    assert _systemctl("systemctl", "show", "-p", "NeedDaemonReload", "--value", "--",
                      "systemd-journald.service").stdout.strip() == "no"
    units = _systemctl("systemctl", "list-units", "--no-legend", "--no-pager")
    assert units.returncode == 0 and "sshd.service" in units.stdout, units
    assert _systemctl("systemctl", "is-enabled", "sshd.service").stdout.strip() == "enabled"
    change = _systemctl("busctl", "--system", "call", "org.freedesktop.systemd1", "/org/freedesktop/systemd1",
                        "org.freedesktop.systemd1.Manager", "StartUnit", "ss", "sshd.service", "replace")
    assert change.returncode != 0 and "answers reads only" in change.stderr, change


def test_a_connection_to_the_machines_system_bus_is_refused():
    psb = _module()
    for path in ("/run/dbus/system_bus_socket", "/var/run/dbus/system_bus_socket"):
        assert "the machine's system bus" in psb.connect_refusal(path), path
        with pytest.raises(psb.PrivateBusRefused, match="the machine's system bus by its path"):
            psb._refuse_what_reaches_the_persons_session("socket.connect", (None, path))
    assert psb.connect_refusal("/tmp/igos-bus-x/system/dbus-y") is None


def test_a_start_handed_the_machines_system_bus_is_refused():
    psb = _module()
    machine = "unix:path=/run/dbus/system_bus_socket"
    assert "names the machine's system bus" in psb.start_refusal(["busctl", f"--address={machine}", "list"])
    assert "DBUS_SYSTEM_BUS_ADDRESS" in psb.start_refusal(
        ["systemctl", "is-active", "sshd"], {"PATH": os.environ.get("PATH", ""), "DBUS_SYSTEM_BUS_ADDRESS": machine})
    assert psb.start_refusal(["systemctl", "is-active", "sshd"],
                             {"PATH": os.environ.get("PATH", ""),
                              "DBUS_SYSTEM_BUS_ADDRESS": os.environ["DBUS_SYSTEM_BUS_ADDRESS"]}) is None


_CHILD = """
import json, os, sys
sys.path.insert(0, sys.argv[1])
from intergen.tests import private_session_bus as psb
psb.establish()
print(json.dumps({"address": os.environ.get("DBUS_SESSION_BUS_ADDRESS"), "floor": psb.ADDRESS,
                  "unavailable": psb.UNAVAILABLE, "stood_aside": psb.STOOD_ASIDE,
                  "display": os.environ.get("DISPLAY"), "wayland": os.environ.get("WAYLAND_DISPLAY"),
                  "no_display": psb.NO_DISPLAY, "header": psb.header(),
                  "display_unavailable": psb.DISPLAY_UNAVAILABLE,
                  "runtime": os.environ.get("XDG_RUNTIME_DIR"),
                  "system": os.environ.get("DBUS_SYSTEM_BUS_ADDRESS"),
                  "system_floor": getattr(psb, "SYSTEM_ADDRESS", None),
                  "system_unavailable": getattr(psb, "SYSTEM_UNAVAILABLE", None),
                  "runner_runtime": getattr(psb, "RUNNER_RUNTIME", None),
                  "entry_proof": getattr(psb, "ENTRY_PROOF", None),
                  "refuses_manager": (psb.refuses(["systemctl", "--user", "is-system-running"])
                                      if hasattr(psb, "refuses") else "no such rule"),
                  "runtime_refusal": (psb.runtime_directory_refusal(os.environ.get("XDG_RUNTIME_DIR"))
                                      if hasattr(psb, "runtime_directory_refusal") else "no such rule")}))
"""


def _establish_in_a_child(**environment) -> dict:
    env = {key: value for key, value in os.environ.items()
           if key not in ("GDK_BACKEND", "BROADWAY_DISPLAY", "GSK_RENDERER")}
    env.update({"DBUS_SESSION_BUS_ADDRESS": "unix:path=/tmp/igos-runners-bus",
                "DBUS_SYSTEM_BUS_ADDRESS": "unix:path=/tmp/igos-runners-system-bus",
                "DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0"})
    env.update(environment)
    done = subprocess.run([sys.executable, "-c", _CHILD, str(_TREE)], capture_output=True,
                          text=True, timeout=60, env=env)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.splitlines()[-1])


def test_without_dbus_daemon_every_connection_is_refused(tmp_path):
    reading = _establish_in_a_child(PATH=str(tmp_path))
    assert reading["floor"] is None and "dbus-daemon is not installed" in reading["unavailable"]
    assert reading["address"].startswith("unix:path=")
    assert reading["address"].endswith("/no-private-session-bus-was-started")
    assert not Path(reading["address"].removeprefix("unix:path=")).exists()
    assert reading["system_floor"] is None and "dbus-daemon is not installed" in reading["system_unavailable"]
    assert reading["system"].endswith("/no-private-system-bus-was-started")
    assert not Path(reading["system"].removeprefix("unix:path=")).exists()
    assert reading["display"] is None and reading["wayland"] == reading["no_display"]
    assert not Path(reading["wayland"]).exists()
    assert "DISPLAY=:0, WAYLAND_DISPLAY=wayland-0" in reading["header"]
    assert "gtk4-broadwayd is not installed" in reading["display_unavailable"]
    assert "no display for GTK, whose cases fail by name" in reading["header"]


def test_the_persons_runtime_directory_gives_way_to_the_runs_own():
    person = f"/run/user/{os.getuid()}"
    reading = _establish_in_a_child(XDG_RUNTIME_DIR=person)
    assert reading["runner_runtime"] == person
    assert reading["runtime"] != person and reading["runtime_refusal"] is None, reading
    assert "the runner's was refused" in reading["entry_proof"][0], reading["entry_proof"]
    proved = "\n".join(reading["entry_proof"])
    for what in ("the session bus", "the user manager", "the person's Wayland display", "the person's X display"):
        assert f"entry proof, {what} by its path" in proved, proved


def test_a_private_runtime_directory_the_runner_hands_is_kept():
    own = tempfile.mkdtemp(prefix="igos-rt-", dir="/tmp")
    try:
        reading = _establish_in_a_child(XDG_RUNTIME_DIR=own)
    finally:
        shutil.rmtree(own, ignore_errors=True)
    assert reading["runtime"] == own and reading["runner_runtime"] is None, reading
    assert "is this account's alone" in reading["entry_proof"][0], reading["entry_proof"]


def test_a_runtime_directory_too_deep_for_a_socket_gives_way_to_the_runs_own(tmp_path):
    deep = tmp_path / ("d" * max(1, 90 - len(str(tmp_path))))
    deep.mkdir()
    deep.chmod(0o700)
    reading = _establish_in_a_child(XDG_RUNTIME_DIR=str(deep))
    assert reading["runner_runtime"] == str(deep) and reading["runtime"] != str(deep), reading
    assert "too deep for the run's own sockets" in reading["entry_proof"][0], reading["entry_proof"]


def test_the_installed_tier_keeps_the_runners_bus():
    reading = _establish_in_a_child(INTERGENOS_INSTALLED_GATES="1")
    assert reading["address"] == "unix:path=/tmp/igos-runners-bus"
    assert reading["system"] == "unix:path=/tmp/igos-runners-system-bus"
    assert reading["floor"] is None and "INTERGENOS_INSTALLED_GATES=1" in reading["stood_aside"]
    # A floor that stands aside refuses nothing, so a probe there asks the manager.
    assert reading["refuses_manager"] is None, reading["refuses_manager"]
    assert (reading["display"], reading["wayland"]) == (":0", "wayland-0")


# GnuPG finds a home's agent by a path built from the uid, whatever
# XDG_RUNTIME_DIR says: the default home's (HOME/.gnupg, whatever HOME is) at
# /run/user/<uid>/gnupg/S.gpg-agent, the person's own agent's socket, and any
# other home's under /run/user/<uid>/gnupg/d.<a hash of its path>, a directory
# that outlives the home. Measured 2026-11-17 with GnuPG 2.5.17.
needs_gpgconf = pytest.mark.skipif(shutil.which("gpgconf") is None,
                                   reason="gpgconf is not installed, so no GnuPG home can be asked")


def _gpgconf(home: str, *verb: str) -> subprocess.CompletedProcess:
    return subprocess.run(["gpgconf", "--homedir", home, *verb], capture_output=True, text=True, timeout=30)


def _agents_of(home: str) -> list[str]:
    """The gpg-agent processes running for HOME, read from the process table."""
    found = []
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            words = Path(f"/proc/{entry}/cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        if words and os.path.basename(words[0]) == b"gpg-agent" and os.fsencode(home) in words:
            found.append(f"{entry} {b' '.join(words).decode(errors='replace').strip()}")
    return found


def _ended(home: str, socketdir: str, seconds: float = 10.0) -> tuple[list[str], bool]:
    """Wait for HOME's agent to end; its survivors and whether its socket directory remains."""
    end = time.monotonic() + seconds
    while (_agents_of(home) or os.path.exists(socketdir)) and time.monotonic() < end:
        time.sleep(0.1)
    return _agents_of(home), os.path.exists(socketdir)


def _end_by_hand(home: str) -> None:
    # A RED run's agent and socket directory, ended by this case so it leaves neither.
    _gpgconf(home, "--kill", "all")
    _gpgconf(home, "--remove-socketdir")


@needs_gpgconf
def test_a_gpg_given_no_home_of_its_own_takes_the_runs_never_the_persons_agent():
    agent = subprocess.run(["gpgconf", "--list-dirs", "agent-socket"], capture_output=True, text=True,
                           timeout=30, check=True).stdout.strip()
    person = f"/run/user/{os.getuid()}/gnupg/S.gpg-agent"
    assert agent != person, (
        f"a gpg the run starts with no home of its own takes {agent}, the person's own agent's "
        f"socket (GNUPGHOME={os.environ.get('GNUPGHOME')!r})")
    home = os.environ.get("GNUPGHOME")
    assert home and Path(state_isolation.ROOT) in Path(home).resolve().parents, (
        f"GNUPGHOME={home!r} is not a home under the run's private state {state_isolation.ROOT}")
    assert (Path(home).stat().st_mode & 0o777) == 0o700


_GNUPG_CHILD = """
import json, os, subprocess, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from intergen.tests import state_isolation
handed = os.environ.get("GNUPGHOME")
# Never the default home: on a parent without the run's own, a home made here.
home = handed or str(Path(state_isolation.ROOT) / "gnupg")
os.makedirs(home, mode=0o700, exist_ok=True)
subprocess.run(["gpgconf", "--homedir", home, "--launch", "gpg-agent"], check=True, timeout=30)
socketdir = subprocess.run(["gpgconf", "--homedir", home, "--list-dirs", "socketdir"], check=True,
                           capture_output=True, text=True, timeout=30).stdout.strip()
print(json.dumps({"handed": handed, "home": home, "socketdir": socketdir,
                  "listening": os.path.exists(os.path.join(socketdir, "S.gpg-agent"))}))
"""


@needs_gpgconf
def test_the_runs_gnupg_agent_and_its_socket_directory_end_with_the_run():
    env = {key: value for key, value in os.environ.items() if key != "GNUPGHOME"}
    done = subprocess.run([sys.executable, "-c", _GNUPG_CHILD, str(_TREE)], capture_output=True,
                          text=True, timeout=60, env=env)
    assert done.returncode == 0, done.stderr
    reading = json.loads(done.stdout.splitlines()[-1])
    try:
        assert reading["listening"], reading
        survivors, remains = _ended(reading["home"], reading["socketdir"])
        assert not survivors, f"the run's gpg-agent outlived the run: {survivors}"
        assert not remains, (
            f"the run's GnuPG socket directory {reading['socketdir']} outlived the run "
            f"(its home {reading['home']}, handed {reading['handed']!r})")
        assert reading["handed"] == reading["home"], reading
    finally:
        _end_by_hand(reading["home"])


@needs_dbus
@needs_gpgconf
def test_the_runner_piece_hands_a_gnupg_home_of_its_own_and_ends_its_agent(tmp_path):
    # The caller hands a home of this case's own, so no run of this case,
    # before or after the piece's change, can reach the default home's agent.
    callers = tmp_path / "callers-gnupg"
    callers.mkdir(mode=0o700)
    done = _shell('igos_bus_private_run bash -c \'echo "GNUPGHOME=$GNUPGHOME"; '
                  'gpgconf --homedir "$GNUPGHOME" --launch gpg-agent && '
                  'echo "SOCKETDIR=$(gpgconf --homedir "$GNUPGHOME" --list-dirs socketdir)"\'',
                  env={**os.environ, "GNUPGHOME": str(callers)})
    lines = dict(line.split("=", 1) for line in done.stdout.splitlines() if "=" in line)
    home, socketdir = lines.get("GNUPGHOME", ""), lines.get("SOCKETDIR", "")
    try:
        assert done.returncode == 0, done.stdout + done.stderr
        assert home and home != str(callers), (
            f"the command was handed the caller's GnuPG home {home!r}, not one of its own")
        survivors, remains = _ended(home, socketdir)
        assert not survivors, f"the command's gpg-agent outlived it: {survivors}"
        assert socketdir and not remains, f"the command's GnuPG socket directory {socketdir!r} outlived it"
        assert not os.path.exists(home), f"the command's GnuPG home {home} outlived it"
    finally:
        for each in {home, str(callers)} - {""}:
            _end_by_hand(each)


def test_a_probe_of_the_persons_manager_is_answered_by_the_floor_without_a_start():
    # The probe the tool-process cases ask before a real start: under the
    # floor the answer is no, and no manager client is started to give it.
    from intergen.tests import tool_process_fixture
    reason = _module().refuses(["systemctl", "--user", "is-system-running"])
    assert reason is not None and "user manager" in reason, reason
    assert tool_process_fixture.user_manager_answers() is False


_EXIT_CHILD = """
import json, os, sys
sys.path.insert(0, sys.argv[1])
from intergen.tests import state_isolation
from intergen.tests import private_session_bus as psb
psb.establish()
import gi
gi.require_version("Gio", "2.0")
import threading
from gi.repository import Gio, GLib
# A main loop running in a thread of its own, as a library that serves D-Bus
# runs one: GLib's closed signal, and with it exit-on-close, is dispatched there.
threading.Thread(target=GLib.MainLoop().run, daemon=True).start()
# Connections made as GLib makes a bus's shared connection: exit-on-close.
held = [Gio.bus_get_sync(Gio.BusType.SYSTEM, None), Gio.bus_get_sync(Gio.BusType.SESSION, None)]
print(json.dumps({"root": str(state_isolation.ROOT),
                  "pids": [bus.pid for bus in (psb._FLOOR, psb._SYSTEM_FLOOR) if bus is not None],
                  "exit_on_close": [c.get_exit_on_close() for c in held]}), flush=True)
"""


@needs_dbus
def test_a_gdbus_connection_to_the_runs_buses_does_not_cut_the_runs_exit_short():
    # GLib raises SIGTERM in a process whose exit-on-close connection loses its
    # bus; the run closes its own buses at exit, and the exit handlers after
    # that close must still run. Measured 2026-11-17: a collection of the other
    # roots, which connects to the system bus in-process, ended that way with
    # the run's session bus daemon left running.
    pytest.importorskip("gi")
    env = {key: value for key, value in os.environ.items()
           if key not in ("GDK_BACKEND", "BROADWAY_DISPLAY", "GSK_RENDERER")}
    done = subprocess.run([sys.executable, "-c", _EXIT_CHILD, str(_TREE)], capture_output=True,
                          text=True, timeout=60, env=env)
    reading = json.loads(done.stdout.splitlines()[-1])
    end = time.monotonic() + 10
    while any(Path(f"/proc/{pid}").exists() for pid in reading["pids"]) and time.monotonic() < end:
        time.sleep(0.1)
    alive = [pid for pid in reading["pids"] if Path(f"/proc/{pid}").exists()]
    try:
        assert reading["exit_on_close"] == [True, True], reading
        assert done.returncode == 0, (
            f"the run ended with status {done.returncode} at exit, not its own: {done.stderr[-400:]}")
        assert not alive, f"the run's bus daemons outlived it: {alive}"
        assert not Path(reading["root"]).exists(), f"the run's private state outlived it: {reading['root']}"
    finally:
        for pid in alive:
            os.kill(pid, 15)
        shutil.rmtree(reading["root"], ignore_errors=True)
