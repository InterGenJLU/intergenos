# SPDX-License-Identifier: GPL-3.0-or-later
"""Answers to a save offer keep the person's file and the exact draft."""
import pytest

from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)

BODY = "Low tide at dawn.\nTwo gulls walk where the boats were."


@pytest.fixture(params=[True, False], ids=["locked", "native"])
def pending(request, tmp_path):
    r = router_without_a_model(locked=request.param)
    the_model_drafts(r, BODY, locked=request.param)
    path = tmp_path / "Harbor.txt"
    cards = []

    def deny(call, decision):
        cards.append((call.name, dict(call.arguments)))
        return "deny"

    def send(text):
        result = r.route(text, review_callback=deny)
        r._append_history(text, result.text)
        return result

    with this_machine(r, route=True):
        first = send(f"Write a short poem about the harbor and save it to {path}")
        assert BODY in first.text and not cards
        assert r._conv.pending_action_offer[3] == dict(path=str(path), content=BODY)
        yield r, path, cards, send
    assert not path.exists()


@pytest.mark.parametrize("reply", [
    "save it", "please save it", "yes please save it", "Sure, save it.",
    "okay, save it", "save it please", "go ahead and save it", "yes save it there",
    "that's fine, save it", "yes save the poem", "please do", "yes, to that file",
])
def test_asking_for_the_same_save_goes_to_review(pending, reply):
    r, path, cards, send = pending
    answer = send(reply)
    assert cards == [("write_file", dict(path=str(path), content=BODY))], answer.text
    assert "declined" in answer.text and r._conv.pending_action_offer is None


@pytest.mark.parametrize("reply", [
    "no", "save it?", "yes, don't save it", "yes, save it to a different file",
    "save the letter", "yes, save it on my server", "yes, but save it tomorrow",
    "yes, save it and send it to my boss", "yes, save it there too",
])
def test_a_question_a_no_or_another_target_never_approves(pending, reply):
    r, path, cards, send = pending
    send(reply)
    assert not cards
    offer = r._conv.pending_action_offer
    if offer and offer[1] == "write_file":
        assert "Say yes" not in offer[3]["content"]


def test_saving_to_another_path_offers_the_body_alone(pending):
    r, path, cards, send = pending
    other = path.with_name("Elsewhere.md")
    send(f"Save it to {other}")
    assert not cards
    assert r._conv.pending_action_offer[3] == dict(path=str(other), content=BODY)
    send("yes")
    assert cards == [("write_file", dict(path=str(other), content=BODY))]


def test_after_a_no_save_it_requires_a_new_offer(pending):
    r, path, cards, send = pending
    send("no")
    assert r._conv.pending_action_offer is None
    send("save it")
    assert not cards
    assert r._conv.pending_action_offer[3] == dict(path=str(path), content=BODY)
    send("yes")
    assert cards == [("write_file", dict(path=str(path), content=BODY))]
