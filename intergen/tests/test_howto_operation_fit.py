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
        # A subject that still names the program's own word keeps the phrase as
        # part of its object, and neither is taught a page that does not fit it.
        # The three controls this cell once held are the cells below, each to the
        # page its later design teaches.
        r = self.router
        for question in ("how do I write a script in bash?", "how do I exit the shell from bash?"):
            with self.subTest(question=question), mock.patch.object(r, "_cite_source", return_value=""):
                result, _ = r._try_explain(question, offer_action=False)
                self.assertIsNone(result)

    # Each control below asserts the right page for its question, by the corpus
    # entry that holds it, and the page the old record held for it (the subject's
    # wrong page) is that control's true positive: the same check refuses it.

    def _page(self, entry_id):
        return next(e for e in self.router._howto._entries if e.id == entry_id).answer

    def _taught(self, question):
        with mock.patch.object(self.router, "_cite_source", return_value=""):
            result, _ = self.router._try_explain(question, offer_action=False)
        self.assertIsNotNone(result, question)
        return result.text

    def _is_the_page(self, text, right, wrong):
        return self._page(right) in text and self._page(wrong) not in text

    def test_a_how_to_asked_of_another_machine_is_retrieved_by_its_subject(self):
        # A how-to asked of another machine is retrieved by its subject, the place
        # taken out: the kernel's own check, as it is done here, with the scope that
        # only this machine is read.
        text = self._taught("how do I check the kernel on that server?")
        self.assertTrue(self._is_the_page(text, "system-kernel-version", "svc-status"), text)
        self.assertIn("I can only read this machine, so I can't check it on that server.", text)
        self.assertFalse(self._is_the_page(self._page("svc-status"),
                                           "system-kernel-version", "svc-status"))

    def test_a_how_to_asked_inside_a_program_keeps_its_subject(self):
        # A how-to whose closing phrase names the program it is asked inside keeps
        # its subject: sudo's own page, not how to run a script.
        text = self._taught("how do I use sudo in a shell script?")
        self.assertTrue(self._is_the_page(text, "user-what-is-sudo",
                                          "user-how-do-i-run-a-shell-script"), text)
        self.assertFalse(self._is_the_page(self._page("user-how-do-i-run-a-shell-script"),
                                           "user-what-is-sudo", "user-how-do-i-run-a-shell-script"))

    def test_a_root_command_inside_a_script_is_taught_as_a_root_command(self):
        # A command's privilege stays its subject inside a script: how to run a
        # command as root, and that a script gives its commands no root of its own.
        text = self._taught("how do I run a command as root in a script?")
        self.assertTrue(self._is_the_page(text, "users-run-a-command-as-root",
                                          "user-how-do-i-run-a-shell-script"), text)
        self.assertFalse(self._is_the_page(self._page("user-how-do-i-run-a-shell-script"),
                                           "users-run-a-command-as-root",
                                           "user-how-do-i-run-a-shell-script"))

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
