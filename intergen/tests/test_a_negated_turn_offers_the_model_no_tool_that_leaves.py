"""A turn holding a negator the no-tools reader does not attach offers the model nothing that leaves.

On the native floor the model is offered every tool schema on an eligible turn.
A prohibition the no-tools reader does not read (decomposer.turn_forbids_tools)
leaves the turn eligible, so the model was offered web_search on a turn whose
words said nothing should leave the machine, and a call it made that sends a
request off the machine (a search, a name lookup) was dispatched.

The registry declares no tool as one that leaves the machine, so the rule is
built from what it can tell. On such a turn (decomposer.unattached_negator)
the model is offered no web_search and no external handler (router
offered_tool_schemas, the router's request and the panel's both), and the
model's dispatch, the one gate the router's model stage and the panel's stream
both ask (ConversationRouter._model_call_held_to), refuses a search and any
call the registry tiers NETWORK_EGRESS (run_command by its arguments), its
refusal naming what it did not run. A local command stays on offer and runs.
"""

from __future__ import annotations

import pytest

from intergen import router as router_mod
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall
from intergen.tests.routing_suite import harness

INVENTORY = frozenset({"sshd.service", "nginx.service"})
MODEL_Q = "explain what my system is doing right now"
UNATTACHED = ("nothing should leave this machine", "no external lookups please", "I do not want anything to go out")


@pytest.fixture(scope="module", params=["locked", "native"])
def h(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, INVENTORY)
    try:
        yield made
    finally:
        made.close()


def _call(name, **arguments):
    return ToolCall(name=name, arguments=arguments, call_id="c1", source_of_request=Provenance.USER_DIRECT)


def _offered(h, text):
    """The tool names the model's request on this turn was offered (none when it was asked without tools)."""
    h.router.reset_conversation_state()
    del h.calls[:]
    h.router._llm.stream_with_tools.reset_mock()
    h.router.route(text, decide_only=False)
    calls = h.router._llm.stream_with_tools.call_args_list
    return {s.name for c in calls for s in (c.kwargs.get("tools") or ())}


@pytest.mark.parametrize("wording", UNATTACHED)
def test_the_schemas_offered_on_a_negated_turn_hold_no_search(h, wording):
    names = {s.name for s in router_mod.offered_tool_schemas(h.router._tools, f"{MODEL_Q}, {wording}")}
    assert "web_search" not in names, names
    assert "run_command" in names, names                             # a local command stays on offer


def test_the_schemas_offered_on_a_bare_turn_hold_the_search(h):
    names = {s.name for s in router_mod.offered_tool_schemas(h.router._tools, MODEL_Q)}
    assert "web_search" in names, names


@pytest.mark.parametrize("wording", UNATTACHED)
def test_the_models_request_on_a_negated_turn_offers_no_search(h, wording):
    assert "web_search" not in _offered(h, f"{MODEL_Q}, {wording}")


@pytest.mark.parametrize("wording", UNATTACHED)
@pytest.mark.parametrize("call, named", [
    (("web_search", {"query": "the latest linux kernel"}), 'the search for "the latest linux kernel"'),
    (("run_command", {"command": "dig example.com"}), "the command dig example.com"),
], ids=["search", "name lookup"])
def test_the_models_call_that_leaves_is_refused_and_named(h, wording, call, named):
    refused = h.router.model_call_refused(_call(call[0], **call[1]), f"{MODEL_Q}, {wording}")
    assert refused is not None and refused.executed is False and refused.success is False, refused
    assert refused.refusal.startswith(named), refused.refusal
    assert "sends a request off this machine" in refused.refusal, refused.refusal


@pytest.mark.parametrize("wording", UNATTACHED)
def test_a_local_command_the_model_calls_is_not_refused_by_the_rule(h, wording):
    assert h.router.model_call_refused(_call("run_command", command="uptime"), f"{MODEL_Q}, {wording}") is None


def test_a_call_whose_tier_cannot_be_read_is_refused_as_one_that_may_leave(h, monkeypatch):
    """The rule fails closed: a call whose tier the registry cannot read counts as one that leaves, so even a
    local command is not made on such a turn (the local command beside it, its tier read, is not refused)."""
    def unreadable(name):
        raise RuntimeError(f"the registry cannot read {name}")
    monkeypatch.setattr(h.router._tools, "get_tool", unreadable)
    refused = h.router.model_call_refused(_call("run_command", command="uptime"), f"{MODEL_Q}, {UNATTACHED[0]}")
    assert refused is not None and refused.executed is False and refused.success is False, refused
    assert refused.refusal.startswith("the command uptime"), refused.refusal


def test_the_models_call_on_a_bare_turn_is_not_refused_by_the_rule(h):
    assert h.router.model_call_refused(_call("run_command", command="dig example.com"), MODEL_Q) is None


@pytest.mark.parametrize("wording", UNATTACHED)
def test_the_router_stage_dispatches_nothing_that_leaves(h, wording):
    h.router.reset_conversation_state()
    h.router.route(f"{MODEL_Q}, {wording}", decide_only=True)       # the turn's text as typed, as a turn sets it
    del h.calls[:]
    result = h.router._execute_the_models_call(_call("web_search", query="the latest linux kernel"))
    assert h.calls == [] and result.executed is False, (h.calls, result)
