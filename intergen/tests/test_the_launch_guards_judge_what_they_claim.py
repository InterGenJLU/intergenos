# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""THE LAUNCH GUARDS' OWN RULES, PINNED.

WHY THESE CASES EXIST. This directory's conftest holds two checks over the tool
launches its cases make. A launch whose report reads as not started fails its
case unless the case is marked as modelling a start the manager refuses, and a
marked case none of whose launches reads so fails too. A program a stand-in for
systemd-run starts, the program the launcher asked the manager to start, must
run with its HOME under the run's scratch root, or a path it spells with ~
resolves into the account's real home. Each check was shown to catch what it
claims in the run that brought it in; the cases below show it at every run, so
a change that disarms either one fails here instead of passing everywhere else.

WHAT IS ASSERTED, AND HOW. Both checks are exercised through the real names they
are installed on, tool_process.read_launch_report, tool_process.launch_argv and
subprocess.Popen, from inside a real case, because those names ARE the claim;
shared state a case touches is put back whatever happens. A refused start is the
manager's words with no start line (tool_process_fixture). The program a
stand-in would start is /usr/bin/touch on a path in this case's own temporary
directory, so a start the check failed to refuse leaves that file behind, and
nothing it could run reaches anything outside the case. The nine cases that
model a refused start are read off their classes, so a mark cannot drift away
from the case it belongs to.
"""

from __future__ import annotations

import os
import pwd
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pytest

from intergen import tool_process
from intergen.tests.tool_process_fixture import (
    on_the_runs_own_bus, systemd_run_answer, written_environment_and_program,
)

UNIT = "a-launch-case.service"
_ARGV = ["/usr/bin/systemd-run", "--user", f"--unit={UNIT}", "--", "/usr/bin/true"]
REFUSED = systemd_run_answer(_ARGV, refusal=f"Unit {UNIT} was already loaded").stderr
STARTED = systemd_run_answer(_ARGV, stdout="ok\n").stderr


def _the_live_conftest():
    """The conftest module this run is actually using, not a fresh copy.

    A second import would carry its own state and prove nothing about the
    checks that are installed, so the module is found by its file.
    """
    target = os.path.join(os.path.dirname(os.path.abspath(__file__)), "conftest.py")
    for module in list(sys.modules.values()):
        filename = getattr(module, "__file__", None)
        if filename and os.path.abspath(filename) == target:
            return module
    raise AssertionError(f"the live conftest module for {target} is not in sys.modules")


class _Mark:
    def __init__(self, *args):
        self.args = args


class _Item:
    """The smallest thing the marked-case rule reads: markers and a node id."""

    def __init__(self, **marks):
        self._marks = marks
        self.nodeid = "a case"

    def get_closest_marker(self, name):
        return self._marks.get(name)


class ANotStartedReadIsJudgedByItsCase(unittest.TestCase):
    def setUp(self):
        self.guard = _the_live_conftest()

    def test_an_unmarked_case_that_reads_a_launch_as_not_started_fails(self):
        with self.assertRaises(
                self.guard.ALaunchReadAsNotStartedInACaseThatDoesNotSaySo) as caught:
            tool_process.read_launch_report(REFUSED, UNIT)
        message = str(caught.exception)
        self.assertIn("test_an_unmarked_case_that_reads_a_launch_as_not_started_fails",
                      message)
        self.assertIn(self.guard.REFUSED_START_MARKER, message)

    def test_a_started_read_passes_in_any_case(self):
        self.assertEqual(tool_process.read_launch_report(STARTED, UNIT), (True, ""))

    @pytest.mark.models_a_refused_start
    def test_a_marked_case_that_reads_a_refused_start_passes(self):
        self.assertEqual(tool_process.read_launch_report(REFUSED, UNIT), (False, REFUSED))

    def test_a_marked_case_none_of_whose_launches_reads_so_fails(self):
        # The rule runs after the case's call (pytest_runtest_call), so it is
        # driven here as pytest drives it, on an item standing in for a case;
        # the run's count of not-started reads is put back after.
        guard = self.guard
        reads = guard._NOT_STARTED_READS
        saved = reads["count"]
        marked = _Item(**{guard.REFUSED_START_MARKER: _Mark()})
        try:
            for item, count, fails in ((marked, 0, True), (marked, 1, False),
                                       (_Item(), 0, False)):
                reads["count"] = count
                call = guard.pytest_runtest_call(item)
                next(call)
                if fails:
                    with self.assertRaises(
                            guard.ALaunchReadAsNotStartedInACaseThatDoesNotSaySo) as caught:
                        call.send(None)
                    self.assertIn("none of its launches read as not started",
                                  str(caught.exception))
                else:
                    with self.assertRaises(StopIteration):
                        call.send(None)
        finally:
            reads["count"] = saved

    def test_the_refusal_is_not_an_Exception(self):
        # ToolRegistry.execute wraps a tool's execution in `except Exception`;
        # a refusal it could catch would become a failed result a case
        # expecting a refusal passes with.
        refusal = self.guard.ALaunchReadAsNotStartedInACaseThatDoesNotSaySo
        self.assertTrue(issubclass(refusal, BaseException))
        self.assertFalse(issubclass(refusal, Exception))


class TheNineRefusedStartsCarryTheirMark(unittest.TestCase):
    """Each case that models a start the manager refuses, read off its class."""

    CASES = (
        ("test_a_start_the_user_manager_refuses_is_told_as_not_started",
         "EveryLaunchReadsItsStartLine",
         "test_the_stand_ins_two_answers_are_read_the_same_on_both_managers"),
        ("test_a_start_the_user_manager_refuses_is_told_as_not_started",
         "OnThePersonsOwnUserManager",
         "test_a_start_the_manager_refuses_is_told_as_a_command_not_run"),
        ("test_a_start_the_user_manager_refuses_is_told_as_not_started",
         "UnderThePrivilegedRunner",
         "test_a_start_the_manager_refuses_is_told_as_a_command_not_run"),
        ("test_a_start_the_user_manager_refuses_is_told_as_not_started",
         "ThePrivilegedDispatchsOwnLauncher",
         "test_a_start_the_user_manager_refuses_is_told_as_not_dispatched"),
        ("test_an_approved_command_under_the_runner_starts_in_the_system_manager",
         "AStartThatFailsSaysSo",
         "test_a_start_the_system_manager_refuses_is_told_as_a_command_not_run"),
        ("test_privileged_diagnostic_truth", "PrivilegedDiagnosticTruthTests",
         "test_a_missing_user_manager_is_reported_as_the_measured_fact"),
        ("test_privileged_transient_unit_dispatch",
         "DiagnosticMeasuresTheNewDependencyTests",
         "test_an_unreachable_manager_does_not_blame_the_runner"),
        ("test_privileged_transient_unit_dispatch",
         "DiagnosticMeasuresTheNewDependencyTests",
         "test_an_unreachable_user_manager_is_reported_as_such"),
        ("test_a_write_inside_the_persons_home_runs_as_the_person",
         "ARefusalInThePersonsProcessIsNeverRetriedAsRoot",
         "test_a_start_the_manager_refuses"),
    )

    def test_each_carries_the_mark(self):
        import importlib
        marker = _the_live_conftest().REFUSED_START_MARKER
        for module, cls, name in self.CASES:
            with self.subTest(case=f"{module}::{cls}::{name}"):
                case = getattr(importlib.import_module(f"intergen.tests.{module}"), cls)
                marks = getattr(getattr(case, name), "pytestmark", [])
                self.assertIn(marker, [mark.name for mark in marks])


class AStandInsStartIsJudgedByItsHome(unittest.TestCase):
    def setUp(self):
        self.guard = _the_live_conftest()
        directory = tempfile.TemporaryDirectory(prefix="a-launch-case-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.trace = self.root / "the-program-ran"
        self.account_home = pwd.getpwuid(os.getuid()).pw_dir
        # The check cannot tell a scratch root that holds the account's home
        # from the home itself; such a run fails here rather than passing.
        self.assertTrue(self.guard.home_is_under_the_scratch_root(str(self.root)))
        self.assertFalse(self.guard.home_is_under_the_scratch_root(self.account_home))

    def launch(self, program):
        """The launcher's own command for `program`, recorded as the case's."""
        with mock.patch.object(tool_process, "credential_paths", return_value=()), \
                mock.patch.object(tool_process, "check_unit_dropins", lambda unit: None):
            return tool_process.launch_argv(program, unit=UNIT, write_environment=True)

    def test_the_launchers_program_with_the_accounts_home_is_refused_before_it_runs(self):
        environment, program = written_environment_and_program(
            self.launch(["/usr/bin/touch", str(self.trace)]))
        self.assertEqual(environment["HOME"], self.account_home)
        with self.assertRaises(
                self.guard.AStandInStartedAProgramWithAHomeOutsideTheScratchRoot) as caught:
            subprocess.run(program, env=environment, check=False)
        self.assertFalse(self.trace.exists(), "the program ran")
        self.assertIn(repr(self.account_home), str(caught.exception))

    def test_the_command_after_the_separator_is_judged_through_env(self):
        command = self.launch(["/usr/bin/touch", str(self.trace)])
        with self.assertRaises(
                self.guard.AStandInStartedAProgramWithAHomeOutsideTheScratchRoot):
            subprocess.run(command[command.index("--") + 1:], check=False)
        self.assertFalse(self.trace.exists(), "the program ran")

    def test_the_launchers_program_with_no_home_is_refused(self):
        environment, program = written_environment_and_program(
            self.launch(["/usr/bin/touch", str(self.trace)]))
        del environment["HOME"]
        with self.assertRaises(
                self.guard.AStandInStartedAProgramWithAHomeOutsideTheScratchRoot):
            subprocess.run(program, env=environment, check=False)
        self.assertFalse(self.trace.exists(), "the program ran")

    def test_the_launchers_program_with_a_home_under_the_scratch_root_runs(self):
        environment, program = written_environment_and_program(
            self.launch(["/usr/bin/touch", str(self.trace)]))
        environment["HOME"] = str(self.root)
        done = subprocess.run(program, env=on_the_runs_own_bus(environment), check=False)
        self.assertEqual(done.returncode, 0)
        self.assertTrue(self.trace.exists())

    def test_a_start_that_is_no_launchs_program_is_not_judged(self):
        self.launch(["/usr/bin/touch", str(self.trace)])
        other = self.root / "another-program-ran"
        done = subprocess.run(["/usr/bin/touch", str(other)],
                              env={"PATH": "/usr/bin"}, check=False)
        self.assertEqual(done.returncode, 0)
        self.assertTrue(other.exists())

    def test_the_refusal_is_not_an_Exception(self):
        refusal = self.guard.AStandInStartedAProgramWithAHomeOutsideTheScratchRoot
        self.assertTrue(issubclass(refusal, BaseException))
        self.assertFalse(issubclass(refusal, Exception))


class TheHomeIsReadAsTheProgramGetsIt(unittest.TestCase):
    def setUp(self):
        self.guard = _the_live_conftest()

    def test_through_env(self):
        read = self.guard.home_a_start_runs_with
        self.assertEqual(read(["/usr/bin/env", "-i", "HOME=/a", "/usr/bin/true"],
                              {"HOME": "/b"}), "/a")
        self.assertEqual(read(["/usr/bin/env", "HOME=/a", "/usr/bin/true"],
                              {"HOME": "/b"}), "/a")
        self.assertIsNone(read(["/usr/bin/env", "-i", "/usr/bin/true"], {"HOME": "/b"}))
        self.assertIsNone(read(["/usr/bin/env", "-u", "HOME", "/usr/bin/true"],
                               {"HOME": "/b"}))
        self.assertEqual(read(["/usr/bin/env", "/usr/bin/true"], {"HOME": "/b"}), "/b")

    def test_without_env(self):
        read = self.guard.home_a_start_runs_with
        self.assertEqual(read(["/usr/bin/true"], {"HOME": "/c"}), "/c")
        self.assertIsNone(read(["/usr/bin/true"], {"PATH": "/usr/bin"}))
        self.assertEqual(read(["/usr/bin/true"]), os.environ.get("HOME"))

    def test_an_option_of_env_it_does_not_read_is_refused(self):
        with self.assertRaises(
                self.guard.AStandInStartedAProgramWithAHomeOutsideTheScratchRoot):
            self.guard.home_a_start_runs_with(
                ["/usr/bin/env", "-C", "/", "HOME=/a", "/usr/bin/true"], {})

    def test_the_scratch_root_is_compared_by_whole_components(self):
        under = self.guard.home_is_under_the_scratch_root
        root = self.guard.SCRATCH_ROOT
        self.assertTrue(under(root))
        self.assertTrue(under(os.path.join(root, "a-home")))
        self.assertFalse(under(root + "-beside-it"))
        self.assertFalse(under(""))
        self.assertFalse(under(None))


class TheCasesOwnEnvironmentIsJudged(unittest.TestCase):
    def test_the_call_boundary_refuses_account_state_by_case_name(self):
        guard = _the_live_conftest()
        item = _Item()
        item.nodeid = "a case whose state is the account's"
        account = Path(pwd.getpwuid(os.getuid()).pw_dir)
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(account / ".local/state")}):
            with self.assertRaises(guard.state_isolation.StateIsolationError) as caught:
                next(guard.pytest_runtest_call(item))
        self.assertIn(item.nodeid, str(caught.exception))
        self.assertIn("XDG_STATE_HOME", str(caught.exception))

    def test_a_private_state_passes_the_same_check(self):
        _the_live_conftest().state_isolation.assert_private_state("private control")

    def test_the_refusal_is_not_an_Exception(self):
        refusal = _the_live_conftest().state_isolation.StateIsolationError
        self.assertTrue(issubclass(refusal, BaseException))
        self.assertFalse(issubclass(refusal, Exception))

    def test_symlinks_and_descendants_of_account_state_are_refused(self):
        isolation = _the_live_conftest().state_isolation
        with tempfile.TemporaryDirectory() as directory:
            alias = Path(directory) / "state-alias"
            alias.symlink_to(isolation.ACCOUNT_HOME / ".local/state")
            self.assertFalse(isolation.base_is_private(str(alias / "intergen")))
            self.assertTrue(isolation.base_is_private(str(Path(directory) / "private")))
        self.assertFalse(isolation.base_is_private(None))
        self.assertFalse(isolation.base_is_private("relative/state"))
        self.assertFalse(isolation.base_is_private(str(isolation.ACCOUNT_HOME)))
