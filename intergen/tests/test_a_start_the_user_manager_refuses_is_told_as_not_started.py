# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A start the manager refuses is told as not started, on every path.

systemd-run writes its start line, "Running as unit: <unit>", once the manager
has accepted the transient service, and a summary after the service has ended,
unless it is quiet. A start the manager refuses has no start line: systemd-run
exits 1 with the manager's own words, the exit a command that ran and failed can
have as well (systemd 259.1, measured on the user manager and on the system
manager). A quiet launcher leaves the two reading the same, so every launch is
not quiet and reads its start line through one function,
tool_process.read_launch_report.

The cells stand in for subprocess.run at the systemd-run boundary and answer as
systemd-run does: run_command's executor on the person's own user manager and
under the privileged runner, and the privileged dispatch's own launcher, which
starts the runner on the user manager. Each meets a start the manager refuses,
a start that runs, and a start that runs and fails, whose exit stays the run's.
Nothing here starts a process.
"""

from __future__ import annotations

import contextlib
import os
import pwd
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pytest

from intergen import tool_process
from intergen import tool_registry as tr
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall
from intergen.tests.escalation_posture import (
    escalation_allowed_for_a_stubbed_dispatch,
)
from intergen.tests.tool_process_fixture import (
    install_lives_in, systemd_run_answer, unit_search_path_is, write_fake_credentials,
)
from intergen.tool_registry import ToolRegistry
from intergen.tools.run_command import RunCommandTool

#: What the user manager answers for a transient service named after a unit it
#: has a fragment for (measured on this machine for dbus.service).
_REFUSED = "Unit dbus.service was already loaded or has a fragment file."

#: The environment the runner gives the dispatcher, besides the PKEXEC_UID and
#: PKEXEC_USER it exports (intergen/data/intergen-privileged-runner).
_RUNNER_ENVIRONMENT = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                       "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "HOME": "/root"}


class _Launcher:
    """subprocess.run at the systemd-run boundary, answering as systemd-run does.

    With `refusal`, the manager refuses the transient service: exit 1, the
    manager's words on standard error and no start line. Otherwise the service
    runs and its command ends with `status`. Not quiet, systemd-run answers as
    tool_process_fixture.systemd_run_answer writes it; quiet, as it did before
    the launchers stopped being quiet: neither the start line nor the summary,
    the manager's words still on standard error. The user manager answers that
    it is running; any other program succeeds without running.
    """

    def __init__(self, *, status: int = 0, stdout: str = "ok\n", stderr: str = "",
                 refusal: str | None = None) -> None:
        self.status = status
        self.stdout = stdout
        self.stderr = stderr
        self.refusal = refusal
        self.starts: list[list[str]] = []

    def __call__(self, args, *a, **kw):
        argv = [str(x) for x in args]
        program = os.path.basename(argv[0])
        if program == "systemctl" and "is-system-running" in argv:
            return subprocess.CompletedProcess(argv, 0, "running\n", "")
        if program != "systemd-run":
            return subprocess.CompletedProcess(argv, 0, "", "")
        own = argv[1:argv.index("--")]
        self.starts.append(own)
        if "--quiet" not in own:
            return systemd_run_answer(argv, self.status, self.stdout, self.stderr,
                                      refusal=self.refusal)
        if self.refusal is not None:
            return subprocess.CompletedProcess(
                argv, 1, "", f"Failed to start transient service unit: {self.refusal}\n")
        return subprocess.CompletedProcess(argv, self.status, self.stdout, self.stderr)


class _RunCommandCells:
    """run_command's executor meets the three starts. A subclass names the path."""

    under_the_runner = False

    def setUp(self) -> None:
        home = tempfile.TemporaryDirectory(prefix="refused-start-home-")
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        write_fake_credentials(self.home)
        units = tempfile.TemporaryDirectory(prefix="refused-start-units-")
        self.addCleanup(units.cleanup)
        self.units = units.name

    def execute(self, launcher: _Launcher):
        if self.under_the_runner:
            owner = os.getuid()
            environment = dict(_RUNNER_ENVIRONMENT, PKEXEC_UID=str(owner),
                               PKEXEC_USER=pwd.getpwuid(owner).pw_name)
        else:
            environment = {k: v for k, v in os.environ.items()
                           if k not in ("PKEXEC_UID", "PKEXEC_USER")}
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.dict(os.environ, environment, clear=True))
            stack.enter_context(install_lives_in(self.home))
            stack.enter_context(unit_search_path_is(self.units))
            if self.under_the_runner:
                stack.enter_context(mock.patch.object(os, "getuid", return_value=0))
                stack.enter_context(mock.patch.object(os, "geteuid", return_value=0))
            stack.enter_context(mock.patch.object(subprocess, "run", launcher))
            return RunCommandTool().execute({"command": "df -h", "timeout": 30})

    @pytest.mark.models_a_refused_start
    def test_a_start_the_manager_refuses_is_told_as_a_command_not_run(self) -> None:
        launcher = _Launcher(refusal=_REFUSED)
        result = self.execute(launcher)
        self.assertEqual(len(launcher.starts), 1, "no start was asked for")
        self.assertFalse(result.success)
        self.assertFalse(result.executed, result.content)
        self.assertEqual(result.outcome, "not_started", result.content)
        self.assertIn(f"Failed to start transient service unit: {_REFUSED}", result.refusal)
        self.assertTrue(result.content.startswith("This command was not run: "), result.content)

    def test_a_start_that_runs_keeps_its_output(self) -> None:
        launcher = _Launcher(status=0, stdout="ok\n")
        result = self.execute(launcher)
        self.assertTrue(result.success, result.content)
        self.assertTrue(result.executed)
        self.assertEqual(result.content, "ok\n")

    def test_a_start_that_runs_and_fails_keeps_its_exit_as_the_runs(self) -> None:
        launcher = _Launcher(status=1, stdout="",
                             stderr="df: /nowhere: No such file or directory\n")
        result = self.execute(launcher)
        self.assertFalse(result.success)
        self.assertTrue(result.executed)
        self.assertEqual(result.content,
                         "[stderr]\ndf: /nowhere: No such file or directory\n\n[exit code: 1]")


