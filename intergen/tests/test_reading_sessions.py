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


BUS = "run/dbus/system_bus_socket"
SAID = """
Id=2
Name=someone
Timestamp=Wed 2026-12-16 10:27:43 UTC
Remote=no
RemoteHost=
Class=user
State=active

Id=9797
Name=someone
Timestamp=Thu 2026-12-24 07:05:41 UTC
Remote=yes
RemoteHost=192.0.2.7
Class=user
State=active
"""
HELD = '[{"session":"2","uid":1000,"user":"someone"},{"session":"9797","uid":1000,"user":"someone"}]\n'


def login_manager(root, monkeypatch, *answers):
    """loginctl at the root's own bus, answering in turn: (exit code, what it prints)."""
    put(root, BUS)
    calls, left = [], list(answers)

    def run(argv, **kwargs):
        calls.append(argv)
        assert argv[:2] == ["/usr/bin/loginctl", "--no-pager"]
        assert kwargs["env"] == {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TZ": "UTC",
                                 "DBUS_SYSTEM_BUS_ADDRESS": f"unix:path={root / BUS}"}
        assert kwargs["stdin"] is subprocess.DEVNULL and kwargs["timeout"] == 5
        code, said = left.pop(0)
        return subprocess.CompletedProcess(argv, code, "" if code else said, said if code else "")
    monkeypatch.setattr(reader().subprocess, "run", run)
    return calls


def test_the_login_managers_sessions_are_read_with_the_ones_that_have_no_terminal(tmp_path, monkeypatch):
    calls = login_manager(tmp_path, monkeypatch, (0, HELD), (0, SAID))
    assert reader().managed(tmp_path) == {"status": "ok", "errors": [], "readings": [
        {"Id": "2", "Name": "someone", "Timestamp": "Wed 2026-12-16 10:27:43 UTC", "Remote": "no", "RemoteHost": "",
         "Class": "user", "State": "active"},
        {"Id": "9797", "Name": "someone", "Timestamp": "Thu 2026-12-24 07:05:41 UTC", "Remote": "yes",
         "RemoteHost": "192.0.2.7", "Class": "user", "State": "active"}]}
    assert calls[0][2:] == ["--json=short", "list-sessions"] and calls[1][2] == "show-session"
    assert calls[1][-3:] == ["--", "2", "9797"]


def test_a_session_that_ends_between_the_two_questions_is_asked_for_once_more(tmp_path, monkeypatch):
    gone = (1, "Failed to get path for session '9797': No session '9797' known")
    calls = login_manager(tmp_path, monkeypatch, (0, HELD), gone, (0, '[{"session":"2"}]'), (0, SAID.split("\n\n")[0]))
    result = reader().managed(tmp_path)
    assert result["status"] == "ok" and [row["Id"] for row in result["readings"]] == ["2"] and len(calls) == 4


@pytest.mark.parametrize("answers", [
    ((1, "no answer"), (1, "no answer")), ((0, "no json"), (0, "no json")), ((0, HELD), (0, "Id=2"), (0, HELD), (0, "Id=2"))])
def test_a_login_manager_that_does_not_answer_is_told_as_unavailable(tmp_path, monkeypatch, answers):
    login_manager(tmp_path, monkeypatch, *answers)
    result = reader().managed(tmp_path)
    assert result["status"] == "unavailable" and result["readings"] == [] and len(result["errors"]) == 1


def test_a_root_without_a_bus_and_a_manager_without_a_session(tmp_path, monkeypatch):
    monkeypatch.setattr(reader().subprocess, "run", lambda *_a, **_k: pytest.fail("no bus, and a command ran"))
    assert reader().managed(tmp_path) == {"status": "not present", "readings": [], "errors": []}
    calls = login_manager(tmp_path, monkeypatch, (0, "[]\n"))
    assert reader().managed(tmp_path) == {"status": "ok", "readings": [], "errors": []} and len(calls) == 1
