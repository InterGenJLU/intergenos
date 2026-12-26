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
    expected = None if reference == "the note" and "note" not in writing else (writing, name)
    assert _named_draft_save(f"{writing}{join}save {reference} to {name}.") == expected


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("writing,save", [
    (BOOK, ". Please save that"),
    (ALBUM, "; please save that"),
    (BOOK, "\nsave it"),
    (ALBUM, " then save the summary"),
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


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("request_text", [
    "Write three discussion questions for a neighborhood book club and save those questions as",
    "Make a moving-day checklist, then save that checklist in",
    "Write a shell script that prints a greeting. Save the script to",
    "Write a two-line poem about rain; put the draft into",
    "Create an agenda for our volunteer meeting, and then store it as",
    "Could you write a brief welcome message for new volunteers? When it is ready, save it to",
    "Compose a story about the ferry. Once it's done, keep this story under",
])
def test_the_save_can_repeat_the_drafts_noun(tmp_path, locked, request_text):
    name = tmp_path / "Ferry Times.md"
    name.write_text("previous draft")
    result, offer, store = exchange(f"{request_text} {name}.", locked, tmp_path)
    store.assert_not_called()
    assert name.read_text() == "previous draft"
    assert result.text.startswith(BODY) and str(name) in result.text
    assert offer and offer[1] == "write_file"
    assert offer[3] == {"path": str(name), "content": BODY}


@pytest.mark.parametrize("writing,second", [
    (BOOK, "store the question as"),
    (ALBUM, "write these summaries to"),
    ("Compose two stories about rain", "keep that story in"),
    ("Write a packing list for camp", "put the list into"),
    ("Create an itinerary for tomorrow", "save the file as"),
    ("Write a haiku about spring", "save this text to"),
])
def test_the_reference_can_change_number(writing, second):
    assert _named_draft_save(f"{writing}. Once it is done, {second} ~/day.md.") == (
        writing, "~/day.md")


@pytest.mark.parametrize("second", [
    "Store it in the fridge.", "Save the game.", "Put the script on hold.",
    "Write it to my boss.", "Save the club to ~/club.md.", "Keep those books in ~/books.md.",
    "When it is ready, do not save it to ~/book.md.", "Save those other questions to ~/old.md.",
])
def test_neither_a_topic_nor_an_unrelated_action_saves_the_draft(second):
    assert _named_draft_save(f"{BOOK}. {second}") is None


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("writing,join", [(BOOK, " and "), (ALBUM, ". ")])
def test_an_unrelated_note_needs_its_own_text(tmp_path, locked, writing, join):
    result, offer, _ = exchange(f"{writing}{join}save the note to ~/note.md.", locked, tmp_path)
    assert offer is None
    assert result.text.startswith(BODY)
    assert "the note" in result.text and "nothing was saved" in result.text.lower()


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("join", [", then ", "\n"])
def test_a_draft_without_permission_to_save_is_text_only(tmp_path, locked, join):
    question = f"{BOOK}{join}do not save it to ~/mine.md."
    result, offer, store = exchange(question, locked, tmp_path)
    store.assert_not_called()
    assert offer is None
    assert result.text == BODY


@pytest.mark.parametrize("locked", [True, False])
def test_storing_that_script_is_not_a_memory(tmp_path, locked):
    target = "~/script.md"
    result, offer, store = exchange(
        "Write a shell script that prints a greeting. When it is ready, "
        f"store that script as {target}.", locked, tmp_path)
    store.assert_not_called()
    assert result.text.startswith(BODY)
    assert offer and offer[3] == {"path": os.path.expanduser(target), "content": BODY}


@pytest.mark.parametrize("locked", [True, False])
def test_making_a_checklist_without_saving_returns_the_checklist(tmp_path, locked):
    result, offer, _ = exchange(
        "Make a moving-day checklist, then do not save it to ~/mine.md.", locked, tmp_path)
    assert offer is None
    assert result.text == BODY
