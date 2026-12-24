# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An address lookup that was not made is told as not made.

The address answers ask an outside service for this machine's public address:
one fixed dig a family, and it leaves the machine. Once something from outside
has been read in the conversation, the registry shows such a call to the person
before it is sent (HELD FOR REVIEW).

A person who declined that card was then told "your external IPv4 is
unavailable (no internet / resolver unreachable)", and after the yes to the
IPv6 offer "your external IPv6 is unavailable" or "No IPv6 connectivity here".
Nothing had been asked, and the internet was there. A card nobody answered, and
a surface that can show none, read the same.

Such a lookup is now said as not made, with the registry's own reason, and with
what to do to have it made. No IPv6 offer follows it: its yes would raise the
same card. A lookup that ran and brought nothing is still told as unavailable.

The registry, its cards and the router here are the real ones; the commands are
stood in, so nothing leaves the machine.
"""

from __future__ import annotations

import os
import re
import tempfile
import unittest
from unittest import mock

from intergen import tool_registry
from intergen.interfaces.types import ToolResult
from intergen.router import _DIG_EXTERNAL_V4
from intergen.tests.test_router_executes_recognised_search import _build_router
from intergen.tools.run_command import RunCommandTool

# The public address by name: asked in so many words, it is looked up on its turn.
ASKED = "what is my public ip address?"
# The plain question, which looks it up as well or offers to.
ASKED_PLAINLY = "what is my ip address?"
V4, V6 = "93.184.215.14", "2606:2800:21f:cb07:6820:80da:af6b:8b2c"
IFCONFIG = ("enp5s0: flags=4163<UP,BROADCAST,RUNNING,MULTICAST>  mtu 1500\n"
            "        inet 192.0.2.17  netmask 255.255.255.0  broadcast 192.0.2.255\n"
            "        inet6 2001:db8::17  prefixlen 64  scopeid 0x0<global>\n")
WITHOUT_IPV6 = IFCONFIG.replace("2001:db8::17", "fe80::17")
# What the answers say of a lookup that ran and brought nothing.
TOLD_AS_A_FAILURE = re.compile(
    r"external IPv[46] is unavailable|no internet|resolver unreachable|No IPv6 connectivity"
    r"|returned nothing")
# Every answer to a card that runs nothing, and a surface with no card (None),
# each with the outcome the registry records for it.
NOT_RUN = {"deny": "denied", "deny_conversation": "deny_conversation",
           tool_registry.REVIEW_TIMED_OUT: tool_registry.REVIEW_TIMED_OUT,
           tool_registry.REVIEW_REFUSED: tool_registry.REVIEW_REFUSED,
           tool_registry.REVIEW_FAILED: tool_registry.REVIEW_FAILED,
           tool_registry.REVIEW_ENDED: tool_registry.REVIEW_ENDED,
           None: tool_registry.NO_REVIEW_UI}


def setUpModule() -> None:
    """The registry's records go to a state directory of these cases' own."""
    state = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(state.cleanup)
    env = mock.patch.dict(os.environ, {"XDG_STATE_HOME": state.name})
    env.start()
    unittest.addModuleCleanup(env.stop)


class _AConversation(unittest.TestCase):
    """The real router over the real registry, in a conversation that has read
    something from outside, so a lookup that leaves the machine is shown first."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.router, registry, _ = _build_router()
        del registry.execute        # the helper's recorder: the real chokepoint decides here

    def setUp(self) -> None:
        self.ran: list[str] = []
        self.cards: list[str] = []

        def stand_in(tool, arguments):
            command = arguments["command"]
            self.ran.append(command[:6])
            said = next((text for lead, text in self.printed.items() if command.startswith(lead)), "")
            return ToolResult(call_id="", name="run_command", content=said, success=bool(said))
        patch = mock.patch.object(RunCommandTool, "execute", stand_in)
        patch.start()
        self.addCleanup(patch.stop)
        self.a_new_conversation()

    def a_new_conversation(self) -> None:
        self.printed = {"/usr/sbin/ifconfig": IFCONFIG, "dig -4": f'"{V4}"\n', "dig -6": f'"{V6}"\n'}
        self.router.reset_conversation_state()
        self.router._conv.ingress_tracker.record_tool_call("web_search")

    def says(self, text: str, answer: "str | None") -> str:
        """What the person reads after ``text``, each card answered ``answer``."""
        del self.ran[:], self.cards[:]

        def card(call, _decision):
            self.cards.append(call.arguments["command"])
            return answer
        return self.router.route(text, review_callback=None if answer is None else card).text


