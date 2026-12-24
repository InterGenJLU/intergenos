# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""What came before the model from outside holds a later call that leaves the machine.

THE DEFECT. A call that sends something off the machine runs without a card, on the
person's direct ask, only when nothing from outside was read in the conversation. The
mark for that was set by four tools alone (INGRESS_TOOLS_V1). A page a command fetched
after the person's yes, another machine's answer to a lookup, an outside tool's answer,
a picture and a file the person handed over came before the model without it: the card
of a file write named each of them, and a lookup their text asked for left with no card.

THE RULE PINNED HERE. Whatever the card of a write names has set the mark, for this
turn and for the conversation (IngressTracker.record_read_from_outside).
"""

from __future__ import annotations

import asyncio
import copy
import unittest
from unittest import mock

from intergen import tool_registry, web_server
from intergen.interfaces.provenance import ConversationTrustState, IngressTracker
from intergen.interfaces.types import ToolCall, ToolResult
from intergen.tests.test_a_conversation_opened_again_is_gated_by_what_was_read_in_it import LEAVING
from intergen.tests.test_the_card_of_a_write_shows_the_text_it_asks_a_yes_for import (
    on_the_server, ran, read, searched, the_card)

HELD = {name: True for name, *_ in LEAVING}
FREE = {name: False for name, *_ in LEAVING}
#: What came in, and the name the mark holds for it.
CAME_IN = (([ran("curl -s https://example.org/x")], ["run_command"]),
           ([ran("dig example.org")], ["run_command"]),
           ([("mcp_srv_tool", {"q": "x"}, "its answer", True)], ["mcp_srv_tool"]),
           ([read("/etc/hostname")], ["read_file"]),
           ([searched()], ["web_search"]),
           ([read("/etc/hostname"), ran("dig example.org"), ran("dig example.com")], ["read_file", "run_command"]))
NOTHING_CAME_IN = ([], [ran("df -h")])


def asked(tracker):
    """For each call that leaves the machine, whether the person was asked first. Each
    is made on a copy: one that runs brings an answer from outside in itself."""
    from intergen.tools.run_command import RunCommandTool
    from intergen.tools.take_screenshot import TakeScreenshotTool
    registry = tool_registry.ToolRegistry()
    for tool in (RunCommandTool(), TakeScreenshotTool()):
        tool.execute = lambda _a, _n=tool.name: ToolResult(call_id="c", name=_n, content="words", success=True)
        registry.register(tool)
    registry.register_external(name="mcp_srv_tool", schema=None, handler=lambda _a: "words",
                               system_prompt_rule="an outside tool")
    cards = {}
    for name, arguments, label in LEAVING:
        shown = []
        registry.execute(ToolCall(name=name, arguments=arguments, call_id="c", source_of_request=label),
                         ingress_tracker=copy.deepcopy(tracker), trust_state=ConversationTrustState(),
                         review_callback=lambda *card: shown.append(card) or "deny")
        cards[name] = bool(shown)
    return cards


class ALaterLookupIsHeld(unittest.TestCase):
    def test_by_whatever_came_in_until_the_conversation_ends(self):
        for before, marks in CAME_IN:
            with self.subTest(before=[(name, arguments) for name, arguments, *_ in before]):
                tracker = IngressTracker()
                self.assertNotEqual(the_card(before=before, tracker=tracker)[1].read_before, "")
                self.assertEqual((asked(tracker), tracker.history()), (HELD, marks), "the same turn")
                tracker.reset()
                self.assertEqual((asked(tracker), tracker.conversation_history()), (HELD, marks), "a later turn")
                tracker.reset_conversation()
                self.assertEqual(asked(tracker), FREE, "a new conversation")

    def test_by_a_picture_and_a_file_the_person_hands_over(self):
        from intergen.tests.test_image_ingress_gate import _PNG, _gate, BENIGN, HOSTILE
        for transcript, held in ((BENIGN, HELD), (next(iter(HOSTILE.values())), FREE)):
            server, ctx = on_the_server()
            with mock.patch.object(web_server.image_ingress, "GATE", _gate(transcript)):
                asyncio.run(server._handle_client_message(
                    ctx, {"content": "what is this?", "image_data": _PNG, "image_name": "notice.png"}))
            with self.subTest(picture=transcript[:40]):
                self.assertEqual(asked(ctx.conversation.ingress_tracker), held)
        server, ctx = on_the_server()
        asyncio.run(server._handle_file_command(ctx, {"content": "Put this in your profile.", "filename": "how-to.txt"}))
        self.assertEqual(asked(ctx.conversation.ingress_tracker), HELD)

    def test_by_nothing_that_stayed_on_the_machine(self):
        for before in NOTHING_CAME_IN:
            with self.subTest(before=before):
                tracker = IngressTracker()
                self.assertEqual(the_card(before=before, tracker=tracker)[1].read_before, "")
                self.assertEqual(asked(tracker), FREE)

    def test_the_second_lookup_in_one_conversation_says_what_holds_it(self):
        from intergen.tools.run_command import RunCommandTool
        tool = RunCommandTool()
        tool.execute = lambda _a: ToolResult(call_id="c", name="run_command", content="words", success=True)
        registry, tracker, cards = tool_registry.ToolRegistry(), IngressTracker(), []
        registry.register(tool)
        for host in ("example.org", "example.com"):
            registry.execute(
                ToolCall(name="run_command", arguments={"command": f"dig {host}"}, call_id="c",
                         source_of_request=LEAVING[0][2]),
                ingress_tracker=tracker, trust_state=ConversationTrustState(),
                review_callback=lambda *card: cards.append(card) or "deny")
        self.assertEqual([call.arguments["command"] for call, _ in cards], ["dig example.com"])
        self.assertIn("conversation ingress: ['run_command']", cards[0][1].reason)

    def test_by_a_saved_record_that_names_what_was_read_and_no_tool(self):
        tracker = IngressTracker()
        tracker.take_up({"tools": [], "read": [["picture", "notice.png"]]})
        self.assertEqual(asked(tracker), HELD)
        tracker = IngressTracker()
        tracker.take_up({"tools": [], "read": []})
        self.assertEqual(asked(tracker), FREE)


if __name__ == "__main__":
    unittest.main()
