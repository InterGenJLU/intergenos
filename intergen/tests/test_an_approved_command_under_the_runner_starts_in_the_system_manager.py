# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An approved command under the privileged runner starts where the runner can reach it.

THE DEFECT. A run_command that changes the machine is held for review, and once
approved it reaches the privileged runner: pkexec asks for an administrator's
password, and the privileged dispatcher calls the tool's own execute as root.
That execute started the command as a transient service of the user manager
(systemd-run --user), and root has no user manager there: the runner's
environment names no runtime directory or session bus, user@0.service is not
started for a process pkexec starts, and /run/user/0 is absent (read on a
reference machine). The launcher could reach no manager, so the approved
command never started, and the person who had just given the password was told
of a connection error.

THE CORRECTION. Under the runner (root, with the PKEXEC_UID the runner sets)
the command starts as a transient service of the system manager (systemd-run
--system) with the daemon unit's hardening lines, the masks over the credential
files of the account the runner acts for and over the manager sockets of root's
runtime directory and of that account's, and the environment written for it.
The drop-in gate reads the system manager's unit search path over the system
bus at its fixed path, and a command that outlives its answer is stopped there.
systemd-run is not quiet there: its start line, written once the manager has
accepted the service, tells a start that failed from a command that ran and
failed, and a start that failed is told as a command that was not run. Outside
the runner every launch is what it was.

