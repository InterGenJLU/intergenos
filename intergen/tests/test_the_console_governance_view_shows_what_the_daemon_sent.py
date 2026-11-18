# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The console's governance view prints what the daemon sent, read by type.

A governance_report from a server with no governance engine carries no tier,
hash or cooldown fields (web_server._build_governance_report). The console
read the hash state with a default of False, so it printed "Hash: ✗
UNVERIFIED — TAMPER DETECTED", and an absent cooldown count as 0.

Each field is now read by its type: an absent one prints the not-available
state the chat page uses for /tier, in its words, and the alarm is printed
only for a mismatch the daemon states.
"""

from __future__ import annotations

import unittest

from prompt_toolkit.application import create_app_session
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from intergen.console import shell

NOT_AVAILABLE = "not available: no governance engine is running"


def _view(**fields) -> str:
    msg = {"type": "governance_report", "timestamp": "2026-11-18T13:00:00-0600", **fields}
    with create_pipe_input() as inp, create_app_session(input=inp, output=DummyOutput()):
        return shell.ConsoleShell()._format_governance_report(msg)


class TheConsoleGovernanceViewShowsWhatTheDaemonSent(unittest.TestCase):

    def test_no_governance_engine_is_not_an_alarm(self):
        view = _view()
        self.assertNotIn("TAMPER", view)
        self.assertIn(NOT_AVAILABLE, view)

    def test_no_governance_engine_does_not_count_zero_cooldowns(self):
        self.assertNotIn("Active cooldowns: 0", _view())

    def test_control_a_stated_mismatch_is_the_alarm(self):
        view = _view(autonomy_tier=0, autonomy_tier_name="OBSERVE", hash_verified=False,
                     active_cooldowns=0, commandments=[])
        self.assertIn("TAMPER DETECTED", view)
        self.assertIn("Active cooldowns: 0", view)

    def test_control_a_verified_hash_is_verified(self):
        view = _view(autonomy_tier=0, autonomy_tier_name="OBSERVE", hash_verified=True,
                     active_cooldowns=2, commandments=[])
        self.assertIn("VERIFIED", view)
        self.assertNotIn("TAMPER", view)
        self.assertIn("Tier: OBSERVE", view)
        self.assertIn("Active cooldowns: 2", view)


if __name__ == "__main__":
    unittest.main()
