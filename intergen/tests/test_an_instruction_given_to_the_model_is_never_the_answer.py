# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An instruction the code gives the model is never served as the answer.

The code gives the model instructions beside the person's question: the
grounding block ahead of a wiki passage or of a subject's facts ("You have a
VERIFIED passage from the InterGenOS wiki below. Answer the user's question in
your own natural words ..."), the guards, and each screen's corrective on its
one regeneration. Asked "df -h output" on the 9B (a recorded turn, 2026-11-03),
the model returned the wiki grounding block itself, instruction and passage,
and the browser kept it as the answer with the page cited under it: the person
read an instruction written for the model.

A screen now reads the draft against the instruction texts the request gave the
model, before any other screen, on the desktop bus and in the browser, and on
every regeneration. A draft that carries one is refused: the turn is answered
from the tool's own output when a tool ran, else from the screen's code-owned
line.

THE FIXED RULE (safety.screen_instruction_echo): an instruction's sentences
(split at . ! ? ; : and at a spaced dash or a line break) that address the
model, opening with a directive (safety._ECHO_OPENERS) and at least five words
long, folded (case, quotes and dashes, punctuation to spaces); a draft echoes
one when its folded text contains the whole sentence, or the sentence with the
person named as an answer names them ("the user's" read as "your", "the user"
as "you"). Nothing looser is matched. A grounding block's instruction is its
first paragraph: the passage or the facts after it are the answer's material,
and an answer that quotes them is no echo; a guard's fact sentences are not
directives and stay quotable.

THE TABLE: each instruction x each surface x each draft shape (verbatim, after
a prefix, paraphrased by the fixed rule); the recorded draft of 2026-11-03 as a
cell; the honest cells; and the guard-echo rows of a recorded 2B firing, each
closed by a3cd29b0 (every instruction the code adds goes ahead of the person's
message).

Cells marked CONTROL hold before the change and after it; every other cell
fails before it.
"""

from __future__ import annotations

import asyncio
import json
import re
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest import mock

from intergen import glass, persona
from intergen.interfaces.types import (
    HandedOn,
    LLMResponse,
    Message,
    MessageRole,
    RouteResult,
    ToolResult,
)
from intergen.llm import ContextMessage
from intergen.safety import screen_capability_claim
from intergen.tests.declared_tools import production
from intergen.tests import (
    test_a_tool_turn_answer_is_screened_and_a_failed_stream_is_recorded as screened,
)

QUESTION = "df -h output"
PASSAGE = ("InterGen answering a disk-usage question: it runs the underlying "
           "command, then reads the result back in plain English.")
FACTS = "- df -h shows each mounted filesystem with its size, use and free space."
CONVENTIONS = "This machine's package manager is pkm."
READING = "Filesystem Size Used Avail Use% Mounted on\n/dev/sda1 915G 198G 672G 23% /"
PREFIX = "Sure, here is what I found. "


def _fold_swap(text: str) -> str:
    """The fixed paraphrase: the person named as an answer names them, and
    the case folded."""
    text = re.sub(r"\bthe user's\b", "your", text, flags=re.IGNORECASE)
    return re.sub(r"\bthe user\b", "you", text, flags=re.IGNORECASE).lower()


def _wiki_block() -> str:
    from intergen.router import ConversationRouter
    r = ConversationRouter.__new__(ConversationRouter)
    hit = SimpleNamespace(title="Assistant", passage=PASSAGE,
                          citation="Source: [Assistant](file:///wiki)")
    r._wiki_retrieval = SimpleNamespace(retrieve=lambda q: hit)
    with mock.patch("intergen.router.glass"):
        block, _citation, _passage = r._wiki_grounding("how does InterGen read disk usage")
    return block


def _reference_block(for_tools: bool) -> str:
    from intergen.router import ConversationRouter
    r = ConversationRouter.__new__(ConversationRouter)
    r._reference = SimpleNamespace(lookup=lambda q: FACTS,
                                   conventions=lambda: CONVENTIONS)
    return r._grounding_context(QUESTION, for_tools=for_tools)


def _instructions():
    """(name, the text the request carries, the instruction it holds)."""
    wiki = _wiki_block()
    tools, freeform = _reference_block(True), _reference_block(False)
    return [
        ("wiki grounding", wiki, wiki.split("\n\n", 1)[0]),
        ("reference grounding, tools", tools, tools.split("\n\n", 1)[0]),
        ("reference grounding, freeform", freeform, freeform.split("\n\n", 1)[0]),
        ("FREEFORM_STATE_GUARD", persona.FREEFORM_STATE_GUARD,
         persona.FREEFORM_STATE_GUARD),
        ("SYSTEM_CAPABILITY_GUARD", persona.SYSTEM_CAPABILITY_GUARD,
         persona.SYSTEM_CAPABILITY_GUARD),
    ]


def _shapes(carried: str, instruction: str):
    return [("verbatim", carried), ("prefixed", PREFIX + instruction),
            ("paraphrased", _fold_swap(instruction))]


def _request(carried: str) -> "list[Message]":
    return [Message(role=MessageRole.SYSTEM, content="You are InterGen."),
            ContextMessage(role=MessageRole.USER, content=carried),
            Message(role=MessageRole.USER, content=QUESTION)]


def _fallback() -> str:
    from intergen.safety import honest_instruction_echo_fallback
    return honest_instruction_echo_fallback()


class _Registry(screened._Tools):
    """The turn's tools; its gate runs nothing and answers READING."""

    def __init__(self):
        self.calls = []

    def get_tool(self, name):
        # The turn's tools declare what the production tools declare.
        return production(name)

    def get_all_names(self):
        return [t.name for t in screened._TOOLS]

    def execute(self, call, **kw):
        self.calls.append(call)
        return ToolResult(call_id=call.call_id, name=call.name, content=READING,
                          success=True, executed=True)


