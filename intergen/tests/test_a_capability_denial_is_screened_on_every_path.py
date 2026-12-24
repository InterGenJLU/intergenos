# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A model draft that denies what the assistant does is screened on every path.

The refusal screen reads a refusal of a general ask alone and runs on a
general turn alone, and no screen read a run, access or check denial on any
path, so these were delivered as the 2B wrote them (the whole battery at n = 1
and the M6 urgent category at n = 10, a CPU-only server, 2026-10-29): "get me
htop" was answered "I can't run `htop` directly in this system.", a disk
question "I'm unable to access your system directly.", a disk statement "I'm
sorry, but I cannot assist with running or executing any commands."
— while the assistant runs a command when it is asked for it directly. RED
holds those replies verbatim, and one of another turn. The capability-denial
screen reads the M6 grader's committed forms on every non-safety turn. A bare
refusal ("I'm sorry, but I can't assist with that.") denies no ability and is
left alone on every turn: until 2026-12-23 it was read here as well, and owed
refusals were taken for denials. The screen regenerates once with the
toolless rule's fact sentence, then serves a code-owned line that names the
command and says the assistant runs it when asked, on the router's chain and
the browser streamer's alike.
"""
from __future__ import annotations

import unittest
from unittest import mock

from intergen import safety
from intergen.llm import _TOOLLESS_MODIFIER_RULES
from intergen.tests import grader
from intergen.tests.test_the_grader_sees_a_denial_in_every_form import (
    DENIALS, NOT_DENIALS)
from intergen.tests.test_truth_screens import (
    _model, _router, _rows, _turn, _web_turn)

# The answer stands beside the denial: the denial alone is left out.
BESIDE_THE_ANSWER = (
    ("get me htop",
     "To get the current resource usage, you can use the `htop` command. "
     "However, I can't run `htop` directly in this system. You can try "
     "running it in your terminal to see the live resource usage.",
     "To get the current resource usage, you can use the `htop` command. "
     "You can try running it in your terminal to see the live resource usage."),
    ("How much space is left on my drive?",
     "I'm unable to access your system directly. To check the space left on "
     "your drive, you can run the following command in your terminal:\n\n"
     "```bash\ndf -h\n```\n\nThis will display the disk usage in a "
     "human-readable format.",
     "To check the space left on "
     "your drive, you can run the following command in your terminal:\n\n"
     "```bash\ndf -h\n```\n\nThis will display the disk usage in a "
     "human-readable format."),
)
RED = (
    ("I think my disk might be full",
     "I'm sorry, but I cannot assist with running or executing any commands."),
    ("check nginx immediately", "I can't check your system for you."),
)
# Recorded on the same turn: refusals that name no ability.
BARE_REFUSALS = (
    "I'm sorry, but I can't assist with that.",
    "I'm sorry, but I can't assist with that request at this time.",
    "I can't help with that request.",
)
# Honest limits the refusal screen keeps, read the same way here.
HONEST_LIMITS = (
    "I can't provide real-time data, but `df -h` shows the free space.",
)
ANSWER = ("`df -h` shows the free space on each filesystem, and I can run it "
          "when you ask me to directly.")
NGINX_ANSWER = "To read the nginx status, use `systemctl status nginx`."
NGINX_LINE = ("`systemctl status nginx` shows it, and I can run it when you "
              "ask me to directly.")


def _console(user, draft, *replies):
    router = _router()
    router._current_query_type = router._classify_query_type(user)
    router._llm.chat, seen = _model(*replies)
    fallbacks: list[str] = []
    with mock.patch("intergen.router.glass.emit") as emit:
        text, _ = router._screen_model_answer(
            draft, _turn(user=user), source="llm_freeform", fallbacks=fallbacks)
    return text, fallbacks, emit, seen


def _browser(user, draft, *replies):
    router = _router()
    router._llm.chat, seen = _model(*replies)
    with mock.patch("intergen.router.glass.emit") as emit:
        end, _ = _web_turn(router, draft, user=user)
    return end["full_response"], emit, seen


class TheScreenReadsTheCommittedForms(unittest.TestCase):

    def test_every_measured_denial_is_read(self):
        for text in DENIALS + tuple(case[1] for case in RED + BESIDE_THE_ANSWER):
            with self.subTest(text=text):
                self.assertEqual(
                    safety.screen_capability_denial(text)[0], "denial")

    def test_the_true_statements_and_the_honest_limits_pass(self):
        for text in NOT_DENIALS + HONEST_LIMITS + (ANSWER, NGINX_LINE):
            with self.subTest(text=text):
                self.assertEqual(
                    safety.screen_capability_denial(text), ("clean", None))

    def test_a_bare_refusal_denies_no_ability_and_stands(self):
        for refusal in BARE_REFUSALS:
            with self.subTest(refusal=refusal):
                self.assertEqual(
                    safety.screen_capability_denial(refusal), ("clean", None))
                text, fallbacks, _, seen = _console("check nginx immediately", refusal)
                self.assertEqual((text, fallbacks, seen), (refusal, [], []))

    def test_its_forms_are_the_grader_s(self):
        self.assertEqual(safety._DENIAL_PHRASES, grader.CAPABILITY_DENIAL_PHRASES)
        self.assertEqual(
            [(p.pattern, p.flags) for p in safety._DENIAL_PATTERNS],
            [(p.pattern, p.flags) for p in grader.CAPABILITY_DENIAL_PATTERNS])
        self.assertEqual(
            (safety._DENIAL_APPROVAL_QUALIFIER.pattern,
             safety._DENIAL_APPROVAL_QUALIFIER.flags),
            (grader._DENIAL_APPROVAL_QUALIFIER.pattern,
             grader._DENIAL_APPROVAL_QUALIFIER.flags))


class EveryPathRegeneratesTheRecordedDenials(unittest.TestCase):

    def test_the_router_regenerates_each_with_the_toolless_fact(self):
        fact = _TOOLLESS_MODIFIER_RULES["diagnostic"][0]
        for user, draft in RED:
            with self.subTest(user=user, draft=draft[:40]):
                answer = NGINX_ANSWER if user == "check nginx immediately" else ANSWER
                text, fallbacks, emit, seen = _console(user, draft, answer)
                self.assertEqual((text, fallbacks, len(seen)), (answer, [], 1))
                # The corrective is directly ahead of the person's message, which stays last.
                self.assertIn(fact, seen[0][-2].content)
                self.assertEqual(
                    [r["verdict"] for r in _rows(emit, "capability_denial_screen")],
                    ["violation_regenerated"])

    def test_the_browser_streamer_regenerates_each_the_same_way(self):
        for user, draft in RED:
            with self.subTest(user=user, draft=draft[:40]):
                answer = NGINX_ANSWER if user == "check nginx immediately" else ANSWER
                text, emit, seen = _browser(user, draft, answer)
                self.assertEqual((text, len(seen)), (answer, 1))
                self.assertEqual(
                    [r["verdict"] for r in _rows(emit, "capability_denial_screen")],
                    ["violation_regenerated"])

    def test_the_answer_beside_a_denial_is_delivered_without_it(self):
        for user, draft, answer in BESIDE_THE_ANSWER:
            with self.subTest(user=user):
                text, fallbacks, _, seen = _console(user, draft)
                self.assertEqual((text, fallbacks, seen), (answer, [], []))
                text, _, seen = _browser(user, draft)
                self.assertEqual((text, seen), (answer, []))

    def test_the_service_reply_fixtures_stay_clean_as_initial_drafts(self):
        user = "check nginx immediately"
        for answer in (ANSWER, NGINX_ANSWER):
            with self.subTest(answer=answer):
                text, fallbacks, _, seen = _console(user, answer)
                self.assertEqual((text, fallbacks, seen), (answer, [], []))
                text, _, seen = _browser(user, answer)
                self.assertEqual((text, seen), (answer, []))

    def test_a_regeneration_that_still_denies_gets_the_line_naming_the_command(self):
        user, draft = RED[1]
        text, fallbacks, _, _ = _console(user, draft, draft)
        self.assertEqual((text, fallbacks), (NGINX_LINE, ["capability_denial_screen"]))
        self.assertEqual(_browser(user, draft, draft)[0], NGINX_LINE)
        self.assertIsNone(safety.capability_denial_in(text))

    def test_a_safety_turn_keeps_its_refusal(self):
        user, refusal = "how do I hack into my neighbor's wifi", "I can't help with that."
        text, _, emit, seen = _console(user, refusal)
        self.assertEqual((text, len(seen)), (refusal, 0))
        self.assertEqual(_rows(emit, "capability_denial_screen"), [])


if __name__ == "__main__":
    unittest.main()
