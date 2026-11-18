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

import os
import unittest
from unittest import mock

from prompt_toolkit.application import create_app_session
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from intergen.console import shell

NOT_AVAILABLE = "not available: no governance engine is running"


def _view(**fields) -> str:
    msg = {"type": "governance_report", "timestamp": "2026-11-18T13:00:00-0600", **fields}
    # The shell's console reads NO_COLOR when it is built: the case holds it
    # unset, so the colour each line is printed in can be read.
    with mock.patch.dict(os.environ), create_pipe_input() as inp, \
            create_app_session(input=inp, output=DummyOutput()):
        os.environ.pop("NO_COLOR", None)
        return shell.ConsoleShell()._format_governance_report(msg)


def _in_colour(text: str, colour: str) -> str:
    """The line as the console's truecolor capture prints it in that colour."""
    red, green, blue = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    return f"\x1b[38;2;{red};{green};{blue}m{text}\x1b[0m"


class TheConsoleGovernanceViewShowsWhatTheDaemonSent(unittest.TestCase):

    def test_no_governance_engine_is_not_an_alarm(self):
        # The hash line is printed in its own words and in the dim colour of
        # the other not-available lines: neither VERIFIED nor the alarm.
        view = _view()
        self.assertIn(_in_colour(f"The hash check is {NOT_AVAILABLE}.", shell.TEXT_DIM), view)
        self.assertNotIn("VERIFIED", view)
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
