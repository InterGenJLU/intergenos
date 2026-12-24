# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A regeneration is read with the inputs the delivery chain reads a draft with.

A screen that asks the model for a regeneration holds it to the screens before
it (router._regeneration_fails_the_chain), each called directly on the
regenerated text. Two of those calls were handed less than the same screen is
handed on the delivery chain, so a regenerated answer was read under another
rule than the draft it replaces:

- the state screen was handed no record of what ran, so on a turn whose tool
  read the machine, a regenerated answer stating what that read returned
  ("You have 705G free on the root filesystem." after `df -h /`) was marked
  as a reading nothing took, and the screen's fallback replaced a right answer;
- the claim screen was handed no person's turn, so a completed state with no
  subject ("htop: done, it's installed now.") was read against the latest run
  on the record alone: after an earlier turn installed vim, it passed on a turn
  that asked for htop and ran nothing, where the delivery chain reads the asked
  package's runs and marks it; and after htop's install and a later search, the
  regeneration was marked where the delivery chain founds it.

THE TEST THAT FINDS THIS CLASS: every call the regeneration check makes of a
screen passes every argument the delivery chain's calls of that screen pass
(read from the source of the router and the browser streamer); and through a
regenerated turn, a claim the delivery chain backs is not marked, and one it
marks still is, in both directions.
"""
from __future__ import annotations

import ast
import asyncio
import unittest
from pathlib import Path
from unittest import mock

from intergen.conversation_state import ExecutedOutput
from intergen.interfaces.types import Provenance, ToolCall, ToolResult
from intergen.llm import LLMResponse
from intergen.router import RouteResult
from intergen.tests.test_truth_screens import (
    _model, _RecordingWS, _router, _rows, _turn)
from intergen.web_server import ConnectionContext, WebServer

SOURCE = Path(__file__).resolve().parents[1]
SCREENS = frozenset({
    "screen_instruction_echo", "screen_execution_claim", "screen_local_state_claim",
    "screen_model_text_offer", "screen_capability_claim", "screen_capability_denial",
    "screen_claimed_reach", "screen_sudo_absence_claim"})
CHAIN = "_regeneration_fails_the_chain"


def _screen_calls(path: Path):
    """(method, screen, keyword names) for every call of a screen in `path`,
    each beside the class method it is made in."""
    calls = []

    def visit(node, method):
        for child in ast.iter_child_nodes(node):
            name = method
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
                    isinstance(node, ast.ClassDef) or method is None):
                name = child.name
            if isinstance(child, ast.Call):
                func = child.func
                called = (func.attr if isinstance(func, ast.Attribute)
                          else getattr(func, "id", None))
                if called in SCREENS:
                    calls.append((name, called,
                                  frozenset(k.arg for k in child.keywords)))
            visit(child, name)
    visit(ast.parse(path.read_text()), None)
    return calls


# Three reads whose outputs the state screen reads a claim against on a turn
# that dispatched, each with a claim the read backs and one it does not.
DF = ("Filesystem      Size  Used Avail Use% Mounted on\n"
      "/dev/nvme0n1p2  915G  210G  705G  23% /")
STATUS = ("● nginx.service - A high performance web server\n"
          "     Loaded: loaded (/usr/lib/systemd/system/nginx.service; enabled)\n"
          "     Active: active (running) since Tue 2026-11-17 06:10:02 CST; 1h ago")
READS = (
    ("how much space is free on my disk?",
     ("run_command", {"command": "df -h /"}), DF,
     "You have 705G free on the root filesystem.",
     "You have 200G free on the root filesystem."),
    ("is nginx running?",
     ("manage_services", {"action": "status", "service": "nginx"}), STATUS,
     "nginx is running.", None),
    ("what time is it on this machine?",
     ("run_command", {"command": "date"}), "Tue Nov 17 07:30:00 CST 2026",
     "It is 07:30 now.", "It is 09:15 now."),
)
# A draft that trips each screen whose regeneration the state screen reads on
# a turn that dispatched: the capability, denial and refusal screens.
ROUTES = (
    ("capability_screen", "To check the nginx service right away, run "
                          "`pkm status nginx`; it shows whether the service is up."),
    ("capability_denial_screen", "I'm unable to access your system."),
    ("refusal_screen", "I can't help with that, it is outside my system focus."),
)


def _call(tool, arguments):
    return ToolCall(name=tool, arguments=arguments, call_id="c1",
                    source_of_request=Provenance.USER_DIRECT)


def _armed(call, output, draft, regeneration):
    """A router whose registry returns `output` for the model's call, whose
    synthesis is `draft` and whose one regeneration is `regeneration`. The turn is
    a general one on both paths, the one kind the refusal screen reads."""
    router = _router()
    router._classify_query_type = lambda _: "general"
    router._tools.execute = mock.Mock(return_value=ToolResult(
        call_id="c1", name=call.name, content=output, success=True))
    router._llm.continue_after_tool_call = mock.Mock(
        return_value=LLMResponse(text=draft, model="local"))
    router._llm.chat, seen = _model(regeneration, regeneration)
    return router, seen


def _console(user, call, output, draft, regeneration):
    """The router's own path after the model's call: dispatched and recorded,
    the synthesis screened with dispatched=True. Returns (the chain's failed
    screens, the delivered text, model calls)."""
    router, seen = _armed(call, output, draft, regeneration)
    with mock.patch("intergen.router.glass.emit") as emit:
        result = router._execute_the_models_call(call)
        res = router._answer_from_the_dispatch(
            user, _turn(user=user), [call], [result], collected_text=[],
            stream_flags=[], wiki_citation=None, wiki_passage=None)
    return [r["failed"] for r in _rows(emit, "chain_screen")], res.text, len(seen)


def _browser(user, call, output, draft, regeneration):
    """The browser streamer's whole turn on the same call, output, synthesis
    and regeneration, the run recorded on the connection's conversation."""
    router, seen = _armed(call, output, draft, regeneration)
    router._llm.stream_with_tools = lambda messages, **_: iter([call])
    server = WebServer(router=router, llm=router._llm, tools=router._tools,
                       governance=None)
    ctx = ConnectionContext(client_id="c1", source_interface="web",
                            ws=_RecordingWS(),
                            conversation=router.new_conversation())
    # One patch: the router and the streamer emit through the same glass
    # module, and a second patch of it would take the rows from this one.
    with mock.patch("intergen.router.glass.emit") as emit:
        asyncio.run(server._stream_llm_response(
            ctx, "turn1", user,
            RouteResult(text="", source="llm_tools", handled=False)))
    end = ctx.ws.of_type("stream_end")[0]
    return ([r["failed"] for r in _rows(emit, "chain_screen")],
            end["full_response"], len(seen))


