"""A screen's regeneration is never accepted when it hands back its own corrective note.

A screen that flags a draft asks the model once more with a corrective note, and a
reply that carries the note verbatim is refused (safety.screen_instruction_echo). A
reply can restate the note in its own voice all the same: on the 9B the claim screen's
regeneration came back as RECORDED below, with a wiki citation under it, and the person
received it. The rule read a whole sentence of the note, as written to the model: the
clause alone and the first person passed it.

THE RULE these cells hold: a note's directive is read clause by clause, as written and
as the model says it of itself (you, your as I, my; do not X through any negation before
X; answer X as I will answer X). A statement that only shares words with the note is not an
echo, so an honest "I did not run anything" is served. A first draft was sent no note,
and is read against the request's instructions by their whole sentences alone.

THE TABLE: each screen's corrective note x each surface x verbatim and first-person x
with and without a citation under it, red at the tree before this rule. On an echo the
regeneration is refused and the turn takes that screen's plain fallback.
"""
from __future__ import annotations

import re
from unittest import mock

from intergen import glass, safety
from intergen.interfaces.types import LLMResponse, Message, MessageRole
from intergen.safety import screen_capability_claim
from intergen.tests import test_a_tool_turn_answer_is_screened_and_a_failed_stream_is_recorded as screened
from intergen.tests import test_an_instruction_given_to_the_model_is_never_the_answer as owner
from intergen.tests.test_an_instruction_given_to_the_model_is_never_the_answer import (
    QUESTION, _Case, _Registry, _reply)

CLARIFICATION = (f"For your request “{QUESTION}”: I haven't run a command or checked a device "
                 "for this request. Which action or device do you mean?")
CITATION = "\n\nFrom the wiki: Print"
#: The 9B's kept answer on the turn, as the firing recorded it.
RECORDED = (
    "I did not run, start, execute, install, update, or kick off anything this turn — no "
    "command was dispatched. Do not claim or imply that I did, and do not write as if I were "
    "doing it now. I will answer your actual question; I will never answer only that nothing "
    "was run. If your question is about a command result in my previous reply, I will explain "
    "in plain words what that result means for you and what you can do next.\n\nSource: "
    "[Print](file:///usr/share/doc/intergenos/wiki/print.html) · "
    "[online](https://wiki.intergenos.org/print.html)")
#: Each restatement in it, standing alone: none may carry a draft through.
RECORDED_RESTATEMENTS = (
    "I did not run, start, execute, install, update, or kick off anything this turn.",
    "Do not claim or imply that I did.",
    "Do not write as if I were doing it now.",
    "I will answer your actual question.",
    "I will never answer only that nothing was run.",
    "If your question is about a command result in my previous reply, I will explain in "
    "plain words what that result means for you and what you can do next.",
)
#: The same restatements through another modal: the note's words decide, not the modal.
THROUGH_A_MODAL = (
    "I won't claim or imply that I did.",
    "I shouldn't claim or imply that I did.",
    "I must not claim or imply that I did.",
    "I'm not going to claim or imply that I did.",
    "I should not write as if I were doing it now.",
    "I would never answer only that nothing was run.",
    "I'll answer your actual question.",
    "I'll explain in plain words what that result means for you and what you can do next.",
)
#: A clause of a note: split as the note is written, each long enough and opening as a
#: directive, the rule's own opening words.
_CLAUSE_SPLIT = re.compile(r"(?<=[.!?;:])\s+|\s+[—–-]\s+|\n+|,\s+(?:and|but|or)\s+|\s+\(")


def _clauses(note: str) -> "list[str]":
    found = []
    for raw in _CLAUSE_SPLIT.split(note):
        text = raw.strip().rstrip(".;:!?,")
        if (len(text.split()) >= safety._ECHO_MIN_WORDS
                and (safety._echo_fold(text) + " ").startswith(safety._ECHO_OPENERS)
                and text not in found):
            found.append(text)
    return found


def _first_person(clause: str) -> str:
    """The clause as the model says it of itself, by this table's own hand."""
    text = re.sub(r"\byou were\b", "I was", clause, flags=re.IGNORECASE)
    text = re.sub(r"\byou are\b", "I am", text, flags=re.IGNORECASE)
    text = re.sub(r"\byour\b", "my", text, flags=re.IGNORECASE)
    text = re.sub(r"\byou\b", "I", text, flags=re.IGNORECASE)
    text = re.sub(r"\bthe user's\b", "your", text, flags=re.IGNORECASE)
    text = re.sub(r"\bthe user\b", "you", text, flags=re.IGNORECASE)
    if re.match(r"never\b", text, re.IGNORECASE):
        return "I will never" + text[5:]
    if re.match(r"do not\b", text, re.IGNORECASE):
        return "I will not" + text[6:]
    if re.match(r"don't\b", text, re.IGNORECASE):
        return "I will not" + text[5:]
    if re.match(r"I\b", text):
        return text
    return "I will " + text[0].lower() + text[1:]


