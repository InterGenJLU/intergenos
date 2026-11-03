# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A command the sandbox stops is told as the sandbox's refusal.

A command's service carries the daemon's system call filter
(intergen/tool_process.py). A program that makes a system call the filter refuses
(chgrp, strace, ionice -p among the held forms) ends on signal SYS, and
systemd-run reports that as exit status 1, the same as a program that exited 1: the
person read a bare "exit code: 1" for an act their own terminal would have done.

The manager keeps how a service's main process ended on the unit. A command's
service is now started without --collect; when it ends non-zero, that record is
read (Result, ExecMainCode, ExecMainStatus) and the failed unit cleared. An end on
SIGSYS is told as the sandbox's refusal of a call that ran and was stopped; any
other signal is recorded as that signal; nothing is assumed when the manager does
not answer or holds no such unit.

Nothing is started: run_command's own launch path meets a fake at the manager
boundary (the unit search path, systemd-run's client, systemctl's record of the
unit and its clearing).
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
from unittest import mock

import pytest

from intergen import tool_process
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall
from intergen.tool_registry import gate_refusal_message
from intergen.tools import run_command as run_command_module
from intergen.tools.run_command import RunCommandTool

SANDBOX_REFUSED_WORDS = getattr(run_command_module, "SANDBOX_REFUSED_WORDS", None)

#: The programs of the held forms the filter stops, as measured: chgrp
#: (~@privileged), strace (ptrace), ionice -p (~@resources).
STOPPED = ["chgrp users /home/user/d/x", "strace -p 4242", "ionice -c 3 -p 4242"]


class _Manager:
    """subprocess.run as run_command's launch path meets it, and nothing started:
    busctl's read of the manager's unit search path (one empty directory),
    systemd-run's client (its exit status), and the manager's record of the unit
    (systemctl show) and its clearing (reset-failed)."""

    def __init__(self, returncode: int, record: str | None, *, show_fails: bool = False):
        self.returncode, self.record, self.show_fails = returncode, record, show_fails
        self.units = "/nonexistent/unit-path"
        self.launched: list[list[str]] = []
        self.shown: list[list[str]] = []
        self.cleared: list[list[str]] = []
        self.environments: list[dict | None] = []

    def __call__(self, args, *a, **kw):
        argv = [str(x) for x in args]
        program = os.path.basename(argv[0])
        if program == "busctl":
            reply = json.dumps({"type": "as", "data": [self.units]})
            return subprocess.CompletedProcess(argv, 0, reply + "\n", "")
        if program == "systemd-run":
            self.launched.append(argv)
            return subprocess.CompletedProcess(argv, self.returncode, "", "")
        if program == "systemctl" and "show" in argv:
            self.shown.append(argv)
            self.environments.append(kw.get("env"))
            if self.show_fails:
                return subprocess.CompletedProcess(argv, 1, "", "Failed to connect to bus")
            return subprocess.CompletedProcess(argv, 0, self.record or "", "")
        if program == "systemctl" and "reset-failed" in argv:
            self.cleared.append(argv)
            self.environments.append(kw.get("env"))
            return subprocess.CompletedProcess(argv, 0, "", "")
        raise AssertionError(f"nothing else is started here: {argv}")


def _record(result: str, code: int, status: int, *, loaded: bool = True) -> str:
    if not loaded:
        # What the manager answers for a unit it no longer holds.
        return ("LoadState=not-found\nActiveState=inactive\nResult=success\n"
                "ExecMainCode=0\nExecMainStatus=0\n")
    return (f"LoadState=loaded\nActiveState=failed\nResult={result}\n"
            f"ExecMainCode={code}\nExecMainStatus={status}\n")


@contextlib.contextmanager
def _launch_path(tmp_path, manager: _Manager):
    """run_command's own launch path, its credentials two fake files and its
    programs named where they would resolve, with `manager` at the boundary."""
    paths = (tmp_path / "dispatch-key", tmp_path / "web-token")
    for path in paths:
        path.write_text("fake\n", encoding="utf-8")
    (tmp_path / "units").mkdir()
    manager.units = str(tmp_path / "units")
    with mock.patch.object(tool_process, "credential_paths", return_value=paths), \
            mock.patch.object(run_command_module.shutil, "which",
                              lambda name, path=None: f"/usr/bin/{name}"), \
            mock.patch("subprocess.run", manager):
        yield


