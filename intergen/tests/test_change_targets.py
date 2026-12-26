# SPDX-License-Identifier: GPL-3.0-or-later
"""A change names its object before any reading or package lookup."""

import pytest

from intergen.tests.test_requested_changes import machine
from intergen.tests.routing_suite import harness


@pytest.fixture(autouse=True)
def named_packages(monkeypatch):
    for name in ("account", "accountsservice", "local", "user", "/tmp/old_project"):
        monkeypatch.setitem(harness.PACKAGE_INDEX_ANSWERS, name, False)
        monkeypatch.setitem(harness.PACKAGE_RECORD_ANSWERS, ("installed", name), None)


def answer(machine, text):
    machine._fresh("")
    result = machine.router.route(text)
    assert not result.tool_calls and not machine.calls and not machine.model_calls["n"]
    return result.text


@pytest.mark.parametrize("noun", ["local account", "user account", "local user", "account", "local user account"])
@pytest.mark.parametrize("verb", ["Can you remove the", "Delete the", "Please remove"])
def test_remove_user(machine, noun, verb):
    text = answer(machine, f"{verb} {noun} tempguest?")
    assert "Settings" in text and "Users" in text and "Remove User" in text


@pytest.mark.parametrize("text", [
    "Remove the account package", "Remove the package called account",
    "Remove the package accountsservice", "Remove the local package",
])
def test_package(machine, text):
    machine._fresh("")
    result = machine.router.route(text)
    assert result.source == "keyword"
    assert [c.name for c in result.tool_calls] == ["manage_packages"]
    assert result.tool_calls[0].arguments["package"] == (
        "accountsservice" if "accountsservice" in text else "local" if "local" in text else "account")
