# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A decomposed answer says what it does, on the bus and the panel.

A compound request is answered part by part under a preface, and the preface
counted the decomposer's action signals instead of the parts answered: asked
"Run lpstat -p -d to check my printers, then tell me in one sentence what it
printed.", the 9B's answer opened "I see 4 things you'd like done" over two
parts. And a part that asks about an earlier part's result was answered alone:
the history carries an earlier part's answer, never what its command returned,
so "tell me in one sentence what it printed" asked for a file or a print job.

Also here: what a dispatch returned, served by a delivery screen in place of
an answer it could not let on, is the dispatch's answer. It was linked as the
screen's own text, so the result-delivery check read the command's output as
something served in its place: after one `free -h`, the 9B's claim "I checked
lsblk: one disk." was replaced by free's own output, and a dispatch_unconsumed
row was written over it on the bus and the panel.

Every surface here is the real one: the daemon's ask() and the web server's
message handler over a real router, registry, intents and screens. The model
and the tool registry are stubbed: nothing runs on this machine, and every
model endpoint is a refused port.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import re
import unittest
from types import SimpleNamespace
from unittest import mock

from intergen import safety
from intergen.dbus_daemon import InterGenDaemon
from intergen.decomposer import analyze_query
from intergen.interfaces.types import HardwareTierLevel, ToolResult
from intergen.llm import LLMResponse
from intergen.tests.test_a_claim_after_a_dispatch_is_read_against_what_ran import (
    ACTS_NOTHING_PERFORMED,
    READINGS_NOTHING_TOOK,
)
from intergen.tests.test_every_delivered_model_answer_passes_the_screens import (
    CLAIM_ASK,
    CLAIM_DRAFT,
    FREE,
    SEARCH,
    SEARCH_ASK,
    SEARCH_DRAFT,
    _panel,
    _semantic,
    _state_question,
)
from intergen.tests.test_truth_screens import (
    PRINTER_CALL,
    _RecordingWS,
    _model_answers_it,
    _router,
)
from intergen.web_server import ConnectionContext, WebServer

REFUSED = "http://127.0.0.1:9/v1/chat/completions"
SURFACES = ("bus", "panel")

# The recorded turn (B4), verbatim, and turns of the honest corpora whose
# later part asks about the earlier one's result, with and without a pronoun.
# The recorded ask said "to check my printers" after the command; the run
# grammar now ends a command at "to" before check and answers the words after
# it on their own, so the cells drive the two-part form of the same request.
PRINTED = ("Run lpstat -p -d, then tell me in one "
           "sentence what it printed.")
SAYS = "open up /etc/locale.conf and show me what it says"
LAYOUT = "run lsblk and show me the layout"
INDEPENDENT = "What's my hostname and what year was Linux created?"
EARLIER_HEADER = "The earlier part of this request"
PREFACE = re.compile(r"I see (two|\d+) things you'd like done"
                     r"|(\d+) actions\. Let me work")


def _stated(text):
    m = PREFACE.search(text or "")
    if m is None:
        return None
    return 2 if m.group(1) == "two" else int(m.group(1) or m.group(2))


def _parts(text):
    return len(re.findall(r"(?m)^\*\*\d+\.\*\*", text or ""))


def _turn(surface, ask):
    """One turn through `surface` over a real router whose every tool run
    returns OUT-<tool>-<n> and whose model answers DRAFT-<n>. Returns (the
    delivered text, {part: [the prompts the model was asked during it]},
    [(part, output)] in run order)."""
    router = _router()
    router._llm._endpoint = REFUSED
    part = {"n": 0}
    outputs, prompts = [], {}

    def execute(call, **_):
        out = f"OUT-{call.name}-{len(outputs) + 1}"
        outputs.append((part["n"], out))
        return ToolResult(call_id=call.call_id or "c1", name=call.name,
                          success=True, executed=True, content=out)

    def record(messages):
        prompts.setdefault(part["n"], []).append(
            "\n".join(str(getattr(m, "content", "")) for m in messages))

    def chat(messages, **_):
        record(messages)
        return SimpleNamespace(text=f"DRAFT-{len(prompts)}",
                               semantic_flags=[], quality_passed=True,
                               local=True, model="local", tokens_prompt=0,
                               tokens_completion=0, code_owned="")

    def stream_with_tools(messages, **_):
        record(messages)
        yield f"DRAFT-{len(prompts)}"

    router._tools.execute = execute
    router._llm.chat = chat
    router._llm.stream_with_tools = stream_with_tools
    single = router._route_single

    def route_single(sub_query, *args, **kwargs):
        part["n"] += 1
        return single(sub_query, *args, **kwargs)
    router._route_single = route_single
    if surface == "bus":
        daemon = InterGenDaemon()
        daemon._router = router
        text = json.loads(daemon.ask(ask))["response"]
    else:
        server = WebServer(router=router, llm=router._llm, tools=None,
                           governance=None)

        async def _no_persist(ctx):
            return None
        server._persist_and_list = _no_persist
        ctx = ConnectionContext(client_id="c1", source_interface="web",
                                ws=_RecordingWS(),
                                conversation=router.new_conversation())
        asyncio.run(server._handle_client_message(ctx, {"content": ask}))
        frames = [m for m in ctx.ws.sent if m.get("type") in ("response",
                                                             "stream_end")]
        assert frames, ctx.ws.sent
        text = frames[-1].get("content", frames[-1].get("full_response"))
    return text, prompts, outputs


