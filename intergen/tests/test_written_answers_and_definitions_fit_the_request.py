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


class DescribedTextAnswers(unittest.TestCase):
    def test_a_described_text_reaches_the_model_and_is_delivered(self):
        cases = (
            ("X01", "write a one-liner that goes into my crontab", "0 12 * * * /usr/bin/true"),
            ("X02", "write a poem that goes in the message of the day file", "Welcome to a bright new day."),
            ("X03", "create a function that loads in my bashrc", "greet() { printf '%s\\n' hello; }"),
            ("X04", "write a script that lives in /etc/cron.daily", "#!/bin/sh\nprintf '%s\\n' ready"),
            ("X13", "write a one-liner which deletes files in /tmp",
             "find /tmp -maxdepth 1 -type f -name '*.example' -delete"),
            ("X14", "write a program which runs from my crontab", "print('ready')"),
            ("Y03", "write a python script that renames the files in my pictures folder",
             "from pathlib import Path\nfor p in Path('Pictures').iterdir():\n    if p.is_file():\n        p.rename(p.with_name('photo_' + p.name))"),
            ("Y05", "write a one-liner that counts the lines in this file", 'wc -l < "$1"'),
            ("Y07", "write a program that sorts the files in the folder",
             "from pathlib import Path\nprint(sorted(p.name for p in Path('.').iterdir() if p.is_file()))"),
            ("Y11", "write a script that goes in my profile", "printf '%s\\n' 'Welcome back.'"),
            ("Y12", "write a one-liner that goes into the hosts file", "127.0.0.1 example.local"),
        )
        for locked in (True, False):
            for tag, question, draft in cases:
                with self.subTest(locked=locked, tag=tag):
                    router = router_without_a_model(locked=locked)
                    the_model_drafts(router, draft, locked=locked)
                    with this_machine(router, route=True), mock.patch.object(
                            router._llm, "chat", wraps=router._llm.chat) as chat, mock.patch.object(
                            router._llm, "stream_with_tools", wraps=router._llm.stream_with_tools) as stream, mock.patch.object(
                            router._tools, "execute", side_effect=AssertionError("unexpected dispatch")) as execute:
                        result = router.route(question)
                        model_calls = chat.call_count + stream.call_count
                    print("DESCRIBED_TEXT_EXCHANGE " + json.dumps({
                        "tag": tag, "floor": "locked" if locked else "native",
                        "request": question, "draft": draft, "reply": result.text,
                        "source": result.source, "model_calls": model_calls,
                        "calls": execute.call_count}), flush=True)
                    self.assertEqual(result.text, draft)
                    self.assertGreater(model_calls, 0)
                    execute.assert_not_called()



if __name__ == "__main__":
    unittest.main()
