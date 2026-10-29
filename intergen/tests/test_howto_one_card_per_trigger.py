# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Every how-to trigger belongs to exactly one card.

A phrasing carried by two cards scores the same against both on either retrieval path, so the card loaded first takes
every tie and the other is never served for it. Four corpus questions were carried twice: "how do I make a file
executable", "how do I change file permissions" and "how do I change the owner of a file" by the permissions card and
by a one-phrasing users card each, and "how do I take a screenshot" by the desktop and the display screenshot cards.
Each now belongs to the one card that answers the task.
"""

import collections
import unittest

import pytest

from intergen.howto import HowtoCorpus
from intergen.semantic import SemanticMatcher
from intergen.tests.howto_content_helpers import DATA, entries
from intergen.tests.test_matcher_precision_recall import _ENABLED, _embedder, _embedder_reachable

# question -> the one card that carries it
RESOLVED = {
    "how do I make a file executable": "files-permissions",
    "how do I change file permissions": "user-how-do-i-change-file-permissions",
    "how do I change the owner of a file": "files-permissions",
    "how do I take a screenshot": "desktop-screenshot",
}


def _folded(text):
    return " ".join(text.casefold().split())


def carriers():
    """Each trigger, folded for case and spacing, with the card of every copy of it."""
    found = collections.defaultdict(list)
    for card in entries().values():
        for trigger in card.triggers:
            found[_folded(trigger)].append(card.id)
    return found


def chosen(corpus, question):
    """The card the explain stage takes for an instructional question: the router's normalization, the prior's floor."""
    entry, _score = corpus.retrieve(SemanticMatcher(embedder=None)._normalize_input(question))
    return entry.id if entry is not None else None


def test_every_trigger_belongs_to_exactly_one_card():
    repeated = {trigger: cards for trigger, cards in carriers().items() if len(cards) != 1}
    assert not repeated, repeated


def test_each_formerly_shared_question_is_carried_by_the_card_that_answers_it():
    found = carriers()
    wrong = {question: found[_folded(question)] for question, card in RESOLVED.items()
             if found[_folded(question)] != [card]}
    assert not wrong, wrong


class KeywordPath(unittest.TestCase):
    def test_each_formerly_shared_question_is_answered_by_its_one_card(self):
        corpus = HowtoCorpus(embedder=None, data_dir=DATA)
        for question, card in RESOLVED.items():
            with self.subTest(question=question):
                self.assertEqual(chosen(corpus, question), card)


@pytest.mark.reaches_the_machines_embedding_server("INTERGEN_PR_HARNESS")
@unittest.skipUnless(_ENABLED, "INTERGEN_PR_HARNESS=1 + a reachable nomic-embed required")
class EmbeddingPath(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not _embedder_reachable():
            raise unittest.SkipTest("nomic-embed not reachable")
        cls.corpus = HowtoCorpus(embedder=_embedder, data_dir=DATA)

    def test_each_formerly_shared_question_is_answered_by_its_one_card(self):
        for question, card in RESOLVED.items():
            with self.subTest(question=question):
                self.assertEqual(chosen(self.corpus, question), card)