class ALookupThatWasNotMadeIsToldAsNotMade(_AConversation):

    def assertToldAsNotMade(self, text: str, family: str, answer: "str | None") -> None:
        self.assertIn(f"I have not looked up your external {family}. ", text)
        self.assertIn(tool_registry._NOT_RUN_WHY[NOT_RUN[answer]], text)
        self.assertNotRegex(text, TOLD_AS_A_FAILURE)
        self.assertNotIn("dig -4" if family == "IPv4" else "dig -6", self.ran)
        self.assertEqual(len(self.cards), 0 if answer is None else 1)
        # Its yes would raise the same card.
        self.assertNotIn("Want your IPv6 too?", text)
        self.assertIsNone(self.router._conv.pending_ipv6_offer)

    def test_the_plain_question_or_the_yes_to_its_offer(self):
        for answer in NOT_RUN:
            with self.subTest(answer=answer):
                self.a_new_conversation()
                text = self.says(ASKED_PLAINLY, answer)
                if "I have not looked up your external IPv4. " not in text:
                    self.assertEqual((self.cards, [run for run in self.ran if "dig" in run]), ([], []))
                    text = self.says("yes", answer)
                self.assertToldAsNotMade(text, "IPv4", answer)

    def test_the_address_question(self):
        for answer in NOT_RUN:
            with self.subTest(answer=answer):
                self.a_new_conversation()
                text = self.says(ASKED, answer)
                self.assertToldAsNotMade(text, "IPv4", answer)
                self.assertIn("Your internal IPv4 is 192.0.2.17.", text)

    def test_the_yes_to_a_held_lookup(self):
        for answer in NOT_RUN:
            with self.subTest(answer=answer):
                self.a_new_conversation()
                self.assertIn("Say yes and I will look it up.",
                              self.says("what is my public IP address, keep it local.", answer))
                self.assertToldAsNotMade(self.says("yes", answer), "IPv4", answer)

    def test_the_yes_to_the_ipv6_offer(self):
        for answer in NOT_RUN:
            for ifconfig, internal in ((IFCONFIG, "Your internal IPv6 is 2001:db8::17."),
                                       (WITHOUT_IPV6, "Your internal IPv6 is unavailable.")):
                with self.subTest(answer=answer, internal=internal):
                    self.a_new_conversation()
                    self.printed["/usr/sbin/ifconfig"] = ifconfig
                    self.assertIn("Want your IPv6 too?", self.says(ASKED, "allow_once"))
                    text = self.says("yes", answer)
                    self.assertToldAsNotMade(text, "IPv6", answer)
                    self.assertIn(internal, text)

    def test_each_way_out_is_named_and_no_other_refusal_promises_one(self):
        again = "Ask for your IP address again and allow the card, and I will look it up."
        anew = "Ask for your IP address in a new conversation and I will look it up."
        for answer, outcome in NOT_RUN.items():
            with self.subTest(answer=answer):
                self.a_new_conversation()
                self.assertTrue(self.says(ASKED, answer).endswith(
                    anew if outcome in ("deny_conversation", tool_registry.NO_REVIEW_UI) else again))
        from intergen.router import _the_lookup_not_made
        self.assertEqual(
            _the_lookup_not_made("IPv4", ToolResult(call_id="", name="run_command", content="", success=False,
                                                    executed=False, outcome="egress_blocked")),
            "I have not looked up your external IPv4. It would have sent content off this machine that the "
            "outbound check stopped, so nothing ran.")

    def test_the_whole_reply_as_a_person_reads_it(self):
        self.assertEqual(
            self.says(ASKED, "deny"),
            "Your internal IPv4 is 192.0.2.17. I have not looked up your external IPv4. You declined "
            "it at the review card, so I didn't run it. Ask for your IP address again and allow the "
            "card, and I will look it up.")


