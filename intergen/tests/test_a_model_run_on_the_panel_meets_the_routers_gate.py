# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A run the model makes on the panel meets the gate it meets on the bus.

The router's model stage holds every call the model made to the turn's text as
typed before the registry (ConversationRouter._model_call_not_as_typed): a run
whose last word a "?" may belong to ("what is the output of ls *.tx?") is not
made, whichever reading the model chose, and the person is told both readings.
The panel's stream dispatched the model's calls itself, after route() had
returned, and sent both readings to the run tool with nothing told; so did the
regeneration a screen hands back to that stream. Both now ask the router's gate
first (model_call_refused) and tell its refusal in the same words as the bus.

The rows of the model's route on the bus are replayed on the panel: the
final-mark cells (both readings, every frame of the model's route, the
backticked command, each provenance), and the guards that the gate refuses
nothing else (every frame and command that runs as typed, a closing mark the
rule does not reach, a plain command).

The router, registry and matcher are real; every tool's execute is a recorder
and the model a stand-in that proposes the run tool with the command it is
given when it is offered tools (_Turns, the harness of
test_the_tool_route_reads_the_text_as_typed.py); no child process starts.
"""
import asyncio
import os
import unittest
from unittest import mock

from intergen import router as router_module
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall
from intergen.router import RegenerationCalledATool
from intergen.tests.test_the_tool_route_reads_the_text_as_typed import (
    COMMANDS, FRAMES, _WS, _Turns, _last_user)
from intergen.web_server import ConnectionContext, WebServer

ASKED = "what is the output of ls *.tx?"
READINGS = ("ls *.tx", "ls *.tx?")
MODEL_FRAMES = ("try running {c}", "what is the output of {c}", "{c}",
                "use the shell to run {c}", "execute the command {c}",
                "run this command: {c}")


def _call(command, provenance=Provenance.USER_DIRECT):
    return ToolCall(name="run_command", arguments={"command": command},
                    call_id="model-1", source_of_request=provenance)


class _Panel:
    """One turn on the panel as it serves it: route() with decide_only, then,
    on the model's route, the panel's stream; the model proposes ``call`` when
    it is offered tools. With ``regenerate`` the stream's answer is text and a
    screen's regeneration calls the tool (raised where the delivery screens
    run while the turn offers regenerations tools), handed back to the
    stream."""

    def __init__(self, turn, call, *, regenerate=False):
        self.turns = _Turns(locked=False, call=None if regenerate else (lambda seen: call))
        router = self.turns.router
        conversation = router.new_conversation()
        server = WebServer(router=router, llm=router._llm, tools=router._tools,
                           governance=None)
        ws = _WS()
        ctx = ConnectionContext(client_id="c1", source_interface="web", ws=ws,
                                conversation=conversation)
        if regenerate:
            original = server._deliver_the_streamed_answer
            raised = []

            async def deliver(*a, **k):
                if not raised and router_module._REGENERATION_OFFER.get() is not None:
                    raised.append(call)
                    raise RegenerationCalledATool(call, "a delivery screen")
                return await original(*a, **k)

            def text_first(messages, *, tools=(), **_kw):
                if tools:
                    self.turns.handed.append(_last_user(messages))
                yield "(the stand-in's answer)"
            server._deliver_the_streamed_answer = deliver
            router._llm.stream_with_tools = text_first
            self.regenerated = raised
        with mock.patch("subprocess.Popen", side_effect=OSError("no child process here")):
            decided = router.route(turn, decide_only=True, conversation=conversation)
            self.source = decided.source
            if decided.source == "llm_tools" and not decided.handled:
                asyncio.run(server._stream_llm_response(ctx, "t1", turn, decided))
        # A turn the route answered itself is sent as the route's text; the
        # model's route is told in the stream's tokens.
        self.told = (decided.text or "") if decided.handled else "".join(
            m.get("token", "") for m in ws.sent if m.get("type") == "stream_token")
        self.runs = self.turns.runs


class AModelRunOnThePanelMeetsTheRoutersGate(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch("intergen.wiki_retrieval.WikiRetrieval", lambda *a, **k: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _assert_asked(self, panel, reading):
        other = READINGS[1] if reading == READINGS[0] else READINGS[0]
        self.assertEqual(panel.source, "llm_tools")
        self.assertEqual(panel.runs, [])
        self.assertIn(f"Nothing was run: I read the command as `{reading}`", panel.told)
        self.assertIn(f"`{other}`", panel.told)
        self.assertIn("without a shell", panel.told)

    def test_the_panels_stream_runs_neither_reading_and_tells_both(self):
        for reading in READINGS:
            with self.subTest(reading=reading):
                self._assert_asked(_Panel(ASKED, _call(reading)), reading)

    def test_a_regeneration_handed_back_to_the_stream_runs_neither_reading(self):
        for reading in READINGS:
            with self.subTest(reading=reading):
                panel = _Panel(ASKED, _call(reading), regenerate=True)
                self.assertEqual(len(panel.regenerated), 1)
                self._assert_asked(panel, reading)

    def test_every_provenance_meets_the_gate(self):
        for provenance in (Provenance.USER_DIRECT, Provenance.USER_IMPLIED,
                           Provenance.INGRESS_DERIVED):
            with self.subTest(provenance=provenance.value):
                self._assert_asked(_Panel(ASKED, _call(READINGS[0], provenance)), READINGS[0])

    def test_on_every_frame_of_the_models_route_the_panel_asks(self):
        for frame in MODEL_FRAMES:
            turn = frame.format(c="ls *.tx") + "?"
            for reading in READINGS:
                with self.subTest(turn=turn, reading=reading):
                    panel = _Panel(turn, _call(reading))
                    self.assertEqual(panel.runs, [])
                    self.assertIn("`ls *.tx`", panel.told)
                    self.assertIn("`ls *.tx?`", panel.told)

    def test_a_backticked_mark_is_the_words_on_the_panel(self):
        turn = "I need the output of `ls *.tx?`"
        for reading, runs in (("ls *.tx?", ["ls *.tx?"]), ("ls *.tx", [])):
            with self.subTest(reading=reading):
                self.assertEqual(_Panel(turn, _call(reading)).runs, runs)

    def test_a_command_the_model_was_handed_as_typed_still_runs_on_the_panel(self):
        for frame in FRAMES:
            for command in COMMANDS:
                turn = frame.format(c=command)
                panel = _Panel(turn, _call(command))
                with self.subTest(turn=turn, source=panel.source):
                    self.assertEqual(panel.runs, [command])

    def test_a_closing_mark_the_rule_does_not_reach_runs_on_the_panel(self):
        # A word with a brace is asked with a card (safety._fits), so none stands here: on the
        # bus test_a_final_mark_after_a_typed_pattern_is_asked.py holds that this gate lets it by.
        for command in ("ls  -la", "ls notes", 'ls "*.tx"', "ls ~/notes"):
            turn = f"what is the output of {command}?"
            with self.subTest(turn=turn):
                with mock.patch.dict(os.environ, {"HOME": "/home/someone"}):
                    panel = _Panel(turn, _call(command))
                self.assertEqual(panel.source, "llm_tools")
                # The home folder where ~ was typed (tool_registry.with_home_folder).
                self.assertEqual(panel.runs, [command.replace("~", "/home/someone")])

    def test_a_plain_command_runs_on_the_panel_and_through_its_regeneration(self):
        for regenerate in (False, True):
            with self.subTest(regenerate=regenerate):
                panel = _Panel("try running ls -la", _call("ls -la"), regenerate=regenerate)
                self.assertEqual(panel.runs, ["ls -la"])


if __name__ == "__main__":
    unittest.main()
