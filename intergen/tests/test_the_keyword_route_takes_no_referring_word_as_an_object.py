"""The keyword route takes no referring or function word as the object of an action.

The keyword route read the words after an action's verb as its object
whatever they were: "please run it already" ran the literal command "it"
over the search, IPv6 and memory offers; "install the other one" installed a
package named "other"; "search for it" searched the packages for "it"; "run
htop instead" ran "htop instead" and "search for htop instead" searched for
it, closing word and all.

These tests hold, on both floors: no dispatch of the keyword route carries a
referring or function word as its object, or a closing word inside it; an
object the person named is still acted on, without the closing word. The
dispatch is captured at the registry; the model is never called.
"""
from __future__ import annotations

import os
import tempfile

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


REFERRING = {"it", "that", "this", "them", "other", "one", "another"}
CLOSING = {"instead", "tomorrow", "already", "again", "please"}


def _objects(calls):
    out = []
    for name, args in calls:
        args = dict(args)
        for key in ("command", "package", "name", "unit", "query"):
            if args.get(key):
                out.append((name, key, str(args[key]).lower().split()))
    return out


def _staged_elsewhere(router, kind):
    if kind == "search":
        router._conv.pending_search_offer = "what is the current price of bitcoin"
    elif kind == "ipv6":
        router._conv.pending_ipv6_offer = "what is my ip address"
    else:
        db = tempfile.mkdtemp(prefix="r3-kw-", dir=os.environ.get("TMPDIR"))
        router._memory = MemoryManager(os.path.join(db, "memory.db"))
        router._conv.pending_memory_offer = ("preference", "preference", "vim", "i prefer vim")


CASES = [
    ("command", "run htop instead"),
    ("install", "install the other one"),
    ("remove", "remove the other one"),
    ("update", "update the other one"),
    ("search", "search for it"),
    ("search", "search for it tomorrow"),
    ("search", "search for it?"),
    ("search", "search for the other one"),
    ("search", "search for htop instead"),
    ("search", "please run it already"),
    ("ipv6", "please run it already"),
    ("memory", "please run it already"),
]


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("kind,reply", CASES)
def test_no_referring_or_closing_word_is_an_actions_object(locked, kind, reply):
    router = _router(locked=locked)
    calls = capture(router)
    if kind in ("search", "ipv6", "memory"):
        _staged_elsewhere(router, kind)
    else:
        _offer(router, kind)
    calls.clear()
    try:
        router.route(reply, decide_only=True)
    except AssertionError as refused:
        if "unexpected model call" not in str(refused):
            raise
    for name, key, words in _objects(calls):
        if name == "web_search" and "bitcoin" in words:
            continue
        assert words and words[0] not in REFERRING, (reply, calls)
        assert not (set(words) & CLOSING), (reply, calls)


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
def test_an_object_the_person_named_is_acted_on_without_the_closing_word(locked):
    router = _router(locked=locked)
    calls = capture(router)
    _offer(router, "command")
    calls.clear()
    router.route("run htop instead", decide_only=True)
    assert [o for o in _objects(calls) if o[2] == ["htop"]], calls
