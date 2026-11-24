# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The router offers no action the registry refuses before any card.

THE DEFECT. An explain or teach answer offers to run its action
(ConversationRouter._stage_action_offer_or_handoff, which asks _offer_act
for the call to stage). _offer_act repeated only part of the registry's
refusals before any card: the BLOCKED tier and the act's description for a
shell line, the description for a package action, and nothing for a
structured action or a write. So the person was offered, and asked to say
yes to, a call the registry then refused: a command naming the install's own
web token, a read of that token, a read under the assistant's private /tmp.

THE RULE PINNED HERE. _offer_act asks the registry's own refusals before any
card (ToolRegistry.refusal_before_review) of the very call that accepting the
offer dispatches, and offers nothing it refuses: no offer is armed and the
answer stays the teaching it is. An offer the registry would not refuse is
still made, and the call the offer was asked about is the call the yes
dispatches. The check does not count as a call in the usage tally. A router
with no registry offers nothing, since nothing could run it.

Fired through the router's own seam with a real router and the real
registry; the assistant's /tmp is private as under the daemon's unit
(tool_process.private_tmp_directories); the install's owning home is a
scratch directory holding a stand-in token, so no real secret is named or
read; the accepted offers' dispatch is recorded and stopped, so nothing runs.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from intergen import dispatch_token, tool_process
from intergen.llm import LLMRouter
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher
from intergen.tool_registry import ToolRegistry

ASK = "how do I do that"


class _Stopped(Exception):
    """Raised in place of a dispatch, so an accepted offer runs nothing."""


def _router() -> ConversationRouter:
    registry = ToolRegistry()
    registry.discover_tools()
    router = ConversationRouter(tool_registry=registry,
                                semantic_matcher=SemanticMatcher(embedder=None),
                                llm=LLMRouter(config=None), lock_dispatch=False)

    def no_model(*args, **kwargs):
        raise AssertionError("the model was asked")
    router._llm.chat = no_model
    router._llm.stream_with_tools = no_model
    return router


class _Case(unittest.TestCase):
    def setUp(self) -> None:
        home = Path(tempfile.mkdtemp(prefix="owning-home-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(home, True))
        self.token = home / ".config" / "intergen" / "web-token"
        self.token.parent.mkdir(parents=True)
        self.token.write_text("STAND-IN-TOKEN-OF-THIS-CASE\n")
        self.home = home
        for patcher in (
                mock.patch.object(dispatch_token, "_owning_home",
                                  return_value=home),
                mock.patch.object(tool_process, "private_tmp_directories",
                                  return_value=("/tmp", "/var/tmp"))):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.router = _router()

    def stage(self, command: str, tool: str, arguments=None) -> str:
        return self.router._stage_action_offer_or_handoff(
            command, tool, ASK, arguments)

    def assertNotOffered(self, command: str, tool: str, arguments=None):
        line = self.stage(command, tool, arguments)
        self.assertEqual(line, "", f"an offer was made for {tool} {command!r}")
        self.assertIsNone(self.router._conv.pending_action_offer,
                          f"an offer was armed for {tool} {command!r}")


class TheRefusedShapesAreNotOffered(_Case):
    def test_a_command_naming_the_install_web_token(self):
        self.assertNotOffered(f"cat {self.token}", "run_command")

    def test_a_read_of_the_install_web_token(self):
        self.assertNotOffered(f"read {self.token}", "read_file",
                              {"path": str(self.token)})

    def test_a_read_under_the_assistants_private_tmp(self):
        self.assertNotOffered("read /tmp/notes.txt", "read_file",
                              {"path": "/tmp/notes.txt"})

    def test_a_structured_write_of_the_install_web_token(self):
        self.assertNotOffered(f"write {self.token}", "write_file",
                              {"path": str(self.token), "content": "x"})

    def test_a_write_offer_with_no_arguments_runs_its_line(self):
        # Staged with no arguments, the offer runs its line as run_command
        # (_run_staged_offer), so its line is what the registry is asked of.
        self.assertNotOffered("touch /tmp/notes.txt", "write_file")

    def test_the_blocked_tier_and_an_act_with_no_description_stay_refused(self):
        self.assertNotOffered("rm -rf /", "run_command")
        self.assertNotOffered("ls /srv | grep x", "run_command")

    def test_a_router_with_no_registry_offers_nothing(self):
        self.router._tools = None
        self.assertNotOffered("ls /srv", "run_command")


class TheOfferAsksTheCallTheYesDispatches(_Case):
    def accept(self, command: str, tool: str, arguments=None):
        registry = self.router._tools
        asked, dispatched = [], []
        real = registry.refusal_before_review

        def recording_refusal(call, **kwargs):
            asked.append((call.name, dict(call.arguments),
                          kwargs.get("count_call", True)))
            return real(call, **kwargs)

        def recording_execute(call, **kwargs):
            dispatched.append((call.name, dict(call.arguments)))
            raise _Stopped()

        counts = dict(registry._tool_call_counts)
        with mock.patch.object(registry, "refusal_before_review",
                               side_effect=recording_refusal):
            line = self.stage(command, tool, arguments)
        self.assertTrue(line, f"no offer was made for {tool} {command!r}")
        self.assertEqual(registry._tool_call_counts, counts,
                         "the offer's check was counted as a call")
        with mock.patch.object(registry, "execute",
                               side_effect=recording_execute):
            self.router._resolve_pending_action_offer("yes", 0.0)
        return asked, dispatched

    def assertAskedIsDispatched(self, command, tool, arguments=None):
        asked, dispatched = self.accept(command, tool, arguments)
        self.assertEqual(len(dispatched), 1, dispatched)
        self.assertEqual([(name, args) for name, args, _ in asked], dispatched,
                         "the offer was asked about another call than the "
                         "one its yes dispatches")
        self.assertEqual([count for _, _, count in asked], [False])

    def test_a_shell_line(self):
        self.assertAskedIsDispatched("ls /srv", "run_command")

    def test_a_package_action(self):
        self.assertAskedIsDispatched("pkm install steam", "run_command")

    def test_a_structured_write(self):
        self.assertAskedIsDispatched(
            f"write {self.home}/notes.txt", "write_file",
            {"path": f"{self.home}/notes.txt", "content": "x"})

    def test_a_structured_action_of_another_tool_runs_its_line(self):
        # A structured action of a tool _run_staged_action has no branch for
        # is dispatched as its line, so its line is what is asked.
        self.assertAskedIsDispatched(
            f"cat {self.home}/notes.txt", "read_file",
            {"path": f"{self.home}/notes.txt"})


if __name__ == "__main__":
    unittest.main()
