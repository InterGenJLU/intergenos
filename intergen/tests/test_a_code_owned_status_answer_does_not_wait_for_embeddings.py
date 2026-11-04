# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A named service status is read without a speculative how-to embedding.

The corpus uses its real query-embedding path with controlled vectors. The
existing route fixture records tool calls and refuses process/network escapes;
these cells count the embedding boundary instead of relying on a fast timer.
Instructional and unmatched questions retain their retrieval opportunity.
"""
import numpy as np
import pytest

from intergen.tests.test_a_status_ask_with_an_urgency_word_is_answered_in_code import (
    _Case, FORMS, NAMED_CELL, STATED,
)


class _EmbeddingCase(_Case):
    def _router(self):
        router = super()._router()
        self.embedded = []

        def embed(texts):
            self.embedded.append(list(texts))
            return [[1.0, 0.0] for _ in texts]

        # Every trigger is deliberately unrelated to the query vector. The
        # corpus still asks the real injected embedder before weighing it.
        corpus = router._howto
        corpus._embedder = embed
        corpus._embeddings = np.zeros(
            (len(corpus._trigger_texts), 2), dtype=np.float32)
        return router


STATUS_FORMS = list(dict.fromkeys(
    [(form, unit) for form, _plain, unit in FORMS]
    + [(plain, unit) for _form, plain, unit in FORMS]
    + [NAMED_CELL, ("status sshd", "sshd"),
       ("systemctl status sshd", "sshd"), ("service sshd status", "sshd")]
))


@pytest.mark.parametrize("prompt,unit", STATUS_FORMS)
def test_status_reads_keep_the_answer_without_query_embeddings(prompt, unit):
    case = _EmbeddingCase()
    result = case._turn(prompt)
    assert case.dispatched == [
        ("manage_services", {"action": "status", "service": unit})]
    assert result.source == "keyword"
    assert result.text == STATED[unit]
    assert not result.used_llm
    assert case.asked == []
    assert case.embedded == []


@pytest.mark.parametrize("prompt", [
    "how do I check nginx",
    "how do I see whether sshd is running?",
    "what is a service?",
    "oh great, check email, wonderful",
])
def test_a_teaching_or_unmatched_question_keeps_its_retrieval(prompt):
    case = _EmbeddingCase()
    case._turn(prompt)
    assert case.embedded, "the positive control must reach the embedder"
    assert not case.dispatched


def test_each_status_clause_keeps_its_own_read_without_query_embeddings():
    case = _EmbeddingCase()
    result = case._turn("check sshd immediately and what is the status of cups?")
    assert result.source == "decomposed"
    assert case.dispatched == [
        ("manage_services", {"action": "status", "service": "sshd"}),
        ("manage_services", {"action": "status", "service": "cups"}),
    ]
    assert STATED["sshd"] in result.text and STATED["cups"] in result.text
    assert case.embedded == []
