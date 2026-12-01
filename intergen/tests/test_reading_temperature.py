# SPDX-License-Identifier: GPL-3.0-or-later
"""Temperature readings use the supplied filesystem and preserve read failures."""

import importlib
from pathlib import Path

import pytest


def reader():
    try:
        return importlib.import_module("intergen.readings.temperature").read
    except ModuleNotFoundError as error:
        assert error.name not in {"intergen.readings", "intergen.readings.temperature"}, "temperature reader is absent"
        raise


def put(root, name, value):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")
    return path


def test_thermal_values_include_zero_and_negative_temperatures(tmp_path):
    for number, value in enumerate(("42000", "0", "-12500")):
        put(tmp_path, f"sys/class/thermal/thermal_zone{number}/type", f"sensor{number}")
        put(tmp_path, f"sys/class/thermal/thermal_zone{number}/temp", value)
    result = reader()(tmp_path)
    assert result == {"status": "ok", "readings": [
        {"path": f"sys/class/thermal/thermal_zone{number}/temp", "label": f"sensor{number}", "celsius": value}
        for number, value in enumerate((42.0, 0.0, -12.5))
    ], "errors": []}


def test_hwmon_inputs_use_labels_and_millidegrees(tmp_path):
    base = "sys/class/hwmon/hwmon0/"
    put(tmp_path, base + "name", "coretemp")
    put(tmp_path, base + "temp1_label", "Package id 0")
    put(tmp_path, base + "temp1_input", "43750\n")
    put(tmp_path, base + "temp1_max", "100000")
    put(tmp_path, base + "temp2_input", "40000")
    result = reader()(tmp_path)
    assert result == {"status": "ok", "readings": [
        {"path": base + "temp1_input", "label": "coretemp: Package id 0", "celsius": 43.75},
        {"path": base + "temp2_input", "label": "coretemp: temp2", "celsius": 40.0},
    ], "errors": []}


def test_missing_classes_are_not_present(tmp_path):
    assert reader()(tmp_path) == {"status": "not present", "readings": [], "errors": []}


def test_empty_classes_and_unrelated_files_are_not_present(tmp_path):
    put(tmp_path, "sys/class/hwmon/hwmon0/name", "other")
    put(tmp_path, "sys/class/hwmon/hwmon0/fan1_input", "1500")
    put(tmp_path, "sys/class/thermal/cooling_device0/cur_state", "1")
    assert reader()(tmp_path) == {"status": "not present", "readings": [], "errors": []}


def test_both_temperature_sources_are_kept(tmp_path):
    put(tmp_path, "sys/class/thermal/thermal_zone0/temp", "20000")
    put(tmp_path, "sys/class/hwmon/hwmon0/temp1_input", "30000")
    result = reader()(tmp_path)
    assert result["status"] == "ok"
    assert {row["celsius"] for row in result["readings"]} == {20.0, 30.0}
    assert {row["label"] for row in result["readings"]} == {"thermal_zone0", "hwmon0: temp1"}


@pytest.mark.parametrize("value", ["not-a-number", "NaN", "42000.5", ""])
def test_invalid_values_are_unavailable_not_absent(tmp_path, value):
    put(tmp_path, "sys/class/thermal/thermal_zone0/temp", value)
    result = reader()(tmp_path)
    assert result["status"] == "unavailable"
    assert result["readings"] == []
    assert len(result["errors"]) == 1
    assert result["errors"][0]["path"] == "sys/class/thermal/thermal_zone0/temp"


def test_a_failed_read_keeps_other_readings_and_reports_the_failure(tmp_path, monkeypatch):
    denied = put(tmp_path, "sys/class/thermal/thermal_zone0/temp", "40000")
    put(tmp_path, "sys/class/thermal/thermal_zone1/temp", "50000")
    original = Path.read_text

    def read_text(path, *args, **kwargs):
        if path == denied:
            raise PermissionError("temperature read denied")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    result = reader()(tmp_path)
    assert result["status"] == "unavailable"
    assert [row["celsius"] for row in result["readings"]] == [50.0]
    assert result["errors"] == [{"path": "sys/class/thermal/thermal_zone0/temp", "error": "temperature read denied"}]


def test_class_enumeration_failure_is_unavailable(tmp_path, monkeypatch):
    denied = tmp_path / "sys/class/thermal"
    original = Path.iterdir

    def iterdir(path):
        if path == denied:
            raise PermissionError("class read denied")
        return original(path)

    monkeypatch.setattr(Path, "iterdir", iterdir)
    result = reader()(tmp_path)
    assert result["status"] == "unavailable"
    assert result["errors"] == [{"path": "sys/class/thermal", "error": "class read denied"}]


def test_sysfs_style_links_within_the_supplied_root_work(tmp_path):
    put(tmp_path, "sys/devices/chip/temp1_input", "34500")
    directory = tmp_path / "sys/class/hwmon"
    directory.mkdir(parents=True)
    (directory / "hwmon0").symlink_to("../../devices/chip", target_is_directory=True)
    result = reader()(tmp_path)
    assert result["status"] == "ok"
    assert result["readings"][0]["celsius"] == 34.5


def test_a_fixture_link_cannot_read_another_root(tmp_path):
    supplied = tmp_path / "supplied"
    put(tmp_path, "outside/temp1_input", "99999")
    directory = supplied / "sys/class/hwmon"
    directory.mkdir(parents=True)
    (directory / "hwmon0").symlink_to(tmp_path / "outside", target_is_directory=True)
    result = reader()(supplied)
    assert result["status"] == "unavailable"
    assert result["readings"] == []
    assert "outside the supplied root" in result["errors"][0]["error"]