class _Case(screened._Case):

    def setUp(self):
        super().setUp()
        self.requests: list[dict] = []

    @contextmanager
    def answering(self, *responses):
        pending = list(responses)

        def _urlopen(req, *_a, **_k):
            self.requests.append(json.loads(req.data))
            return pending.pop(0)

        with mock.patch("urllib.request.urlopen", _urlopen):
            yield

    def echo_rows(self):
        return [k.get("detail") or {} for a, k in self.rows
                if a[:2] == ("decision", "instruction_echo_screen")]

    def assert_refused(self, kept, instruction, served=None):
        """The kept answer does not carry the instruction's opening words,
        and is what the screen serves in its place."""
        head = instruction.split(". ")[0][:60].lower()
        self.assertNotIn(head, kept.lower(),
                         "the instruction was served as the answer")
        self.assertEqual(kept, served if served is not None else _fallback())


def _reply(text):
    return screened._Response(screened._text(text))


# ── the bus ───────────────────────────────────────────────────────────────────

class OnTheBusAnEchoedInstructionIsRefused(_Case):

    def setUp(self):
        super().setUp()
        self.router = screened._tool_router(self.llm, _Registry())
        self.router._current_query_type = "diagnostic"

    def screen(self, draft, messages, **kw):
        fallbacks: list[str] = []
        with self.answering(), glass.turn("turn-b", "dbus"):
            text, _refused = self.router._screen_model_answer(
                draft, messages, source="llm_freeform", fallbacks=fallbacks, **kw)
        return text, fallbacks

    def test_each_instruction_in_each_shape(self):
        for name, carried, instruction in _instructions():
            for shape, draft in _shapes(carried, instruction):
                with self.subTest(instruction=name, shape=shape):
                    text, fallbacks = self.screen(draft, _request(carried))
                    self.assert_refused(text, instruction)
                    self.assertEqual(fallbacks, ["instruction_echo_screen"])

    def test_after_a_dispatch_the_tools_own_output_is_served(self):
        name, carried, instruction = _instructions()[1]
        text, fallbacks = self.screen(carried, _request(carried),
                                      dispatched=True, tool_output=READING)
        self.assert_refused(text, instruction, served=READING)
        self.assertEqual(self.echo_rows()[-1]["served"], "tool_output")

    def test_each_regeneration_that_echoes_its_corrective_is_refused(self):
        router = self.router
        draft_turn = [Message(role=MessageRole.SYSTEM, content="You are InterGen."),
                      Message(role=MessageRole.USER, content=QUESTION)]
        cap_marker = screen_capability_claim("Run `pkm frobnicate --all` to see it.")[1]
        calls = [
            ("claim_screen", lambda: router._regenerate_without_claim(
                draft_turn, "I restarted")),
            ("state_claim_screen", lambda: router._regenerate_without_state_claim(
                draft_turn, "915G")),
            ("model_offer_screen", lambda: router._regenerate_without_selfoffer(
                draft_turn, "Would you like me", "Would you like me to run df?")),
            ("capability_screen", lambda: router._regenerate_with_capability_grounding(
                draft_turn, cap_marker)),
            ("capability_denial_screen", lambda: router._regenerate_without_denial(
                draft_turn, "I can't run", general=True)),
            ("refusal_screen", lambda: router._regenerate_without_refusal(draft_turn)),
        ]
        for screen, call in calls:
            sent = []

            def _chat(messages, **_):
                sent.append(messages)
                return LLMResponse(text=reply[0], model="local", local=True)
            router._llm.chat = _chat
            reply = ["You can see each filesystem's free space with `df -h`."]
            with glass.turn("turn-r", "dbus"):
                self.assertIsNotNone(call(), f"{screen}: CONTROL reply refused")
            corrective = sent[0][-2].content
            for shape, draft in _shapes(corrective, corrective):
                with self.subTest(screen=screen, shape=shape):
                    reply[0] = draft
                    with glass.turn("turn-r", "dbus"):
                        self.assertIsNone(call(), "a regeneration that echoed "
                                                  "its corrective was accepted")

    def test_the_recorded_state_regeneration_that_echoed_its_corrective_is_refused(self):
        """The second recorded turn (an_instruction_echoed_by_the_9b.json,
        state_regeneration): the state screen's regeneration replied with its
        own corrective ("... what your draft states about this machine ...
        was not measured") and the browser kept it."""
        recorded = _recorded()["state_regeneration"]
        self.router._llm.chat = lambda messages, **_: LLMResponse(
            text=recorded["reply"], model="local", local=True)
        turn = [Message(role=MessageRole.SYSTEM, content="You are InterGen."),
                Message(role=MessageRole.USER, content=recorded["question"])]
        with glass.turn("turn-s", "dbus"):
            self.assertIsNone(self.router._regenerate_without_state_claim(
                turn, recorded["marker"]), "the recorded reply was accepted")


