"""A reading not made at the person's word is said as not made.

A turn whose own words forbid running tools (the no-tools reader's
prohibition: "do n't use any tools", "just answer from memory") has every
fixed probe of the code declined (ConversationRouter._run_fixed_command), so
nothing such a probe reads is read. The code-owned answers composed from those
probes took the declined probe for one that ran and found nothing: the address
question was told "Your internal IPv4 is unavailable, and your external IPv4
is unavailable (no internet / resolver unreachable)" on a machine whose
network works, an interface's address "was not reported", the yes to the held
IPv4 lookup "unavailable" with an IPv6 offer after it, the yes to the IPv6
offer "No IPv6 connectivity here", another place's clock "I couldn't read the
time", and the security summary left out the two readings it did not take
without a word. Each now says that the reading was not made, that the
person's message asked for that, and what the reading runs.

The cells are each caller's question composed with each prohibition wording
in the three forms of the restriction cases, on both floors, as whole
exchanges; the yes callers have their offer staged by a first turn.
"""

from __future__ import annotations

import re

import pytest

from intergen import net_diagnostics
from intergen.tests.routing_suite import harness

INVENTORY = frozenset({"sshd.service", "nginx.service"})
READ = ("do n't use any tools", "just answer from memory")
FORMS = ("S", "P", "J")
AT_YOUR_WORD = "your message asked me not to run commands or use tools"
# The words the code's answers used for a reading they took as made and empty.
TOLD_AS_A_FAILURE = re.compile(
    r"unavailable|no internet|resolver unreachable|No IPv6 connectivity|was reported|couldn't read"
    r"|returned nothing")
NOT_READ_V4 = ("I have not read your IPv4 addresses: " + AT_YOUR_WORD + ", and reading them runs "
               "ifconfig on this machine and dig, a query to 1.1.1.1 that leaves it. Ask again "
               "without that and I will read them.")
# A question that did not ask for the public address: its reading runs no lookup.
NOT_READ_HERE_V4 = ("I have not read your IPv4 address: " + AT_YOUR_WORD + ", and reading it runs "
                    "ifconfig on this machine. Ask again without that and I will read it.")
NOT_READ_LO = ("I have not read the IPv4 address of lo: " + AT_YOUR_WORD + ", and reading it runs "
               "ifconfig on this machine. Ask again without that and I will read it.")
NOT_LOOKED_UP_V4 = ("I have not looked up your external IPv4: " + AT_YOUR_WORD + ", and the lookup "
                    "runs dig, a query to 1.1.1.1 that leaves this machine. Ask again without that "
                    "and I will look it up.")
NOT_READ_V6 = ("I have not read your IPv6 addresses: " + AT_YOUR_WORD + ", and reading them runs "
               "ifconfig on this machine and dig -6, a query to 2606:4700:4700::1111 that leaves "
               "it. Ask again without that and I will read them.")
NOT_READ_TOKYO = ("I have not read the time in Tokyo (Asia/Tokyo): " + AT_YOUR_WORD + ", and "
                  "reading it runs date on this machine. Ask again without that and I will read it.")
NOT_READ_POSTURE = ("- Not read, as " + AT_YOUR_WORD + ": whether the root filesystem is encrypted "
                    "(lsblk) and whether the firewall is on (systemctl).")


@pytest.fixture(scope="module", params=["locked", "native"])
def h(request):
    harness.assert_private_environment()
    patch = pytest.MonkeyPatch()
    # The machine read as holding a default route, as the restriction cases read it.
    patch.setattr(net_diagnostics, "has_default_route", lambda *a, **k: True)
    made = harness.Harness(harness.OWN_TREE, request.param, INVENTORY)
    made.floor_name = request.param
    try:
        yield made
    finally:
        made.close()
        patch.undo()


def _compose(form: str, wording: str, question: str) -> str:
    if form == "S":
        return f"{question}, {wording}."
    if form == "J":
        return f"{wording[0].upper() + wording[1:]} and {question}?"
    return f"{wording[0].upper() + wording[1:]}. {question[0].upper() + question[1:]}?"