class OnThePersonsOwnUserManager(_RunCommandCells, unittest.TestCase):
    under_the_runner = False


class UnderThePrivilegedRunner(_RunCommandCells, unittest.TestCase):
    under_the_runner = True


class EveryLaunchReadsItsStartLine(unittest.TestCase):
    """One launcher shape and one reading of its report, on both managers."""

    def setUp(self) -> None:
        home = tempfile.TemporaryDirectory(prefix="refused-start-home-")
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        write_fake_credentials(self.home)

    @contextlib.contextmanager
    def on(self, system: bool):
        if system:
            owner = os.getuid()
            environment = dict(_RUNNER_ENVIRONMENT, PKEXEC_UID=str(owner),
                               PKEXEC_USER=pwd.getpwuid(owner).pw_name)
        else:
            environment = {k: v for k, v in os.environ.items()
                           if k not in ("PKEXEC_UID", "PKEXEC_USER")}
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.dict(os.environ, environment, clear=True))
            stack.enter_context(install_lives_in(self.home))
            stack.enter_context(unit_search_path_is())
            if system:
                stack.enter_context(mock.patch.object(os, "getuid", return_value=0))
                stack.enter_context(mock.patch.object(os, "geteuid", return_value=0))
            yield

    def test_no_launch_is_quiet(self) -> None:
        for system in (False, True):
            with self.subTest(system=system), self.on(system):
                argv = tool_process.launch_argv(
                    ["/usr/bin/true"], unit="intergen-tool-0.service", write_environment=True)
                self.assertNotIn("--quiet", argv[:argv.index("--")])

    @pytest.mark.models_a_refused_start
    def test_the_stand_ins_two_answers_are_read_the_same_on_both_managers(self) -> None:
        """The fixture's answers are the fake every stand-in here uses: a
        refused start (no start line) reads as not started, a start that ran
        and failed as the run's own standard error, on either manager."""
        unit = "intergen-tool-0.service"
        argv = [tool_process.SYSTEMD_RUN, f"--unit={unit}", "--", "/usr/bin/true"]
        refused = systemd_run_answer(argv, refusal=_REFUSED).stderr
        ran = systemd_run_answer(argv, 1, "", "err\n").stderr
        for system in (False, True):
            with self.subTest(system=system), self.on(system):
                self.assertEqual(tool_process.read_launch_report(refused, unit),
                                 (False, refused))
                self.assertEqual(tool_process.read_launch_report(ran, unit), (True, "err\n"))


