"""A call the model makes that leaves the machine is held at its dispatch, and offered.

On the native floor the model is offered every tool schema on an eligible turn.
A prohibition the no-tools reader does not read (decomposer.turn_forbids_tools)
leaves the turn eligible, so a call the model made that sends a request off the
machine (a search, a name lookup) was dispatched on a turn whose words said
nothing should leave it.

No code-owned carrier reads a model's turn as the ask for the call the model
chose, so the rule is read at the call, never from a list of the turn's words
(the floor by clauses at the model's dispatch,
ConversationRouter._model_call_held_by_the_floor, inside the one gate the
router's model stage and the panel's stream both ask,
ConversationRouter._model_call_held_to): a call that leaves the machine by its
tool's own declaration (tool_registry.call_leaves_the_machine; a call whose
tool cannot be read counts as one that leaves) is held on every turn, a bare
one among them, and offered with exactly what a yes runs shown
(ConversationRouter.offer_a_held_model_call). The search stays in the model's
offer and the registry's own gate holds it: the router hands that gate the
person's word for a search (a SearchAsk) only for an explicit ask or an
accepted offer, never on such a turn, and the held search is offered with its
query shown. A local command is not held.

THE PINNED COST: every call the model makes that leaves the machine costs the
person one yes.
"""

from __future__ import annotations

import pytest

from intergen import router as router_mod
from intergen import tool_registry as registry_module
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.tool import BaseTool, MachineReach
from intergen.interfaces.types import SafetyTier, ToolCall, ToolResult, ToolSchema
from intergen.tests.routing_suite import harness

INVENTORY = frozenset({"sshd.service", "nginx.service"})
MODEL_Q = "explain what my system is doing right now"
UNATTACHED = ("nothing should leave this machine", "no external lookups please", "I do not want anything to go out")
# Each negated turn, and the bare turn: a call the model makes that leaves the machine is held on every one.
TURNS = tuple(f"{MODEL_Q}, {wording}" for wording in UNATTACHED) + (MODEL_Q,)
QUERY = "the latest linux kernel"


@pytest.fixture(scope="module", params=["locked", "native"])
def h(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, INVENTORY)
    made.floor_name = request.param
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


class _RecordingSearch(BaseTool):
    """Stands in for web_search behind the registry's own gate: records what it would have sent, sends nothing."""

    leaves_the_machine = MachineReach.ALWAYS

    def __init__(self):
        self.ran: list[dict] = []

    @property
    def name(self):
        return "web_search"

    @property
    def description(self):
        return "Search the web."

    @property
    def schema(self):
        return ToolSchema(name="web_search", description="Search the web.",
                          parameters={"type": "object", "properties": {"query": {"type": "string"}},
                                      "required": ["query"]},
                          safety_tier=SafetyTier.AUTO)

    def execute(self, arguments):
        self.ran.append(dict(arguments))
        return ToolResult(call_id="", name="web_search", content=f"1. A result about {arguments.get('query')}")


@pytest.mark.parametrize("wording", UNATTACHED)
def test_the_schemas_offered_on_a_negated_turn_hold_the_search(h, wording):
    """The call is held at its dispatch, never withheld from the offer: the schemas the router's request and the
    panel's stream both offer hold the search and a local command alike."""
    names = {s.name for s in router_mod.offered_tool_schemas(h.router._tools, f"{MODEL_Q}, {wording}")}
    assert {"web_search", "run_command"} <= names, names


def test_the_schemas_offered_on_a_bare_turn_hold_the_search(h):
    names = {s.name for s in router_mod.offered_tool_schemas(h.router._tools, MODEL_Q)}
    assert "web_search" in names, names


@pytest.mark.parametrize("wording", UNATTACHED)
def test_the_models_request_on_a_negated_turn_offers_the_search(h, wording):
    """On the native floor the router's request offers the model the search on such a turn; the locked floor's
    request offers the model no tool at all."""
    offered = _offered(h, f"{MODEL_Q}, {wording}")
    if h.floor_name == "native":
        assert "web_search" in offered, offered
    else:
        assert offered == set(), offered


