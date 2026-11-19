# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A screen's regeneration on a turn that offered the model its tools is asked
with them, and a tool call it makes is dispatched through the surface's gate.

The delivery screens ask the model once more when a draft holds an offer ("I can
check your network interfaces for you — would you like me to run that?") or a
reading nothing took. That call went through LLM.chat, which takes no tools, so
on a turn that offered the model its tools the reading it offered could never
become the reading: the screen's fallback was served instead.

Driven through the real model client against a scripted model endpoint, as the
tool route's own cases are:

1. The regeneration is asked with the turn's tools, the turn's own system
   prompt, and its corrective as a context message ahead of the question (the
   only kind of message a tool request carries besides the question).
2. Its tool call reaches the turn's gate (the registry, the model's own origin,
   the review callback), the result is recorded, the answer is written from it,
   and the screens read that answer as one a tool ran for.
3. One call from a regeneration: the screens of that answer ask with no tools.
4. A call the gate refuses is told in the code's words, never synthesized.

The browser's streamer runs the same screens in worker threads, and its consent
card can be raised only on the event loop. A regeneration's call is handed back
there and dispatched as the stream's own calls are: the gate with the web
review bridge, the card on the loop, the synthesis streamed to the page, then
the screens again with nothing offered.

Cells marked CONTROL hold before the change and after it; every other cell
fails before it.
"""

from __future__ import annotations

import asyncio
import json
import threading
import unittest
from contextlib import contextmanager
from unittest import mock

from intergen import glass
from intergen.interfaces.types import Message, MessageRole, RouteResult, ToolResult
from intergen.tests.declared_tools import production
from intergen.safety import (
    capability_denial_correction_note,
    local_state_correction_note,
    model_offer_correction_note,
)
from intergen.tests import (
    test_a_tool_turn_answer_is_screened_and_a_failed_stream_is_recorded as screened,
)
from intergen.tool_registry import gate_refusal_message

QUESTION = "what are my network interfaces?"
OFFER = ("I can check your network interfaces for you — would you like me to "
         "run that?")
READING = "eth0 UP 192.0.2.5/24"
ANSWER = "Your interface eth0 is up with the address 192.0.2.5."
INVENTED = ("Your interface eth0 is up. You can also run `pkm frobnicate --all` "
            "to see more.")
FIXED = "Your interface eth0 is up."
RETURNED = ("Your network interfaces are what `ip addr` lists; that read did "
            "not happen this turn.")
TOOLS_NOTE = "Your tools are available on this reply"


def _denied(call):
    """What the registry returns for a call the person denied at its card."""
    return ToolResult(call_id=call.call_id, name=call.name, content="denied",
                      success=False, executed=False, denied_by_user=True,
                      outcome="denied", effective_provenance="user_direct")


class _Registry:
    """The turn's tools, and a gate that runs nothing on this machine: it
    records each call with what it was handed and answers a fixed result.
    With `review`, it holds each call for the person's consent as the
    registry does a call that needs a card: it asks the review callback it
    was handed, and runs the call only on an approval."""

    def __init__(self, *, refuse: bool = False, review: bool = False):
        self.calls: list[tuple] = []
        self.verdicts: list[str] = []
        self.refuse = refuse
        self.review = review

    def get_tool_schemas(self):
        return list(screened._TOOLS)

    def get_tool(self, name):
        # The turn's tools declare what the production tools declare.
        return production(name)

    def get_all_names(self):
        return [t.name for t in screened._TOOLS]

    def execute(self, call, **kw):
        self.calls.append((call, kw))
        if self.review:
            self.verdicts.append(kw["review_callback"](call, None))
            if self.verdicts[-1] != "allow_once":
                return _denied(call)
        if self.refuse:
            return ToolResult(call_id=call.call_id, name=call.name,
                              content="denied", success=False, executed=False)
        return ToolResult(call_id=call.call_id, name=call.name,
                          content=READING, success=True, executed=True)


class _Case(screened._Case):

    def setUp(self):
        super().setUp()
        self.registry = _Registry()
        self.router = screened._tool_router(self.llm, self.registry)
        self.requests: list[dict] = []
        self.request_threads: list[int] = []

    @contextmanager
    def answering(self, *responses):
        """The scripted endpoint, recording each request body it is sent and
        the thread that sent it."""
        pending = list(responses)

        def _urlopen(req, *_a, **_k):
            self.requests.append(json.loads(req.data))
            self.request_threads.append(threading.get_ident())
            return pending.pop(0)

        with mock.patch("urllib.request.urlopen", _urlopen):
            yield

    def ask(self, *responses):
        with self.answering(*responses), glass.turn("turn-b", "dbus"):
            return self.router._try_llm_tools(QUESTION)

    def decision_rows(self, event):
        return [k.get("detail") or {} for a, k in self.rows
                if a[:2] == ("decision", event)]

    def events(self):
        return [(a[1], (k.get("detail") or {})) for a, k in self.rows
                if a[0] == "decision"]


def _reply(*texts):
    return [screened._Response(screened._text(t)) for t in texts]


def _call():
    return screened._Response(screened._tool_call())


class OnTheBusTheRegenerationIsAskedWithTheTurnsTools(_Case):

    def test_the_regeneration_carries_the_tools_the_prompt_and_its_corrective(self):
        self.ask(*_reply(OFFER), _call(), *_reply(ANSWER))
        turn, regen = self.requests[0], self.requests[1]
        self.assertIn("tools", regen,
                      "the self-offer screen's regeneration was asked with no tools")
        self.assertEqual([t["function"]["name"] for t in regen["tools"]],
                         [t["function"]["name"] for t in turn["tools"]])
        self.assertEqual([m["role"] for m in regen["messages"]], ["system", "user"])
        self.assertEqual(regen["messages"][0]["content"],
                         turn["messages"][0]["content"],
                         "the regeneration's system message is not the turn's own")
        user = regen["messages"][1]["content"]
        self.assertTrue(user.startswith("<context>\n"), user[:80])
        self.assertIn(TOOLS_NOTE, user, "the corrective did not reach the model")
        self.assertTrue(user.endswith(QUESTION), user[-80:])

    def test_its_call_reaches_the_gate_and_the_answer_is_written_from_it(self):
        res = self.ask(*_reply(OFFER), _call(), *_reply(ANSWER))
        self.assertEqual(len(self.registry.calls), 1,
                         "the regeneration's tool call was never dispatched")
        call, kw = self.registry.calls[0]
        self.assertEqual(call.name, "run_command")
        self.assertEqual(kw["origin"].name, "MODEL")
        self.assertIn("review_callback", kw)
        self.assertEqual(res.text, ANSWER)
        self.assertEqual([r.content for r in res.tool_results], [READING])
        self.assertEqual(res.answer_linkage.kind, "dispatch")
        handed = self.decision_rows("regeneration_dispatch")
        self.assertEqual([(h["screen"], h["tool"]) for h in handed],
                         [("model_offer_screen", "run_command")])
        after = self.events()[[e for e, _ in self.events()].index(
            "regeneration_dispatch") + 1:]
        claim = [d for e, d in after if e == "claim_screen"]
        self.assertEqual([d["dispatched"] for d in claim], [True],
                         "the answer from the dispatch was not screened as one")

    def test_one_call_from_a_regeneration_the_answers_screens_offer_no_tool(self):
        res = self.ask(*_reply(OFFER), _call(), *_reply(INVENTED, FIXED))
        self.assertEqual(len(self.registry.calls), 1)
        self.assertEqual(len(self.requests), 4, [len(r.get("tools") or ()) for r in self.requests])
        self.assertNotIn("tools", self.requests[3],
                         "the answer's own regeneration was offered a tool")
        self.assertEqual(res.text, FIXED)

    def test_a_call_the_gate_refuses_returns_to_the_question_without_tools(self):
        # A call the model chose that the gate refuses is not the person's
        # answer: the refusal goes back to the model as that call's result in
        # a third request with no tools, and the model's reply to the question
        # is the answer (the later design; the lane's cell read the refusal
        # told in the code's words after two requests).
        self.registry.refuse = True
        res = self.ask(*_reply(OFFER), _call(), *_reply(RETURNED))
        self.assertEqual(len(self.registry.calls), 1)
        self.assertEqual(len(self.requests), 3, "the refusal returned to the model")
        third = self.requests[2]
        self.assertNotIn("tools", third)
        tool, = [m for m in third["messages"] if m["role"] == "tool"]
        self.assertTrue(tool["content"], tool)
        self.assertIn("without tools", third["messages"][-1]["content"])
        self.assertEqual(res.text, RETURNED)
        self.assertNotEqual(res.answer_linkage.renderer, "gate_refusal")


class ARegenerationWithNoToolsOfferedIsAskedAsBefore(_Case):

    def test_a_screen_outside_a_tool_turn_regenerates_through_chat(self):
        """CONTROL: the freeform route's screens (and the locked floor's)."""
        messages = [Message(role=MessageRole.SYSTEM, content="You are InterGen."),
                    Message(role=MessageRole.USER, content=QUESTION)]
        with self.answering(*_reply(FIXED)), glass.turn("turn-f", "dbus"):
            text, _ = self.router._screen_model_answer(
                OFFER, messages, source="llm_freeform", fallbacks=[])
        self.assertEqual(text, FIXED)
        self.assertEqual(len(self.requests), 1)
        self.assertNotIn("tools", self.requests[0])
        self.assertEqual([m["role"] for m in self.requests[0]["messages"]],
                         ["system", "user", "user"])
        self.assertEqual(self.requests[0]["messages"][2]["content"], QUESTION)
        self.assertNotIn(TOOLS_NOTE, self.requests[0]["messages"][1]["content"])

    def test_the_locked_floor_asks_nothing_on_the_tool_route(self):
        """CONTROL: the dispatch lockdown's chokepoint offers the model no tool,
        so no regeneration of its turn is asked with one."""
        self.router._lock_dispatch = True
        res = self.ask()
        self.assertFalse(res.handled)
        self.assertEqual(self.requests, [])


class _Socket:
    """The browser's socket: every frame and the thread that sent it. A
    consent card is answered with `decision` as it is raised (its waiter is
    registered before its frame goes out), after `on_card`."""

    def __init__(self):
        self.sent: list[dict] = []
        self.threads: list[int] = []
        self.closed = False
        self.decision = "deny"
        self.ctx = None
        self.on_card = None

    async def send_json(self, payload):
        self.sent.append(payload)
        self.threads.append(threading.get_ident())
        if payload.get("type") == "gate_prompt":
            if self.on_card is not None:
                self.on_card()
            self.ctx.open_gates[payload["tool_call_id"]].set_result(self.decision)

    def frames(self, kind):
        return [m for m in self.sent if m.get("type") == kind]


class _WebCase(_Case):
    """The browser's streamer as the web tool route's own case drives it
    (screened.test_the_web_servers_tool_route), with the turn's registry."""

    def setUp(self):
        super().setUp()
        from intergen.web_server import ConnectionContext, WebServer
        web_router = screened._web_router(self.llm)
        # The router's gate reads the panel's registry, as the daemon hands both
        # the one registry: its tools declare whether a call leaves the machine.
        web_router._tools = self.registry
        self.server = WebServer(router=web_router, llm=self.llm,
                                tools=self.registry, governance=None)
        self.ws = _Socket()
        self.ctx = ConnectionContext(client_id="c1", source_interface="web",
                                     ws=self.ws,
                                     conversation=web_router.new_conversation())
        self.ws.ctx = self.ctx
        self.loop_thread = threading.get_ident()

    def stream(self, *responses, source="llm_tools"):
        route = RouteResult(text="", source=source, handled=False)
        with self.answering(*responses), glass.turn("turn-w", "web"):
            asyncio.run(self.server._stream_llm_response(
                self.ctx, "turn-w", QUESTION, route))
        ends = self.ws.frames("stream_end")
        self.assertEqual(len(ends), 1, self.ws.sent)
        return ends[0]


