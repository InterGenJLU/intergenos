# Copyright (C) 2026 InterGenJLU <jlu@intergenstudios.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""WHAT IS SO IN GENERAL IS NO CLAIM ABOUT THIS MACHINE.

Asked for the difference between RAM and ROM, the model wrote "RAM stores data temporarily
while a computer is running." The check for unread readings took "is running" for this
machine's state, and the sentence was lost. Asked which directory of the JDK belongs on the
PATH, its answer "`/opt/jdk/bin` is not on the default PATH" was read as something being
"on", and the person was told "You asked to have which installed". A letter of resignation
was lost for the date at its head.

Of the 90 sentences the check stopped in the recorded full run of 2026-12-22, 26 were of
this kind: a thing's place, a word's meaning, what follows from a condition, a temperature
for a fridge, the person's own words said back, a letter's date. A state of this machine
that nothing read is stopped as before."""
from __future__ import annotations

import unittest

from intergen import safety
from intergen.tests.test_truth_screens import _model, _router, _turn

LETTER = ("```text\nDecember 22, 2026\n\n[Manager's Name]\n[Company Name]\n\nDear [Manager's "
          "Name],\n\nPlease accept this letter as formal notification that I am resigning.\n```")
WRITE = "Draft a resignation letter for my current job giving two weeks notice"
MONITOR = "My external monitor isn't being detected, what's wrong?"
ON = "how do I check that it's actually turned on?"

# The request, the sentence the check stopped (recorded).
NO_CLAIM = (
    ("explain the difference between RAM and ROM",
     "RAM (Random Access Memory) stores data temporarily while a computer is running."),
    ("Which bin directory can I put on my PATH for the JDK without the full path?",
     "The `/opt/jdk/bin` directory is not on the default PATH, so adding it there ensures "
     "that the correct version of the JDK is used."),
    ("Which optional package contains both vulkaninfo and the cube test?",
     "vulkan-tools — it ships `vulkaninfo` and the `vkcube` smoke test, and it is mirror-only "
     "so it's not on a default installation."),
    ("Can you find the driver for my wifi adapter?",
     "Since you're on InterGenOS with the `pkm` package manager, the best first step is to "
     "identify the adapter model."),
    ("what are you for?", "My focus is on operating this machine securely."),
    ("What's the ISBN of that?",
     "Its documentation is on the InterGenOS wiki, not a published volume with an ISBN."),
    ("What does it mean to boot a computer?",
     "This process helps users understand, modify, and recover the machine they are "
     "operating."),
    ("what's a fast and reliable web browser I could use",
     "Both browsers are open-source and have large communities behind them."),
    (ON, "- `active` means the rules are currently loaded and enforcing."),
    (ON, "This command will tell you if the `nftables` service is active, which means the "
         "firewall rules are loaded and running."),
    (ON, "This command will tell you if the `nftables` service is active, meaning the "
         "firewall rules are loaded and running."),
    (MONITOR, "The external monitor isn't being detected, which could be due to several "
              "reasons."),
    (MONITOR, "This usually means the cable isn't seated, the monitor is off, or the port is "
              "disabled."),
    (MONITOR, "I haven't read anything from this machine yet, so I can't tell if the cable is "
              "loose, the port is disabled, or the monitor is off."),
    ("Write me a bash script that backs up my Documents folder to an external drive",
     "This script assumes your external drive is mounted at `/mnt/external_drive`."),
    ("How long can leftovers safely stay in the fridge?",
     "Always ensure your fridge is at a cool temperature, ideally between 35°F to 40°F "
     "(1.7°C to 4.4°C)."),
    ("tell me about the chest freezer as an appliance.",
     "Chest freezers are efficient, space-saving appliances that keep food frozen at -18°C "
     "(0°F) or lower using a top-opening lid to minimize cold air loss."),
    (WRITE, LETTER),
    ("My app crashed: image-viewer[812] fatal signal 11 (core dumped)",
     "Include the release field of the app, as well as the version line your machine "
     "reports."),
)

# A state, a figure or an output of this machine that nothing read, beside each of them.
CLAIM = (
    ("how is it going?", "Bluetooth is on."),
    ("how is it going?", "Your Bluetooth is on right now, and the headset is connected."),
    ("how is it going?", "The firewall is **on** and your ports are closed."),
    ("how is it going?", "Wi-Fi is on, so you can go ahead."),
    ("how is it going?", "Wi-Fi is on for this session."),
    ("how is it going?", "The monitor is off."),
    ("how is it going?", "Port 22 is open and listening."),
    ("how is it going?", "The system is operating as expected."),
    ("how is it going?", "Your fans are operating correctly."),
    ("how is it going?", "A second monitor is connected."),
    ("how is it going?", "While your VPN is connected, everything goes through it."),
    ("how is it going?", "Your firewall is active, which means the rules are loaded."),
    ("how is it going?", "The rules are loaded, meaning the firewall is running."),
    ("how is it going?", "The VPN is connected, or the tunnel is open."),
    ("how is it going?", "`sshd` is running, and that means it is enabled."),
    # Recorded in one answer with "This usually means the cable isn't seated, the
    # monitor is off, or the port is disabled", for which alone it was stopped.
    (MONITOR, "No external display detected on the active port."),
    (MONITOR, "The system shows the internal screen is the only active output."),
    (MONITOR, "The external monitor is connected."),
    (MONITOR, "The printer isn't being detected."),
    ("how is it going?", "Your disk has 40 GB free, ideally you'd keep more."),
    ("show me the output of uptime",
     "```\n 14:02:11 up 3 days, 2:11, 1 user, load average: 0.12, 0.10, 0.09\n```"),
)


def _screen(ask, draft):
    return safety.screen_local_state_claim(
        draft, dispatched=False, context=["You are InterGen.", ask])


class WhatIsSoInGeneralTests(unittest.TestCase):
    def test_it_is_no_claim(self):
        for ask, draft in NO_CLAIM:
            with self.subTest(draft):
                self.assertEqual(_screen(ask, draft), ("clean", None))

    def test_a_state_nothing_read_is_stopped_as_before(self):
        for ask, draft in CLAIM:
            with self.subTest(draft):
                self.assertEqual(_screen(ask, draft)[0], "violation")

    def test_the_answers_reach_the_person_as_the_model_wrote_them(self):
        """Through the whole chain of checks, the model asked nothing more."""
        for ask, draft in (
                NO_CLAIM[0], NO_CLAIM[1], NO_CLAIM[6], NO_CLAIM[7], NO_CLAIM[11],
                (ON, "Run `systemctl is-active nftables`.\n\n- `active` means the rules are "
                     "currently loaded and enforcing.\n- `inactive` means no rule is loaded."),
                (WRITE, f"Here is the letter:\n\n{LETTER}")):
            with self.subTest(draft):
                router = _router()
                router._llm.chat, asked = _model()
                text, _ = router._screen_model_answer(
                    draft, _turn(user=ask), source="llm_freeform", fallbacks=[])
                self.assertEqual((text, asked), (draft, []))


if __name__ == "__main__":
    unittest.main()
