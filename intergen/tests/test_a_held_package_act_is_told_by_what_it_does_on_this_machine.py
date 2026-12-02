"""A held package act is told by what it does on this machine.

The floor holds every package act it is not asked for in so many words: the tool declares each of its calls as
leaving the machine (ManagePackagesTool.leaves_the_machine), since its actions are not read apart. The words that
tell a person (and the model) about the hold read the act itself: an install or an update reaches the package mirror
(pkm sync and the package fetch), and is told so; list, search, info, verify and remove act on this machine alone
(search and info read the package index kept here), so their words state no reach and say nothing of how the tool
counts a call. They name the act in a person's words, give the hold's true reason and the next step, and one yes
runs exactly the act shown (router._held_reach).

Each whole exchange is graded against its request: the person's turn, the model's package call on it, the words
handed to the model, the offer, and the yes. A typed act the floor holds names the clause that says more than the
ask ("install htop, i am curious" names "i am curious", not its own ask), and a staged removal answered in other
words is told by what it does.
"""

from __future__ import annotations

import pytest

from intergen import net_diagnostics
from intergen import router as router_mod
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall
from intergen.tests.routing_suite import harness

MIRROR = "reaches the package mirror, off this machine"
MODEL = "the model chose it, not your words"
NEXT_STEP = "Say yes and I will run exactly that."
# (the action, the person's request, the model's call on it, what the act does in the person's words)
ACTS = (
    ("list", "which programs have I got on this computer?", {"action": "list"},
     "lists the packages installed on this machine"),
    ("search", "is there an editor like vim I could get?", {"action": "search", "query": "vim"},
     "looks for \"vim\" in the package list kept on this machine"),
    ("info", "what is the htop package exactly?", {"action": "info", "package": "htop"},
     "shows what this machine's package records say about htop"),
    ("verify", "are the files of htop still intact?", {"action": "verify", "package": "htop"},
     "checks the installed files of htop on this machine"),
    ("remove", "I don't use htop anymore", {"action": "remove", "package": "htop"},
     "removes htop from this machine"),
    ("install", "I'd like a better process viewer", {"action": "install", "package": "htop"}, MIRROR),
    ("update", "make sure my software is current", {"action": "update"}, MIRROR),
)
LOCAL = ("list", "search", "info", "verify", "remove")


@pytest.fixture(scope="module", params=["locked", "native"])
def h(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset())
    try:
        yield made
    finally:
        made.close()


@pytest.fixture(autouse=True)
def _the_default_route(monkeypatch):
    # The machine holds a default route: the cases state it, so no hold rests on the room the suite runs in.
    monkeypatch.setattr(net_diagnostics, "has_default_route", lambda *a, **k: True)


def _call(arguments):
    return ToolCall(name="manage_packages", arguments=dict(arguments), call_id="c1",
                    source_of_request=Provenance.USER_DIRECT)


def _says_no_reach(text):
    for word in ("mirror", "off this machine", "leave", "leaving", "counts"):
        assert word not in text, (word, text)


@pytest.mark.parametrize("act", ACTS, ids=[act[0] for act in ACTS])
def test_the_models_package_act_is_held_and_told_by_what_it_does(h, act):
    """The model's package call on the person's turn is held at its dispatch; the words handed to the model and
    the offer to the person name what the act does on this machine (and the mirror only for install and update),
    the true reason and the next step; one yes runs exactly the act shown."""
    action, request, arguments, does = act
    call = _call(arguments)
    h.router.reset_conversation_state()
    h.router.route(request, decide_only=True)
    held = h.router.model_call_refused(call, request)
    assert router_mod.is_model_call_hold(held) and held.executed is False and held.success is False, held
    assert held.refusal == f"the call manage_packages {does}, and {MODEL}", held.refusal
    offer = h.router.offer_a_held_model_call(call)
    staged = h.router._conv.pending_action_offer
    assert staged is not None and staged[1] == "manage_packages", (staged, offer)
    assert offer == f"I have not run {staged[0]} yet: it {does}, and {MODEL}. {NEXT_STEP}", offer
    if action in LOCAL:
        _says_no_reach(held.refusal)
        _says_no_reach(offer)
    del h.calls[:]
    h.router.route("yes", decide_only=True)
    assert h.calls == [["manage_packages", arguments]], h.calls


@pytest.mark.parametrize("typed, arguments, does", [
    ("install htop, i am curious", {"action": "install", "package": "htop"}, MIRROR),
    ("remove htop, i am curious", {"action": "remove", "package": "htop"}, "removes htop from this machine"),
], ids=["install", "remove"])
def test_a_typed_package_act_held_names_the_clause_that_says_more(h, typed, arguments, does):
    """A typed act with a clause the floor does not read is held and offered: the words name that clause, not the
    ask, and say what the act does; one yes runs exactly the act shown."""
    h.router.reset_conversation_state()
    del h.calls[:]
    result = h.router.route(typed, decide_only=True)
    assert h.calls == [], (h.calls, result.text)
    staged = h.router._conv.pending_action_offer
    assert staged is not None, result.text
    assert result.text.endswith(
        f"I have not run {staged[0]} yet: it {does}, and your message says more than asking for it "
        f"(\"i am curious\"). {NEXT_STEP}"), result.text
    del h.calls[:]
    h.router.route("yes", decide_only=True)
    assert h.calls == [["manage_packages", arguments]], h.calls


def test_a_staged_removal_answered_in_other_words_is_told_by_what_it_does(h):
    """The removal offered for "how do i remove htop", answered "remove it from the system", is held: the words
    say it removes htop from this machine and state no reach; one yes runs exactly the removal."""
    h.router.reset_conversation_state()
    h.router.route("how do i remove htop", decide_only=True)
    offered = h.router._conv.pending_action_offer
    assert offered is not None and offered[1] == "manage_packages", offered
    del h.calls[:]
    result = h.router.route("remove it from the system", decide_only=True)
    assert h.calls == [], (h.calls, result.text)
    staged = h.router._conv.pending_action_offer
    assert result.text == (f"I have not run {staged[0]} yet: it removes htop from this machine, and your message "
                           f"says more than asking for it (\"remove it from the system\"). {NEXT_STEP}"), result.text
    _says_no_reach(result.text)
    del h.calls[:]
    h.router.route("yes", decide_only=True)
    assert h.calls == [["manage_packages", {"action": "remove", "package": "htop"}]], h.calls
