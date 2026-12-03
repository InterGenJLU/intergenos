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
read (router._READER_DOES_NOT_READ), and the stopped reply reads the fans, the
wifi and bluetooth with the map's readers (reader:fans, reader:wifi,
reader:bluetooth), save for a question the same table holds: which wifi
networks are around, or which bluetooth devices are near, keeps its reply that
this machine does not read them. Each cell is the whole exchange through
route() on both floors, the default route present, on a fixed machine
(fixed_machine.FixedMachine) that has the device and on one that has not.
"""
from __future__ import annotations

import unittest

from intergen.tests.fixed_machine import BLUETOOTH, FAN, WIFI, FixedMachine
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
# The wifi and bluetooth: the questions the locked floor's entry answers from
# the map's reader (its own question forms, each word the map names), and the
# one of each subject that asks for a thing its reader does not read.
WIFIS = tuple(q for w in ("wifi", "wi-fi", "wireless") for q in (
    f"is there a {w}?", f"is my {w} connected?", f"what {w} is set up?",
    f"what {w} does this machine use?", f"what is my {w}?"))
BLUETOOTHS = ("is there a bluetooth?", "is my bluetooth on?", "what bluetooth is set up?",
              "what bluetooth does this machine use?", "what is my bluetooth?",
              "is bluetooth on?")
WIFI_DRAFT = "There are three wifi networks around you: HomeNet, Guest and Office."
WIFI_READ = ("wlan0: kind interface, operstate up\n"
             "phy0: kind radio, soft blocked no, hard blocked no, blocked no")
BLUETOOTH_READ = ("hci0: kind controller\n"
                  "hci0: kind radio, soft blocked no, hard blocked no, blocked no")
WIFI_NOT_READ = (f"You asked about the wifi networks. {UNREAD} In a terminal, this command "
                 "shows them: `nmcli device wifi list`")
# (the subject, its device, the model's draft, the map's word for each question,
# what the reader reads on the machine with the device, the questions its
# reader answers, the question it does not, and what that question gets)
SUBJECTS = (
    ("wifi", WIFI, WIFI_DRAFT, lambda q: next(w for w in ("wi-fi", "wireless", "wifi") if w in q),
     WIFI_READ, WIFIS, "which wifi networks are around here", WIFI_NOT_READ),
    ("bluetooth", BLUETOOTH, PAIRED_DRAFT, lambda q: "bluetooth", BLUETOOTH_READ, BLUETOOTHS,
     "what bluetooth devices are near me", PAIRED_NOT_READ),
)
ASKED_AS = "You asked: \u201c{q}\u201d."
SUBJECT_CARD = ('You asked: "{q}". I have no reading of {word} on this machine, and I '
                "haven't guessed at one. You can check it yourself in Settings or in a "
                "terminal.")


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


class TheWifiAndBluetoothThisMachineReadsAreSaid(unittest.TestCase):

    def test_on_a_machine_with_the_device_both_floors_say_its_reading(self):
        for subject, part, draft, _word, read, questions, _beside, _gets_beside in SUBJECTS:
            for question in questions:
                for locked in (True, False):
                    with self.subTest(subject=subject, question=question,
                                      floor="locked" if locked else "native"):
                        with FixedMachine(part):
                            text = _gets(question, draft, locked=locked)
                        # The native floor's stopped reply reads the subject the
                        # draft named: the question as asked, then the reading.
                        self.assertEqual(text, read if locked else
                                         f"{ASKED_AS.format(q=question.rstrip('?'))}\n\n{read}")
                        self.assertNotIn("I can't read", text)

    def test_on_a_machine_without_it_nothing_is_said_read(self):
        for subject, _part, draft, word, _read, questions, _beside, _gets_beside in SUBJECTS:
            ack = "The wifi networks" if subject == "wifi" else "The bluetooth devices"
            command = "nmcli device wifi list" if subject == "wifi" else "bluetoothctl devices"
            for question in questions:
                for locked in (True, False):
                    with self.subTest(subject=subject, question=question,
                                      floor="locked" if locked else "native"):
                        with FixedMachine():
                            text = _gets(question, draft, locked=locked)
                        asked = question.rstrip("?")
                        self.assertEqual(text, SUBJECT_CARD.format(q=asked, word=word(question))
                                         if locked else
                                         f"{ASKED_AS.format(q=asked)}\n\n{ack}: {UNREAD} In a "
                                         f"terminal, this command shows them: `{command}`")

    def test_a_thing_the_reader_does_not_read_is_never_given_its_reading(self):
        for subject, part, draft, _word, read, _questions, beside, gets in SUBJECTS:
            for machine, parts in (("the device", (part,)), ("none", ())):
                for locked in (True, False):
                    with self.subTest(subject=subject, machine=machine,
                                      floor="locked" if locked else "native"):
                        with FixedMachine(*parts):
                            text = _gets(beside, draft, locked=locked)
                        self.assertEqual(text, gets)
                        self.assertNotIn(read.split(":", 1)[0], text)


if __name__ == "__main__":
    unittest.main()