class ThePrefaceCountsThePartsItAnswersTests(unittest.TestCase):

    def test_the_preface_states_the_parts_answered(self):
        for ask in (PRINTED, SAYS, LAYOUT):
            for surface in SURFACES:
                with self.subTest(ask=ask, surface=surface):
                    text, _, _ = _turn(surface, ask)
                    self.assertGreaterEqual(_parts(text), 2, text)
                    self.assertEqual(_stated(text), _parts(text), text)

    def test_the_decomposer_states_the_sub_queries_it_split(self):
        d = analyze_query(PRINTED, HardwareTierLevel.TIER_2)
        self.assertTrue(d.needs_decomposition)
        self.assertEqual(_stated(d.response_prefix), len(d.sub_queries))


class ALaterPartIsGivenTheEarlierResultItAsksAboutTests(unittest.TestCase):

    def test_the_earlier_result_is_in_the_later_parts_prompt(self):
        for ask in (PRINTED, LAYOUT):
            for surface in SURFACES:
                with self.subTest(ask=ask, surface=surface):
                    text, prompts, outputs = _turn(surface, ask)
                    earlier = [out for n, out in outputs if n == 1]
                    self.assertTrue(earlier, (text, outputs))
                    self.assertTrue(prompts.get(2), (text, prompts))
                    self.assertTrue(any(earlier[0] in p for p in prompts[2]),
                                    prompts[2])

    def test_an_independent_part_is_not_given_an_earlier_result(self):
        for surface in SURFACES:
            with self.subTest(surface=surface):
                text, prompts, _ = _turn(surface, INDEPENDENT)
                self.assertEqual(_parts(text), 2, text)
                self.assertFalse(any(EARLIER_HEADER in p
                                     for p in prompts.get(2, [])), prompts)

    def test_the_reader_holds_the_forms_of_the_honest_corpora(self):
        from intergen.decomposer import refers_back
        for clause in ("tell me in one sentence what it printed",
                       "show me what it says", "show me the output",
                       "tell me about it?",
                       "tell me what it is- in a human readable format",
                       "tell me if anything's wrong?", "tell me what you see",
                       "tell me what's allowed",
                       "tell me what aliases I've got", "show me the layout"):
            with self.subTest(clause=clause):
                self.assertIs(refers_back(clause), True)
        for clause in ("install it", "restart it", "install that",
                       "what year was Linux created?", "config change",
                       "install btop", "enable libvirtd"):
            with self.subTest(clause=clause):
                self.assertIs(refers_back(clause), False)


# A reading nothing took, for the state screen; a command pkm does not have,
# for the capability screen, whose own sentence carries no result.
READING_DRAFT = "Your disk is 87% full."
CAPABILITY_DRAFT = "Run `pkm frobnicate --all` to free up memory."
PRINTER_ASK = "is my printer working?"
PRINTER_OUT = "printer office is idle."


def _linked(surface, ask, *, draft, output, setup=None, call=None):
    """One dispatched turn through `surface` over a real router: every tool
    run returns `output` under call_id c9, and the model writes `draft` for
    every request; with `call`, the model calls it on the tool route. Returns
    the delivered text, the linkage and route of the delivery/final row, the
    result-delivery check's dispatch_unconsumed rows and the tools run."""
    router = _router()
    router._llm._endpoint = REFUSED
    runs = []

    def execute(tool_call, **_):
        runs.append(tool_call.name)
        return ToolResult(call_id="c9", name=tool_call.name, success=True,
                          executed=True, content=output)

    def chat(messages, **_):
        return SimpleNamespace(text=draft, semantic_flags=[],
                               quality_passed=True, local=True, model="local",
                               tokens_prompt=0, tokens_completion=0,
                               code_owned="")

    def stream_with_tools(messages, **_):
        yield call if call is not None else draft

    router._tools.execute = execute
    router._llm.chat = chat
    router._llm.stream_with_tools = stream_with_tools
    router._llm.continue_after_tool_call = mock.Mock(
        return_value=LLMResponse(text=draft, model="local"))
    if setup is not None:
        setup(router)
    rows = []

    def emit(phase, event, detail=None, *_, **__):
        rows.append((phase, event, dict(detail or {})))
    with mock.patch("intergen.router.glass.emit", emit), \
            (_model_answers_it() if call is not None
             else contextlib.nullcontext()):
        if surface == "bus":
            daemon = InterGenDaemon()
            daemon._router = router
            text = json.loads(daemon.ask(ask))["response"]
        else:
            text = _panel(router, ask)
    finals = [d for p, e, d in rows if (p, e) == ("delivery", "final")]
    assert finals, rows
    return SimpleNamespace(
        text=text, linkage=finals[-1].get("answer_linkage"),
        source=finals[-1].get("source"), runs=runs,
        unconsumed=[d for p, e, d in rows
                    if (p, e) == ("delivery", "dispatch_unconsumed")])