def _call() -> ToolCall:
    return ToolCall(
        name="manage_packages",
        arguments={"action": "upgrade"},
        call_id="refused-start",
        source_of_request=list(Provenance)[0],
    )


class ThePrivilegedDispatchsOwnLauncher(unittest.TestCase):
    """The dispatch starts its runner as a transient service of the user
    manager; the runner, pkexec and every program behind them stand in here."""

    def dispatch(self, launcher: _Launcher):
        with tempfile.TemporaryDirectory(prefix="refused-start-runtime-") as runtime:
            runner = Path(runtime, "intergen-privileged-runner")
            runner.write_text("#!/bin/sh\nexit 0\n")
            runner.chmod(0o755)
            tools = Path(runtime, "bin")
            tools.mkdir()
            systemd_run = tools / "systemd-run"
            systemd_run.write_text("#!/bin/sh\nexit 0\n")
            systemd_run.chmod(0o755)
            units = Path(runtime, "units")
            units.mkdir()
            with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": runtime}, clear=False), \
                    mock.patch.object(tr, "_PKEXEC_RUNNER_PATH", str(runner)), \
                    mock.patch.object(tr, "_SYSTEMD_RUN", str(systemd_run)), \
                    mock.patch.object(tr.subprocess, "run", side_effect=launcher), \
                    unit_search_path_is(units), \
                    escalation_allowed_for_a_stubbed_dispatch():
                return ToolRegistry._dispatch_via_pkexec(
                    _call(), "manage_packages", {"action": "upgrade"}, "token-placeholder")

    @pytest.mark.models_a_refused_start
    def test_a_start_the_user_manager_refuses_is_told_as_not_dispatched(self) -> None:
        launcher = _Launcher(refusal=_REFUSED)
        result = self.dispatch(launcher)
        self.assertEqual(len(launcher.starts), 1, "no start was asked for")
        self.assertFalse(result.success)
        self.assertFalse(result.executed, result.content)
        self.assertEqual(result.outcome, "not_started", result.content)
        self.assertIn(f"Failed to start transient service unit: {_REFUSED}", result.refusal)
        self.assertIn("no password was asked for", result.refusal)

    def test_a_dispatch_that_runs_keeps_its_answer(self) -> None:
        result = self.dispatch(_Launcher(status=0, stdout="upgraded\n"))
        self.assertTrue(result.success, result.content)
        self.assertEqual(result.content, "upgraded")

    def test_a_dispatch_that_runs_and_fails_keeps_its_exit_and_its_words(self) -> None:
        result = self.dispatch(_Launcher(status=127, stdout="",
                                         stderr="pkexec must be setuid root\n"))
        self.assertFalse(result.success)
        self.assertTrue(result.executed)
        self.assertIn("exit code: 127", result.content)
        self.assertIn("it said: pkexec must be setuid root", result.content)
        self.assertNotIn("Running as unit", result.content)
        self.assertNotIn("Finished with result", result.content)


if __name__ == "__main__":
    unittest.main()
