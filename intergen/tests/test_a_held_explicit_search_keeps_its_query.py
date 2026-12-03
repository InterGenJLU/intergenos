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
