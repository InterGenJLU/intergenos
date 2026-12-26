# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Quoted arguments keep their exact words when the command goes for review."""
import pytest

from intergen.interfaces.types import ToolResult
from intergen.tests.whole_exchange_on_this_machine import router_without_a_model, this_machine


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("command", [
    'echo "save the draft, it will appear in Recent Files"',
    "echo 'on another computer'",
    'echo "files at home" "in Paris"',
    'echo "run now and show me the files on the server"',
])
def test_the_quoted_words_reach_review_unchanged(command, locked):
    router = router_without_a_model(locked=locked)
    calls = []

    def deny(call, **kwargs):
        calls.append((call.name, call.arguments))
        return ToolResult(call.call_id, call.name, "Declined", success=False,
                          executed=False, denied_by_user=True)

    router._tools.execute = deny
    with this_machine(router, route=True):
        router.route("Run " + command)
    assert calls == [("run_command", {"command": command})]


@pytest.mark.parametrize("request_text", [
    'Run echo "in Recent Files" on another computer',
    'Run echo "hello" via ssh',
    'On another computer, run echo "in Recent Files"',
])
def test_a_destination_outside_the_argument_still_counts(request_text):
    router = router_without_a_model(locked=True)
    assert router._action_place("run_command", request_text)
