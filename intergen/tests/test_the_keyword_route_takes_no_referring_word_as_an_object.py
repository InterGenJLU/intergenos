"""The keyword route takes no referring or function word as the object of an action.

The keyword route read the words after an action's verb as its object
whatever they were: "please run it already" ran the literal command "it"
over the search, IPv6 and memory offers; "install the other one" installed a
package named "other"; "search for it" searched the packages for "it"; and
"search for htop instead" searched for "htop instead", closing word and all.

These tests hold, on both floors: no dispatch of the keyword route carries a
referring or function word as its object, or a closing word inside any object
but a command line. A command line is never cut: "run htop instead" reaches
the typed check with every word and every blank as typed and is dispatched as
that check reads it, so a narrowed line is never staged. From any other object
a closing word is cut at the end of the last word kept, the rest as typed. The
dispatch is captured at the registry; the model is never called.
"""
from __future__ import annotations

import os
import tempfile

import pytest

from intergen.memory import MemoryManager
from intergen.router import _the_object_the_person_named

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
        if (name, key) == ("run_command", "command"):
            continue    # a command line is never cut: the as-typed cases below
        assert not (set(words) & CLOSING), (reply, calls)


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
def test_a_command_line_the_person_named_is_dispatched_as_typed(locked):
    """The typed check's own reading is what runs: the command as typed,
    closing word and all, and never the narrowed line."""
    router = _router(locked=locked)
    calls = capture(router)
    _offer(router, "command")
    calls.clear()
    router.route("run htop instead", decide_only=True)
    assert [args.get("command") for name, args in calls
            if name == "run_command"] == ["htop instead"], calls


def test_the_screen_keeps_a_command_line_with_every_word_and_blank_as_typed():
    for command in ("htop instead", "shutdown now", 'printf "a   b"',
                    "echo alpha   x  ", "ls\t-la"):
        arguments = {"command": command}
        assert _the_object_the_person_named("run_command", arguments) == arguments, command
    for command in ("it already", "the other one", "now please", "again"):
        assert _the_object_the_person_named("run_command", {"command": command}) is None, command


def test_the_screen_cuts_another_object_from_its_value_as_typed():
    cases = [
        ("web_search", {"query": "htop   docs instead"}, {"query": "htop   docs"}),
        ("web_search", {"query": "a  b   c"}, {"query": "a  b   c"}),
        ("manage_packages", {"action": "install", "package": "steam instead"},
         {"action": "install", "package": "steam"}),
        ("manage_packages", {"action": "install", "package": " steam  "},
         {"action": "install", "package": " steam  "}),
        ("open_application", {"name": "the other one"}, None),
        ("web_search", {"query": "it tomorrow"}, None),
    ]
    for tool, arguments, expected in cases:
        assert _the_object_the_person_named(tool, arguments) == expected, (tool, arguments)
