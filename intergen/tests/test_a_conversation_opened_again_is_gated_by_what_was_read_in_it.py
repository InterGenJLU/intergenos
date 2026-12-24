# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A conversation opened again is gated by what was read in it before.

THE DEFECT. A call that sends something off the machine runs without a card
only when nothing from outside was read in the conversation. That mark lived in
memory alone. Leaving a conversation (another one opened, a new one, the page
closed) saved its messages without the mark, and opening it again loaded them
back before the model with the mark empty: a lookup, an outside tool's call and
a screenshot the model chose were held before the closing and ran after it with
no card.

THE RULE PINNED HERE. The mark, and the names a write's card gives what was
read, are kept in the conversation's own file and set again when it is opened. A
file that keeps none (an earlier version wrote it) does not show that nothing
was read: the mark is set for it, and the card says that it is not known.
"""

from __future__ import annotations

import asyncio
import copy
import json
import tempfile
import unittest
from pathlib import Path

from intergen import tool_registry
from intergen.interfaces.provenance import ConversationTrustState, Provenance
from intergen.interfaces.types import Message, MessageRole, ToolCall, ToolResult
from intergen.session_manager import SessionManager
from intergen.tests.test_the_card_of_a_write_shows_the_text_it_asks_a_yes_for import (
    PAGE, on_the_server, searched, the_card)

FIRST = "session_aaaaaaaa"
#: The calls the mark alone holds, by the label that runs them without it.
LEAVING = (("run_command", {"command": "dig example.org"}, Provenance.USER_DIRECT),
           ("mcp_srv_tool", {"q": "x"}, Provenance.USER_DIRECT),
           ("take_screenshot", {"source": "screenshot"}, Provenance.USER_IMPLIED))


class OpenedAgain(unittest.TestCase):
    def setUp(self):
        kept = tempfile.TemporaryDirectory(prefix="s-")
        self.addCleanup(kept.cleanup)
        self.kept = Path(kept.name)
        self.server, self.ctx = on_the_server(SessionManager(self.kept))
        self.ctx.current_session_id = FIRST
        self.ctx.session_history.append(Message(role=MessageRole.USER, content="read how-to.txt"))

    def _call(self, name, arguments, label=Provenance.USER_DIRECT, answer="deny", tracker=None):
        """Whether the person was asked before the call."""
        from intergen.tools.read_file import ReadFileTool
        from intergen.tools.run_command import RunCommandTool
        from intergen.tools.take_screenshot import TakeScreenshotTool
        registry = tool_registry.ToolRegistry()
        for tool in (ReadFileTool(), RunCommandTool(), TakeScreenshotTool()):
            tool.execute = lambda _a, _n=tool.name: ToolResult(call_id="c", name=_n, content="words", success=True)
            registry.register(tool)
        registry.register_external(name="mcp_srv_tool", schema=None, handler=lambda _a: "words",
                                   system_prompt_rule="an outside tool")
        asked = []
        registry.execute(
            ToolCall(name=name, arguments=arguments, call_id="c", source_of_request=label),
            ingress_tracker=tracker or self.ctx.conversation.ingress_tracker,
            trust_state=self.ctx.conversation.trust_state if answer != "deny" else ConversationTrustState(),
            review_callback=lambda *card: asked.append(card) or answer)
        return bool(asked)

    def _asked(self):
        # Each on a copy: a call that runs brings an answer from outside in itself.
        return {name: self._call(name, arguments, label,
                                 tracker=copy.deepcopy(self.ctx.conversation.ingress_tracker))
                for name, arguments, label in LEAVING}

    def _leave_and_open(self):
        asyncio.run(self.server._handle_new_session(self.ctx, {}))
        self.assertEqual(self._asked(), {name: False for name, *_ in LEAVING}, "the new conversation read nothing")
        asyncio.run(self.server._handle_switch_session(self.ctx, {"session_id": FIRST}))
        self.assertEqual(self.ctx.session_history[0].content, "read how-to.txt")

    def test_what_was_held_before_the_closing_is_held_after_it(self):
        self._call("read_file", {"path": "~/how-to.txt"})
        held = {name: True for name, *_ in LEAVING}
        self.assertEqual(self._asked(), held)
        self._leave_and_open()
        self.assertEqual(self._asked(), held)
        self._leave_and_open()
        self.assertEqual(self._asked(), held, "opened a second time")

    def test_an_answer_for_the_conversation_does_not_come_back(self):
        self._call("read_file", {"path": "~/how-to.txt"})
        name, arguments, label = LEAVING[0]
        for asked in (True, False):
            self.assertEqual(self._call(name, arguments, label, "allow_conversation"), asked)
        self._leave_and_open()
        self.assertTrue(self._call(name, arguments, label, "allow_conversation"))

    def _card_says(self):
        return the_card(tracker=self.ctx.conversation.ingress_tracker)[1].read_before

    def test_the_card_of_a_write_still_names_what_was_read(self):
        the_card(before=[searched()], tracker=self.ctx.conversation.ingress_tracker)
        before = self._card_says()
        self.assertIn(f"the web page “{PAGE}”", before)
        self._leave_and_open()
        self.assertEqual(self._card_says(), before)

    def test_where_nothing_was_read_nothing_more_is_held(self):
        self._leave_and_open()
        self.assertEqual(self._card_says(), "")
        self.assertEqual(self._asked(), {name: False for name, *_ in LEAVING})

    def test_a_file_that_keeps_no_mark_is_held(self):
        self._leave_and_open()
        asyncio.run(self.server._handle_new_session(self.ctx, {}))
        saved = self.kept / f"{FIRST}.json"
        record = json.loads(saved.read_text())
        for unread in (None, "words", {"tools": "x", "read": 3}, {"tools": [], "read": [["file"]]}):
            record.pop("ingress", None)
            if unread is not None:
                record["ingress"] = unread
            saved.write_text(json.dumps(record))
            asyncio.run(self.server._handle_switch_session(self.ctx, {"session_id": FIRST}))
            with self.subTest(kept=unread):
                self.assertEqual(self._asked(), {name: True for name, *_ in LEAVING})
                self.assertIn("not known, for it was saved without a list", self._card_says())
            self.ctx.current_session_id = "session_bbbbbbbb"


if __name__ == "__main__":
    unittest.main()
