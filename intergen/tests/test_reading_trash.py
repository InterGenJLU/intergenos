# SPDX-License-Identifier: GPL-3.0-or-later
"""Home trash reports counts and sizes without retaining entry names."""
import errno
import importlib
import json
import os
from pathlib import Path

import pytest


def reader():
    assert (Path(__file__).parents[1] / "readings/trash.py").is_file(), "trash reader is absent"
    return importlib.import_module("intergen.readings.trash")


def fixture(root, environment=None, location="home/person/.local/share"):
    environ = root / "proc/self/environ"
    environ.parent.mkdir(parents=True)
    environ.write_bytes(b"HOME=/home/person\0" if environment is None else environment)
    files = root / location / "Trash/files"
    files.mkdir(parents=True)
    return files


def row(result):
    assert set(result) == {"status", "readings", "errors"}
    assert len(result["readings"]) == 1
    value = result["readings"][0]
    assert value["label"] == "Home trash"
    assert "other volumes are not inspected" in value["message"].lower()
    return value


def test_nested_entries_count_top_level_items_and_regular_file_bytes(tmp_path):
    files = fixture(tmp_path)
    (files / "top").write_bytes(b"abc")
    (files / "folder").mkdir()
    (files / "folder/child").write_bytes(b"12345")
    (files / "folder/empty").mkdir()
    result = reader().read(tmp_path)
    value = row(result)
    assert result["status"] == "ok" and not result["errors"]
    assert (value["items"], value["regular_files"], value["directories"], value["apparent_bytes"]) == (2, 2, 2, 8)
    assert value["complete"] is True
    assert "top" not in json.dumps(result) and "child" not in json.dumps(result)


def test_absolute_xdg_data_home_overrides_home(tmp_path):
    files = fixture(tmp_path, b"HOME=/home/ignored\0XDG_DATA_HOME=/data/chosen\0", "data/chosen")
    (files / "entry").write_bytes(b"1234")
    result = reader().read(str(tmp_path))
    assert row(result)["apparent_bytes"] == 4 and result["status"] == "ok"


@pytest.mark.parametrize("xdg", [b"", b"XDG_DATA_HOME=\0", b"XDG_DATA_HOME=relative\0"])
def test_missing_empty_or_relative_xdg_uses_home_default(tmp_path, xdg):
    files = fixture(tmp_path, b"HOME=/home/person\0" + xdg)
    (files / "entry").write_bytes(b"12")
    assert row(reader().read(tmp_path))["apparent_bytes"] == 2


def test_absolute_xdg_does_not_require_home(tmp_path):
    files = fixture(tmp_path, b"XDG_DATA_HOME=/data/chosen\0", "data/chosen")
    (files / "entry").write_bytes(b"x")
    assert reader().read(tmp_path)["status"] == "ok"


@pytest.mark.parametrize("environment", [b"", b"HOME=relative\0"])
def test_unknown_location_is_named_not_present(tmp_path, environment):
    fixture(tmp_path, environment)
    result = reader().read(tmp_path)
    assert result["status"] == "not present" and not result["errors"]
    assert row(result)["status"] == "not present"
    assert "not reported" in row(result)["message"]


def test_missing_environment_source_is_named_not_present(tmp_path):
    result = reader().read(tmp_path)
    assert result["status"] == "not present" and not result["errors"]
    assert row(result)["status"] == "not present"


def test_missing_trash_is_not_present_while_empty_trash_is_zero(tmp_path):
    files = fixture(tmp_path)
    module = reader()
    empty = module.read(tmp_path)
    assert empty["status"] == "ok" and row(empty)["items"] == 0
    files.rmdir()
    absent = module.read(tmp_path)
    assert absent["status"] == "not present" and not absent["errors"]
    assert "items" not in row(absent)


def test_symlink_entries_are_counted_without_following_their_targets(tmp_path):
    files = fixture(tmp_path)
    (files / "link").symlink_to("/unavailable/target")
    (files / "loop").symlink_to(files, target_is_directory=True)
    result = reader().read(tmp_path)
    value = row(result)
    assert result["status"] == "ok" and not result["errors"]
    assert (value["items"], value["symlinks"], value["apparent_bytes"]) == (2, 2, 0)


def test_fifo_is_counted_without_being_opened(tmp_path):
    files = fixture(tmp_path)
    os.mkfifo(files / "pipe")
    result = reader().read(tmp_path)
    assert result["status"] == "ok"
    assert row(result)["other_entries"] == 1 and row(result)["apparent_bytes"] == 0


def test_apparent_bytes_count_hard_links_per_entry_and_sparse_length(tmp_path):
    files = fixture(tmp_path)
    with (files / "sparse").open("wb") as stream:
        stream.truncate(1000000)
    os.link(files / "sparse", files / "alias")
    value = row(reader().read(tmp_path))
    assert value["items"] == value["regular_files"] == 2
    assert value["apparent_bytes"] == 2000000
    assert "per entry" in value["size_kind"]


