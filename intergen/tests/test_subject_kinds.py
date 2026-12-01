# SPDX-License-Identifier: GPL-3.0-or-later
"""Subject kinds are read from a supplied name inventory and a fixed table."""
import importlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest


def reader():
    return importlib.import_module("intergen.subject_kinds")


@pytest.fixture
def fixture_root(tmp_path):
    for directory in (
        "usr/bin", "usr/lib/systemd/system", "sys/class/net/axnet",
        "sys/class/block/axdisk", "sys/class/thermal", "proc/self",
        "etc", "var/lib/igos",
    ):
        (tmp_path / directory).mkdir(parents=True, exist_ok=True)
    program = tmp_path / "usr/bin/axview"
    program.write_text("fixture\n")
    program.chmod(0o755)
    (tmp_path / "usr/bin/notexecutable").write_text("fixture\n")
    (tmp_path / "usr/lib/systemd/system/axdaemon@.service").write_text("")
    (tmp_path / "proc/self/mounts").write_text(
        "fixture /mnt/axmount tmpfs rw 0 0\n"
    )
    (tmp_path / "etc/passwd").write_text(
        "root:x:0:0::/:/bin/sh\n"
        "axuser:x:1000:1000::/home/axuser:/bin/sh\n"
        "daemon:x:1:1::/:/bin/false\n"
        "nobody:x:65534:65534::/:/bin/false\n"
    )
    connection = sqlite3.connect(tmp_path / "var/lib/igos/pkm.db")
    try:
        connection.execute("CREATE TABLE installed (name TEXT)")
        connection.execute("INSERT INTO installed VALUES ('AxPackage')")
        connection.commit()
    finally:
        connection.close()
    return tmp_path


def test_reads_names_from_the_supplied_root(fixture_root):
    names = reader().read_subject_names(fixture_root)
    assert names["package"] == frozenset({"axpackage"})
    assert names["program"] == frozenset({"axview"})
    assert names["unit"] == frozenset({"axdaemon"})
    assert names["device"] == frozenset({"axnet", "axdisk"})
    assert names["devclass"] == frozenset({"net", "block", "thermal"})
    assert names["mount"] == frozenset({"/mnt/axmount", "axmount"})
    assert names["dir"] == frozenset({"usr", "sys", "proc", "etc", "var"})
    assert names["user"] == frozenset({"root", "axuser"})


def test_one_kind_from_a_fixture_root(fixture_root):
    module = reader()
    names = module.read_subject_names(fixture_root)
    assert module.read_subject_kinds("what is axview", names=names) == {
        "program": frozenset({"axview"})
    }


def test_several_kinds_from_a_fixture_root(fixture_root):
    module = reader()
    names = module.read_subject_names(fixture_root)
    assert module.read_subject_kinds("axview and axdaemon", names=names) == {
        "program": frozenset({"axview"}), "unit": frozenset({"axdaemon"})
    }


def test_no_kind_from_a_fixture_root(fixture_root):
    module = reader()
    names = module.read_subject_names(fixture_root)
    assert module.read_subject_kinds("widdershins", names=names) == {}


@pytest.mark.parametrize("text,family,word", [
    ("services", "run", "service"),
    ("fans", "sensor", "fan"),
    ("Wi-Fi", "device", "wi-fi"),
    ("CPU", "resource", "cpu"),
    ("disks", "storage", "disk"),
    ("DNS", "network", "dns"),
    ("secure boot", "security", "secure boot"),
    ("package manager", "identity", "package manager"),
])
def test_each_family_uses_its_table_entry(text, family, word):
    assert reader().read_subject_kinds(text, names={}) == {
        "part:" + family: frozenset({word})
    }


def test_table_entries_take_precedence_over_machine_names():
    assert reader().read_subject_kinds(
        "memory", names={"program": {"memory"}}
    ) == {"part:resource": frozenset({"memory"})}


def test_one_name_can_have_several_kinds():
    assert reader().read_subject_kinds(
        "axview", names={"program": {"axview"}, "package": {"axview"}}
    ) == {"program": frozenset({"axview"}), "package": frozenset({"axview"})}


def test_names_need_three_letters_but_table_entries_do_not():
    assert reader().read_subject_kinds("xy", names={"program": {"xy"}}) == {}
    assert reader().read_subject_kinds("IP", names={}) == {
        "part:network": frozenset({"ip"})
    }


def test_whole_word_and_phrase_boundaries():
    assert reader().read_subject_kinds("watermark secure bootloader", names={}) == {}


def test_assistant_kind_matches_the_measurement():
    assert reader().read_subject_kinds("yourself", names={}) == {
        "assistant": frozenset({"you"})
    }


def test_lookup_neither_changes_names_nor_reads_the_machine(monkeypatch):
    module = reader()
    module.read_subject_kinds("memory", names={})
    names = {"program": {"axview"}}
    def unexpected_read(*args, **kwargs):
        pytest.fail("a text lookup read the filesystem")
    monkeypatch.setattr(Path, "open", unexpected_read)
    monkeypatch.setattr(Path, "iterdir", unexpected_read)
    assert module.read_subject_kinds("axview", names=names) == {
        "program": frozenset({"axview"})
    }
    assert names == {"program": {"axview"}}


