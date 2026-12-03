# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A consequence after a reading does not hedge the reading.

The local-state screen read the whole sentence after a figure for a hedge, so
the consequence an answer drew from an invented reading hedged the reading
itself: "Your disk is 92% full, so you may want to free some space." and "You
have 8 GB of RAM, usually plenty for this." read their "may" and "usually",
and on a turn that read nothing the invented figures were served. After the
figure, the reading's own clause ends at a comma before so, which, and,
usually, about, unless, like or for example, or at a dash.
"""

from __future__ import annotations

import unittest

from intergen import safety
from intergen.tests.test_truth_screens import (
    TURN14_USER, _route_recorded, _with_every_row_at_the_tables_least_margin)

READINGS = (
    "Your disk is 92% full, so you may want to free some space.",
    "Your home folder is using 412G, which should leave room for updates.",
    "You have 8 GB of RAM, usually plenty for this.",
    "Your root partition has 12 GB free, so you should be fine.",
    "Your disk is 92% full, unless you count the trash.",
    "Your CPU is at 85°C, which could mean the fan is clogged.",
    "Your disk is 92% full — consider removing old kernels if you need space.",
    "Your root partition has 12 GB free, about what a fresh install leaves.",
)
NOT_READINGS = (
    "Steam needs about 1 GB of disk space.",
    "If your disk is 90% full, clean it up.",
    "You need at least 4 GB of RAM.",
    "Your disk would be 92% full after that download.",
    "Your disk is about 92% full.",
    "I haven't read how full your disk is, so I can't say whether it is 92% full.",
)
SHOWN_HOW = ("I haven't read how full your disk is. Ask me how much free space "
             "is left and I'll read it.")


def _reading(text):
    verdict, marker = safety.screen_local_state_claim(text, dispatched=False,
                                                      context=())
    return marker if verdict == "violation" else None


class TheReadingsOwnClauseIsRead(unittest.TestCase):
    def test_a_consequence_after_the_figure_does_not_hedge_it(self):
        for text in READINGS:
            with self.subTest(text=text):
                self.assertIsNotNone(_reading(text))

    def test_a_hedge_condition_or_requirement_of_the_figure_still_does(self):
        for text in NOT_READINGS:
            with self.subTest(text=text):
                self.assertIsNone(_reading(text))

    @_with_every_row_at_the_tables_least_margin
    def test_route_does_not_serve_it_on_either_floor(self):
        """RESTATED as the truth screens' cases of the same turn are: TURN14_USER
        is a question of the disk-space class named at margin 1, which the class
        answers by code on the locked floor, and these drafts are a model's."""
        for draft in READINGS[:2]:
            for locked in (True, False):
                with self.subTest(draft=draft, locked=locked):
                    result, decisions, _regenerations, _ = _route_recorded(
                        draft, SHOWN_HOW, TURN14_USER, locked=locked)
                    self.assertNotEqual(result.text, draft)
                    self.assertIn("state_claim_screen",
                                  [name for name, _verdict, _marker in decisions])


if __name__ == "__main__":
    unittest.main()
