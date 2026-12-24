# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Synthesis honesty — the failure prompt must distinguish not-executed from errored.

The shutdown fabrication ("executed successfully" on a DENIED dispatch) came from
the synthesis prompt telling the model it executed for EVERY non-success case.
_synthesis_prompt now branches on `executed`: a not-executed dispatch gets a
BINDING "did not run, never claim success" instruction; a ran-but-errored result
keeps the "it executed, describe the output" instruction. Pure string logic.
"""

from __future__ import annotations

import unittest
from unittest import mock

from intergen.llm import LLMRouter


class SynthesisPromptTests(unittest.TestCase):
    def setUp(self):
        self.r = LLMRouter.__new__(LLMRouter)  # _synthesis_prompt only reads _SYNTHESIS_PROMPT

    def test_not_executed_is_binding_no_success_claim(self):
        p = self.r._synthesis_prompt(success=False, executed=False).lower()
        self.assertIn("not executed", p)
        self.assertIn("did not run", p)
        self.assertIn("must not claim", p)
        # offers escalation rather than a flat dead-end
        self.assertIn("permission", p)

    def test_executed_but_errored_says_it_ran(self):
        p = self.r._synthesis_prompt(success=False, executed=True).lower()
        self.assertIn("executed", p)
        self.assertIn("non-zero", p)
        # must NOT carry the not-executed binding language
        self.assertNotIn("did not run", p)

    def test_not_executed_and_errored_prompts_differ(self):
        # The whole point: the two failure cases are no longer conflated.
        denied = self.r._synthesis_prompt(success=False, executed=False)
        errored = self.r._synthesis_prompt(success=False, executed=True)
        self.assertNotEqual(denied, errored)

    def test_success_is_the_plain_prompt(self):
        p = self.r._synthesis_prompt(success=True, executed=True)
        self.assertEqual(p, self.r._SYNTHESIS_PROMPT)

    def test_a_tool_that_ran_brings_no_rule_about_a_blocked_command(self):
        """Handed over beside every run, the rule was followed there: the 2B
        said "The command `echo do not stop` was blocked." of an echo that had
        printed, and "The command to enable Bluetooth is blocked." of a service
        that had been enabled (recorded 2026-12-23)."""
        rule = "tell the user the command was blocked"
        for prompt in (self.r._synthesis_prompt(success=True, executed=True),
                       self.r._synthesis_prompt(success=False, executed=True),
                       self.r._SYNTHESIS_RULES):
            self.assertNotIn(rule, prompt)
        self.assertNotIn("block", self.r._synthesis_prompt(
            success=True, executed=True).replace("fenced code block", "").lower())

    def test_a_call_that_did_not_run_keeps_that_rule(self):
        p = self.r._synthesis_prompt(success=False, executed=False)
        self.assertIn("6. If the tool result says the command was BLOCKED, refused, or rejected by "
                      "the safety layer, tell the user the command was blocked. Do NOT claim it was "
                      "executed.\n7. When the tool output gives a count", p)
        self.assertIn("Summarize the tool results above for the user.\nRULES:\n1. Use ONLY the data", p)

    def test_the_fast_routes_request_over_a_run_brings_no_such_rule(self):
        from intergen.interfaces.types import LLMResponse
        from intergen.tests.test_truth_screens import _router
        with mock.patch("intergen.wiki_retrieval.WikiRetrieval", lambda *_a, **_k: None):
            router = _router(locked=True)
        router._llm.chat = mock.Mock(return_value=LLMResponse(
            text="It printed do not stop.", model="local", local=True, quality_passed=True))
        router._synthesize_tool_result("run echo do not stop", "run_command", "do not stop",
                                       success=True)
        asked = router._llm.chat.call_args.args[0][-1].content
        self.assertIn("RULES:", asked)
        self.assertNotIn("the command was blocked", asked.lower())


class ToolResultExecutedFieldTests(unittest.TestCase):
    def test_executed_defaults_true(self):
        from intergen.interfaces.types import ToolResult
        r = ToolResult(call_id="", name="x", content="ok")
        self.assertTrue(r.executed)

    def test_not_executed_is_explicit(self):
        from intergen.interfaces.types import ToolResult
        r = ToolResult(call_id="", name="x", content="denied",
                       success=False, executed=False)
        self.assertFalse(r.executed)


if __name__ == "__main__":
    unittest.main()
