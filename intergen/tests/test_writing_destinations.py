# SPDX-License-Identifier: GPL-3.0-or-later
"""A destination and a request for a live reading are distinct from a topic."""
from itertools import product
from pathlib import Path

import pytest

from intergen.router import _plain_writing
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)


@pytest.mark.parametrize("question", [
    "write a report on my disk usage",
    "write a report on my current disk usage",
    "please write a report on my disk usage",
    "write a report on my disk usage today",
    "write a report on my disk usage now",
    "write a brief report on my disk usage",
    "can you write a report on my disk usage",
])
def test_writing_that_needs_the_machine_keeps_its_card(question):
    router = router_without_a_model(locked=True)
    the_model_drafts(router, "Here is the text.", locked=True)
    with this_machine(router, route=True):
        answer = router.route(question)
    assert answer.source == "act_card", answer.text
    assert not answer.tool_calls and not router._conv.pending_action_offer


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("question", [
    "could you write a note to my desktop", "write a note to my desktop",
    "please write a note to my desktop", "write a note to this desktop",
    "write a note to my desktop please", "write a short note to my desktop",
    "Write me a note", "Please make a note on my desktop.",
    "Could you put a note on the desktop?", "Leave a note on my Desktop",
    "Can you write a quick note in my Documents?", "Create a new note for me",
])
def test_a_note_without_words_asks_for_them(locked, question):
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, "Unrequested text.", locked=locked)
    with this_machine(router, route=True):
        answer = router.route(question)
    assert answer.text == "What should it say?", answer.source
    assert answer.source != "act_card"
    assert not answer.tool_calls and not router._conv.pending_action_offer


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("words", [
    "Meet at the east gate at 7", "It should say: Bring two pens.",
    "Never mind", "no", "yes", "Write a poem about the sea", "What time is it?",
    "don't save it", "Could you write a poem about the sea?",
])
def test_only_the_next_answer_can_offer_a_new_note(locked, words, tmp_path, monkeypatch):
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, "Waves break on the shore.", locked=locked)
    monkeypatch.setenv("HOME", str(tmp_path))
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    reviews = []

    def deny(call, decision):
        reviews.append((call.name, dict(call.arguments)))
        return "deny"

    with this_machine(router, route=True):
        one = router.route("Could you write a note to my desktop?", review_callback=deny)
        assert one.text == "What should it say?"
        two = router.route(words, review_callback=deny)
        assert not reviews and not list(desktop.iterdir())
        offer = router._conv.pending_action_offer
        if words.startswith(("Meet", "It should")):
            assert offer, two.text
            assert Path(offer[0]).parent == desktop
            assert offer[3] == {"path": offer[0], "content": words.removeprefix("It should say: "),
                                "create_only": True}
            router.route("yes", review_callback=deny)
            assert reviews == [("write_file", offer[3])]
        else:
            assert not offer, two.text
            assert router._conv.pending_referent_gap is None
        assert not list(desktop.iterdir())


def test_the_note_cannot_replace_an_existing_file(tmp_path, monkeypatch):
    router = router_without_a_model(locked=True)
    monkeypatch.setenv("HOME", str(tmp_path))
    path = tmp_path / "Desktop" / "draft.txt"
    path.parent.mkdir()
    path.write_text("old")
    with this_machine(router, route=True):
        assert router.route("Write a note to my desktop").text == "What should it say?"
        response = router.route("Meet at the gate")
    assert "already exists" in response.text
    assert not router._conv.pending_action_offer and path.read_text() == "old"


def test_a_topic_or_recipient_is_not_an_empty_note():
    from intergen.router import _note_without_text

    for lead, verb, style, where in product(
        ("", "Please ", "Can you ", "Could you please ", "Would you "),
        ("write", "make", "leave", "put"),
        ("a note", "a quick note", "a short note", "a new note"),
        ("on my desktop", "to this desktop", "in my Documents"),
    ):
        request = f"{lead}{verb} {style} {where}"
        assert _note_without_text(request), request
        assert not _note_without_text(request + " saying hello")
    for text in ("write a note to Sam", "write a note about my desktop",
                 "do not write a note", "write a note named plan.txt",
                 "could you write a note to my desktop and restart the laptop"):
        assert not _note_without_text(text)


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("question", [
    "write a note about my desktop", "write a story about this computer",
    "write a note to my sister", "write a report on disk usage",
    "write a poem about my desktop", "write a note about this laptop",
])
def test_topics_and_recipients_stay_writing(locked, question):
    router = router_without_a_model(locked=locked)
    body = "A little blue boat in the harbor."
    the_model_drafts(router, body, locked=locked)
    with this_machine(router, route=True):
        answer = router.route(question)
    assert body in answer.text, answer.text
    assert not answer.tool_calls and not router._conv.pending_action_offer


def test_place_and_reading_pairs():
    for lead, noun, topic in product(
        ("Write", "Please write", "Can you write", "Could you please write"),
        ("note", "report", "poem", "letter", "story"),
        ("desktop", "computer", "machine", "laptop", "pc", "workstation"),
    ):
        ask = f"{lead} a {noun}"
        assert not _plain_writing(f"{ask} to my {topic}")
        assert _plain_writing(f"{ask} about my {topic}")
        assert not _plain_writing(f"{ask} on my disk usage")
        assert _plain_writing(f"{ask} on the history of the {topic}")
