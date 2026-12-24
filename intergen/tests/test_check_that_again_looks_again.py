# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""“Check that again” takes the look before it once more, and does no act twice.

24 recorded answers of 2026-12-22 to three requests ("are you sure? double-check that", "really? go check again",
"check that again for me") took no new reading: the model repeated the old figure and called itself confident, copied
the earlier error output, read something else, or told the person to type the command. The question before each of them
had been answered by a reading of this machine that the code chose; asked to look again, the code takes that question
once more. It takes nothing else: no act, nothing that waits for a yes, and no reply that names a thing of its own.
"""
from __future__ import annotations

import pytest

from intergen.request_asked import asks_to_look_again
from intergen.state_cache import StateCache
from intergen.tests.routing_suite import harness
from intergen.readings import unit
from intergen.tests.test_a_re_entry_never_asks_the_model import _conversation, _model_handed

INVENTORY = frozenset({"sshd.service", "nginx.service"})
#: The recorded pairs' three questions first, then questions of our own.
ASKS = ("how much disk space do I have left?", "do I have any printers set up?", "is anything failing right now?",
        "is nginx running?", "how much memory do I have?", "what is my ip address?")
AGAIN = ("are you sure? double-check that", "really? go check again", "check that again for me",
         "can you double-check?", "that can't be right, please look again", "take another look")


@pytest.fixture(scope="module", params=("locked", "native"))
def h(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, INVENTORY)
    try:
        yield made
    finally:
        made.close()


def _said(h, result, handed) -> tuple:
    """What a turn did and left behind: its answer, what it ran, what the model was handed, what waits for a yes."""
    conv = h.router._conv
    return (result.source, result.text, result.handled, list(h.calls), list(handed), conv.pending_action_offer,
            conv.pending_search_offer, conv.pending_ipv6_offer, conv.pending_memory_offer, conv.pending_referent_gap,
            conv.refused_offer, conv.last_lapsed_offer, conv.action_offer_ttl, len(conv.transcript))


def _a_map_of_the_machine(h, monkeypatch) -> None:
    """The harness polls no machine: the map's facts are stated."""
    cache = StateCache()
    monkeypatch.setattr(cache, "get_system_map_data", lambda _question: "Failed services: (none)")
    monkeypatch.setattr(cache, "refresh_dynamic", lambda **_kw: True)
    monkeypatch.setattr(h.router, "_state_cache", cache)


@pytest.mark.parametrize("again", AGAIN)
@pytest.mark.parametrize("ask", ASKS)
def test_the_same_reading_is_taken_once_more(h, monkeypatch, ask, again):
    _a_map_of_the_machine(h, monkeypatch)
    _conversation(h)
    handed = _model_handed(h, monkeypatch)
    first = h.router.route(ask, decide_only=False)
    assert first.source not in ("llm_freeform", "llm_tools")
    h._write_back(ask, first)
    ran, asked = list(h.calls), list(handed)
    for _ in range(2):  # and once more behind it
        del h.calls[:], handed[:]
        result = h.router.route(again, decide_only=False)
        h._write_back(again, result)
        assert (result.source, list(h.calls)) == (first.source, ran), result.text[:120]
        # Where the answer is the model's own words over the reading, it is handed the question, never the reply.
        assert handed == asked, handed
        assert h.router._conv.transcript[-1] == (again, result.text) and len(h.router._conv.transcript) in (2, 3)


@pytest.mark.parametrize("earlier, ask", (("is nginx running?", "is it enabled?"), ("what is sshd?", "is it running?")))
def test_a_question_that_leans_on_an_earlier_one_reads_the_same_thing_or_nothing(h, monkeypatch, earlier, ask):
    runs = {"name": "nginx.service", "load_state": "loaded", "active_state": "active", "sub_state": "running",
            "description": "", "unit_file_state": "enabled"}
    monkeypatch.setattr(unit, "listed", lambda *_asked: {"status": "ok", "errors": [], "readings": [runs]})
    monkeypatch.setattr(unit, "read", lambda _root, name: {
        "status": "ok", "errors": [], "readings": [runs] if name == runs["name"] else []})
    _conversation(h, earlier)
    _model_handed(h, monkeypatch)
    h._write_back(ask, h.router.route(ask, decide_only=False))
    ran = list(h.calls)
    del h.calls[:]
    h.router.route("check that again", decide_only=False)
    assert list(h.calls) in (ran, [])


