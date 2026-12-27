# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""One writing request can specify both the text and its destination."""
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import pytest

from intergen.interfaces.types import MessageRole
from intergen.llm import WordsRequest, question_index
from intergen.router import _named_draft_save
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)


REQUESTS = [
    ("write a grocery list with milk, eggs and bread and save it on my desktop",
     "write a grocery list with milk, eggs and bread", "Desktop/draft.txt", "Milk\nEggs\nBread"),
    ("make a to-do list for moving house and save it in my documents",
     "make a to-do list for moving house", "Documents/draft.txt", "Book movers.\nPack boxes."),
    ("create a file on my desktop called ideas.txt with three business ideas",
     "write three business ideas", "Desktop/ideas.txt", "1. Bakery\n2. Bookshop\n3. Florist"),
    ("write down these three things on my desktop: call mom, buy milk, pay rent",
     "write down these three things: call mom, buy milk, pay rent", "Desktop/draft.txt",
     "Call mom\nBuy milk\nPay rent"),
    ("make me a shopping list: eggs, bread, coffee. put it on the desktop",
     "make me a shopping list: eggs, bread, coffee", "Desktop/draft.txt", "Eggs\nBread\nCoffee"),
    ("save a file with the word hello in it to my documents",
     "write only the word hello", "Documents/draft.txt", "hello"),
    ("write a cover letter for a cashier job and put it in my Documents folder",
     "write a cover letter for a cashier job", "Documents/draft.txt",
     "Dear Hiring Manager,\nI would like to apply for the cashier position."),
]


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("request_text, writing, relative, draft", REQUESTS)
def test_only_the_writing_goes_to_the_model(locked, request_text, writing, relative, draft,
                                            monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    path = tmp_path / relative
    path.parent.mkdir()
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, draft, locked=locked)
    with this_machine(router, route=True), mock.patch.object(
            router._llm, "chat", wraps=router._llm.chat) as chat, mock.patch.object(
            router._tools, "execute") as execute:
        answer = router.route(request_text)
        execute.assert_not_called()
    assert chat.called, (answer.source, answer.text)
    for call in chat.call_args_list:
        messages = call.args[0]
        assert [m.content for m in messages if m.role == MessageRole.USER][-1].casefold() == writing
    assert draft in answer.text and str(path) in answer.text
    offer = router._conv.pending_action_offer
    assert offer[1] == "write_file" and offer[3]["content"] == draft
    assert offer[3]["path"] == str(path)
    assert not path.exists()


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("question, draft", [
    (REQUESTS[0][0], "milk eggs bread"),
    (REQUESTS[5][0], "hello"),
    ("Write down these things in my Documents: tea, coffee, flour", "tea, coffee, flour"),
    ("Save a file with the word greetings in it on my desktop", "greetings"),
])
def test_a_short_file_body_reaches_the_offer(locked, question, draft, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, draft, locked=locked)
    reply = router._llm.chat

    def screened(messages):
        result = reply(messages)
        router._llm._run_semantic_health(result.text, messages)
        result.semantic_flags = list(router._llm._last_semantic_flags)
        return result

    with this_machine(router, route=True), mock.patch.object(
            router._llm, "chat", side_effect=screened) as chat:
        answer = router.route(question)
    assert draft in answer.text, answer.text
    assert router._conv.pending_action_offer[3]["content"] == draft
    messages = chat.call_args.args[0]
    assert isinstance(messages[question_index(messages)], WordsRequest)
    router._llm._run_semantic_health("milk " * 24, messages)
    assert "repetition_blowup" in router._llm._last_semantic_flags


@pytest.fixture
def private_home():
    with TemporaryDirectory() as home:
        yield Path(home)