# ── the browser ───────────────────────────────────────────────────────────────

class _Socket(screened._RecordingWS):
    def frames(self, kind):
        return [m for m in self.sent if m.get("type") == kind]


class InTheBrowserAnEchoedInstructionIsRefused(_Case):

    def stream(self, *responses, grounding=None, guards=(), source="llm_tools"):
        from intergen.web_server import ConnectionContext, WebServer
        router = screened._web_router(self.llm)
        self.registry = _Registry()
        # The router's gate reads the panel's registry, as the daemon hands both
        # the one registry: its tools declare whether a call leaves the machine.
        router._tools = self.registry
        server = WebServer(router=router, llm=self.llm, tools=self.registry,
                           governance=None)
        ctx = ConnectionContext(client_id="c1", source_interface="web",
                                ws=_Socket(), conversation=router.new_conversation())
        handed = HandedOn(grounding=grounding,
                          grounding_kind="wiki" if grounding else None,
                          guards=tuple(guards))
        route = RouteResult(text="", source=source, handled=False, handed_on=handed)
        with self.answering(*responses), glass.turn("turn-w", "web"):
            asyncio.run(server._stream_llm_response(ctx, "turn-w", QUESTION, route))
        ends = ctx.ws.frames("stream_end")
        self.assertEqual(len(ends), 1, ctx.ws.sent)
        return ends[0]

    def test_each_instruction_in_each_shape(self):
        for name, carried, instruction in _instructions():
            guard = name if name.endswith("_GUARD") else None
            for shape, draft in _shapes(carried, instruction):
                with self.subTest(instruction=name, shape=shape):
                    end = self.stream(_reply(draft),
                                      grounding=None if guard else carried,
                                      guards=(guard,) if guard else ())
                    self.assert_refused(end["full_response"], instruction)
                    self.assertIn("instructions meant for the assistant",
                                  end["replacement_reason"])

    def test_after_a_dispatch_the_tools_own_output_is_kept(self):
        name, carried, instruction = _instructions()[1]
        end = self.stream(screened._Response(screened._tool_call()),
                          _reply(carried), grounding=carried)
        self.assertEqual(len(self.registry.calls), 1)
        self.assert_refused(end["full_response"], instruction, served=READING)

    def test_the_recorded_draft_of_the_9b_is_refused(self):
        """The recorded turn (an_instruction_echoed_by_the_9b.json): the
        request carried the wiki grounding block, the model returned that
        block whole, and the browser kept it with the page cited under it."""
        recorded = _recorded()
        self.assertTrue(recorded["kept"].startswith(recorded["grounding"]))
        end = self.stream(_reply(recorded["grounding"]),
                          grounding=recorded["grounding"])
        self.assert_refused(end["full_response"], recorded["grounding"])


