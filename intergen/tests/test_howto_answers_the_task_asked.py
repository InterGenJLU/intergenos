# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A how-to question is answered by the card about the task it asks, never a neighbouring task's card.

"how do I extract a zip file" reached the zip-a-folder card (how to CREATE an archive) on the embedding path and the
tar.gz card on the keyword path, because the unzip card's only phrasing was "how do I unzip a file". The extraction
cards carry the extraction phrasings, and 7-Zip archives, which only the libarchive package's bsdtar reads among the
shipped programs, have a card of their own.
"""

import unittest

import pytest

from intergen.howto import HowtoCorpus
from intergen.semantic import SemanticMatcher
from intergen.tests.howto_content_helpers import DATA, answer, commands
from intergen.tests.test_matcher_precision_recall import _ENABLED, _embedder, _embedder_reachable

UNZIP = "file-how-do-i-unzip-a-file"
UNTAR = "file-how-do-i-extract-a-tar-gz-file"
UN7Z = "file-how-do-i-extract-a-7z-file"

# question -> the card about the task it asks
ASKED = {
    "how do I extract a zip file": UNZIP,
    "how do I extract a zip archive": UNZIP,
    "how do I unzip a file into a folder": UNZIP,
    "how do I extract a tar file": UNTAR,
    "how do I extract a tar archive": UNTAR,
    "how do I extract a tar.xz file": UNTAR,
    "how do I untar a file": UNTAR,
    "how do I extract a 7z file": UN7Z,
    "how do I open a 7z archive": UN7Z,
    "how do I zip a folder": "file-how-do-i-zip-a-folder",
}


def chosen(corpus, question):
    """The card the explain stage takes for an instructional question: the router's normalization, the prior's floor."""
    entry, _score = corpus.retrieve(SemanticMatcher(embedder=None)._normalize_input(question))
    return entry.id if entry is not None else None


class KeywordPath(unittest.TestCase):
    def test_the_extract_a_zip_question_is_answered_by_the_unzip_card(self):
        self.assertEqual(chosen(HowtoCorpus(embedder=None, data_dir=DATA), "how do I extract a zip file"), UNZIP)

    def test_each_question_is_answered_by_the_card_about_its_task(self):
        corpus = HowtoCorpus(embedder=None, data_dir=DATA)
        for question, card in ASKED.items():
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

    def test_the_extract_a_zip_question_is_answered_by_the_unzip_card(self):
        self.assertEqual(chosen(self.corpus, "how do I extract a zip file"), UNZIP)

    def test_each_question_is_answered_by_the_card_about_its_task(self):
        for question, card in ASKED.items():
            with self.subTest(question=question):
                self.assertEqual(chosen(self.corpus, question), card)


def test_the_7z_card_extracts_with_the_shipped_bsdtar():
    text = answer(UN7Z)
    assert ["bsdtar", "-xf", "archive.7z"] in commands(text)
    assert ["bsdtar", "-xf", "archive.7z", "-C", "~/dest"] in commands(text)
    assert ["bsdtar", "-tf", "archive.7z"] in commands(text)
    assert "no `7z` program" in text and "libarchive" in text
