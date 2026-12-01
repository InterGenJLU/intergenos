# SPDX-License-Identifier: GPL-3.0-or-later
"""Package facts come from the supplied database without side files."""
import importlib
from pathlib import Path
import sqlite3

import pytest


def reader():
    return importlib.import_module("intergen.readings.package").read


def database(root, extra=""):
    path = root / "var/lib/igos/pkm.db"
    path.parent.mkdir(parents=True)
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE installed (name TEXT, version TEXT, release INTEGER" + extra + ")")
        connection.execute("INSERT INTO installed (name,version,release) VALUES (?,?,?)", ("axpkg", "2.4", 3))
    return path


def test_package_version_and_release_are_read_from_the_fixture(tmp_path):
    database(tmp_path)
    assert reader()(tmp_path, "axpkg") == {
        "status": "ok", "readings": [{"name": "axpkg", "package_version": "2.4", "release": 3}],
        "errors": [],
    }


def test_payload_version_and_package_health_remain_distinct(tmp_path):
    path = database(tmp_path, ", payload_version TEXT, degraded TEXT, held INTEGER, reboot_required INTEGER")
    with sqlite3.connect(path) as connection:
        connection.execute("UPDATE installed SET payload_version=?, degraded=?, held=?, reboot_required=?",
                           ("9.1", "example-step", 1, 1))
    row = reader()(tmp_path, "axpkg")["readings"][0]
    assert row == {"name": "axpkg", "package_version": "2.4", "release": 3,
                   "payload_version": "9.1", "degraded": "example-step", "held": 1, "reboot_required": 1}


def test_missing_database_or_name_is_not_present(tmp_path):
    absent = {"status": "not present", "readings": [], "errors": []}
    assert reader()(tmp_path, "axpkg") == absent
    database(tmp_path)
    assert reader()(tmp_path, "other") == absent


def test_quoted_root_and_read_only_snapshot_make_no_side_files(tmp_path):
    root = tmp_path / "quoted ?#% ü"
    path = database(root)
    before = path.read_bytes(), path.stat().st_mtime_ns, sorted(p.name for p in path.parent.iterdir())
    assert reader()(root, "axpkg")["status"] == "ok"
    assert before == (path.read_bytes(), path.stat().st_mtime_ns, sorted(p.name for p in path.parent.iterdir()))


@pytest.mark.parametrize("suffix", ["-wal", "-journal"])
def test_a_transaction_side_file_is_explicitly_unavailable(tmp_path, suffix):
    path = database(tmp_path)
    Path(str(path) + suffix).write_bytes(b"transaction")
    result = reader()(tmp_path, "axpkg")
    assert result["status"] == "unavailable" and result["readings"] == []
    assert "snapshot" in result["errors"][0]["error"]


def test_a_malformed_database_is_unavailable_not_absent(tmp_path):
    path = database(tmp_path)
    path.write_bytes(b"not a database")
    result = reader()(tmp_path, "axpkg")
    assert result["status"] == "unavailable" and result["errors"]


def test_an_incomplete_schema_is_explicitly_unavailable(tmp_path):
    path = tmp_path / "var/lib/igos/pkm.db"
    path.parent.mkdir(parents=True)
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE installed (name TEXT)")
        connection.execute("INSERT INTO installed VALUES ('axpkg')")
    result = reader()(tmp_path, "axpkg")
    assert result["status"] == "unavailable" and result["errors"]


@pytest.mark.parametrize("name", ["", "../axpkg", "-axpkg", "a b", "axpkg' OR 1=1", "x" * 256])
def test_invalid_package_names_do_not_open_the_database(tmp_path, name, monkeypatch):
    module = importlib.import_module("intergen.readings.package")
    def unexpected(*args, **kwargs):
        pytest.fail("an invalid name reached sqlite")
    monkeypatch.setattr(module.sqlite3, "connect", unexpected)
    result = module.read(tmp_path, name)
    assert result["status"] == "unavailable" and result["readings"] == []


def test_database_symlinks_cannot_escape_the_root(tmp_path):
    outside = database(tmp_path / "outside")
    root = tmp_path / "root"
    (root / "var/lib/igos").mkdir(parents=True)
    (root / "var/lib/igos/pkm.db").symlink_to(outside)
    result = reader()(root, "axpkg")
    assert result["status"] == "unavailable" and "outside" in result["errors"][0]["error"]


@pytest.mark.parametrize("suffix", ["-wal", "-journal"])
def test_side_file_symlinks_are_confined_too(tmp_path, suffix):
    root = tmp_path / "root"
    path = database(root)
    outside = tmp_path / "outside"
    outside.write_bytes(b"outside")
    Path(str(path) + suffix).symlink_to(outside)
    result = reader()(root, "axpkg")
    assert result["status"] == "unavailable"
    assert "outside the supplied root" in result["errors"][0]["error"]
