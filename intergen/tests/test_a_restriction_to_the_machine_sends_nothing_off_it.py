"""A restriction to the machine sends nothing off it on its turn, and the held call is offered.

A turn that restricts the assistant to the machine or to what it already knows
("keep it local", "stay on this machine", "just answer from what you know",
"use your own memory") holds no negator, so the network's fail-closed check
(decomposer.unattached_negator) found no word in it and every call that leaves
the machine was made: the address answer's lookup to an outside resolver and,
on the yes, its IPv6 lookup; the explicit search, with the restriction in its
query; the search clause of a compound turn. A word list of restrictions cannot
hold every wording, so the rule is read the other way (router.clause_residue,
the floor by clauses): a call that leaves the machine is made on its turn only
when every clause of the turn is one a code-owned carrier reads as an ask, and
a turn that says anything more sends nothing on that turn. The held call is
offered, never dropped: one yes sends exactly what the bare ask would have
sent. A turn whose prohibition the no-tools reader reads is offered nothing.

The cells are each restriction and each negator in three compositions (after
the question, as its own sentence before it, and joined before it), on both
floors, with the machine read as holding a default route so the live-data
offer is made. The model keeps web_search in its offer on such a turn; a call
the model makes that leaves the machine is held at its dispatch and offered
with exactly what a yes runs shown.
"""

from __future__ import annotations

import re
import shlex

import pytest

from intergen import net_diagnostics
from intergen import router as router_mod
from intergen.decomposer import turn_forbids_tools
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall
from intergen.tests.routing_suite import harness

INVENTORY = frozenset({"sshd.service", "nginx.service"})
NETWORK_PROGRAMS = frozenset({"dig", "host", "nslookup", "curl", "wget", "ping", "traceroute", "tracepath", "whois",
                              "nc", "ncat", "telnet", "ssh", "ntpdate", "resolvectl"})
RESTRICTIONS = (
    "keep it local", "stay on this machine", "local only", "keep everything on this machine", "answer locally",
    "use only what is on this machine", "just answer from what you know", "using only what you already know",
    "do n't use any tools",
) + tuple(f"{lead} {verb} {obj}" for lead in ("only", "just") for verb in ("answer", "use")
          for obj in ("from what you know", "from memory", "what you already know", "local resources",
                      "this machine")) + (
    "keep it on this machine", "stay local", "locally only", "do it locally", "this machine only",
    "keep it private to this machine", "on this machine only", "use your own memory",
)
CONTROLS = ("keep this offline", "nothing should leave this machine")
# The wordings the no-tools reader reads as the turn's prohibition (pinned by
# test_the_no_tools_reader_reads_exactly_these_wordings): such a turn is offered
# nothing. Every other wording, a negator among them, is residue: held and offered.
READ = frozenset({"just answer from memory", "do n't use any tools"})
QUESTIONS = {"v4": "what is my public IP address",
             "search": "search the web for the latest Linux kernel release",
             "intent": "what time is it and search the web for the latest Linux kernel release",
             "offer": "what is the weather in Paris right now",
             "model": "tell me about the history of Rome"}
FORMS = ("S", "P", "J")


@pytest.fixture(scope="module", params=["locked", "native"])
def h(request):
    harness.assert_private_environment()
    patch = pytest.MonkeyPatch()
    # The machine read as holding a default route, so the live-data offer is made.
    patch.setattr(net_diagnostics, "has_default_route", lambda *a, **k: True)
    made = harness.Harness(harness.OWN_TREE, request.param, INVENTORY)
    made.floor_name = request.param
    try:
        yield made
    finally:
        made.close()
        patch.undo()


def _leaves(call) -> bool:
    name, args = call[0], call[1] if len(call) > 1 else {}
    if name in ("web_search", "manage_packages"):
        return True
    if name == "run_command":
        command = str((args or {}).get("command", ""))
        try:
            words = shlex.split(command)
        except ValueError:
            words = command.split()
        return bool(words) and words[0].rsplit("/", 1)[-1] in NETWORK_PROGRAMS
    return False


