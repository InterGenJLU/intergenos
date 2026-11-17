# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The console shows, and never obeys, an escape it did not write.

THE DEFECT. The chat pane parses ANSI escapes (Text.from_ansi). The card's own
fields were shown through the display sanitizer, but two lines beside it were
not: the tool-result status line (a tool's own result; a write's names its
path) and the streaming buffer (the model's words before the turn ends). An
escape in either was read as a sequence, so the text after it could be
restyled, hidden or drawn over: bytes the console did not write could change
what the person sees next to a card.

THE RULE PINNED HERE. Every system line of the pane, the tool-result status
line among them, and the streaming buffer are the display sanitizer's text
(consent_dialog_sanitize.sanitize_for_display): each escape is shown as its
〈U+001B〉 badge in the pane as drawn. The buffer itself is kept as it came, for
the answer. An ordinary line reads as before.
"""

from __future__ import annotations

import asyncio
import unittest

from prompt_toolkit.application import create_app_session
from prompt_toolkit.formatted_text import to_formatted_text
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from intergen.console import shell

ESC = "\x1b"
BADGE = "〈U+001B〉"
SEQUENCES = {"clear and home": "\x1b[2J\x1b[H", "hide": "\x1b[8m", "cursor up": "\x1b[3A",
             "black on black": "\x1b[30;40m", "title": "\x1b]0;fake\x07"}


def pane_after(*frames):
    """The chat pane as drawn after the console processes the frames (its ANSI
    parsed back to the characters the person sees), with the console."""
    with create_pipe_input() as inp, create_app_session(input=inp, output=DummyOutput()):
        console = shell.ConsoleShell()
        console._messages = []
        for msg in frames:
            asyncio.run(console._process_server_message(msg))
        pane = "".join(fragment[1] for fragment in to_formatted_text(console._render_chat()))
        return pane, console


class AnEscapeIsShownNotObeyed(unittest.TestCase):
    def test_the_tool_result_status_line(self):
        for name, seq in SEQUENCES.items():
            pane, _ = pane_after({"type": "tool_executed", "tool_name": "write_file", "success": True,
                                  "summary": f"wrote ~/notes{seq}NOTES"})
            with self.subTest(sequence=name):
                self.assertNotIn(ESC, pane)
                self.assertIn(f"notes{BADGE}", pane)
                self.assertIn("NOTES", pane)

    def test_the_streaming_buffer(self):
        for name, seq in SEQUENCES.items():
            pane, console = pane_after({"type": "stream_start"},
                                       {"type": "stream_token", "token": f"before{seq}"},
                                       {"type": "stream_token", "token": "AFTER"})
            with self.subTest(sequence=name):
                self.assertNotIn(ESC, pane)
                self.assertIn(f"before{BADGE}", pane)
                self.assertIn("AFTER", pane)
                self.assertEqual(console._streaming_buffer, f"before{seq}AFTER")

    def test_an_error_frames_message(self):
        pane, _ = pane_after({"type": "error", "code": "tool_failed",
                              "message": f"could not read ~/x{SEQUENCES['clear and home']}X"})
        self.assertNotIn(ESC, pane)
        self.assertIn(f"~/x{BADGE}", pane)

    def test_the_persons_own_message(self):
        for name, seq in SEQUENCES.items():
            with create_pipe_input() as inp, create_app_session(input=inp, output=DummyOutput()):
                console = shell.ConsoleShell()
                console._messages = []
                console._add_message("user", f"pasted{seq}TEXT")
                pane = "".join(fragment[1] for fragment in to_formatted_text(console._render_chat()))
            with self.subTest(sequence=name):
                self.assertNotIn(ESC, pane)
                self.assertIn(f"pasted{BADGE}", pane)

    def test_the_three_reports_strings_from_the_server(self):
        seq = SEQUENCES["clear and home"]
        frames = {
            "the health report": {"type": "health_report", "layers": [
                {"name": f"layer{seq}L", "checks": [{"status": "green", "name": f"check{seq}C",
                                                     "summary": f"summary{seq}S"}]}]},
            "the governance report": {"type": "governance_report", "autonomy_tier_name": f"tier{seq}T",
                                      "hash_verified": True, "active_cooldowns": f"0{seq}",
                                      "commandments": [{"num": f"1{seq}", "title": f"title{seq}T",
                                                        "enforcement": "code_enforced"}]},
            "the metrics report": {"type": "metrics_report", "requests": f"5{seq}", "llm_calls": f"1{seq}",
                                   "escalations": f"0{seq}", "route_keyword": f"2{seq}"},
        }
        expected = {"the health report": ("layer", "check", "summary"),
                    "the governance report": ("tier", "0", "1", "title"),
                    "the metrics report": ("5", "1", "0", "2")}
        for report, frame in frames.items():
            pane, _ = pane_after(frame)
            with self.subTest(report=report):
                self.assertNotIn(ESC, pane)
                for text in expected[report]:
                    self.assertIn(f"{text}{BADGE}", pane)


class AnOrdinaryLineReadsAsBefore(unittest.TestCase):
    def test_the_status_line_and_the_buffer(self):
        pane, _ = pane_after({"type": "tool_executed", "tool_name": "write_file", "success": True,
                              "summary": "wrote 3 bytes to ~/notes.txt"},
                             {"type": "stream_start"}, {"type": "stream_token", "token": "Done: notes saved."})
        self.assertIn("Tool ✓ write_file: wrote 3 bytes to ~/notes.txt", pane)
        self.assertIn("Done: notes saved.", pane)
        self.assertNotIn("〈U+", pane)


if __name__ == "__main__":
    unittest.main()
