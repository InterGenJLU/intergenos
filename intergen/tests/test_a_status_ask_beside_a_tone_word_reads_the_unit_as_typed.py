# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A status ask beside a tone word reads the unit the person typed.

The keyword stage reads a status question asked with an urgency or tone word
by its plain form, the closed list set aside ("is nginx even running?" read as
"is nginx running?"). The service tool takes the unit as the person typed it,
and its re-read looked for the plain form as one run of the typed words: a
set-aside word inside or beside it breaks every run, so the unit was refused
as not found in what was typed, though it was typed exactly. The plain form is
now cut from the typed text with the same closed list set aside, every other
word as the person typed it, and the unit read is the unit typed.

Built as the urgency cells build the router (dispatch locked, no embedding
server, the service manager's answer and the tool's dispatch stood in, every
way out of the process refused for the turn).
"""
from __future__ import annotations

import unittest

from intergen.tests.test_a_status_ask_with_an_urgency_word_is_answered_in_code import _Case

# (the ask, the unit typed): each set-aside word stands inside or beside the
# plain form, so no run of the typed words is that form.
BESIDE = (
    ("is NetworkManager even running?", "NetworkManager"),
    ("oh great, is NetworkManager even running? wonderful", "NetworkManager"),
    ("ugh, what the hell is the status of cups again?", "cups"),
    ("check the stupid bluetooth service immediately", "bluetooth"),
)
# A plain form the typed words hold as one run: read as it was, by the run.
HELD = (
    ("CRITICAL: is NetworkManager running?", "NetworkManager"),
    ("production is DOWN, is sshd running?", "sshd"),
)


class TheUnitBesideAToneWordIsReadAsTyped(_Case):
    def test_the_unit_beside_a_set_aside_word(self):
        for form, unit in BESIDE:
            with self.subTest(form=form):
                self.assertAnsweredFromTheUnitRead(form, unit)

    def test_a_plain_form_the_typed_words_hold(self):
        for form, unit in HELD:
            with self.subTest(form=form):
                self.assertAnsweredFromTheUnitRead(form, unit)


if __name__ == "__main__":
    unittest.main()
