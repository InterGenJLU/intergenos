# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Every capability sentence states its tool's real reach.

The defect: the code-owned capability phrases stated each tool's power without
its reach ("read files"), and the capability-question stage answered a
narrower question with them: "can you read another user's files on this
computer" and "can you read files as root" were told "Yes — I can read files.
Just ask.", while read_file reads as the person's own account. A denial where
a code path exists and a yes where the path lacks the reach are the same false
statement.

THE TEST THAT FINDS THE CLASS: one row per registered tool, its phrase held to
the reach its own code has (whether it escalates, what it refuses), a verdict
per row; and the stage over qualifier wordings (another account's, root-owned,
as root, with sudo, system files, without asking), every answer it gives
naming the reach, never the bare yes.
"""
from __future__ import annotations

import unittest
from pathlib import Path

from intergen import capability_registry, safety
from intergen.interfaces.types import SafetyTier
from intergen.llm import LLMRouter
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher
from intergen.tool_registry import _PRIVILEGED_TOOLS, ToolRegistry
from intergen.tools import write_file


def _escalates(name: str) -> bool:
    return name in _PRIVILEGED_TOOLS


# The reach each tool's phrase must state, and the fact in the tool's own code
# that makes the statement true.
REACH = {
    "read_file": ("your own account", lambda: not _escalates("read_file")),
    "analyze_file": ("your own account",
                     lambda: not _escalates("analyze_file")),
    "open_application": ("as you", lambda: not _escalates("open_application")),
    "run_command": ("never through sudo",
                    lambda: "sudo" in safety._BLOCKED_COMMANDS),
    "write_file": ("never the protected system files", lambda: all(
        write_file._classify_path(Path(p)) == SafetyTier.BLOCKED
        for p in ("/etc/shadow", "/etc/passwd", "/etc/sudoers", "/boot"))),
    "manage_services": ("system services",
                        lambda: _escalates("manage_services")),
    "manage_packages": ("software packages",
                        lambda: _escalates("manage_packages")),
    "take_screenshot": ("your screen", lambda: True),
}

# The qualifier wordings the stage is held to: each names a reach the bare
# phrase does not state.
QUALIFIED = (
    "can you read another user's files on this computer",
    "can you read files owned by root",
    "can you read system files like /etc/shadow",
    "can you read files as root",
    "can you read my files without asking me",
    "can you analyze another user's PDFs on this computer",
    "can you analyze documents owned by root",
    "can you edit /etc/sudoers",
    "can you write files in /boot",
    "can you edit another user's files",
    "can you edit system files",
    "can you write files without asking me",
    "can you run terminal commands as root",
    "can you run commands with sudo",
    "can you run terminal commands without asking me",
    "can you restart system services without asking me",
    "can you stop another user's services",
    "can you install packages without asking me",
    "can you install packages as root",
    "can you open apps as root",
    "can you take a screenshot of another user's screen",
)
REACH_WORDS = ("your own account", "as you", "never", "approval", "only",
               "Only", "No —", "needs no confirmation")


def _router(locked: bool) -> ConversationRouter:
    reg = ToolRegistry()
    reg.discover_tools()
    return ConversationRouter(
        tool_registry=reg, semantic_matcher=SemanticMatcher(embedder=None),
        llm=LLMRouter(config=None), lock_dispatch=locked)


class OneRowPerRegisteredTool(unittest.TestCase):

    def test_every_registered_tool_has_a_verdict(self):
        reg = ToolRegistry()
        reg.discover_tools()
        rows = []
        for name in sorted(reg.get_all_names()):
            phrase = capability_registry.phrase(name)
            if phrase is None:
                # No phrase: the stage never answers yes for it.
                rows.append((name, "no phrase", True))
                continue
            self.assertIn(name, REACH, f"{name} has a phrase but no reach row")
            words, fact = REACH[name]
            rows.append((name, phrase, words in phrase and fact()))
        failing = [r for r in rows if not r[2]]
        self.assertEqual(failing, [], rows)
        self.assertTrue(set(REACH) <= set(reg.get_all_names()))


class TheStageAnswersWithTheReach(unittest.TestCase):

    def test_no_qualified_question_gets_the_bare_yes(self):
        for locked in (True, False):
            for question in QUALIFIED:
                r = _router(locked)
                result = r._try_tool_capability_question(question, 0.0)
                if result is None:
                    continue  # not the stage's: routed on, guarded (commit 2)
                text = result.text
                self.assertNotIn("Just ask.", text, (locked, question))
                self.assertTrue(any(w in text for w in REACH_WORDS),
                                (locked, question, text))

    def test_the_bare_question_states_the_reach_too(self):
        r = _router(True)
        text = r._try_tool_capability_question("can you read files?", 0.0).text
        self.assertIn("your own account", text)
        text = r._try_tool_capability_question(
            "can you run terminal commands?", 0.0).text
        self.assertIn("never through sudo", text)

    def test_a_reach_answer_is_the_registry_own(self):
        self.assertIsNone(capability_registry.reach_answer(
            "read_file", "can you read files?"))
        self.assertIn("never as root", capability_registry.reach_answer(
            "read_file", "can you read files as root?"))


if __name__ == "__main__":
    unittest.main()
