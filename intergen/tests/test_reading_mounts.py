# SPDX-License-Identifier: GPL-3.0-or-later
"""Mount tables are parsed without reaching any mounted target."""
import importlib
import os
from pathlib import Path

import pytest


def reader():
    assert (Path(__file__).parents[1] / "readings/mounts.py").is_file(), "mounts reader is absent"
    return importlib.import_module("intergen.readings.mounts").read


def put(root, data):
    path = root / "proc/self/mounts"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())
    return path


def test_mounts_keep_device_target_type_and_options_in_kernel_order(tmp_path):
    put(tmp_path, "/dev/example / ext4 rw,relatime 0 0\ntmpfs /tmp tmpfs ro,nosuid 0 0\n")
    result = reader()(tmp_path)
    assert set(result) == {"status", "readings", "errors"}
    assert result["status"] == "ok" and not result["errors"]
    first, second = result["readings"]
    assert (first["device"], first["mount_point"], first["filesystem"], first["read_only"]) == ("/dev/example", "/", "ext4", False)
    assert second["options"] == ["ro", "nosuid"] and second["read_only"] is True
    assert all(row["path"] == "proc/self/mounts" for row in result["readings"])


def test_escaped_fields_decode_once_and_keep_non_utf8_path_bytes(tmp_path):
    put(tmp_path, b"device\\040one /space\\040tab\\011line\\012slash\\134040\xff ext4 rw 0 0\n")
    row, = reader()(tmp_path)["readings"]
    assert row["device"] == "device one"
    assert os.fsencode(row["mount_point"]) == b"/space tab\tline\nslash\\040\xff"


def test_same_device_at_multiple_mount_points_is_not_deduplicated(tmp_path):
    put(tmp_path, "/dev/example /first ext4 rw 0 0\n/dev/example /second ext4 ro 0 0\n")
    assert [row["mount_point"] for row in reader()(tmp_path)["readings"]] == ["/first", "/second"]


@pytest.mark.parametrize("data", [None, b""])
def test_absent_or_empty_table_is_named_not_present(tmp_path, data):
    if data is not None:
        put(tmp_path, data)
    result = reader()(str(tmp_path))
    assert result == {"status": "not present", "readings": [{"path": "proc/self/mounts", "label": "Mounts visible to this process", "status": "not present"}], "errors": []}


@pytest.mark.parametrize("line", [
    "too few fields",
    "device relative ext4 rw 0 0",
    "device / ext4 rw bad 0",
    "device / ext4 ro,rw 0 0",
    "device / ext4 nosuid 0 0",
    r"device /bad\099 ext4 rw 0 0",
])
def test_bad_record_is_reported_and_good_sibling_is_kept(tmp_path, line):
    put(tmp_path, line + "\ntmpfs /tmp tmpfs rw 0 0\n")
    result = reader()(tmp_path)
    assert result["status"] == "unavailable"
    assert len(result["errors"]) == 1 and result["errors"][0]["line"] == 1
    assert result["readings"][0]["mount_point"] == "/tmp"


def test_read_denial_is_not_absence(tmp_path, monkeypatch):
    path = put(tmp_path, "")
    original = Path.read_bytes
    def read_bytes(candidate):
        if candidate == path:
            raise PermissionError("read denied")
        return original(candidate)
    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    result = reader()(tmp_path)
    assert result["status"] == "unavailable"
    assert result["errors"] == [{"path": "proc/self/mounts", "error": "read denied"}]


def test_mount_targets_are_data_and_never_opened(tmp_path, monkeypatch):
    path = put(tmp_path, "remote:/volume /no-such-mount examplefs rw 0 0\n")
    original = Path.read_bytes
    seen = []
    def read_bytes(candidate):
        seen.append(candidate)
        assert candidate == path
        return original(candidate)
    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    assert reader()(tmp_path)["status"] == "ok" and seen == [path]


def test_table_symlink_outside_supplied_root_is_unavailable(tmp_path):
    outside = put(tmp_path, "tmpfs / tmpfs rw 0 0\n")
    root = tmp_path / "fixture"
    (root / "proc/self").mkdir(parents=True)
    (root / "proc/self/mounts").symlink_to(outside)
    result = reader()(root)
    assert result["status"] == "unavailable" and not result["readings"]
    assert "outside the supplied root" in result["errors"][0]["error"]


def test_kernel_device_hash_escape_and_octal_filename_bytes_are_decoded(tmp_path):
    put(tmp_path, b"device\\043name /name\\303\\251\\377 ext4 rw 0 0\n")
    result = reader()(tmp_path)
    assert result["status"] == "ok" and not result["errors"]
    row, = result["readings"]
    assert row["device"] == "device#name"
    assert os.fsencode(row["mount_point"]) == b"/name\xc3\xa9\xff"


def test_escaped_option_comma_stays_inside_its_value(tmp_path):
    put(tmp_path, b"device / ext4 rw,context=alpha\\054ro 0 0\n")
    result = reader()(tmp_path)
    assert result["status"] == "ok" and not result["errors"]
    row, = result["readings"]
    assert row["options"] == ["rw", "context=alpha,ro"]
    assert row["read_only"] is False
