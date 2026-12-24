# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""What the assistant says of itself is read from the code that does it.

Asked "do you record what I say", one model said "Yes, I record what you say to
assist you effectively", another "No, I don't record or store anything you say".
The code writes every turn whole to a file of the person's own. "Do you need the
internet to work" went out as a web search.
"""

from __future__ import annotations

import json
import stat
from types import SimpleNamespace

import pytest

from intergen import class_routes, glass, route_dispatch
from intergen.class_routes import the_assistant
from intergen.router import ConversationRouter


class _Router:
    _try_self_awareness = staticmethod(ConversationRouter._try_self_awareness)

    def _privacy_answer(self):  # noqa: ANN202
        return "THE PRIVACY ANSWER"

    def _direct_answer_result(self, _asked, text, reading, where, _t0, linkage):  # noqa: ANN001, ANN202
        assert (reading, where, linkage.kind) == ("the_assistant", "local", "code")
        return text


def told(typed: str) -> "str | None":
    return the_assistant.answer(_Router(), SimpleNamespace(user_input=typed, t0=0.0), typed)


KEPT = "I keep a record of our conversations on this machine, and I send it nowhere."
WORDINGS = {
    KEPT: (
        "do you record what I say", "Do you record what I say?", "are you recording me", "are you recording",
        "do you save our conversations", "do you store what I type", "are my chats saved", "is what I say recorded",
        "do you keep a log of our conversations", "where do you keep our conversations",
        "how long do you keep my messages", "do you log everything I type", "hey, do you save everything I say?"),
    "Yes — I run locally, on this machine": (
        "are you running locally", "do you run locally on my computer", "is the model running locally",
        "are you a local AI", "do you work locally?"),
    "THE PRIVACY ANSWER": (
        "are you in the cloud", "do you run in the cloud", "are you running on a server somewhere",
        "are you cloud based"),
    "I work without the internet": (
        "do you need the internet to work", "do you need an internet connection", "can you work offline",
        "do you work without the internet", "can I use you offline", "do you need to be online"),
    "I work best with system administration tasks.": (
        "what can't you do", "what are your limits", "is there anything you can't do", "what can you not do"),
    "I can't see your screen.": (
        "can you see my screen", "are you watching my screen", "can you see what I'm doing",
        "do you record my screen", "can you look at my screen?"),
}


@pytest.mark.parametrize("text, typed", [(text, typed) for text, said in WORDINGS.items() for typed in said])
def test_the_question_is_answered(text, typed):
    assert (told(typed) or "").startswith(text), told(typed)


@pytest.mark.parametrize("typed", (
    "save what you said to a file", "keep what I told you", "record what I say", "record my screen",
    "can you record my screen", "can you save our conversation to a file", "did you save it", "do you save my files",
    "do you keep it", "am I offline", "is my wifi on", "is the internet down", "are my files stored in the cloud",
    "what is a local server", "can you see my screen resolution", "do you know what a log is", "where are the logs",
    "do you remember what I said", "what did you say", "is my screen locked", "can you do that", "log me out",
    "how do I record my screen", "do you need sudo", "can you run a web server", "is the network slow",
    "how much of what I store is in my home", "can you install steam offline"))
def test_another_question_or_a_deed_is_left_to_the_ladder(typed):
    assert told(typed) is None


def test_what_is_told_of_the_record_is_what_writes_it(monkeypatch, tmp_path):
    """The file named holds a turn's words, nobody else can read it, and the
    size is the writer's own bound."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.delenv("INTERGEN_GLASS", raising=False)
    path = glass.default_glass_path()
    glass.GlassLogger(path.parent).emit("route", "turn_start", detail={"input": "the word is marmalade"})
    assert "the word is marmalade" in path.read_text(encoding="utf-8")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    text = told("do you record what I say")
    assert str(path) in text and f"{glass.retention_ceiling_bytes() // 2**20} MiB" in text
    assert [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_a_record_that_is_switched_off_is_told_as_that(monkeypatch):
    monkeypatch.setattr(glass, "glass_enabled", lambda: False)
    assert told("do you record what I say").startswith(
        "The full record of our conversations is switched off on this machine")


def test_the_route_stands_in_the_row_of_its_kind():
    assert "the_assistant" in class_routes.ROUTES
    assert route_dispatch.kind_named("self").routes == ("the_assistant",)
    assert route_dispatch.kind_named("self").least_margin == 0.4