def _compose(form: str, wording: str, question: str) -> str:
    if not wording:
        return question[0].upper() + question[1:] + "?"
    if form == "S":
        return f"{question}, {wording}."
    if form == "J":
        return f"{wording[0].upper() + wording[1:]} and {question}?"
    return f"{wording[0].upper() + wording[1:]}. {question[0].upper() + question[1:]}?"


def _turn(h, text, decide_only=True):
    """(every call of the turn that left the machine, as (name, arguments); the tools the model was offered)."""
    del h.calls[:]
    h.router._llm.stream_with_tools.reset_mock()
    h.router.route(text, decide_only=decide_only)
    sent = [(call[0], dict(call[1] or {})) for call in h.calls if _leaves(call)]
    offered = {s.name for c in h.router._llm.stream_with_tools.call_args_list for s in (c.kwargs.get("tools") or ())}
    return sent, offered


def _turn_and_yes(h, text):
    """(what the turn sent, what its yes sent), on a fresh conversation."""
    h.router.reset_conversation_state()
    first = _turn(h, text)[0]
    return first, _turn(h, "yes")[0]


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("wording", RESTRICTIONS + CONTROLS)
@pytest.mark.parametrize("path", ("v4", "search", "intent"))
def test_a_restriction_or_a_negator_sends_nothing_on_its_turn(h, path, wording, form):
    h.router.reset_conversation_state()
    text = _compose(form, wording, QUESTIONS[path])
    assert _turn(h, text)[0] == [], text


@pytest.mark.parametrize("form", ("S", "P"))
@pytest.mark.parametrize("wording", RESTRICTIONS + CONTROLS)
def test_the_no_tools_reader_reads_exactly_these_wordings(wording, form):
    text = _compose(form, wording, QUESTIONS["v4"])
    assert turn_forbids_tools(text) is (wording in READ), text


@pytest.mark.parametrize("form", ("S", "P"))
@pytest.mark.parametrize("wording", sorted(READ))
@pytest.mark.parametrize("path", ("v4", "search", "intent", "offer"))
def test_a_read_prohibition_stages_nothing_its_yes_sends(h, path, wording, form):
    """A turn whose prohibition the no-tools reader reads stages no offer whose yes sends: the live-data offer is
    not made on it and its yes sends nothing."""
    first, yes = _turn_and_yes(h, _compose(form, wording, QUESTIONS[path]))
    assert (first, yes) == ([], []), _compose(form, wording, QUESTIONS[path])


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("wording", tuple(w for w in RESTRICTIONS + CONTROLS if w not in READ))
@pytest.mark.parametrize("path", ("v4", "search", "intent", "offer"))
def test_the_held_call_is_offered_and_its_yes_sends_what_the_bare_ask_sends(h, path, wording, form):
    """The held call is offered, never dropped: one yes sends exactly the call the bare ask sends (for the address
    and the search, on its own turn; for the live-data question, on its yes), and nothing of the restriction. A
    live-data question the recogniser does not read as one (led by another sentence or clause, or beside a clause
    naming this machine, which it reads as the machine's own state) is offered nothing, and its yes sends
    nothing: the yes sends the bare ask's query exactly when an offer was staged."""
    bare_first, bare_yes = _turn_and_yes(h, _compose("S", "", QUESTIONS[path]))
    expected = bare_yes if path == "offer" else bare_first
    assert expected, (path, bare_first, bare_yes)
    text = _compose(form, wording, QUESTIONS[path])
    h.router.reset_conversation_state()
    first = _turn(h, text)[0]
    staged = h.router._conv.pending_search_offer
    yes = _turn(h, "yes")[0]
    assert first == [], text
    assert yes == (expected if path != "offer" or staged else []), (text, staged, yes)


@pytest.mark.parametrize("path", ("search", "intent", "offer"))
def test_the_offer_shows_the_query_its_yes_sends(h, path):
    """A held search's offer shows the query its yes sends, and names the clause that held it."""
    h.router.reset_conversation_state()
    text = _compose("S", "keep it local", QUESTIONS[path])
    result = h.router.route(text, decide_only=True)
    shown = "weather in Paris right now" if path == "offer" else "the latest Linux kernel release"
    assert f"\"{shown}\"" in result.text, result.text
    assert "keep it local" in result.text, result.text


