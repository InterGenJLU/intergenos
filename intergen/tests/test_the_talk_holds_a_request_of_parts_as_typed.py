# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A request of several parts stands in the talk as the person typed it.

The defect class: each part of a split request wrote its exchange under the part's own words. What opened the request
is in none of the parts, so after "this is for a child, and how much ibuprofen is safe, and restart sshd" the next
question, "and how often can that be taken?", reached the model with no child in anything it was given.

THE TEST THAT FINDS THIS CLASS: such a request through route() on both floors, then a question behind it: what the
talk holds, and every message the model is handed for the second turn.
"""

from __future__ import annotations

import unittest
from unittest import mock

from intergen.interfaces.types import MessageRole, ToolResult
from intergen.tests.whole_exchange_on_this_machine import router_without_a_model, the_model_drafts, this_machine

DRAFT = "The model wrote this sentence, and nothing on the machine was asked for by it at all, whatever it says."
FOR_A_CHILD = "this is for a child, and how much ibuprofen is safe, and restart sshd"


class TheTalkHoldsARequestOfPartsAsTyped(unittest.TestCase):

    def _talk(self, locked, *texts):
        """The router behind the turns, each turn's result, and what the model was handed in the last turn."""
        router, handed = router_without_a_model(locked=locked), []
        router._read_service_unit = lambda name, **_kw: ("known", name, "")
        router._tools.execute = lambda call, **_kw: ToolResult(call_id=call.call_id, name=call.name, content="done")
        results = []
        for text in texts:
            the_model_drafts(router, DRAFT, locked=locked)
            handed.clear()
            chat, stream = router._llm.chat, getattr(router._llm, "stream_with_tools", None)

            def kept(call, handed=handed):
                def with_the_messages(messages, **kw):
                    handed.append(" / ".join(m.content for m in messages if m.role == MessageRole.USER))
                    return call(messages, **kw)
                return with_the_messages
            router._llm.chat = kept(chat)
            if not locked:
                router._llm.stream_with_tools = kept(stream)
            with this_machine(router, route=True), \
                    mock.patch("intergen.safety.shutil.which", side_effect=lambda name, *_a, **_k: f"/usr/bin/{name}"):
                results.append(router.route(text))
        return router, results, handed

    def test_the_talk_holds_the_message_and_the_whole_reply_once(self):
        for locked in (True, False):
            for text in (FOR_A_CHILD, "okay, and restart sshd", "what time is it, and restart sshd"):
                with self.subTest(text=text, locked=locked):
                    router, (result,), _handed = self._talk(locked, text)
                    self.assertTrue(result.handled)
                    self.assertEqual([(m.role, m.content) for m in router._conv.history],
                                     [(MessageRole.USER, text), (MessageRole.ASSISTANT, result.text)])
                    self.assertEqual(router._conv.transcript, [(text, result.text)])

    def test_the_next_question_is_asked_with_what_opened_the_request(self):
        for locked in (True, False):
            with self.subTest(locked=locked):
                _router, _results, handed = self._talk(locked, FOR_A_CHILD, "and how often can that be taken?")
                self.assertTrue(handed, "the model was asked nothing")
                for messages in handed:
                    self.assertIn("this is for a child", messages)

    def test_the_turn_before_it_stays(self):
        for locked in (True, False):
            with self.subTest(locked=locked):
                router, results, _handed = self._talk(locked, "restart sshd", FOR_A_CHILD)
                self.assertEqual([m.content for m in router._conv.history],
                                 ["restart sshd", results[0].text, FOR_A_CHILD, results[1].text])


if __name__ == "__main__":
    unittest.main()
