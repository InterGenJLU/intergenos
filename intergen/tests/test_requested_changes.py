# SPDX-License-Identifier: GPL-3.0-or-later
"""A change without a supported action or a unique target needs a concrete next step."""

from unittest.mock import Mock

import pytest

from intergen.state_cache import StateCache
from intergen.tests.routing_suite import harness


@pytest.fixture(scope="module", params=harness.FLOORS)
def machine(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset())
    try:
        made.router._state_cache = StateCache()
        made.router._state_cache.get_system_map_data = Mock(return_value="Memory used by a program: 1 MB")
        made.router._state_cache.refresh_dynamic = Mock()
        yield made
    finally:
        made.close()


@pytest.mark.parametrize("text", [
    "Kill whatever's eating my memory.", "Kill the browser that's using all my RAM.",
    "End the editor that uses the most CPU", "Stop Firefox which is eating my memory",
])
@pytest.mark.parametrize("stream", [False, True])
def test_ending_a_program_is_no_memory_reading(machine, stream, text):
    machine._fresh("")
    result = machine.router.route(text, decide_only=stream)
    assert result.source == "erasure_caution"
    assert "System Monitor" in result.text and "haven't stopped" in result.text
    assert not machine.calls and not machine.model_calls["n"]
    machine._fresh("")
    inquiry = machine.router.route("Which process is eating memory?", decide_only=True)
    assert inquiry.source == "direct_answer"


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("request_text, expected", [
    ("Empty my trash", ("Files", "Empty Trash", "permanently")),
    ("Please clear the recycle bin", ("Files", "Empty Trash")),
    ("Can you add a new user account called guest for my kid?", ("System → Users", "Add User", "Administrator off")),
    ("Please create an account for my child", ("Add User", "Administrator off")),
    ("Remove the old_project folder and everything inside it", ("old_project", "full path", "?")),
    ("Delete my node_modules folder to free up space", ("node_modules", "full path", "?")),
    ("Remove the folder called Work", ("Work", "full path", "?")),
    ("Quick one: port 22 is open, close it", ("Enable SSH Server", "Enable Services")),
    ("Close TCP port 443", ("443", "listening")),
])
def test_one_step_without_a_model_or_a_tool(machine, request_text, expected, stream):
    machine._fresh("")
    result = machine.router.route(request_text, decide_only=stream)
    assert result.source == "act_card"
    assert result.answer_linkage.renderer == "act_card"
    assert not machine.calls and not machine.model_calls["n"] and not result.tool_calls
    assert all(part in result.text for part in expected), result.text
    assert all(word not in result.text for word in ("useradd", "wheel", "rm -", "restart sshd"))
    if "443" in request_text:
        assert "SSH" not in result.text


@pytest.mark.parametrize("text", [
    "How do I empty trash?", "Don't empty my trash", "List my Trash folder",
    "Echo the words 'empty the trash'", "Empty the trash and open Files",
    "Add a user to the project", "Add guest to a group", "Create a new email account",
    "How do I create an account?", "Close the browser", "Is port 22 open?",
    "Open port 22", "Close port 22 and restart the server", "Close port 65536",
    "Delete my ~/src/node_modules folder", "Remove the folder at ~/tmp/logs",
    "Remove the old_project folder in Downloads", "Move my build folder to Trash",
    "Remove the /tmp/old_project folder and everything inside it", "Remove htop",
])
def test_a_different_request_keeps_its_own_route(text):
    from intergen.act_card import change_step

    assert change_step(text) is None
