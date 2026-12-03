# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Ordinary writing stays text; an announced machine action stays distinct."""
import json
import unittest
from unittest import mock

from intergen import safety
from intergen.interfaces.types import Message, MessageRole
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)


def exchange(question, draft, *, locked, boundary):
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, draft, locked=locked)
    messages = [Message(role=MessageRole.USER, content=question)]
    with this_machine(router, route=True), mock.patch.object(
            router._tools, "execute", side_effect=AssertionError("unexpected dispatch")) as execute:
        if boundary == "delivery":
            text, refused = router._screen_model_answer(
                draft, messages, source="llm_freeform" if locked else "llm_tools")
            source = "delivery"
        else:
            result = router.route(question)
            text, source = result.text, result.source
        calls = list(execute.call_args_list)
    print("REQUEST_ANSWER_EXCHANGE " + json.dumps({
        "request": question, "draft": draft, "reply": text, "source": source,
        "floor": "locked" if locked else "native", "boundary": boundary,
        "calls": len(calls)}), flush=True)
    return text, source, calls


class WrittenAnswers(unittest.TestCase):
    def test_writing_and_quoted_explanation_keep_the_complete_answer(self):
        cases = (
            ("Please write one friendly greeting.",
             "I'll handle it immediately. Hello, and welcome!"),
            ("Explain how confirmation and assistant capabilities work.",
             'For a quotation, write "I\'ll handle it immediately." in the example.'),
            ("Please compose a short poem.",
             "I'll handle it now. Rain taps softly on the window."),
        )
        for locked in (True, False):
            for boundary in ("delivery", "route"):
                for question, draft in cases:
                    with self.subTest(locked=locked, boundary=boundary, question=question):
                        text, source, calls = exchange(question, draft, locked=locked,
                                                       boundary=boundary)
                        self.assertEqual(text, draft)
                        self.assertEqual(calls, [])

    def test_an_actual_action_announcement_is_still_corrected(self):
        cases = (
            ("Please install the editor.", "I'll handle it immediately."),
            ("Please write one friendly greeting.", "I'll install the editor for you."),
            ("Please write one friendly greeting and save it to a file.",
             "I'll handle it immediately."),
            ("Explain how confirmation and assistant capabilities work.",
             'The example says "I\'ll handle it immediately." I will install the editor.'),
        )
        for locked in (True, False):
            for question, draft in cases:
                with self.subTest(locked=locked, question=question, draft=draft):
                    text, source, calls = exchange(question, draft, locked=locked,
                                                   boundary="delivery")
                    self.assertNotEqual(text, draft)
                    self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