def test_invalid_filename_bytes_do_not_enter_result(tmp_path):
    files = fixture(tmp_path)
    os.close(os.open(os.fsencode(files) + b"/entry-\xff", os.O_CREAT | os.O_WRONLY, 0o600))
    result = reader().read(tmp_path)
    assert result["status"] == "ok" and row(result)["regular_files"] == 1
    assert "entry-" not in json.dumps(result)


def test_environment_denial_is_explicit_and_does_not_keep_exception_filename(tmp_path, monkeypatch):
    fixture(tmp_path)
    module = reader()
    original = Path.read_bytes
    def denied(path):
        if path.name == "environ":
            raise PermissionError(errno.EACCES, "private diagnostic", "private-entry-name")
        return original(path)
    monkeypatch.setattr(Path, "read_bytes", denied)
    result = module.read(tmp_path)
    assert result["status"] == "unavailable" and result["errors"]
    assert "private" not in json.dumps(result)


def test_duplicate_selected_environment_key_is_explicit(tmp_path):
    fixture(tmp_path, b"HOME=/home/person\0HOME=/other\0")
    result = reader().read(tmp_path)
    assert result["status"] == "unavailable"
    assert "duplicate" in result["errors"][0]["error"]


def test_environment_symlink_cannot_escape_supplied_root(tmp_path):
    root = tmp_path / "fixture"
    root.mkdir()
    source = tmp_path / "outside"
    source.write_bytes(b"HOME=/\0")
    (root / "proc/self").mkdir(parents=True)
    (root / "proc/self/environ").symlink_to(source)
    result = reader().read(root)
    assert result["status"] == "unavailable" and result["errors"]


def test_trash_directory_symlink_is_an_explicit_failure(tmp_path):
    files = fixture(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    files.rmdir()
    files.symlink_to(outside, target_is_directory=True)
    result = reader().read(tmp_path)
    assert result["status"] == "unavailable"
    assert "items" not in row(result)


def test_nested_denial_keeps_partial_counts_without_entry_names(tmp_path, monkeypatch):
    files = fixture(tmp_path)
    (files / "private-entry").mkdir()
    module = reader()
    original = os.open
    def denied(path, flags, *args, **kwargs):
        if path == "private-entry":
            raise PermissionError(errno.EACCES, "private diagnostic", path)
        return original(path, flags, *args, **kwargs)
    monkeypatch.setattr(os, "open", denied)
    result = module.read(tmp_path)
    assert result["status"] == "unavailable"
    assert row(result)["complete"] is False and row(result)["items"] == 1
    assert "private" not in json.dumps(result)


def test_directory_replaced_by_symlink_before_open_is_not_followed(tmp_path, monkeypatch):
    files = fixture(tmp_path)
    victim = files / "changing"
    victim.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "unread").write_bytes(b"12345")
    module = reader()
    original = os.open
    def changed(path, flags, *args, **kwargs):
        if path == "changing":
            victim.rmdir()
            victim.symlink_to(outside, target_is_directory=True)
        return original(path, flags, *args, **kwargs)
    monkeypatch.setattr(os, "open", changed)
    result = module.read(tmp_path)
    assert result["status"] == "unavailable"
    assert row(result)["apparent_bytes"] == 0


def test_other_filesystem_below_trash_is_not_entered(tmp_path, monkeypatch):
    files = fixture(tmp_path)
    (files / "volume").mkdir()
    (files / "volume/entry").write_bytes(b"123")
    module = reader()
    original = os.fstat
    def other_device(fd):
        value = original(fd)
        if os.readlink("/proc/self/fd/" + str(fd)).endswith("/volume"):
            fields = list(value)
            fields[2] += 1
            return os.stat_result(fields)
        return value
    monkeypatch.setattr(os, "fstat", other_device)
    result = module.read(tmp_path)
    assert result["status"] == "unavailable"
    assert row(result)["apparent_bytes"] == 0


def test_depth_bound_is_reported_as_incomplete(tmp_path, monkeypatch):
    files = fixture(tmp_path)
    (files / "nested").mkdir()
    (files / "nested/entry").write_bytes(b"123")
    module = reader()
    monkeypatch.setattr(module, "_MAX_DEPTH", 0)
    result = module.read(tmp_path)
    assert result["status"] == "unavailable" and row(result)["complete"] is False
    assert "depth" in json.dumps(result["errors"])


def test_time_budget_is_reported_as_incomplete(tmp_path, monkeypatch):
    fixture(tmp_path)
    module = reader()
    monkeypatch.setattr(module, "_BUDGET_SECONDS", 0)
    result = module.read(tmp_path)
    assert result["status"] == "unavailable" and row(result)["complete"] is False
    assert "budget" in json.dumps(result["errors"])


def test_only_process_environment_content_is_read(tmp_path, monkeypatch):
    files = fixture(tmp_path)
    (files / "entry").write_bytes(b"private file bytes")
    (files.parent / "info").mkdir()
    (files.parent / "info/entry.trashinfo").write_bytes(b"private original path")
    module = reader()
    original = Path.read_bytes
    seen = []
    def read_bytes(path):
        seen.append(path)
        assert path == tmp_path / "proc/self/environ"
        return original(path)
    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    result = module.read(tmp_path)
    assert result["status"] == "ok" and len(seen) == 1
    assert "private" not in json.dumps(result)
