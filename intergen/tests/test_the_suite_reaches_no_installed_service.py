# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The suite's cases reach no installed service through the session bus.

The bus a run's cases reach is asked, by the bus itself, what it can activate
and whose bases its daemon runs on, and the check that says so is shown to
refuse a bus that can activate the assistant. The mechanism is in
intergen/tests/private_session_bus.py.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

from intergen.tests import state_isolation

_HERE = Path(__file__).resolve().parent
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


@needs_dbus
def test_the_bus_a_case_reaches_is_the_runs_own():
    psb = _module()
    assert psb.STOOD_ASIDE is None and psb.UNAVAILABLE is None
    assert os.environ["DBUS_SESSION_BUS_ADDRESS"] == psb.ADDRESS
    assert psb.refusal(psb.ADDRESS) is None
    assert "can activate nothing" in psb.header()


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


def test_a_case_on_the_runners_bus_or_on_none_is_refused(monkeypatch):
    psb = _module()
    monkeypatch.setattr(psb, "RUNNER_ADDRESS", "unix:path=/tmp/igos-runners-bus,guid=0")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/tmp/igos-runners-bus")
    with pytest.raises(psb.PrivateBusRefused, match="never put the runner's back"):
        psb.check_case("a-case", marked=False)
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS")
    with pytest.raises(psb.PrivateBusRefused):
        psb.check_case("a-case", marked=False)


def test_a_marked_case_fails_by_name_when_the_run_has_no_bus(monkeypatch):
    psb = _module()
    monkeypatch.setattr(psb, "UNAVAILABLE", "dbus-daemon is not installed")
    with pytest.raises(pytest.fail.Exception, match="dbus-daemon is not installed"):
        psb.check_case("a-case", marked=True)
    psb.check_case("an-unmarked-case", marked=False)


_CHILD = """
import json, os, sys
sys.path.insert(0, sys.argv[1])
from intergen.tests import private_session_bus as psb
psb.establish()
print(json.dumps({"address": os.environ.get("DBUS_SESSION_BUS_ADDRESS"), "floor": psb.ADDRESS,
                  "unavailable": psb.UNAVAILABLE, "stood_aside": psb.STOOD_ASIDE}))
"""


def _establish_in_a_child(**environment) -> dict:
    env = {**os.environ, "DBUS_SESSION_BUS_ADDRESS": "unix:path=/tmp/igos-runners-bus"}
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


def test_the_installed_tier_keeps_the_runners_bus():
    reading = _establish_in_a_child(INTERGENOS_INSTALLED_GATES="1")
    assert reading["address"] == "unix:path=/tmp/igos-runners-bus"
    assert reading["floor"] is None and "INTERGENOS_INSTALLED_GATES=1" in reading["stood_aside"]
