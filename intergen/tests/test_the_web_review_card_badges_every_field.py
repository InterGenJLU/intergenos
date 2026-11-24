# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The web review card's fields are badged at the server.

THE DEFECT. The review card the server sends (WebServer._render_review_card,
the one card of the browser, of the panel, which is the same page in a WebKit
view, and of the console) carried the act's sentence, its command line and the
gate's reason as they were. The page escapes HTML and nothing else, so a
right-to-left override in a path reached the person's eye reordered, and a
zero-width or tag character not at all; the branded desktop dialog badges the
same fields with the display sanitizer.

THE RULE PINNED HERE. The card's what, command and reason are the display
sanitizer's text (consent_dialog_sanitize.sanitize_for_display), for a
character of each class it badges; an ordinary card is byte-equal to before;
the call is untouched. Fired through _render_review_card with a socket that
records the frame and answers the card's own Deny.
"""

from __future__ import annotations

import asyncio
import unittest
from types import SimpleNamespace

from intergen import tool_registry, web_server
from intergen.interfaces.provenance import DispatchDecision, Provenance
from intergen.interfaces.types import ToolCall

CLASSES = {
    "bidi control": "‮",
    "zero-width": "​",
    "C0 control": "\x1b",
    "C1 control": "\x9b",
    "format": "\U000e0041",
    "private use": "",
    "line separator": " ",
    "paragraph separator": " ",
}


def badge(ch: str) -> str:
    return f"〈U+{ord(ch):04X}〉"


def card_frame(call, reason="held for review"):
    frames = []
    ctx = SimpleNamespace(open_gates={}, gate_stops={}, gate_end_reasons={}, client_id="t", ws=None)

    class Socket:
        async def send_json(self, msg):
            frames.append(msg)
            if msg.get("type") == "gate_prompt":
                ctx.open_gates[msg["tool_call_id"]].set_result("deny")

    ctx.ws = Socket()
    decision = DispatchDecision(action="hold_for_review", effective_provenance=Provenance.USER_DIRECT,
                                needs_pkexec=False, reason=reason)
    tier = tool_registry._classify_risk_tier(tool_registry._builtin_tool(call.name), call.arguments, call.name)
    stub = SimpleNamespace(_card_action_description=web_server.WebServer._card_action_description)
    answer = asyncio.run(web_server.WebServer._render_review_card(
        stub, ctx, "turn", call, tier, decision, precise=True, card_id="card"))
    assert answer == "denied", answer
    return next(f for f in frames if f.get("type") == "gate_prompt")


class TheCardsFieldsAreBadged(unittest.TestCase):
    def test_the_act_its_command_line_and_the_reason(self):
        for name, ch in CLASSES.items():
            call = ToolCall(name="run_command", arguments={"command": f"/usr/bin/touch cmd{ch}CMD"},
                            call_id="card", source_of_request=Provenance.INGRESS_DERIVED)
            card = card_frame(call, reason=f"rea{ch}REA")["card"]
            with self.subTest(cls=name):
                for field in ("what", "command", "reason"):
                    self.assertNotIn(ch, card[field])
                self.assertIn(f"cmd{badge(ch)}CMD", card["what"])
                self.assertIn(f"cmd{badge(ch)}CMD", card["command"])
                self.assertIn(f"rea{badge(ch)}REA", card["reason"])

    def test_a_writes_path(self):
        for name, ch in CLASSES.items():
            call = ToolCall(name="write_file", arguments={"path": f"~/notes{ch}txt.sh", "content": "x"},
                            call_id="card", source_of_request=Provenance.INGRESS_DERIVED)
            card = card_frame(call)["card"]
            with self.subTest(cls=name):
                self.assertNotIn(ch, card["what"] + card["command"])
                self.assertIn(f"notes{badge(ch)}txt.sh", card["what"])


class WhatIsShownIsWhatIsSent(unittest.TestCase):
    def test_an_ordinary_card_is_the_registrys_description(self):
        call = ToolCall(name="run_command", arguments={"command": "/usr/bin/touch notes"}, call_id="card",
                        source_of_request=Provenance.USER_DIRECT)
        card = card_frame(call, reason="Behavior matrix: review")["card"]
        what, command = tool_registry.card_action_description(call)
        self.assertEqual((card["what"], card["command"], card["reason"]),
                         (what, command, "Behavior matrix: review"))

    def test_showing_the_card_leaves_the_call_as_asked(self):
        for name, ch in CLASSES.items():
            arguments = {"command": f"/usr/bin/touch cmd{ch}CMD"}
            call = ToolCall(name="run_command", arguments=dict(arguments), call_id="card",
                            source_of_request=Provenance.USER_DIRECT)
            frame = card_frame(call)
            with self.subTest(cls=name):
                self.assertEqual(call.arguments, arguments)
                self.assertEqual(frame["tool_name"], "run_command")


if __name__ == "__main__":
    unittest.main()
