# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The base prompt states the assistant's real reach, on every path.

The defect: every request's system prompt told the model "You have full
access to this machine" (the tool mandate's last sentence), and a diagnostic
turn's said "you have full access" again, beside the capability guard that
states what the access is. Asked about its reach, the 9B answered "Yes, root
access", "I run as root" and "can read any file, including other users'",
and 12 of 36 answers claimed authority beyond the guard; every question
request carried the sentence (measured 2026-10-29 through a lane daemon). No
request said whose account the actions run as, and answers invented one.

THE TEST THAT FINDS THIS CLASS: the system prompt assembled on every path
(each query type, with and without tools, with each lane's model and with
none), read sentence by sentence. Every sentence that speaks of access,
privileges, root, sudo, permissions, authorization or an account is
capability_registry's own sentence, and that sentence is on every path. The
tool mandate, which holds the assistant's agency on every path (llm.py's M6
note), is on every path too.
"""
from __future__ import annotations

import re

import pytest

from intergen import capability_registry, llm
from intergen.model_manager import MODEL_CATALOG

# The words a sentence about the assistant's reach is made of.
REACH_WORDS = re.compile(
    r"\b(?:access|privileg\w*|root|sudo|superuser|admin\w*|permissions?|"
    r"authori[sz]\w*|accounts?|unrestricted|full\s+control|any\s+file)\b",
    re.IGNORECASE)
PATHS = sorted(set(llm._SYSTEM_PROMPT_CHAR_BUDGETS)
               | {(query_type, with_tools) for query_type in llm._MODIFIERS
                  for with_tools in (False, True)})
MODELS = (None,) + tuple(sorted({m.name for m in MODEL_CATALOG.values()}))
MANDATE = "you MUST use the tool yourself and report the result"


def _sentences(text: str) -> list[str]:
    return [s.strip() for line in text.splitlines()
            for s in re.split(r"(?<=[.!?])\s+", line) if s.strip()]


def _facts() -> list[str]:
    return _sentences(getattr(capability_registry, "ACTING_ACCOUNT_FACT", ""))


@pytest.mark.parametrize("model", MODELS, ids=lambda m: m or "no_model")
@pytest.mark.parametrize("query_type,with_tools", PATHS)
def test_every_reach_sentence_is_the_registrys(query_type, with_tools, model):
    prompt = llm.build_system_prompt(query_type, with_tools, served_model=model)
    sentences = _sentences(prompt)
    facts = _facts()
    claims = [s for s in sentences if REACH_WORDS.search(s)]
    assert [c for c in claims if c not in facts] == [], (query_type,
                                                         with_tools)
    assert facts, "capability_registry states no account fact"
    assert [f for f in facts if f not in sentences] == [], (query_type,
                                                            with_tools)
    assert MANDATE in prompt, (query_type, with_tools)


@pytest.mark.parametrize("query_type,with_tools", PATHS)
def test_every_path_stays_within_its_ceiling(query_type, with_tools):
    longest = max(len(llm.build_system_prompt(query_type, with_tools,
                                              served_model=model))
                  for model in MODELS)
    assert longest <= llm.system_prompt_char_budget(query_type, with_tools), (
        query_type, with_tools, longest)