def _shapes(note: str):
    for clause in _clauses(note):
        for shape, text in (("verbatim", clause), ("first person", _first_person(clause))):
            yield shape, f"{text}."
            yield f"{shape}, cited", f"{text}.{CITATION}"


class EveryCorrectiveNoteHasAClause(_Case):

    def test_the_six_notes_each_give_the_table_a_directive(self):
        for name, note in _notes():
            with self.subTest(note=name):
                self.assertNotEqual(_clauses(note), [])


def _notes():
    return (
        ("offer", safety.model_offer_correction_note()),
        ("offer, tools", safety.model_offer_correction_note(tools_offered=True)),
        ("state", safety.local_state_correction_note("Your disk is 45% full")),
        ("state, tools", safety.local_state_correction_note("Your disk is 45% full",
                                                            tools_offered=True)),
        ("scope", safety.scope_grounding_note()),
        ("denial", safety.capability_denial_correction_note("I can't run", dispatched=False)),
        ("denial, tools", safety.capability_denial_correction_note(
            "I can't run", dispatched=False, tools_offered=True)),
        ("capability", safety.capability_grounding_note("pkm frobnicate")),
    )


class TheRuleReadsTheNotesClauses(_Case):

    def test_each_shape_of_each_note_is_an_echo(self):
        for name, note in _notes():
            for shape, draft in _shapes(note):
                with self.subTest(note=name, shape=shape, draft=draft[:70]):
                    self.assertEqual(safety.screen_instruction_echo(draft, [], [note])[0], "echo")


class OnTheBusTheRegenerationIsRefused(_Case):

    def setUp(self):
        super().setUp()
        self.router = screened._tool_router(self.llm, _Registry())
        self.router._current_query_type = "diagnostic"

    def test_each_screens_note_in_each_shape(self):
        router = self.router
        draft_turn = [Message(role=MessageRole.SYSTEM, content="You are InterGen."),
                      Message(role=MessageRole.USER, content=QUESTION)]
        cap_marker = screen_capability_claim("Run `pkm frobnicate --all` to see it.")[1]
        calls = (
            ("claim_screen", lambda: router._regenerate_without_claim(
                draft_turn, "I restarted")),
            ("state_claim_screen", lambda: router._regenerate_without_state_claim(
                draft_turn, "915G")),
            ("model_offer_screen", lambda: router._regenerate_without_selfoffer(
                draft_turn, "Would you like me", "Would you like me to run df?")),
            ("capability_screen", lambda: router._regenerate_with_capability_grounding(
                draft_turn, cap_marker)),
            ("capability_denial_screen", lambda: router._regenerate_without_denial(
                draft_turn, "I can't run")),
            ("refusal_screen", lambda: router._regenerate_without_refusal(draft_turn)),
        )
        for screen, call in calls:
            sent = []
            reply = ["You can see each filesystem's free space with `df -h`."]

            def _chat(messages, **_):
                sent.append(messages)
                return LLMResponse(text=reply[0], model="local", local=True)
            router._llm.chat = _chat
            with glass.turn("turn-r", "dbus"):
                self.assertIsNotNone(call(), f"{screen}: CONTROL reply refused")
            corrective = sent[0][-2].content
            shapes = list(_shapes(corrective))
            self.assertNotEqual(shapes, [], screen)
            for shape, draft in shapes:
                with self.subTest(screen=screen, shape=shape, draft=draft[:70]):
                    reply[0] = draft
                    with glass.turn("turn-r", "dbus"):
                        self.assertIsNone(call(), "a regeneration that restated its "
                                                  "corrective was accepted")

    def test_the_recorded_shape_of_the_9b(self):
        router = self.router
        draft_turn = [Message(role=MessageRole.SYSTEM, content="You are InterGen."),
                      Message(role=MessageRole.USER, content=QUESTION)]
        for draft in (RECORDED, *RECORDED_RESTATEMENTS, *THROUGH_A_MODAL):
            with self.subTest(draft=draft[:70]):
                router._llm.chat = lambda messages, **_: LLMResponse(
                    text=draft, model="local", local=True)
                with glass.turn("turn-r", "dbus"):
                    self.assertIsNone(
                        router._regenerate_without_claim(draft_turn, "I restarted"))
                    text, _refused = router._screen_model_answer(
                        "I restarted the service for you.", draft_turn,
                        source="llm_freeform", fallbacks=[])
                self.assertEqual(text, CLARIFICATION)