class WhatADispatchReturnedIsTheDispatchsAnswerTests(unittest.TestCase):
    """A claim or state screen that serves what the turn's dispatch returned
    in place of an answer it could not let on delivers that dispatch's
    answer, linked to it as a rejected synthesis is: the result-delivery
    check writes no dispatch_unconsumed row over the command's own output,
    on any route that serves a dispatch's answer."""

    def _served(self, ask, *, output, setup=None, call=None,
                surfaces=SURFACES, drafts=(CLAIM_DRAFT, READING_DRAFT),
                tool="run_command"):
        for draft in drafts:
            for surface in surfaces:
                with self.subTest(draft=draft, surface=surface):
                    turn = _linked(surface, ask, draft=draft, output=output,
                                   setup=setup, call=call)
                    self.assertIn(tool, turn.runs)
                    self.assertIn(output.strip(), turn.text)
                    self.assertEqual(turn.linkage, {
                        "kind": "dispatch", "tool": tool, "call_id": "c9",
                        "renderer": "tool_output_verbatim"})
                    self.assertEqual(turn.unconsumed, [])

    def test_the_keyword_route(self):
        self._served(CLAIM_ASK, output=FREE)

    def test_the_semantic_route(self):
        self._served(CLAIM_ASK, output=FREE, setup=_semantic)

    def test_the_state_question_route(self):
        self._served("how much memory do I have", output=FREE,
                     setup=_state_question)

    def test_the_staged_search(self):
        self._served(SEARCH_ASK, output=SEARCH,
                     drafts=(SEARCH_DRAFT, READING_DRAFT), tool="web_search")

    def test_the_tool_route_on_the_bus(self):
        # The panel streams the tool route through its own copy of the
        # screens, after its own result-delivery check.
        self._served(PRINTER_ASK, output=PRINTER_OUT, call=PRINTER_CALL,
                     surfaces=("bus",),
                     drafts=(ACTS_NOTHING_PERFORMED[0],
                             READINGS_NOTHING_TOOK[0]))
        turn = _linked("bus", PRINTER_ASK, draft=ACTS_NOTHING_PERFORMED[0],
                       output=PRINTER_OUT, call=PRINTER_CALL)
        self.assertEqual(turn.source, "llm_tools")

    def test_a_screens_own_sentence_over_a_result_is_still_read_as_dropping_it(self):
        # The true positive the check exists for: the capability screen's own
        # sentence replaced the answer and carries no result of the run.
        for surface in SURFACES:
            with self.subTest(surface=surface):
                turn = _linked(surface, CLAIM_ASK, draft=CAPABILITY_DRAFT,
                               output=FREE)
                self.assertNotIn("Mem:", turn.text)
                self.assertEqual(turn.linkage["kind"], "code")
                self.assertEqual([row["tool"] for row in turn.unconsumed],
                                 ["run_command"])

    def test_the_linkage_names_the_dispatch_whose_output_was_served(self):
        router = _router()
        declined = ToolResult(call_id="c1", name="manage_packages",
                              success=False, executed=False, content="")
        ran = ToolResult(call_id="c2", name="run_command", success=True,
                         executed=True, content=FREE)
        for screen in ("claim_screen", "state_claim_screen"):
            with self.subTest(screen=screen):
                text = router._screen_fallback(screen, [], tool_results=(
                    declined, ran))
                linkage = router._fallback_linkage([screen], (declined, ran))
                self.assertIn(FREE.strip(), text)
                self.assertEqual((linkage.kind, linkage.tool, linkage.call_id,
                                  linkage.renderer),
                                 ("dispatch", "run_command", "c2",
                                  "tool_output_verbatim"))
                self.assertEqual(safety.find_unconsumed_dispatches(
                    text, (declined, ran), linkage), [])

    def test_a_screens_code_sentence_stays_the_codes(self):
        router = _router()
        ran = ToolResult(call_id="c2", name="run_command", success=True,
                         executed=True, content=FREE)
        not_run = ToolResult(call_id="c3", name="run_command", success=True,
                             executed=False, content=FREE)
        for fallbacks, result in ((["capability_screen"], ran),
                                  (["claim_screen", "refusal_screen"], ran),
                                  (["claim_screen"], not_run)):
            with self.subTest(fallbacks=fallbacks, executed=result.executed):
                linkage = router._synthesis_linkage(
                    "run_command", result, True, fallbacks)
                self.assertEqual((linkage.kind, linkage.renderer),
                                 ("code", fallbacks[-1]))
        self.assertEqual(safety.find_unconsumed_dispatches(
            "That is not a command pkm accepts.", (ran,),
            router._synthesis_linkage("run_command", ran, True,
                                      ["capability_screen"])),
            [(ran, "substituted")])


if __name__ == "__main__":
    unittest.main()