@pytest.mark.parametrize("command", STOPPED)
def test_a_program_the_filter_stops_is_told_as_the_sandboxs_refusal(command, tmp_path):
    manager = _Manager(1, _record("core-dump", 3, 31))
    with _launch_path(tmp_path, manager):
        result = RunCommandTool().execute({"command": command})
    (launch,) = manager.launched
    assert "--collect" not in launch, "a service whose end is read keeps its record"
    unit = next(a[len("--unit="):] for a in launch if a.startswith("--unit="))
    assert [a[3] for a in manager.shown] == [unit]
    assert [a[-1] for a in manager.cleared] == [unit], "the failed unit is cleared"
    assert (result.success, result.executed, result.outcome) == (False, True, "sandbox_refused")
    assert SANDBOX_REFUSED_WORDS and result.refusal == SANDBOX_REFUSED_WORDS
    assert "[ended by signal SYS (core dumped)]" in result.content
    assert "[exit code: 1]" not in result.content
    call = ToolCall(name="run_command", arguments={"command": command},
                    source_of_request=Provenance.USER_DIRECT)
    # It ran and was stopped: told as it stands, never as "nothing was run".
    assert gate_refusal_message(call, result) == SANDBOX_REFUSED_WORDS


@pytest.mark.parametrize("record,shown_line", [
    (_record("exit-code", 1, 1), "[exit code: 1]"),
    (_record("core-dump", 3, 11), "[ended by signal SEGV (core dumped)]"),
    (_record("signal", 2, 9), "[ended by signal KILL]"),
    (_record("", 0, 0, loaded=False), "[exit code: 1]"),
])
def test_any_other_end_is_reported_as_the_manager_recorded_it(record, shown_line, tmp_path):
    manager = _Manager(1, record)
    with _launch_path(tmp_path, manager):
        result = RunCommandTool().execute({"command": "chgrp users /home/user/d/x"})
    assert shown_line in result.content, result.content
    assert (result.success, result.executed, result.refusal, result.outcome) == (
        False, True, "", "")
    # A unit the manager no longer holds is not cleared, and nothing is assumed of it.
    assert len(manager.shown) == 1
    assert len(manager.cleared) == (0 if "not-found" in record else 1)


def test_a_manager_that_does_not_answer_leaves_the_exit_status_as_it_was(tmp_path):
    manager = _Manager(1, None, show_fails=True)
    with _launch_path(tmp_path, manager):
        result = RunCommandTool().execute({"command": "chgrp users /home/user/d/x"})
    assert len(manager.shown) == 1
    assert "[exit code: 1]" in result.content and result.refusal == ""
    assert manager.cleared == []


def test_a_command_that_succeeds_asks_the_manager_nothing(tmp_path):
    manager = _Manager(0, None)
    with _launch_path(tmp_path, manager):
        result = RunCommandTool().execute({"command": "chgrp users /home/user/d/x"})
    assert result.success and manager.shown == [] and manager.cleared == []


def test_the_record_is_read_from_the_accounts_own_runtime_directory(tmp_path):
    manager = _Manager(1, _record("core-dump", 3, 31))
    with _launch_path(tmp_path, manager):
        RunCommandTool().execute({"command": "chgrp users /home/user/d/x"})
    written = {"PATH": tool_process.TOOL_PATH, "LANG": "C",
               "XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}"}
    assert manager.environments == [written, written]


def test_a_service_started_for_another_caller_is_still_collected():
    # Only a command's service keeps its record for its end to be read; the
    # default line, an MCP server's among them, is collected as before.
    with mock.patch.object(tool_process, "credential_paths", return_value=()), \
            mock.patch.object(tool_process, "check_unit_dropins", lambda unit: None):
        launch = tool_process.launch_argv(["/usr/bin/true"], unit="intergen-tool-case.service")
    assert "--collect" in launch
