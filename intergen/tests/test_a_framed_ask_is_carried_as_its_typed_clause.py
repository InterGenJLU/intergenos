"""A framed ask is carried as the clause the person typed, and sends what its bare form sends.

The floor by clauses makes a call that leaves the machine on its turn only when every clause of the turn
is one a code-owned carrier reads (router.clause_residue). The keyword route's intent site carried the
text Layer 0 made of the clause, and as typed only the run of the typed words that is that text; Layer 0
strips a request frame it knows ("could you", "would you ... for me", "I'd like you to ... please"), so
the typed clause, frame and all, was carried by no one and the person's own framed ask was held: "Could
you install htop?" was offered back where "install htop" reached its card. The intent site now carries
the typed clause Layer 0 makes the carrier's text from. A clause beyond it is still the floor's to read.
"""

from __future__ import annotations

import pytest

from intergen import net_diagnostics
from intergen.tests.routing_suite import harness

INVENTORY = frozenset({"sshd.service", "nginx.service"})
LEAVING = ("web_search", "manage_packages", "run_command")
FRAMED = (
    ("Could you install htop?", "install htop"),
    ("Would you install htop for me?", "install htop"),
    ("I'd like you to help me install nginx please", "install nginx"),
    ("Could you remove htop?", "remove htop"),
    ("Could you run dig example.com?", "run dig example.com"),
)
HELD = (
    "Could you install htop, but don't touch the network?",
    "Could you run dig example.com, but keep everything on this machine?",
)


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


def _sent(h, text):
    """What left the machine on the turn, as [name, arguments], on a fresh conversation."""
    h.router.reset_conversation_state()
    del h.calls[:]
    h.router.route(text, decide_only=True)
    return [list(c) for c in h.calls if c[0] in LEAVING]


@pytest.mark.parametrize("framed, bare", FRAMED)
def test_a_framed_ask_sends_what_its_bare_form_sends(h, framed, bare):
    sent = _sent(h, bare)
    assert sent, (bare, "the bare form sends nothing: no case to compare")
    assert _sent(h, framed) == sent


@pytest.mark.parametrize("text", HELD)
def test_a_framed_ask_with_a_clause_no_carrier_reads_sends_nothing(h, text):
    assert _sent(h, text) == []
