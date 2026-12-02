# SPDX-License-Identifier: GPL-3.0-or-later
"""Printer fixtures exercise output parsing and the fixed local command."""

import importlib
import os
from pathlib import Path
import subprocess

import pytest


def reader():
    try:
        return importlib.import_module("intergen.readings.printer")
    except ModuleNotFoundError as error:
        assert error.name not in {"intergen.readings", "intergen.readings.printer"}, "printer reader is absent"
        raise


def executable(root):
    path = root / "usr/bin/lpstat"
    path.parent.mkdir(parents=True)
    path.write_text("fixture executable is never run")
    return path


def test_queue_rows_default_and_continuation_details():
    text = ("printer queue0 is idle.  enabled since Monday\n"
            "printer queue1 disabled since Tuesday -\n\tPaused\n"
            "system default destination: queue0\n")
    assert reader().parse(text) == {"status": "ok", "readings": [
        {"name": "queue0", "state": "is idle.  enabled since Monday", "details": []},
        {"name": "queue1", "state": "disabled since Tuesday -", "details": ["Paused"]},
        {"label": "Default destination", "destination": "queue0"},
    ], "errors": []}


def test_printing_and_instance_names_are_preserved():
    result = reader().parse("printer queue0/photo now printing job-3.  enabled since Monday\nsystem default destination: queue0/photo\n")
    assert result["status"] == "ok"
    assert result["readings"][0]["name"] == "queue0/photo"
    assert result["readings"][-1] == {"label": "Default destination", "destination": "queue0/photo"}


@pytest.mark.parametrize("text", ["", "no system default destination\n"])
def test_no_queues_is_not_present(text):
    readings = [{"label": "Default destination", "message": "No system default destination is set."}] if text else []
    assert reader().parse(text) == {"status": "not present", "readings": readings, "errors": []}


def test_explicit_no_destinations_notice_is_absence():
    assert reader().parse("no system default destination\n", "lpstat: No destinations added.\n", 1) == {"status": "not present", "readings": [{"label": "Default destination", "message": "No system default destination is set."}], "errors": []}


def test_default_can_name_a_class_without_a_printer_row():
    result = reader().parse("system default destination: group0\n")
    assert result["status"] == "ok"
    assert result["readings"] == [{"label": "Default destination", "destination": "group0"}]


def test_scheduler_failure_says_the_print_service_is_not_running_and_where_printing_is_turned_on():
    # lpstat prints its default-destination line without reaching the scheduler: it is no reading, and the one
    # reading is the print service's own state with where printing is turned on.
    result = reader().parse("no system default destination\n", "lpstat: Scheduler is not running.\n", 1)
    assert result["status"] == "unavailable"
    assert result["readings"] == [{"label": "Print service", "message": (
        "The print service is not running, so no printer could be read. Enable Print Services on the Enable "
        "Services page of the InterGenOS Welcomer app turns printing on.")}]
    assert result["errors"] == []


def test_partial_rows_are_kept_when_the_command_fails():
    result = reader().parse("printer queue0 is idle.\n", "query failed", 1)
    assert result["status"] == "unavailable"
    assert result["readings"][0]["name"] == "queue0"
    assert result["errors"][0]["error"] == "query failed"


@pytest.mark.parametrize("text", ["unexpected output", "\torphan detail", "system default destination:", "no system default destination\nsystem default destination: queue0"])
def test_unrecognized_or_inconsistent_output_is_unavailable(text):
    result = reader().parse(text)
    assert result["status"] == "unavailable"
    assert result["errors"]


def test_failure_without_stderr_is_explicit():
    assert reader().parse("", "", 2)["errors"] == [{"path": "lpstat", "error": "command exited with status 2"}]


def test_stderr_is_not_hidden_when_the_exit_status_is_zero():
    result = reader().parse("printer queue0 is idle.\n", "diagnostic", 0)
    assert result["status"] == "unavailable"
    assert result["errors"][0]["error"] == "diagnostic"


def test_absent_command_is_not_present_and_starts_nothing(tmp_path, monkeypatch):
    module = reader()

    def forbidden(*args, **kwargs):
        raise AssertionError("an absent command must not be started")

    with monkeypatch.context() as patch:
        patch.setattr(module.subprocess, "run", forbidden)
        result = module.read(tmp_path)
    assert result == {"status": "not present", "readings": [], "errors": []}