def test_root_is_required_and_absence_does_not_use_the_host(tmp_path):
    module = reader()
    with pytest.raises(TypeError):
        module.read_subject_names()
    with pytest.raises(FileNotFoundError):
        module.read_subject_names(tmp_path / "absent")
    assert module.read_subject_names(tmp_path) == {
        kind: frozenset() for kind in (
            "package", "program", "unit", "device", "devclass", "mount", "dir", "user"
        )
    }


def test_a_fixture_symlink_cannot_read_outside_its_root(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "host-only-program").write_text("outside\n")
    (root / "usr").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="root"):
        reader().read_subject_names(root)


def test_package_inventory_is_read_without_creating_side_files(fixture_root):
    directory = fixture_root / "var/lib/igos"
    db = directory / "pkm.db"
    before = db.read_bytes(), db.stat().st_mtime_ns, sorted(p.name for p in directory.iterdir())
    reader().read_subject_names(fixture_root)
    after = db.read_bytes(), db.stat().st_mtime_ns, sorted(p.name for p in directory.iterdir())
    assert after == before


def test_malformed_available_sources_are_reported(fixture_root):
    (fixture_root / "proc/self/mounts").write_text("malformed\n")
    with pytest.raises(ValueError, match="mount"):
        reader().read_subject_names(fixture_root)


def test_the_supplied_table_is_closed():
    path = Path(reader().__file__).with_name("data") / "subject-kinds.tsv"
    rows = [line.split("\t") for line in path.read_text().splitlines()
            if line and not line.startswith("#")]
    assert len(rows) == len({tuple(row) for row in rows}) == 150
    assert {row[0] for row in rows} == {
        "run", "sensor", "device", "resource", "storage", "network", "security", "identity", "whole"
    }


@pytest.mark.parametrize("text,expected", [
    ("how is the machine doing", {"part:whole": frozenset({"machine"})}),
    ("who else is on this box", {
        "part:security": frozenset({"who else"}), "part:whole": frozenset({"box"}),
    }),
    ("how long has it been up", {"part:resource": frozenset({"been up"})}),
    ("when was the last reboot", {
        "part:resource": frozenset({"last reboot"}),
        "program": frozenset({"reboot"}), "unit": frozenset({"reboot"}),
    }),
])
def test_machine_people_and_uptime_idioms(text, expected):
    names = {"program": {"reboot"}, "unit": {"reboot"}}
    assert reader().read_subject_kinds(text, names=names) == expected


def test_logged_in_control_keeps_the_security_kind():
    kinds = reader().read_subject_kinds("is anyone else logged in", names={})
    assert set(kinds) == {"part:security"}
    assert "logged" in kinds["part:security"]


def test_package_inventory_path_with_uri_characters(fixture_root):
    root = fixture_root / "quoted ?#% ü"
    database = root / "var/lib/igos/pkm.db"
    database.parent.mkdir(parents=True)
    database.write_bytes((fixture_root / "var/lib/igos/pkm.db").read_bytes())
    assert reader().read_subject_names(root)["package"] == frozenset({"axpackage"})


def test_package_inventory_does_not_load_network_clients(fixture_root):
    tree = Path(reader().__file__).parent.parent
    code = (
        "import json,sys;sys.path.insert(0,sys.argv[1]);"
        "from intergen.subject_kinds import read_subject_names;"
        "read_subject_names(sys.argv[2]);"
        "print(json.dumps(sorted({'urllib.request','http.client','email'} & set(sys.modules))))"
    )
    result = subprocess.check_output(
        [sys.executable, "-I", "-B", "-c", code, str(tree), str(fixture_root)],
        text=True,
    )
    assert json.loads(result) == []


@pytest.mark.parametrize("text", [
    "is the update still running",
    "is the update stiill running",
    "THE UPDATE IS STILL RUNNING",
    "are the updates running",
    "the updates are still running",
    "was the update running",
    "the update is not running",
    "the update is no longer running",
    "is the update\tstill  running?",
])
def test_a_running_update_names_an_activity(text):
    assert reader().read_subject_kinds(text, names={}) == {
        "part:run": frozenset({"update"})
    }


@pytest.mark.parametrize("text", [
    "check for updates",
    "show the update status",
    "are security updates available",
    "is the update current",
    "the update is available while axview is running",
    "is the update and axview still running",
    "is the update utterly running",
    "is the update still runningly",
])
def test_other_update_meanings_keep_the_security_kind(text):
    kinds = reader().read_subject_kinds(text, names={})
    assert "update" in kinds["part:security"]
    assert "part:run" not in kinds


def test_a_running_update_preserves_other_security_subjects():
    assert reader().read_subject_kinds(
        "is the update still running and is the firewall on", names={}
    ) == {"part:run": frozenset({"update"}), "part:security": frozenset({"firewall"})}
