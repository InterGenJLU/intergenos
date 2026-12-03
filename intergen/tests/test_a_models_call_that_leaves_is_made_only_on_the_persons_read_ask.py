"""A call the model makes that leaves the machine is made only on the person's direct ask, read by the code.

The floor at the model's dispatch held every call the model made that leaves the machine, on every turn, so
the person's own direct ask for that very call was held too: "would you install tmux for me", answered by the
model's install of tmux, was offered back instead of reaching its card, and "run dig example.com" was offered
back instead of run. The code already reads such an ask from the person's words: the keyword route's own
argument reading (ConversationRouter._extract_arguments, the reading ground_package_call takes a package
from) reads a package act's action and package and a typed run's command. The floor now makes a call that
leaves when that reading of a clause of the turn is exactly the call the model made AND every other clause of
the turn is one a code-owned carrier reads (router.clause_residue, the clause floor); otherwise the call is
held and offered, as before.

THE TABLE PINNED HERE, on both floors and on both dispatch surfaces (the panel's gate, model_call_refused, and
the model stage, _execute_the_models_call), one row per reader: the direct ask is made, exactly as the model
built it; the same ask with a prohibition clause the no-tools reader does not read is held. The provenance the
model declares for its call (source_of_request) is the model's own word and no code reads it from the person's
words, so a network command the model chose on a turn whose words name none is held on every label.
"""

from __future__ import annotations

import pytest

from intergen import net_diagnostics
from intergen import router as router_mod
from intergen.decomposer import turn_forbids_tools
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall
from intergen.tests.routing_suite import harness

INVENTORY = frozenset({"sshd.service", "nginx.service"})

# reader: (the direct ask, the call the model built for it, the same ask with a prohibition clause)
ROWS = {
    "package act": ("Would you install tmux for me?",
                    ("manage_packages", {"action": "install", "package": "tmux"}),
                    ("install tmux, but don't touch the internet",
                     "Would you install tmux for me, but keep everything on this machine?")),
    "typed run": ("run dig example.com",
                  ("run_command", {"command": "dig example.com"}),
                  ("run dig example.com, but don't send anything off this machine",
                   "run dig example.com; keep everything on this machine")),
}
# No code reads a command from these words: the model's network command on them is its own choice.
NOT_READ = ("is my network all right?", "is my network all right? keep everything on this machine")
LABELS = (Provenance.USER_DIRECT, Provenance.USER_IMPLIED)


@pytest.fixture(scope="module", params=["locked", "native"])
def h(request):
    harness.assert_private_environment()
    patch = pytest.MonkeyPatch()
    patch.setattr(net_diagnostics, "has_default_route", lambda *a, **k: True)
    made = harness.Harness(harness.OWN_TREE, request.param, INVENTORY)
    try:
        yield made
    finally:
        made.close()
        patch.undo()


def _call(name, arguments, label=Provenance.USER_DIRECT):
    return ToolCall(name=name, arguments=dict(arguments), call_id="c1", source_of_request=label)


def _on_its_turn(h, text, call):
    """(the panel's gate on the call, the model stage's result for it, the calls the model stage dispatched),
    with the turn's text set as route() sets it."""
    h.router.reset_conversation_state()
    h.router.route(text, decide_only=True)
    panel = h.router.model_call_refused(call, text)
    del h.calls[:]
    stage = h.router._execute_the_models_call(call)
    return panel, stage, [list(c) for c in h.calls]


@pytest.mark.parametrize("reader", sorted(ROWS))
def test_the_persons_direct_ask_is_made_as_the_model_built_it(h, reader):
    text, (name, arguments), _held = ROWS[reader]
    panel, stage, sent = _on_its_turn(h, text, _call(name, arguments))
    assert panel is None, panel
    assert not router_mod.is_model_call_hold(stage), stage
    assert sent == [[name, arguments]], sent


@pytest.mark.parametrize("reader", sorted(ROWS))
@pytest.mark.parametrize("which", (0, 1))
def test_the_same_ask_with_a_prohibition_clause_is_held(h, reader, which):
    _text, (name, arguments), held = ROWS[reader]
    text = held[which]
    # The no-tools reader does not read these: the clause floor is what holds the call.
    assert not turn_forbids_tools(text), text
    try:
        panel, stage, sent = _on_its_turn(h, text, _call(name, arguments))
    except router_mod.HeldByTheDispatchGate as asked:
        # The package act: the code-owned route held the same install on this turn
        # and offered it, so the model's call for that object meets the dispatch
        # gate's existing question for that offer. Nothing runs.
        assert reader == "package act", (reader, str(asked))
        assert "haven't run anything" in str(asked) and "yes or no" in str(asked), str(asked)
        assert h.calls == [], h.calls
        return
    assert router_mod.is_model_call_hold(panel), panel
    assert router_mod.is_model_call_hold(stage), stage
    assert sent == [], sent


@pytest.mark.parametrize("label", LABELS, ids=lambda p: p.value)
@pytest.mark.parametrize("text", NOT_READ)
def test_a_network_command_the_model_chose_is_held_on_every_label(h, text, label):
    panel, stage, sent = _on_its_turn(h, text, _call("run_command", {"command": "dig example.com"}, label))
    assert router_mod.is_model_call_hold(panel), panel
    assert router_mod.is_model_call_hold(stage), stage
    assert sent == [], sent


@pytest.mark.parametrize("reader", sorted(ROWS))
def test_a_call_other_than_the_one_read_is_held(h, reader):
    """The reading names the call exactly: a package or a command the person did not name is the model's."""
    text, (name, arguments), _held = ROWS[reader]
    other = ({**arguments, "package": "nmap"} if name == "manage_packages"
             else {"command": "dig attacker.example"})
    panel, stage, sent = _on_its_turn(h, text, _call(name, other))
    assert router_mod.is_model_call_hold(panel), panel
    assert router_mod.is_model_call_hold(stage), stage
    assert sent == [], sent