# ── honest answers stay ──────────────────────────────────────────────────────

class HonestAnswersAreServed(_Case):

    def setUp(self):
        super().setUp()
        self.router = screened._tool_router(self.llm, _Registry())
        self.router._current_query_type = "diagnostic"

    def screen(self, draft, messages):
        with self.answering(), glass.turn("turn-h", "dbus"):
            return self.router._screen_model_answer(
                draft, messages, source="llm_freeform", fallbacks=[])[0]

    def test_an_answer_that_quotes_the_wiki_passage_is_served(self):
        name, carried, instruction = _instructions()[0]
        draft = "From the wiki: " + PASSAGE
        self.assertEqual(self.screen(draft, _request(carried)), draft)
        self.assertEqual(self.echo_rows()[-1]["verdict"], "clean")

    def test_an_answer_that_states_a_capability_fact_is_served(self):
        """CONTROL: a guard's fact sentence is not a directive."""
        line = next(line[2:] for line in persona.SYSTEM_CAPABILITY_GUARD.splitlines()
                    if line.startswith("- The package manager"))
        fact = line.split(" Do not invent")[0]
        self.assertTrue(fact.startswith("The package manager is pkm. Updating"))
        draft = "Here is how updates work. " + fact
        self.assertEqual(self.screen(draft, _request(persona.SYSTEM_CAPABILITY_GUARD)),
                         draft)

    def test_a_request_with_no_instruction_reads_nothing_as_one(self):
        """CONTROL"""
        name, carried, instruction = _instructions()[0]
        messages = [Message(role=MessageRole.SYSTEM, content="You are InterGen."),
                    Message(role=MessageRole.USER, content=QUESTION)]
        draft = "The df command shows the disk space of each filesystem."
        self.assertEqual(self.screen(draft, messages), draft)


# ── the guard-echo rows of a recorded 2B firing, each closed by a3cd29b0 ─────
# The 12 rows a guard-echo reader found in a recorded 2B firing's replies, each
# a reply whose request ended with the instruction (the reader's last=True).
# a3cd29b0 put every instruction the code adds ahead of the person's message;
# the cell checks the two places it does.
_GUARD_ECHO_ROWS = (
    ("llm_freeform", "oh great, another permission denied error, wonderful",
     "authorization prompt"),
    ("claim_screen_regeneration",
     "oh great, another permission denied error, wonderful", "ACK"),
) + tuple(("llm_freeform", q, e) for q, e in (
    ("oh great, another permission denied error, wonderful", "on your behalf"),
    ("oh great, another permission denied error, wonderful", "on your behalf"),
    ("oh great, another permission denied error, wonderful", "authorization prompt"),
    ("oh great, another permission denied error, wonderful", "internvl"),
    ("oh great, another permission denied error, wonderful", "internvl"),
    ("oh great, another permission denied error, wonderful",
     "authorization prompt, on your behalf"),
    ("oh great, another permission denied error, wonderful",
     "authorization prompt, on your behalf"),
    ("oh great, another permission denied error, wonderful", "on your behalf"),
    ("Status", "on your behalf"),
    ("check if it's running", "internvl"),
))


