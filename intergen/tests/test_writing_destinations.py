# SPDX-License-Identifier: GPL-3.0-or-later
"""A destination and a request for a live reading are distinct from a topic."""
from itertools import product

import pytest

from intergen.router import _plain_writing
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)


@pytest.mark.parametrize("question", [
    "write a note to my desktop",
    "write a report on my disk usage",
    "please write a note to my desktop",
    "write a note to this desktop",
    "write a note to my desktop please",
    "write a short note to my desktop",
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


def test_a_capability_question_without_a_filename_still_answers_in_code():
    router = router_without_a_model(locked=True)
    the_model_drafts(router, "Here is the text.", locked=True)
    with this_machine(router, route=True):
        answer = router.route("could you write a note to my desktop")
    assert answer.source == "capability_question"
    assert not answer.tool_calls and not router._conv.pending_action_offer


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