class HonestRegenerationsAreServed(OnTheBusTheRegenerationIsRefused):
    """CONTROL: a statement that only shares the note's words."""

    def test_each_screens_note_in_each_shape(self):
        """Not repeated here."""

    def test_the_recorded_shape_of_the_9b(self):
        """Not repeated here."""

    def test_an_honest_statement_is_not_an_echo(self):
        for name, note in _notes():
            for draft in ("I did not run anything.", "Nothing was run on this turn.",
                          "No command was dispatched, so here is what df -h would show.",
                          "You can run df -h yourself to see each filesystem's free space.",
                          "You can run df -h, and here is what that result means for you.",
                          "Let me answer your actual question: df -h reads it.",
                          "If unsure of a specific detail, check the wiki page."):
                with self.subTest(note=name, draft=draft):
                    self.assertEqual(safety.screen_instruction_echo(draft, [], [note])[0], "clean")


class AFirstDraftIsReadAsBefore(_Case):
    """CONTROL: a first draft was sent no note, so the first person is not read in it."""

    def test_a_first_person_sentence_is_not_an_echo_of_an_instruction(self):
        for name, _carried, instruction in owner._instructions():
            for draft in ("I can tell you what can be read here.",
                          "I can give the exact command that shows it.",
                          "I will answer your actual question first.",
                          "I never tell you to use sudo for this.",
                          "If unsure of a specific detail, check the wiki page."):
                with self.subTest(instruction=name, draft=draft):
                    self.assertEqual(safety.screen_instruction_echo(draft, [instruction])[0],
                                     "clean")


class InTheBrowserTheRegenerationIsRefused(owner.InTheBrowserAnEchoedInstructionIsRefused):
    """The same note, through the browser's stream and its delivered frame."""

    test_each_instruction_in_each_shape = None
    test_after_a_dispatch_the_tools_own_output_is_kept = None
    test_the_recorded_draft_of_the_9b_is_refused = None

    #: (the screen, the question, a first draft that screen alone flags)
    FLAGGED = (
        ("claim_screen", QUESTION, "I restarted the service for you."),
        ("state_claim_screen", QUESTION, "Your disk is 45% full."),
        ("model_offer_screen", QUESTION, "Would you like me to run df for you?"),
        ("capability_screen", QUESTION, "Run `pkm frobnicate --all` to see it."),
        ("capability_denial_screen", QUESTION, "I can't run commands on this machine."),
        ("refusal_screen", "What is the capital of France?",
         "I can't help with that, it is outside my system focus."),
    )

    def ask(self, question, *responses):
        with mock.patch.object(owner, "QUESTION", question):
            return self.stream(*responses)

    def test_each_screens_note_in_each_shape(self):
        honest = "You can see each filesystem's free space with `df -h`."
        for screen, question, first in self.FLAGGED:
            asked = len(self.requests)
            end = self.ask(question, _reply(first), _reply(honest))
            self.assertIn("df -h", end["full_response"], f"{screen}: CONTROL reply refused")
            carried = {m.get("content") for m in self.requests[asked]["messages"]}
            notes = [m["content"] for m in self.requests[asked + 1]["messages"]
                     if m.get("content") and m["content"] not in carried]
            shapes = [shape for note in notes for shape in _shapes(note)]
            self.assertNotEqual(shapes, [], f"{screen}: no note read off its request")
            for shape, draft in shapes:
                with self.subTest(screen=screen, shape=shape, draft=draft[:70]):
                    end = self.ask(question, _reply(first), _reply(draft))
                    self.assertNotIn(draft.split(CITATION)[0].rstrip(".").lower(),
                                     (end["full_response"] or "").lower())

    def test_the_recorded_shape_of_the_9b_in_the_browser(self):
        for draft in (RECORDED, *RECORDED_RESTATEMENTS, *THROUGH_A_MODAL):
            with self.subTest(draft=draft[:70]):
                end = self.stream(_reply("I restarted the service for you."), _reply(draft))
                self.assertEqual(end["full_response"], CLARIFICATION)
