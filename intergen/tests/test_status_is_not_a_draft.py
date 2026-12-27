# SPDX-License-Identifier: GPL-3.0-or-later
"""Save follows the delivered writing, never a status or an older draft."""
import time
from itertools import product

import pytest

from intergen.router import web_search_route_notice
from intergen.safety import honest_action_fallback, honest_no_selfoffer_fallback
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("question", [
    "what is the dow trading at right now?", "what is the weather outside?",
    "could you write a note to my desktop", "what can you do?",
])
def test_a_notice_has_no_draft_to_confirm(locked, question):
    r = router_without_a_model(locked=locked)
    the_model_drafts(r, "The grey sea rolls.", locked=locked)
    cards = []

    def send(ask):
        result = r.route(ask, review_callback=lambda *_: cards.append(ask) or "deny")
        r._append_history(ask, result.text)
        return result

    with this_machine(r, route=False):
        r._append_history("write a poem", "The old poem.")
        first = send(question)
        assert first.answer_linkage.kind == "code", (first.source, first.text)
        second = send("save that")
        assert not r._conv.pending_action_offer, (first.text, second.text)
        assert "no draft" in second.text.lower()
        send("yes")
        assert not cards and not r._conv.pending_action_offer
        poem = send("write a poem about the sea")
        assert "grey sea" in poem.text
        send("save it")
        assert r._conv.pending_action_offer[3]["content"] == poem.text


def test_delivered_fallbacks_and_real_text_in_matching_positions():
    r = router_without_a_model(locked=False)
    misses = []
    with this_machine(r, route=False):
        notice = web_search_route_notice()
        assert notice
        for start, pronoun, target, message in product(
                ("save", "Please save", "can you save", "Save", "please save"),
                ("it", "that", "the draft", "this"),
                ("", " to ~/result.txt", " as note.md", " on my desktop"),
                (notice, honest_action_fallback(), honest_no_selfoffer_fallback(),
                 r._offer_a_held_search("What is the weather in Denver?"))):
            ask = f"{start} {pronoun}{target}"
            r._append_history("What happened?", message)
            reply = r._try_file_lifecycle(ask, time.monotonic())
            if r._conv.pending_action_offer or not reply or "no draft" not in reply.text.lower():
                misses.append(ask)
            r._conv.pending_action_offer = None
            article = "An article on network errors.\n\n" + message
            r._append_history("Write a help article", article)
            r._try_file_lifecycle(ask, time.monotonic())
            assert r._conv.pending_action_offer[3]["content"] == article
            r._conv.pending_action_offer = None
    assert not misses, (len(misses), misses[:3])
