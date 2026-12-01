# SPDX-License-Identifier: GPL-3.0-or-later
"""Named process readings use only the supplied process filesystem."""
import importlib
from pathlib import Path

import pytest


def reader():
    return importlib.import_module("intergen.readings.program").read


def put(root, relative, value):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(value)
    return path


def test_a_named_program_is_found_by_its_process_name(tmp_path):
    put(tmp_path, "proc/17/comm", b"axworker\n")
    put(tmp_path, "proc/17/cmdline", b"/usr/bin/axworker\0--example\0")
    put(tmp_path, "proc/18/comm", b"other\n")
    put(tmp_path, "proc/18/cmdline", b"other\0")
    assert reader()(tmp_path, "axworker") == {
        "status": "ok", "readings": [{"name": "axworker", "running": True, "pids": [17]}],
        "errors": [],
    }


def test_long_names_use_the_first_argument_without_reading_later_arguments(tmp_path):
    name = "a-long-program-name"
    put(tmp_path, "proc/8/comm", name[:15].encode() + b"\n")
    put(tmp_path, "proc/8/cmdline", b"/usr/bin/" + name.encode() + b"\0\xffsecret\0")
    assert reader()(tmp_path, name)["readings"][0]["pids"] == [8]


def test_a_prefix_or_an_argument_is_not_a_program_match(tmp_path):
    put(tmp_path, "proc/8/comm", b"axworker-extra\n")
    put(tmp_path, "proc/8/cmdline", b"/usr/bin/other\0axworker\0")
    assert reader()(tmp_path, "axworker")["readings"] == [
        {"name": "axworker", "running": False, "pids": []}
    ]


def test_all_matching_pids_are_sorted(tmp_path):
    for pid in (40, 3):
        put(tmp_path, f"proc/{pid}/comm", b"axworker\n")
        put(tmp_path, f"proc/{pid}/cmdline", b"axworker\0")
    assert reader()(tmp_path, "axworker")["readings"][0]["pids"] == [3, 40]


def test_absent_procfs_is_not_present(tmp_path):
    assert reader()(tmp_path, "axworker") == {
        "status": "not present", "readings": [], "errors": [],
    }


def test_a_process_that_disappeared_does_not_make_the_scan_fail(tmp_path):
    (tmp_path / "proc/8").mkdir(parents=True)
    assert reader()(tmp_path, "axworker") == {
        "status": "ok", "readings": [{"name": "axworker", "running": False, "pids": []}],
        "errors": [],
    }


def test_a_process_reaped_during_read_is_gone(tmp_path, monkeypatch):
    reaped = put(tmp_path, "proc/8/comm", b"axworker\n")
    original = Path.read_text
    def read_text(path, *args, **kwargs):
        if path == reaped:
            raise ProcessLookupError("process was reaped after open")
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", read_text)
    assert reader()(tmp_path, "axworker") == {
        "status": "ok", "readings": [{"name": "axworker", "running": False, "pids": []}],
        "errors": [],
    }


@pytest.mark.parametrize("name", ["", "../axworker", "-axworker", "a b", "a;true", "x" * 256])
def test_invalid_names_are_reported_before_reading_procfs(tmp_path, name, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("an invalid name reached procfs")
    monkeypatch.setattr(Path, "iterdir", unexpected)
    result = reader()(tmp_path, name)
    assert result["status"] == "unavailable"
    assert result["readings"] == [] and result["errors"]


def test_a_denied_process_read_is_not_a_false_negative(tmp_path, monkeypatch):
    denied = put(tmp_path, "proc/8/comm", b"axworker\n")
    original = Path.read_text
    def read_text(path, *args, **kwargs):
        if path == denied:
            raise PermissionError("process name denied")
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", read_text)
    result = reader()(tmp_path, "axworker")
    assert result["status"] == "unavailable"
    assert result["errors"] == [{"path": "proc/8/comm", "error": "process name denied"}]


def test_a_process_directory_cannot_escape_the_fixture_root(tmp_path):
    root = tmp_path / "root"
    put(tmp_path, "outside/comm", b"axworker\n")
    (root / "proc").mkdir(parents=True)
    (root / "proc/8").symlink_to(tmp_path / "outside", target_is_directory=True)
    result = reader()(root, "axworker")
    assert result["status"] == "unavailable"
    assert result["readings"] == []
    assert "outside" in result["errors"][0]["error"]
