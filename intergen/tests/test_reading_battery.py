# SPDX-License-Identifier: GPL-3.0-or-later
"""Battery fixtures cover optional fields, removal, and explicit read errors."""

import importlib
from pathlib import Path

import pytest


def reader():
    try:
        return importlib.import_module("intergen.readings.battery").read
    except ModuleNotFoundError as error:
        assert error.name not in {"intergen.readings", "intergen.readings.battery"}, "battery reader is absent"
        raise


def put(root, device, **fields):
    path = root / "sys/class/power_supply" / device
    path.mkdir(parents=True, exist_ok=True)
    for name, value in fields.items():
        (path / name).write_text(value, encoding="utf-8")
    return path


def test_capacity_status_multiple_batteries_and_mains(tmp_path):
    put(tmp_path, "BAT0", type="Battery", present="1", capacity="73", status="Discharging")
    put(tmp_path, "BAT1", type="Battery", capacity="0", status="Charging")
    put(tmp_path, "AC", type="Mains", online="1")
    assert reader()(tmp_path) == {"status": "ok", "readings": [
        {"path": "sys/class/power_supply/BAT0", "name": "BAT0", "capacity_percent": 73, "charge_status": "Discharging", "scope": None},
        {"path": "sys/class/power_supply/BAT1", "name": "BAT1", "capacity_percent": 0, "charge_status": "Charging", "scope": None},
    ], "errors": []}


def test_absence_is_not_present(tmp_path):
    assert reader()(tmp_path) == {"status": "not present", "readings": [], "errors": []}


def test_mains_and_removed_battery_are_not_present(tmp_path):
    put(tmp_path, "BAT0", type="Battery", present="0")
    put(tmp_path, "AC", type="Mains")
    assert reader()(tmp_path) == {"status": "not present", "readings": [], "errors": []}


@pytest.mark.parametrize("fields,capacity,status", [({"capacity": "100"}, 100, None), ({"status": "Full"}, None, "Full")])
def test_an_optional_field_is_unknown_instead_of_invented(tmp_path, fields, capacity, status):
    put(tmp_path, "BAT0", type="Battery", **fields)
    result = reader()(tmp_path)
    assert result["status"] == "ok"
    assert result["readings"][0]["capacity_percent"] == capacity
    assert result["readings"][0]["charge_status"] == status


@pytest.mark.parametrize("fields", [{"capacity": "-1"}, {"capacity": "invalid"}, {"status": ""}, {"present": "unknown"}, {}])
def test_missing_or_invalid_readings_are_unavailable(tmp_path, fields):
    put(tmp_path, "BAT0", type="Battery", **fields)
    result = reader()(tmp_path)
    assert result["status"] == "unavailable"
    assert result["readings"] == []
    assert len(result["errors"]) == 1


def test_read_failure_retains_valid_battery(tmp_path, monkeypatch):
    denied = put(tmp_path, "BAT0", type="Battery", capacity="70") / "capacity"
    put(tmp_path, "BAT1", type="Battery", capacity="80")
    original = Path.read_text

    def read_text(path, *args, **kwargs):
        if path == denied:
            raise PermissionError("battery read denied")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    result = reader()(tmp_path)
    assert result["status"] == "unavailable"
    assert [row["name"] for row in result["readings"]] == ["BAT1"]
    assert result["errors"] == [{"path": "sys/class/power_supply/BAT0", "error": "battery read denied"}]


def test_class_enumeration_failure_is_reported(tmp_path, monkeypatch):
    denied = tmp_path / "sys/class/power_supply"
    original = Path.iterdir

    def iterdir(path):
        if path == denied:
            raise PermissionError("class read denied")
        return original(path)

    monkeypatch.setattr(Path, "iterdir", iterdir)
    assert reader()(tmp_path) == {"status": "unavailable", "readings": [], "errors": [{"path": "sys/class/power_supply", "error": "class read denied"}]}


def test_sysfs_link_inside_the_root_is_read(tmp_path):
    device = tmp_path / "sys/devices/battery"
    device.mkdir(parents=True)
    (device / "type").write_text("Battery")
    (device / "capacity").write_text("55")
    directory = tmp_path / "sys/class/power_supply"
    directory.mkdir(parents=True)
    (directory / "BAT0").symlink_to("../../devices/battery", target_is_directory=True)
    assert reader()(tmp_path)["readings"][0]["capacity_percent"] == 55


def test_a_fixture_link_stays_within_its_root(tmp_path):
    supplied = tmp_path / "supplied"
    outside = put(tmp_path, "BAT0", type="Battery", capacity="55")
    directory = supplied / "sys/class/power_supply"
    directory.mkdir(parents=True)
    (directory / "BAT0").symlink_to(outside, target_is_directory=True)
    result = reader()(supplied)
    assert result["status"] == "unavailable"
    assert result["readings"] == []
    assert "outside the supplied root" in result["errors"][0]["error"]


@pytest.mark.parametrize("value", [101, 104])
def test_capacity_above_one_hundred_is_preserved_as_reported(tmp_path, value):
    put(tmp_path, "BAT0", type="Battery", capacity=str(value), status="Charging")
    result = reader()(tmp_path)
    assert result["status"] == "ok"
    assert result["readings"][0]["capacity_percent"] == value
    assert result["errors"] == []


def test_device_and_system_batteries_keep_their_kernel_scope(tmp_path):
    put(tmp_path, "BAT0", type="Battery", capacity="80", scope="System")
    put(tmp_path, "mouse0", type="Battery", capacity="60", scope="Device")
    result = reader()(tmp_path)
    assert result["status"] == "ok"
    assert {row["name"]: row.get("scope") for row in result["readings"]} == {
        "BAT0": "System", "mouse0": "Device"}
