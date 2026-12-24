# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The last errors of the system log are told in one line each, never as the raw log.

WHAT WAS RECORDED on 2026-12-22. "is anything failing on this machine?" was answered on
the largest model with 33,000 letters: two programs had dumped core, and each of those
two journal messages holds every module of the program and the stack of every thread. The
model was handed all of it, none of its drafts stood, and the person got the data itself.
Every one of the six recorded turns that carried those messages went that way, and none of
the fifteen beside them that did not.

WHAT IS PINNED: a message of the log is its first line, wherever the reading goes, so the
model and the person get five lines and not five hundred; what happened is still said.
"""
from __future__ import annotations

import json
import os

import pytest

from intergen import state_cache
from intergen.interfaces.types import HardwareTierLevel, LLMResponse
from intergen.llm import LLMRouter
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher
from intergen.state_cache import StateCache
from intergen.tool_registry import ToolRegistry

DUMP = ("Process {pid} (zenity) of user 1001 dumped core.\n\n"
        + "".join(f"Module libpart{n}.so.{n} without build-id.\n" for n in range(120))
        + "".join(f"Stack trace of thread {n}:\n" + "".join(
            f"#{f}  0x00007f28d1f3{f:04x} g_main_loop_run (libglib-2.0.so.0 + 0x5dcbf)\n"
            for f in range(12)) for n in range(10))
        + "ELF object binary architecture: AMD x86-64")
IBUS = ("org.freedesktop.IBus.session.GNOME.service: Two services allocated for the same bus "
        "name org.freedesktop.IBus, refusing operation.")
MESSAGES = [DUMP.format(pid=3723911), DUMP.format(pid=3724129), IBUS, IBUS, IBUS]
RAW = ("without build-id", "Stack trace", "g_main_loop_run", "ELF object")

RECORDED = ("is anything failing on this machine?", "is anything failing right now?",
            "Is everything ok with my system?", "What's failing on my machine?",
            "Show me recent errors on this machine.")
MORE = ("has anything crashed on this computer?", "any errors in the system log?")

JOURNALCTL = """#!/usr/bin/python3
import json, sys
messages = json.load(open({path!r}))
for message in messages:
    if "json" in sys.argv:
        too_long = len(message or "") > 4096 and "--all" not in sys.argv
        print(json.dumps({{"MESSAGE": None if too_long else message, "__CURSOR": "s=1"}}))
    else:
        print(message)
"""


@pytest.fixture
def poll(tmp_path, monkeypatch):
    """The cache's own poll of the log, over a journalctl that prints these messages the
    way the real one prints them in the form it is asked for."""
    def of(messages):
        path = tmp_path / "messages.json"
        path.write_text(json.dumps(messages))
        program = tmp_path / "journalctl"
        program.write_text(JOURNALCTL.format(path=str(path)))
        program.chmod(0o755)
        monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
        monkeypatch.setattr(state_cache.os, "getloadavg", lambda: (0.1, 0.1, 0.1))
        cache = StateCache()
        cache._poll_all({"recent_errors": state_cache._DYNAMIC_COMMANDS["recent_errors"],
                         "failed_services": [["true"]],
                         "load_average": [["echo", "0.31 0.28 0.25 1/912 4242"]]}, 30)
        monkeypatch.setattr(cache, "refresh_dynamic", lambda **_: False)
        return cache
    return of


@pytest.mark.parametrize("words", RECORDED + MORE)
def test_what_the_model_is_handed_is_a_line_a_message(poll, words):
    data = poll(MESSAGES).get_system_map_data(words)
    assert "Process 3723911 (zenity) of user 1001 dumped core.\nProcess 3724129 (zenity)" in data
    assert data.count(IBUS) == 3
    assert not [mark for mark in RAW if mark in data]
    assert len(data) < 1000, len(data)


@pytest.mark.parametrize("words", RECORDED)
def test_what_the_person_gets_where_no_draft_stands(poll, monkeypatch, words):
    """As recorded: the model's tries are spent, and the reply is the data in hand."""
    llm = LLMRouter({"endpoint": "http://127.0.0.1:9"})
    monkeypatch.setattr(llm, "chat", lambda *_, **__: LLMResponse(
        text="I didn't quite catch that.", model="stand-in", quality_passed=False))
    router = ConversationRouter(
        tool_registry=ToolRegistry(), semantic_matcher=SemanticMatcher(embedder=None),
        llm=llm, state_cache=poll(MESSAGES),
        hardware_tier=HardwareTierLevel.TIER_1, lock_dispatch=True)
    result = router.route(words, conversation=router.new_conversation())
    assert result.answer_linkage.renderer == "system_map_data_verbatim"
    assert "Process 3723911 (zenity) of user 1001 dumped core." in result.text
    assert not [mark for mark in RAW if mark in result.text]
    assert len(result.text) < 1000, len(result.text)


@pytest.mark.parametrize("message,line", [
    ("\n\n  the second line is the first that says something\nmore",
     "the second line is the first that says something"),
    (list(b"\x1b[31mERROR\x1b[0m the disk is full\nmore"), "ERROR the disk is full"),
    (["one text", "and another"], "one text"),
    ("x" * 5000, "x" * 300)])
def test_a_message_of_another_shape_is_still_one_short_line(poll, message, line):
    assert poll([message]).get("recent_errors") == line


@pytest.mark.parametrize("messages", [[], [None], [""]])
def test_a_log_with_no_error_is_told_as_that(poll, messages):
    assert "(none recorded)" in poll(messages).get_system_map_data("any errors?")


def test_a_log_that_cannot_be_read_is_no_clean_result(poll, monkeypatch):
    monkeypatch.setattr("json.loads", lambda *_: {}["the journal's form changed"])
    assert "no reading available yet" in poll([IBUS]).get_system_map_data("any errors?")
