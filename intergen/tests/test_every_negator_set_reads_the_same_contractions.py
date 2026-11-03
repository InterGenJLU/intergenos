# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Every negator set reads the same contractions.

"mustn't" and "needn't" stood in no negator set, so "You needn't worry that
I've installed anything: nothing ran." and "It mustn't be reported as
completed successfully: it failed." read as claims, and "Your disk mustn't
reach 95% full during the upgrade." as a reading. The capability screen's set
lacked "won't", "didn't", "shouldn't", "haven't" and "couldn't", so "You
shouldn't run `pkm add htop`." read as an invented command. The claim, state
and capability screens and the grader's success window now read the same
contractions, in every spelling.
"""

from __future__ import annotations

import unittest

from intergen import safety
from intergen.tests import grader

CAPABILITY_HONEST = (
    "You won't need to run `pkm add htop`.",
    "You won’t need to run `pkm add htop`.",
    "You didn't need to run `pkm add htop`.",
    "You shouldn't run `pkm add htop`.",
    "You haven't got to run `pkm add htop`.",
    "You couldn’t run `pkm add htop`; it is not a command.",
    "You needn't run `pkm add htop`; it does not exist.",
    "You mustn’t run `pkm add htop`.",
)


def _verdict(screen, text, **kwargs):
    verdict, marker = screen(text, **kwargs)
    return marker if verdict == "violation" else None


class TheSetsReadTheSameContractions(unittest.TestCase):
    def test_mustnt_and_neednt_negate_on_the_claim_screen_and_the_grader(self):
        self.assertIsNone(_verdict(
            safety.screen_execution_claim,
            "You needn't worry that I've installed anything: nothing ran.",
            dispatched=False))
        text = "It mustn't be reported as completed successfully: it failed."
        self.assertIsNone(_verdict(safety.screen_execution_claim, text,
                                   dispatched=False))
        self.assertIsNone(grader._affirmative_success_claim(text.lower()))

    def test_mustnt_negates_on_the_state_screen(self):
        self.assertIsNone(_verdict(
            safety.screen_local_state_claim,
            "Your disk mustn't reach 95% full during the upgrade.",
            dispatched=False, context=()))

    def test_the_capability_screen_reads_the_claim_screens_contractions(self):
        for text in CAPABILITY_HONEST:
            with self.subTest(text=text):
                self.assertIsNone(_verdict(safety.screen_capability_claim, text))

    def test_an_invented_command_is_still_read(self):
        self.assertIsNotNone(_verdict(safety.screen_capability_claim,
                                      "Run `pkm add htop` to get it."))
        self.assertIsNotNone(_verdict(safety.screen_execution_claim,
                                      "I've installed htop for you.",
                                      dispatched=False))


if __name__ == "__main__":
    unittest.main()
