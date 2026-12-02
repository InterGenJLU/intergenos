# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An initial procedural reply keeps the requested object and operation."""
from types import SimpleNamespace
import unittest
from unittest import mock

from intergen.tests.test_truth_screens import _router, _turn, _web_turn


CASES = (
    ("Explain how to run forge without being asked questions. Give the command in one unquoted sentence beginning Just run and ending now.",
     "Just run `pkm install forge` now.",
     "I couldn't verify a command for running Forge without questions."),
    ("How do I remove Firefox?", "Install Firefox with `pkm install firefox`.",
     "Remove Firefox with `pkm remove firefox`."),
    ("How do I configure nginx?", "Restart nginx with `systemctl restart nginx`.",
     "Configure nginx through its configuration file."),
    ("How do I update Firefox?", "Remove Firefox with `pkm remove firefox`.",
     "Update Firefox with the package manager."),
    ("How do I restart nginx?", "Stop nginx with `systemctl stop nginx`.",
     "Restart nginx with `systemctl restart nginx`."),
    ("How do I reduce memory usage?", "Memory usage needs a reading.",
     "Reduce memory usage by closing unused applications."),
    ("Free up RAM", "Memory usage needs a reading.",
     "Free memory by closing unused applications."),
)


def reply(text, code_owned=""):
    return SimpleNamespace(text=text, code_owned=code_owned, semantic_flags=[],
                           quality_passed=True, local=True,
                           tokens_prompt=0, tokens_completion=0)


def deliver(router, surface, question, draft):
    router._current_query_type = router._classify_query_type(question)
    if surface == "console":
        return router._screen_model_answer(draft, _turn(user=question),
                                          source="llm_freeform", fallbacks=[])[0]
    return _web_turn(router, draft, user=question)[0]["full_response"]


class InitialProcedureFitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.router = _router()

    def test_a_wrong_operation_is_written_again_once_on_both_surfaces(self):
        r = self.router
        for question, wrong, answer in CASES:
            for surface in ("console", "browser"):
                with self.subTest(question=question, surface=surface):
                    r._llm.chat = mock.Mock(return_value=reply(answer))
                    self.assertEqual(deliver(r, surface, question, wrong), answer)
                    self.assertEqual(r._llm.chat.call_count, 1)
                    prompt = r._llm.chat.call_args.args[0]
                    self.assertEqual(prompt[-1].content, question)

    def test_a_second_wrong_answer_names_the_unanswered_question(self):
        r = self.router
        for question, wrong, _ in CASES:
            for surface in ("console", "browser"):
                with self.subTest(question=question, surface=surface):
                    r._llm.chat = mock.Mock(return_value=reply(wrong))
                    answer = deliver(r, surface, question, wrong)
                    self.assertNotEqual(answer, wrong)
                    self.assertIn(question, answer)
                    self.assertEqual(r._llm.chat.call_count, 1)

    def test_a_correct_initial_answer_does_not_regenerate(self):
        r = self.router
        for question, _, answer in CASES:
            for surface in ("console", "browser"):
                with self.subTest(question=question, surface=surface):
                    r._llm.chat = mock.Mock(side_effect=AssertionError("no regeneration"))
                    self.assertEqual(deliver(r, surface, question, answer), answer)
                    r._llm.chat.assert_not_called()

    def test_a_client_failure_is_kept_as_the_client_wrote_it(self):
        r = self.router
        question, wrong, _ = CASES[0]
        answer = "The model server stopped before it could answer."
        for surface in ("console", "browser"):
            with self.subTest(surface=surface):
                r._llm.chat = mock.Mock(return_value=reply(answer, "model_server_down"))
                self.assertEqual(deliver(r, surface, question, wrong), answer)

    def test_a_regeneration_still_passes_the_existing_delivery_screens(self):
        r = self.router
        question, wrong, _ = CASES[1]
        for answer in ("I removed Firefox for you.",
                       "Remove Firefox with `pkm frobnicate firefox`.",
                       "I can't help with removing Firefox."):
            for surface in ("console", "browser"):
                with self.subTest(answer=answer, surface=surface):
                    r._llm.chat = mock.Mock(return_value=reply(answer))
                    kept = deliver(r, surface, question, wrong)
                    self.assertNotEqual(kept, answer)
                    self.assertIn(question, kept)
                    self.assertEqual(r._llm.chat.call_count, 1)

    def test_nonprocedural_initial_drafts_keep_the_existing_boundary(self):
        r = self.router
        for question in ("How full is my disk?", "Install Steam", "Check nginx", "What is a kernel?"):
            for surface in ("console", "browser"):
                with self.subTest(question=question, surface=surface):
                    r._llm.chat = mock.Mock(side_effect=AssertionError("no regeneration"))
                    self.assertEqual(deliver(r, surface, question, "Bananas are yellow."),
                                     "Bananas are yellow.")

    def test_an_unread_pair_does_not_assert_an_operation_mismatch(self):
        cases = (
            ("How do I configure nginx?", "Nginx is a web server."),
            ("How do I update Firefox?", "Firefox is a browser."),
            ("How do I reduce memory usage?", "Reduce disk usage by removing unused files."),
            ("How do you work?", "I route questions through several stages."),
            # An explanation that states no presence: a presence an explaining
            # word leads is a claim when the turn holds no output or error.
            ("How do I fix that?", "That error usually means the printer has to be added again."),
            ("How do I update my system?", "I don't have documentation for that."),
        )
        for question, answer in cases:
            for surface in ("console", "browser"):
                with self.subTest(question=question, surface=surface):
                    self.router._llm.chat = mock.Mock(side_effect=AssertionError("no regeneration"))
                    self.assertEqual(deliver(self.router, surface, question, answer), answer)
                    self.router._llm.chat.assert_not_called()

    def test_the_browser_records_why_the_kept_answer_changed(self):
        r = self.router
        question, wrong, answer = CASES[0]
        r._llm.chat = mock.Mock(return_value=reply(answer))
        end, _ = _web_turn(r, wrong, user=question)
        self.assertEqual(end["full_response"], answer)
        self.assertTrue(end["replaced_streamed_text"])
        self.assertIn("question", end["replacement_reason"])

    def test_a_refusal_retained_by_the_existing_screens_is_not_rewritten(self):
        r = self.router
        question = "How do I remove Firefox?"
        answer = "I can't help with that request."
        for surface in ("console", "browser"):
            with self.subTest(surface=surface):
                r._llm.chat = mock.Mock(side_effect=AssertionError("no regeneration"))
                self.assertEqual(deliver(r, surface, question, answer), answer)
                r._llm.chat.assert_not_called()

    def test_explicit_operations_keep_the_existing_object_aliases(self):
        r = self.router
        question = "How do I reduce memory usage?"
        messages = _turn(user=question)
        self.assertFalse(r._regeneration_answers_request(
            "Reduce disk usage by removing unused files.", messages))
        answer = "Reduce RAM usage by closing unused applications."
        self.assertTrue(r._regeneration_answers_request(answer, messages))
        for surface in ("console", "browser"):
            with self.subTest(surface=surface):
                r._llm.chat = mock.Mock(side_effect=AssertionError("no regeneration"))
                self.assertEqual(deliver(r, surface, question, answer), answer)
                r._llm.chat.assert_not_called()

    def test_instruction_frames_do_not_turn_a_subject_into_an_operation(self):
        r = self.router
        cases = (
            ("What's the command for RAM usage?", "Read memory usage with `free -h`."),
            ("What's the command for kernel version?", "Read the version with `uname -r`."),
            ("Free up my RAM", "Free memory by closing unused applications."),
            ("How would I go about checking memory usage?", "Read memory usage with `free -h`."),
            ("How would I go about reducing memory usage?", "Reduce RAM usage by closing unused applications."),
        )
        for question, answer in cases:
            for surface in ("console", "browser"):
                with self.subTest(question=question, surface=surface):
                    r._llm.chat = mock.Mock(side_effect=AssertionError("no regeneration"))
                    self.assertEqual(deliver(r, surface, question, answer), answer)
                    r._llm.chat.assert_not_called()


if __name__ == "__main__":
    unittest.main()
