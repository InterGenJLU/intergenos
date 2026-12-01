# SPDX-License-Identifier: GPL-3.0-or-later
"""Fan readings distinguish a stopped fan, absent hardware, and failed reads."""

import importlib
from pathlib import Path

import pytest


def reader():
    try:
        return importlib.import_module("intergen.readings.fans").read
    except ModuleNotFoundError as error:
        assert error.name not in {"intergen.readings", "intergen.readings.fans"}, "fans reader is absent"
        raise


def put(root, name, value):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")
    return path


def test_rpm_labels_zero_and_multiple_fans(tmp_path):
    base = "sys/class/hwmon/hwmon0/"
    for name, value in {"name": "chip", "fan1_label": "CPU", "fan1_input": "1850\n", "fan2_input": "0", "fan1_min": "900", "temp1_input": "40000"}.items():
        put(tmp_path, base + name, value)
    assert reader()(tmp_path) == {"status": "ok", "readings": [
        {"path": base + "fan1_input", "label": "chip: CPU", "rpm": 1850},
        {"path": base + "fan2_input", "label": "chip: fan2", "rpm": 0},
    ], "errors": []}


def test_missing_class_is_not_present(tmp_path):
    assert reader()(tmp_path) == {"status": "not present", "readings": [], "errors": []}


def test_other_monitor_attributes_do_not_invent_fans(tmp_path):
    put(tmp_path, "sys/class/hwmon/hwmon0/temp1_input", "40000")
    put(tmp_path, "sys/class/hwmon/hwmon0/fan1_min", "900")
    assert reader()(tmp_path) == {"status": "not present", "readings": [], "errors": []}


@pytest.mark.parametrize("value", ["-1", "invalid", "1.5", ""])
def test_invalid_speeds_are_unavailable(tmp_path, value):
    put(tmp_path, "sys/class/hwmon/hwmon0/fan1_input", value)
    result = reader()(tmp_path)
    assert result["status"] == "unavailable"
    assert result["readings"] == []
    assert len(result["errors"]) == 1
    assert result["errors"][0]["path"] == "sys/class/hwmon/hwmon0/fan1_input"


def test_read_failure_is_reported_beside_valid_readings(tmp_path, monkeypatch):
    denied = put(tmp_path, "sys/class/hwmon/hwmon0/fan1_input", "1200")
    put(tmp_path, "sys/class/hwmon/hwmon1/fan1_input", "1400")
    original = Path.read_text

    def read_text(path, *args, **kwargs):
        if path == denied:
            raise PermissionError("fan read denied")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    result = reader()(tmp_path)
    assert result["status"] == "unavailable"
    assert [row["rpm"] for row in result["readings"]] == [1400]
    assert result["errors"] == [{"path": "sys/class/hwmon/hwmon0/fan1_input", "error": "fan read denied"}]


def test_enumeration_failure_is_not_absence(tmp_path, monkeypatch):
    denied = tmp_path / "sys/class/hwmon"
    original = Path.iterdir

    def iterdir(path):
        if path == denied:
            raise PermissionError("class read denied")
        return original(path)

    monkeypatch.setattr(Path, "iterdir", iterdir)
    result = reader()(tmp_path)
    assert result == {"status": "unavailable", "readings": [], "errors": [{"path": "sys/class/hwmon", "error": "class read denied"}]}


def test_links_inside_the_fixture_root_work(tmp_path):
    put(tmp_path, "sys/devices/chip/fan1_input", "1550")
    directory = tmp_path / "sys/class/hwmon"
    directory.mkdir(parents=True)
    (directory / "hwmon0").symlink_to("../../devices/chip", target_is_directory=True)
    assert reader()(tmp_path)["readings"] == [{"path": "sys/class/hwmon/hwmon0/fan1_input", "label": "hwmon0: fan1", "rpm": 1550}]


def test_links_outside_the_fixture_root_are_unavailable(tmp_path):
    supplied = tmp_path / "supplied"
    put(tmp_path, "outside/fan1_input", "1550")
    directory = supplied / "sys/class/hwmon"
    directory.mkdir(parents=True)
    (directory / "hwmon0").symlink_to(tmp_path / "outside", target_is_directory=True)
    result = reader()(supplied)
    assert result["status"] == "unavailable"
    assert result["readings"] == []
    assert "outside the supplied root" in result["errors"][0]["error"]