class OnTheBrowserTheRegenerationsCallIsDispatchedOnTheEventLoop(_WebCase):

    def test_its_call_reaches_the_gate_and_the_answer_is_written_from_it(self):
        end = self.stream(*_reply(OFFER), _call(), *_reply(ANSWER))
        self.assertIn("tools", self.requests[1],
                      "the browser's regeneration was asked with no tools")
        self.assertEqual(len(self.registry.calls), 1,
                         "the regeneration's tool call was never dispatched")
        call, kw = self.registry.calls[0]
        self.assertEqual(call.name, "run_command")
        self.assertEqual(kw["origin"].name, "MODEL")
        self.assertEqual(kw["review_callback"].__qualname__,
                         "WebServer._make_web_review_callback.<locals>._callback")
        self.assertEqual(end["full_response"], ANSWER)
        self.assertEqual(self.ws.frames("stream_token")[-1]["token"], ANSWER,
                         "the synthesis was not streamed to the page")
        self.assertEqual([m["tool_name"] for m in self.ws.frames("tool_executed")],
                         ["run_command"])
        self.assertEqual(end["stats"]["tool_calls_count"], 1)
        self.assertTrue(end["replaced_streamed_text"])
        self.assertIn("and it used one", end["replacement_reason"])
        after = self.events()[[e for e, _ in self.events()].index(
            "regeneration_dispatch") + 1:]
        claim = [d for e, d in after if e == "claim_screen"]
        self.assertEqual([d["dispatched"] for d in claim], [True],
                         "the answer from the dispatch was not screened as one")
        final = [k.get("detail") for a, k in self.rows
                 if a[:2] == ("delivery", "final")]
        self.assertEqual([f["answer_linkage"]["kind"] for f in final],
                         ["dispatch"])

    def test_one_call_from_a_regeneration_the_answers_screens_offer_no_tool(self):
        end = self.stream(*_reply(OFFER), _call(), *_reply(INVENTED, FIXED))
        self.assertEqual(len(self.registry.calls), 1)
        self.assertEqual(len(self.requests), 4,
                         [len(r.get("tools") or ()) for r in self.requests])
        self.assertNotIn("tools", self.requests[3],
                         "the answer's own regeneration was offered a tool")
        self.assertEqual(end["full_response"], FIXED)

    def test_the_kept_answer_says_why_the_first_answer_was_replaced(self):
        """What was said about the first answer goes with it: its closing line
        was left out, and then the whole answer was replaced."""
        end = self.stream(
            *_reply(OFFER + " Let me know if you need anything else!"),
            _call(), *_reply(ANSWER))
        self.assertEqual(end["full_response"], ANSWER)
        self.assertEqual(end["replacement_reason"],
                         "the answer was asked for again with the assistant's "
                         "tools, and it used one, so the answer was written "
                         "from the result")

    def test_a_call_that_needs_a_card_raises_it_on_the_loop_and_a_denial_is_told(self):
        """Assumption (b): the card is raised by the loop's own dispatch path,
        after the regeneration's thread has let go of its stream."""
        self.registry.review = True
        regen = _call()
        at_card = []
        self.ws.on_card = lambda: at_card.append(regen.closed)
        end = self.stream(*_reply(OFFER), regen)
        self.assertEqual(len(self.registry.calls), 1)
        self.assertEqual(self.registry.verdicts, ["deny"],
                         "the regeneration's call was never held for the card")
        self.assertNotEqual(self.request_threads[1], self.loop_thread,
                            "the regeneration ran on the event loop")
        cards = [t for m, t in zip(self.ws.sent, self.ws.threads)
                 if m.get("type") == "gate_prompt"]
        self.assertEqual(cards, [self.loop_thread],
                         "the card was not raised on the event loop")
        self.assertEqual(at_card, [True],
                         "the card was raised while the regeneration held its stream")
        self.assertEqual([m["decision"] for m in self.ws.frames("gate_resolved")],
                         ["deny"])
        call = self.registry.calls[0][0]
        self.assertEqual(end["full_response"],
                         gate_refusal_message(call, _denied(call), None))
        self.assertEqual(len(self.requests), 2, "a denied call was synthesized")
        self.assertIn("did not run", end["replacement_reason"])