@pytest.mark.parametrize("ask", ASKS)
def test_the_page_is_handed_the_same_reading(h, monkeypatch, ask):
    """The page's form: what the route answers it answers, and what is streamed is streamed over the new reading."""
    _a_map_of_the_machine(h, monkeypatch)
    _conversation(h)
    handed = _model_handed(h, monkeypatch)
    first = h.router.route(ask, decide_only=True)
    ran, asked = list(h.calls), list(handed)
    h.router._append_history(ask, "the answer the page was given")
    del h.calls[:], handed[:]
    result = h.router.route("check that again for me", decide_only=True)
    assert (result.source, result.handled, list(h.calls), handed) == (first.source, first.handled, ran, asked)
    if not first.handled:
        assert result.handed_on.grounding and result.effective_input == ask


@pytest.mark.parametrize("earlier", (
    # acts, by a word the reader knows and by none
    "install htop", "please update this system", "restart nginx", "open firefox", "take a screenshot",
    "eject the usb stick", "empty the trash", "reinstall htop", "log me out",
    # an act that waits for a yes in the answer to a question
    "how do I install htop?", "can you turn on bluetooth?",
    # talk, writing, a search, something to remember
    "what is the capital of France?", "write me a poem about rain", "what's the weather like today?",
    "remember that my car is a volvo",
    # one that leans on what was said before it
    "and the other one?",
))
def test_what_was_no_look_is_not_taken_again(h, monkeypatch, earlier):
    """The turn goes on as if nothing had been asked again: the same answer, nothing run, nothing offered."""
    said = []
    for taken in (True, False):
        with monkeypatch.context() as patch:
            _conversation(h, earlier)
            handed = _model_handed(h, patch)
            if not taken:
                patch.setattr(h.router, "_the_question_to_look_at_again", lambda _turn: "")
            result = h.router.route("check that again for me", decide_only=False)
            said.append(_said(h, result, handed))
    assert said[0] == said[1]
    assert not [call for call in said[0][3] if earlier in str(call)] and said[0][5] is None


def test_an_act_whose_card_nobody_answered_is_not_taken_up(h, monkeypatch):
    _conversation(h, "how much disk space do I have left?")
    act = ("pkm install htop", "manage_packages", "", {"action": "install", "package": "htop"}, "no answer")
    h.router._conv.acts_not_run = [act]
    _model_handed(h, monkeypatch)
    h.router.route("check that again", decide_only=False)
    assert h.calls == [] and h.router._conv.pending_action_offer is None


@pytest.mark.parametrize("call, reads", (
    (("run_command", {"command": "df -h /"}), True), (("manage_services", {"action": "status", "service": "nginx"}), True),
    (("manage_services", {"action": "restart", "service": "nginx"}), False),
    (("run_command", {"command": "rm notes.txt"}), False), (("run_command", {"command": "ping example.com"}), False),
    (("open_application", {"name": "firefox"}), False), (("take_screenshot", {}), False),
    (("web_search", {"query": "weather"}), False)))
def test_only_a_call_that_reads_passes_while_a_question_is_taken_again(h, call, reads):
    """The gate itself, on calls no question of the list above comes to."""
    from intergen.interfaces.provenance import Provenance
    from intergen.interfaces.types import ToolCall
    from intergen.router import CallOrigin, NoLook
    _conversation(h)
    h.router._turn_looks_again = True
    made = ToolCall(name=call[0], arguments=call[1], call_id="1", source_of_request=Provenance.USER_DIRECT)
    try:
        if reads:
            assert h.router._gate_the_dispatch(made, CallOrigin.CODE) is None
        else:
            with pytest.raises(NoLook):
                h.router._gate_the_dispatch(made, CallOrigin.CODE)
    finally:
        h.router._turn_looks_again = False


@pytest.mark.parametrize("reply, asks", (
    *((again, True) for again in AGAIN),
    ("No, check again.", True), ("could you check that one more time?", True), ("I don’t think that’s right. Check again", True),
    ("re-check it please", True), ("have a second look at that", True), ("are you sure? can you check", True),
    # a thing of its own, another request, no look, or none wanted
    ("check the printer again", False), ("look that up again", False), ("check again if sshd is running", False),
    ("don't check again", False), ("no need to check again", False), ("did you check again?", False),
    ("check that", False), ("are you sure?", False), ("try again", False), ("do it again", False), ("again", False),
    ("check the second one", False), ("check for updates again", False), ("", False)))
def test_which_reply_asks_to_look_again(reply, asks):
    assert asks_to_look_again(reply) is asks