class WhatTheReplySaysToDoHasTheLookupMade(_AConversation):

    def test_asked_again_and_allowed_after_a_declined_card(self):
        self.assertIn("Ask for your IP address again and allow the card, and I will look it up.",
                      self.says(ASKED, "deny"))
        self.assertIn(f"your external IPv4 is being reported as {V4}", self.says(ASKED, "allow_once"))

    def test_asked_again_and_allowed_after_a_declined_ipv6_card(self):
        self.says(ASKED, "allow_once")
        self.assertIn("Ask for your IP address again, say yes to the IPv6 and allow the card, and I will "
                      "look it up.", self.says("yes", "deny"))
        self.says(ASKED, "allow_once")
        self.assertIn(f"your external IPv6 is being reported as {V6}", self.says("yes", "allow_once"))

    def test_a_new_conversation_after_a_no_for_the_whole_conversation(self):
        self.assertIn("Ask for your IP address in a new conversation and I will look it up.",
                      self.says(ASKED, "deny_conversation"))
        # In this conversation the no stands: no card, and nothing is looked up.
        self.assertIn("I have not looked up your external IPv4. ", self.says(ASKED, "allow_once"))
        self.assertEqual(self.cards, [])
        self.router.reset_conversation_state()
        self.assertIn(f"your external IPv4 is being reported as {V4}", self.says(ASKED, "allow_once"))

    def test_a_new_conversation_after_a_no_to_every_ipv6_lookup(self):
        self.says(ASKED, "allow_once")
        self.assertIn("Ask for your IP address in a new conversation and say yes to the IPv6, and I will "
                      "look it up.", self.says("yes", "deny_conversation"))
        self.router.reset_conversation_state()
        self.says(ASKED, "allow_once")
        self.assertIn(f"your external IPv6 is being reported as {V6}", self.says("yes", "allow_once"))


class ALookupThatRanIsToldAsItRan(_AConversation):

    def test_the_address_it_brought(self):
        text = self.says(ASKED, "allow_once")
        self.assertIn(f"your external IPv4 is being reported as {V4}", text)
        self.assertIn("Want your IPv6 too?", text)
        self.assertIn(f"your external IPv6 is being reported as {V6}", self.says("yes", "allow_once"))

    def test_nothing_came_back(self):
        del self.printed["dig -4"], self.printed["dig -6"]
        text = self.says(ASKED, "allow_once")
        self.assertIn("your external IPv4 is unavailable (no internet / resolver unreachable)", text)
        self.assertIn("dig -4", self.ran)
        self.assertIn("your external IPv6 is unavailable", self.says("yes", "allow_once"))
        self.assertIn("dig -6", self.ran)

    def test_a_refusal_is_not_kept_for_the_next_question(self):
        self.says(ASKED, "deny")
        self.assertEqual(self.router._fixed_command_refused(_DIG_EXTERNAL_V4).outcome, "denied")
        self.says("hello", "deny")
        self.assertIsNone(self.router._fixed_command_refused(_DIG_EXTERNAL_V4))
        del self.printed["dig -4"]
        text = self.says(ASKED, "allow_once")
        self.assertIn("your external IPv4 is unavailable (no internet / resolver unreachable)", text)
        self.assertNotIn("I have not looked up", text)


if __name__ == "__main__":
    unittest.main()