@pytest.mark.parametrize("locked, verdict", list(product([True, False], ["deny", "allow_once"])))
@pytest.mark.parametrize("example", [
    REQUESTS[2], REQUESTS[5],
    ("Create a file on my desktop called ideas.txt", None, "Desktop/ideas.txt", ""),
])
def test_only_a_reviewed_file_receives_the_finished_text(
        locked, verdict, example, private_home, monkeypatch):
    from intergen.tests import tool_process_fixture as fixture
    from intergen.tests.test_a_write_inside_the_persons_home_runs_as_the_person import (
        _Cell, _no_model_and_no_root)

    tmp_path = private_home
    monkeypatch.setenv("HOME", str(tmp_path))
    fixture.write_fake_credentials(tmp_path)
    for variable in ("XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
        monkeypatch.setenv(variable, str(tmp_path / variable))
    question, _, relative, draft = example
    path = tmp_path / relative
    path.parent.mkdir()
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, draft, locked=locked)
    cards = []

    def review(call, decision):
        cards.append((call.name, dict(call.arguments)))
        return verdict

    with this_machine(router, route=True):
        answer = router.route(question, review_callback=review)
        assert draft in answer.text and not path.exists() and not cards
        router._append_history(question, answer.text)
        cell = _Cell()
        with fixture.install_lives_in(tmp_path), fixture.unit_search_path_is(tmp_path / "units"), \
                _no_model_and_no_root(router._tools, cell):
            result = router.route("yes", review_callback=review)
        assert not cell.root and not cell.refused_starts
        assert cards == [("write_file", dict(path=str(path), content=draft, create_only=True))]
        if verdict == "deny":
            assert not path.exists()
        else:
            assert path.exists(), result.text
            assert path.read_bytes() == draft.encode()


def test_a_new_file_with_a_body_cannot_replace_an_existing_file(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    question, _, relative, draft = REQUESTS[2]
    path = tmp_path / relative
    path.parent.mkdir()
    path.write_text("original")
    router = router_without_a_model(locked=False)
    the_model_drafts(router, draft, locked=False)
    with this_machine(router, route=True):
        result = router.route(question)
    assert "already exists" in result.text
    assert not router._conv.pending_action_offer and path.read_text() == "original"


def test_the_destination_belongs_to_the_writing(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    for lead, text, link, action, tail in product(
            ("Write", "Please draft", "Make", "Can you compose"),
            ("a poem about spring", "a packing list for Rome", "a letter to Sam"),
            (" and ", ", then ", ". ", "; please "),
            ("save it", "put it", "store it"),
            ("on my Desktop", "in my Documents folder", "into Downloads")):
        ask = f"{lead} {text}"
        ending = f"{link}{action} {tail}"
        pair = _named_draft_save(ask + ending)
        assert pair and pair[0] == ask, ask + ending
        assert not _named_draft_save(ask + " and check my disk space" + ending)
        assert not _named_draft_save(ask + ending + " and open the browser")
        assert not _named_draft_save(ask + link + "do not " + action + " " + tail)


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("tail", [
    "save it as Ferry.txt on my Desktop", "put it in my Desktop folder as Ferry.txt",
    "save it to my Desktop as Ferry.txt",
])
def test_a_folder_and_a_filename_both_belong_to_the_offer(locked, tail, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    router = router_without_a_model(locked=locked)
    body = "The ferry sails at dawn."
    the_model_drafts(router, body, locked=locked)
    writing = "Write a short announcement"
    with this_machine(router, route=True), mock.patch.object(
            router._llm, "chat", wraps=router._llm.chat) as chat:
        answer = router.route(writing + " and " + tail)
    assert chat.called and not answer.tool_calls
    assert [m.content for m in chat.call_args.args[0] if m.role == MessageRole.USER][-1] == writing
    offer = router._conv.pending_action_offer
    assert offer and offer[3] == dict(path=str(tmp_path / "Desktop/Ferry.txt"), content=body)


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("place, folder", [
    ("on my desktop", "Desktop"), ("in Documents", "Documents"),
    ("in my Downloads folder", "Downloads"),
])
@pytest.mark.parametrize("label", ["called", "named", "with the name"])
def test_the_name_after_the_folder_is_the_files(locked, place, folder, label, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    path = tmp_path / folder / "ideas.txt"
    path.parent.mkdir()
    router = router_without_a_model(locked=locked)
    with this_machine(router, route=True):
        answer = router.route(f"Create a file {place} {label} ideas.txt")
    assert answer.source == "file_lifecycle_offer", answer.text
    assert str(path) in answer.text
    assert router._conv.pending_action_offer[3] == dict(
        path=str(path), content="", create_only=True)
    assert not path.exists()


@pytest.mark.parametrize("place", [
    "on my other desktop called ideas.txt",
    "on that laptop named ideas.txt",
    "on my desktop called ideas.txt on another computer",
])
def test_another_machine_is_not_a_local_file_destination(place):
    router = router_without_a_model(locked=True)
    with this_machine(router, route=True):
        answer = router.route("Create a file " + place)
    assert "only act on and read this machine" in answer.text
    assert not router._conv.pending_action_offer
