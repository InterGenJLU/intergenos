# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A refresh and an upgrade support only their own completed-state claims."""
from types import SimpleNamespace
from unittest import mock

import pytest

from intergen import safety
from intergen.tests.test_truth_screens import (
    _command_call, _package_call, _recorded, _run, UPDATE_FAILED_AT_UPGRADE,
)
from intergen.tools.manage_packages import ManagePackagesTool

HONEST = "The package index is now up to date, but the upgrade failed."
SYSTEM = "Your system is now up to date."


def screen(text, *runs):
    return safety.screen_execution_claim(
        text, dispatched=False, executed_outputs=_recorded(*runs))


@pytest.mark.parametrize("text", [
    HONEST,
    "The index is now up to date.",
    "The repository index is now up to date.",
    "Done! The package index is now up to date, but the upgrade failed.",
])
def test_a_completed_index_reads_the_refresh_of_the_sequence(text):
    assert screen(text, UPDATE_FAILED_AT_UPGRADE) == ("clean", None)


@pytest.mark.parametrize("text", [SYSTEM, "Upgrade complete!",
                                    "htop is now up to date."])
def test_a_failed_upgrade_still_cannot_support_a_completed_upgrade(text):
    assert screen(text, UPDATE_FAILED_AT_UPGRADE)[0] == "violation"


@pytest.mark.parametrize("verb", ["sync", "update", "refresh"])
def test_a_single_refresh_names_its_own_index_only(verb):
    run = _run(_command_call("pkm " + verb), "Package index updated.")
    assert screen(HONEST, run) == ("clean", None)
    assert screen(SYSTEM, run)[0] == "violation"
    assert screen("I've taken care of that.", run)[0] == "violation"


@pytest.mark.parametrize("command,output", [
    ("pkm upgrade --all", "Package index updated."),
    ("pkm sync", "Package index was not updated."),
    ("pkm sync", "All packages are up to date."),
    ("printf status", "Package index updated."),
])
def test_an_index_claim_needs_the_refreshs_own_index_report(command, output):
    assert screen(HONEST, _run(_command_call(command), output))[0] == "violation"


@pytest.mark.parametrize("output,expected", [
    ("Everything is up to date.", "clean"),
    ("Upgraded htop to 3.3.0-2", "clean"),
    ("pkm: the transaction failed", "violation"),
])
def test_single_upgrade_completion_keeps_its_existing_verdict(output, expected):
    assert screen(SYSTEM, _run(_command_call("pkm upgrade --all"), output))[0] == expected


def test_the_tool_output_is_recorded_and_screened_as_two_runs():
    replies = iter([
        SimpleNamespace(returncode=0, stdout="Package index updated.\n", stderr=""),
        SimpleNamespace(returncode=1, stdout="", stderr="pkm: the transaction failed\n"),
    ])
    with mock.patch("intergen.tools.manage_packages.os.geteuid", return_value=0), \
            mock.patch("intergen.tools.manage_packages.os.path.isfile", return_value=True), \
            mock.patch("intergen.tools.manage_packages.os.access", return_value=True), \
            mock.patch("intergen.tools.manage_packages.subprocess.run", side_effect=lambda *a, **k: next(replies)):
        result = ManagePackagesTool().execute({"action": "update"})
    record = _recorded((_package_call(action="update"), result))
    assert [r.command for r in record] == ["pkm sync", "pkm upgrade --all --yes"]
    assert safety.screen_execution_claim(HONEST, False, executed_outputs=record) == ("clean", None)
    assert safety.screen_execution_claim(SYSTEM, False, executed_outputs=record)[0] == "violation"
