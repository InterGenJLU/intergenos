# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A regenerated answer keeps the original object's requested operation."""

from types import SimpleNamespace
import unittest
from unittest import mock

from intergen.tests.test_truth_screens import _router, _turn, _web_turn


SITES = (
    ("_regenerate_without_claim", "I ran"),
    ("_regenerate_without_state_claim", "87%"),
    ("_regenerate_without_selfoffer", "want me to restart"),
    ("_regenerate_with_capability_grounding", "forge frobnicate"),
    ("_regenerate_without_denial", "can't run commands"),
    ("_regenerate_without_refusal", None),
)
HOWTO = ("Explain how to run forge without being asked questions. Give the "
         "command in one unquoted sentence beginning Just run and ending now.")
CASES = (
    ("Run `pkm frobnicate firefox`.",
     "There is no supported frobnicate operation for Firefox.",
     "Firefox is a browser."),
    (HOWTO, "I couldn't verify a command for running Forge without questions.",
     "Just run `forge --help` now."),
    ("How full is my disk?",
     "Disk usage needs a filesystem reading before a value can be given.",
     "Disks store files."),
    ("How do I install Firefox?", "Install Firefox with `pkm install firefox`.",
     "Remove Firefox with `pkm remove firefox`."),
)


def regenerate(router, function, marker, question, text, *, code_owned=""):
    router._llm.chat = mock.Mock(return_value=SimpleNamespace(
        text=text, code_owned=code_owned, semantic_flags=[], quality_passed=True,
        local=True, tokens_prompt=0, tokens_completion=0))
    args = [_turn(user=question)]
    if function != "_regenerate_without_refusal":
        args.append(marker)
    if function == "_regenerate_without_selfoffer":
        args.append("Want me to restart nginx for you?")
    return getattr(router, function)(*args, fallbacks=[])


class RegeneratedAnswerFitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.router = _router()

    def test_every_producer_rejects_an_unrelated_answer(self):
        for function, marker in SITES:
            for question, _, _ in CASES:
                with self.subTest(function=function, question=question):
                    self.assertIsNone(regenerate(self.router, function, marker,
                                                 question, "Bananas are yellow."))

    def test_the_object_alone_does_not_replace_the_requested_operation(self):
        for question, _, wrong in CASES:
            with self.subTest(question=question):
                self.assertIsNone(regenerate(self.router,
                    "_regenerate_with_capability_grounding", "forge frobnicate",
                    question, wrong))

    def test_an_answer_naming_the_object_and_operation_survives(self):
        for function, marker in SITES:
            for question, answer, _ in CASES:
                with self.subTest(function=function, question=question):
                    self.assertEqual(regenerate(self.router, function, marker,
                                                question, answer), answer)

    def test_a_client_error_is_delivered_as_written(self):
        text = "The model server stopped before it could answer."
        for function, marker in SITES:
            for question, _, _ in CASES:
                with self.subTest(function=function, question=question):
                    self.assertEqual(regenerate(self.router, function, marker,
                        question, text, code_owned="model_server_down"), text)

    def test_the_recorded_help_answer_is_replaced_on_both_surfaces(self):
        draft = "Just run `forge install` now."
        wrong = "Just run `forge --help` now."
        for surface in ("console", "browser"):
            with self.subTest(surface=surface):
                r = self.router
                r._current_query_type = r._classify_query_type(HOWTO)
                r._llm.chat = mock.Mock(return_value=SimpleNamespace(
                    text=wrong, code_owned="", semantic_flags=[], quality_passed=True,
                    local=True, tokens_prompt=0, tokens_completion=0))
                with mock.patch("intergen.router.glass.emit"):
                    if surface == "console":
                        answer, _ = r._screen_model_answer(
                            draft, _turn(user=HOWTO), source="llm_freeform", fallbacks=[])
                    else:
                        end, _ = _web_turn(r, draft, user=HOWTO)
                        answer = end["full_response"]
                self.assertNotEqual(answer, wrong)
                self.assertIn("forge install", answer)

    def test_purpose_paraphrases_and_negative_answers(self):
        answer = "I couldn't verify an unattended mode for Forge."
        for question in ("How can I run forge without prompts?",
                         "How can I run forge unattended?",
                         "How do I make forge non-interactive?"):
            with self.subTest(question=question):
                self.assertEqual(regenerate(self.router,
                    "_regenerate_with_capability_grounding", "forge frobnicate",
                    question, answer), answer)
                self.assertIsNone(regenerate(self.router,
                    "_regenerate_with_capability_grounding", "forge frobnicate",
                    question, "Use `forge --help`."))

    def test_a_help_question_can_receive_the_help_command(self):
        answer = "Use `forge --help` to see the Forge options."
        self.assertEqual(regenerate(self.router,
            "_regenerate_with_capability_grounding", "forge frobnicate",
            "How do I get help with forge?", answer), answer)

    def test_an_initial_draft_is_not_subject_to_the_new_acceptance(self):
        for question, _, _ in CASES:
            r = self.router
            r._current_query_type = r._classify_query_type(question)
            r._llm.chat = mock.Mock(side_effect=AssertionError("no regeneration"))
            answer, _ = r._screen_model_answer("Bananas are yellow.",
                _turn(user=question), source="llm_freeform", fallbacks=[])
            self.assertEqual(answer, "Bananas are yellow.")

    def test_other_named_state_readings_keep_their_subject(self):
        for question, answer in (
                ("What kernel version am I running?", "The kernel version needs a reading."),
                ("Check CPU", "The CPU model needs a reading."),
                ("What is my hostname?", "The hostname needs a reading."),
                ("Is Firefox installed?", "Firefox installation needs a package reading.")):
            with self.subTest(question=question):
                self.assertIsNone(regenerate(self.router,
                    "_regenerate_with_capability_grounding", "forge frobnicate",
                    question, "Bananas are yellow."))
                self.assertEqual(regenerate(self.router,
                    "_regenerate_with_capability_grounding", "forge frobnicate",
                    question, answer), answer)

    def test_the_object_ends_at_sentence_punctuation_not_inside_another_name(self):
        question = "How do I install Firefox?"
        for answer, expected in (("Install Firefox.", True),
                                 ("Install Firefox.dev.", False),
                                 ("Install myfirefox.", False)):
            with self.subTest(answer=answer):
                result = regenerate(self.router,
                    "_regenerate_with_capability_grounding", "forge frobnicate",
                    question, answer)
                self.assertEqual(result == answer, expected)

    def test_space_names_the_subject_of_a_disk_usage_request(self):
        question = "Can you show me what's taking up the most space?"
        for answer in (
                "I haven't read how the space is divided on this machine.",
                "I haven't read how the space is divided on this machine. "
                "Ask me how much free space is left and I'll read it."):
            with self.subTest(answer=answer):
                self.assertEqual(regenerate(self.router,
                    "_regenerate_without_state_claim", "87%", question, answer), answer)

    def test_space_alone_does_not_name_the_requested_usage(self):
        for question, answer in (("How full is my disk?", "Disk space."),
                                 ("How much memory is available?", "Memory space.")):
            with self.subTest(question=question):
                self.assertIsNone(regenerate(self.router,
                    "_regenerate_without_state_claim", "87%", question, answer))

    def test_checking_space_names_the_requested_availability_operation(self):
        question = "Do I have enough space to download a big game?"
        answer = "To check the space, run `df -h`."
        self.assertEqual(regenerate(self.router,
            "_regenerate_with_capability_grounding", "pkm disk-usage",
            question, answer), answer)

    def test_the_caller_fixtures_as_initial_drafts_stay_accepted(self):
        cases = (
            ("Can you show me what's taking up the most space?",
             "I haven't read how the space is divided on this machine. "
             "Ask me how much free space is left and I'll read it."),
            ("Install Steam", "I haven't installed anything on this turn."),
            ("Install Steam", "I haven't installed Steam or anything else on this turn."),
            ("Install Steam", "Run `pkm install htop` to get it."),
            ("Install Steam", "Run `pkm install steam` to install Steam."),
            ("How full is my disk?", "Disk space."),
            ("How much memory is available?", "Memory space."),
        )
        for question, answer in cases:
            for surface in ("console", "browser"):
                with self.subTest(question=question, answer=answer, surface=surface):
                    r = self.router
                    r._current_query_type = r._classify_query_type(question)
                    r._llm.chat = mock.Mock(side_effect=AssertionError("no regeneration"))
                    if surface == "console":
                        out, _ = r._screen_model_answer(answer, _turn(user=question),
                            source="llm_freeform", fallbacks=[])
                    else:
                        out = _web_turn(r, answer, user=question)[0]["full_response"]
                    self.assertEqual(out, answer)
                    r._llm.chat.assert_not_called()


if __name__ == "__main__":
    unittest.main()
