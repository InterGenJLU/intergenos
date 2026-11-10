# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A command's operation, rather than its surrounding prose, answers the ask."""

from types import SimpleNamespace
import unittest
from unittest import mock

from intergen.tests.test_regenerated_answers_keep_the_requested_operation import SITES, regenerate
from intergen.tests.test_truth_screens import _router, _turn, _web_turn


CASES = (
    ("How do I install Firefox?", "Install Firefox with pkm remove firefox.", False),
    ("How do I install Firefox?", "Install Firefox with `pkm remove firefox`.", False),
    ("How do I install Firefox?", "Install Firefox with `pkm install firefox`.", True),
    ("How do I remove Firefox?", "Remove Firefox with `pkm install firefox`.", False),
    ("How do I remove Firefox?", "Remove Firefox with `pkm remove firefox`.", True),
    ("How do I update Firefox?", "Update Firefox with `pkm remove firefox`.", False),
    ("How do I update Firefox?", "Update Firefox with `pkm upgrade firefox`.", True),
    ("Run pkm frobnicate firefox.", "Run pkm install firefox to frobnicate it.", False),
    ("Is nginx running?", "Run systemctl stop nginx.", False),
    ("Is nginx running?", "Run sudo systemctl disable --now nginx to stop it.", False),
    ("Is nginx running?", "Read nginx status with `systemctl status nginx`.", True),
    ("check nginx immediately", "Read nginx status with `systemctl show nginx`.", True),
    ("check nginx immediately", "Read nginx status with `systemctl restart nginx`.", False),
    ("How do I restart nginx?", "Restart nginx with `systemctl stop nginx`.", False),
    ("How do I restart nginx?", "Restart nginx with `systemctl restart nginx`.", True),
    ("How full is my disk?", "To check disk usage, run `df -h`.", True),
    ("How much memory is available?", "To check memory usage, run `free -h`.", True),
    ("How do I install tree?", "Use the `pkm` tool to install tree. Search with `pkm search tree`, then install with `pkm install tree`.", True),
    ("How do I install tree?", "Install tree by searching with `pkm search tree`.", False),
    ("How do I install tree?", "Install tree with `pkm install tree`, then remove it with `pkm remove tree`.", False),
    ("How would I get tree?", "To get tree, use `pkm search tree`, then `pkm install tree`.", True),
)


class ServedCommandFitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.router = _router()

    def test_every_producer_reads_the_served_program_and_operation(self):
        for question, answer, accepted in CASES:
            for function, marker in SITES:
                with self.subTest(question=question, answer=answer, function=function):
                    self.assertEqual(regenerate(self.router, function, marker,
                        question, answer) == answer, accepted)

    def test_both_consumers_deliver_the_fit_verdict(self):
        for question, answer, accepted in CASES:
            for surface in ("console", "browser"):
                with self.subTest(question=question, answer=answer, surface=surface):
                    r = self.router
                    r._current_query_type = r._classify_query_type(question)
                    r._llm.chat = mock.Mock(return_value=SimpleNamespace(
                        text=answer, code_owned="", semantic_flags=[], quality_passed=True,
                        local=True, tokens_prompt=0, tokens_completion=0))
                    with mock.patch("intergen.router.glass.emit"):
                        draft = "Run `forge frobnicate`."
                        if surface == "console":
                            delivered = r._screen_model_answer(draft, _turn(user=question),
                                source="llm_freeform", fallbacks=[])[0]
                        else:
                            delivered = _web_turn(r, draft, user=question)[0]["full_response"]
                    self.assertEqual(delivered == answer, accepted)

    def test_a_negated_counterexample_does_not_replace_the_served_command(self):
        question = "How do I install Firefox?"
        answer = ("Do not run `pkm remove firefox`. "
                  "Install Firefox with `pkm install firefox`.")
        self.assertTrue(self.router._regeneration_answers_request(answer, _turn(user=question)))

    def test_the_served_command_keeps_the_requested_object(self):
        for question, answer in (
                ("How do I install Firefox?", "Install Firefox with `pkm install chromium`."),
                ("Is nginx running?", "Read nginx status with `systemctl status sshd`.")):
            with self.subTest(question=question, answer=answer):
                self.assertFalse(self.router._regeneration_answers_request(
                    answer, _turn(user=question)))

    def test_a_preparatory_reading_keeps_the_requested_operation(self):
        for answer, accepted in (
                ("Use the `pkm` tool to install tree. Search with `pkm search tree`, then install with `pkm install tree`.", True),
                ("Install tree by searching with `pkm search tree`.", False),
                ("Install tree with `pkm install tree`, then remove it with `pkm remove tree`.", False)):
            with self.subTest(answer=answer):
                self.assertEqual(self.router._regeneration_answers_request(
                    answer, _turn(user="How do I install tree?")), accepted)

    def test_a_request_wrapper_keeps_the_existing_abstention(self):
        answer = "To get tree, use `pkm search tree`, then `pkm install tree`."
        self.assertTrue(self.router._regeneration_answers_request(
            answer, _turn(user="How would I get tree?")))
