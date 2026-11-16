# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The console's review card badges every field it shows.

THE DEFECT. The console wrote the card's tool, act, command line, the gate it
was held by and the governance reasons into the chat pane as they came, and
the pane parses ANSI escapes (Text.from_ansi): an escape character inside a
command was read as the start of a sequence and the text after it changed or
vanished, a right-to-left override reordered the line, and a zero-width or tag
character was not shown at all.

THE RULE PINNED HERE. Every field the console card shows is the display
sanitizer's text (consent_dialog_sanitize.sanitize_for_display), for a
character of each class it badges, both in the card's text and in the pane as
it is drawn; fed a frame carrying the characters raw, so the console's own
call is what is proven (the server badges the same fields before it sends
them). An ordinary card reads as before.
"""

from __future__ import annotations

import asyncio
import unittest

from prompt_toolkit.application import create_app_session
from prompt_toolkit.formatted_text import to_formatted_text
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from intergen.console import shell

CLASSES = {
    "bidi control": "‮",
    "zero-width": "​",
    "C0 control": "\x1b",
    "C1 control": "\x9b",
    "format": "\U000e0041",
    "private use": "",
    "line separator": " ",
    "paragraph separator": " ",
}


def badge(ch: str) -> str:
    return f"〈U+{ord(ch):04X}〉"


def frame(what, command, tool="run_command", blocked="provenance_gate", governance=None):
    return {"type": "gate_prompt", "turn_id": "t", "tool_call_id": "c", "tool_name": tool,
            "blocked_by": blocked, "governance_check": governance,
            "card": {"what": what, "command": command, "classification": "", "footer": "",
                     "actions": ["approve", "deny"]}}


def card_and_pane(msg):
    """The card's text as the console adds it, and the chat pane as drawn
    (its ANSI parsed back to the characters the person sees)."""
    with create_pipe_input() as inp, create_app_session(input=inp, output=DummyOutput()):
        console = shell.ConsoleShell()
        console._messages = []
        asyncio.run(console._process_server_message(msg))
        text = console._messages[-1]["content"]
        pane = "".join(fragment[1] for fragment in to_formatted_text(console._render_chat()))
    return text, pane.replace("\n", "")


class EveryFieldIsBadged(unittest.TestCase):
    def test_the_tool_the_act_the_command_line_and_the_gates(self):
        for name, ch in CLASSES.items():
            msg = frame(f"Run /usr/bin/touch act{ch}ACT as its own short-lived process.",
                        f"/usr/bin/touch cmd{ch}CMD", tool=f"tool{ch}TOOL", blocked=f"blk{ch}BLK",
                        governance={"checks": [{"passed": False, "gate_name": f"gat{ch}GAT",
                                                "reason": f"why{ch}WHY"}]})
            text, pane = card_and_pane(msg)
            for surface, shown in (("the card's text", text), ("the pane as drawn", pane)):
                with self.subTest(surface=surface, cls=name):
                    self.assertNotIn(ch, shown)
                    for field in ("act", "cmd", "tool", "blk", "gat", "why"):
                        self.assertIn(f"{field}{badge(ch)}{field.upper()}", shown)


class AnOrdinaryCardReadsAsBefore(unittest.TestCase):
    def test_the_ordinary_card(self):
        text, _pane = card_and_pane(frame("Run /usr/bin/touch notes as its own short-lived process.",
                                          "/usr/bin/touch notes"))
        self.assertIn("Gate: run_command wants to: Run /usr/bin/touch notes as its own short-lived process.",
                      text)
        self.assertIn("    Command: /usr/bin/touch notes\n", text)
        self.assertIn("    Blocked by: provenance_gate\n", text)
        self.assertNotIn("〈U+", text)


if __name__ == "__main__":
    unittest.main()
