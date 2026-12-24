# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A wish for what was just offered is a yes to it.

Asked what a whole house generator costs, the assistant offered to search the web.
"That would be great" was read as no answer: the offer lapsed, no search was made, and
the small model answered "Here's what I found" with prices nobody had looked up."""

import unittest
from unittest import mock

from intergen.interfaces.types import LLMResponse, ToolResult
from intergen.memory import MemoryManager
from intergen.tests.test_truth_screens import _router

QUESTION = "how much does a whole house generator cost?"
SENT = {"query": "how much does a whole house generator cost"}


def talk(*turns):
    """The last reply of a conversation, and the calls its last turn made. No tool runs
    and no model stands behind it: the model's reply is one fixed sentence."""
    router, calls = _router(locked=True), []

    def execute(call, *_a, **_k):
        calls.append((call.name, dict(call.arguments)))
        return ToolResult(call_id=call.call_id, name=call.name, content="Search results for: x\n1. A page",
                          success=True, executed=True)
    router._tools.execute = mock.Mock(side_effect=execute)
    said = LLMResponse(text="THE MODEL ANSWERS.", model="local", local=True, quality_passed=True)
    for asked in ("chat", "continue_after_tool_call"):
        setattr(router._llm, asked, mock.Mock(return_value=said))
    with mock.patch("intergen.router.web_search_route_notice", lambda *_a: None):
        for words in turns:
            calls.clear()
            result = router.route(words, review_callback=lambda *_a, **_k: "allow_once")
    return result, calls, router


class AWishForWhatWasOfferedIsAYes(unittest.TestCase):
    WISHES = ("that would be great", "That'd be great!", "that would be really helpful, thanks",
              "it would be nice", "I'd like that", "i would love that", "I\u2019d appreciate that")

    def test_the_search_that_was_shown_is_made(self):
        for wish in self.WISHES:
            with self.subTest(wish):
                _result, calls, _router_ = talk(QUESTION, wish)
                self.assertEqual(calls, [("web_search", SENT)])

    def test_the_act_that_was_offered_is_run(self):
        for wish in ("that would be great", "I'd like that"):
            with self.subTest(wish):
                _result, calls, _router_ = talk("how do I see what services failed?", wish)
                self.assertEqual([name for name, _ in calls], ["run_command"])

    def test_a_wish_for_something_else_sends_nothing(self):
        for words in ("that would be great if it were cheaper", "that would be a waste of money",
                      "that would be too much", "that would not be great", "that wouldn't be good",
                      "I'd like that to be my own decision", "that was great"):
            with self.subTest(words):
                _result, calls, _router_ = talk(QUESTION, words)
                self.assertEqual(calls, [])

    def test_with_nothing_offered_it_claims_nothing_was_done(self):
        result, calls, _router_ = talk("what's your name?", "that would be great")
        self.assertEqual((calls, result.source), ([], "affirmative_no_offer"))

    def test_the_readers_of_a_whole_yes_and_of_its_start_agree(self):
        for wish in self.WISHES:
            with self.subTest(wish):
                self.assertTrue(MemoryManager.is_bare_affirmative(wish))
                self.assertEqual(MemoryManager.strip_affirmative_prefix(wish).strip(" ,!.thanks"), "")


if __name__ == "__main__":
    unittest.main()
