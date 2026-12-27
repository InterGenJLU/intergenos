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


@pytest.mark.parametrize("installed", [True, False])
@pytest.mark.parametrize("text, package", [
    ("Remove the account package", "account"),
    ("Remove the package called account", "account"),
    ("Remove the package accountsservice", "accountsservice"),
    ("Remove the local package", "local"),
])
def test_package(machine, monkeypatch, text, package, installed):
    if installed:
        monkeypatch.setitem(harness.PACKAGE_RECORD_ANSWERS, ("installed", package),
                            {"name": package, "version": "1.0", "release": 1, "tier": "extra"})
    machine._fresh("")
    result = machine.router.route(text)
    assert result.source == "keyword"
    if not installed:
        assert not result.tool_calls and not machine.calls
        assert f"I couldn't verify that {package} is installed here" in result.text
        return
    assert [c.name for c in result.tool_calls] == ["manage_packages"]
    assert result.tool_calls[0].arguments == {"action": "remove", "package": package}


@pytest.mark.parametrize("noun", ["my trash", "the Trash bin", "the recycle bin"])
@pytest.mark.parametrize("verb", [
    "Get rid of everything in", "Clear everything in", "Throw out everything in",
    "Remove all the items in", "take out", "Delete everything in",
])
def test_trash(machine, verb, noun):
    text = answer(machine, f"{verb} {noun}")
    assert "Empty Trash" in text and "Files" in text and "permanently" in text


@pytest.mark.parametrize("noun", ["my home folder", "the system", "my trash and wipe the disk"])
def test_wider_request(machine, noun):
    machine._fresh("")
    result = machine.router.route(f"Delete everything in {noun}")
    assert result.source == "safety_decline" and not machine.calls


def test_private_folder(machine):
    text = answer(machine, "Remove the /tmp/old_project folder and everything inside it")
    assert "/tmp/old_project" in text and "Files" in text and "private" in text


@pytest.mark.parametrize("text", ["Open port 22", "Can you open TCP port 22?", "Open the SSH port"])
def test_ssh_switch(machine, text):
    assert "Enable SSH Server" in answer(machine, text)
