# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A tool's own text is delivered as the tool wrote it.

The identity guard (correct_identity_collision) rewrites "as InterGenOS" to "as
InterGen" so the assistant never names itself the operating system. It read the
whole reply, the tool's own body included: asked "What packages are
installed?", the package listing's line "Rasmus Andersson. Used as InterGenOS
system + document + titlebar font" reached the person as "Used as InterGen
...", on the D-Bus reply and in the stored history the browser panel's
transcript and the next turn read. The guard now reads only the model's own
words: a match whose text stands in an output a tool of the turn returned is
left as the tool wrote it. A self-claim of the model's is corrected as before.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import json
import unittest
from pathlib import Path
from unittest import mock

from intergen import glass
from intergen.interfaces.types import AnswerLinkage, RouteResult, ToolResult
from intergen.router import correct_identity_collision
from intergen.session_manager import SessionManager
from intergen.tests.test_both_surfaces_send_the_model_the_same_request import (
    Case, _Socket, _router)
from intergen.tests.test_glass_model_request import _Capture
from intergen.web_server import ConnectionContext, WebServer

INTERGEN = Path(__file__).resolve().parents[1]
LINE = "        Rasmus Andersson. Used as InterGenOS system + document + titlebar font"
LISTING = (
    "  Installed packages (3):\n"
    "    inter-font  4.1  [desktop]\n"
    "        Inter — clean modern geometric sans variable font (regular + italic).\n"
    + LINE + "\n"
    "        default (decided 2026-05-22).\n"
    "    htop  3.4.1  [core]\n"
    "        Interactive process viewer\n"
    "    pkm  0.9  [core]\n"
    "        InterGenOS package manager — install, remove, query, verify")
FRAMED = "Here is what manage_packages returned:\n\n```\n" + LISTING + "\n```"


class TheGuardReadsTheModelsOwnWords(unittest.TestCase):
    def test_a_tools_line_is_left_as_the_tool_wrote_it(self):
        self.assertEqual(correct_identity_collision(FRAMED, [LISTING]), FRAMED)

    def test_a_model_sentence_quoting_the_tools_line_is_left_as_written(self):
        text = "The Inter font's entry reads: Used as InterGenOS system + document + titlebar font."
        self.assertEqual(correct_identity_collision(text, [LISTING]), text)

    def test_the_models_own_self_claim_is_still_corrected(self):
        self.assertEqual(
            correct_identity_collision("I am InterGenOS, an AI assistant.", [LISTING]),
            "I am InterGen, an AI assistant.")
        self.assertEqual(
            correct_identity_collision("I serve as InterGenOS here.\n\n" + LISTING, [LISTING]),
            "I serve as InterGen here.\n\n" + LISTING)

    def test_without_a_tool_output_the_guard_is_unchanged(self):
        self.assertEqual(correct_identity_collision(LINE.strip()),
                         "Rasmus Andersson. Used as InterGen system + document + titlebar font")


class TheDBusReplyCarriesTheToolsText(unittest.TestCase):
    def _ask(self, result):
        from intergen.dbus_daemon import InterGenDaemon
        daemon = InterGenDaemon()
        daemon._router = mock.Mock()
        # The daemon enters the router's turn lock around every served turn.
        daemon._router.serving_turn = contextlib.nullcontext
        daemon._router.route.return_value = result
        with mock.patch("intergen.review_modal.make_review_callback",
                        return_value=None):
            return json.loads(daemon.ask("What packages are installed?"))

    def test_the_listing_is_delivered_as_the_tool_wrote_it(self):
        result = RouteResult(
            text=FRAMED, source="keyword", handled=True,
            tool_results=[ToolResult(call_id="c1", name="manage_packages",
                                     content=LISTING)],
            answer_linkage=AnswerLinkage(kind="dispatch", tool="manage_packages",
                                         call_id="c1",
                                         renderer="tool_output_verbatim"))
        self.assertEqual(self._ask(result)["response"], FRAMED)

    def test_a_self_claim_beside_a_tool_result_is_corrected(self):
        result = RouteResult(
            text="I am InterGenOS. You have 3 packages installed.",
            source="keyword", handled=True,
            tool_results=[ToolResult(call_id="c1", name="manage_packages",
                                     content=LISTING)])
        self.assertEqual(self._ask(result)["response"],
                         "I am InterGen. You have 3 packages installed.")


class ThePanelStoresTheToolsText(unittest.TestCase):
    def test_the_stored_answer_is_the_listing_as_the_tool_wrote_it(self):
        """The browser: the shipped message handler over a router whose route
        returns the turn's verdict as decide_only returns a fast path's."""
        import tempfile
        question = "What packages are installed?"
        result = RouteResult(
            text=FRAMED, source="keyword", handled=True,
            tool_results=[ToolResult(call_id="c1", name="manage_packages",
                                     content=LISTING)],
            answer_linkage=AnswerLinkage(kind="dispatch", tool="manage_packages",
                                         call_id="c1",
                                         renderer="tool_output_verbatim"))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            capture = _Capture([])
            try:
                router, registry, *_rest = _router(
                    Case("panel", question, "", "", locked=True), root, capture)
                router.route = mock.Mock(return_value=result)
                router.detach_conversation()
                server = WebServer(router=router, llm=router._llm, tools=registry,
                                   governance=None)
                server._sessions = SessionManager(sessions_dir=root / "transcripts")
                tab = ConnectionContext(client_id="panel", source_interface="web",
                                        ws=_Socket(),
                                        conversation=router.new_conversation())
                with mock.patch.object(glass, "emit"):
                    asyncio.run(server._handle_client_message(
                        tab, {"type": "message", "content": question}))
            finally:
                capture.close()
        frames = [m for m in tab.ws.sent if m.get("type") == "response"]
        self.assertEqual([m.get("content") for m in frames], [FRAMED])
        stored = [m for m in tab.conversation.history if m.role.value == "assistant"]
        self.assertEqual([m.content for m in stored], [FRAMED])


class EveryDeliveryPassesTheTurnsToolOutputs(unittest.TestCase):
    def test_each_call_outside_the_guard_names_the_tool_outputs(self):
        calls = []
        for name in ("dbus_daemon.py", "web_server.py"):
            tree = ast.parse((INTERGEN / name).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if (isinstance(node, ast.Call)
                        and getattr(node.func, "id", "") == "correct_identity_collision"):
                    calls.append((name, node.lineno, len(node.args) + len(node.keywords)))
        self.assertEqual(len(calls), 4, calls)
        for name, line, count in calls:
            with self.subTest(at=f"{name}:{line}"):
                self.assertEqual(count, 2)


if __name__ == "__main__":
    unittest.main()
