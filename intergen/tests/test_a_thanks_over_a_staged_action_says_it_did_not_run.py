"""A thanks that lets a staged action offer lapse says the staged action did not run.

A courtesy-only reply over a staged action lapses the offer and runs nothing,
but the answer said only "Happy to help": a person who meant the thanks as
consent was not told that the action had not run.

These tests hold, on both floors, over the four action offers: "thanks" and
"thank you" dispatch nothing, the offer is gone, and the answer says in one
sentence that the staged command did not run, naming it; with nothing staged
the thanks is answered as before. The dispatch is captured at the registry;
the model is never called.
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


KINDS = ["install", "remove", "update", "command"]


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("thanks", ["thanks", "thank you"])
def test_a_thanks_over_a_staged_action_says_it_did_not_run(locked, kind, thanks):
    router = _router(locked=locked)
    calls = capture(router)
    _offer(router, kind)
    command = router._conv.pending_action_offer[0]
    calls.clear()
    result = router.route(thanks, decide_only=True)
    assert calls == [], calls
    assert router._conv.pending_action_offer is None
    assert f"I haven't run `{command}`" in result.text, (result.source, result.text)


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
def test_a_thanks_with_nothing_staged_is_answered_as_before(locked):
    router = _router(locked=locked)
    capture(router)
    result = router.route("thanks", decide_only=True)
    assert "haven't run" not in result.text, result.text
