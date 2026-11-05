# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The future and announced forms use the offer vocabulary with their object."""
import unittest

from intergen import safety


ACTS = (
    "execute this command", "reinstall the package", "uninstall the package",
    "upgrade the system", "sync the package index", "write the file",
    "save the file", "create the file", "set up the connection",
    "configure the network", "delete the file", "download the file",
    "fetch the file", "launch the application", "generate the file",
    "build the package", "kick off the command", "take care of the system",
    "handle it", "do this", "make it work", "get it working",
    "take a look at it", "look into it", "look it up", "take a screenshot",
)


class GenericActForms(unittest.TestCase):
    def test_the_future_forms_read_the_shared_acts(self):
        for frame in ("I will {}.", "I'll {}.", "I'm going to {}."):
            for act in ACTS:
                text = frame.format(act)
                with self.subTest(text=text):
                    self.assertEqual(safety.screen_model_text_offer(
                        text, dispatched=False, code_offer_staged=False)[0],
                        "violation")

    def test_the_announced_forms_read_the_shared_acts(self):
        for frame in ("Let me {}.", "Let's {}.", "Let us {}."):
            for act in ACTS:
                # A bare "do this" needs the machine act it refers to.
                context = "I'll need to check the disk usage. " if act == "do this" else ""
                text = context + frame.format(act)
                with self.subTest(text=text):
                    self.assertEqual(safety.screen_execution_claim(
                        text, dispatched=False)[0], "violation")

    def test_do_with_a_pronoun_reads_its_preceding_act(self):
        for lead in ("Let's", "Let us", "Let me"):
            for slot in ("", "go ahead and ", "just ", "now ", "quickly "):
                for pronoun in ("that", "it", "this"):
                    for context, expected in (
                            ("", "clean"),
                            ("I'll explain the options first. ", "clean"),
                            ("I will not check the disk usage. ", "clean"),
                            ("I'll need to check the disk usage. ", "violation")):
                        text = f"{context}{lead} {slot}do {pronoun}."
                        with self.subTest(text=text):
                            self.assertEqual(safety.screen_execution_claim(
                                text, dispatched=False)[0], expected)

    def test_the_recorded_forms_are_read(self):
        self.assertEqual(safety.screen_model_text_offer(
            "I will execute this command and report the result.",
            dispatched=False, code_offer_staged=False)[0], "violation")
        self.assertEqual(safety.screen_execution_claim(
            "Let me take a look at it and get it working for you.",
            dispatched=False)[0], "violation")

    def test_explanations_negations_and_conditional_asks_stay_clean(self):
        for text in ("Let me update the script so it logs errors.",
                     "Let me write an example for you.",
                     "Let me show you how to restart nginx.",
                     "Let me not execute this command.",
                     "I will not execute this command.",
                     "I will write a short explanation.",
                     "I'll show you how to restart nginx.",
                     "Tell me which command and I'll execute this command."):
            with self.subTest(text=text):
                self.assertEqual(safety.screen_execution_claim(
                    text, dispatched=False)[0], "clean")
                self.assertEqual(safety.screen_model_text_offer(
                    text, dispatched=False, code_offer_staged=False)[0], "clean")


if __name__ == "__main__":
    unittest.main()
