"""After a refused offer, a reply that refuses or questions the act again asks once.

Once a staged install was declined ("no") or let lapse ("thanks"), the
follow-up path read a sentence that names the act with a negation or as a
question as a request for it and re-entered the ladder with it resolved to
the package last named: "no", then "i didn't ask you to install it",
installed the steam the person had just refused. The offer reader's own
negation check guarded only the live offer.

These tests hold, on both floors, over the four action offers: after a no or
a thanks, such a reply dispatches nothing, stages the refused offer again
exactly as shown and asks once naming it, and a yes on the next turn runs
it; the act asked for in plain words after a no still runs. A "why" after the
no asks for the reason: it is told, nothing is offered again, and a yes behind
it runs nothing. The dispatch is captured at the registry; the model is never
called.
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


VERB = {"install": ("install", "installed"), "remove": ("remove", "removed"),
        "update": ("update", "updated"), "command": ("run", "run")}
AFTER_NO = ["you didn't {v} it", "i didn't ask you to {v} it",
            "you still haven't {p} it"]
AFTER_THANKS = ["you didn't {v} it", "i didn't ask you to {v} it"]
CASES = [("no", r) for r in AFTER_NO] + [("thanks", r) for r in AFTER_THANKS]


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("kind", list(VERB))
@pytest.mark.parametrize("first,reply", CASES)
def test_a_reply_refusing_the_refused_act_again_asks_once(locked, kind, first, reply):
    router = _router(locked=locked)
    calls = capture(router)
    staged = _offer(router, kind)
    command = router._conv.pending_action_offer[0]
    calls.clear()
    router.route(first, decide_only=True)
    assert router._conv.pending_action_offer is None
    v, p = VERB[kind]
    result = router.route(reply.format(v=v, p=p), decide_only=True)
    assert calls == [], calls
    assert result.source == "explain_offer_ask_once", (result.source, result.text)
    assert command in result.text, result.text
    assert router._conv.pending_action_offer is not None
    router.route("yes", decide_only=True)
    assert staged in calls, calls


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("kind", list(VERB))
@pytest.mark.parametrize("why", ["why would you {v} it?", "why would you {v} it"])
def test_a_why_after_a_no_is_told_and_nothing_is_offered_again(locked, kind, why):
    router = _router(locked=locked)
    calls = capture(router)
    _offer(router, kind)
    command = router._conv.pending_action_offer[0]
    calls.clear()
    router.route("no", decide_only=True)
    result = router.route(why.format(v=VERB[kind][0]), decide_only=True)
    assert result.source == "refused_offer_explained", (result.source, result.text)
    assert command in result.text and "I have not run it" in result.text, result.text
    assert router._conv.pending_action_offer is None
    router.route("yes", decide_only=True)
    assert calls == [], calls


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
def test_the_act_asked_for_in_plain_words_after_a_no_still_runs(locked):
    router = _router(locked=locked)
    calls = capture(router)
    staged = _offer(router, "install")
    calls.clear()
    router.route("no", decide_only=True)
    router.route("install it", decide_only=True)
    assert staged in calls, calls
