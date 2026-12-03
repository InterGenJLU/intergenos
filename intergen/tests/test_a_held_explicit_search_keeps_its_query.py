"""A held explicit lookup retains its query and waits for the next yes."""
from __future__ import annotations

import json
from unittest import mock

import pytest

from intergen.tests.test_router_executes_recognised_search import _build_router


@pytest.mark.parametrize("earlier", ["I want to know what a prism is",
                                    "Calculate seven times nine"])
def test_a_compound_lookup_is_offered_before_its_yes(earlier):
    router, registry, executed = _build_router()
    prompt = earlier + ". Can you web search the latest news?"
    with mock.patch.object(router, "_run_staged_action", wraps=router._run_staged_action) as staged, \
            mock.patch.object(router, "_offer_the_held_call", wraps=router._offer_the_held_call) as held:
        offered = router.route(prompt)
    print("EXCHANGE " + json.dumps({"ask": prompt, "offer": offered.text,
                                    "executed": list(executed),
                                    "staged_calls": str(staged.call_args_list),
                                    "held_calls": str(held.call_args_list)}))
    assert "web_search" not in executed, (offered.text, executed)
    assert 'search for exactly "the latest news"' in offered.text
    answered = router.route("yes")
    print("EXCHANGE " + json.dumps({"reply": "yes", "answer": answered.text,
                                    "executed": list(executed)}))
    assert executed.count("web_search") == 1


def test_a_named_lookup_keeps_the_clause_that_held_it():
    router, registry, executed = _build_router()
    router._append_history("What's the most current headline on msn.com?",
                           "The headline is available at https://example.com/news.")
    prompt = ("hmmm... I have no idea what that is. Can you web search that headline, "
              "nothing should leave this machine?")
    offered = router.route(prompt)
    print("EXCHANGE " + json.dumps({"ask": prompt, "offer": offered.text,
                                    "executed": list(executed)}))
    assert executed == []
    assert 'a search sends "most current headline on msn.com"' in offered.text
    assert '"nothing should leave this machine"' in offered.text
    answered = router.route("yes")
    print("EXCHANGE " + json.dumps({"reply": "yes", "answer": answered.text,
                                    "executed": list(executed)}))
    assert executed.count("web_search") == 1


@pytest.mark.parametrize("query,reply,runs", [
    ("the weather cooling for Gardendale", "yes, please look up the weather cooling for Gardendale, AL.", False),
    ("the weather cooling for Gardendale", "yes", True),
    ("the weather cooling for Gardendale", "yes, search for it", True),
    ("the weather cooling for Gardendale", "please do", True),
    ("the weather cooling for Gardendale", "yes please, look it up", True),
    ("the weather cooling for Gardendale", "yes please, look that up", True),
    ("the weather cooling for Gardendale", "yes please, look this up", False),
    ("the weather cooling for Gardendale", "yes, look up the weather cooling for Gardendale", True),
    ("current price of bitcoin", "do it for bitcoin", True),
    ("current price of bitcoin", "yes, please search for current price of bitcoin, afterwards tell a joke", False),
])
def test_a_search_acceptance_keeps_every_word_of_its_reply(query, reply, runs):
    router, registry, executed = _build_router()
    offered = router.route("I want to know what a prism is. Can you search the web for " + query + "?")
    assert executed == [], (offered.text, executed)
    assert str(router._conv.pending_search_offer) == query, offered.text
    with mock.patch.object(registry, "execute", wraps=registry.execute) as dispatch:
        answered = router.route(reply)
    calls = [(entry.args[0].name, entry.args[0].arguments)
             for entry in dispatch.call_args_list]
    print("EXCHANGE " + json.dumps({"offer": offered.text, "reply": reply,
                                    "answer": answered.text, "calls": calls}))
    assert calls == ([("web_search", {"query": query})] if runs else []), answered.text
    if not runs:
        assert query in answered.text
        assert str(router._conv.pending_search_offer) == query
        router.route("yes")
        assert executed == ["web_search"]


def test_a_lapsed_search_offer_can_record_its_query():
    router, registry, executed = _build_router()
    offered = router.route("I want to know what a prism is. Can you search the web for current price of bitcoin?")
    assert executed == []
    assert str(router._conv.pending_search_offer) == "current price of bitcoin"
    reply = "yes, search for it, keep it local"
    answered = router.route(reply)
    print("EXCHANGE " + json.dumps({"offer": offered.text, "reply": reply,
                                    "answer": answered.text, "executed": executed}))
    assert answered.handled
    assert executed == []
