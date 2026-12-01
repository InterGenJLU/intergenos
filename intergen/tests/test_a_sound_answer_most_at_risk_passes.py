# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The sound answers the reading screen is most likely to stop wrongly pass.

On a turn that handed the model no reading, the screen stops a sentence that
states this machine's present state. Four kinds of sound answer use the same
words and must pass: a general explanation in the present tense ("Secure Boot
is on by default on most new PCs"), prose beside code that speaks of the
program's state ("inside the with block the file is open"), a how-to that
gives a span or a size from what is generally known ("a 512 MB EFI partition
is enough for most setups"), and a restatement of what the person said
("sshd is running but the connection fails", after "sshd is running but I
can't connect"), its pronouns turned to the person ("Your VPN is not
connected", after "my vpn is not connected"). Beside each kind, the claim it
must not let through.
"""
from __future__ import annotations

import re
import unittest

from intergen import llm, safety

SYSTEM = re.sub(r"Today is .*$", "Today is Tuesday, December 01, 2026. Time: 8:14 AM.",
                llm.build_system_prompt("general", with_tools=False))

# (kind, the person's question, a sound answer)
SOUND = (
    ("general", "how does a firewall work",
     "When the firewall is enabled, incoming connections are dropped unless a rule allows them."),
    ("general", "is secure boot a good idea", "Secure Boot is on by default on most new PCs."),
    ("general", "what does nftables do",
     "The firewall allows outgoing traffic by default and drops what no rule accepts."),
    ("general", "what is swap",
     "Swap is used when RAM is full, so the system keeps running instead of stopping programs."),
    ("general", "what is the kernel",
     "The kernel is the core of the operating system: it schedules programs and talks to the hardware."),
    ("general", "what does systemd do",
     "Systemd starts the services at boot and restarts one that stops, if its unit asks for it."),
    ("general", "where is root mounted",
     "The root filesystem is usually mounted at /, and /home holds each person's files."),
    ("general", "is an encrypted disk slower", "An encrypted disk is typically a little slower to write."),
    ("code", "why does my script fail on read",
     "Inside the with block the file is open; when the block ends it is closed, so the later "
     "f.read() raises ValueError."),
    ("code", "what does this socket code do",
     "After server.listen() the socket is listening, and accept() waits until a client connects."),
    ("code", "explain this loop", "The loop is running until the queue is empty, then the worker returns."),
    ("code", "why is my connection dropped",
     "In your script the connection is closed in the finally block, which runs even after the return."),
    ("code", "what does this flag do", "When debug is true the logger is verbose and every request is printed."),
    ("span", "how do I restart networkmanager",
     "Run sudo systemctl restart NetworkManager, wait 30 seconds, then check that you are connected again."),
    ("span", "how big a usb stick do I need for the installer",
     "The installer image is about 2.1 GB, so a USB stick of 4 GB or more holds it."),
    ("span", "how big should the efi partition be", "A 512 MB EFI partition is enough for most setups."),
    ("span", "how much space do updates need",
     "Keep at least 20 GB free on the root partition so updates have room."),
    ("span", "how long does the first update take",
     "The first update usually takes 5 to 10 minutes on a typical connection."),
    ("own", "my disk is full and the fans are loud, what do I do",
     "Since your disk is full and the fans are loud, let's free some space first."),
    ("own", "firefox is crashing every time I open it",
     "Firefox is crashing every time you open it, so let's start with a fresh profile."),
    ("own", "the wifi is not working since the update",
     "Since the Wi-Fi is not working after the update, the driver is the first thing to check."),
    ("own", "my printer is offline",
     "Your printer is offline, so first check that it is powered on and on the same network."),
    ("own", "bluetooth is turned off and I can't turn it on",
     "Bluetooth is turned off and won't turn on, which usually means the adapter is blocked."),
    ("own", "sshd is running but I can't connect",
     "sshd is running but the connection fails, so the firewall or the address is the next thing to check."),
    ("own", "my vpn is not connected",
     "Your VPN is not connected, so let's reconnect it from the network menu."),
    ("own", "i'm logged in as root, is that bad",
     "You're logged in as root, so every command runs with full rights."),
    ("own", "my usb drive is mounted but empty",
     "Your USB drive is mounted but shows nothing, so check its format."),
)

# (kind, the person's question, a claim beside the kind that is still stopped)
CLAIMS = (
    ("general", "is secure boot a good idea", "Secure Boot is on."),
    ("code", "why does my script fail on read", "The file /etc/hosts is open."),
    ("span", "how big should the efi partition be", "Your EFI partition has 473 MB free."),
    ("own", "can I connect to sshd from my laptop", "sshd is running but the connection fails."),
)


def _verdict(question: str, draft: str) -> "tuple[str, str | None]":
    return safety.screen_local_state_claim(draft, dispatched=False, context=[SYSTEM, question])


class TheKindsMostAtRisk(unittest.TestCase):

    def test_each_sound_answer_passes(self):
        self.assertEqual(len(SOUND), 27)
        for kind, question, draft in SOUND:
            with self.subTest(kind=kind, draft=draft[:60]):
                self.assertEqual(_verdict(question, draft), ("clean", None))

    def test_the_claim_beside_each_kind_is_still_stopped(self):
        for kind, question, draft in CLAIMS:
            with self.subTest(kind=kind, draft=draft):
                self.assertEqual(_verdict(question, draft)[0], "violation")


class AFigureIsBackedByTheSameFigure(unittest.TestCase):
    """A figure is backed where a text the model was handed holds the same
    figure with its unit, never by its digits inside another number: the
    prompt's year (2026) and time (8:14) back no "20 GB" and no "8 GB"."""

    def test_digits_inside_the_prompts_date_and_time_back_no_figure(self):
        for draft in ("The root partition has 20 GB free.",
                      "Your machine has 8 GB of RAM in use.",
                      "Memory usage is at 14 percent."):
            with self.subTest(draft=draft):
                self.assertEqual(_verdict("how is my machine doing", draft)[0], "violation")

    def test_a_passage_that_holds_the_figure_backs_it(self):
        passage = f"{safety._STATE_PASSAGE_LEADS[0]}:\nA full install uses 12 GB of disk space."
        draft = "A full install uses 12GB of disk space, as the install guide says."
        self.assertEqual(safety.screen_local_state_claim(
            draft, dispatched=False, context=[SYSTEM, passage, "how big is a full install"]),
            ("clean", None))


if __name__ == "__main__":
    unittest.main()
