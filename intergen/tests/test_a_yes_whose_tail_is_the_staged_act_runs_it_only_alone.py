"""A yes whose tail is the staged act runs it only when the tail is nothing more.

Over a live offer, a yes whose tail is not a bounded restatement kept the
offer armed and routed the tail on its own, and the keyword route then
resolved the tail's referring word from the conversation and dispatched it
outside the offer's reader: "yes, install it on my other computer" installed
steam here, "yes, run it on my other computer" ran df -h here, "sure, go
ahead and update it" updated firefox (named only in the answer's example)
while the staged whole update did not run. Over the search and memory
offers, "sure, go ahead and search for it" and "sure, go ahead and remember
it" reached the model instead of the offer.

These tests hold, on both floors: a tail made only of the acceptance and the
staged act is the acceptance and runs the staged action and nothing else; a
tail with more, a question or a word the reader cannot take dispatches
nothing and asks once naming the staged command. The dispatch is captured at
the registry; the model is never called.
"""
from __future__ import annotations

import os
import tempfile
from unittest import mock

import pytest

from intergen.memory import MemoryManager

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


@pytest.fixture(params=["locked", "native"])
def locked(request):
    return request.param == "locked"


@pytest.mark.parametrize("kind", list(VERB))
def test_a_tail_of_the_acceptance_and_the_act_runs_the_staged_action(locked, kind):
    router = _router(locked=locked)
    calls = capture(router)
    staged = _offer(router, kind)
    calls.clear()
    router.route(f"sure, go ahead and {VERB[kind]} it", decide_only=True)
    assert calls == [staged], calls


@pytest.mark.parametrize("kind", list(VERB))
@pytest.mark.parametrize("tail,why", [
    ("{v} it on my other computer", "more than the offer"),
    ("{v} it for my brother", "so I haven't run anything"),
    ("{v} it?", "question"),
    ("run it pronto", "couldn't read"),
])
def test_a_tail_with_more_dispatches_nothing_and_asks_once(locked, kind, tail, why):
    router = _router(locked=locked)
    calls = capture(router)
    _offer(router, kind)
    command = router._conv.pending_action_offer[0]
    calls.clear()
    for yes in ("yes, ", "ok "):
        result = router.route(yes + tail.format(v=VERB[kind]), decide_only=True)
        assert calls == [], calls
        assert result.source == "explain_offer_ask_once", (result.source, result.text)
        assert why in result.text and command in result.text, result.text
        assert router._conv.pending_action_offer is not None


def test_a_tail_of_the_acceptance_and_the_search_runs_the_offered_search(locked):
    router = _router(locked=locked)
    calls = capture(router)
    router._conv.pending_search_offer = "what is the current price of bitcoin"
    router.route("sure, go ahead and search for it", decide_only=True)
    assert [a for n, a in calls if n == "web_search"
            and "bitcoin" in str(a.get("query", "")).lower()], calls


def test_a_tail_of_the_acceptance_and_remembering_stores_the_offered_preference(locked):
    router = _router(locked=locked)
    db = tempfile.mkdtemp(prefix="r3-mem-", dir=os.environ.get("TMPDIR"))
    router._memory = MemoryManager(os.path.join(db, "memory.db"))
    store = mock.Mock(wraps=router._memory.store)
    router._memory.store = store
    capture(router)
    router._conv.pending_memory_offer = ("preference", "preference", "vim", "i prefer vim")
    router.route("sure, go ahead and remember it", decide_only=True)
    assert [c for c in store.call_args_list if "vim" in str(c)], store.call_args_list


def _memory_offer(locked):
    router = _router(locked=locked)
    db = tempfile.mkdtemp(prefix="r3-mem-", dir=os.environ.get("TMPDIR"))
    router._memory = MemoryManager(os.path.join(db, "memory.db"))
    store = mock.Mock(wraps=router._memory.store)
    router._memory.store = store
    capture(router)
    router._conv.pending_memory_offer = ("preference", "preference", "vim", "i prefer vim")
    return router, store


def test_yeah_right_is_no_acceptance_of_the_memory_offer(locked):
    """The sarcastic no: the word right after a yes is no acceptance."""
    router, store = _memory_offer(locked)
    router.route("yeah right", decide_only=True)
    assert not [c for c in store.call_args_list if "vim" in str(c)], store.call_args_list


def test_right_away_after_a_yes_is_still_the_acceptance(locked):
    router, store = _memory_offer(locked)
    router.route("sure, go ahead right away", decide_only=True)
    assert [c for c in store.call_args_list if "vim" in str(c)], store.call_args_list