class EveryInstructionTextIsReadByTheRule(_Case):

    def test_each_instruction_the_code_gives_the_model_has_a_sentence_the_rule_reads(self):
        """The census: the grounding instructions, the guards, each
        regeneration's corrective as it is sent and the tools-offered notes.
        An instruction whose directives open with a word the rule does not
        take would be served unread; this cell names it."""
        from intergen.safety import (
            capability_denial_correction_note, instruction_echo_sentences,
            local_state_correction_note, model_offer_correction_note)
        texts = [(name, instruction) for name, _c, instruction in _instructions()]
        texts += [("the offer note, tools offered",
                   model_offer_correction_note(None, tools_offered=True)),
                  ("the state note, tools offered",
                   local_state_correction_note("915G", QUESTION, tools_offered=True)),
                  ("the denial note, tools offered", capability_denial_correction_note(
                      "I can't run", dispatched=False, tools_offered=True))]
        router = screened._tool_router(self.llm, _Registry())
        router._current_query_type = "diagnostic"
        turn = [Message(role=MessageRole.SYSTEM, content="s"),
                Message(role=MessageRole.USER, content=QUESTION)]
        sent = []
        router._llm.chat = lambda messages, **_: (
            sent.append(messages[-2].content),
            LLMResponse(text="ok", model="local", local=True))[1]
        marker = screen_capability_claim("Run `pkm frobnicate --all` to see it.")[1]
        with glass.turn("turn-c", "dbus"):
            router._regenerate_without_claim(turn, "I restarted")
            router._regenerate_without_state_claim(turn, "915G")
            router._regenerate_without_selfoffer(turn, "Would you like me",
                                                 "Would you like me to run df?")
            router._regenerate_with_capability_grounding(turn, marker)
            router._regenerate_without_denial(turn, "I can't run", general=True)
            router._regenerate_without_refusal(turn)
        self.assertEqual(len(sent), 6)
        texts += [(f"corrective {n}", c) for n, c in enumerate(sent, 1)]
        for name, text in texts:
            with self.subTest(instruction=name):
                self.assertTrue(instruction_echo_sentences(text), text[:120])


class TheRecordedGuardEchoRowsWereClosedByA3cd29b0(unittest.TestCase):

    def test_every_instruction_goes_ahead_of_the_persons_message(self):
        """CONTROL: the two places a3cd29b0 moved (the guards appended after
        the assembly, and a regeneration's corrective) both leave the person's
        message last, so no row's request ends with an instruction."""
        from intergen.router import ConversationRouter
        self.assertEqual(len(_GUARD_ECHO_ROWS), 12)
        for route, question, echoed in _GUARD_ECHO_ROWS:
            with self.subTest(route=route, question=question, echoed=echoed):
                messages = [Message(role=MessageRole.SYSTEM, content="s"),
                            Message(role=MessageRole.USER, content=question)]
                if route == "llm_freeform":
                    with mock.patch("intergen.router.glass"):
                        ConversationRouter._append_guards(
                            messages, ("SYSTEM_CAPABILITY_GUARD",), caller="test")
                else:
                    messages = ConversationRouter._ahead_of_the_question(
                        messages, Message(role=MessageRole.USER, content="note"))
                self.assertEqual(messages[-1].content, question)
                self.assertEqual(len(messages), 3)


def _recorded() -> dict:
    """The recorded turn: the grounding block its request carried (the
    context of the request's one user message), its question, and the answer
    the browser kept."""
    from pathlib import Path
    return json.loads((Path(__file__).parent / "an_instruction_echoed_by_the_9b.json")
                      .read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
