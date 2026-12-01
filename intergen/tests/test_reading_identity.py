# SPDX-License-Identifier: GPL-3.0-or-later
"""Identity observations keep configured values separate from running programs."""
import importlib
from pathlib import Path

import pytest


def reader():
    assert (Path(__file__).parents[1] / "readings/identity.py").is_file(), "identity reader is absent"
    return importlib.import_module("intergen.readings.identity").read


def put(root, name, data):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())
    return path


def shell_sources(root, shell="/bin/sh"):
    put(root, "proc/self/status", "Name:\tpython\nUid:\t10\t20\t20\t20\n")
    put(root, "etc/passwd", "first:x:10:10::/home/first:/bin/false\n"
        + "second:x:20:20::/home/second:" + shell + "\n")


def present(result):
    return [row for row in result["readings"] if row.get("status") != "not present"]


def test_configured_shell_uses_fixture_effective_uid_not_environment(tmp_path, monkeypatch):
    shell_sources(tmp_path)
    monkeypatch.setenv("SHELL", "/bin/false")
    row, = present(reader()(tmp_path))
    assert (row["shell"], row["path"], row["label"]) == ("/bin/sh", "etc/passwd", "Configured login shell")


@pytest.mark.parametrize(("data", "variable", "desktop"), [
    (b"XDG_CURRENT_DESKTOP=Example:Session\0XDG_SESSION_DESKTOP=other\0", "XDG_CURRENT_DESKTOP", "Example:Session"),
    (b"XDG_CURRENT_DESKTOP=\0XDG_SESSION_DESKTOP=example\0", "XDG_SESSION_DESKTOP", "example"),
    (b"DESKTOP_SESSION=example\0", "DESKTOP_SESSION", "example"),
])
def test_desktop_prefers_the_first_nonempty_declared_source(tmp_path, data, variable, desktop):
    put(tmp_path, "proc/self/environ", data)
    row, = present(reader()(tmp_path))
    assert (row["desktop"], row["variable"], row["path"]) == (desktop, variable, "proc/self/environ")
    assert row["label"] == "Desktop session (environment)"


def test_all_sources_are_missing_without_borrowing_the_host(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "host-value")
    result = reader()(str(tmp_path))
    assert set(result) == {"status", "readings", "errors"}
    assert result["status"] == "not present" and result["errors"] == []
    assert len(result["readings"]) == 2 and not present(result)


@pytest.mark.parametrize("account", ["", "other:x:21:21::/home/other:/bin/sh\n", "second:x:20:20::/home/second:\n"])
def test_missing_account_or_shell_is_named_absent(tmp_path, account):
    shell_sources(tmp_path)
    put(tmp_path, "etc/passwd", account)
    result = reader()(tmp_path)
    assert result["status"] == "not present" and not result["errors"]


@pytest.mark.parametrize(("path", "data"), [
    ("proc/self/status", b"Uid:\t10\twrong\t20\t20\n"),
    ("proc/self/status", b"Name:\tpython\n"),
    ("etc/passwd", b"malformed record\n"),
    ("etc/passwd", b"second:x:20:20::/home/second:relative\n"),
    ("proc/self/environ", b"XDG_CURRENT_DESKTOP=\xff\0"),
    ("proc/self/environ", b"XDG_CURRENT_DESKTOP=one\0XDG_CURRENT_DESKTOP=two\0"),
])
def test_malformed_selected_source_is_an_explicit_failure(tmp_path, path, data):
    shell_sources(tmp_path)
    put(tmp_path, path, data)
    result = reader()(tmp_path)
    assert result["status"] == "unavailable"
    assert result["errors"][0]["path"] == path


def test_unknown_environment_bytes_are_neither_decoded_nor_returned(tmp_path):
    put(tmp_path, "proc/self/environ", b"PRIVATE_VALUE=\xff\0XDG_CURRENT_DESKTOP=example\0")
    result = reader()(tmp_path)
    assert result["status"] == "ok" and not result["errors"]
    assert "PRIVATE_VALUE" not in repr(result)


def test_denied_environment_preserves_the_configured_shell(tmp_path, monkeypatch):
    shell_sources(tmp_path)
    denied = put(tmp_path, "proc/self/environ", b"")
    original = Path.read_bytes
    def read_bytes(path):
        if path == denied:
            raise PermissionError("read denied")
        return original(path)
    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    result = reader()(tmp_path)
    assert result["status"] == "unavailable" and present(result)[0]["shell"] == "/bin/sh"
    assert result["errors"] == [{"path": "proc/self/environ", "error": "read denied"}]


def test_conflicting_shells_for_the_same_uid_are_unavailable(tmp_path):
    shell_sources(tmp_path)
    put(tmp_path, "etc/passwd", "one:x:20:20::/home/one:/bin/sh\ntwo:x:20:20::/home/two:/bin/false\n")
    result = reader()(tmp_path)
    assert result["status"] == "unavailable" and result["errors"][0]["path"] == "etc/passwd"


def test_source_symlink_outside_the_fixture_is_not_read(tmp_path):
    outside = put(tmp_path, "environment", b"XDG_CURRENT_DESKTOP=outside\0")
    root = tmp_path / "fixture"
    (root / "proc/self").mkdir(parents=True)
    (root / "proc/self/environ").symlink_to(outside)
    result = reader()(root)
    assert result["status"] == "unavailable" and not present(result)
    assert "outside the supplied root" in result["errors"][0]["error"]


@pytest.mark.parametrize("data", [None, b"", b"UNRELATED=value\0"])
def test_desktop_absence_reports_only_this_process_environment(tmp_path, data):
    if data is not None:
        put(tmp_path, "proc/self/environ", data)
    result = reader()(tmp_path)
    desktop, = [row for row in result["readings"] if row["path"] == "proc/self/environ"]
    assert desktop["status"] == "not present"
    assert desktop["message"] == "not reported in this process's environment"
