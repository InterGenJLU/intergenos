# SPDX-License-Identifier: GPL-3.0-or-later
"""Recorded login sessions use a supplied utmp source and a fixed decoder."""
import importlib
import os
from pathlib import Path
import subprocess

import pytest


def reader():
    return importlib.import_module("intergen.readings.sessions")


def put(root, relative="run/utmp"):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"fixture")
    return path


def command(monkeypatch, output="", code=0):
    calls = []
    def run(argv, **kwargs):
        calls.append((argv, kwargs))
        assert kwargs["env"] == {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TZ": "UTC"}
        assert kwargs["stdin"] is subprocess.DEVNULL and kwargs["timeout"] == 5
        return subprocess.CompletedProcess(argv, code, output, "source failed" if code else "")
    monkeypatch.setattr(reader().subprocess, "run", run)
    return calls


@pytest.mark.parametrize("record", [
    "axuser   pts/7        Jan  1 00:00 (example)",
    "axuser   tty1        2026-12-01 12:00",
    "élise    :1          Dec  1 12:00 (:1)",
])
def test_decoder_record_forms_are_preserved_verbatim(tmp_path, monkeypatch, record):
    path = put(tmp_path)
    calls = command(monkeypatch, record + "\n")
    assert reader().read(tmp_path) == {"status": "ok", "readings": [
        {"path": "run/utmp", "records": [record], "time_zone": "UTC"},
    ], "errors": []}
    assert calls[0][0] == ["/usr/bin/who", "--", str(path)]


def test_no_record_is_a_successful_empty_reading(tmp_path, monkeypatch):
    put(tmp_path)
    command(monkeypatch)
    assert reader().read(tmp_path) == {"status": "ok", "readings": [
        {"path": "run/utmp", "records": [], "time_zone": "UTC"},
    ], "errors": []}


def test_missing_sources_are_not_present_without_a_command(tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("missing sources reached a command")
    monkeypatch.setattr(reader().subprocess, "run", unexpected)
    assert reader().read(tmp_path) == {"status": "not present", "readings": [], "errors": []}


def test_legacy_source_is_used_when_the_primary_is_absent(tmp_path, monkeypatch):
    path = put(tmp_path, "var/run/utmp")
    calls = command(monkeypatch, "axuser tty1 Jan 1 00:00\n")
    result = reader().read(tmp_path)
    assert result["readings"][0]["path"] == "var/run/utmp"
    assert calls[0][0][-1] == str(path)


def test_command_failure_is_explicit(tmp_path, monkeypatch):
    put(tmp_path)
    command(monkeypatch, code=1)
    result = reader().read(tmp_path)
    assert result["status"] == "unavailable" and result["errors"][0]["error"] == "source failed"


def test_timeout_is_explicit(tmp_path, monkeypatch):
    put(tmp_path)
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], 5)
    monkeypatch.setattr(reader().subprocess, "run", timeout)
    assert reader().read(tmp_path)["status"] == "unavailable"


def test_denied_source_is_not_silently_replaced_by_a_fallback(tmp_path, monkeypatch):
    path = put(tmp_path)
    put(tmp_path, "var/run/utmp")
    original = Path.stat
    def stat(path_arg, *args, **kwargs):
        if path_arg == path:
            raise PermissionError("session source denied")
        return original(path_arg, *args, **kwargs)
    monkeypatch.setattr(Path, "stat", stat)
    result = reader().read(tmp_path)
    assert result["status"] == "unavailable" and result["errors"][0]["error"] == "session source denied"


def test_nonregular_sources_are_refused_before_the_command(tmp_path, monkeypatch):
    path = put(tmp_path)
    path.unlink()
    os.mkfifo(path)
    def unexpected(*args, **kwargs):
        pytest.fail("a nonregular source reached a command")
    monkeypatch.setattr(reader().subprocess, "run", unexpected)
    assert reader().read(tmp_path)["status"] == "unavailable"


def test_root_punctuation_is_a_literal_argument(tmp_path, monkeypatch):
    root = tmp_path / "quoted ?;$(not-a-command)"
    path = put(root)
    calls = command(monkeypatch)
    assert reader().read(root)["status"] == "ok"
    assert calls[0][0][-1] == str(path) and not calls[0][1].get("shell", False)


def test_a_source_cannot_escape_the_root(tmp_path, monkeypatch):
    outside = put(tmp_path / "outside")
    root = tmp_path / "root"
    path = put(root)
    path.unlink()
    path.symlink_to(outside)
    def unexpected(*args, **kwargs):
        pytest.fail("an escaping source reached a command")
    monkeypatch.setattr(reader().subprocess, "run", unexpected)
    result = reader().read(root)
    assert result["status"] == "unavailable" and "outside" in result["errors"][0]["error"]