HOW THESE CELLS DRIVE IT. Nothing runs as root and no manager is asked. The
cells give this process the runner's own environment
(intergen/data/intergen-privileged-runner) and report root as its uid, and they
stand in for subprocess.run at the boundary the launcher crosses, answering as
the two managers answer there: the system manager accepts a transient service
and records it, its properties read off the command line as the manager receives
them; the user manager is absent. The command itself never runs.
"""

from __future__ import annotations

import contextlib
import json
import os
import pwd
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pytest

from intergen import tool_process
from intergen.tests.tool_process_fixture import (
    install_lives_in, write_fake_credentials, written_environment_and_program,
)
from intergen.tools.manage_packages import ManagePackagesTool
from intergen.tools.manage_services import ManageServicesTool
from intergen.tools.run_command import RunCommandTool
from intergen.tools.write_file import WriteFileTool

#: The environment the runner gives the dispatcher, besides the PKEXEC_UID and
#: PKEXEC_USER it exports (intergen/data/intergen-privileged-runner).
_RUNNER_ENVIRONMENT = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                       "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "HOME": "/root"}

#: A run_command form whose act needs root: journald archives its journal files
#: and starts new ones, and refuses the call to an account other than root
#: (measured). The cells never run it.
_ROOT_FORM = "journalctl --no-pager --rotate"

_SYSTEM_BUS = "unix:path=/run/dbus/system_bus_socket"

#: What busctl and systemd-run print when no user manager answers (measured in
#: the runner's environment).
_NO_BUS = "Failed to connect to bus: No such file or directory\n"
_NO_USER_SCOPE_BUS = ("Failed to connect to user scope bus via local transport: "
                      "No such file or directory\n")


def _summary(status: int) -> str:
    """The summary systemd-run writes when the service has ended, unless it is
    quiet (systemd 259.1, measured for exit statuses 0 and 3)."""
    result, name = ("success", "SUCCESS") if status == 0 else ("exit-code", "NOTIMPLEMENTED")
    return (f"          Finished with result: {result}\n"
            f"Main processes terminated with: code=exited, status={status}/{name}\n"
            "               Service runtime: 23ms\n"
            "             CPU time consumed: 2ms\n"
            "                   Memory peak: 2M (swap: 0B)\n")


class _Managers:
    """subprocess.run as the root side meets it under the runner.

    busctl on the system bus answers the system manager's UnitPath with
    `search_path`; on any other bus it cannot connect. systemd-run addressed to
    the system manager records the transient service it asks for (its name, its
    properties, the command after "--") and answers as systemd-run does when
    the manager accepted it and the command ran with `status`: the start line
    and the closing summary on its standard error unless it is quiet. With
    `refusal`, the manager refuses the service instead. systemd-run and
    systemctl addressed to the user manager cannot connect; systemctl addressed
    to the system manager knows every unit it is shown and does what it is
    asked. Any other program is recorded and succeeds without running.
    """

    def __init__(self, search_path, *, status: int = 0, stdout: str = "rotated\n",
                 stderr: str = "", refusal: str | None = None,
                 timeout: bool = False) -> None:
        self.search_path = [str(d) for d in search_path]
        self.status = status
        self.stdout = stdout
        self.stderr = stderr
        self.refusal = refusal
        self.timeout = timeout
        self.calls: list[list[str]] = []
        self.services: list[dict] = []
        self.stops: list[list[str]] = []

    def __call__(self, args, *a, **kw):
        argv = [str(x) for x in args]
        self.calls.append(argv)
        program = os.path.basename(argv[0])
        if program == "busctl":
            if f"--address={_SYSTEM_BUS}" in argv:
                reply = json.dumps({"type": "as", "data": self.search_path})
                return subprocess.CompletedProcess(argv, 0, reply + "\n", "")
            return subprocess.CompletedProcess(argv, 1, "", _NO_BUS)
        if program == "systemctl":
            if "--user" in argv:
                return subprocess.CompletedProcess(argv, 1, "", _NO_BUS)
            if "show" in argv:
                return subprocess.CompletedProcess(argv, 0, "loaded\n", "")
            if "stop" in argv:
                self.stops.append(argv)
            return subprocess.CompletedProcess(argv, 0, "", "")
        if program == "systemd-run":
            own, command = argv[1:argv.index("--")], argv[argv.index("--") + 1:]
            if "--user" in own:
                return subprocess.CompletedProcess(argv, 1, "", _NO_USER_SCOPE_BUS)
            if self.refusal is not None:
                return subprocess.CompletedProcess(
                    argv, 1, "", f"Failed to start transient service unit: {self.refusal}\n")
            unit = next(x.partition("=")[2] for x in own if x.startswith("--unit="))
            self.services.append({
                "unit": unit, "options": own, "command": command,
                "properties": [x.partition("=")[2] for x in own if x.startswith("--property=")]})
            if self.timeout:
                raise subprocess.TimeoutExpired(argv, kw.get("timeout"))
            quiet = "--quiet" in own
            stderr = ("" if quiet else f"Running as unit: {unit}\n") + self.stderr
            if not quiet:
                stderr += _summary(self.status)
            return subprocess.CompletedProcess(argv, self.status, self.stdout, stderr)
        return subprocess.CompletedProcess(argv, 0, "", "")


class _RunnerCase(unittest.TestCase):
    """The root side of an approved dispatch, as the runner leaves it."""

    def setUp(self) -> None:
        self.owner = os.getuid()
        self.owner_name = pwd.getpwuid(self.owner).pw_name
        home = tempfile.TemporaryDirectory(prefix="runner-home-")
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        write_fake_credentials(self.home)
        units = tempfile.TemporaryDirectory(prefix="runner-units-")
        self.addCleanup(units.cleanup)
        self.units = Path(units.name)

    @contextlib.contextmanager
    def under_the_runner(self, managers: _Managers):
        environment = dict(_RUNNER_ENVIRONMENT, PKEXEC_UID=str(self.owner),
                           PKEXEC_USER=self.owner_name)
        with mock.patch.dict(os.environ, environment, clear=True), \
                install_lives_in(self.home), \
                mock.patch.object(os, "getuid", return_value=0), \
                mock.patch.object(os, "geteuid", return_value=0), \
                mock.patch.object(subprocess, "run", managers):
            yield

    def execute(self, managers: _Managers, command: str = _ROOT_FORM):
        with self.under_the_runner(managers):
            return RunCommandTool().execute({"command": command, "timeout": 30})

    def started(self, managers: _Managers) -> dict:
        self.assertEqual(len(managers.services), 1,
                         f"the system manager was not asked for exactly one service; "
                         f"the processes asked for: {managers.calls!r}")
        return managers.services[0]


class TheApprovedCommandStartsInTheSystemManager(_RunnerCase):

    def test_the_approved_command_starts_as_a_service_of_the_system_manager(self) -> None:
        managers = _Managers([self.units])
        result = self.execute(managers)
        service = self.started(managers)
        self.assertIn("--system", service["options"])
        self.assertTrue(service["unit"].startswith("intergen-tool-"))
        self.assertTrue(result.success, result.content)
        self.assertTrue(result.executed)
        self.assertEqual(result.content, "rotated\n")

    def test_no_user_manager_is_asked(self) -> None:
        managers = _Managers([self.units])
        self.execute(managers)
        self.started(managers)
        for argv in managers.calls:
            self.assertNotIn("--user", argv)
            self.assertFalse(any(x.startswith("--address=unix:path=/run/user/") for x in argv),
                             f"a user bus was asked: {argv!r}")

    def test_the_service_carries_the_daemons_hardening_lines_in_order(self) -> None:
        managers = _Managers([self.units])
        self.execute(managers)
        properties = self.started(managers)["properties"]
        hardening = [p for p in properties if p in tool_process.DAEMON_HARDENING]
        self.assertEqual(tuple(hardening), tool_process.DAEMON_HARDENING)
        self.assertIn("PrivateTmp=yes", properties)
        self.assertIn("RuntimeMaxSec=30", properties)
        self.assertFalse(any(p.startswith("JoinsNamespaceOf=") for p in properties))

    def test_the_credential_masks_name_the_files_of_the_account_the_runner_acts_for(self) -> None:
        managers = _Managers([self.units])
        self.execute(managers)
        properties = self.started(managers)["properties"]
        for relative in ((".config", "intergen", "dispatch-key"),
                         (".config", "intergen", "web-token")):
            self.assertIn(f'InaccessiblePaths="{self.home.joinpath(*relative)}"', properties)

    def test_the_manager_sockets_of_root_and_of_that_account_are_masked(self) -> None:
        managers = _Managers([self.units])
        self.execute(managers)
        properties = self.started(managers)["properties"]
        for runtime in ("/run/user/0", f"/run/user/{self.owner}"):
            for socket in ("systemd/private", "bus"):
                self.assertIn(f'InaccessiblePaths="-{runtime}/{socket}"', properties)

    def test_the_command_starts_with_the_written_environment_alone(self) -> None:
        managers = _Managers([self.units])
        self.execute(managers)
        service = self.started(managers)
        self.assertIn("UnsetEnvironment=" + " ".join(tool_process.LOADER_UNSAFE_VARIABLES),
                      service["properties"])
        environment, program = written_environment_and_program(
            ["systemd-run"] + service["options"] + ["--"] + service["command"])
        root = pwd.getpwuid(0)
        self.assertEqual(environment["PATH"], tool_process.TOOL_PATH)
        self.assertEqual(environment["HOME"], root.pw_dir)
        self.assertEqual(environment["USER"], root.pw_name)
        self.assertEqual(environment["LANG"], "C.UTF-8")
        self.assertNotIn("PKEXEC_UID", environment)
        self.assertEqual(program, ["/usr/bin/journalctl", "--no-pager", "--rotate"])


class TheSystemManagersSearchPathIsRead(_RunnerCase):

    def test_the_drop_in_gate_asks_the_system_manager_over_the_system_bus(self) -> None:
        managers = _Managers([self.units])
        self.execute(managers)
        self.started(managers)
        asked = [argv for argv in managers.calls if os.path.basename(argv[0]) == "busctl"]
        self.assertEqual(len(asked), 1)
        self.assertIn(f"--address={_SYSTEM_BUS}", asked[0])

    def test_a_drop_in_an_account_other_than_root_owns_refuses_the_start(self) -> None:
        (self.units / "intergen-tool-.service.d").mkdir()
        managers = _Managers([self.units])
        result = self.execute(managers)
        self.assertEqual(managers.services, [])
        self.assertFalse(result.executed)
        self.assertEqual(result.outcome, "not_started")
        self.assertIn("in the system manager's unit search path", result.refusal)
        self.assertIn("an account other than root can change what it holds", result.refusal)


class AStartThatFailsSaysSo(_RunnerCase):

    @pytest.mark.models_a_refused_start
    def test_a_start_the_system_manager_refuses_is_told_as_a_command_not_run(self) -> None:
        managers = _Managers([self.units], refusal="Access denied")
        result = self.execute(managers)
        self.assertFalse(result.success)
        self.assertFalse(result.executed)
        self.assertEqual(result.outcome, "not_started")
        self.assertIn("Failed to start transient service unit: Access denied", result.refusal)
        self.assertTrue(result.content.startswith("This command was not run: "), result.content)

    def test_a_command_that_ran_and_failed_is_told_as_a_run_in_its_own_words(self) -> None:
        managers = _Managers([self.units], status=3, stdout="", stderr="journal busy\n")
        result = self.execute(managers)
        self.started(managers)
        self.assertFalse(result.success)
        self.assertTrue(result.executed)
        self.assertEqual(result.content, "[stderr]\njournal busy\n\n[exit code: 3]")

    def test_a_command_that_outlives_its_answer_is_stopped_on_the_system_manager(self) -> None:
        managers = _Managers([self.units], timeout=True)
        result = self.execute(managers)
        unit = self.started(managers)["unit"]
        self.assertEqual(managers.stops, [[tool_process.SYSTEMCTL, "--system", "stop", unit]])
        self.assertFalse(result.success)


#: One approved form of each tool the runner admits, by the name the runner's own
#: case list gives it. write_file's path is made per cell.
_ADMITTED = {
    "run_command": (RunCommandTool, {"command": _ROOT_FORM}),
    "manage_services": (ManageServicesTool, {"action": "restart", "service": "sshd"}),
    "manage_packages": (ManagePackagesTool, {"action": "install", "package": "htop"}),
    "write_file": (WriteFileTool, {"content": "written under the runner\n"}),
}


class NoToolTheRunnerAdmitsAsksAUserManagerFromRoot(_RunnerCase):
    """The class these cells find: a tool whose root-side execute starts its
    process through a user manager, which root does not have under the runner.
    Each tool the runner admits is driven once there, and no process any of them
    asks for may be addressed to a user manager or a user bus."""

    def test_every_tool_the_runner_admits_has_a_form_here(self) -> None:
        runner = Path(__file__).resolve().parents[1] / "data" / "intergen-privileged-runner"
        case = re.search(r'case "\$\{TOOL\}" in\n\s*([^)\n]+)\)', runner.read_text(encoding="utf-8"))
        self.assertIsNotNone(case, "the runner's case list of tools was not found")
        admitted = {name.strip() for name in case.group(1).split("|")}
        self.assertEqual(admitted, set(_ADMITTED))

    def test_no_admitted_tool_asks_a_user_manager(self) -> None:
        for name, (tool, arguments) in sorted(_ADMITTED.items()):
            with self.subTest(tool=name):
                if name == "write_file":
                    # Outside the owner's home, so the stand-in password
                    # database is never asked for the owner's group.
                    arguments = dict(arguments, path=str(self.units / "written.txt"))
                managers = _Managers([self.units])
                with self.under_the_runner(managers):
                    tool().execute(arguments)
                for argv in managers.calls:
                    self.assertNotIn("--user", argv)
                    self.assertFalse(
                        any(x.startswith("--address=unix:path=/run/user/") for x in argv),
                        f"{name} asked a user bus: {argv!r}")


class OutsideTheRunnerEveryLaunchIsWhatItWas(unittest.TestCase):

    def test_a_command_starts_on_the_persons_own_manager_as_before(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            paths = tuple(Path(home, name) for name in ("dispatch-key", "web-token"))
            for path in paths:
                path.write_text("fake\n", encoding="utf-8")
            environment = {k: v for k, v in os.environ.items() if k != "PKEXEC_UID"}
            with mock.patch.dict(os.environ, environment, clear=True), \
                    mock.patch.object(tool_process, "credential_paths", return_value=paths), \
                    mock.patch.object(tool_process, "unit_search_path", return_value=[]):
                argv = tool_process.launch_argv(["/usr/bin/true"], unit="intergen-tool-0.service",
                                                write_environment=True)
                sockets = tool_process.manager_socket_paths()
                report = tool_process.read_launch_report(
                    "Running as unit: intergen-tool-0.service\nerr\n" + _summary(0),
                    "intergen-tool-0.service")
        # Not quiet there either: the start line is read on both managers.
        self.assertEqual(argv[:8], [tool_process.SYSTEMD_RUN, "--user", "--collect",
                                    "--wait", "--pipe", "--same-dir", "--expand-environment=no",
                                    "--unit=intergen-tool-0.service"])
        self.assertNotIn("--system", argv)
        self.assertNotIn(Path("/run/user/0/bus"), sockets)
        self.assertEqual(report, (True, "err\n"))

    def test_a_command_that_outlives_its_answer_is_stopped_on_the_persons_own_manager(self) -> None:
        with mock.patch.object(tool_process.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 0, "", "")) as run:
            environment = {k: v for k, v in os.environ.items() if k != "PKEXEC_UID"}
            with mock.patch.dict(os.environ, environment, clear=True):
                tool_process.stop_unit("intergen-tool-0.service")
        self.assertEqual(run.call_args.args[0],
                         [tool_process.SYSTEMCTL, "--user", "stop", "intergen-tool-0.service"])


if __name__ == "__main__":
    unittest.main()
