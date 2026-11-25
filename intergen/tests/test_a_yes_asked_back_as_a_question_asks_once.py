"""A yes asked back as a question is no clear yes to a staged offer: it asks once.

Over a staged offer, a reply whose words were a yes but which asked them back,
ending in a question mark, ran the staged act: "yes?", "do it?" and "go
ahead?" ran the staged install, the update or the command; "yes please?" and
"yes, go ahead?" ran the offered web search and the IPv6 probes, both of
which leave the machine, and stored the offered memory. The bare yes's
pattern allowed a question mark among its closing marks, and the readers'
own check for a question looked only at the very last character, so "?!",
'?"', "? " followed by an emoji, or the full-width mark slipped it. After an
ask that was only talked about, "do it?" ran it.

These tests hold, on both floors: over each staged kind (a command, a package
install, a remove, the whole update, a web search, the IPv6 probes and a
memory), such a reply runs nothing, keeps the offer and asks once, and a
plain yes on the next turn runs it; a pro-verb asked back after an ask only
talked about runs nothing.
"""
from __future__ import annotations

import os
from unittest import mock

import pytest

from intergen.memory import MemoryManager
from intergen.tests.test_a_follow_up_that_asks_for_an_action_acts_on_it import (
    TALKED_ABOUT_UPDATING, _router, capture, said)
from intergen.tests.test_a_name_in_the_non_object_set_still_names_an_object import _offer

VERB = {"command": "run", "install": "install", "remove": "remove", "update": "update",
        "search": "search for", "ipv6": "check", "memory": "remember"}
# A yes and the same yes asked back, in every form the readers once took: the
# mark alone, spaces, a closing quote or an emoji after it, two marks, the mark
# before an exclamation mark, the full-width mark.
MARKS = ["?", "?   ", '?"', "? \U0001F642", "??", "?!", "？"]


def _replies(kind):
    v = VERB[kind]
    return [base + mark for base in ("yes", "do it", "go ahead", "yes please", "yes, go ahead",
                                     "ok, do it", f"yes, {v} it", f"sure, go ahead and {v} it")
            for mark in MARKS]


def _staged(kind, router, scratch):
    if kind in ("command", "install", "remove", "update"):
        _offer(router, kind)
    elif kind == "search":
        router._conv.pending_search_offer = "what is the current price of bitcoin"
    elif kind == "ipv6":
        router._conv.pending_ipv6_offer = "what is my ip address"
    else:
        router._memory = MemoryManager(os.path.join(scratch, "memory.db"))
        router._memory.store = mock.Mock(wraps=router._memory.store)
        router._conv.pending_memory_offer = ("preference", "preference", "vim", "i prefer vim")


def _still_staged(kind, router):
    return {"search": router._conv.pending_search_offer, "ipv6": router._conv.pending_ipv6_offer,
            "memory": router._conv.pending_memory_offer}.get(
                kind, router._conv.pending_action_offer) is not None


def _ran(kind, router, calls):
    if kind == "memory":
        return any("vim" in str(c) for c in router._memory.store.call_args_list)
    if kind == "search":
        return any(n == "web_search" for n, _a in calls)
    if kind == "ipv6":
        return any(n == "run_command" and "dig -6" in a.get("command", "") for n, a in calls)
    return bool(calls)


CASES = [(kind, reply) for kind in VERB for reply in _replies(kind)]


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("kind,reply", CASES)
def test_a_yes_asked_back_runs_nothing_and_asks_once(locked, kind, reply, tmp_path):
    router = _router(locked=locked)
    calls = capture(router)
    _staged(kind, router, str(tmp_path))
    calls.clear()
    result = router.route(reply, decide_only=True)
    assert not _ran(kind, router, calls), (kind, reply, calls, result.text)
    assert "question" in result.text and "yes or no" in result.text, (kind, reply, result.text)
    assert _still_staged(kind, router), (kind, reply, result.text)
    router.route("yes", decide_only=True)
    assert _ran(kind, router, calls), (kind, reply, calls)


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("reply", ["do it" + m for m in MARKS] + ["go ahead" + m for m in MARKS])
def test_a_pro_verb_asked_back_after_an_ask_only_talked_about_runs_nothing(locked, reply):
    router = _router(locked=locked)
    calls = capture(router)
    said(router, "please update this system", TALKED_ABOUT_UPDATING)
    try:
        said_back = router.route(reply, decide_only=True).text
    except AssertionError as refused:
        if "unexpected model call" not in str(refused):
            raise
        said_back = "(the model's turn)"
    assert calls == [], (reply, calls, said_back)
