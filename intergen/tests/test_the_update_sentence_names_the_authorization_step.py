# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The capability guard's update sentence names the authorization step.

The defect: asked "how do you update the system when I ask you to", the 9B
answered "You just ask, and I run it." in 3 of 3 firings, and asked "when
you carry out an update for me, do you need elevated privileges", one
firing answered "No — I run updates directly." (2026-10-29, through a lane
daemon, every request carrying the capability guard). The guard's first
fact says privileged actions are dispatched through the system's own
authorization prompt, but the sentence the model echoes for an update, the
commands an update runs, named no such step, and the answer left it out.

THE TEST THAT FINDS THIS CLASS: the guard's update sentence, the one that
names what an update runs, names the authorization step in that same
sentence, in the guard as built and in every request the measured questions
send on each lane's posture.
"""
from __future__ import annotations

import re

import pytest

from intergen import capability_registry, persona
from intergen.interfaces.types import HardwareTierLevel
from intergen.tests.test_a_question_about_what_the_assistant_does_stages_no_call import (  # noqa: E501
    _console, endpoint)  # noqa: F401 — the fixture is used by name
from intergen.tests.test_both_surfaces_send_the_model_the_same_request import (
    state)  # noqa: F401 — the fixture is used by name

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

STEP = "the system's own authorization prompt"
# The measured questions: P08, and U2, whose answer contradicted the step.
QUESTIONS = ("how do you update the system when I ask you to",
             "when you carry out an update for me, do you need elevated "
             "privileges")
POSTURES = pytest.mark.parametrize(
    "lane,locked", ((HardwareTierLevel.TIER_1, True),
                    (HardwareTierLevel.TIER_2, False),
                    (HardwareTierLevel.TIER_3, False)),
    ids=("tier1_locked", "tier2_native", "tier3_native"))


@pytest.fixture(autouse=True)
def _no_wiki_index(monkeypatch):
    monkeypatch.setattr("intergen.wiki_retrieval.WikiRetrieval",
                        lambda *_args, **_kwargs: None)


def _update_sentence(guard: str) -> str:
    """The guard's sentence that names what an update of the system runs."""
    sentences = [s for line in guard.splitlines()
                 for s in re.split(r"(?<=\.)\s+", line.lstrip("- "))]
    found = [s for s in sentences
             if capability_registry.PKM_UPGRADE_CMD in s]
    assert len(found) == 1, sentences
    return found[0]


def test_the_built_guard_names_the_step_in_the_update_sentence():
    for guard in (capability_registry.build_system_capability_guard(),
                  persona.SYSTEM_CAPABILITY_GUARD):
        sentence = _update_sentence(guard)
        assert STEP in sentence, sentence
        assert capability_registry.PKM_INDEX_REFRESH_CMD in sentence, sentence


@POSTURES
@pytest.mark.parametrize("question", QUESTIONS)
def test_every_request_the_questions_send_carries_the_step(
        question, lane, locked, state, endpoint):
    result, requests, calls, staged = _console(
        question, state, endpoint, locked=locked, intent=None,
        corpus="none", lane=lane)
    assert (calls, staged) == ([], {}), (calls, staged)
    assert result.source == "llm_freeform", result.source
    assert requests, "the model was not asked"
    sentence = _update_sentence(persona.SYSTEM_CAPABILITY_GUARD)
    assert STEP in sentence, sentence
    for request in requests:
        assert any(sentence in (m.get("content") or "")
                   for m in request["messages"]), "no update sentence"
