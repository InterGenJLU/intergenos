# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Only a requested, screened draft should reach the save offer."""

import os
from unittest import mock

import pytest

from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import MessageRole, ToolCall, ToolResult
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)

BODY = "Low tide at dawn.\nTwo gulls walk where the boats were."
PATH = "~/Documents/Harbor.txt"
WRITE = "Write a short poem about the harbor"
QUESTION = f"{WRITE} and save it to {PATH}"


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("writing, draft", [
    (WRITE, BODY),
    ("Write a Python script that counts .jpg files", "```python\nprint('Counting photos')\n```"),
    ("Draft a release announcement for version 2.1", BODY),
    ("Write a greeting for a friend", "I can't wait to see you!"),
])
def test_the_person_sees_the_draft_and_its_destination(locked, writing, draft):
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, draft, locked=locked)
    question = f"{writing} and save it to {PATH}"
    with this_machine(router, route=True), mock.patch.object(router._tools, "execute") as execute:
        result = router.route(question)
        execute.assert_not_called()
    path = os.path.expanduser(PATH)
    assert draft in result.text
    assert path in result.text
    offer = router._conv.pending_action_offer
    assert offer[1] == "write_file"
    assert offer[3] == {"path": path, "content": draft}


def test_a_writer_without_tools_only_has_to_supply_the_text():
    router = router_without_a_model(locked=True)
    the_model_drafts(router, BODY, locked=True)
    with this_machine(router, route=True), mock.patch.object(router._llm, "chat", wraps=router._llm.chat) as chat:
        router.route(QUESTION)
    messages = chat.call_args.args[0]
    assert [m.content for m in messages if m.role == MessageRole.USER][-1] == WRITE
    assert router._conv.pending_action_offer[3]["path"] == os.path.expanduser(PATH)


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("question, draft", [
    (WRITE, BODY),
    (QUESTION, "I'm sorry, but I can't assist with that request."),
    (QUESTION, "I cannot help with this request. " * 5),
])
def test_no_save_for_an_unrequested_file_or_a_refusal(locked, question, draft):
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, draft, locked=locked)
    with this_machine(router, route=True), mock.patch.object(router._tools, "execute") as execute:
        router.route(question)
        execute.assert_not_called()
    assert router._conv.pending_action_offer is None


def test_a_model_write_never_gets_a_second_offer():
    router = router_without_a_model(locked=False)
    call = ToolCall(name="write_file", arguments={"path": os.path.expanduser(PATH), "content": BODY},
                    call_id="save", source_of_request=Provenance.USER_DIRECT)
    router._llm.stream_with_tools.side_effect = lambda *a, **kw: iter([call])
    denied = ToolResult(name=call.name, call_id=call.call_id, content="Declined", success=False,
                        executed=False)
    with this_machine(router, route=True), mock.patch.object(router._tools, "execute", return_value=denied) as execute:
        router.route(QUESTION)
        execute.assert_called_once()
    assert router._conv.pending_action_offer is None
