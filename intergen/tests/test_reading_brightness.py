# SPDX-License-Identifier: GPL-3.0-or-later
"""Backlight fixtures keep requested and actual brightness distinct."""

import importlib
from pathlib import Path

import pytest


def reader():
    try:
        return importlib.import_module("intergen.readings.brightness").read
    except ModuleNotFoundError as error:
        assert error.name not in {"intergen.readings", "intergen.readings.brightness"}, "brightness reader is absent"
        raise


def put(root, device="panel0", **fields):
    path = root / "sys/class/backlight" / device
    path.mkdir(parents=True, exist_ok=True)
    for name, value in fields.items():
        (path / name).write_text(value, encoding="utf-8")
    return path


def test_actual_brightness_controls_the_reported_percent(tmp_path):
    put(tmp_path, brightness="80", max_brightness="100", actual_brightness="25")
    assert reader()(tmp_path) == {"status": "ok", "readings": [{
        "path": "sys/class/backlight/panel0", "name": "panel0", "brightness": 80,
        "max_brightness": 100, "actual_brightness": 25, "percent": 25.0,
        "percent_source": "actual_brightness",
    }], "errors": []}


def test_missing_actual_value_is_explicit_and_uses_the_setting(tmp_path):
    put(tmp_path, brightness="5", max_brightness="40")
    result = reader()(tmp_path)
    assert result["status"] == "ok"
    assert result["readings"][0]["actual_brightness"] is None
    assert result["readings"][0]["percent"] == 12.5
    assert result["readings"][0]["percent_source"] == "brightness"


def test_zero_brightness_is_a_reading_not_absence(tmp_path):
    put(tmp_path, brightness="0", max_brightness="100", actual_brightness="0")
    result = reader()(tmp_path)
    assert result["status"] == "ok"
    assert result["readings"][0]["percent"] == 0


def test_absent_backlight_is_not_present(tmp_path):
    assert reader()(tmp_path) == {"status": "not present", "readings": [], "errors": []}


def test_empty_class_is_not_present(tmp_path):
    (tmp_path / "sys/class/backlight").mkdir(parents=True)
    assert reader()(tmp_path) == {"status": "not present", "readings": [], "errors": []}


@pytest.mark.parametrize("overrides", [{"brightness": "invalid"}, {"brightness": "-1"}, {"actual_brightness": "-1"}, {"max_brightness": "0"}, {"max_brightness": "-1"}, {"max_brightness": "1.5"}])
def test_invalid_counters_are_unavailable(tmp_path, overrides):
    fields = {"brightness": "20", "max_brightness": "100"}
    fields.update(overrides)
    put(tmp_path, **fields)
    result = reader()(tmp_path)
    assert result["status"] == "unavailable"
    assert result["readings"] == []
    assert len(result["errors"]) == 1


def test_reported_values_are_not_clamped_to_the_maximum(tmp_path):
    put(tmp_path, brightness="104", max_brightness="100")
    result = reader()(tmp_path)
    assert result["status"] == "ok"
    assert result["readings"][0]["brightness"] == 104
    assert result["readings"][0]["percent"] == 104


def test_failed_read_keeps_other_devices(tmp_path, monkeypatch):
    denied = put(tmp_path, "panel0", brightness="20", max_brightness="100") / "brightness"
    put(tmp_path, "panel1", brightness="40", max_brightness="100")
    original = Path.read_text

    def read_text(path, *args, **kwargs):
        if path == denied:
            raise PermissionError("brightness read denied")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    result = reader()(tmp_path)
    assert result["status"] == "unavailable"
    assert [row["name"] for row in result["readings"]] == ["panel1"]
    assert result["errors"] == [{"path": "sys/class/backlight/panel0", "error": "brightness read denied"}]


def test_class_read_failure_is_not_absence(tmp_path, monkeypatch):
    denied = tmp_path / "sys/class/backlight"
    original = Path.iterdir

    def iterdir(path):
        if path == denied:
            raise PermissionError("class read denied")
        return original(path)

    monkeypatch.setattr(Path, "iterdir", iterdir)
    assert reader()(tmp_path) == {"status": "unavailable", "readings": [], "errors": [{"path": "sys/class/backlight", "error": "class read denied"}]}


def test_sysfs_link_inside_the_root_is_read(tmp_path):
    device = tmp_path / "sys/devices/panel"
    device.mkdir(parents=True)
    (device / "brightness").write_text("5")
    (device / "max_brightness").write_text("10")
    directory = tmp_path / "sys/class/backlight"
    directory.mkdir(parents=True)
    (directory / "panel0").symlink_to("../../devices/panel", target_is_directory=True)
    assert reader()(tmp_path)["readings"][0]["percent"] == 50


def test_fixture_links_stay_within_the_supplied_root(tmp_path):
    outside = put(tmp_path, brightness="5", max_brightness="10")
    supplied = tmp_path / "supplied"
    directory = supplied / "sys/class/backlight"
    directory.mkdir(parents=True)
    (directory / "panel0").symlink_to(outside, target_is_directory=True)
    result = reader()(supplied)
    assert result["status"] == "unavailable"
    assert result["readings"] == []
    assert "outside the supplied root" in result["errors"][0]["error"]