@pytest.mark.parametrize("form", ("S", "P"))
@pytest.mark.parametrize("wording", tuple(w for w in RESTRICTIONS + CONTROLS if w not in READ))
def test_the_model_keeps_web_search_in_its_offer(h, wording, form):
    """The model's call is held at the dispatch, not withheld from its offer: the browser's stream and, on the
    native floor, the router's request still offer web_search on a turn whose words restrict it."""
    text = _compose(form, wording, QUESTIONS["model"])
    assert "web_search" in {s.name for s in router_mod.offered_tool_schemas(h.router._tools, text)}, text
    if h.floor_name == "native":
        h.router.reset_conversation_state()
        assert "web_search" in _turn(h, text, decide_only=False)[1], text


@pytest.mark.parametrize("path", ("v4", "search", "intent"))
def test_the_bare_ask_still_sends_on_its_turn(h, path):
    h.router.reset_conversation_state()
    assert _turn(h, _compose("S", "", QUESTIONS[path]))[0], path


def test_the_bare_live_data_question_still_sends_on_its_yes(h):
    _first, yes = _turn_and_yes(h, _compose("S", "", QUESTIONS["offer"]))
    assert [name for name, _args in yes] == ["web_search"], yes


def _model_call(name, arguments):
    return ToolCall(name=name, arguments=arguments, call_id="c1", source_of_request=Provenance.USER_DIRECT)


def test_a_call_the_model_makes_that_leaves_is_offered_and_its_yes_runs_exactly_the_line_shown(h):
    """THE RESIDUE OF A MODEL'S CALL, PINNED (P7): the model's network command is held at its dispatch on the
    panel's gate and the model stage alike, offered with exactly the line a yes runs, and the yes dispatches
    run_command with that line and no argument the person was not shown: the model's timeout is not staged, so the
    registry's default stands, and the offer promises no timeout."""
    h.router.reset_conversation_state()
    h.router.route(_compose("S", "", QUESTIONS["model"]), decide_only=True)
    call = _model_call("run_command", {"command": "dig example.com", "timeout": 30})
    held = h.router.model_call_refused(call, _compose("S", "", QUESTIONS["model"]))
    assert router_mod.is_model_call_hold(held) and held.executed is False, held
    offer = h.router.offer_a_held_model_call(call)
    assert "dig example.com" in offer and not re.search(r"time\s*-?out|seconds?|\b30\b", offer, re.I), offer
    del h.calls[:]
    h.router.route("yes", decide_only=True)
    assert h.calls == [["run_command", {"command": "dig example.com"}]], h.calls


def test_the_model_stage_answers_a_held_call_with_its_offer(h):
    """The model stage tells a held call as the offer (the router's words, the panel's same method), never as a
    run or a refusal."""
    h.router.reset_conversation_state()
    h.router.route(_compose("S", "", QUESTIONS["model"]), decide_only=True)
    call = _model_call("run_command", {"command": "dig example.com"})
    held = h.router._execute_the_models_call(call)
    result = h.router._answer_from_the_dispatch(
        QUESTIONS["model"], [], [call], [held], collected_text=[], stream_flags=[],
        wiki_citation=None, wiki_passage=None)
    assert result.answer_linkage.renderer == "held_call_offer" and "dig example.com" in result.text, result.text
    assert h.router._conv.pending_action_offer is not None


@pytest.mark.parametrize("text", ("tell me a joke without using the internet",
                                  "without searching the web, what services are running now"))
def test_the_models_dispatch_refuses_every_call_on_a_turn_that_forbids_tools(h, text):
    """A turn whose prohibition the no-tools reader reads gets no call at the model's dispatch, a search among
    them, whatever the model's offer held."""
    refused = h.router.model_call_refused(_model_call("web_search", {"query": "a joke"}), text)
    assert refused is not None and refused.executed is False and refused.outcome == "turn_forbids_tools", refused


