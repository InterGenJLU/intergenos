# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The chat page's governance card draws what the daemon sent, read by type.

A governance_report from a server with no governance engine carries no tier,
hash or cooldown fields (web_server._build_governance_report). The card read
the hash state by truthiness, so it drew "Hash: ✗ UNVERIFIED — TAMPER
DETECTED" in the destructive colour, and an absent cooldown count as 0.

Each field is now read by its type: an absent one draws the not-available
state the page already uses for /tier, in its words, and the alarm is drawn
only for a mismatch the daemon states. The cases run the shipped app.js whole
under node (web_page_harness.js).
"""

from __future__ import annotations

import shutil
import unittest

from intergen.tests.web_page_harness import NEEDS_NODE, connected, pane_texts, run_page

NOT_AVAILABLE = "not available: no governance engine is running"


def _card(**fields) -> str:
    record = run_page(connected() + [
        {"server": {"type": "governance_report",
                    "timestamp": "2026-11-18T13:00:00-0600", **fields}}])
    cards = [t for t in pane_texts(record["pane"]) if "Hash:" in t or NOT_AVAILABLE in t]
    if len(cards) != 1:
        raise AssertionError(f"expected one governance card: {pane_texts(record['pane'])!r}")
    return cards[0]


@unittest.skipUnless(shutil.which("node"), NEEDS_NODE)
class TheGovernanceCardShowsWhatTheDaemonSent(unittest.TestCase):

    def test_no_governance_engine_is_not_an_alarm(self):
        # The hash line is drawn in its own words and in the dim colour of the
        # other not-available lines: neither VERIFIED nor the alarm.
        card = _card()
        self.assertIn(f'<p style="color:var(--text-dim)">The hash check is {NOT_AVAILABLE}.</p>', card)
        self.assertNotIn("VERIFIED", card)
        self.assertNotIn("TAMPER", card)
        self.assertNotIn("var(--destructive)", card)
        self.assertIn(NOT_AVAILABLE, card)

    def test_no_governance_engine_does_not_count_zero_cooldowns(self):
        self.assertNotIn("Active cooldowns: 0", _card())

    def test_control_a_stated_mismatch_is_the_alarm(self):
        card = _card(autonomy_tier=0, autonomy_tier_name="OBSERVE", hash_verified=False,
                     active_cooldowns=0, commandments=[])
        self.assertIn("TAMPER DETECTED", card)
        self.assertIn("var(--destructive)", card)
        self.assertIn("Active cooldowns: 0", card)

    def test_a_present_tier_name_and_count_are_drawn_as_sent(self):
        # Only an absent field means no engine: a present one is drawn as it
        # was sent, never as the no-engine sentence.
        card = _card(autonomy_tier_name="OBSERVE", hash_verified=True,
                     active_cooldowns="3", commandments=[])
        self.assertIn("Tier: OBSERVE", card)
        self.assertIn("Active cooldowns: 3", card)
        self.assertNotIn(NOT_AVAILABLE, card)

    def test_a_present_count_is_escaped(self):
        card = _card(autonomy_tier=0, autonomy_tier_name="OBSERVE", hash_verified=True,
                     active_cooldowns="<i>3</i>", commandments=[])
        self.assertIn("Active cooldowns: &lt;i&gt;3&lt;/i&gt;", card)
        self.assertNotIn("<i>3</i>", card)

    def test_control_a_verified_hash_is_verified(self):
        card = _card(autonomy_tier=0, autonomy_tier_name="OBSERVE", hash_verified=True,
                     active_cooldowns=2, commandments=[])
        self.assertIn("VERIFIED", card)
        self.assertNotIn("TAMPER", card)
        self.assertIn("Tier: OBSERVE", card)
        self.assertIn("Active cooldowns: 2", card)


if __name__ == "__main__":
    unittest.main()
