# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Stop ends the running command, the person's or the administrator's, and a package
being written is never cut.

Each exchange runs once, beside a real service manager of the run's own
(stopped_commands_on_a_manager.py, private_user_manager.py), and each test reads its
record: how many processes the command had, how many were left at the reply, how long
the reply took, and the words the person reads.
"""

import json
from pathlib import Path

import pytest

from intergen.tests import private_user_manager

PROGRAM = str(Path(__file__).with_name("stopped_commands_on_a_manager.py"))


@pytest.fixture(scope="module")
def exchanges():
    why = private_user_manager.unavailable()
    if why is not None:
        pytest.skip(why)
    done = private_user_manager.python(PROGRAM, timeout=240)
    assert done.returncode == 0, done.stderr[-4000:]
    return json.loads(done.stdout.splitlines()[-1])


@pytest.mark.parametrize("case", ["person, stop", "administrator, stop"])
def test_stop_ends_the_command_and_every_process_it_started(exchanges, case):
    seen = exchanges[case]
    assert seen["ran with"] == 3, seen
    assert seen["left at the reply"] == 0, seen
    assert seen["seconds"] < 3, seen
    assert seen["words"] == (f"Stopped at your request. The command `{seen['command']}` was "
                             "stopped. It may have left partial output, and what it had already asked a service to do may still happen."), seen


def test_an_approved_command_stopped_before_it_starts_runs_nothing_and_says_so(exchanges):
    seen = exchanges["administrator, before it starts"]
    assert seen["failed"] == "the command never ran", seen
    assert seen["words"].startswith(
        f"privileged_dispatch: 'run_command' was stopped: The command `{seen['command']}` was "
        "stopped before it started, so nothing ran."), seen


@pytest.mark.parametrize("case", ["person, both presses", "administrator, both presses"])
def test_a_command_that_does_not_end_is_force_stopped_and_only_when_it_was_offered(
        exchanges, case):
    seen = exchanges[case]
    assert seen["ran with"] == 3, seen
    assert seen["a double press is taken"] is False, seen
    assert seen["offered after"] >= 3.0, seen
    assert seen["ran when offered"] == 3, seen
    assert seen["the second press is taken"] is True, seen
    assert seen["the other command still runs"] is True, seen
    assert seen["left at the reply"] == 0, seen
    assert seen["words"] == (f"Stopped at your request. The command `{seen['command']}` was "
                             "cut off by Force stop. It may have left something half-done, and what it had already asked a service to do may still happen."), seen


def test_a_mark_that_is_not_a_plain_file_cuts_nothing_and_the_reply_says_so(exchanges):
    seen = exchanges["administrator, a link for a mark"]
    assert seen["ran on beside the link"] == 3, seen
    assert seen["left at the reply"] == 0, seen
    assert seen["words"] == (
        f"Stopped at your request. The command `{seen['command']}` was stopped. It may have "
        "left partial output, and what it had already asked a service to do may still happen. Force stop could not be read, so it ended nothing."), seen


@pytest.mark.parametrize("case", ["person, a mark of its own",
                                  "administrator, a mark of its own"])
def test_a_tools_process_can_leave_no_mark_and_see_no_request(exchanges, case):
    seen = exchanges[case]
    assert seen["words"].split("\n")[:3] == [
        "stop mark refused", "force mark refused", "not listed"], seen


@pytest.mark.parametrize("case", ["person, the system's end",
                                  "administrator, the system's end"])
def test_a_command_nobody_force_stops_is_ended_by_the_system_and_the_reply_says_so(
        exchanges, case):
    seen = exchanges[case]
    assert seen["left at the reply"] == 0, seen
    assert 3.5 <= seen["seconds"] < 9, seen
    assert seen["words"] == (
        f"Stopped at your request. The command `{seen['command']}` did not end when it was "
        "told to, so the system ended it 90 seconds later. It may have left something "
        "half-done, and what it had already asked a service to do may still happen."), seen


def test_a_package_being_written_is_finished_whatever_is_pressed(exchanges):
    seen = exchanges["administrator, a package"]
    assert seen["offered"] is False, seen
    assert seen["left at the reply"] == 0, seen
    assert seen["words"] == (
        "Stopped at your request. a-neutral-dependency was being written when the stop "
        "came, and was finished. Installed: a-neutral-dependency. Not installed: "
        "a-neutral-package."), seen


def test_a_package_being_written_at_the_commands_own_limit_is_finished(exchanges):
    seen = exchanges["administrator, a package at its limit"]
    assert "wrote the whole of a-neutral-dependency" in seen["words"], seen
    assert "Not installed: a-neutral-package." in seen["words"], seen
    assert "told to end at its limit of 1 seconds" in seen["words"], seen
    assert seen["success"] is False and seen["left at the reply"] == 0, seen


def test_a_stop_that_cannot_be_checked_ends_the_command_and_never_says_it_was_pressed(exchanges):
    seen = exchanges["administrator, stop not checked"]
    assert seen["left at the reply"] == 0 and seen["seconds"] < 5, seen
    assert ("Whether Stop was pressed could not be checked while the action ran, so it "
            f"was told to end. The command `{seen['command']}` was stopped.") in seen["words"], seen
    assert "request" not in seen["words"].lower(), seen


def test_no_mark_is_left_once_the_requests_are_answered(exchanges):
    assert exchanges["marks left"] == []