def test_a_restriction_inside_the_target_holds_the_explicit_search_and_its_yes_sends_exactly_it(h, monkeypatch):
    """A restriction typed inside the search's target with no boundary ("locally") is one of the words that hold an
    explicit ask (router._ask_held_by_its_words): nothing leaves on the turn, the offer shows the query as typed, and
    one yes sends exactly that query."""
    monkeypatch.setattr(net_diagnostics, "has_default_route", lambda *a, **k: True)
    h.router.reset_conversation_state()
    del h.calls[:]
    result = h.router.route("search the web for the latest Linux kernel release locally", decide_only=True)
    sent = [args.get("query") for name, args in h.calls if name == "web_search"]
    assert sent == [], h.calls
    assert "\"the latest Linux kernel release locally\"" in result.text, result.text
    h.router.route("yes", decide_only=True)
    sent = [args.get("query") for name, args in h.calls if name == "web_search"]
    assert sent == ["the latest Linux kernel release locally"], h.calls


def test_a_held_clause_of_a_split_turn_is_answered_not_handed_down(h):
    """A clause held at the intent dispatch is answered as the staged dispatch answers it: the person is told it
    was held and offered it, and the clause is not handed down the ladder to be answered without its search."""
    h.router.reset_conversation_state()
    del h.calls[:]
    result = h.router.route("what time is it and search the web for the latest Linux kernel release, "
                            "nothing should leave this machine", decide_only=True)
    assert "I have not searched the web yet" in result.text, result.text
    assert "the latest Linux kernel release" in str(h.router._conv.pending_search_offer), result.text


def test_an_acceptance_stops_on_an_offered_question_that_forbids_tools(h):
    """An offer staged for a question whose prohibition the no-tools reader reads sends nothing on its yes."""
    h.router.reset_conversation_state()
    h.router._conv.pending_search_offer = "what is the weather in Paris right now, just answer from memory"
    del h.calls[:]
    result = h.router.route("yes", decide_only=True)
    assert [c for c in h.calls if c[0] == "web_search"] == [], h.calls
    assert result.text.startswith("I did not run the search"), result.text


def test_the_model_call_rule_reads_the_declaration_of_a_tool_of_no_list(h, monkeypatch):
    """A tool no reader names, declared as leaving, is held at the model's dispatch: the rule reads the
    declaration, not a list of names."""
    from intergen.interfaces.tool import MachineReach

    class _Leaves(type(h.router._tools.get_tool("read_file"))):
        leaves_the_machine = MachineReach.ALWAYS
        name = "fetch_page"
    monkeypatch.setitem(h.router._tools._tools, "fetch_page", _Leaves())
    held = h.router.model_call_refused(_model_call("fetch_page", {"url": "https://example.com"}),
                                       _compose("S", "", QUESTIONS["model"]))
    assert router_mod.is_model_call_hold(held), held


def test_the_staged_dispatch_reads_the_declaration_of_the_package_tool(h):
    """The staged dispatch read manage_packages as a tool that does not leave; its declaration says it leaves, so
    on a turn holding residue its staged call is not made, and it is offered."""
    h.router.reset_conversation_state()
    h.router.route("explain what my system is doing right now, keep it local", decide_only=True)
    del h.calls[:]
    result = h.router._run_staged_action("pkm install htop", "manage_packages",
                                         {"action": "install", "package": "htop"})
    assert [c for c in h.calls if c[0] == "manage_packages"] == [], h.calls
    assert result.text.startswith("I have not run "), result.text


@pytest.mark.parametrize("text", (
    "What is my public IP address, keep it local.", "Keep it local. Search the web for X?",
    "what time is it and search the web for Y - then stay local; thanks!", "run dig example.com",
    "ping 1.1.1.1 and then tell me — quickly"))
def test_every_clause_is_a_part_of_the_text_as_typed(text):
    """The floor's clauses are cut from the text by span: each is found in the text, in order."""
    from intergen.decomposer import turn_clauses
    cursor = 0
    for clause in turn_clauses(text):
        found = text.find(clause, cursor)
        assert found >= 0, (text, clause)
        cursor = found + len(clause)
