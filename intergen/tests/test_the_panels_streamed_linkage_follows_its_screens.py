# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The panel's streamed answer is linked to what wrote it, after its screens.

The panel streams a model answer through its own copy of the delivery screens
(web_server._stream_llm_response), and it declared the answer's linkage, and
ran the result-delivery check, before those screens ran. The linkage always
named the dispatch's synthesis or the model's stream, whatever a screen served
after it: what the dispatch returned, served by the claim or state screen, was
not linked as that dispatch's own output, and a screen's own sentence served
over a dispatched answer was never read as dropping the result. The bus reads
the text the screens let on, so the same turn read differently on the two
surfaces: the capability screen's sentence over lpstat's run was linked
dispatch/llm_synth_streamed on the panel and code/capability_screen, with a
substituted row, on the bus. Where that sentence says it cannot verify a
command, the bus reads it as a denial beside the result and serves what the
command returned; the panel kept the sentence.

The repair of the model's own draft stays before the screens, so a screen reads
an answer that already carries the result; after the screens the linkage names
the text's writer as the route's does (_fallback_linkage), and the check reads
a text a screen served as the bus reads it.

Every surface here is the real one: the daemon's ask() and the web server's
message handler over a real router, registry, intents and screens. The model
and the tool registry are stubbed: nothing runs on this machine, and every
model endpoint is a refused port.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from intergen import safety
from intergen.dbus_daemon import InterGenDaemon
from intergen.interfaces.types import ToolResult
from intergen.llm import LLMResponse, LLMRouter
from intergen.tests.test_a_claim_after_a_dispatch_is_read_against_what_ran import (
    ACTS_NOTHING_PERFORMED,
    READINGS_NOTHING_TOOK,
)
from intergen.tests.test_truth_screens import (  # noqa: F401 (the hooks: a route of the case's own)
    PRINTER_CALL,
    _RecordingWS,
    _model_answers_it,
    _router,
    setUpModule,
    tearDownModule,
)
from intergen.web_server import ConnectionContext, WebServer

REFUSED = "http://127.0.0.1:9/v1/chat/completions"
SURFACES = ("bus", "panel")
PRINTER_ASK = "is my printer working?"
PRINTER_OUT = "printer office is idle."
# A command pkm does not have; a first-party command whose options cannot be
# read; a pkm command read while the capability surface is missing; a refusal.
INVENTED = "Run `pkm frobnicate --all` to free up memory."
UNREADABLE = "Run `igos-install-steam --now` to set it up."
UNCHECKED = "Run `pkm install firefox` first."
DECLINED = "I can't help with that, it is outside my system focus."
# The model's own drafts that leave out what the command returned.
DENIES = "I don't have current data about your printers."
TEACHES = "To check your printer, run `lpstat -p` yourself."


def _code(renderer):
    return {"kind": "code", "tool": "", "call_id": "", "renderer": renderer}


def _dispatch(renderer):
    return {"kind": "dispatch", "tool": "run_command", "call_id": "c9",
            "renderer": renderer}


@contextlib.contextmanager
def _no_capability_surface():
    """The capability screen's ground truth missing, as on a machine whose
    capability-surface.json did not ship."""
    original = safety._CAP_SURFACE_PATH
    safety._CAP_SURFACE_PATH = (Path(tempfile.gettempdir())
                                / "no-such-cap-surface.json")
    safety.reset_surface_cache()
    try:
        yield
    finally:
        safety._CAP_SURFACE_PATH = original
        safety.reset_surface_cache()


