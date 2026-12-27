# SPDX-License-Identifier: GPL-3.0-or-later
"""A negative reply should not renew the offer to save a draft."""
from itertools import product

import pytest

from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("offered", [True, False])
@pytest.mark.parametrize("reply", [
    "don't save it", "no need to save it", "Please do not save this.",
    "Don't save that, please", "no, don't save it", "don’t save the draft",
])
def test_declining_a_save_never_offers_or_writes(locked, offered, reply, tmp_path):
    router = router_without_a_model(locked=locked)
    body = "Low tide this morning. Two gulls on the pier."
    the_model_drafts(router, body, locked=locked)
    path = tmp_path / "shore.txt"
    question = "Write a poem about the shore"
    if offered:
        question += f" and save it to {path}"
    reviews = []

    def decline(call, decision):
        reviews.append(call.name)
        return "deny"

    with this_machine(router, route=True):
        answer = router.route(question, review_callback=decline)
        router._append_history(question, answer.text)
        assert body in answer.text
        assert bool(router._conv.pending_action_offer) == offered
        result = router.route(reply, review_callback=decline)
        assert not reviews and not path.exists()
        assert router._conv.pending_action_offer is None, result.text
        assert result.text == "Okay."


def test_only_a_plain_refusal_of_the_save_is_acknowledged():
    from intergen.router import _declines_the_save

    for start, no, what, end in product(
        ("", "no, ", "please ", "No, please "),
        ("don't", "don’t", "do not", "no need to", "don't bother to"),
        ("it", "that", "this", "the draft"),
        ("", ", please.", "!"),
    ):
        reply = f"{start}{no} save {what}{end}"
        assert _declines_the_save(reply), reply
        assert not _declines_the_save(reply + " but send it instead")
    for question in ("why don't you save it?", "save it", "please save this",
                     "don't save it?", "write a poem and don't save it"):
        assert not _declines_the_save(question)
