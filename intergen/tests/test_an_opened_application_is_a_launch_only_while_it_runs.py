# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An application open_application opens is reported launched only while it runs.

The application starts as a transient service of the person's own user
manager, outside the assistant service's unit and sandbox, and the start is
called a launch only when that service is still running after the settle; a
service that ended sooner is told with the result the manager gave it. Started
as a child of the daemon instead, an application inherited the daemon's
system-call filter and could be killed by it while the tool reported a launch
from its launcher's exit alone.

No cell starts a process. Every command the tool runs is answered by a fake
launcher that plays what the user manager would have done; the application's
fate (still running, or ended with a result) is the fake's to decide.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from intergen import tool_process
from intergen.tools import open_application
from intergen.tools.open_application import OpenApplicationTool

_RUNNING = None
_KILLED_BY_SYS = ("signal", "killed", "31/SYS")
_EXIT_1 = ("exit-code", "exited", "1/FAILURE")
_EXIT_0 = ("success", "exited", "0/SUCCESS")


class _Client:
    """A systemd-run --wait client: it returns when its service ends, holding
    the service's result until then, and leaves the service running when it
    is sent a signal (measured on systemd 259.1: SIGTERM and SIGKILL alike)."""

    def __init__(self, launcher: "_Launcher", argv: list[str]) -> None:
        self.launcher = launcher
        self.argv = argv
        self.unit = next(a.split("=", 1)[1] for a in argv if a.startswith("--unit="))
        self.returncode: int | None = None
        self.signalled = False

    def communicate(self, timeout: float | None = None) -> tuple[str, str]:
        running = f"Running as unit: {self.unit}; invocation ID: 0123456789abcdef0123456789abcdef\n"
        if self.signalled:
            self.returncode = -15
            return "", running
        if self.launcher.refusal is not None:
            self.returncode = 1
            return "", self.launcher.refusal + "\n"
        if self.launcher.ends is _RUNNING:
            raise subprocess.TimeoutExpired(self.argv, timeout)
        result, code, status = self.launcher.ends
        self.returncode = {"success": 0, "exit-code": 1}.get(result, 255)
        return "", (running
                    + f"          Finished with result: {result}\n"
                    + f"Main processes terminated with: code={code}, status={status}\n"
                    + "               Service runtime: 64ms\n")

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.signalled = True
        self.launcher.released.append(self.unit)

    kill = terminate

    def wait(self, timeout: float | None = None) -> int:
        self.communicate(timeout)
        return self.returncode


class _Launcher:
    """Every process the tool starts, answered as this machine would answer
    for an application whose fate is `ends`: _RUNNING, or (result, code,
    status) as the user manager reports a service that ended. `owner` says
    whether the application's own name is held on the session bus."""

    def __init__(self, ends, owner: bool = False, refusal: str | None = None) -> None:
        self.ends = ends
        self.owner = owner
        self.refusal = refusal
        self.commands: list[list[str]] = []
        self.environments: list[dict[str, str] | None] = []
        self.released: list[str] = []

    def run(self, argv, **kwargs):
        self.commands.append(list(argv))
        self.environments.append(kwargs.get("env"))
        program = os.path.basename(argv[0])
        if program in ("gio", "gtk-launch"):
            # A launcher that starts the application and returns 0 at once,
            # whatever the application then does.
            return subprocess.CompletedProcess(argv, 0, "", "")
        if program == "systemctl":
            active = self.ends is _RUNNING and self.refusal is None
            return subprocess.CompletedProcess(
                argv, 0, ("ActiveState=active\nSubState=running\nResult=success\n" if active
                          else "ActiveState=inactive\nSubState=dead\nResult=success\n"), "")
        if program == "busctl":
            return subprocess.CompletedProcess(argv, 0, f"b {'true' if self.owner else 'false'}\n", "")
        raise AssertionError(f"an unexpected command: {argv}")

    def popen(self, argv, **kwargs):
        self.commands.append(list(argv))
        self.environments.append(kwargs.get("env"))
        return _Client(self, list(argv))

    def module(self) -> types.SimpleNamespace:
        return types.SimpleNamespace(
            run=self.run, Popen=self.popen, TimeoutExpired=subprocess.TimeoutExpired,
            CompletedProcess=subprocess.CompletedProcess, DEVNULL=subprocess.DEVNULL,
            PIPE=subprocess.PIPE)