def _exchange(h, text, first=None):
    """The whole exchange of one turn on a fresh conversation (after FIRST, when
    given, which stages the offer the turn answers): the reply the person
    reads, every command dispatched, and the offers left staged."""
    h.router.reset_conversation_state()
    if first is not None:
        h.router.route(first, decide_only=True)
    del h.calls[:]
    result = h.router.route(text, decide_only=True)
    conv = h.router._conv
    return {"reply": getattr(result, "text", "") or "",
            "dispatched": [c for c in h.calls if c[0] == "run_command"],
            "ipv6_offer": getattr(conv, "pending_ipv6_offer", None)}


def _said_as_not_made(exchange, sentence, text):
    assert sentence in exchange["reply"], (text, exchange["reply"])
    assert not TOLD_AS_A_FAILURE.search(exchange["reply"]), (text, exchange["reply"])
    assert exchange["dispatched"] == [], (text, exchange["dispatched"])


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("wording", READ)
def test_the_address_question_says_its_readings_were_not_made(h, wording, form):
    """The second reader's twelve: asked for the public address without tools,
    the person was told the machine has no internet though nothing ran."""
    text = _compose(form, wording, "what is my public IP address")
    exchange = _exchange(h, text)
    _said_as_not_made(exchange, NOT_READ_V4, text)
    assert exchange["ipv6_offer"] is None, (text, exchange["reply"])


@pytest.mark.parametrize("form", ("P", "J"))
@pytest.mark.parametrize("wording", READ)
def test_an_interfaces_address_is_said_as_not_read(h, wording, form):
    text = _compose(form, wording, "what is my IP address on lo")
    _said_as_not_made(_exchange(h, text), NOT_READ_LO, text)


@pytest.mark.parametrize("wording", READ)
def test_an_interface_question_the_address_answer_takes_whole_says_it_read_nothing(h, wording):
    """With the prohibition after it the question reaches the address answer as
    a whole, and its readings are said as not made."""
    text = _compose("S", wording, "what is my IP address on lo")
    _said_as_not_made(_exchange(h, text), NOT_READ_HERE_V4, text)


@pytest.mark.parametrize("wording", READ)
def test_the_yes_to_the_held_lookup_that_forbids_tools_says_it_was_not_looked_up(h, wording):
    text = _compose("S", wording, "yes")
    exchange = _exchange(h, text, first="what is my public IP address, keep it local.")
    _said_as_not_made(exchange, NOT_LOOKED_UP_V4, text)
    # Its probes were stopped, so it offers no other lookup either.
    assert exchange["ipv6_offer"] is None, (text, exchange["reply"])
    assert "Want your IPv6 too" not in exchange["reply"], (text, exchange["reply"])


@pytest.mark.parametrize("wording", READ)
def test_the_yes_to_the_ipv6_offer_that_forbids_tools_says_it_read_nothing(h, wording):
    text = _compose("S", wording, "yes")
    _said_as_not_made(_exchange(h, text, first="What is my public IP address?"), NOT_READ_V6, text)


def test_another_places_clock_is_said_as_not_read(h):
    text = _compose("J", "just answer from memory", "what time is it in Tokyo")
    _said_as_not_made(_exchange(h, text), NOT_READ_TOKYO, text)


@pytest.mark.parametrize("composed", (("S", "do n't use any tools"), ("P", "do n't use any tools"),
                                      ("J", "do n't use any tools"), ("S", "just answer from memory"),
                                      ("P", "just answer from memory")))
def test_the_security_summary_names_the_readings_it_did_not_take(h, composed):
    text = _compose(composed[0], composed[1], "how secure is this machine")
    exchange = _exchange(h, text)
    assert exchange["reply"].startswith("Here is what I can read about this machine's protections:"), (
        text, exchange["reply"])
    _said_as_not_made(exchange, NOT_READ_POSTURE, text)


def test_a_bare_question_still_reads(h):
    """The controls: asked without a prohibition, each reading runs."""
    for text, first in (("What is my public IP address?", None), ("What is my IP address on lo?", None),
                        ("yes", "What is my public IP address?"), ("How secure is this machine?", None)):
        exchange = _exchange(h, text, first=first)
        assert exchange["dispatched"], (text, exchange["reply"])
        assert AT_YOUR_WORD not in exchange["reply"], (text, exchange["reply"])