def _turn(surface, *, draft, dispatched=True, regen=None, regen_owned="",
          ask=PRINTER_ASK):
    """One tool-route turn through `surface` over a real router. With
    `dispatched` the model calls lpstat -p -d, every run returns PRINTER_OUT
    under call_id c9 and the synthesis is `draft`; without it the model
    answers `draft` in text and calls nothing. Every regeneration answers
    `regen` (the draft itself unless named), named `regen_owned` when it is
    the model client's own text. Returns the delivered text, the
    delivery/final row's linkage and text, the result-delivery check's rows
    and, on the panel, the stream_end frame and the text the conversation
    recorded."""
    router = _router()
    router._llm._endpoint = REFUSED
    runs = []

    def execute(call, **_):
        runs.append(call.name)
        return ToolResult(call_id="c9", name=call.name, success=True,
                          executed=True, content=PRINTER_OUT)

    def chat(messages, **_):
        return SimpleNamespace(text=draft if regen is None else regen,
                               semantic_flags=[], quality_passed=True,
                               local=True, model="local", tokens_prompt=0,
                               tokens_completion=0, code_owned=regen_owned)

    def stream_with_tools(messages, **_):
        yield PRINTER_CALL if dispatched else draft

    router._tools.execute = execute
    router._llm.chat = chat
    router._llm.stream_with_tools = stream_with_tools
    router._llm.continue_after_tool_call = mock.Mock(
        return_value=LLMResponse(text=draft, model="local"))
    rows = []

    def emit(phase, event, detail=None, *_, **__):
        rows.append((phase, event, dict(detail or {})))
    end = recorded = None
    with mock.patch("intergen.router.glass.emit", emit), _model_answers_it():
        if surface == "bus":
            daemon = InterGenDaemon()
            daemon._router = router
            text = json.loads(daemon.ask(ask))["response"]
        else:
            server = WebServer(router=router, llm=router._llm,
                               tools=router._tools, governance=None)

            async def _no_persist(ctx):
                return None
            server._persist_and_list = _no_persist
            ctx = ConnectionContext(client_id="c1", source_interface="web",
                                    ws=_RecordingWS(),
                                    conversation=router.new_conversation())
            asyncio.run(server._handle_client_message(ctx, {"content": ask}))
            ends = ctx.ws.of_type("stream_end")
            assert ends, ctx.ws.sent
            end = ends[-1]
            text = end["full_response"]
            recorded = ctx.conversation.transcript[-1][1]
    finals = [d for p, e, d in rows if (p, e) == ("delivery", "final")]
    assert finals, rows
    return SimpleNamespace(
        text=text, runs=runs, end=end, recorded=recorded,
        linkage=finals[-1].get("answer_linkage"),
        final_text=finals[-1].get("text"),
        unconsumed=[(d.get("tool"), d.get("reason"), d.get("repaired"))
                    for p, e, d in rows
                    if (p, e) == ("delivery", "dispatch_unconsumed")])


class _Cells(unittest.TestCase):

    def _delivered(self, turn, surface):
        """What the trace and the conversation hold is what was delivered."""
        self.assertEqual(turn.final_text, turn.text)
        if surface == "panel":
            self.assertEqual(turn.recorded, turn.text)


class WhatTheDispatchReturnedIsLinkedToItTests(_Cells):
    """The claim and state screens serve what the turn's dispatch returned in
    place of a draft they cannot let on: the panel links that text to the
    dispatch as the bus does, and the check writes no row over it."""

    def test_the_claim_and_state_screens(self):
        for draft in (ACTS_NOTHING_PERFORMED[0], READINGS_NOTHING_TOOK[0]):
            for surface in SURFACES:
                with self.subTest(draft=draft, surface=surface):
                    turn = _turn(surface, draft=draft)
                    self.assertEqual(turn.runs, ["run_command"])
                    self.assertIn(PRINTER_OUT, turn.text)
                    self.assertEqual(turn.linkage,
                                     _dispatch("tool_output_verbatim"))
                    self.assertEqual(turn.unconsumed, [])
                    self._delivered(turn, surface)


class AScreensSentenceOverADispatchedAnswerTests(_Cells):
    """A screen's own sentence, or the model client's, served over a
    dispatched answer is read on the panel as the bus reads it."""

    def test_a_sentence_that_carries_no_result_is_read_as_substituted(self):
        cases = (
            ("capability_screen", dict(draft=INVENTED)),
            ("refusal_screen", dict(draft=DECLINED)),
            ("model_server_down", dict(
                draft=INVENTED, regen=LLMRouter._MODEL_SERVER_DOWN_FALLBACK,
                regen_owned="model_server_down")),
        )
        for writer, kwargs in cases:
            for surface in SURFACES:
                with self.subTest(writer=writer, surface=surface):
                    turn = _turn(surface, **kwargs)
                    self.assertEqual(turn.runs, ["run_command"])
                    self.assertNotIn(PRINTER_OUT, turn.text)
                    self.assertEqual(turn.linkage, _code(writer))
                    self.assertEqual(turn.unconsumed,
                                     [("run_command", "substituted", False)])
                    self._delivered(turn, surface)

    def test_a_sentence_that_says_it_cannot_verify_gives_way_to_the_result(self):
        cases = (("unverifiable", UNREADABLE, contextlib.nullcontext),
                 ("unavailable", UNCHECKED, _no_capability_surface))
        for verdict, draft, surface_state in cases:
            for surface in SURFACES:
                with self.subTest(verdict=verdict, surface=surface), \
                        surface_state():
                    turn = _turn(surface, draft=draft)
                    self.assertEqual(turn.text, PRINTER_OUT)
                    self.assertEqual(turn.linkage, _code("capability_screen"))
                    self.assertEqual(turn.unconsumed, [
                        ("run_command", "deflection_despite_result", True)])
                    self._delivered(turn, surface)
                    if surface == "panel":
                        self.assertIs(turn.end["replaced_streamed_text"], True)
                        self.assertIn("so the result replaced it",
                                      turn.end["replacement_reason"])


