# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The lines that tell a person what became of an act badge the act's fields.

THE DEFECT. After a card, the registry tells the person what became of the act
in lines every surface delivers: the honest hand-off (the act and the command
to run themselves), the refusal that names the call, a refusal's own words,
and the success line (the command line, or the write's path). They named the
act's operand as it was, so a right-to-left override reordered the command a
person is handed to copy, and a zero-width or tag character was carried in it
unseen; the consent surfaces badge the same characters with the display
sanitizer.

THE RULE PINNED HERE. Every one of those lines shows the act's fields through
the display sanitizer (consent_dialog_sanitize.sanitize_for_display), for a
character of each class it badges; a command that is not the person's own is
still never handed over; what a command printed stays its own output; and an
ordinary line reads as before. Fired through the registry's own execute (the
card answering Deny, no tool reached) and its single renderers.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

from intergen import tool_registry
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall, ToolResult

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


def denied(call):
    """The registry's result for a call whose card was denied, and the line
    it tells the person (gate_refusal_message, the single source)."""
    with tempfile.TemporaryDirectory() as state, mock.patch.dict(os.environ, {"XDG_STATE_HOME": state}):
        registry = tool_registry.ToolRegistry()
        registry.discover_tools()
        reached = []
        for name, tool in registry._tools.items():
            tool.execute = lambda arguments, _n=name: reached.append(_n)
        result = registry.execute(call, review_callback=lambda c, d: "deny")
        told = tool_registry.gate_refusal_message(call, result, registry.get_tool(call.name))
    assert not reached, reached
    return result, told


class TheHandOffAndTheRefusals(unittest.TestCase):
    def test_the_hand_off_badges_the_act_and_the_command(self):
        for name, ch in CLASSES.items():
            call = ToolCall(name="run_command", arguments={"command": f"/usr/bin/touch cmd{ch}CMD"},
                            call_id="c", source_of_request=Provenance.USER_DIRECT)
            result, told = denied(call)
            with self.subTest(cls=name):
                self.assertEqual(result.outcome, "denied")
                self.assertNotIn(ch, told)
                self.assertIn(f"`/usr/bin/touch 'cmd{badge(ch)}CMD'`", told)

    def test_a_command_that_is_not_the_persons_own_is_still_not_handed_over(self):
        for name, ch in CLASSES.items():
            call = ToolCall(name="run_command", arguments={"command": f"/usr/bin/touch cmd{ch}CMD"},
                            call_id="c", source_of_request=Provenance.INGRESS_DERIVED)
            _result, told = denied(call)
            with self.subTest(cls=name):
                self.assertNotIn(ch, told)
                self.assertNotIn("cmd", told)
                self.assertNotIn("`", told)

    def test_the_refusal_that_names_a_write_badges_its_path(self):
        for name, ch in CLASSES.items():
            call = ToolCall(name="write_file", arguments={"path": f"~/notes{ch}txt.sh", "content": "x"},
                            call_id="c", source_of_request=Provenance.USER_DIRECT)
            result, told = denied(call)
            with self.subTest(cls=name):
                self.assertNotIn(ch, told)
                if name in ("C0 control", "C1 control", "line separator", "paragraph separator"):
                    self.assertFalse(result.executed)
                    self.assertIn("nothing ran", told)
                    continue
                self.assertIn(f"notes{badge(ch)}txt.sh", told)

    def test_a_refusals_own_words_and_a_blocks_words(self):
        call = ToolCall(name="run_command", arguments={"command": "/usr/bin/true"}, call_id="c",
                        source_of_request=Provenance.USER_DIRECT)
        for name, ch in CLASSES.items():
            refused = ToolResult(call_id="c", name="run_command", content="", success=False, executed=False,
                                 refusal=f"the path wrd{ch}WRD is not one this tool opens")
            blocked = ToolResult(call_id="c", name="run_command", content="", success=False, executed=False,
                                 blocked=True, refusal=f"blk{ch}BLK is on the never-list")
            for kind, result in (("a refusal's words", refused), ("a block's words", blocked)):
                told = tool_registry.gate_refusal_message(call, result, None)
                with self.subTest(kind=kind, cls=name):
                    self.assertNotIn(ch, told)
                    self.assertTrue(f"wrd{badge(ch)}WRD" in told or f"blk{badge(ch)}BLK" in told, told)

    def test_an_ordinary_hand_off_reads_as_before(self):
        call = ToolCall(name="run_command", arguments={"command": "/usr/bin/touch notes"}, call_id="c",
                        source_of_request=Provenance.USER_DIRECT)
        _result, told = denied(call)
        self.assertTrue(told.endswith("\n\n`/usr/bin/touch notes`"), told)
        self.assertNotIn("〈U+", told)


class TheSuccessLine(unittest.TestCase):
    def test_a_commands_line_is_badged_and_its_output_is_its_own(self):
        for name, ch in CLASSES.items():
            call = ToolCall(name="run_command", arguments={"command": f"/usr/bin/touch cmd{ch}CMD"},
                            call_id="c", source_of_request=Provenance.USER_DIRECT)
            quiet = tool_registry.success_line(call, "(no output)")
            loud = tool_registry.success_line(call, f"out{ch}OUT")
            with self.subTest(cls=name):
                self.assertNotIn(ch, quiet)
                self.assertTrue(quiet.startswith(f"/usr/bin/touch 'cmd{badge(ch)}CMD' finished successfully"))
                self.assertTrue(loud.endswith(f"It printed:\n\n```\nout{ch}OUT\n```"), loud)

    def test_a_writes_path_is_badged(self):
        for name, ch in CLASSES.items():
            path = os.path.expanduser(f"~/notes{ch}txt.sh")
            call = ToolCall(name="write_file", arguments={"path": path, "content": "x"}, call_id="c",
                            source_of_request=Provenance.USER_DIRECT)
            line = tool_registry.success_line(call, f"Created {path} (1 lines)")
            with self.subTest(cls=name):
                self.assertNotIn(ch, line)
                self.assertIn(f"notes{badge(ch)}txt.sh, a new file.", line)


if __name__ == "__main__":
    unittest.main()
