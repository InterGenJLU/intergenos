# SPDX-License-Identifier: GPL-3.0-or-later
"""A service list stays a reading when followed by another request."""
from itertools import product
from unittest.mock import patch

import pytest

from intergen.interfaces.types import ToolResult
from intergen.readings import unit
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)


def listing(*names):
    return {"status": "ok", "errors": [], "readings": [
        dict(name=name, load_state="loaded", active_state=active, sub_state=sub)
        for name, active, sub in [
            ("host.device", "active", "plugged"), ("aux.mount", "failed", "failed"),
            ("retiredjob.service", "active", "exited"), ("oldjob.service", "inactive", "dead"),
            ("listen.socket", "active", "running"),
            *((name + ".service", "active", "running") for name in names),
        ]
    ]}


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("question, other", [
    ("list my running services and what year was Linux created", "1991"),
    ("check what services are running and restart the one that's stopped", "Which service"),
])
def test_only_the_running_services_are_named(locked, question, other):
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, "Linux was created in 1991.", locked=locked)
    unfiltered = ToolResult(call_id="list", name="manage_services", content="476 active units.")
    with (this_machine(router, route=True),
          patch.object(unit, "listed", return_value=listing("first", "second")) as read,
          patch.object(router._tools, "execute", return_value=unfiltered) as execute):
        reply = router.route(question)
    assert reply.source == "decomposed"
    read.assert_called_once_with("/")
    execute.assert_not_called()
    assert "first, second" in reply.text and other in reply.text
    assert all(word not in reply.text for word in ("host.device", "aux.mount", "retiredjob", "oldjob", "listen"))
    assert router._conv.pending_action_offer is None


@pytest.mark.parametrize("locked", [True, False])
def test_reread_and_distinguish_an_empty_list_from_a_failed_read(locked):
    router = router_without_a_model(locked=locked)
    with patch.object(unit, "listed", side_effect=[
        listing("one"), listing(),
        {"status": "unavailable", "errors": [{"error": "unavailable"}], "readings": []},
    ]) as read:
        def ask():
            return router._try_system_reading("list my running services", 0, record=False).text

        assert "one" in ask()
        assert "No system services are running" in ask()
        assert "couldn't" in ask()
        assert read.call_count == 3


def test_a_list_question_and_its_other_machine_twin():
    from intergen.class_routes import services

    for lead, ask, who, noun, when in product(
        ("", "Please ", "Could you ", "Can you please "),
        ("list {}running {}", "show me {}running {}", "tell me which {}{} are running",
         "check what {}{} are running", "show which {}{} are currently running"),
        ("", "my ", "the "), ("services", "daemons"), ("", " right now?"),
    ):
        text = lead + ask.format(who, noun)
        assert services.asks_for_running(text + when)
        assert not services.asks_for_running(text + " on my other computer" + when)


def test_a_named_service_or_a_change_is_not_a_listing():
    from intergen.class_routes import services

    for question in (
        "Is cups running?", "how do I list running services?", "what services failed?",
        "show me running apps", "restart all running services", "show the status of sshd",
        "which services are enabled?", "search for running services", "what are services?",
        "list my running services and restart cups", "I have services running",
    ):
        assert not services.asks_for_running(question)


def test_a_request_for_no_tools_does_not_read_units():
    router = router_without_a_model(locked=True)
    router._turn_forbids_tools = True
    with patch.object(unit, "listed") as read:
        assert router._try_system_reading("list running services", 0, record=False) is None
    read.assert_not_called()
