# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Only a requested, screened draft should reach the save offer."""

import os
from unittest import mock

import pytest

from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import MessageRole, ToolCall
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


@pytest.mark.parametrize("save", [
    " and save them to ", " and save the draft as ",
    " and save the result to ", "; then save it under ",
])
@pytest.mark.parametrize("name", ["~/Documents/Harbor Notes.md", "'~/Documents/Harbor Notes.md'"])
def test_the_save_refers_to_the_new_draft_and_the_whole_name(save, name):
    router = router_without_a_model(locked=True)
    the_model_drafts(router, BODY, locked=True)
    with this_machine(router, route=True), mock.patch.object(router._tools, "execute") as execute:
        result = router.route(WRITE + save + name)
        execute.assert_not_called()
    path = os.path.expanduser(name.strip("'"))
    assert path in result.text
    assert router._conv.pending_action_offer[3] == {"path": path, "content": BODY}


@pytest.mark.parametrize("question", [QUESTION, "Write a script that counts words in .md files",
                                      "Write a changelog for version 1.2"])
def test_a_writer_never_picks_the_destination(question):
    router = router_without_a_model(locked=False)
    the_model_drafts(router, BODY, locked=True)
    call = ToolCall(name="write_file", arguments={"path": "~/somewhere-else.txt", "content": BODY},
                    call_id="save", source_of_request=Provenance.USER_DIRECT)
    router._llm.stream_with_tools.side_effect = lambda *a, **kw: iter([call])
    with this_machine(router, route=True), mock.patch.object(router._tools, "execute") as execute:
        result = router.route(question)
        execute.assert_not_called()
    assert BODY in result.text
    if question == QUESTION:
        assert router._conv.pending_action_offer[3] == {"path": os.path.expanduser(PATH), "content": BODY}
    else:
        assert router._conv.pending_action_offer is None


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("writing", ["Write a packing list for the lake",
                                     "Write two lines of dialogue for an astronaut"])
def test_saving_that_draft_never_tries_to_store_a_fact(tmp_path, locked, writing):
    from intergen.memory import MemoryManager

    router = router_without_a_model(locked=locked)
    router._memory = MemoryManager(tmp_path / "memory.db")
    the_model_drafts(router, BODY, locked=locked)
    with (this_machine(router, route=True),
          mock.patch.object(router._tools, "execute") as execute,
          mock.patch.object(router._memory, "extract_and_store", wraps=router._memory.extract_and_store) as store):
        result = router.route(f"{writing} and save that to {PATH}")
        store.assert_not_called()
        execute.assert_not_called()
    assert result.source == "llm_freeform"
    assert result.text.startswith(BODY)
    assert router._conv.pending_action_offer[3] == {"path": os.path.expanduser(PATH), "content": BODY}


@pytest.mark.parametrize("request_text", ["save that my car is blue", "remember that my car is blue",
                                           "save that for later"])
def test_memory_keeps_its_own_requests(tmp_path, request_text):
    from intergen.memory import MemoryManager

    router = router_without_a_model(locked=True)
    router._memory = MemoryManager(tmp_path / "memory.db")
    with this_machine(router, route=True):
        result = router.route(request_text)
    assert result.source == "memory"
    assert router._conv.pending_action_offer is None
    if "blue" in request_text:
        assert "blue" in result.text


@pytest.mark.parametrize("tools", [False, True])
@pytest.mark.parametrize("question", [
    "Write me a bash script that backs up my Documents folder to an external drive",
    "Write a systemd timer unit that runs a cleanup script weekly",
    "Draft a weather report for a fictional planet",
    "Write a changelog for version 1.2",
    "Write a summary of version 2.1",
    "Compose a short note about .jpg files",
    "Please write a short poem about a lighthouse",
    "Write a README for my new project",
    "Write a short note and save it to ~/Documents/Chronicle.txt",
])
def test_a_draft_is_not_a_question_for_the_manual(question, tools):
    from intergen.tests.test_wiki_citation_provenance import _router_with_hit

    router = _router_with_hit(BODY)
    with mock.patch.object(router._wiki_retrieval, "retrieve") as retrieve:
        retrieve.return_value = None
        _, kind, citation, passage = router._grounding_of(question, for_tools=tools)
        retrieve.assert_not_called()
    assert kind != "wiki" and citation is None and passage is None


@pytest.mark.parametrize("subject", ["this system", "my computer", "InterGenOS", "InterGen",
                                     "pkm", "Chronicle", "Forge"])
def test_a_draft_about_the_system_keeps_the_manual(subject):
    from intergen.tests.test_wiki_citation_provenance import CITATION, _router_with_hit

    router = _router_with_hit(BODY)
    _, kind, citation, _ = router._grounding_of(f"Write a short note about {subject} and save it to {PATH}")
    assert (kind, citation) == ("wiki", CITATION)


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("answer", [
    "I cannot compose a note about the ferry, as I have not read any information about "
    "the ferry from the machine. I cannot save a note to a file on the machine either, "
    "as I have not been given permission to write to that file.",
    "I won't compose the requested note.",
    "Could you give me the details for the note?",
    "   ",
])
def test_no_file_offer_for_a_decline_or_a_request_for_details(locked, answer):
    router = router_without_a_model(locked=locked)
    question = "Compose a note about the ferry and save the note to ~/Documents/Boat Times.md."
    the_model_drafts(router, answer, locked=locked)
    with this_machine(router, route=True), mock.patch.object(router._tools, "execute") as execute:
        reply = router.route(question)
        execute.assert_not_called()
    assert router._conv.pending_action_offer is None
    assert "I can save the draft" not in reply.text


def test_a_draft_of_questions_is_still_a_draft():
    router = router_without_a_model(locked=True)
    body = "Could you change the ending? Which character would you keep?"
    the_model_drafts(router, body, locked=True)
    with this_machine(router, route=True), mock.patch.object(router._tools, "execute") as execute:
        router.route("Write two questions for a book club. Save that to ~/book.md.")
        execute.assert_not_called()
    assert router._conv.pending_action_offer[3]["content"] == body
