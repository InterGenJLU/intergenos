# SPDX-License-Identifier: GPL-3.0-or-later
"""Bluetooth fixtures distinguish controller presence from radio blocking."""

import importlib
from pathlib import Path

import pytest


def reader():
    try:
        return importlib.import_module("intergen.readings.bluetooth").read
    except ModuleNotFoundError as error:
        assert error.name not in {"intergen.readings", "intergen.readings.bluetooth"}, "bluetooth reader is absent"
        raise


def radio(root, name="rfkill0", **fields):
    path = root / "sys/class/rfkill" / name
    path.mkdir(parents=True, exist_ok=True)
    for key, value in fields.items():
        (path / key).write_text(value, encoding="utf-8")
    return path


def test_controller_presence_does_not_invent_power_or_pairing(tmp_path):
    (tmp_path / "sys/class/bluetooth/hci0").mkdir(parents=True)
    (tmp_path / "sys/class/bluetooth/hci0:1").mkdir()
    assert reader()(tmp_path) == {"status": "ok", "readings": [{"kind": "controller", "name": "hci0", "path": "sys/class/bluetooth/hci0"}], "errors": []}


@pytest.mark.parametrize("soft,hard", [("0", "0"), ("0", "1"), ("1", "0"), ("1", "1")])
def test_software_and_hardware_blocks_are_distinct(tmp_path, soft, hard):
    radio(tmp_path, type="bluetooth", soft=soft, hard=hard, name="rfkill0")
    result = reader()(tmp_path)
    assert result == {"status": "ok", "readings": [{"kind": "radio", "name": "rfkill0", "path": "sys/class/rfkill/rfkill0", "soft_blocked": soft == "1", "hard_blocked": hard == "1", "blocked": soft == "1" or hard == "1"}], "errors": []}


def test_absent_classes_are_not_present(tmp_path):
    assert reader()(tmp_path) == {"status": "not present", "readings": [], "errors": []}


def test_another_radio_kind_does_not_invent_bluetooth(tmp_path):
    radio(tmp_path, type="wlan", soft="invalid", hard="invalid")
    assert reader()(tmp_path) == {"status": "not present", "readings": [], "errors": []}


def test_controller_and_radio_records_are_both_kept(tmp_path):
    (tmp_path / "sys/class/bluetooth/hci0").mkdir(parents=True)
    radio(tmp_path, type="bluetooth", soft="0", hard="0")
    result = reader()(tmp_path)
    assert result["status"] == "ok"
    assert [row["kind"] for row in result["readings"]] == ["controller", "radio"]


@pytest.mark.parametrize("soft,hard", [("2", "0"), ("0", "invalid"), ("", "1")])
def test_invalid_block_flags_are_unavailable(tmp_path, soft, hard):
    radio(tmp_path, type="bluetooth", soft=soft, hard=hard)
    result = reader()(tmp_path)
    assert result["status"] == "unavailable"
    assert result["readings"] == []
    assert len(result["errors"]) == 1


def test_a_failed_radio_read_keeps_controller_presence(tmp_path, monkeypatch):
    (tmp_path / "sys/class/bluetooth/hci0").mkdir(parents=True)
    denied = radio(tmp_path, type="bluetooth", soft="0", hard="0") / "soft"
    original = Path.read_text

    def read_text(path, *args, **kwargs):
        if path == denied:
            raise PermissionError("radio read denied")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    result = reader()(tmp_path)
    assert result["status"] == "unavailable"
    assert result["readings"][0]["kind"] == "controller"
    assert result["errors"] == [{"path": "sys/class/rfkill/rfkill0", "error": "radio read denied"}]


def test_class_read_failure_is_not_absence(tmp_path, monkeypatch):
    denied = tmp_path / "sys/class/bluetooth"
    original = Path.iterdir

    def iterdir(path):
        if path == denied:
            raise PermissionError("class read denied")
        return original(path)

    monkeypatch.setattr(Path, "iterdir", iterdir)
    assert reader()(tmp_path) == {"status": "unavailable", "readings": [], "errors": [{"path": "sys/class/bluetooth", "error": "class read denied"}]}


def test_linked_controller_inside_the_root_is_present(tmp_path):
    (tmp_path / "sys/devices/controller").mkdir(parents=True)
    directory = tmp_path / "sys/class/bluetooth"
    directory.mkdir(parents=True)
    (directory / "hci0").symlink_to("../../devices/controller", target_is_directory=True)
    assert reader()(tmp_path)["readings"][0]["name"] == "hci0"


def test_fixture_links_cannot_report_another_root(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    supplied = tmp_path / "supplied"
    directory = supplied / "sys/class/bluetooth"
    directory.mkdir(parents=True)
    (directory / "hci0").symlink_to(outside, target_is_directory=True)
    result = reader()(supplied)
    assert result["status"] == "unavailable"
    assert result["readings"] == []
    assert "outside the supplied root" in result["errors"][0]["error"]
