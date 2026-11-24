"""An echo question over a staged action asks once and runs nothing.

Over a staged steam install, "install it?" installed steam: the reader of the
person's own words for the act took the words and not the question mark, so
the act asked back as a question ran as though it were the acceptance. The
same held for "remove it?", "update it?" and "run it?" over the remove, the
whole-system update and the command offers.

These tests hold, on both floors: the echo question runs nothing, the offer
stays staged, the answer says why nothing ran and asks once naming the staged
command, and a bare yes on the next turn runs it; the same words without the
question mark still run it. The dispatch is captured at the registry; the
model is never called.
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


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("kind", list(VERB))
def test_an_echo_question_asks_once_and_runs_nothing(locked, kind):
    router = _router(locked=locked)
    calls = capture(router)
    staged = _offer(router, kind)
    command = router._conv.pending_action_offer[0]
    calls.clear()
    result = router.route(f"{VERB[kind]} it?", decide_only=True)
    assert staged not in calls, calls
    assert result.source == "explain_offer_ask_once", (result.source, result.text)
    assert "question" in result.text and command in result.text, result.text
    assert router._conv.pending_action_offer is not None
    result = router.route("yes", decide_only=True)
    assert staged in calls, (result.source, calls)


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("kind", list(VERB))
def test_the_same_words_without_the_question_mark_still_run_it(locked, kind):
    router = _router(locked=locked)
    calls = capture(router)
    staged = _offer(router, kind)
    calls.clear()
    router.route(f"{VERB[kind]} it", decide_only=True)
    assert staged in calls, calls
