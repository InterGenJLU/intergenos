# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Coordinated words requested as text remain in the writing request."""
import json
import unittest
from unittest import mock
from intergen.decomposer import analyze_query, count_actions, split_compound
from intergen.interfaces.types import HardwareTierLevel, MessageRole
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)

WRITING = (
    ("Write instructions to install mpv and update Wine.",
     "Install mpv and update Wine with the package manager. Nothing has run."),
    ("Write a sentence that says install mpv and update Wine.",
     "Install mpv and update Wine."),
)
ACTS = (
    "Install mpv and update Wine.",
    "Write instructions to install mpv. Then update Wine.",
)


class CoordinatedTextRequests(unittest.TestCase):
    def test_the_writing_request_has_one_action_on_each_floor(self):
        for tier in (HardwareTierLevel.TIER_1, HardwareTierLevel.TIER_2):
            for question, _ in WRITING:
                with self.subTest(tier=tier, question=question):
                    result = analyze_query(question, tier, record=False)
                    print("WRITING_DECOMPOSITION " + json.dumps({
                        "tier": tier.value, "request": question,
                        "compound": result.is_compound, "needs": result.needs_decomposition,
                        "actions": count_actions(question), "parts": split_compound(question)}), flush=True)
                    self.assertFalse(result.needs_decomposition)
                    self.assertEqual(count_actions(question), 1)
                    self.assertEqual(split_compound(question), [question])

    def test_an_independent_action_keeps_its_split(self):
        for tier in (HardwareTierLevel.TIER_1, HardwareTierLevel.TIER_2):
            for question in ACTS:
                with self.subTest(tier=tier, question=question):
                    result = analyze_query(question, tier, record=False)
                    self.assertTrue(result.needs_decomposition)
                    self.assertEqual(len(result.sub_queries), 2)

    def test_whole_exchanges_preserve_text_and_distinguish_the_action(self):
        for locked in (True, False):
            for question, draft, writing in (
                    *[(q, d, True) for q, d in WRITING],
                    *[(q, "The first request is noted.", False) for q in ACTS]):
                with self.subTest(locked=locked, question=question):
                    router = router_without_a_model(locked=locked)
                    the_model_drafts(router, draft, locked=locked)
                    messages = []
                    chat, stream = router._llm.chat, router._llm.stream_with_tools
                    def record_chat(msgs, **kwargs):
                        messages.extend(m.content for m in msgs if m.role == MessageRole.USER)
                        return chat(msgs, **kwargs)
                    def record_stream(msgs, **kwargs):
                        messages.extend(m.content for m in msgs if m.role == MessageRole.USER)
                        return stream(msgs, **kwargs)
                    with this_machine(router, route=True), mock.patch.object(
                            router._llm, "chat", side_effect=record_chat), mock.patch.object(
                            router._llm, "stream_with_tools", side_effect=record_stream), mock.patch.object(
                            router._tools, "execute", side_effect=AssertionError("unexpected dispatch")) as execute:
                        result = router.route(question)
                        pending = router._conv.pending_action_offer
                    print("COORDINATED_TEXT_EXCHANGE " + json.dumps({
                        "floor": "locked" if locked else "native", "request": question,
                        "draft": draft, "reply": result.text, "source": result.source,
                        "model_user_messages": messages, "offer": pending,
                        "calls": execute.call_count, "writing": writing}), flush=True)
                    execute.assert_not_called()
                    if writing:
                        self.assertIn(question, messages)
                        self.assertEqual(result.text, draft)
                        self.assertIsNone(pending)
                    else:
                        self.assertIsNotNone(pending)
                        self.assertEqual(pending[1], "manage_packages")


if __name__ == "__main__":
    unittest.main()
