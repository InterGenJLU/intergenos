# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Ordinary writing stays text; an announced machine action stays distinct."""
import json
import unittest
from unittest import mock

from intergen import safety
from intergen.interfaces.types import Message, MessageRole, ToolResult
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)


def exchange(question, draft, *, locked, boundary, reading_output=None):
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, draft, locked=locked)
    messages = [Message(role=MessageRole.USER, content=question)]
    def fixed_reading(call, **kwargs):
        if reading_output is None or call.name not in {"system_info", "run_command"}:
            raise AssertionError("unexpected dispatch")
        return ToolResult(call_id=call.call_id, name=call.name, content=reading_output)

    with this_machine(router, route=True), mock.patch.object(
            type(router), "_summarize_memory", return_value=reading_output), mock.patch.object(
            router._tools, "execute", side_effect=fixed_reading) as execute:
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


class DefinitionAnswers(unittest.TestCase):
    def test_definitions_reach_the_answer_instead_of_a_how_to(self):
        cases = (
            ("What is a battery for?",
             "Your battery is an energy store that powers the device away from a charger."),
            ("What is a wifi network?",
             "A wifi network is a radio network that connects your devices."),
        )
        for locked in (True, False):
            for boundary in ("delivery", "route"):
                for question, draft in cases:
                    with self.subTest(locked=locked, boundary=boundary, question=question):
                        text, source, calls = exchange(question, draft, locked=locked,
                                                       boundary=boundary)
                        self.assertEqual(text, draft)
                        self.assertEqual(calls, [])

    def test_how_to_and_actual_state_questions_keep_their_routes(self):
        cases = (
            ("How do I check battery health?", "upower", "explain"),
            ("How do I connect to wifi?", "nmcli", "explain"),
        )
        for locked in (True, False):
            for question, fragment, wanted_source in cases:
                with self.subTest(locked=locked, question=question):
                    text, source, calls = exchange(question, "A general definition.",
                                                   locked=locked, boundary="route")
                    self.assertIn(fragment, text.lower())
                    self.assertNotEqual(text, "A general definition.")
                    if wanted_source is not None:
                        self.assertEqual(source, wanted_source)
                    self.assertEqual(calls, [])

    def test_an_actual_state_request_keeps_its_reader_route(self):
        for locked in (True, False):
            with self.subTest(locked=locked):
                text, source, calls = exchange(
                    "How much memory is available?", "There are 41 GiB of memory available.",
                    locked=locked, boundary="route", reading_output="41 GiB available")
                self.assertIn("41", text)
                self.assertGreater(len(calls), 0)


if __name__ == "__main__":
    unittest.main()
