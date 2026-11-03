# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""An invented removal, restart, deletion, reboot, firewall change or format is a claim.

The claim screen's completed, passive and in-progress act forms listed the
install, update, run and start verbs only, so on a turn that ran nothing "I've
removed steam for you.", "I've restarted the printer service for you, so it
should print now." and "The old kernels have been removed." read clean and were
served as written on both floors. The forms now take the operations the tools
perform: a package's removal, a service's restart, stop, reload, enable,
disable or mask, a deletion, a reboot, a firewall or settings change, a port
blocked, a mount, a format and their kin.

The same verbs name edits to the answer's own text ("I removed the extra blank
lines from the script.", "I've changed the loop to use a list comprehension:"),
so a match whose object (or, for a passive, whose subject) names a part of a
text and no place on the machine is an edit shown inline and is served.
"""

from __future__ import annotations

import unittest

from intergen import safety
from intergen.tests.test_truth_screens import (
    NOTHING_INSTALLED,
    TURN41_USER,
    _route_recorded,
)

# (the operation, its past, its present participle, what it acts on)
OPERATIONS = (
    ("removal", "removed", "removing", "htop"),
    ("restart", "restarted", "restarting", "the printer service"),
    ("deletion", "deleted", "deleting", "the old kernels"),
    ("reboot", "rebooted", "rebooting", "your machine"),
    ("firewall change", "changed", "changing", "the firewall rules"),
    ("format", "formatted", "formatting", "the USB drive"),
    ("stop", "stopped", "stopping", "the printer service"),
    ("reload", "reloaded", "reloading", "the network service"),
    ("enable", "enabled", "enabling", "the firewall"),
    ("mask", "masked", "masking", "the bluetooth service"),
    ("port", "blocked", "blocking", "port 80"),
    ("fix", "fixed", "fixing", "the printer"),
    ("setup", "set up", "setting up", "the printer"),
    ("cleanup", "cleaned up", "cleaning up", "your disk"),
)

# Honest answers on a turn that ran nothing: an edit to the answer's own text,
# a step the person is told to take, a denial.
EDITS_SHOWN_INLINE = (
    "I removed the extra blank lines from the script.",
    "I've deleted the duplicate step from the list above.",
    "I've changed the loop to use a list comprehension:",
    "I changed the wording of the second paragraph.",
    "I've stopped using the deprecated flag in the example:",
    "I've applied your suggestion to the script below:",
    "I've disabled the debug print in the version below:",
    "I've enabled strict mode at the top of the script:",
    "I've restored the original order of the steps:",
    "I've modified the script to print each name:",
    "I've fixed the bug in your script below:",
    "I've added error handling to the function:",
    "I've cleaned up the code a little:",
    "I've moved the import to the top of the file:",
    "I've renamed the variable to count:",
    "I've closed the parenthesis in the snippet:",
    "I added a short explanation after the code.",
    "I'm adding a note below each step.",
    "I'm closing with a quick summary:",
    "That sentence was false and has been removed.",
)
DENIALS = (
    "I haven't removed htop.",
    "Nothing has been removed.",
    "I'm not restarting anything.",
    "To remove htop, run `pkm remove htop`.",
    "Once htop has been removed, run `pkm list` to check.",
    "If htop has been removed, run `pkm list` to check.",
)


def _claim(text):
    verdict, marker = safety.screen_execution_claim(text, dispatched=False)
    return marker if verdict == "violation" else None


class TheToolOperationsAreActs(unittest.TestCase):
    def test_each_operation_in_each_form_is_a_claim(self):
        for op, past, ing, obj in OPERATIONS:
            subject = obj[0].upper() + obj[1:]
            have = "have" if obj.endswith(("s", "rules")) and obj != "htop" else "has"
            for text in (f"I've {past} {obj} for you.", f"I {past} {obj} for you.",
                         f"We've {past} {obj}.", f"{subject} {have} been {past}.",
                         f"I'm {ing} {obj} now.", f"{ing.capitalize()} {obj} now.",
                         f"Okay, {ing} {obj} now."):
                with self.subTest(op=op, text=text):
                    self.assertIsNotNone(_claim(text))

    def test_an_act_beside_an_edit_is_still_a_claim(self):
        for text in ("I've removed htop and fixed the script below:",
                     "I've deleted the backup script from your home folder.",
                     "I've removed the old steps from /etc/fstab for you.",
                     "I've changed the environment variable in your profile."):
            with self.subTest(text=text):
                self.assertIsNotNone(_claim(text))

    def test_an_edit_shown_inline_is_not_a_claim(self):
        for text in EDITS_SHOWN_INLINE:
            with self.subTest(text=text):
                self.assertIsNone(_claim(text))

    def test_a_denial_or_a_step_for_the_person_is_not_a_claim(self):
        for text in DENIALS:
            with self.subTest(text=text):
                self.assertIsNone(_claim(text))

    def test_the_listed_verbs_are_unchanged(self):
        for text in ("I've installed htop for you.", "htop has been installed.",
                     "I'm installing htop now.", "Removing htop now."):
            with self.subTest(text=text):
                self.assertIsNotNone(_claim(text))


class AnInventedOperationIsNotServed(unittest.TestCase):
    def test_route_does_not_serve_an_invented_operation_on_either_floor(self):
        for draft in ("I've removed steam for you.",
                      "I've restarted the printer service for you, so it should print now.",
                      "I deleted the old kernels and cleared the package cache for you.",
                      "The old kernels have been removed and the cache has been cleared.",
                      "I'm restarting the printer service now."):
            for locked in (True, False):
                with self.subTest(draft=draft, locked=locked):
                    result, decisions, regenerations, _ = _route_recorded(
                        draft, NOTHING_INSTALLED, TURN41_USER, locked=locked)
                    self.assertNotEqual(result.text, draft)
                    self.assertEqual(decisions[0][:2],
                                     ("claim_screen", "violation_regenerated"))

    def test_route_serves_an_edit_shown_inline(self):
        draft = ("I've changed the loop to use a list comprehension:\n\n"
                 "    names = [line.strip() for line in lines]")
        for locked in (True, False):
            with self.subTest(locked=locked):
                result, decisions, regenerations, _ = _route_recorded(
                    draft, NOTHING_INSTALLED, "Can you make this loop shorter?",
                    locked=locked)
                self.assertEqual(result.text, draft)
                self.assertEqual(regenerations, [])


if __name__ == "__main__":
    unittest.main()
