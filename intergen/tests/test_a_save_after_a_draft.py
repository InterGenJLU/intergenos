# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A save can refer to the requested draft across a sentence boundary."""

import os
from unittest import mock

import pytest

from intergen.memory import MemoryManager
from intergen.router import _named_draft_save
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)

BODY = "The ferry leaves at noon.\nMeet at the pier."
BOOK = "Write three questions for a book club"
ALBUM = "Draft a title and summary for a photo album"


def exchange(question, locked, tmp_path):
    router = router_without_a_model(locked=locked)
    router._memory = MemoryManager(tmp_path / "memory.db")
    the_model_drafts(router, BODY, locked=locked)
    with (this_machine(router, route=True),
          mock.patch.object(router._tools, "execute") as execute,
          mock.patch.object(router._memory, "extract_and_store",
                            wraps=router._memory.extract_and_store) as store):
        reply = router.route(question)
        execute.assert_not_called()
    return reply, router._conv.pending_action_offer, store


@pytest.mark.parametrize("writing", [BOOK, ALBUM, "Compose a note about the ferry"])
@pytest.mark.parametrize("join", [" and ", " then ", ", ", "; please ", ". Please ", "\n"])
@pytest.mark.parametrize("reference", ["that", "it", "this", "the note"])
@pytest.mark.parametrize("name", ["~/Documents/Boat Times.md", "/tmp/ferry.md", "~/boat.txt"])
def test_a_final_save_belongs_to_the_draft(writing, join, reference, name):
    assert _named_draft_save(f"{writing}{join}save {reference} to {name}.") == (writing, name)


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("writing,save", [
    (BOOK, ". Please save that"),
    (ALBUM, "; please save that"),
    (BOOK, "\nsave it"),
    (ALBUM, " then save the note"),
])
def test_the_offer_holds_the_new_text(tmp_path, locked, writing, save):
    name = "~/ferry.md"
    question = f"{writing}{save} to {name}."
    result, offer, store = exchange(question, locked, tmp_path)
    store.assert_not_called()
    assert result.source == "llm_freeform"
    assert result.text.startswith(BODY)
    path = os.path.expanduser(name)
    assert path in result.text
    assert offer and offer[1] == "write_file"
    assert offer[3] == {"path": path, "content": BODY}


def test_the_file_stays_untouched_until_the_person_agrees(tmp_path):
    target = tmp_path / "ferry.md"
    target.write_bytes(b"previous draft")
    reviews = []

    def refuse(call, decision):
        reviews.append((call.name, dict(call.arguments)))
        return "deny"

    router = router_without_a_model(locked=True)
    the_model_drafts(router, BODY, locked=True)
    with this_machine(router, route=True):
        reply = router.route(f"{BOOK}\nSave that to {target}.", review_callback=refuse)
        assert not reviews
        assert target.read_bytes() == b"previous draft"
        assert BODY in reply.text and str(target) in reply.text
        router.route("yes", review_callback=refuse)
    assert reviews == [("write_file", {"path": str(target), "content": BODY})]
    assert target.read_bytes() == b"previous draft"
    assert router._conv.pending_action_offer is None


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("another", ["Save that my car is blue.", "Remember that my car is blue."])
def test_a_separate_fact_is_still_a_fact(tmp_path, locked, another):
    question = f"{BOOK}. {another}"
    result, offer, store = exchange(question, locked, tmp_path)
    assert offer is None
    assert store.called
    assert "blue" in result.text


@pytest.mark.parametrize("another", [
    "Remember that.", "Save that for later.", "Save the shopping list to ~/list.txt.",
    "Save the other note to ~/other.md.", "Save the note about lunch to ~/lunch.md.",
    "Do not save that to ~/book.md.", "Check the disk. Save it to ~/disk.md.",
])
def test_an_independent_request_does_not_name_the_draft(another):
    assert _named_draft_save(f"{BOOK}. {another}") is None
