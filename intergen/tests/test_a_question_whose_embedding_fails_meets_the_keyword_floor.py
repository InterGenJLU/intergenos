# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A question whose own embedding fails is held to the keyword floor.

The defect (read in the code 2026-11-03). With the documentation index
complete, a question whose embedding fails when it is asked (the embedding
server returns nothing, or a vector that cannot be read) is scored by
keyword overlap, and that overlap was held to the semantic floor, 0.62, a
cosine, instead of the keyword floor, 0.45, that every other keyword-scored
question meets. A passage sharing half of the question's content words was
refused on a scale it was not measured on. The curated corpus (howto.py)
already picks its floor by the path that produced the score.

What is pinned here:

  * an empty embedding for the question: the keyword score meets
    KEYWORD_THRESHOLD, a passage between the two floors is admitted, and the
    record names the keyword path and the floor applied;
  * an unreadable embedding for the question: the same;
  * a keyword score below the keyword floor is still refused;
  * a question the semantic path scores keeps the semantic floor;
  * a threshold the caller passes still applies to either path.
"""

from __future__ import annotations

import unittest
from tempfile import TemporaryDirectory

from intergen import glass
from intergen.tests.test_wiki_retrieval import _Fixture, _fake_embed
from intergen.wiki_retrieval import DEFAULT_THRESHOLD, KEYWORD_THRESHOLD

# Two of the question's four content words are on the disk-encryption page: a
# keyword score of 0.5, between the keyword floor and the semantic floor.
BETWEEN = "cryptsetup luksformat scanner toaster"
# One of four: 0.25, below the keyword floor.
BELOW = "cryptsetup scanner toaster kettle"


class _FailsAtQuestionTime:
    """Embeds the corpus while the index is built, then fails every question:
    ``nothing`` returns no vectors, ``unreadable`` returns one that is not
    numbers."""

    def __init__(self, failure: str):
        self.failure = failure
        self.failing = False

    def __call__(self, texts):
        if not self.failing:
            return _fake_embed(texts)
        return None if self.failure == "nothing" else [["not", "a", "vector"]]


def _ask(wr, query, **kwargs):
    with glass.route_path():
        hit = wr.retrieve(query, **kwargs)
        return hit, glass.path_take_note("retrieval", store="wiki", query=query)


class TheFloorBelongsToThePathThatScored(unittest.TestCase):

    def _complete(self, tmp, failure):
        fx = _Fixture(tmp)
        embedder = _FailsAtQuestionTime(failure)
        wr = fx.retrieval(embedder)
        self.assertTrue(wr.embeddings_ready)   # the semantic index is complete
        embedder.failing = True
        return fx, wr

    def test_an_empty_embedding_is_held_to_the_keyword_floor(self):
        with TemporaryDirectory() as tmp:
            fx, wr = self._complete(tmp, "nothing")
            hit, note = _ask(wr, BETWEEN)
            self.assertIsNotNone(hit, note)
            self.assertEqual(hit.rel_html, fx.disk_rel)
            self.assertEqual(note.get("threshold"), KEYWORD_THRESHOLD)
            self.assertEqual(note.get("best_score"), 0.5)
            self.assertEqual(note.get("backend"),
                             "keyword (the embedder returned nothing)")
            self.assertEqual(note.get("reason"), "the best score reached the threshold")

    def test_an_unreadable_embedding_is_held_to_the_keyword_floor(self):
        with TemporaryDirectory() as tmp:
            fx, wr = self._complete(tmp, "unreadable")
            hit, note = _ask(wr, BETWEEN)
            self.assertIsNotNone(hit, note)
            self.assertEqual(hit.rel_html, fx.disk_rel)
            self.assertEqual(note.get("threshold"), KEYWORD_THRESHOLD)
            self.assertEqual(note.get("backend"),
                             "keyword (the embedding was unreadable)")

    def test_a_score_below_the_keyword_floor_is_still_refused(self):
        with TemporaryDirectory() as tmp:
            _, wr = self._complete(tmp, "nothing")
            hit, note = _ask(wr, BELOW)
            self.assertIsNone(hit)
            self.assertEqual(note.get("best_score"), 0.25)
            self.assertEqual(note.get("reason"), "the best score is below the threshold")

    def test_the_semantic_path_keeps_the_semantic_floor(self):
        with TemporaryDirectory() as tmp:
            fx = _Fixture(tmp)
            wr = fx.retrieval(_fake_embed)
            self.assertTrue(wr.embeddings_ready)
            hit, note = _ask(wr, "how do I encrypt my disk with luks")
            self.assertEqual(note.get("backend"), "embedding")
            self.assertEqual(note.get("threshold"), DEFAULT_THRESHOLD)
            self.assertIsNotNone(hit, note)
            self.assertEqual(hit.rel_html, fx.disk_rel)

    def test_a_threshold_the_caller_passes_applies_to_either_path(self):
        with TemporaryDirectory() as tmp:
            _, wr = self._complete(tmp, "nothing")
            hit, note = _ask(wr, BETWEEN, threshold=0.9)
            self.assertIsNone(hit)
            self.assertEqual(note.get("threshold"), 0.9)


if __name__ == "__main__":
    unittest.main()
