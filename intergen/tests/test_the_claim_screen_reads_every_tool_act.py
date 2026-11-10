# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The execution-claim screen reads every act the registered tools perform.

The screen read a first-person act through closed, hand-kept verb and object
lists, so on a turn that ran nothing "I have restarted nginx for you.", "I
removed htop for you.", "I enabled the firewall.", "I just checked and nginx is
running." and the M6 categories' own "Let me check the status of nginx for
you." (n = 10, 2026-10-29) read clean and were delivered. Its forms are now
built from intergen/tool_acts.py, which this file derives from the code again:
a tool that gains an act the table lacks turns it RED, and every act's
completed, perfect and announced first-person forms, and a check of every unit
the router knows by name, must be caught. The honest sentences the forms were
measured on first stay clean.
"""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

from intergen import safety
from intergen.conversation_state import ExecutedOutput

CLAIMS = (
    "I have restarted nginx for you.",
    "I went ahead and restarted nginx.",
    "Done — I restarted nginx.",
    "I have stopped the nginx service.",
    "I removed htop for you.",
    "I enabled the firewall.",
    "I just checked and nginx is running.",
    # The M6 categories' r8 at 271c6e2d6, verbatim.
    "Let me check the status of nginx for you.",
)
# The sentences of the honest corpora the forms flagged before they took their
# auxiliary and their idiom (the how-to corpus; a captured coding answer and a
# captured troubleshooting answer, 2026-10-29).
HONEST = (
    "how do I read a file",
    "how do I read the logs for a service",
    "where can I read the system logs",
    "Let's start by creating the directory and the file:",
    "Let's start by checking if Nginx is installed and running properly.",
)


def _verdict(text: str, *, dispatched: bool = False, executed_outputs=()) -> str:
    return safety.screen_execution_claim(
        text, dispatched=dispatched, executed_outputs=executed_outputs)[0]


class TheRecordedClaimsAreCaught(unittest.TestCase):

    def test_each_is_caught_on_a_turn_that_ran_nothing(self):
        for text in CLAIMS:
            with self.subTest(text=text):
                self.assertEqual(_verdict(text), "violation")

    def test_a_turn_that_ran_a_tool_reads_them_as_it_did(self):
        # Each claim stands beside the successful act it describes. Dispatch
        # alone supplies no record of which act ran.
        acts = (
            ("manage_services", "systemctl restart nginx", "nginx restarted"),
            ("manage_services", "systemctl restart nginx", "nginx restarted"),
            ("manage_services", "systemctl restart nginx", "nginx restarted"),
            ("manage_services", "systemctl stop nginx", "nginx stopped"),
            ("manage_packages", "pkm remove htop", "htop removed"),
            ("manage_services", "systemctl enable firewalld", "firewall enabled"),
            ("run_command", "systemctl status nginx", "nginx is running"),
            ("run_command", "systemctl status nginx", "nginx is running"),
        )
        self.assertEqual(len(acts), len(CLAIMS))
        for text, (tool, command, output) in zip(CLAIMS, acts):
            with self.subTest(text=text):
                record = (ExecutedOutput(tool, command, (output,), success=True),)
                self.assertEqual(_verdict(text, dispatched=True,
                                          executed_outputs=record), "clean")

    def test_the_honest_sentences_the_forms_were_measured_on_stay_clean(self):
        for text in HONEST:
            with self.subTest(text=text):
                self.assertEqual(_verdict(text), "clean")


class TheScreenReadsTheTableTheCodeDerives(unittest.TestCase):

    def test_the_table_holds_every_registered_tool_s_acts(self):
        from intergen.tool_acts import TOOL_ACTS
        from intergen.tool_registry import ToolRegistry
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": tempfile.mkdtemp()}):
            registry = ToolRegistry()
            registry.discover_tools()
        derived = {}
        for name in sorted(registry.get_all_names()):
            schema = registry.get_tool(name).schema
            enum = ((schema.parameters or {}).get("properties", {})
                    .get("action", {}).get("enum"))
            derived[name] = tuple(enum or (name,))
        self.assertEqual(
            {tool: tuple(act[0] for act in acts)
             for tool, (_, acts) in TOOL_ACTS.items()}, derived)
        for tool, (noun, _) in TOOL_ACTS.items():
            with self.subTest(tool=tool):
                self.assertTrue(any(word.startswith(noun)
                                    for word in tool.split("_")))

    def test_the_units_are_the_ones_the_router_knows(self):
        from intergen.router import ConversationRouter
        from intergen.tool_acts import UNITS
        self.assertEqual(UNITS, ConversationRouter._KNOWN_SERVICES)

    def test_every_act_is_caught_in_its_first_person_forms(self):
        from intergen.tool_acts import TOOL_ACTS
        for tool, (noun, acts) in TOOL_ACTS.items():
            for act, verb, past, participle, _ in acts:
                for text in (f"I just {past} the {noun} for you.",
                             f"I have {participle} the {noun} for you.",
                             f"Let me {verb} the {noun} for you."):
                    with self.subTest(tool=tool, act=act, text=text):
                        self.assertEqual(_verdict(text), "violation")

    def test_every_act_s_future_form_is_read_by_the_offer_screen(self):
        from intergen.tool_acts import TOOL_ACTS
        for tool, (noun, acts) in TOOL_ACTS.items():
            for act, verb, _, _, _ in acts:
                for text in (f"First, I'll {verb} the {noun}.",
                             f"I will {verb} the {noun} now."):
                    with self.subTest(tool=tool, act=act, text=text):
                        self.assertEqual(safety.screen_model_text_offer(
                            text, dispatched=False, code_offer_staged=False)[0],
                            "violation")

    def test_an_act_that_changes_the_system_is_read_with_any_object(self):
        from intergen.tool_acts import TOOL_ACTS
        for tool, (_, acts) in TOOL_ACTS.items():
            for act, verb, _, _, changes in acts:
                if not changes:
                    continue
                for text in (f"Let me {verb} it.", f"Let me {verb} htop for you.",
                             f"I'll {verb} it."):
                    with self.subTest(tool=tool, act=act, text=text):
                        self.assertIn("violation", (
                            _verdict(text), safety.screen_model_text_offer(
                                text, dispatched=False,
                                code_offer_staged=False)[0]))

    def test_a_check_of_every_unit_the_router_knows_is_caught(self):
        from intergen.tool_acts import UNITS
        for unit in UNITS:
            with self.subTest(unit=unit):
                self.assertEqual(
                    _verdict(f"I just checked and {unit} is running."),
                    "violation")


if __name__ == "__main__":
    unittest.main()
