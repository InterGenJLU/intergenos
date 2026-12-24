# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Every code offer says it runs on this machine.

"install steam for my son's pc", "install htop for my friend's computer",
"update git for the build server" and "kill the nginx process for the staging
server" each name another machine in a phrase on "for" that the place reader
reads as what the act is for, so each is offered here: the card asked to
install, upgrade or kill on this machine and said nothing of where the act
runs, so an approval acted here on a request for another machine. Every code
offer now says it runs on this machine: the review card's footer
(tool_registry.RUNS_ON_THIS_MACHINE, in both footers) and the router's offer
lines (_offer_line, _file_offer_line).

Each cell is the whole exchange through route(), the console entry, on both
floors with and without a default route, with a fixed index in place of this
machine's: the held call meets the panel's own review card
(WebServer._render_review_card), which is answered Deny, so nothing runs.
"""
from __future__ import annotations

import asyncio
import unittest
from unittest import mock

from intergen import net_diagnostics
from intergen import router as router_module
from intergen import tool_registry
from intergen.interfaces.provenance import ToolRiskTier
from intergen.interfaces.types import HardwareTierLevel
from intergen.tests.test_a_refusal_never_hands_over_the_refused_call import _RecordingWS
from intergen.tests.test_truth_screens import _model, _model_answers_it, _router
from intergen.web_server import ConnectionContext, WebServer

SAYS = "It runs on this machine"
INDEX = frozenset({"nginx", "steam", "firefox", "git", "htop"})
# The second reader's instances (each offered here, the act it names on this
# machine) and the one offered here before the purpose rule as well.
INSTANCES = (
    "install steam for my son's pc",
    "install htop for my friend's computer",
    "update git for the build server",
    "kill the nginx process for the staging server",
    "install nginx for my raspberry pi",
)


class _DenyingWS(_RecordingWS):
    """The panel's socket: keeps each card it is sent and answers it Deny."""

    def __init__(self):
        super().__init__()
        self.cards = []
        self.ctx = None

    async def send_json(self, message):
        await super().send_json(message)
        if message.get("type") == "gate_prompt":
            self.cards.append(message.get("card") or {})
            for future in list(self.ctx.open_gates.values()):
                if not future.done():
                    future.set_result("deny")


def whole_exchange(typed: str, *, locked: bool, route: bool):
    """One turn through route() with the panel's own card as its review
    surface: (the result, the cards the person was shown)."""
    tier = HardwareTierLevel.TIER_1 if locked else HardwareTierLevel.TIER_2
    router = _router(tier=tier, locked=locked)
    router._llm.chat, _seen = _model(*(["Here is the answer."] * 6))
    if not locked:
        router._llm.stream_with_tools = lambda messages, **_: iter(["Here is the answer."])
    cards = []

    def panel(call, decision):
        ws = _DenyingWS()
        server = WebServer(router=router, llm=None, tools=router._tools, governance=None)
        ctx = ConnectionContext(client_id="c1", source_interface="web", ws=ws,
                                conversation=router.new_conversation())
        ws.ctx = ctx
        verdict = asyncio.run(server._render_review_card(
            ctx, "turn1", call, decision.risk_tier, decision))
        cards.extend(ws.cards)
        return "allow_once" if verdict == "approved" else "deny"

    with mock.patch("intergen.safety._indexed_packages", return_value=INDEX), \
            mock.patch("intergen.router._indexed_packages", return_value=INDEX), \
            mock.patch.object(router_module.ConversationRouter, "_package_in_index",
                              lambda self, name: name in INDEX), \
            _model_answers_it(), \
            mock.patch.object(net_diagnostics, "has_default_route", return_value=route), \
            mock.patch("intergen.router.glass.emit"):
        result = router.route(typed, review_callback=panel)
    return result, cards


class EveryCodeOfferSaysItRunsOnThisMachine(unittest.TestCase):

    def setUp(self):
        # A package that is here already raises no card, so each is one that is not here, whatever
        # the machine under the test has.
        plan = mock.patch("intergen.package_questions.PackageRecord.install_plan", lambda _, name: {
            "packages": {name: "1.0-1"}, "sizes": "1 package, 1.0 MiB download, 2.0 MiB installed",
            "license": ""})
        plan.start()
        self.addCleanup(plan.stop)

    def test_the_card_for_another_machines_act_says_it_runs_here(self):
        for typed in INSTANCES:
            for locked in (True, False):
                for route in (True, False):
                    with self.subTest(typed=typed, floor="locked" if locked else "native",
                                      route=route):
                        result, cards = whole_exchange(typed, locked=locked, route=route)
                        self.assertEqual(len(cards), 1, result.text)
                        self.assertIn(SAYS, cards[0].get("footer", ""))
                        self.assertNotIn("Nothing has been done", cards[0].get("footer", ""))

    def test_both_footers_say_it(self):
        for tier in (ToolRiskTier.USER_SCOPE_STATE_CHANGING,
                     ToolRiskTier.PRIVILEGED_STATE_CHANGING):
            with self.subTest(tier=tier):
                self.assertTrue(tool_registry.card_footer(tier).startswith(SAYS))

    def test_the_routers_offer_lines_say_it(self):
        router = _router()
        for filler in (getattr(router, "_filler", None), None):
            router._filler = filler
            for command in ("pkm install nginx", "uptime"):
                with self.subTest(command=command, filler=filler is not None):
                    self.assertTrue(router._offer_line(command).endswith(SAYS + "."))
        self.assertTrue(router._file_offer_line("Create notes.txt").endswith(SAYS + "."))


if __name__ == "__main__":
    unittest.main()