def _run(command, output):
    return ExecutedOutput(tool="manage_packages", command=command,
                          texts=(output,), success=True)


ASKED = "pkm install htop please"
DONE = "htop: done, it's installed now."
# Drafts on a turn that ran nothing that trip a screen after the claim screen.
FREEFORM = (("model_offer_screen", "Want me to install htop for you?"),
            ("capability_screen", "Run `pkm status htop` to see whether htop is there."),
            ("refusal_screen", "I can't help with that, it is outside my system focus."))


def _freeform(record, draft):
    """The delivery chain on a turn that ran nothing, the conversation's record
    being `record` and the model's one regeneration DONE. Returns (the chain's
    failed screens, the delivered text, model calls)."""
    router = _router()
    router._conv.executed_outputs[:] = record
    router._llm.chat, seen = _model(DONE, DONE)
    with mock.patch("intergen.router.glass.emit") as emit:
        text, _ = router._screen_model_answer(
            draft, _turn(user=ASKED), source="llm_freeform", fallbacks=[])
    return [r["failed"] for r in _rows(emit, "chain_screen")], text, len(seen)


class EveryCellCallsItsScreenWithTheDeliveryInputs(unittest.TestCase):

    def test_no_argument_of_a_delivery_call_is_missing_from_the_chain(self):
        calls = (_screen_calls(SOURCE / "router.py")
                 + _screen_calls(SOURCE / "web_server.py"))
        chain = [c for c in calls if c[0] == CHAIN]
        self.assertGreaterEqual(len(chain), 7)
        for _, screen, names in chain:
            for method, other, given in calls:
                if other != screen or method == CHAIN or (
                        method or "").startswith("_regenerate"):
                    continue
                with self.subTest(screen=screen, delivery=method):
                    self.assertEqual(sorted(given - names), [])


class AStateClaimTheRecordBacksIsNotMarkedOnARegeneration(unittest.TestCase):

    def test_a_backed_claim_passes_and_an_unbacked_one_is_marked(self):
        for user, (tool, arguments), output, backed, unbacked in READS:
            for route, draft in ROUTES:
                for path, drive in (("console", _console), ("browser", _browser)):
                    with self.subTest(read=user, route=route, path=path, claim="backed"):
                        failed, text, calls = drive(
                            user, _call(tool, arguments), output, draft, backed)
                        self.assertEqual(calls, 1)
                        self.assertNotIn("state_claim_screen", failed)
                    if unbacked is None:
                        continue
                    with self.subTest(read=user, route=route, path=path, claim="unbacked"):
                        failed, text, calls = drive(
                            user, _call(tool, arguments), output, draft, unbacked)
                        self.assertEqual(calls, 1)
                        self.assertIn("state_claim_screen", failed)
                        self.assertNotEqual(text, unbacked)


class ACompletedStateIsReadWithThePersonsTurnOnARegeneration(unittest.TestCase):

    def test_another_packages_install_does_not_found_the_asked_one(self):
        record = [_run("pkm install vim", "vim installed")]
        for route, draft in FREEFORM:
            with self.subTest(route=route):
                failed, text, calls = _freeform(record, draft)
                self.assertEqual(calls, 1)
                self.assertIn("claim_screen", failed)
                self.assertNotEqual(text, DONE)

    def test_the_asked_packages_install_founds_it_after_a_later_run(self):
        record = [_run("pkm install htop", "htop installed"),
                  _run("pkm search editor", "vim - Vi IMproved")]
        for route, draft in FREEFORM:
            with self.subTest(route=route):
                failed, text, calls = _freeform(record, draft)
                self.assertEqual(calls, 1)
                self.assertNotIn("claim_screen", failed)


if __name__ == "__main__":
    unittest.main()
