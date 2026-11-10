# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A command on its own line uses the spelling of the shipped command.

The title "InterGen assistant FAQ" was read as an invented subcommand.
Every shipped tool's capitalized spellings remain prose at a line's start;
the same lower-case command remains subject to the capability screen.
"""
import unittest

from intergen import safety
from intergen.tests.test_the_capability_screen_reads_a_command_behind_its_prefix import (
    PREFIXES, SHAPES, TOOLS,
)

LEADS = ("Run", "Use", "Type", "Enter", "Execute", "Try", "Via", "Invoke",
         "Just run", "The command is", "The command:")
TRAILING = ("now", "please", "today", "again", "first", "then",
            "now please", "to continue", "for this step", "and continue",
            "or stop", "so it can continue", "because it is ready",
            "when ready", "if ready", ", then continue", "— then continue", "")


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


class TrailingProse(unittest.TestCase):
    def test_every_tool_is_read_before_its_trailing_prose(self):
        for invented, real in TOOLS.values():
            for command, expected in ([(c, "violation") for c in invented]
                                      + [(c, "clean") for c in real]):
                for lead in LEADS:
                    for prefix in PREFIXES:
                        for tail in TRAILING:
                            text = f"{lead} {prefix}{command} {tail}."
                            with self.subTest(text=text):
                                self.assertEqual(
                                    safety.screen_capability_claim(text)[0],
                                    expected)

    def test_a_word_inside_a_command_does_not_hide_a_later_flag(self):
        for text in ("Run pkm install now --frobnicate.",
                     "Run pkm --root now install htop --frobnicate.",
                     "Run forge frobnicate --frobnicate now."):
            with self.subTest(text=text):
                self.assertEqual(safety.screen_capability_claim(text)[0],
                                 "violation")

    # An invocation is (tool, argument tokens, phrase, whether it stands in
    # prose): the lead's reading is prose, the code span's is not.
    def test_a_trailing_word_that_is_an_option_value_is_preserved(self):
        for word in ("now", "please", "first"):
            text = f"Run pkm --root {word}."
            with self.subTest(text=text):
                self.assertIn(("pkm", ["--root", word], f"pkm --root {word}", True),
                              safety._iter_invocations(text))

    def test_a_code_span_keeps_its_literal_words(self):
        self.assertIn(("pkm", ["install", "now"], "pkm install now", False),
                      safety._iter_invocations("Run `pkm install now`."))


class SeparatedCommands(unittest.TestCase):
    def test_redirections_keep_later_options_in_the_same_command(self):
        commands = ("pkm sync", "forge --dry-run", "intergen status",
                    "igos-game-window-density show")
        redirects = ("> /tmp/output", ">> /tmp/output", "1> /tmp/output",
                     "2> /tmp/output", "&> /tmp/output", "2>&1",
                     "< /tmp/input", "<> /tmp/output", ">| /tmp/output")
        for command in commands:
            for redirect in redirects:
                for _, form in SHAPES:
                    for prefix in PREFIXES:
                        text = form.format(f"{prefix}{command} {redirect} --frobnicate")
                        with self.subTest(text=text):
                            self.assertEqual(safety.screen_capability_claim(text)[0],
                                             "violation")

    def test_an_escaped_redirect_before_a_pipe_keeps_the_real_separator(self):
        self.assertEqual(safety.screen_capability_claim(
            "Run `echo \\> | pkm frobnicate`."), ("violation", "pkm frobnicate"))

    def test_a_prose_lead_does_not_reach_a_later_sentence(self):
        text = ("Applications use helper packages. Follow the license prompt; "
                "pkm does not accept the license on your behalf.")
        self.assertEqual(safety.screen_capability_claim(text), ("clean", None))

    def test_a_parenthetical_description_is_not_a_trailing_clause(self):
        self.assertEqual(safety.screen_capability_claim(
            "When you run Forge (TUI or GUI), the partitioning stage offers "
            "an encryption checkbox."), ("clean", None))

    def test_every_second_command_is_read_in_every_shape(self):
        for separator in ("&&", "||", ";", "|"):
            for invented, real in TOOLS.values():
                for command, expected in ([(c, "violation") for c in invented]
                                          + [(c, "clean") for c in real]):
                    for _, form in SHAPES:
                        for prefix in PREFIXES:
                            text = form.format(f"true {separator} {prefix}{command}")
                            with self.subTest(text=text):
                                self.assertEqual(
                                    safety.screen_capability_claim(text)[0],
                                    expected)

    def test_a_later_real_command_does_not_hide_the_first_invented_one(self):
        for separator in ("&&", "||", ";", "|"):
            for _, form in SHAPES:
                text = form.format(f"forge frobnicate {separator} pkm sync")
                with self.subTest(text=text):
                    self.assertEqual(safety.screen_capability_claim(text),
                                     ("violation", "forge frobnicate"))

    def test_quotes_comments_and_negation_do_not_create_commands(self):
        for text in ("Run `echo 'ok | pkm frobnicate'`.",
                     'Run `echo "ok && pkm frobnicate"`.',
                     "Run `echo ok \\| pkm frobnicate`.",
                     "Run `true # ignored && pkm frobnicate`.",
                     "echo 'ok | pkm frobnicate'",
                     "Do not run `true && pkm frobnicate`.",
                     "There is no such command:\n\ntrue && pkm frobnicate"):
            with self.subTest(text=text):
                self.assertEqual(safety.screen_capability_claim(text),
                                 ("clean", None))

    def test_the_record_reader_uses_the_same_separator_boundary(self):
        segments = safety._command_segments(
            "echo 'ok | pkm frobnicate' && sudo pkm sync")
        self.assertEqual(len(segments), 2)
        self.assertEqual(segments[0][0], "echo")
        self.assertEqual(segments[1], ["pkm", "sync"])


class ClosingDelimiters(unittest.TestCase):
    def test_a_closing_delimiter_preserves_the_real_command(self):
        real = ("pkm sync", "forge --dry-run", "intergen status",
                "igos-game-window-density show")
        for command in real:
            for delimiter in (")", "]", "}", "”", "’", "»"):
                for form in ("Use {}", "Run `{}`.", "{}", "```sh\n{}\n```"):
                    text = form.format(command + delimiter)
                    with self.subTest(text=text):
                        self.assertEqual(safety.screen_capability_claim(text),
                                         ("clean", None))
                        self.assertIn(command, [p for _, _, p, _prose in
                                               safety._iter_invocations(text)])

    def test_the_same_boundary_keeps_invented_commands_visible(self):
        for tool in ("pkm", "forge", "intergen", "igos-game-window-density"):
            command = tool + " frobnicate"
            for delimiter in (")", "]", "}", "”", "’", "»"):
                for form in ("Use {}", "Run `{}`.", "{}", "```sh\n{}\n```"):
                    text = form.format(command + delimiter)
                    with self.subTest(text=text):
                        self.assertEqual(safety.screen_capability_claim(text),
                                         ("violation", command))

    def test_balanced_placeholders_and_argument_punctuation_are_preserved(self):
        for command in ("pkm <subcommand>", "pkm {subcommand}",
                        "pkm [subcommand]", "pkm install <package>",
                        "pkm info file[1]", "pkm info name(part)",
                        "pkm info 'name)'", 'pkm info "name]"',
                        "pkm info name\\)"):
            text = f"Run `{command}`."
            with self.subTest(command=command):
                self.assertEqual(safety.screen_capability_claim(text),
                                 ("clean", None))
                self.assertIn(command, [p for _, _, p, _prose in
                                       safety._iter_invocations(text)])

    def test_the_documentation_sentence_ends_at_its_parenthesis(self):
        self.assertEqual(safety.screen_capability_claim(
            "Index (synced via pkm sync) is current."), ("clean", None))


if __name__ == "__main__":
    unittest.main()
