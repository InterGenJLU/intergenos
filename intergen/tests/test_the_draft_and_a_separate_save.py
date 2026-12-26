# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Keep the requested draft separate from the contents of a different file."""

from unittest import mock

import pytest

from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import MessageRole, ToolCall
from intergen.router import _write_to_path_arguments
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)


BOOK = "Write three questions for a book club"
BODY = "Who changed?\nWhat surprised you?\nHow should it end?"


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("boundary", [". ", "; ", "\n"])
def test_a_separate_save_needs_its_own_content(locked, boundary):
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, BODY, locked=locked)
    question = BOOK + boundary + "Save the shopping list to ~/list.txt."
    with (this_machine(router, route=True),
          mock.patch.object(router._tools, "execute") as execute,
          mock.patch.object(router._llm, "chat", wraps=router._llm.chat) as chat):
        result = router.route(question)
        execute.assert_not_called()
    assert router._conv.pending_action_offer is None
    assert result.text.startswith(BODY)
    assert "shopping list" in result.text and "nothing was saved" in result.text.lower()
    assert [m.content for m in chat.call_args.args[0] if m.role == MessageRole.USER][-1] == BOOK


def test_only_literal_words_are_the_files_content():
    literal = "Three questions. Save the shopping list"
    args = _write_to_path_arguments(f'Write "{literal}" to ~/list.txt')
    assert args == {"path": "~/list.txt", "content": literal}
    assert _write_to_path_arguments("Write version 3.5 to ~/version.txt")["content"] == "version 3.5"
    assert _write_to_path_arguments(BOOK + ". Save the shopping list to ~/list.txt") is None


def test_the_recipient_of_a_note_is_not_a_file():
    router = router_without_a_model(locked=False)
    body = "Dear club members, see you at the library."
    the_model_drafts(router, body, locked=False)
    call = ToolCall(name="write_file", arguments={"path": "~/club.txt", "content": body},
                    call_id="club", source_of_request=Provenance.USER_DIRECT)
    router._llm.stream_with_tools = mock.Mock(return_value=iter([call]))
    with this_machine(router, route=True), mock.patch.object(router._tools, "execute") as execute:
        result = router.route("Write a note to the 3.5 club")
        execute.assert_not_called()
    assert body in result.text and router._conv.pending_action_offer is None
