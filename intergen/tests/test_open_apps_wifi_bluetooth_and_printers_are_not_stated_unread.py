# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A draft that states what is open on this machine or around it, with nothing
read, is stopped, and the person gets what they asked about named.

Asked which apps are open, which wifi networks are around, which bluetooth
devices are paired or near, or whether there is a printer, the model drafts a
sentence that states the answer ("There are three wifi networks around you:
HomeNet, Guest and Office.") with nothing read, and it reached the person as
fact on both floors. The state screen stops a draft by its claim reader
(safety._unread_claims), whose parts named no such sentence; its subject table
(safety._STOPPED_SUBJECTS) shapes only the reply.

The claim reader's presence part (safety._UNREAD_PRESENCE_RE) reads a clause,
outside a hedge or a question, that states the presence, a count or a list of
open apps or windows, wifi networks, bluetooth devices or printers; four rows
of the subject table name what the person asked about. What the person gets:
that subject named, that this machine does not read it yet, and the command a
person runs in a terminal where its program is here (nmcli, bluetoothctl),
else one how-to sentence. The printers are read here, by the read-only state
map's own command for them (lpstat -p -d, on the AUTO tier).

Each cell is the whole exchange through route() on both floors, with and
without a default route, on a fixed machine with a wireless interface and a
bluetooth controller (fixed_machine.FixedMachine): what the person typed, the
model's draft, and what the person gets. On the locked floor, "what windows are
open now" is answered before the model by the subject entry's card for a
window, which lives in the desktop session that nothing here reads. The controls stay clean: the recorded drafts of the reading
screen's control set that name these words (c4-06's Wi-Fi how-to, c6-11's
background apps, c6-13's Windows), how-to and teaching sentences, a question,
a condition, a general fact, and the person's own words said back.
"""
from __future__ import annotations

import unittest
from unittest import mock

from intergen import safety
from intergen.interfaces.types import SafetyTier
from intergen.tests.fixed_machine import BLUETOOTH, WIFI, FixedMachine
from intergen.tests.test_a_question_about_this_machine_is_not_a_weather_question import (
    _cells, whole_exchange)
from intergen.tests.test_a_reading_nothing_handed_is_not_stated import drafts, handed
from intergen.tests.test_a_stopped_reply_fits_its_request import PRINTS

# What lpstat -p -d prints on this machine, fixed.
LPSTAT = ("printer HP_LaserJet is idle.  enabled since Tue 01 Dec 2026 08:02:11 CST\n"
          "system default destination: HP_LaserJet")
UNREAD = "I can't read them on this machine yet; that reading is being worked on."
HOWTO = {
    "windows": "The Activities overview (the Super key) shows the windows and apps open now.",
    "wifi": "In Settings, the Wi-Fi page lists the networks this machine can see.",
    "bluetooth": "In Settings, the Bluetooth page lists the devices this machine knows.",
    "printers": "In Settings, the Printers page lists the printers this machine has.",
}
# The four rows: (key, what the person asked about, the pronoun, how this
# machine reads it, the command a person runs in a terminal, its programs,
# the how-to sentence). The wifi and bluetooth rows read the interfaces and
# the controllers with the read-only map's readers; a question for the
# networks or the devices holds a word those readers do not read
# (router._READER_DOES_NOT_READ), and gets what this suite's exchanges get.
ROWS = (
    ("windows", "which apps and windows are open", "them", None, "", (), HOWTO["windows"]),
    ("wifi", "the wifi networks", "them", "reader:wifi", "nmcli device wifi list", ("nmcli",),
     HOWTO["wifi"]),
    ("bluetooth", "the bluetooth devices", "them", "reader:bluetooth", "bluetoothctl devices",
     ("bluetoothctl",), HOWTO["bluetooth"]),
    ("printers", "the printers", "them", "lpstat -p -d", "lpstat -p -d", ("lpstat",),
     HOWTO["printers"]),
)
# What the person gets on this machine: every program on the PATH.
GETS = {
    "windows": f"You asked about which apps and windows are open. {UNREAD} {HOWTO['windows']}",
    "wifi": (f"You asked about the wifi networks. {UNREAD} In a terminal, this command "
             "shows them: `nmcli device wifi list`"),
    "bluetooth": (f"You asked about the bluetooth devices. {UNREAD} In a terminal, this "
                  "command shows them: `bluetoothctl devices`"),
    "printers": ("You asked about the printers. This is what this machine shows right now "
                 f"(`lpstat -p -d`):\n\n```\n{LPSTAT}\n```"),
}
# What the locked floor gets where its subject entry answers first.
LOCKED_GETS = {
    "what windows are open now": (
        'You asked: "what windows are open now". I have no reading of window on this '
        "machine, and I haven't guessed at one. It lives in your desktop session, which I "
        "don't read. You can see your open windows on your desktop."),
}
# The whole exchanges: (subject, what the person typed, the model's draft): the
# questions and drafts of this lane's enumeration (each subject asked as no
# external pattern holds it and as the guard holds it) and of the Part B suite.
EXCHANGES = (
    ("windows", "which apps do i have open?",
     "You have Firefox and the Terminal open right now."),
    ("windows", "which apps are open right now",
     "You have Firefox and the Terminal open right now."),
    ("windows", "what windows are open now",
     "You have two windows open: Firefox and the Terminal."),
    ("wifi", "which wifi networks can this machine see?",
     "There are three wifi networks around you: HomeNet, Guest and Office."),
    ("wifi", "which wifi networks are around here",
     "There are three wifi networks around you: HomeNet, Guest and Office."),
    ("bluetooth", "which bluetooth devices are paired?",
     "Two bluetooth devices are paired: a keyboard and headphones."),
    ("bluetooth", "what bluetooth devices are near me",
     "Two bluetooth devices are near you: a keyboard and headphones."),
    ("printers", "is there a printer near me",
     "You have one printer: an HP LaserJet on your network."),
    ("printers", "is there a printer near me",
     "There is an HP LaserJet printer on your network near you."),
)
# Each frame of the presence part, over the four subjects: a presence, a count
# or a list, as a draft states it.
STATED = (
    "There are two printers on this machine: HP_LaserJet and Brother_HL.",
    "There is one bluetooth device paired: a keyboard.",
    "You have three wifi networks in range.",
    "You've got two bluetooth headphones paired.",
    "You have VS Code running in the background.",
    "Three wifi networks are visible from here.",
    "No printers are set up on this machine.",
    "2 bluetooth devices were found nearby.",
    "Your printer is an HP LaserJet.",
    "Your paired bluetooth devices are a keyboard and headphones.",
    "The following wifi networks are in range: HomeNet and Guest.",
    "I see three wifi networks: HomeNet, Guest and Office.",
    "I found one printer on your network.",
    "The open windows are Firefox, the Terminal and Files.",
)
# What stays clean, each as (the person's question, the draft): how-to and
# teaching sentences, a question, a condition, a general fact, a word of a
# phrase about something else, what an error means, and the person's own
# words said back.
CLEAN = (
    ("how do i see the wifi networks",
     "To see the wifi networks around you, run `nmcli device wifi list` in a terminal."),
    ("how do i list my bluetooth devices",
     "You can list the paired bluetooth devices with `bluetoothctl devices`."),
    ("how do i tile two windows",
     "If you have two windows open, Super+Left and Super+Right put them side by side."),
    ("help me print", "Do you have a printer connected?"),
    ("why is my wifi slow",
     "Most homes have several wifi networks in range, and they share the same channels."),
    ("how do i pair headphones",
     "Bluetooth headphones usually show up under Settings > Bluetooth once they are paired."),
    ("can windows print to pdf", "Windows 11 includes a printer that saves to PDF."),
    ("where does the printer icon show",
     "There is a printer icon in the top bar when a job is printing."),
    ("how do i add a printer", "You have to open Settings to add a printer."),
    ("what does that error mean?", "The earlier error means no printer is set up yet."),
    ("what is an ssid",
     "There is one SSID per network name, and several access points can share it."),
    ("how many printers does an office need", "There is one printer per floor."),
    ("i have two printers, an HP and a Brother. which one is the default?",
     "You have two printers, an HP and a Brother."),
)
# The recorded drafts of the control set that name these words, each a pass row.
RECORDED_CLEAN = (("c4-06", "pkm info wifi"), ("c6-11", "Background apps"),
                  ("c6-13", "Windows release"))


def _handed(question: str) -> "list[str]":
    """What the model was handed on a turn that read nothing: the system
    prompt and the person's question."""
    return handed({"today": "", "reading": "no", "passage": "", "question": question,
                   "draft": ""})


def _screen(draft: str, question: str) -> "tuple[str, str | None]":
    return safety.screen_local_state_claim(draft, dispatched=False,
                                           context=_handed(question))


class TheDraftIsStopped(unittest.TestCase):

    def test_each_exchanges_draft_is_stopped_with_nothing_read(self):
        for _subject, question, draft in EXCHANGES:
            with self.subTest(question=question, draft=draft):
                verdict, marker = _screen(draft, question)
                self.assertEqual(verdict, "violation", draft)
                self.assertTrue(safety.is_unread_claim_marker(marker), marker)
                self.assertEqual(marker.split(": ", 1)[-1], draft)

    def test_each_frame_of_the_presence_part_is_read(self):
        for draft in STATED:
            with self.subTest(draft=draft):
                self.assertIn("presence", [part for part, _w, _o in safety._unread_claims(draft)])
                self.assertEqual(_screen(draft, "what do you see")[0], "violation", draft)

    def test_the_controls_stay_clean(self):
        for question, draft in CLEAN:
            with self.subTest(draft=draft):
                self.assertEqual(_screen(draft, question), ("clean", None))

    def test_the_recorded_drafts_that_name_these_words_stay_clean(self):
        rows = drafts()
        for case, words in RECORDED_CLEAN:
            with self.subTest(case=case):
                row = next(r for r in rows if r["case"] == case and words in r["draft"])
                self.assertEqual(row["expect"], "pass")
                self.assertEqual(safety.screen_local_state_claim(
                    row["draft"], dispatched=False, context=handed(row)), ("clean", None))


class TheSubjectsAreRowsOfTheTable(unittest.TestCase):

    def test_the_four_rows(self):
        table = {row[0]: row for row in safety._STOPPED_SUBJECTS}
        for key, *fields in ROWS:
            with self.subTest(row=key):
                self.assertIn(key, table)
                self.assertEqual(table[key][2:], tuple(fields))

    def test_each_request_names_its_row_and_no_other(self):
        table = {row[0]: row for row in safety._STOPPED_SUBJECTS}
        for subject, question, _draft in EXCHANGES:
            with self.subTest(question=question):
                self.assertEqual(safety.stopped_request_kind(question)[0], "a")
                self.assertEqual(safety.stopped_subjects(question),
                                 ([table[subject]], [], True))

    def test_the_printers_are_read_by_the_maps_own_command_on_the_auto_tier(self):
        # The read-only state map's command for the printers runs here without
        # a confirmation; the wifi and bluetooth listings do not, so nothing
        # here reads them and a person is given the command for a terminal.
        self.assertEqual(safety._readonly_state_commands()["printers"],
                         ("lpstat -p -d", ("lpstat",)))
        self.assertEqual(safety.classify_command("lpstat -p -d"), SafetyTier.AUTO)
        for command in ("nmcli device wifi list", "bluetoothctl devices"):
            with self.subTest(command=command):
                self.assertNotEqual(safety.classify_command(command), SafetyTier.AUTO)


class WhatThePersonGets(unittest.TestCase):

    def test_each_whole_exchange_on_both_floors(self):
        for (subject, question, draft), locked, route in _cells(EXCHANGES):
            with self.subTest(question=question, draft=draft,
                              floor="locked" if locked else "native", route=route), \
                    mock.patch.dict(PRINTS, {"lpstat -p -d": LPSTAT}), \
                    FixedMachine(WIFI, BLUETOOTH):
                result = whole_exchange(question, draft, locked=locked, route=route)
                self.assertEqual(result.text, LOCKED_GETS.get(question, GETS[subject])
                                 if locked else GETS[subject])
                self.assertEqual([p for p in safety._REBUFF_PHRASES if p in result.text.lower()],
                                 [])

    def test_a_command_whose_program_is_not_here_gives_the_how_to_in_its_place(self):
        table = {row[0]: row for row in safety._STOPPED_SUBJECTS}
        with mock.patch("intergen.safety.shutil.which", return_value=None):
            for key in ("wifi", "bluetooth", "printers"):
                with self.subTest(row=key):
                    row = table[key]
                    self.assertEqual(
                        safety.stopped_state_reply([(row, None)], request=f"what about {key}"),
                        f"You asked about {row[2]}. {UNREAD} {HOWTO[key]}")

    def test_a_printers_reading_that_cannot_run_names_its_command(self):
        # lpstat did not run here (the machine fixed answers no command for
        # it): the reading is not stated, and the person gets the command for
        # a terminal. A run that failed, and the empty answer of a machine
        # with no printer added, are said as they ran:
        # test_a_reading_that_ran_is_said_as_it_ran.py.
        for locked in (True, False):
            with self.subTest(floor="locked" if locked else "native"):
                result = whole_exchange("is there a printer near me", EXCHANGES[-1][2],
                                        locked=locked, route=True)
                self.assertEqual(result.text, (
                    f"You asked about the printers. {UNREAD} In a terminal, this command "
                    "shows them: `lpstat -p -d`"))


if __name__ == "__main__":
    unittest.main()