class _Desktop(unittest.TestCase):
    """A scratch applications directory holding one Calculator entry whose
    Exec line names a scratch program, the tool reading that directory only."""

    exec_line = None
    extra = ""

    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        self.program = root / "bin" / "gnome-calculator"
        self.program.parent.mkdir()
        self.program.write_text("#!/bin/sh\n")
        self.program.chmod(0o755)
        apps = root / "applications"
        apps.mkdir()
        self.entry = apps / "org.gnome.Calculator.desktop"
        self.entry.write_text(
            "[Desktop Entry]\nName=Calculator\nType=Application\n"
            f"Exec={self.exec_line or self.program}\nIcon=org.gnome.Calculator\n{self.extra}")
        patcher = mock.patch.object(open_application, "application_dirs", lambda: [apps])
        patcher.start()
        self.addCleanup(patcher.stop)

    def open(self, launcher: _Launcher, name: str = "calculator"):
        with mock.patch.object(open_application, "subprocess", launcher.module()):
            return OpenApplicationTool().execute({"name": name})


class AnApplicationIsALaunchOnlyWhileItRuns(_Desktop):

    def test_an_application_that_dies_in_its_settle_is_not_reported_launched(self) -> None:
        # The defect itself: the application was killed (here by the signal
        # the daemon's filter sends, SIGSYS) and the person was told it had
        # launched.
        result = self.open(_Launcher(_KILLED_BY_SYS))
        self.assertFalse(result.success, result.content)
        self.assertNotIn("Launched", result.content)

    def test_the_failure_names_the_result_its_service_ended_with(self) -> None:
        result = self.open(_Launcher(_KILLED_BY_SYS))
        self.assertTrue(result.executed)
        self.assertIn("Calculator did not stay running", result.content)
        self.assertIn("signal", result.content)
        self.assertIn("killed, status 31/SYS", result.content)
        failed = self.open(_Launcher(_EXIT_1))
        self.assertFalse(failed.success)
        self.assertIn("exit-code", failed.content)
        self.assertIn("exited, status 1/FAILURE", failed.content)

    def test_an_application_still_running_after_the_settle_is_launched(self) -> None:
        launcher = _Launcher(_RUNNING)
        result = self.open(launcher)
        self.assertTrue(result.success, result.content)
        self.assertEqual(result.content, "Launched Calculator")
        # The unit's own state was read, and the starting client let go of the
        # service it started, which runs on without it.
        shows = [c for c in launcher.commands if os.path.basename(c[0]) == "systemctl"]
        self.assertEqual(len(shows), 1)
        self.assertEqual(shows[0][:3], [tool_process.SYSTEMCTL, "--user", "show"])
        self.assertEqual(launcher.released, [shows[0][3]])

    def test_the_application_starts_as_its_own_service_of_the_persons_manager(self) -> None:
        launcher = _Launcher(_RUNNING)
        self.open(launcher)
        starts = [c for c in launcher.commands
                  if os.path.basename(c[0]) in ("gio", "gtk-launch", "systemd-run")]
        self.assertEqual(len(starts), 1, starts)
        command = starts[0]
        self.assertEqual(command[:5], [tool_process.SYSTEMD_RUN, "--user", "--collect", "--wait",
                                       "--expand-environment=no"])
        self.assertRegex(command[5], r"\A--unit=app-intergen-org\.gnome\.Calculator@[0-9a-f]{16}\.service\Z")
        self.assertEqual(command[6:], ["--property=Type=exec", "--property=ExitType=cgroup", "--",
                                       str(self.program)])
        # The launcher's environment is written, never the daemon's own: the
        # application takes the user manager's, as one the desktop starts does.
        env = launcher.environments[launcher.commands.index(command)]
        self.assertEqual(env, {"PATH": tool_process.TOOL_PATH, "LANG": "C",
                               "XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}"})

    def test_the_settle_is_the_measured_one(self) -> None:
        self.assertEqual(open_application.SETTLE_SECONDS, 2.0)

    def test_a_start_handed_to_its_running_instance_is_reported_as_running(self) -> None:
        launcher = _Launcher(_EXIT_0, owner=True)
        result = self.open(launcher)
        self.assertTrue(result.success, result.content)
        self.assertEqual(result.content, "Calculator was already running; the new start handed over to it.")
        asks = [c for c in launcher.commands if os.path.basename(c[0]) == "busctl"]
        self.assertEqual(asks, [[tool_process.BUSCTL, f"--address=unix:path=/run/user/{os.getuid()}/bus",
                                 "call", "org.freedesktop.DBus", "/org/freedesktop/DBus",
                                 "org.freedesktop.DBus", "NameHasOwner", "s", "org.gnome.Calculator"]])

    def test_a_program_that_exits_at_once_with_nothing_running_is_not_a_launch(self) -> None:
        result = self.open(_Launcher(_EXIT_0, owner=False))
        self.assertFalse(result.success)
        self.assertTrue(result.executed)
        self.assertIn("Calculator did not stay running", result.content)
        self.assertIn("exited at once with status 0", result.content)

    def test_a_start_the_manager_refuses_is_not_started(self) -> None:
        result = self.open(_Launcher(_RUNNING, refusal="Failed to start transient service unit: Access denied"))
        self.assertFalse(result.success)
        self.assertFalse(result.executed)
        self.assertEqual(result.outcome, "not_started")
        self.assertIn("Access denied", result.refusal)