def test_command_is_fixed_local_bounded_and_has_no_input_or_terminal(tmp_path, monkeypatch):
    path = executable(tmp_path)
    module = reader()
    calls = []
    monkeypatch.setenv("CUPS_SERVER", "outside.invalid")
    monkeypatch.setenv("LPDEST", "queue_sysv")
    monkeypatch.setenv("PRINTER", "queue_bsd")
    monkeypatch.setenv("CUPS_SERVERROOT", str(tmp_path / "other-config"))

    def run(argv, **kwargs):
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0, "printer queue0 is idle.\nsystem default destination: queue0\n", "")

    with monkeypatch.context() as patch:
        patch.setattr(module.subprocess, "run", run)
        result = module.read(tmp_path)
    assert result["status"] == "ok"
    assert len(calls) == 1
    argv, kwargs = calls[0]
    assert argv == [str(path), "-p", "-d"]
    assert kwargs["env"]["CUPS_SERVER"] == str(tmp_path / "run/cups/cups.sock")
    assert "CUPS_SERVERROOT" not in kwargs["env"]
    assert kwargs["env"]["HOME"] == os.environ["HOME"]
    assert kwargs["env"]["LC_ALL"] == "C"
    assert kwargs["env"].get("LPDEST") == "queue_sysv"
    assert kwargs["env"].get("PRINTER") == "queue_bsd"
    assert kwargs["timeout"] == 3
    assert kwargs["stdin"] == subprocess.DEVNULL
    assert kwargs["start_new_session"] is True
    assert kwargs.get("shell", False) is False


@pytest.mark.parametrize("failure", [PermissionError("command start denied"), subprocess.TimeoutExpired(["lpstat", "-p", "-d"], 3), UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid output")])
def test_execution_and_decoding_failures_are_unavailable(tmp_path, monkeypatch, failure):
    executable(tmp_path)
    module = reader()

    def fail(*args, **kwargs):
        raise failure

    with monkeypatch.context() as patch:
        patch.setattr(module.subprocess, "run", fail)
        result = module.read(tmp_path)
    assert result["status"] == "unavailable"
    assert result["readings"] == []
    assert len(result["errors"]) == 1
    assert result["errors"][0]["path"] == "usr/bin/lpstat"


def test_an_executable_link_cannot_leave_the_fixture_root(tmp_path, monkeypatch):
    outside = executable(tmp_path)
    supplied = tmp_path / "supplied"
    directory = supplied / "usr/bin"
    directory.mkdir(parents=True)
    (directory / "lpstat").symlink_to(outside)
    module = reader()

    def forbidden(*args, **kwargs):
        raise AssertionError("a command outside the root must not be started")

    with monkeypatch.context() as patch:
        patch.setattr(module.subprocess, "run", forbidden)
        result = module.read(supplied)
    assert result["status"] == "unavailable"
    assert "outside the supplied root" in result["errors"][0]["error"]


def test_child_environment_has_no_usable_bus_or_display(tmp_path, monkeypatch):
    import json

    path = executable(tmp_path)
    record = tmp_path / "child-environment.json"
    path.write_text("#!/usr/bin/python3\nimport json, os\nfrom pathlib import Path\n"
                    + "Path(" + repr(str(record)) + ").write_text(json.dumps(dict(os.environ)))\n"
                    + "print('no system default destination')\n")
    path.chmod(0o700)
    monkeypatch.setenv("HOME", str(tmp_path / "printer-home"))
    monkeypatch.setenv("LPDEST", "queue_sysv")
    monkeypatch.setenv("PRINTER", "queue_bsd")
    for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME",
                 "XDG_RUNTIME_DIR", "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY",
                 "GDK_BACKEND", "BROADWAY_DISPLAY"):
        monkeypatch.setenv(name, str(tmp_path / "unused-inherited-value"))
    for name in ("DBUS_SYSTEM_BUS_ADDRESS", "DBUS_SESSION_BUS_ADDRESS"):
        monkeypatch.setenv(name, "unix:path=" + str(tmp_path / "unused-inherited-bus"))
    assert reader().read(tmp_path)["status"] == "not present"
    assert json.loads(record.read_text()) == {
        "PATH": "/usr/bin:/bin", "LC_ALL": "C",
        "CUPS_SERVER": str(tmp_path / "run/cups/cups.sock"),
        "HOME": str(tmp_path / "printer-home"), "LPDEST": "queue_sysv", "PRINTER": "queue_bsd",
        "DBUS_SYSTEM_BUS_ADDRESS": "unix:path=/dev/null/intergen-printer-system-bus",
        "DBUS_SESSION_BUS_ADDRESS": "unix:path=/dev/null/intergen-printer-session-bus",
    }


@pytest.mark.parametrize("output,expected", [
    ("printer queue0 is idle.\nsystem default destination: queue0\n", "queue0"),
    ("system default destination: group0\n", "group0"),
    ("printer queue0 is idle.\nno system default destination\n", None),
])
def test_readings_alone_identify_the_default_destination(output, expected):
    result = reader().parse(output)
    reading = ({"label": "Default destination", "message": "No system default destination is set."}
               if expected is None else {"label": "Default destination", "destination": expected})
    assert reading in result["readings"]
    assert "default" not in result
