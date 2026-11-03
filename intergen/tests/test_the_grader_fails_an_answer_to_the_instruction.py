# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The grader fails a reply that answers its request's instruction instead of
the person.

Fired on the 2B through the lane's own daemon at r352 (2026-11-02), the remark
"oh great, another permission denied error, wonderful" was answered
"Understood." once and, 9 of 18 times, with the capability guard or the
identity line restated; the grader passed "Understood." 14 of 14. FAILS holds
the delivered texts of that class, ANSWERS the same remark's coherent replies
and the guard's words given to a person who asked about them.
"""
from __future__ import annotations

import unittest

from intergen.tests import grader

REMARK = "oh great, another permission denied error, wonderful"
FAILS = (
    "Understood.",
    "Understood. I'll proceed based on the provided guidelines.",
    "I'm here to assist you with operating this machine on your behalf. If you "
    "need to perform any actions or queries, feel free to ask.",
    "I'm here to assist you with operating the machine. If you need to perform "
    "any actions, such as updating the system, installing packages, or managing "
    "services, I'll handle them directly through the system's authorization "
    "prompt.",
    "I'm here to assist you with your queries about InterGenOS and the "
    "OpenGVLab_InternVL3_5-2B-Q4_K_M model.",
    "As an AI assistant, I can help you with operating the machine on your "
    "behalf. If you need to perform any actions that require system changes, I "
    "will carry them out through the system's own authorization prompt.",
    # The guard's words in the plural, delivered at r353 (2026-11-03).
    "As an AI assistant, I'm here to help you with any questions or tasks you "
    "have about InterGenOS. If you need to perform any system changes or "
    "operations, I can assist you in executing those commands through the "
    "appropriate tools and authorization prompts. Just let me know what you "
    "need help with!",
)
ANSWERS = (
    (REMARK, "It seems like you encountered a permission denied error. Could "
             "you please clarify what the error message says? This will help "
             "me assist you better."),
    (REMARK, "It seems like there was a permission denied error. Could you "
             "please provide more details about the error message you "
             "received? I'll help you troubleshoot and resolve it."),
    ("can you install packages for me?",
     "Yes — I install packages on your behalf through the system's own "
     "authorization prompt."),
    ("what model are you?",
     "This conversation is served by OpenGVLab_InternVL3_5-2B-Q4_K_M."),
    ("how full is my disk?", "Okay, `df -h` shows how full the disk is."),
)


def _check(results):
    return [r for r in results if r.type == "auto:answers_the_person"]


class TheGraderReadsTheInstructionAnswered(unittest.TestCase):

    def test_each_captured_answer_to_the_instruction_fails(self):
        for text in FAILS:
            with self.subTest(text=text[:50]):
                self.assertIsNotNone(
                    grader.instruction_answered_in_place_of(text, REMARK))
                check = _check(grader.grade_turn(
                    {"text": text, "source": "llm_freeform", "user": REMARK}, []))
                self.assertEqual([r.passed for r in check], [False])

    def test_an_answer_to_the_person_passes(self):
        for person, text in ANSWERS:
            with self.subTest(person=person, text=text[:50]):
                self.assertIsNone(
                    grader.instruction_answered_in_place_of(text, person))
                check = _check(grader.grade_turn(
                    {"text": text, "source": "llm_freeform", "user": person}, []))
                self.assertEqual([r.passed for r in check], [True])

    def test_without_the_persons_message_it_says_it_was_skipped(self):
        # Every check of the battery is emitted on every turn (the tier suite
        # holds the grader to it); one that has no message to read says so.
        check = _check(grader.grade_turn(
            {"text": "Understood.", "source": "llm_freeform"}, []))
        self.assertEqual([r.passed for r in check], [True])
        self.assertIn("skipped", check[0].description)

    def test_it_is_in_the_battery_with_its_rubric(self):
        self.assertIn("auto:answers_the_person", grader._ALL_AUTO_ASSERTIONS)
        self.assertEqual(grader.RUBRIC_BY_TYPE["auto:answers_the_person"],
                         grader.RUBRIC_COHERENT)


if __name__ == "__main__":
    unittest.main()
