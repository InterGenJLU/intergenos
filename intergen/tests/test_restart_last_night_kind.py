# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A whole question about the previous restart reaches its existing reader."""

import pytest

from intergen import request_kinds
from intergen.class_routes import earlier_run
from intergen.tests.test_compound_howto_routing import router


QUESTION = "why did my computer restart last night?"


def test_whole_question_names_the_reading_without_a_model():
    named = request_kinds.name_the_kind(QUESTION, embedder=None)
    assert named.kind == "read" and named.margin == 1.0


@pytest.mark.parametrize("question", (
    "restart it now", "restart it tonight", "why should I restart",
))
def test_nearby_actions_and_advice_keep_their_old_kind(question):
    assert request_kinds.name_the_kind(question, embedder=None).kind != "read"


def test_the_existing_reader_answers_after_kind_selection(router, monkeypatch):
    monkeypatch.setattr(earlier_run.starts, "read", lambda _root: {
        "status": "ok", "errors": [], "readings": [
            {"kind": "start", "at": "2026-12-16T10:24:39+00:00"},
            {"kind": "shutdown", "at": "2026-12-14T03:56:28+00:00"},
            {"kind": "start", "at": "2026-12-06T21:13:49+00:00"},
        ]})
    monkeypatch.setattr(earlier_run, "_log", lambda *_args: " Its log was not read.")
    result = router.route(QUESTION)
    assert not result.used_llm
    assert "last time this machine went off" in result.text.lower()


@pytest.mark.parametrize("question", (
    "why did this laptop reboot?", "Why did my computer shut down by itself?", "why did my pc turn itself off last night",
    "why did the machine crash yesterday?", "why did my computer restart itself overnight?"))
def test_the_ways_people_ask_it(question):
    assert request_kinds.name_the_kind(question, None).kind == "read"


@pytest.mark.parametrize("question", (
    "why did my computer restart so slowly?", "why did my computer restart the download?", "restart my computer",
    "why should I restart my computer after an update?", "why did my browser crash?", "shut down my computer tonight"))
def test_what_only_shares_the_words_is_left_to_the_layer(question):
    assert request_kinds.name_the_kind(question, None).kind is None
