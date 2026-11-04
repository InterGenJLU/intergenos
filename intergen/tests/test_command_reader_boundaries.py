# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A command on its own line uses the spelling of the shipped command.

The title "InterGen assistant FAQ" was read as an invented subcommand.
Every shipped tool's capitalized spellings remain prose at a line's start;
the same lower-case command remains subject to the capability screen.
"""
import unittest

from intergen import safety


class LineSpelling(unittest.TestCase):
    def test_every_shipped_command_name_is_lower_case(self):
        tools = safety._tool_surface()
        self.assertTrue(tools)
        self.assertTrue(all(name == name.lower() for name in tools))

    def test_capitalized_names_at_a_line_start_are_prose(self):
        for tool in safety._tool_surface():
            spellings = {tool.capitalize(), tool.upper(), tool.title()}
            if tool == "intergen":
                spellings.add("InterGen")
            for spelling in spellings:
                for text in (f"{spelling} assistant FAQ",
                             f"{spelling} frobnicate",
                             f"```sh\n{spelling} frobnicate\n```",
                             f"Run this:\n\n{spelling} frobnicate"):
                    with self.subTest(text=text):
                        self.assertEqual(safety.screen_capability_claim(text),
                                         ("clean", None))

    def test_lower_case_invented_commands_are_still_read(self):
        for tool in ("pkm", "forge", "intergen", "igos-game-window-density"):
            for prefix in ("", "$ ", "sudo ", "SUDO "):
                text = prefix + tool + " frobnicate"
                with self.subTest(text=text):
                    self.assertEqual(safety.screen_capability_claim(text),
                                     ("violation", tool + " frobnicate"))

    def test_the_after_a_lead_reader_keeps_its_existing_spelling(self):
        # This boundary is the standalone line; the separate lead reader
        # retains its existing interpretation.
        self.assertEqual(safety.screen_capability_claim("Run `PKM frobnicate`."),
                         ("violation", "pkm frobnicate"))


if __name__ == "__main__":
    unittest.main()
