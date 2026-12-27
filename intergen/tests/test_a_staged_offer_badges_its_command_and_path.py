# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A staged offer shows its command and its path badged.

THE DEFECT. The offer lines the router stages (an explain or teach offer to
run a command, and the offer, or the refusal, of a create the person typed)
named the command or the path as typed. A right-to-left override reordered the
line the person reads before saying yes, and a zero-width or tag character was
not shown at all; the consent surfaces badge the same characters with the
display sanitizer.

THE RULE PINNED HERE. The offer line, the create offer and the create's
refusal show the command and the path through the display sanitizer
(consent_dialog_sanitize.sanitize_for_display), for a character of each class
it badges, while the staged act carries the command or the path exactly as
typed: what a yes dispatches is what was asked. Fired through the router's own
seam (_stage_action_offer_or_handoff) and its own route of a typed create.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

from intergen.llm import LLMRouter
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher
from intergen.tool_registry import ToolRegistry

CLASSES = {
    "bidi control": "‮",
    "zero-width": "​",
    "C0 control": "\x1b",
    "C1 control": "\x9b",
    "format": "\U000e0041",
    "private use": "",
    # The two separators end a typed path (the create reader splits on them),
    # so they are proven on the run offer, whose command is staged verbatim.
}
SEPARATORS = {"line separator": " ", "paragraph separator": " "}


def badge(ch: str) -> str:
    return f"〈U+{ord(ch):04X}〉"


def router():
    reg = ToolRegistry()
    reg.discover_tools()
    r = ConversationRouter(tool_registry=reg, semantic_matcher=SemanticMatcher(embedder=None),
                           llm=LLMRouter(config=None), lock_dispatch=False)

    def no_model(*args, **kwargs):
        raise AssertionError("the model was asked")

    r._llm.chat = no_model
    r._llm.stream_with_tools = no_model
    return r


class TheRunOffer(unittest.TestCase):
    def test_the_offer_line_badges_the_command_and_stages_it_as_typed(self):
        r = router()
        for name, ch in {**CLASSES, **SEPARATORS}.items():
            command = f"/usr/bin/touch cmd{ch}CMD"
            line = r._stage_action_offer_or_handoff(command, "run_command", f"how do I run {command}")
            staged = r._conv.pending_action_offer
            r._stage_single_offer()
            with self.subTest(cls=name):
                self.assertNotIn(ch, line)
                self.assertIn(f"cmd{badge(ch)}CMD", line)
                self.assertEqual(staged[0], command)

    def test_an_ordinary_offer_names_the_command_as_before(self):
        r = router()
        line = r._offer_line("/usr/bin/touch notes")
        self.assertIn("`/usr/bin/touch notes`", line)
        self.assertNotIn("〈U+", line)


class TheCreateOffer(unittest.TestCase):
    def test_the_create_offer_badges_the_path_and_stages_it_as_typed(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"HOME": home}):
            r = router()
            for name, ch in CLASSES.items():
                result = r.route(f"create a file at ~/pth{ch}PTH.txt")
                staged = r._conv.pending_action_offer
                r._stage_single_offer()
                with self.subTest(cls=name):
                    self.assertNotIn(ch, result.text)
                    if name in ("C0 control", "C1 control"):
                        self.assertIsNone(staged)
                        self.assertIn("nothing ran", result.text)
                        self.assertIn("Nothing was staged", result.text)
                        continue
                    self.assertIn(f"pth{badge(ch)}PTH.txt", result.text)
                    self.assertEqual(staged[3]["path"], os.path.join(home, f"pth{ch}PTH.txt"))

    def test_the_create_refusal_badges_the_path(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"HOME": home}):
            r = router()
            for name, ch in CLASSES.items():
                os.mkdir(os.path.join(home, f"dir{ch}DIR"))
                result = r.route(f"create a file at ~/dir{ch}DIR")
                with self.subTest(cls=name):
                    self.assertEqual(result.source, "file_lifecycle_refusal")
                    self.assertNotIn(ch, result.text)
                    self.assertIn(f"dir{badge(ch)}DIR", result.text)
                    self.assertIsNone(r._conv.pending_action_offer)


if __name__ == "__main__":
    unittest.main()
