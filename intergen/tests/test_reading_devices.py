# SPDX-License-Identifier: GPL-3.0-or-later
"""Device-class listings stay within the named fixture class."""

import importlib
from pathlib import Path

import pytest


def reader():
    try:
        return importlib.import_module("intergen.readings.devices").read
    except ModuleNotFoundError as error:
        assert error.name not in {"intergen.readings", "intergen.readings.devices"}, "devices reader is absent"
        raise


def test_only_the_named_class_is_listed_in_stable_order(tmp_path):
    for name in ("net/wifi0", "net/ether0", "block/disk0"):
        (tmp_path / "sys/class" / name).mkdir(parents=True)
    (tmp_path / "sys/class/net/metadata").write_text("not a device")
    assert reader()("net", tmp_path) == {"status": "ok", "class": "net", "readings": [
        {"name": "ether0", "path": "sys/class/net/ether0"},
        {"name": "wifi0", "path": "sys/class/net/wifi0"},
    ], "errors": []}


@pytest.mark.parametrize("name", ["net", "video4linux", "custom-class", "custom_class", "custom.class"])
def test_a_missing_named_class_is_not_present(tmp_path, name):
    assert reader()(name, tmp_path) == {"status": "not present", "class": name, "readings": [], "errors": []}


def test_an_empty_class_is_not_present(tmp_path):
    (tmp_path / "sys/class/net").mkdir(parents=True)
    assert reader()("net", tmp_path)["status"] == "not present"


@pytest.mark.parametrize("name", ["", ".", "..", "../other", "/net", "net/other", None])
def test_invalid_class_names_are_unavailable(tmp_path, name):
    result = reader()(name, tmp_path)
    assert result["status"] == "unavailable"
    assert result["readings"] == []
    assert result["errors"] == [{"path": "sys/class", "error": "device class must be one class name"}]


def test_sysfs_links_to_devices_inside_the_root_work(tmp_path):
    (tmp_path / "sys/devices/virtual/net/lo").mkdir(parents=True)
    directory = tmp_path / "sys/class/net"
    directory.mkdir(parents=True)
    (directory / "lo").symlink_to("../../devices/virtual/net/lo", target_is_directory=True)
    assert reader()("net", tmp_path) == {"status": "ok", "class": "net", "readings": [{"name": "lo", "path": "sys/class/net/lo"}], "errors": []}


def test_failed_entry_keeps_other_entries_and_reports_the_error(tmp_path, monkeypatch):
    directory = tmp_path / "sys/class/net"
    for name in ("net0", "net1"):
        (directory / name).mkdir(parents=True)
    original = Path.stat

    def read_stat(path, *args, **kwargs):
        if path == directory / "net0":
            raise PermissionError("device read denied")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", read_stat)
    result = reader()("net", tmp_path)
    assert result["status"] == "unavailable"
    assert result["readings"] == [{"name": "net1", "path": "sys/class/net/net1"}]
    assert result["errors"] == [{"path": "sys/class/net/net0", "error": "device read denied"}]


def test_class_enumeration_errors_are_not_absence(tmp_path, monkeypatch):
    directory = tmp_path / "sys/class/net"
    original = Path.iterdir

    def iterdir(path):
        if path == directory:
            raise PermissionError("class read denied")
        return original(path)

    monkeypatch.setattr(Path, "iterdir", iterdir)
    result = reader()("net", tmp_path)
    assert result["status"] == "unavailable"
    assert result["errors"] == [{"path": "sys/class/net", "error": "class read denied"}]


def test_a_broken_device_link_is_an_explicit_error(tmp_path):
    directory = tmp_path / "sys/class/net"
    directory.mkdir(parents=True)
    (directory / "net0").symlink_to("../../devices/missing", target_is_directory=True)
    result = reader()("net", tmp_path)
    assert result["status"] == "unavailable"
    assert result["readings"] == []
    assert len(result["errors"]) == 1


def test_fixture_links_cannot_list_another_root(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    supplied = tmp_path / "supplied"
    directory = supplied / "sys/class/net"
    directory.mkdir(parents=True)
    (directory / "net0").symlink_to(outside, target_is_directory=True)
    result = reader()("net", supplied)
    assert result["status"] == "unavailable"
    assert result["readings"] == []
    assert "outside the supplied root" in result["errors"][0]["error"]
