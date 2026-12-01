# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The top processes are read by code.

"top processes?" and "what are the top processes?" were answered at release
0.1.0-343 with a reading of the process table; at the tip both reached the
model's own words where no state cache is held: the state guard, the entry
that hands a direct state question to the read-only command selector, read
neither as one. Its first test (_looks_like_state_question) holds no marker
for the top processes, and the reading stage's terse ask
(_READING_STAGE_SUBJECT_RE) names no such subject, so the bare noun phrase
was no question either. Both now name "top processes"; a how-to, an act or a
statement about them is still not a state question.
"""

from __future__ import annotations

import unittest

import pytest

from intergen import router
from intergen.tests.routing_suite import harness
from intergen.tests.test_router_direct_answer import _da_router

ASKED = ("what are the top processes?",  # the round's corpus, key 2936 asked plainly
         "top processes?",  # 2936
         "top processes")  # 2949
NOT_ASKED = ("how do i see the top processes?",
             "kill the top processes",
             "the top processes are fine, thanks.")


def _guard_reads(text: str) -> bool:
    r = _da_router()
    return (router.ConversationRouter._looks_like_state_question(r, text.lower())
            and bool(router._reading_stage_question(text)))


class TheTopProcessesAreAStateQuestionTests(unittest.TestCase):

    def test_each_form_is_a_direct_state_question(self) -> None:
        for text in ASKED:
            with self.subTest(text=text):
                self.assertTrue(_guard_reads(text))

    def test_a_how_to_an_act_or_a_statement_is_not(self) -> None:
        for text in NOT_ASKED:
            with self.subTest(text=text):
                self.assertFalse(_guard_reads(text))


@pytest.fixture(scope="module", params=harness.FLOORS)
def walked(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset())
    try:
        yield made
    finally:
        made.close()


@pytest.mark.parametrize("text", ASKED)
def test_each_form_is_answered_by_the_process_table(walked, text):
    row, _ms = walked.whole(text)
    assert row["source"] == "keyword", row["source"]
    assert ["run_command", {"command": "ps aux"}] in row["dispatched"], row["dispatched"]


if __name__ == "__main__":
    unittest.main()