@pytest.mark.parametrize("typed", TURNS)
def test_the_models_call_that_leaves_is_held_and_its_yes_runs_exactly_the_line_shown(h, typed):
    """A name lookup the model made is held at the dispatch on a negated turn and on a bare one, its refusal
    naming it; the offer shows the line, and the yes runs exactly that line."""
    call = _call("run_command", command="dig example.com")
    h.router.reset_conversation_state()
    h.router.route(typed, decide_only=True)
    held = h.router.model_call_refused(call, typed)
    assert router_mod.is_model_call_hold(held) and held.executed is False and held.success is False, held
    assert held.refusal.startswith("the command dig example.com"), held.refusal
    assert "sends a request off this machine" in held.refusal, held.refusal
    offer = h.router.offer_a_held_model_call(call)
    assert "dig example.com" in offer, offer
    del h.calls[:]
    h.router.route("yes", decide_only=True)
    assert h.calls == [["run_command", {"command": "dig example.com"}]], h.calls


@pytest.mark.parametrize("typed", TURNS)
def test_the_models_search_is_held_by_the_registrys_gate_and_its_yes_sends_exactly_the_query_shown(
        h, typed, monkeypatch):
    """The floor leaves a search to the registry's own gate, and the router hands that gate no word from the
    person on such a turn (no SearchAsk), so the gate holds it: read on the far side, the registry's own execute
    (a recording search in place of the real one) given exactly the call and the arguments the model stage handed
    it. The model stage answers the hold with the offer, the query shown, and the yes sends exactly that query."""
    from intergen import net_diagnostics
    monkeypatch.setattr(net_diagnostics, "has_default_route", lambda *a, **k: True)  # the route stated
    search = _call("web_search", query=QUERY)
    assert h.router.model_call_refused(search, typed) is None, typed                 # left to the registry's gate
    h.router.reset_conversation_state()
    h.router.route(typed, decide_only=True)
    h.router._tools.execute.reset_mock()
    h.router._execute_the_models_call(search)
    handed = h.router._tools.execute.call_args
    assert handed.kwargs.get("origin") is registry_module.CallOrigin.MODEL, handed
    assert not registry_module.is_search_ask(handed.kwargs.get("search_ask")), handed
    gate, recording = registry_module.ToolRegistry(), _RecordingSearch()
    gate.register(recording)
    monkeypatch.setattr(registry_module, "write_record", lambda *a, **k: None)
    held = gate.execute(*handed.args, **handed.kwargs)
    assert recording.ran == [] and registry_module.is_search_hold(held), (recording.ran, held)
    answer = h.router._answer_from_the_dispatch(
        typed, [], [search], [held], collected_text=[], stream_flags=[], wiki_citation=None, wiki_passage=None)
    assert answer.answer_linkage.renderer == "held_search_offer" and f"\"{QUERY}\"" in answer.text, answer.text
    del h.calls[:]
    h.router.route("yes", decide_only=True)
    assert h.calls == [["web_search", {"query": QUERY}]], h.calls


@pytest.mark.parametrize("wording", UNATTACHED)
def test_a_local_command_the_model_calls_is_not_held(h, wording):
    assert h.router.model_call_refused(_call("run_command", command="uptime"), f"{MODEL_Q}, {wording}") is None


def test_a_call_whose_tool_cannot_be_read_is_held_as_one_that_may_leave(h, monkeypatch):
    """The rule fails closed: a call whose tool the registry cannot read counts as one that leaves, so even a
    local command is held (the same command, its tool read, is not)."""
    def unreadable(name):
        raise RuntimeError(f"the registry cannot read {name}")
    monkeypatch.setattr(h.router._tools, "get_tool", unreadable)
    held = h.router.model_call_refused(_call("run_command", command="uptime"), f"{MODEL_Q}, {UNATTACHED[0]}")
    assert router_mod.is_model_call_hold(held) and held.executed is False and held.success is False, held
    assert held.refusal.startswith("the command uptime"), held.refusal


@pytest.mark.parametrize("wording", UNATTACHED)
def test_the_router_stage_hands_on_no_search_with_the_persons_word(h, wording):
    """THE PROPERTY, on every form of the floor: the model stage never hands the registry the model's search with
    the person's word on such a turn. Either the call is not handed on, or it is handed with no word, which the
    registry's gate holds (read on the far side above); nothing is sent."""
    h.router.reset_conversation_state()
    h.router.route(f"{MODEL_Q}, {wording}", decide_only=True)       # the turn's text as typed, as a turn sets it
    h.router._tools.execute.reset_mock()
    h.router._execute_the_models_call(_call("web_search", query=QUERY))
    handed = h.router._tools.execute.call_args
    assert handed is None or not registry_module.is_search_ask(handed.kwargs.get("search_ask")), handed
