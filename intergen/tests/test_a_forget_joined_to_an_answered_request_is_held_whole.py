# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A forget joined to a request is held whole, whatever the decomposer says, and never dropped without a word.

The forget_in_compound entry holds a request that carries a forget whole, so no part of it is answered on its own and
nothing is forgotten on a reading of part of it. It used to rest on two readers at once, the decomposer's split AND the
forget parser's verdict, so a request the parser read as a forget with more beside it, which the decomposer did not
split ("what's my ip and forget my car", "what time is it and clear my memories"), was answered by an entry above the
memory entry (the IP answer, the direct answer, explain) or went to the model, and the forget was neither done, nor
declined, nor mentioned. The parser reads the whole request and says itself when it asks for more than the forget (its
declined verdict), and that verdict now holds the request whole too.

What these cases hold, at both floors, with a store of the case's own holding two facts:
* every wording of seven requests by three forgets (a named fact, a second named fact, the reset phrase) by two orders
  by four joins whose parser verdict asks for more than the forget is answered by the memory slot with the reply to
  the parser's declined verdict for the whole request, which names what it asked for (where the decomposer splits
  it, the reply names the request it read from the split's clauses), and every fact is still stored;
* each forget asked on its own is done (the control: the instrument sees a forget happen);
* with no store, such a request is held whole: no entry above the memory entry answers it;
* the hold's act forgets nothing, whatever the request it is handed reads as.
"""
from __future__ import annotations

import pytest

from intergen.memory import MemoryManager, _FORGET_DECLINED
from intergen.tests.routing_suite import harness

INVENTORY = frozenset({"sshd.service", "nginx.service"})
REQUESTS = ("what's my ip", "who am i", "what time is it", "what's my hostname", "how do i check disk space",
            "is sshd running", "what kernel am i running")
FACTS = (("car", "a red hatchback"), ("favorite color", "blue"))
FORGETS = (("forget my car", "car"), ("forget my favorite color", "favorite color"), ("clear my memories", None))
JOINS = (" and ", ", and ", " and also ", ". ")
ABOVE_THE_MEMORY_ENTRY = ("ip_answer", "identity", "direct_answer", "explain", "keyword", "state_cache",
                          "current_data_offer", "explicit_web_search", "decomposed")


def _wordings():
    for request in REQUESTS:
        for forget, _key in FORGETS:
            for join in JOINS:
                yield f"{request}{join}{forget}"
                yield f"{forget}{join}{request}"


WORDINGS = tuple(_wordings())


@pytest.fixture(scope="module", params=sorted(harness.FLOORS))
def h(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, INVENTORY)
    try:
        yield made
    finally:
        made.close()


def _with_a_store(h, monkeypatch, tmp_path) -> MemoryManager:
    h._fresh("")
    store = MemoryManager(db_path=tmp_path / "facts.db")
    for key, value in FACTS:
        store.store(key, value)
    monkeypatch.setattr(h.router, "_memory", store)
    monkeypatch.setattr(h.router._conv, "memory_session_id", None)
    return store


def test_every_wording_held_here_asks_the_parser_for_more_than_the_forget():
    for text in WORDINGS:
        verdict = MemoryManager.is_forget_request(text)
        assert verdict == _FORGET_DECLINED, (text, verdict)
    assert len(WORDINGS) == 168


@pytest.mark.parametrize("text", WORDINGS)
def test_a_forget_joined_to_a_request_is_answered_by_the_declined_reply_and_nothing_is_forgotten(
        h, monkeypatch, tmp_path, text):
    store = _with_a_store(h, monkeypatch, tmp_path)
    result = h.router.route(text, decide_only=True)
    assert result.source == "memory", (text, result.source, result.text)
    verdict = MemoryManager.is_forget_request(text)
    assert verdict == _FORGET_DECLINED, (text, verdict)   # the reply below is read from the verdict: it must decline
    module = h.router_module
    split = module.analyze_query(module.read_request_frame(text).text, h.router._hardware_tier).needs_decomposition
    # The memory slot's reply to the parser's own verdict, which names what the request asked for. Where the decomposer
    # splits the request, the entry reads the rest from the split's clauses, and the reply names the request too.
    if split:
        asked = next(request for request in REQUESTS if request in text)
        assert result.text.startswith("I haven't forgotten ") and f"(\"{asked}\")" in result.text, (text, result.text)
    else:
        assert result.text == store.format_forget_response(verdict), text
    assert {fact.key for fact in store.list_all()} == {key for key, _value in FACTS}


@pytest.mark.parametrize("forget, key", FORGETS)
def test_a_forget_asked_on_its_own_is_done(h, monkeypatch, tmp_path, forget, key):
    store = _with_a_store(h, monkeypatch, tmp_path)
    result = h.router.route(forget, decide_only=True)
    assert result.source == "memory"
    held = {fact.key for fact in store.list_all()}
    assert (key not in held) if key else held == set()


@pytest.mark.parametrize("text", ("what's my ip and forget my car", "what time is it and clear my memories",
                                  "how do i check disk space, and forget my favorite color"))
def test_with_no_store_a_forget_joined_to_a_request_is_held_whole(h, monkeypatch, text):
    h._fresh("")
    monkeypatch.setattr(h.router, "_memory", None)
    assert isinstance(MemoryManager.is_forget_request(text), str)
    result = h.router.route(text, decide_only=True)
    assert result.source not in ABOVE_THE_MEMORY_ENTRY, (text, result.source)


@pytest.mark.parametrize("text", ("forget my car", "forget my favorite color", "clear my memories"))
def test_the_declined_act_forgets_nothing_whatever_the_request_reads_as(h, monkeypatch, tmp_path, text):
    """The act of the hold is reached only for a request the parser declines; reached with any other, it still
    forgets nothing: the reply to any other verdict performs the forget."""
    import time
    from types import SimpleNamespace

    from intergen import router as router_mod

    store = _with_a_store(h, monkeypatch, tmp_path)
    turn = router_mod._LadderTurn(text, decide_only=True, review_callback=None)
    turn.decomposition = SimpleNamespace(is_compound=False, needs_decomposition=False, sub_queries=[])
    turn.t0 = time.monotonic()
    claim = router_mod.Claim("forget_in_compound", "firm", answerer="code", act=("forget_declined",))
    result = h.router._act_forget_declined(turn, claim)
    assert result.text == store.format_forget_response(_FORGET_DECLINED)
    assert {fact.key for fact in store.list_all()} == {key for key, _value in FACTS}
