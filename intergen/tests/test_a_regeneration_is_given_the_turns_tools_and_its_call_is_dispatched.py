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

Cells marked CONTROL hold before the change and after it; every other cell
fails before it.
"""

from __future__ import annotations

import json
import unittest
from contextlib import contextmanager
from unittest import mock

from intergen import glass
from intergen.interfaces.types import Message, MessageRole, ToolResult
from intergen.safety import (
    capability_denial_correction_note,
    local_state_correction_note,
    model_offer_correction_note,
)
from intergen.tests import (
    test_a_tool_turn_answer_is_screened_and_a_failed_stream_is_recorded as screened,
)

QUESTION = "what are my network interfaces?"
OFFER = ("I can check your network interfaces for you — would you like me to "
         "run that?")
READING = "eth0 UP 192.0.2.5/24"
ANSWER = "Your interface eth0 is up with the address 192.0.2.5."
INVENTED = ("Your interface eth0 is up. You can also run `pkm frobnicate --all` "
            "to see more.")
FIXED = "Your interface eth0 is up."
TOOLS_NOTE = "Your tools are available on this reply"


class _Registry:
    """The turn's tools, and a gate that runs nothing on this machine: it
    records each call with what it was handed and answers a fixed result."""

    def __init__(self, *, refuse: bool = False):
        self.calls: list[tuple] = []
        self.refuse = refuse

    def get_tool_schemas(self):
        return list(screened._TOOLS)

    def get_tool(self, name):
        return None

    def get_all_names(self):
        return [t.name for t in screened._TOOLS]

    def execute(self, call, **kw):
        self.calls.append((call, kw))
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

    @contextmanager
    def answering(self, *responses):
        """The scripted endpoint, recording each request body it is sent."""
        pending = list(responses)

        def _urlopen(req, *_a, **_k):
            self.requests.append(json.loads(req.data))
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

    def test_a_call_the_gate_refuses_is_told_in_the_codes_words(self):
        self.registry.refuse = True
        res = self.ask(*_reply(OFFER), _call())
        self.assertEqual(len(self.registry.calls), 1)
        self.assertEqual(len(self.requests), 2, "a refused call was synthesized")
        self.assertEqual(res.answer_linkage.kind, "code")
        self.assertEqual(res.answer_linkage.renderer, "gate_refusal")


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
