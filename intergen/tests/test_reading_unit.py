# SPDX-License-Identifier: GPL-3.0-or-later
"""A named unit is read through the supplied root's system-bus endpoint."""
import importlib
from pathlib import Path
import subprocess
from urllib.parse import unquote

import pytest


def reader():
    return importlib.import_module("intergen.readings.unit")


def fixture_bus(root):
    path = root / "run/dbus/system_bus_socket"
    path.parent.mkdir(parents=True)
    path.touch()
    return path


def reply(monkeypatch, root, text, code=0):
    output = root / "unit-show.txt"
    output.write_text(text)
    calls = []
    def run(argv, **kwargs):
        calls.append((argv, kwargs))
        assert unquote(kwargs["env"]["DBUS_SYSTEM_BUS_ADDRESS"]) == "unix:path=" + str(root / "run/dbus/system_bus_socket")
        assert set(kwargs["env"]) == {"PATH", "LC_ALL", "DBUS_SYSTEM_BUS_ADDRESS"}
        assert kwargs["stdin"] is subprocess.DEVNULL and kwargs["timeout"] == 5
        return subprocess.CompletedProcess(argv, code, output.read_text(), "failure" if code else "")
    monkeypatch.setattr(reader().subprocess, "run", run)
    return calls


@pytest.mark.parametrize("active,sub", [
    ("active", "running"), ("inactive", "dead"), ("failed", "failed"),
    ("activating", "start"), ("deactivating", "stop-sigterm"), ("reloading", "reload"),
    ("maintenance", "cleaning"),
])
def test_unit_states_are_kept_as_the_manager_prints_them(tmp_path, monkeypatch, active, sub):
    fixture_bus(tmp_path)
    calls = reply(monkeypatch, tmp_path,
                  f"SubState={sub}\nId=axunit.service\nUnitFileState=\nLoadState=loaded\nActiveState={active}\n")
    result = reader().read(tmp_path, "axunit")
    assert result == {"status": "ok", "readings": [{
        "name": "axunit.service", "load_state": "loaded", "active_state": active,
        "sub_state": sub, "unit_file_state": "",
    }], "errors": []}
    assert calls[0][0] == ["/usr/bin/systemctl", "--system", "--no-pager", "--all", "show",
                           "--property=Id,LoadState,ActiveState,SubState,UnitFileState", "--", "axunit.service"]


def test_not_found_and_missing_bus_are_not_present(tmp_path, monkeypatch):
    absent = {"status": "not present", "readings": [], "errors": []}
    assert reader().read(tmp_path, "axunit") == absent
    fixture_bus(tmp_path)
    reply(monkeypatch, tmp_path, "LoadState=not-found\n")
    assert reader().read(tmp_path, "axunit") == absent


@pytest.mark.parametrize("name", ["getty@tty1.service", r"dev-disk-by\x2duuid-example.device", "-.mount"])
def test_instance_escaped_device_and_root_mount_names_are_literal(tmp_path, monkeypatch, name):
    fixture_bus(tmp_path)
    calls = reply(monkeypatch, tmp_path, f"Id={name}\nLoadState=loaded\nActiveState=active\nSubState=active\n")
    assert reader().read(tmp_path, name)["status"] == "ok"
    assert calls[0][0][-2:] == ["--", name]


@pytest.mark.parametrize("name", ["", "../axunit", "--all", "a b", "a;true", "axunit.unknown", "x" * 256])
def test_invalid_names_never_reach_a_command(tmp_path, monkeypatch, name):
    def unexpected(*args, **kwargs):
        pytest.fail("an invalid unit reached a command")
    monkeypatch.setattr(reader().subprocess, "run", unexpected)
    result = reader().read(tmp_path, name)
    assert result["status"] == "unavailable" and result["readings"] == []


@pytest.mark.parametrize("output", ["ActiveState=active\n", "Id=axunit.service\nId=other.service\n", "broken\n"])
def test_incomplete_duplicate_or_malformed_output_is_unavailable(tmp_path, monkeypatch, output):
    fixture_bus(tmp_path)
    reply(monkeypatch, tmp_path, output)
    assert reader().read(tmp_path, "axunit")["status"] == "unavailable"


def test_command_failure_and_timeout_are_explicit(tmp_path, monkeypatch):
    fixture_bus(tmp_path)
    reply(monkeypatch, tmp_path, "", 1)
    assert reader().read(tmp_path, "axunit")["errors"]
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], 5)
    monkeypatch.setattr(reader().subprocess, "run", timeout)
    result = reader().read(tmp_path, "axunit")
    assert result["status"] == "unavailable" and result["errors"]


def test_bus_address_quotes_the_root_as_one_endpoint(tmp_path, monkeypatch):
    root = tmp_path / "quoted ,;=% ü"
    fixture_bus(root)
    calls = reply(monkeypatch, root, "Id=axunit.service\nLoadState=loaded\nActiveState=active\nSubState=running\n")
    assert reader().read(root, "axunit")["status"] == "ok"
    address = calls[0][1]["env"]["DBUS_SYSTEM_BUS_ADDRESS"]
    assert ";" not in address and "," not in address


def test_a_bus_link_outside_the_root_is_refused_before_the_command(tmp_path, monkeypatch):
    root = tmp_path / "root"
    fixture_bus(root).unlink()
    outside = tmp_path / "outside"
    outside.touch()
    (root / "run/dbus/system_bus_socket").symlink_to(outside)
    def unexpected(*args, **kwargs):
        pytest.fail("an escaping endpoint reached a command")
    monkeypatch.setattr(reader().subprocess, "run", unexpected)
    result = reader().read(root, "axunit")
    assert result["status"] == "unavailable" and "outside" in result["errors"][0]["error"]
