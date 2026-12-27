# SPDX-License-Identifier: GPL-3.0-or-later
"""The person and the place after 'note' supply no words for it."""
from itertools import product

import pytest

from intergen.router import _note_without_text
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)


def test_the_parts_of_a_note_and_their_limits():
    misses = []
    for start, adjective, word, folder, who, order, end in product(
            ("Make", "Please draft me", "Can you write", "Would you please leave"),
            ("", "short ", "new ", "quick ", "little ", "brief "),
            ("on", "onto", "in", "into", "to", "at", "for"),
            ("my Desktop", "the Documents", "this Downloads", "Desktop"),
            ("for me", "for myself"), (0, 1), ("", ", please.")):
        place = word + " " + folder
        parts = (who, place) if order else (place, who)
        lead = f"{start} a {adjective}note"
        question = lead + " " + " ".join(parts)
        result = _note_without_text(question + end)
        if not result or result.folder != folder.split()[-1].lower():
            misses.append(question)
        assert not _note_without_text(question + " saying buy milk" + end)
        assert not _note_without_text(lead + " for my mother " + place + end)
        assert not _note_without_text(lead + " about " + folder + end)
        assert not _note_without_text(question + " for me" + end)
        assert not _note_without_text(question + " on my Desktop" + end)
    assert not misses, (len(misses), misses[:3])


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("typed", [
    "Make a note for me on the Desktop.",
    "Can you draft me a short note for my desktop?",
    "Please write a note for myself at my desktop, please.",
    "Draft a note for the desktop for myself.",
    "Would you make a brief note onto this desktop for me?",
    "Could you please put a note for myself into the Desktop folder?",
])
def test_the_next_words_still_require_review(locked, typed, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    folder = tmp_path / "Desktop"
    folder.mkdir()
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, "No text supplied.", locked=locked)
    cards = []

    def deny(call, decision):
        cards.append((call.name, dict(call.arguments)))
        return "deny"

    with this_machine(router, route=True):
        first = router.route(typed, review_callback=deny)
        assert first.text == "What should it say?", first.text
        assert not first.tool_calls and not cards and not router._conv.pending_action_offer
        second = router.route("Buy milk at five.", review_callback=deny)
        offer = router._conv.pending_action_offer
        assert offer and not cards, second.text
        assert offer[3] == dict(path=str(folder / "draft.txt"), content="Buy milk at five.", create_only=True)
        router.route("yes", review_callback=deny)
        assert cards == [("write_file", offer[3])]
    assert not list(folder.iterdir())