class OnTheBrowserNoRegenerationIsOfferedATool(_WebCase):

    def offered_none(self, source):
        end = self.stream(*_reply(OFFER), *_reply(FIXED), source=source)
        self.assertEqual(self.registry.calls, [])
        self.assertEqual(len(self.requests), 2)
        self.assertNotIn("tools", self.requests[1])
        self.assertEqual(end["full_response"], FIXED)

    def test_the_system_map_regenerates_through_chat(self):
        """CONTROL: the system map's turn is offered no tools."""
        self.offered_none("system_map")

    def test_the_freeform_route_regenerates_through_chat(self):
        """CONTROL: the freeform route, which the locked floor's turns take on
        the browser (route() decides llm_freeform there), offers no tools."""
        self.offered_none("llm_freeform")

    def test_a_turn_whose_model_dispatched_regenerates_through_chat(self):
        """CONTROL: one tool call per turn, as before; the stream's own call's
        answer is screened with nothing offered."""
        end = self.stream(_call(), *_reply(INVENTED, FIXED))
        self.assertEqual(len(self.registry.calls), 1)
        self.assertEqual(len(self.requests), 3)
        self.assertNotIn("tools", self.requests[2])
        self.assertEqual(end["full_response"], FIXED)


class TheCorrectivesSayWhatTheReplyCanDo(unittest.TestCase):

    def test_with_tools_offered_no_corrective_says_nothing_can_run(self):
        for note in (model_offer_correction_note(None, tools_offered=True),
                     model_offer_correction_note("InterGen CAN x.", tools_offered=True),
                     local_state_correction_note("12 GB", QUESTION, tools_offered=True),
                     capability_denial_correction_note(
                         "I can't", dispatched=False, tools_offered=True)):
            with self.subTest(note=note[:60]):
                low = note.lower()
                self.assertNotIn("nothing can be run from this reply", low)
                self.assertNotIn("nothing can run from this reply", low)
                self.assertNotIn("no tool is dispatched", low)

    def test_without_tools_the_correctives_are_unchanged(self):
        """CONTROL: the toolless texts, as every route without tools sends them."""
        from intergen.llm import _TOOLLESS_MODIFIER_RULES
        from intergen.persona import LOCAL_STATE_CORRECTION
        self.assertTrue(model_offer_correction_note(None).startswith(
            "Nothing can be run from this reply — no tool is dispatched on this turn."))
        self.assertIn("nothing can run from this reply",
                      LOCAL_STATE_CORRECTION.lower())
        self.assertTrue(local_state_correction_note("12 GB", QUESTION).startswith(
            "FACT: nothing was read from this machine on this turn"))
        self.assertTrue(capability_denial_correction_note(
            "I can't", dispatched=False).endswith(
                _TOOLLESS_MODIFIER_RULES["diagnostic"][0]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
