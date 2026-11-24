"""A staged act in the person's own words with a word the reader cannot take asks once.

Over a staged command, install or whole-system update offer, "please run it
asap" and "install it pronto" let the offer lapse and handed the turn to the
model: the reply carries the act's verb and a word that refers to the offer,
but also a word the reply's reader cannot take, so it was neither the
acceptance nor anything the code answers.

These tests hold, on both floors: such a reply runs nothing, the offer stays
staged, the answer says why nothing ran and asks once naming the staged
command (never the model's turn), and a bare yes on the next turn runs it.
A yes-word before such words ("ok run it pronto") is the tail of a yes, read
there. The dispatch is captured at the registry; the model is never called.
"""
from __future__ import annotations

import pytest

from intergen.tests.test_a_follow_up_that_asks_for_an_action_acts_on_it import (
    _router, capture)
from intergen.tests.test_compound_howto_routing import embedding_choice, entry

INSTALL_STEAM = ("manage_packages", {"action": "install", "package": "steam"})
REMOVE_STEAM = ("manage_packages", {"action": "remove", "package": "steam"})
UPDATE = ("manage_packages", {"action": "update"})
DF = ("run_command", {"command": "df -h"})


def _offer(router, kind):
    if kind == "remove":
        router._stage_single_offer(action=(
            "sudo pkm remove steam", "manage_packages", "how do I remove steam?",
            {"action": "remove", "package": "steam"}))
        return REMOVE_STEAM
    eid, question, staged = {
        "install": ("pkm-how-do-i-install-steam", "how do I install steam?", INSTALL_STEAM),
        "update": ("pkm-update-system", "How do I update this system?", UPDATE),
        "command": ("system-disk-space", "how do I check disk space?", DF),
    }[kind]
    with embedding_choice(router, entry(router, eid), 0.9):
        router.route(question)
    assert router._conv.pending_action_offer is not None, kind
    return staged


VERB = {"install": "install", "remove": "remove", "update": "update", "command": "run"}
SHAPES = ["please run it asap", "just run it asap", "{v} it pronto"]


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("kind", list(VERB))
@pytest.mark.parametrize("shape", SHAPES)
def test_an_unread_imperative_of_the_act_asks_once(locked, kind, shape):
    router = _router(locked=locked)
    calls = capture(router)
    staged = _offer(router, kind)
    command = router._conv.pending_action_offer[0]
    calls.clear()
    result = router.route(shape.format(v=VERB[kind]), decide_only=True)
    assert staged not in calls, calls
    assert result.source == "explain_offer_ask_once", (result.source, result.text)
    assert "couldn't read" in result.text and command in result.text, result.text
    assert router._conv.pending_action_offer is not None
    router.route("yes", decide_only=True)
    assert staged in calls, calls
