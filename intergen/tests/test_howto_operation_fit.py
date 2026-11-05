# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Retrieval ranks an operation-bearing procedure before a subject-only page."""
from types import SimpleNamespace
import unittest
from unittest import mock

from intergen.howto import HowtoCorpus, HowtoEntry
from intergen.tests.test_truth_screens import _router


class HowtoOperationFitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.router = _router()

    def test_a_high_embedding_score_does_not_supply_a_missing_operation(self):
        r = self.router
        installer = next(e for e in r._howto._entries if e.id == "igos-forge-install")
        for question in ("How do I use `forge frobnicate`?",
                         "How do I run forge without questions?"):
            with self.subTest(question=question), \
                    mock.patch.object(r._howto, "_embeddings", object()), \
                    mock.patch.object(r._howto, "_retrieve_embedding", return_value=(installer, .95, False)), \
                    mock.patch.object(r, "_cite_source", return_value=""):
                result, prior = r._try_explain(question, offer_action=False)
                self.assertIsNone(result)
                self.assertTrue(prior)

    def test_a_lower_scoring_matching_operation_wins_on_both_retrieval_paths(self):
        import numpy as np
        wrong = HowtoEntry("install", "test", ("how do I configure widget",),
                           "Install the widget.", "")
        right = HowtoEntry("configure", "test", ("configure widget correctly",),
                           "Configure the widget by editing its settings.", "")
        corpus = HowtoCorpus.__new__(HowtoCorpus)
        corpus._entries = [wrong, right]
        corpus._reference = None
        corpus._trigger_texts = [e.triggers[0] for e in corpus._entries]
        corpus._trigger_owner = [0, 1]
        corpus._trigger_words = [corpus._content_words(t) for t in corpus._trigger_texts]
        corpus._vocabulary = set.union(*corpus._trigger_words)
        corpus._embedder = lambda _: [[1.0, 0.0]]
        accept = lambda entry: "configure" in entry.answer.casefold()
        for backend in ("keyword", "embedding"):
            corpus._embeddings = (np.array([[1.0, 0.0], [.8, .6]], dtype=np.float32)
                                  if backend == "embedding" else None)
            with self.subTest(backend=backend):
                entry, _ = corpus.retrieve("how do I configure widget", accept=accept)
                self.assertIs(entry, right)

    def test_matching_procedures_and_plain_subject_queries_still_retrieve(self):
        r = self.router
        for question in ("how do I install software", "how do I remove software",
                         "how do I update my system", "how do I restart a service",
                         "how to use Forge", "what is pkm"):
            with self.subTest(question=question), mock.patch.object(r, "_cite_source", return_value=""):
                result, _ = r._try_explain(question, offer_action=False)
                self.assertIsNotNone(result)

    def test_preexisting_subject_control_outcomes_are_unchanged(self):
        r = self.router
        cases = (("how do I check the kernel on that server?", "systemctl"),
                 ("how do I use sudo in a shell script?", "./script.sh"),
                 ("how do I run a command as root in a script?", "./script.sh"),
                 ("how do I write a script in bash?", None),
                 ("how do I exit the shell from bash?", None))
        for question, existing in cases:
            with self.subTest(question=question), mock.patch.object(r, "_cite_source", return_value=""):
                result, _ = r._try_explain(question, offer_action=False)
                if existing is None:
                    self.assertIsNone(result)
                else:
                    self.assertIsNotNone(result)
                    self.assertIn(existing, result.text)

    def test_a_state_noun_does_not_replace_an_explicit_procedure_operation(self):
        r = self.router
        for subject in ("memory usage", "my disk", "the kernel version", "large files",
                        "a service to start at boot"):
            question = "How do I frobnicate " + subject + "?"
            with self.subTest(question=question), mock.patch.object(r, "_cite_source", return_value=""):
                result, _ = r._try_explain(question, offer_action=False)
                self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
