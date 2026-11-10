# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The person's message is the last message of every model request.

The code adds instructions to a model request: the freeform route's two
guards, the no-dispatch note after an offer, and the corrective each delivery
screen sends with its one regeneration. They were added AFTER the person's
message, so the last thing the model read was an instruction, and on a remark
that asks nothing the small model answered the instruction instead of the
person: "oh great, another permission denied error, wonderful" was answered
"Understood. I'll proceed based on the provided guidelines.", and "check nginx
immediately" was answered "Understood." on a regeneration (the captured 2B
requests of 2026-11-02: 25 of the 123 whose last message was an instruction
opened by acknowledging it, none of the 45 whose last message was the
person's). The code read the same lists the same way: every check that takes
"the question" as the last user message (the stream's gate, the browser's
gate and state screen, the state corrective's subject, the fallbacks) was
judging the reply against a guard.

THE TEST THAT FINDS THIS CLASS: every request the model is sent on a turn
that carries an instruction ends with the person's message, on the console
and the browser, the assembled request and each regeneration alike; a tool
request's one user message ends with the person's words. Each row names the
position that adds the instruction and checks first that the instruction is
in the request, so a row that stopped reaching its condition cannot pass. The
code's own gates are given the person's words as the question.

A tool exchange is not a row: its follow-up request carries the model's call
and the tool's result after the person's message by protocol, and its
synthesis instruction speaks of "the tool results above", so it stays after
them.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from intergen import persona
from intergen import router as router_module
from intergen.interfaces.types import Message, MessageRole
from intergen.llm import ContextMessage, LLMRouter
from intergen.tests.test_both_surfaces_send_the_model_the_same_request import (
    CASES, _router, console, panel, state)  # noqa: F401 — state is a fixture
from intergen.tests import test_trust_wave
from intergen.tests.test_glass_model_request import _Capture

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

GUARDS = ("FREEFORM_STATE_GUARD", "SYSTEM_CAPABILITY_GUARD")
GUARDED = tuple(c for c in CASES if c.adds.startswith("guard "))
POSITION = {"console": "router.py _append_guards, called at 9199",
            "panel": "web_server.py 2850, the browser's _append_guards"}


def ends_with_the_person(messages: list[dict], question: str) -> bool:
    """The request's last message is the person's: the question itself, or a
    tool request's one user message that ends with it after its context."""
    last = messages[-1] if messages else {}
    content = last.get("content")
    return (last.get("role") == "user" and isinstance(content, str)
            and (content == question or content.endswith("\n\n" + question)))


@pytest.mark.parametrize("surface", ("console", "panel"))
@pytest.mark.parametrize("case", GUARDED, ids=lambda c: c.name)
def test_every_guarded_request_ends_with_the_persons_message(case, surface, state):
    """A guarded turn's every request, on each surface, ends with the person's
    message. The freeform rows are the two positions that appended the guards
    after it; the tool rows, whose request folds them ahead of the question,
    are the shape the freeform request now has."""
    run = console if surface == "console" else panel
    seen = run(case, state)
    assert seen.source == case.route, (seen.source, case.route)
    assert case.adds in seen.parts, (POSITION[surface], seen.labels)
    for body in seen.requests:
        assert ends_with_the_person(body["messages"], case.question), (
            f"{POSITION[surface]}: the request ended "
            f"{[m.get('content', '')[:40] for m in body['messages'][-2:]]}")


@pytest.mark.parametrize("surface", ("console", "panel"))
def test_the_gates_judge_the_reply_against_the_persons_words(surface, state,
                                                             monkeypatch):
    """The stream's gate (router.py 9039 on the console, web_server.py 2993
    on the browser) and the client's own (llm.py _extract_user_message) are
    given the question as the last user message of the request. On a guarded
    turn that is the person's message, never a guard."""
    asked: list[str] = []
    original = LLMRouter._gate_reason

    def recording(self, response_text, user_msg, *, finish_reason=None):
        asked.append(user_msg)
        return original(self, response_text, user_msg, finish_reason=finish_reason)
    monkeypatch.setattr(LLMRouter, "_gate_reason", recording)
    case = next(c for c in GUARDED if c.name == "freeform_system_category_guard")
    (console if surface == "console" else panel)(case, state)
    assert asked, "no gate read the draft"
    assert all(q == case.question for q in asked), (
        surface, [q[:48] for q in asked])


def test_the_no_dispatch_note_goes_ahead_of_the_persons_message():
    """router.py 12319: the note a toolless turn after an offer carries is in
    the request, and the person's message comes after it."""
    # The module, not the class: a TestCase imported here would run here too.
    preventive = test_trust_wave.M3iiPreventiveGrounding
    r = preventive()._router(True)
    question = "did the pkm upgrade finish?"
    messages = r._build_messages(question, with_tools=False)
    contents = [m.content for m in messages]
    assert preventive.NOTE in contents, contents
    assert messages[-1].role == MessageRole.USER
    assert messages[-1].content == question, contents[-2:]


# Each screen's regeneration: the position, the method and what it is given.
REGENERATIONS = (
    ("router.py 9589", "_regenerate_without_claim", {"marker": None}),
    ("router.py 9724", "_regenerate_without_state_claim",
     {"marker": "disk usage"}),
    ("router.py 9807", "_regenerate_without_selfoffer", {}),
    ("router.py 9864", "_regenerate_with_capability_grounding",
     {"marker": "sudo"}),
    ("router.py 9967", "_regenerate_without_denial",
     {"phrase": "I cannot run commands"}),
    ("router.py 10030", "_regenerate_without_refusal", {}),
)
QUESTION = "oh great, another permission denied error, wonderful"


class _Sent(Exception):
    """Raised by the recording client once it holds the request; every
    regeneration answers a failed call by returning None."""


def guarded_router(tmp_path: Path):
    """A router whose client keeps the request each regeneration sends, and
    the request a guarded freeform turn assembles, in the route's own order."""
    capture = _Capture()
    try:
        router, _registry, _cache, _assemblies = _router(
            CASES[0], tmp_path, capture)
    finally:
        capture.close()
    sent: list[list[Message]] = []

    def chat(messages, *args, **kwargs):
        sent.append(list(messages))
        raise _Sent()
    router._llm.chat = chat
    messages = router._build_messages(QUESTION, with_tools=False)
    router._append_guards(messages, list(GUARDS), caller="test")
    return router, messages, sent


def test_the_guarded_assembly_ends_with_the_persons_message(tmp_path):
    """The assembly the regenerations are given: both guards in it, ahead of
    the person's message."""
    _router_, messages, _sent = guarded_router(tmp_path)
    contents = [m.content for m in messages]
    assert all(getattr(persona, g) in contents for g in GUARDS), contents
    assert messages[-1].content == QUESTION, [c[:40] for c in contents[-3:]]
    assert not isinstance(messages[-1], ContextMessage)


@pytest.mark.parametrize("position,method,kwargs", REGENERATIONS,
                         ids=[r[1] for r in REGENERATIONS])
def test_each_regeneration_sends_its_corrective_ahead_of_the_person(
        position, method, kwargs, tmp_path):
    """The regeneration's request is the turn's request with the corrective
    added, and it still ends with the person's message: the corrective is
    the message directly ahead of it."""
    router, messages, sent = guarded_router(tmp_path)
    assert getattr(router, method)(messages, **kwargs) is None
    assert len(sent) == 1, (position, len(sent))
    request = sent[0]
    added = [m for m in request if m not in messages]
    assert len(added) == 1, (position, [m.content[:40] for m in added])
    assert request[-1].content == QUESTION, (
        f"{position} {method}: the request ended "
        f"{[m.content[:40] for m in request[-2:]]}")
    assert request[-2] is added[0], (position, request[-2].content[:40])


def test_the_state_corrective_is_written_for_the_persons_question(
        tmp_path, monkeypatch):
    """router.py 9722 takes the question as the last user message of the
    request: the state corrective's subject is the person's message."""
    router, messages, _sent = guarded_router(tmp_path)
    subjects: list[str] = []
    original = router_module.local_state_correction_note

    def recording(marker, subject_text="", **kw):
        subjects.append(subject_text)
        return original(marker, subject_text, **kw)
    monkeypatch.setattr(router_module, "local_state_correction_note", recording)
    router._regenerate_without_state_claim(messages, "disk usage")
    # The corrective, and its form for a regeneration asked with the turn's
    # tools: both are written for the person's question.
    assert subjects == [QUESTION, QUESTION], [s[:48] for s in subjects]
