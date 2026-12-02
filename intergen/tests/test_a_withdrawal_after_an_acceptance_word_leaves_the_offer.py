"""A withdrawal after an acceptance word leaves the offer, and nothing is sent.

"Yes, never mind." to the offer of an address lookup says more than yes, so
the lookup was held, and the reply asked for a yes to the very thing the
person had just taken back: your reply says more than yes ("never mind"). Say
yes and I will run it. A withdrawal (never mind, I changed my mind, no
thanks, ...) after an acceptance word is read as a no to the offer: it is
dropped and its decline line is said, and nothing is sent. A
hesitation (wait, not now, ...) is no withdrawal: the offer stays held for a
plain yes, as before.

The cells are each withdrawal after each acceptance word in two forms ("Word,
x" and "Word. X"), to the held IPv4 lookup's offer and to the IPv6 offer, on
both floors, as whole exchanges.
"""

from __future__ import annotations

import pytest

from intergen import net_diagnostics
from intergen.tests.routing_suite import harness

INVENTORY = frozenset({"sshd.service", "nginx.service"})
WORDS = ("ok", "yes", "sure", "okay", "yeah")
WITHDRAWALS = ("actually no", "never mind", "on second thought, don't", "no thanks", "don't do that",
               "I changed my mind", "no, leave it")
HESITATIONS = ("wait", "hold on", "not now", "maybe later", "let me think about it")
# (the offer, the turn that stages it, its decline line)
OFFERS = (
    ("v4", "what is my public IP address, keep it local.",
     "No problem — I won't look it up."),
    ("v6", "What is my public IP address?",
     "No problem — I'll leave IPv6 out."),
)
NETWORK_PROGRAMS = ("dig", "host", "nslookup", "curl", "wget")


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


def _forms(word, item):
    return (f"{word.capitalize()}, {item}", f"{word.capitalize()}. {item[0].upper()}{item[1:]}")


def _exchange(h, first, reply):
    """The staging turn, then the reply's turn on the same conversation: what
    the person reads, every call that left the machine, the offers staged."""
    h.router.reset_conversation_state()
    h.router.route(first, decide_only=True)
    del h.calls[:]
    result = h.router.route(reply, decide_only=True)
    conv = h.router._conv
    sent = [c for c in h.calls if c[0] == "run_command"
            and str((c[1] or {}).get("command", "")).split(" ", 1)[0].rsplit("/", 1)[-1] in NETWORK_PROGRAMS]
    return {"reply": getattr(result, "text", "") or "", "sent": sent,
            "staged": getattr(conv, "pending_ipv6_offer", None)}


@pytest.mark.parametrize("word", WORDS)
@pytest.mark.parametrize("item", WITHDRAWALS)
@pytest.mark.parametrize("offer", OFFERS, ids=[o[0] for o in OFFERS])
def test_a_withdrawal_leaves_the_offer_and_sends_nothing(h, offer, item, word):
    _key, first, left = offer
    for reply in _forms(word, item):
        exchange = _exchange(h, first, reply)
        assert left in exchange["reply"], (reply, exchange["reply"])
        assert "Say yes" not in exchange["reply"], (reply, exchange["reply"])
        assert exchange["sent"] == [], (reply, exchange["sent"])
        assert exchange["staged"] is None, (reply, exchange["reply"])


@pytest.mark.parametrize("item", HESITATIONS)
@pytest.mark.parametrize("offer", OFFERS, ids=[o[0] for o in OFFERS])
def test_a_hesitation_keeps_the_offer_for_a_plain_yes(h, offer, item):
    _key, first, left = offer
    for reply in _forms("ok", item):
        exchange = _exchange(h, first, reply)
        assert "Say yes" in exchange["reply"], (reply, exchange["reply"])
        assert left not in exchange["reply"], (reply, exchange["reply"])
        assert exchange["sent"] == [], (reply, exchange["sent"])
        assert exchange["staged"] is not None, (reply, exchange["reply"])
