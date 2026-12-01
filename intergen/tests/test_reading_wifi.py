# SPDX-License-Identifier: GPL-3.0-or-later
"""Wireless fixtures keep interface state distinct from radio blocks."""

import importlib
from pathlib import Path

import pytest


def reader():
    try:
        return importlib.import_module("intergen.readings.wifi").read
    except ModuleNotFoundError as error:
        assert error.name not in {"intergen.readings", "intergen.readings.wifi"}, "wifi reader is absent"
        raise


def interface(root, node="wifi0", state="up", marker="wireless"):
    path = root / "sys/class/net" / node
    path.mkdir(parents=True, exist_ok=True)
    (path / "operstate").write_text(state)
    if marker:
        (path / marker).mkdir()
    return path


def radio(root, node="rfkill0", **fields):
    path = root / "sys/class/rfkill" / node
    path.mkdir(parents=True, exist_ok=True)
    for key, value in fields.items():
        (path / key).write_text(value)
    return path


def test_only_wireless_interfaces_are_reported_with_their_state(tmp_path):
    interface(tmp_path, "wifi0", "up")
    interface(tmp_path, "wifi1", "down", "phy80211")
    interface(tmp_path, "ether0", "up", None)
    assert reader()(tmp_path) == {"status": "ok", "readings": [
        {"kind": "interface", "name": "wifi0", "path": "sys/class/net/wifi0", "operstate": "up"},
        {"kind": "interface", "name": "wifi1", "path": "sys/class/net/wifi1", "operstate": "down"},
    ], "errors": []}


@pytest.mark.parametrize("soft,hard", [("0", "0"), ("0", "1"), ("1", "0"), ("1", "1")])
def test_radio_blocks_are_reported_independently(tmp_path, soft, hard):
    radio(tmp_path, type="wlan", soft=soft, hard=hard, name="phy0")
    assert reader()(tmp_path) == {"status": "ok", "readings": [{"kind": "radio", "name": "phy0", "path": "sys/class/rfkill/rfkill0", "soft_blocked": soft == "1", "hard_blocked": hard == "1", "blocked": soft == "1" or hard == "1"}], "errors": []}


def test_absence_is_not_present(tmp_path):
    assert reader()(tmp_path) == {"status": "not present", "readings": [], "errors": []}


def test_wired_interfaces_and_bluetooth_do_not_invent_wifi(tmp_path):
    interface(tmp_path, "ether0", "up", None)
    radio(tmp_path, type="bluetooth", soft="invalid", hard="invalid")
    assert reader()(tmp_path) == {"status": "not present", "readings": [], "errors": []}


def test_a_regular_file_is_not_a_wireless_directory_marker(tmp_path):
    path = interface(tmp_path, "ether0", "up", None)
    (path / "wireless").write_text("not a wireless directory")
    assert reader()(tmp_path)["status"] == "not present"


@pytest.mark.parametrize("state", ["down", "dormant", "unknown"])
def test_non_up_interface_states_remain_readings(tmp_path, state):
    interface(tmp_path, state=state)
    result = reader()(tmp_path)
    assert result["status"] == "ok"
    assert result["readings"][0]["operstate"] == state


def test_an_empty_interface_state_is_unavailable(tmp_path):
    interface(tmp_path, state="")
    result = reader()(tmp_path)
    assert result["status"] == "unavailable"
    assert result["readings"] == []
    assert len(result["errors"]) == 1


def test_invalid_radio_state_is_unavailable(tmp_path):
    radio(tmp_path, type="wlan", soft="2", hard="0")
    result = reader()(tmp_path)
    assert result["status"] == "unavailable"
    assert result["readings"] == []


def test_a_failed_interface_read_keeps_radio_state(tmp_path, monkeypatch):
    denied = interface(tmp_path) / "operstate"
    radio(tmp_path, type="wlan", soft="1", hard="0")
    original = Path.read_text

    def read_text(path, *args, **kwargs):
        if path == denied:
            raise PermissionError("interface read denied")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    result = reader()(tmp_path)
    assert result["status"] == "unavailable"
    assert [row["kind"] for row in result["readings"]] == ["radio"]
    assert result["errors"] == [{"path": "sys/class/net/wifi0", "error": "interface read denied"}]


def test_class_read_failure_is_reported(tmp_path, monkeypatch):
    denied = tmp_path / "sys/class/net"
    original = Path.iterdir

    def iterdir(path):
        if path == denied:
            raise PermissionError("class read denied")
        return original(path)

    monkeypatch.setattr(Path, "iterdir", iterdir)
    assert reader()(tmp_path) == {"status": "unavailable", "readings": [], "errors": [{"path": "sys/class/net", "error": "class read denied"}]}


def test_sysfs_device_links_within_the_root_work(tmp_path):
    device = tmp_path / "sys/devices/wifi"
    (device / "wireless").mkdir(parents=True)
    (device / "operstate").write_text("up")
    directory = tmp_path / "sys/class/net"
    directory.mkdir(parents=True)
    (directory / "wifi0").symlink_to("../../devices/wifi", target_is_directory=True)
    assert reader()(tmp_path)["readings"][0]["operstate"] == "up"


def test_fixture_links_cannot_read_another_root(tmp_path):
    outside = interface(tmp_path)
    supplied = tmp_path / "supplied"
    directory = supplied / "sys/class/net"
    directory.mkdir(parents=True)
    (directory / "wifi0").symlink_to(outside, target_is_directory=True)
    result = reader()(supplied)
    assert result["status"] == "unavailable"
    assert result["readings"] == []
    assert "outside the supplied root" in result["errors"][0]["error"]


def test_regular_class_file_beside_an_interface_is_ignored(tmp_path):
    interface(tmp_path)
    (tmp_path / "sys/class/net/bonding_masters").write_text("")
    assert reader()(tmp_path) == {"status": "ok", "readings": [
        {"kind": "interface", "name": "wifi0", "path": "sys/class/net/wifi0", "operstate": "up"},
    ], "errors": []}
