# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An account question joined to a reading of this machine is split on every
joining form ("and my", "and the", a comma, "&", "plus"), so each part reaches
its own reader."""
import pytest
from intergen.decomposer import _account_and_reading_parts
from intergen.tests.test_a_declined_foreign_object_is_answered_by_the_code import _Elsewhere

ACCOUNTS = ("what's my shell", "what's my uid", "what's my home directory", "what's my username",
            "what's my groups")
READINGS = ("my ip", "my ip address", "my hostname", "my kernel", "my uptime", "my disk space",
            "my memory", "the time", "the date", "the hostname", "the kernel version", "the uptime")


@pytest.mark.parametrize('account', ACCOUNTS)
@pytest.mark.parametrize('reading', READINGS)
def test_the_account_part_and_the_reading_part_are_both_asked(account, reading):
    parts = _account_and_reading_parts(f"{account} and {reading}?")
    assert parts is not None and len(parts) == 2, parts


@pytest.mark.parametrize('join', (", ", ", and ", " & ", " plus "))
def test_every_joining_form_splits(join):
    parts = _account_and_reading_parts(f"what's my shell{join}the hostname?")
    assert parts is not None and len(parts) == 2, parts


def test_both_readers_answer_the_compound():
    case = _Elsewhere()
    case._asked_once("what's my shell and the kernel version?")
    commands = [d[1].get("command", d[0]) for d in case.dispatched]
    assert any(c.startswith(("grep ^", "id ")) for c in commands), commands
    assert any(c.startswith("uname") for c in commands), commands
