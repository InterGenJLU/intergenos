# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""One reader answers a subject of this machine on both floors.

The locked floor's subject entry (ConversationRouter._claim_subject_reading)
answers a question about the fans, bluetooth or the wifi before the model, from
the read-only map's reader under intergen/readings; the stopped reply
(safety._STOPPED_SUBJECTS, ConversationRouter._stopped_reading) answers the same
subjects on the native floor and for the locked floor's other wordings. The
two disagreed, and a person was misled either way. On a machine with a
bluetooth controller, "which bluetooth devices are paired?" got the
controller's own reading on the locked floor ("hci0: kind controller"), though
that reader reads no paired device. On a machine with a fan, the stopped reply
said "I can't read them on this machine yet; that reading is being worked on"
of the fans the locked floor read.

The entry now declines a question that asks its reader for a thing it does not
read (router._READER_DOES_NOT_READ), and the stopped reply reads the fans with
the map's reader (reader:fans). Each cell is the whole exchange through route()
on both floors, the default route present, on a fixed machine
(fixed_machine.FixedMachine) that has the device and on one that has not.
"""
from __future__ import annotations

import unittest

from intergen.tests.fixed_machine import BLUETOOTH, FAN, FixedMachine
from intergen.tests.test_a_reading_that_ran_is_said_as_it_ran import _exchange

UNREAD = "I can't read them on this machine yet; that reading is being worked on."
FAN_DRAFT = "Your fans are spinning at 1200 RPM."
FANS = ("is there a fan?", "is my fan running?", "what fan is set up?",
        "what fan does this machine use?", "what is my fan?", "are my fans running?",
        "how fast are my fans spinning?")
# The locked floor's entry answers the fans in its own question forms; "how
# fast" stands in none of them, and the stopped reply answers it there too.
IN_THE_ENTRYS_FORMS = FANS[:6]
FAN_READ = "nct6798: fan1: rpm 1180"
FANS_SAID = f"You asked about the fans. {FAN_READ}"
FANS_NOT_READ = (f"You asked about the fans. {UNREAD} In a terminal, this command shows "
                 "them: `sensors`")
NO_FAN_CARD = ('You asked: "{q}". I have no reading of fan on this machine, and I '
               "haven't guessed at one. You can check it yourself in Settings or in a "
               "terminal.")
PAIRED = "which bluetooth devices are paired?"
PAIRED_DRAFT = "Two bluetooth devices are paired: a keyboard and headphones."
PAIRED_NOT_READ = (f"You asked about the bluetooth devices. {UNREAD} In a terminal, this "
                   "command shows them: `bluetoothctl devices`")


def _gets(question: str, draft: str, *, locked: bool) -> str:
    result, _ran = _exchange(question, draft, {}, locked=locked, route=True)
    return result.text


class TheFansThisMachineReadsAreSaid(unittest.TestCase):

    def test_on_a_machine_with_a_fan_both_floors_say_its_reading(self):
        for question in FANS:
            for locked in (True, False):
                with self.subTest(question=question, floor="locked" if locked else "native"):
                    with FixedMachine(FAN):
                        text = _gets(question, FAN_DRAFT, locked=locked)
                    self.assertEqual(text, FAN_READ if locked and question in IN_THE_ENTRYS_FORMS
                                     else FANS_SAID)
                    self.assertNotIn("I can't read", text)

    def test_on_a_machine_with_no_fan_nothing_is_said_read(self):
        for question in FANS:
            for locked in (True, False):
                with self.subTest(question=question, floor="locked" if locked else "native"):
                    with FixedMachine():
                        text = _gets(question, FAN_DRAFT, locked=locked)
                    self.assertEqual(text, NO_FAN_CARD.format(q=question.rstrip("?"))
                                     if locked and question in IN_THE_ENTRYS_FORMS
                                     else FANS_NOT_READ)


class TheControllerIsNeverGivenAsThePairedDevices(unittest.TestCase):

    def test_which_bluetooth_devices_are_paired_on_both_floors(self):
        for machine, parts in (("a controller", (BLUETOOTH,)), ("none", ())):
            for locked in (True, False):
                with self.subTest(machine=machine, floor="locked" if locked else "native"):
                    with FixedMachine(*parts):
                        text = _gets(PAIRED, PAIRED_DRAFT, locked=locked)
                    self.assertEqual(text, PAIRED_NOT_READ)
                    self.assertNotIn("hci0", text)


if __name__ == "__main__":
    unittest.main()
