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
reader:bluetooth), only for a question that asks what the reader reads
(router._reader_answers): which wifi networks are around, a network's name,
its speed or who is on it, or which bluetooth devices are near, keeps its reply
that this machine does not read them, and its command. Each cell is the whole
exchange through
route() on both floors, the default route present, on a fixed machine
(fixed_machine.FixedMachine) that has the device and on one that has not.
"""
from __future__ import annotations

import unittest
from unittest import mock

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


HAVE = {"wifi": "Do I have a wifi card in this machine?", "bluetooth": "Do I have bluetooth on this machine?"}
HAVE_MORE = {"wifi": ("does this laptop have wifi?",), "bluetooth": ("do we have a bluetooth adapter here?",)}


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

    def test_on_a_machine_without_it_the_person_is_told_there_is_none(self):
        """The reader read the whole list and found none: that is the answer, not that there is no reading."""
        for subject, _part, draft, _word, _read, questions, _beside, _gets_beside in SUBJECTS:
            none = ("The system finds no " + ("Wi-Fi" if subject == "wifi" else "Bluetooth")
                    + " adapter on this machine.")
            for question in questions + (HAVE[subject],):
                for locked in (True, False):
                    with self.subTest(subject=subject, question=question,
                                      floor="locked" if locked else "native"):
                        with FixedMachine():
                            text = _gets(question, draft, locked=locked)
                        asked = question.rstrip("?")
                        self.assertEqual(text, none if locked else
                                         f"{ASKED_AS.format(q=asked)}\n\n{none}")

    def test_whether_the_machine_has_one_is_answered_in_words_first(self):
        for subject, part, draft, _word, read, _questions, _beside, _gets_beside in SUBJECTS:
            adapter = "Wi-Fi adapter" if subject == "wifi" else "Bluetooth adapter"
            for question in (HAVE[subject],) + HAVE_MORE[subject]:
                with self.subTest(subject=subject, question=question), FixedMachine(part):
                    text = _gets(question, draft, locked=True)
                    lead, _, rest = text.partition("\n")
                    self.assertRegex(lead, rf"^The system finds a {adapter} on this machine: \w+\.$")
                    self.assertEqual(rest, read)

    def test_a_list_that_could_not_be_read_is_never_told_as_none(self):
        from intergen import router as router_module
        from intergen.readings import bluetooth, wifi
        unread = {"status": "unavailable", "readings": [],
                  "errors": [{"path": "sys/class/net", "error": "permission denied"}]}
        for name, module in (("wifi", wifi), ("bluetooth", bluetooth)):
            with self.subTest(reader=name), mock.patch.object(module, "read", return_value=unread):
                self.assertIsNone(router_module._reader_reading(name, whether=True))

    def test_a_thing_beside_the_adapter_is_no_question_whether_there_is_one(self):
        for question in ("do I have a wifi password?", "do I have bluetooth headphones?",
                         "do I need a wifi card?", "does my neighbour have wifi?"):
            with self.subTest(question=question), FixedMachine(WIFI):
                self.assertNotIn("The system finds", _gets(question, WIFI_DRAFT, locked=True))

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


# Every other ask of a reader row: its name, its speed, who is on it, how to
# change it, the wifi's password and a hotspot. The stopped reply says a reader's
# reading only for a question that asks what the reader reads
# (router._reader_answers); every other question of the subject keeps the row's
# words that it is not read here, and its command, as before the readers were
# its rows. Asked on a machine with a fan, a bluetooth controller and a wireless
# interface, a reading of another thing never stands as the answer: to a person,
# "wlan0" reads as the network's name.
EVERY_PART = (FAN, BLUETOOTH, WIFI)
NAMED_DRAFTS = {"wifi": "Your wifi network is called HomeNet.",
                "bluetooth": "Your bluetooth device is called Desk-PC."}
QUIETER_DRAFT = "Your fans are spinning at 2400 RPM; lower the fan curve in the firmware."
LEFT_OUT = ("The answer I wrote held a remark about this machine that I haven't checked, "
            "so I have left it out.")
COMMANDS = {"wifi": ("The wifi networks", "nmcli device wifi list"),
            "bluetooth": ("The bluetooth devices", "bluetoothctl devices")}
# (the subject, the question, the floors it is asked on): a question the locked
# floor's entry answers before the stopped reply is asked on the native floor.
NOT_ITS_READING = (
    ("wifi", "how fast is my wifi?", (True, False)),
    ("wifi", "what is my wifi speed?", (False,)),
    ("wifi", "who is connected to my wifi?", (True, False)),
    ("wifi", "who is on my wifi?", (True, False)),
    ("bluetooth", "what is my bluetooth called?", (True, False)),
    ("bluetooth", "what is the name of my bluetooth?", (True, False)),
    ("bluetooth", "how fast is my bluetooth?", (False,)),
    ("bluetooth", "who is connected to my bluetooth?", (True, False)),
    ("bluetooth", "who is on my bluetooth?", (True, False)),
)
FANS_NOT_ITS_READING = ("what is my fan called?", "what is the name of my fan?",
                        "what is connected to my fans?")
LOUD = "why are my fans so loud?"
LOUD_SAID = ("You asked: “why are my fans so loud”. I can't read the cause of that on "
             f"this machine yet.\n\n{FAN_READ}\n\nIn a terminal, this command shows the fans: "
             "`sensors`")


class AReadingAnswersOnlyWhatItsReaderReads(unittest.TestCase):

    def test_every_other_ask_of_the_wifi_and_bluetooth_keeps_its_words_and_command(self):
        for subject, question, floors in NOT_ITS_READING:
            ack, command = COMMANDS[subject]
            read = WIFI_READ if subject == "wifi" else BLUETOOTH_READ
            for locked in floors:
                with self.subTest(question=question, floor="locked" if locked else "native"):
                    with FixedMachine(*EVERY_PART):
                        text = _gets(question, NAMED_DRAFTS[subject], locked=locked)
                    self.assertEqual(text, f"{ASKED_AS.format(q=question.rstrip('?'))}\n\n{ack}: "
                                           f"{UNREAD} In a terminal, this command shows them: "
                                           f"`{command}`")
                    self.assertNotIn(read.split(":", 1)[0], text)

    def test_the_name_of_the_wifi_is_the_connection_readers_and_is_never_made_up(self):
        for question in ("what is my wifi called?", "what is the name of my wifi?"):
            for locked in (True, False):
                with self.subTest(question=question, floor="locked" if locked else "native"):
                    with FixedMachine(*EVERY_PART):
                        text = _gets(question, NAMED_DRAFTS["wifi"], locked=locked)
                    self.assertNotIn("HomeNet", text)
                    self.assertNotIn(WIFI_READ.split(":", 1)[0], text)
                    self.assertNotIn(ASKED_AS.format(q=question.rstrip("?")), text)

    def test_the_wifi_password_gets_its_steps_and_not_the_reading(self):
        for locked in (True, False):
            with self.subTest(floor="locked" if locked else "native"):
                with FixedMachine(*EVERY_PART):
                    text = _gets("what is my wifi password?", NAMED_DRAFTS["wifi"], locked=locked)
                self.assertTrue(text.startswith("Open **Settings → Wi-Fi**"), text)
                self.assertNotIn(WIFI_READ.split(":", 1)[0], text)
                self.assertNotIn("HomeNet", text)

    def test_a_hotspot_is_no_wifi_reading(self):
        for locked in (True, False):
            with self.subTest(floor="locked" if locked else "native"):
                with FixedMachine(*EVERY_PART):
                    text = _gets("is there a wifi hotspot?", NAMED_DRAFTS["wifi"], locked=locked)
                self.assertEqual(text, WIFI_NOT_READ)

    def test_every_other_ask_of_the_fans_keeps_its_words_and_command(self):
        for question in FANS_NOT_ITS_READING:
            for locked in (True, False):
                with self.subTest(question=question, floor="locked" if locked else "native"):
                    with FixedMachine(*EVERY_PART):
                        text = _gets(question, FAN_DRAFT, locked=locked)
                    self.assertEqual(text, FANS_NOT_READ)
        for locked in (True, False):
            with self.subTest(question="can I make my fans quieter?",
                              floor="locked" if locked else "native"):
                with FixedMachine(*EVERY_PART):
                    text = _gets("can I make my fans quieter?", QUIETER_DRAFT, locked=locked)
                self.assertEqual(text, f"You asked about the fans. {LEFT_OUT}\n\nThe fans: {UNREAD} "
                                       "In a terminal, this command shows them: `sensors`")

    def test_a_question_for_what_the_reader_reads_keeps_its_reading(self):
        for locked in (True, False):
            floor = "locked" if locked else "native"
            with FixedMachine(*EVERY_PART):
                fast = _gets("how fast are my fans?", FAN_DRAFT, locked=locked)
                loud = _gets(LOUD, FAN_DRAFT, locked=locked)
                wifi = _gets("what is my wifi status?", NAMED_DRAFTS["wifi"], locked=locked)
                bluetooth = _gets("what is my bluetooth status?", NAMED_DRAFTS["bluetooth"],
                                  locked=locked)
            with self.subTest(floor=floor):
                self.assertEqual(fast, FANS_SAID)
                # A question for a cause gets the fans' speeds beside the words
                # that the cause is not read, and the command.
                self.assertEqual(loud, LOUD_SAID)
                self.assertEqual(wifi, WIFI_READ if locked else
                                 f"{ASKED_AS.format(q='what is my wifi status')}\n\n{WIFI_READ}")
                self.assertEqual(bluetooth, BLUETOOTH_READ if locked else
                                 f"{ASKED_AS.format(q='what is my bluetooth status')}\n\n"
                                 f"{BLUETOOTH_READ}")


if __name__ == "__main__":
    unittest.main()