class AProgramItsEntryNamesMustBeInstalled(_Desktop):

    exec_line = "/nonexistent/example-no-such-program %U"

    def test_a_program_that_is_not_installed_is_not_started(self) -> None:
        launcher = _Launcher(_RUNNING)
        result = self.open(launcher)
        self.assertFalse(result.success)
        self.assertFalse(result.executed)
        self.assertEqual(result.outcome, "not_started")
        self.assertIn("/nonexistent/example-no-such-program", result.refusal)
        self.assertEqual(launcher.commands, [])


class TheExecLineIsReadAsTheSpecificationReadsIt(unittest.TestCase):
    """desktop_entry_argv, read off the Desktop Entry Specification 1.5 ("The
    Exec key"): the value's string escapes undone, its quoting read, and with
    no file to open, the file field codes dropped."""

    def argv(self, exec_line: str, extra: str = "", installed=None):
        with tempfile.TemporaryDirectory() as scratch:
            entry = Path(scratch, "org.example.App.desktop")
            entry.write_text(f"[Desktop Entry]\nName=Example\nExec={exec_line}\nIcon=example-icon\n{extra}")
            found = installed or (lambda program: program if program.startswith("/") else f"/usr/bin/{program}")
            with mock.patch.object(open_application, "_installed", found):
                argv, workdir = open_application.desktop_entry_argv(entry, "Example")
            return [a.replace(str(entry), "<entry>") for a in argv], workdir

    def test_file_codes_are_dropped_and_the_program_resolved(self) -> None:
        self.assertEqual(self.argv("gnome-text-editor %U")[0], ["/usr/bin/gnome-text-editor"])
        self.assertEqual(self.argv("app --new-window %f")[0], ["/usr/bin/app", "--new-window"])
        self.assertEqual(self.argv("app --file=%F")[0], ["/usr/bin/app", "--file="])

    def test_the_other_codes_are_filled_as_the_specification_says(self) -> None:
        self.assertEqual(self.argv("app %i %c %k 100%%")[0],
                         ["/usr/bin/app", "--icon", "example-icon", "Example", "<entry>", "100%"])
        self.assertEqual(self.argv("app %d %D %n %N %v %m")[0], ["/usr/bin/app"])

    def test_quoting_and_string_escapes(self) -> None:
        self.assertEqual(self.argv('ibus-ui --daemon-args "--xim --panel disable"')[0],
                         ["/usr/bin/ibus-ui", "--daemon-args", "--xim --panel disable"])
        # The string escapes are undone before the quoting is read, so a
        # quoted backslash is four in the file and a quoted '"' or '$' is
        # two backslashes before it (the specification's own examples).
        self.assertEqual(self.argv(r'app "a \\"quoted\\" \\\\ \\$HOME"')[0],
                         ["/usr/bin/app", 'a "quoted" \\ $HOME'])
        self.assertEqual(self.argv(r'app "two\swords" \s--flag')[0], ["/usr/bin/app", "two words", "--flag"])

    def test_an_exec_line_that_cannot_be_read_is_not_started(self) -> None:
        # GLib's own refusals: a quote never closed, and a string escape the
        # specification does not define.
        for line in ('app "unclosed', r"app \q", ""):
            with self.subTest(line=line), self.assertRaises(open_application.LaunchNotStarted):
                self.argv(line)

    def test_a_terminal_entry_runs_in_gnome_terminal_until_its_program_ends(self) -> None:
        argv, _ = self.argv("htop", extra="Terminal=true\n")
        self.assertEqual(argv, ["/usr/bin/gnome-terminal", "--wait", "--", "/usr/bin/htop"])
        with self.assertRaises(open_application.LaunchNotStarted) as caught:
            self.argv("htop", extra="Terminal=true\n",
                      installed=lambda program: None if program == "gnome-terminal" else f"/usr/bin/{program}")
        self.assertIn("terminal", str(caught.exception))

    def test_the_working_directory_is_the_entrys_path(self) -> None:
        self.assertEqual(self.argv("app", extra="Path=/srv/work\n")[1], "/srv/work")
        self.assertIsNone(self.argv("app")[1])

    def test_a_name_is_resolved_on_the_fixed_tool_path_only(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            entry = Path(scratch, "x.desktop")
            entry.write_text("[Desktop Entry]\nName=X\nExec=sh -c true\n")
            argv, _ = open_application.desktop_entry_argv(entry, "X")
        self.assertEqual(argv, [shutil.which("sh", path=tool_process.TOOL_PATH), "-c", "true"])


class TheServiceIsNamedAsSystemdsConventionNamesIt(unittest.TestCase):
    """app-<launcher>-<application id>@<random>.service, the id escaped as
    systemd-escape escapes a string (its output at systemd 259.1, read on a
    reference machine)."""

    def test_the_id_is_escaped_as_systemd_escape_escapes_it(self) -> None:
        cases = {"org.gnome.Calculator": "org.gnome.Calculator",
                 "gnome-system-monitor-kde": r"gnome\x2dsystem\x2dmonitor\x2dkde",
                 "café": r"caf\xc3\xa9", "a b": r"a\x20b", ".hidden": r"\x2ehidden"}
        for desktop_id, escaped in cases.items():
            name = open_application.unit_name(Path(f"/usr/share/applications/{desktop_id}.desktop"))
            self.assertRegex(name, r"\Aapp-intergen-" + re.escape(escaped) + r"@[0-9a-f]{16}\.service\Z")

    def test_a_long_id_keeps_the_name_within_systemds_limit(self) -> None:
        name = open_application.unit_name(Path("/x/" + "a-" * 200 + ".desktop"))
        self.assertLessEqual(len(name), 255)
        self.assertNotRegex(name, r"\\x?[0-9a-f]?@")


if __name__ == "__main__":
    unittest.main()