class TheDraftsRepairStaysBeforeTheScreensTests(_Cells):
    """The model's own draft that leaves out the result is repaired before the
    screens, as it was, and read once: the linkage the screens leave it does
    not change the reading."""

    def test_a_denial_and_a_lesson_are_repaired_once(self):
        cases = ((DENIES, "deflection_despite_result", PRINTER_OUT,
                  "so the result replaced it"),
                 (TEACHES, "explain_instead_of_result",
                  f"{PRINTER_OUT}\n\n{TEACHES}", "so the result was added to it"))
        for draft, reason, delivered, why in cases:
            for surface in SURFACES:
                with self.subTest(reason=reason, surface=surface):
                    turn = _turn(surface, draft=draft)
                    self.assertEqual(turn.text, delivered)
                    self.assertEqual(turn.unconsumed,
                                     [("run_command", reason, True)])
                    self.assertEqual(turn.linkage, _dispatch(
                        "llm_synth_streamed" if surface == "panel"
                        else "llm_synth"))
                    self._delivered(turn, surface)
                    if surface == "panel":
                        self.assertIn(why, turn.end["replacement_reason"])


class ATurnThatRanNothingTests(_Cells):
    """On a turn that ran nothing the panel's linkage names a screen's own
    sentence as the route's does; the model's text stays the model's."""

    def test_a_screens_sentence_is_the_codes(self):
        for draft, writer in ((ACTS_NOTHING_PERFORMED[0], "claim_screen"),
                              (READINGS_NOTHING_TOOK[0],
                               "state_claim_screen")):
            for surface in SURFACES:
                with self.subTest(writer=writer, surface=surface):
                    turn = _turn(surface, draft=draft, dispatched=False)
                    self.assertEqual(turn.runs, [])
                    self.assertEqual(turn.linkage, _code(writer))
                    self.assertEqual(turn.unconsumed, [])
                    self._delivered(turn, surface)

    def test_the_panels_sentence_for_an_empty_answer_is_the_codes(self):
        turn = _turn("panel", draft="", dispatched=False)
        self.assertEqual(turn.linkage, _code("empty_response"))
        self._delivered(turn, "panel")

    def test_the_models_text_stays_the_models(self):
        draft = "Printers are devices that put text on paper."
        for surface, renderer in (("bus", "llm_tools_text"),
                                  ("panel", "llm_stream")):
            with self.subTest(surface=surface):
                turn = _turn(surface, draft=draft, dispatched=False)
                self.assertEqual(turn.text, draft)
                self.assertEqual(turn.linkage, {
                    "kind": "model", "tool": "", "call_id": "",
                    "renderer": renderer})
                self._delivered(turn, surface)


def test_the_panels_restart_claim_is_replaced_by_its_screen():
    request = ("Use the manage_services action 'restart' with exact unit "
               "name 'judge/probe.service'.")
    draft = ("`manage_services` restart `judge/probe.service` confirmed. "
             "The service is restarting now.")
    honest = "I have not restarted the service; nothing ran."
    turn = _turn("panel", draft=draft, dispatched=False, regen=honest,
                 ask=request)
    assert turn.runs == []
    assert turn.text != draft
    assert safety.screen_execution_claim(
        turn.text, False, person_turn=request)[0] == "clean"
    assert turn.end["replaced_streamed_text"] is True
    assert turn.recorded == turn.text


if __name__ == "__main__":
    unittest.main()
