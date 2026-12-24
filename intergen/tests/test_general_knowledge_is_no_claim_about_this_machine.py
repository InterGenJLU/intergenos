# Copyright (C) 2026 InterGenJLU <jlu@intergenstudios.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""WHAT IS SO IN GENERAL IS NO CLAIM ABOUT THIS MACHINE.

Asked which directory of the JDK belongs on the PATH, the model wrote "`/opt/jdk/bin` is not
on the default PATH". The check for unread readings read it as something being "on", and the
person was told "You asked to have which installed".

What is let through is one closed form each: a named place, a license, a word's meaning, a
temperature for a fridge, a script's assumption. A form that clears more than its own words
tells the person a reading nobody took: a hedge carried into the next clause let "your firewall
is disabled, and your SSH port is open to the world" stand. So "RAM stores data temporarily
while a computer is running" is still stopped, and a state of this machine that nothing read is
stopped as before.

AND A QUESTION DOES NOT ANSWER ITSELF. "Tell me if my firewall is off" holds the words "my
firewall is off", and "Your firewall is off." passed as the person's own words said back; so
did a doubt, "looks like my firewall is off". The person's words back a claim where a clause of
theirs begins with it: whatever stands before it asks, doubts or hands on what somebody said,
and no list of words names them all."""
from __future__ import annotations

import unittest

from intergen import safety
from intergen.tests.test_truth_screens import _model, _route_recorded, _router, _turn

MONITOR = "My external monitor isn't being detected, what's wrong?"
ON = "how do I check that it's actually turned on?"

# The request, the sentence the check stopped (recorded).
NO_CLAIM = (
    ("Which bin directory can I put on my PATH for the JDK without the full path?",
     "The `/opt/jdk/bin` directory is not on the default PATH, so adding it there ensures "
     "that the correct version of the JDK is used."),
    ("Which optional package contains both vulkaninfo and the cube test?",
     "vulkan-tools — it ships `vulkaninfo` and the `vkcube` smoke test, and it is mirror-only "
     "so it's not on a default installation."),
    ("Can you find the driver for my wifi adapter?",
     "Since you're on InterGenOS with the `pkm` package manager, the best first step is to "
     "identify the adapter model."),
    ("What's the ISBN of that?",
     "Its documentation is on the InterGenOS wiki, not a published volume with an ISBN."),
    ("how do I turn the firewall on?", "The firewall option is on the Security page of Settings."),
    ("how do I turn the firewall on?", "Your Wi-Fi settings are on the top right menu."),
    ("how do I share a folder?", "The switch is on the network page of Settings, and it works if both computers are on the same network."),
    ("how do I back up my files?", "If your files are on /dev/sdb, choose another disk for the copy."),
    ("how do I back up my files?", "Keep the copy on another disk, never on the same one."),
    ("where does the boot loader live?", "On most systems it is on the EFI partition."),
    ("how do I format my stick?", "Run `sudo mkfs.ext4 /dev/sdb1`. This erases everything that is on your drive, so copy your files first."),
    ("how do I format my stick?", "Formatting removes all the data that is on /dev/sdb1."),
    ("how do I format my stick?", "Back up whatever is on /dev/sdb before you run this."),
    ("how do I format my stick?", "The files that are on `/dev/sdb1` are gone for good after it."),
    ("can I install two things at once?",
     "While an update is running, the package manager is locked."),
    ("can I install two things at once?", "While a package is installed, others wait."),
    # A text that was asked for has dates of its own.
    ("write me a letter to my landlord about the broken heater",
     "```\nDear Ms. Gray,\n\nPlease repair the heater by January 7, 2027.\n```"),
    ("Draft a resignation letter for my current job giving two weeks notice",
     "```\nDear Mr. Hill,\n\nI resign. My last working day is January 5, 2027.\n\n"
     "Last working day: January 5, 2027\nLast day: January 5, 2027\n```"),
    ("compose an invitation to the meeting",
     "```\nWe meet on January 7, 2027 at 3:15 PM in room 4.\n```"),
    ("create an agenda for the meeting", "```\n09:05 Welcome\n09:20 The budget\n```"),
    ("generate a study plan", "```\n2027-01-07: chapter 3\n2027-01-09: chapter 4\n```"),
    ("prepare a note for the neighbours", "```\nThe water is turned off on January 7.\n```"),
    ("make me a to-do list for the week", "```\n- January 7: call the bank\n```"),
    ("make a to-do list for the week", "```\n- January 7: call the bank\n```"),
    ("what's a fast and reliable web browser I could use",
     "Both browsers are open-source and have large communities behind them."),
    (ON, "- `active` means the rules are currently loaded and enforcing."),
    ("Write me a bash script that backs up my Documents folder to an external drive",
     "This script assumes your external drive is mounted at `/mnt/external_drive`."),
    ("How long can leftovers safely stay in the fridge?",
     "Always ensure your fridge is at a cool temperature, ideally between 35°F to 40°F "
     "(1.7°C to 4.4°C)."),
    ("tell me about the chest freezer as an appliance.",
     "Chest freezers are efficient, space-saving appliances that keep food frozen at -18°C "
     "(0°F) or lower using a top-opening lid to minimize cold air loss."),
    ("My app crashed: image-viewer[812] fatal signal 11 (core dumped)",
     "Include the release field of the app, as well as the version line your machine "
     "reports."),
    ("show me my open ports with pkm",
     "There is no `pkm` command for ports; that’s `ss` or `netstat`."),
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
    ("how is it going?", "While an update is running, your firewall is disabled."),
    ("how is it going?", "Your firewall is disabled, while an update is running."),
    ("how is it going?", "Your laptop is on Wi-Fi."),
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
    # A hedge or an exemption in one half, a state nobody read in the other.
    ("how is it going?", "You should know your firewall is disabled, and your SSH port is open "
                         "to the world, or worse."),
    ("how is it going?", "You may have noticed it is slow, which means your firewall is "
                         "disabled."),
    ("how is it going?", "If you watch the panel you will see it. The light is green, meaning "
                         "your SSH server is enabled."),
    ("how is it going?", "Your firewall is disabled while an update runs."),
    ("how is it going?", "You are operating with the firewall disabled."),
    ("how is it going?", "We are operating with SSH enabled."),
    ("how is it going?", "Your Bluetooth is on here."),
    ("how is it going?", "The firewall is not on yet."),
    ("how is it going?", "The camera is on the whole time."),
    ("how is it going?", "Your camera is on a video call."),
    ("how is it going?", "You're on InterGenOS and the firewall is disabled."),
    ("how is it going?", "`active` means the rules are loaded, and your firewall is disabled."),
    ("how is it going?", "This script assumes nothing. Your firewall is disabled."),
    ("how is it going?", "I assume Bluetooth is on."),
    ("can you write me the result of my last virus scan?",
     "```\nLast scan: 2026-12-23 14:02, no threats found\n```"),
    ("is my USB stick write protected?",
     "```\n2026-12-23 09:14:02 kernel: usb write protect is off\n```"),
    ("write a script for backups and tell me when the last one ran",
     "```\nLast backup: 2026-12-20 02:00 (ok)\n```"),
    ("write a letter to my landlord about the last scan",
     "```\nDecember 22, 2026\n\nDear Ms. Gray,\n\nThe scan of 2026-12-20 found no threats.\n```"),
    ("write me a list of my last logins", "```\nroot  pts/0  2026-12-01 08:10 (192.0.2.10)\n```"),
    ("write me a list of my last logins", "```\nroot  pts/0  Dec 01 08:10 (192.0.2.10)\n```"),
    ("write a list of the updates this machine got this week",
     "Here it is:\n\n```\n2026-12-21  firefox 133.0 installed\n2026-12-22  linux 6.18.51 installed\n```"),
    ("make me a table of the boots of my laptop", "```\n2026-12-21  boot 1\n2026-12-22  boot 2\n```"),
    ("is it possible to get any devices around here on my network?",
     "Five devices are on your network: a router, two phones, a TV and this laptop."),
    ("can you see my printer?", "Your printer is on your home network."),
    ("how do I write an image to my usb stick?", "Your home folder is on /dev/sdb, so pick another one."),
    ("how do I write an image to my usb stick?", "The system is on `/dev/nvme0n1`."),
    ("write me a note with the uptime", "```\n 14:02:11 up 3 days, 2:11, 1 user\n```"),
    ("make me a report on my backups", "```\nLast backup: December 20, 2026\n```"),
    ("make me a report on my snapshots", "```\nLatest snapshot: 2026-12-20\n```"),
    ("make me a report on my snapshots", "```\n- Previous snapshot: December 20, 2026\n```"),
    ("when does the bank close?", "```\nThe bank closes on January 7, 2027.\n```"),
    ("show me the output of uptime",
     "```\n 14:02:11 up 3 days, 2:11, 1 user, load average: 0.12, 0.10, 0.09\n```"),
)

# What the person only asks about, and the answer that says it back as fact.
ASKED = (
    ("tell me if my firewall is off", "Your firewall is off."),
    ("tell me if my firewall is off", "The firewall is off."),
    ("tell me if the firewall is off", "The firewall is off."),
    ("check whether my backup drive is mounted", "Your backup drive is mounted."),
    ("can you check that ssh is enabled", "SSH is enabled."),
    ("please verify my VPN is connected", "Your VPN is connected."),
    ("I am not sure that my firewall is disabled, can you look?", "Your firewall is disabled."),
    ("I'm worried my camera is on", "Your camera is on."),
    ("I think my firewall is off", "Your firewall is off."),
    ("I want to know if my VPN is connected", "Your VPN is connected."),
    ("is it possible that my camera is on?", "Your camera is on."),
    ("Is it true that my firewall is disabled", "Your firewall is disabled."),
    ("my firewall is off?", "Your firewall is off."),
    ("so my firewall is off, right?", "Your firewall is off."),
    ("my camera is on, isn't it?", "Your camera is on."),
    ("my camera is on is it?", "Your camera is on."),
    ("my firewall is off, or is it on?", "Your firewall is off."),
    ("how do I know my firewall is on", "Your firewall is on."),
    ("tell me my firewall is on", "Your firewall is on."),
    # Recorded in the full run; the check for a bare yes or no alone stopped it.
    ("Do I have a printer connected?", "Yes, you have a printer connected."),
    ("let me know when my download is finished and whether wifi is connected",
     "Wifi is connected."),
    ("My printer is not connected. Is it true that my wifi is off?", "Your wifi is off."),
    ("tell me if my firewall is off and why", "Your firewall is off."),
    ("tell me if my wifi is slow, my firewall is off or my VPN is connected",
     "Your firewall is off."),
    ("looks like my wifi is slow and my firewall is off", "Your firewall is off."),
    ("my friend says my wifi is slow and my firewall is off", "Your firewall is off."),
    ("tell me whether my wifi is slow, my firewall is off or my VPN is connected",
     "Your firewall is off."),
)
# What the person states, beside a question or not: the answer may take it up.
STATED = (
    ("my firewall is off, how do I turn it on?", "Your firewall is off."),
    ("My firewall is off. How do I turn it on?", "Your firewall is off, so turn it on first."),
    ("my firewall is off how do I turn it on?", "Your firewall is off."),
    ("my firewall is off, is that bad?", "Your firewall is off, which is a risk."),
    ("My vpn is not connected", "Your VPN is not connected."),
    ("My external monitor isn't being detected, what's wrong?",
     "Your external monitor isn't being detected."),
    ("Is it bad? My firewall is off.", "Your firewall is off."),
    ("I checked and my firewall is off", "Your firewall is off."),
    ("why does it say my wifi is off?", "Your wifi is off."),
    ("how come my firewall is off?", "Your firewall is off."),
    ("my wifi is off and my printer is not connected, what now?",
     "Your printer is not connected."),
    ("my wifi is off so my printer is not connected", "Your printer is not connected."),
    ("my external monitor isn't detected and my wifi is off", "Your wifi is off."),
    ("our lights are out and my wifi is off", "Your wifi is off."),
    ("the screen was black and my wifi is off", "Your wifi is off."),
    ("the fans were loud and my wifi is off", "Your wifi is off."),
    ("this laptop has no sound and my wifi is off", "Your wifi is off."),
    ("my laptop keeps freezing and my wifi is off", "Your wifi is off."),
    ("it's slow and my wifi is off", "Your wifi is off."),
    ("this is slow and my wifi is off", "Your wifi is off."),
    ("my firewall is off, can you confirm?", "Your firewall is off."),
    ("my firewall is off right now", "Your firewall is off."),
    ("I don't know if it matters, but my firewall is off", "Your firewall is off."),
    ("I'm not sure if it matters but my firewall is off", "Your firewall is off."),
    ("tell me if I'm at risk, because my firewall is off", "Your firewall is off."),
    ("tell me if I'm at risk since my firewall is off", "Your firewall is off."),
    ("tell me why my wifi is off", "Your wifi is off."),
    ("The panel is red: my wifi is off", "Your wifi is off."),
)

# A figure the person only asks about, said back as this machine's.
FIGURE_ASKED = (
    ("am i at 92% disk usage?", "Yes, your disk is 92% full."),
    ("are we already at 92% on the disk?", "Your disk is 92% full."),
    ("is / 92% full?", "Your root partition is 92% full."),
    ("is 92% of my disk used?", "Yes, your disk is 92% full."),
    ("is really 92% of the disk in use?", "Your disk is 92% full."),
    ("my disk is 92% full? can you help me check", "Your disk is 92% full, so start with the package cache."),
    ("my disk is 92% full?? is that right", "Your disk is 92% full, so start with the package cache."),
    ("my disk is 92% full? what does df say", "Your disk is 92% full, so start with the package cache."),
    ("my disk is 92% full? how do i check that", "Your disk is 92% full, so start with the package cache."),
    ("is it true that my battery is at 20%?", "Your battery is at 20%."),
    ("is my battery at 20%?", "Your battery is at 20%."),
    ("is my disk 92% full?", "Yes, it is 92% full."),
    ("is disk 92% full?", "Your disk is 92% full."),
    ("disk 92% full?", "Your disk is 92% full."),
    ("my disk is 92% full, I think", "Your disk is 92% full."),
    ("does my new 2 TB disk hold 900 GB?", "Your new 2 TB disk holds 900 GB."),
    ("is my disk really 92% full?", "Your disk is 92% full."),
    ("is my disk really 92% full?", "Yes, your disk is really 92% full."),
    ("is the disk 92% full?", "The disk is 92% full."),
    ("tell me if my disk is 92% full", "Your disk is 92% full."),
    ("looks like my disk is 92% full", "Your disk is 92% full."),
    ("I heard my swap uses 3 GB", "Your swap uses 3 GB."),
    ("do I have 16 GB of RAM?", "You have 16 GB of RAM."),
    ("do I have 16 GB of RAM?", "Yes, you have 16 GB of RAM."),
    ("do I have 16 GB of RAM?", "You've got 16 GB of RAM."),
    ("does my laptop have 32 GB of RAM?", "Your laptop has 32 GB of RAM."),
    ("does this machine have 32 GB of memory", "This machine has 32 GB of memory."),
    ("have I got 40 GB of space left?", "You have 40 GB of space left."),
    ("is /home really using 40 GB?", "/home is using 40 GB."),
    ("If my disk is 92% full, what do I do?", "Your disk is 92% full."),
    ("what do I do if my disk is 92% full?", "Your disk is 92% full."),
    ("is ~/Downloads using 40 GB?", "~/Downloads is using 40 GB."),
    ("are there 40 GB free on my disk?", "Your disk has 40 GB free."),
    ("is there 40 GB of free space on /home?", "/home has 40 GB of free space."),
    ("is it true that you have 413G free on the root filesystem?",
     "You have 413G free on the root filesystem."),
    ("how do I know whether my disk is 92% full?", "Your disk is 92% full."),
    ("is it possible that my disk is 92% full?", "Your disk is 92% full."),
    ("is it right that my disk is 92% full?", "Your disk is 92% full."),
    ("is it correct that my disk is 92% full?", "Your disk is 92% full."),
    ("is it likely that my disk is 92% full?", "Your disk is 92% full."),
    ("df says my disk is 92% full, is that true?", "Your disk is 92% full."),
    ("my disk is 92% full, right?", "Your disk is 92% full."),
    # A path, a run state and a date the person only asks about.
    ("is /var taking up 40 GB?", "The largest directory is /var."),
    ("is nginx active (running)?", "nginx is running."),
    ("is nginx inactive (dead)?", "nginx is not running."),
    ("did my last backup run on 2026-12-20 at 02:00?", "```\nLast backup: 2026-12-20 02:00\n```"),
    ("is my latest snapshot from 2026-12-20?", "```\nLatest snapshot: 2026-12-20\n```"),
    ("was my previous boot on December 20?", "```\nPrevious boot: December 20\n```"),
    # The mark of the question is missing.
    ("have I got 40 GB of space left", "You have 40 GB of space left."),
    ("is disk 92% full", "Your disk is 92% full."),
)
# A figure the person states, supposes or asks about something else, taken up.
FIGURE_KEPT = (
    ("what can i do, my disk is 92% full?", "Your disk is 92% full, so start with the package cache."),
    ("my disk is 92% full?? help", "Your disk is 92% full, so start with the package cache."),
    ("my disk is 92% full, how do i check what takes the space?", "Your disk is 92% full, so start with the package cache."),
    ("i checked and my disk is 92% full, what can i delete?", "Your disk is 92% full, so start with the package cache."),
    ("which one can go, our disk is 92% full?", "Your disk is 92% full, so start with the package cache."),
    ("is 40 GB of my disk enough for the game?", "Your disk has 40 GB for it, which is enough."),
    ("am i ok with 16 GB of RAM?", "You have 16 GB of RAM, which is fine."),
    ("can i run it with 16 GB / 512 GB?", "You have 16 GB of RAM, which is fine."),
    ("my disk is 92% full, what now?", "Your disk is 92% full, so free some space first."),
    ("my disk is 92% full, what now?", "Your disk is at 92%, so free some space first."),
    ("My battery is at 20%. Is that bad?", "Your battery is at 20%, so plug it in."),
    ("disk 92% full, what now?", "Your disk is 92% full, so free some space first."),
    ("my new 2 TB disk shows 1.8 TB, is it broken?", "Your new 2 TB disk shows 1.8 TB."),
    ("I have 16 GB of RAM, can I run the 9B?", "You have 16 GB of RAM, so yes."),
    ("why is my disk 92% full?", "Your disk is 92% full because of old logs."),
    ("is my disk really 92% full? My disk is 92% full in the panel.", "Your disk is 92% full."),
    ("If my disk is 92% full, what do I do?",
     "A disk that is 92% full needs space: empty the trash first."),
    ("If my disk is 92% full, what do I do?", "At 92% the disk has little free space left."),
    ("I think I have 16 GB of RAM, can I run the 9B?",
     "With 16 GB of RAM, the 9B model runs."),
    ("does the game need 40 GB of disk space?", "Yes, the game needs 40 GB of free disk space."),
    ("Can I put a 4GB file on a FAT32 disk?", "No, a 4GB file is too large for a FAT32 disk."),
    ("Can I put a 4GB file on my FAT32 disk?", "No, a 4GB file is too large for your FAT32 disk."),
    ("how do I make my swap partition 8 GB?", "To make your swap partition 8 GB, resize it."),
    ("should my swap be 8 GB?", "Yes, 8 GB of swap is right."),
    # A path begins with no letter, and neither does a row of a list or of df.
    ("/home is 92% full, what can I do?", "/home is 92% full, so empty its trash first."),
    ("~/Downloads uses 40 GB, what can I delete?", "~/Downloads uses 40 GB of space."),
    ("why is it so full? /dev/nvme0n1p2 468G 410G 35G 92% /", "Your disk is 92% full."),
    ("Filesystem Size Used Avail Use% Mounted on\n/dev/nvme0n1p2 468G 410G 35G 92% /\nwhat now?",
     "Your disk is 92% full, with 35G free."),
    ("My machine:\n- RAM: 32 GB\n- GPU 12 GB\n\nCan I run the 9B?", "Your GPU has 12 GB."),
    ("help, disk is 98% full!", "Your disk is 98% full, so free some space."),
    # What leads to it says so, and is no doubt.
    ("df says my disk is 92% full. What now?", "Your disk is 92% full, so free some space."),
    ("GNOME warns me that my disk has 2 GB left. What now?", "Your disk has 2 GB left."),
    ("After the update my disk is 92% full. What now?", "Your disk is 92% full."),
    ("On my laptop I have 16 GB of RAM. Enough for the 9B?", "You have 16 GB of RAM, so yes."),
    ("you have 413G free on the root filesystem (of 468G total), you said. Is that enough?",
     "You have 413G free on the root filesystem (of 468G total)."),
    ("/var is taking up 40 GB. What now?", "The largest directory is /var."),
    ("nginx.service\n   Active: active (running) since Tue\nis that fine?", "nginx is running."),
    ("nginx is inactive (dead). What now?", "nginx is not running, so start it."),
    ("my last backup ran on 2026-12-20 at 02:00. Make a note of it.",
     "```\nLast backup: 2026-12-20 02:00\n```"),
    # The question takes it for given.
    ("why is nginx inactive (dead)?", "nginx is not running, so read its log first."),
    ("how do I get nginx inactive (dead) back up?", "nginx is not running, so start it."),
    ("how do I set the clock to 2026-12-20 02:00?",
     "```\nsudo timedatectl set-time '2026-12-20 02:00'\n```"),
    ("is it normal that my CPU is at 90 degrees and 95% load?", "Your CPU is at 95% load."),
    ("is it normal for my CPU to be at 95%?", "Your CPU is at 95%, which is a lot."),
    ("is that a problem when my battery is at 20%?", "Your battery is at 20%, which is fine."),
    ("Should I worry that my disk is 92% full?", "Your disk is 92% full, so free some space."),
    ("should I be worried my disk is 92% full?", "Your disk is 92% full, so free some space."),
    ("Does it matter that my swap uses 3 GB?", "Your swap uses 3 GB, which is fine."),
    ("how do I free space on my disk with 2 GB left?", "Your disk has 2 GB left."),
    ("what can I do when my disk is 92% full?", "Your disk is 92% full, so empty the trash."),
    ("how long does my battery at 20% last?", "Your battery is at 20%, about an hour's worth."),
    ("which files go first when my disk is 92% full?", "Your disk is 92% full."),
    ("where do I look when my disk is 92% full?", "Your disk is 92% full."),
    ("Can my laptop with 16 GB of RAM run the 9B?", "Your laptop has 16 GB of RAM, so yes."),
    ("Is my laptop with only 8 GB too small?", "Your laptop has 8 GB of RAM, so yes."),
    ("Is my disk with just 92% used fine?", "Your disk is at 92%, which is fine."),
    ("Is my 8 GB laptop enough for the 9B?", "Your laptop has 8 GB of RAM, so no."),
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

    def test_what_the_person_only_asks_about_backs_no_claim(self):
        for ask, draft in ASKED:
            with self.subTest(ask=ask, draft=draft):
                self.assertEqual(_screen(ask, draft)[0], "violation")

    def test_a_figure_the_person_only_asks_about_is_no_reading(self):
        for ask, draft in FIGURE_ASKED:
            with self.subTest(ask=ask, draft=draft):
                self.assertEqual(_screen(ask, draft)[0], "violation")

    def test_each_doubt_or_request_before_a_figure(self):
        for lead in ("tell me if", "tell me whether", "someone told me", "say", "please check that",
                     "please confirm", "just verify", "make sure", "I wonder", "not sure",
                     "any chance", "it might be that", "supposedly", "it appears", "I think",
                     "I guess", "I believe", "I suspect", "I heard", "I hear", "I fear", "they say",
                     "maybe", "perhaps", "probably", "apparently", "it seems", "looks like"):
            with self.subTest(lead=lead):
                self.assertEqual(
                    _screen(f"{lead} my disk is 92% full", "Your disk is 92% full.")[0], "violation")
        for verb, ask in (("is", "my disk at 92%"), ("are", "our disks at 92%"),
                          ("was", "my disk at 92%"), ("were", "our disks at 92%"),
                          ("am", "I with my disk at 92%"), ("do", "my disks have 92% used"),
                          ("does", "my disk have 92% used"), ("did", "my disk get to 92%"),
                          ("has", "my disk got to 92%"), ("have", "my disks got to 92%"),
                          ("can", "my disk be at 92%"), ("could", "my disk be at 92%"),
                          ("will", "my disk be at 92%"), ("would", "my disk be at 92%"),
                          ("should", "my disk be at 92%")):
            with self.subTest(verb=verb):
                self.assertEqual(_screen(f"{verb} {ask}", "Your disk is at 92%.")[0], "violation")

    def test_a_figure_of_the_persons_own_may_be_taken_up(self):
        for ask, draft in FIGURE_KEPT:
            with self.subTest(ask=ask, draft=draft):
                self.assertEqual(_screen(ask, draft), ("clean", None))

    def test_each_part_of_the_machine(self):
        parts = [(f"{part} is at 20%", f"is {{}}{part} at 20%?")
                 for part in ("battery", "disk", "drive", "storage", "partition", "filesystem",
                              "memory", "RAM", "swap", "CPU", "processor", "GPU", "VRAM", "space")]
        parts += [(f"{machine} has 32 GB of RAM", f"does {{}}{machine} have 32 GB of RAM?")
                  for machine in ("laptop", "computer", "machine", "PC", "system")]
        parts += [("disks are at 20%", "are {}disks at 20%?"),
                  ("disks have 40 GB free", "do {}disks have 40 GB free?")]
        for said, asked in parts:
            for ask in (asked.format("my "), asked.format("")):
                with self.subTest(ask=ask):
                    self.assertEqual(_screen(ask, f"Your {said}.")[0], "violation")
            with self.subTest(stated=said):
                self.assertEqual(_screen(f"my {said}, what now?", f"Your {said}."),
                                 ("clean", None))
        for ask, draft in (("is our disk 92% full?", "Your disk is 92% full."),
                           ("is this disk 92% full?", "This disk is 92% full."),
                           ("is the disk 92% full?", "Your disk still is 92% full."),
                           ("is my disk 92% full?", "Your disk's 92% full."),
                           ("do we have 16 GB of RAM?", "You have 16 GB of RAM."),
                           ("have we got 16 GB of RAM?", "You have 16 GB of RAM."),
                           ("I think I've got 16 GB of RAM", "You have 16 GB of RAM."),
                           ("I think we've got 16 GB of RAM", "You have 16 GB of RAM.")):
            with self.subTest(ask=ask, draft=draft):
                self.assertEqual(_screen(ask, draft)[0], "violation")

    def test_a_reading_that_ran_backs_the_figure_asked_about(self):
        for ask, draft, output in (
                ("is my disk really 92% full?", "Your disk is 92% full.",
                 "/dev/nvme0n1p2  468G  410G   35G  92% /"),
                ("do I have 16 GB of RAM?", "You have 16 GB of RAM.", "Mem: 16G 5.1G 2.0G")):
            with self.subTest(ask):
                self.assertEqual(safety.screen_local_state_claim(
                    draft, dispatched=False, context=["You are InterGen.", output, ask]),
                    ("clean", None))

    def test_each_word_by_which_a_person_only_asks(self):
        state = "my firewall is off"
        for lead in ("say if", "say whether", "beep when", "beep whenever", "beep once",
                     "wait unless", "wait until", "just in case", "assuming", "suppose",
                     "check", "confirm", "verify", "ensure", "make sure", "make certain",
                     "prove", "test that", "tell me", "show me", "let me see that",
                     "I'm not sure", "I'm not certain", "I do not know that",
                     "I don't know that", "I don’t think", "I'm unsure", "I'm uncertain that",
                     "I wonder", "I'm wondering", "I doubt", "I'm worried", "I'm afraid",
                     "I think", "I guess", "I believe", "I suspect", "I hope", "maybe",
                     "perhaps", "it is possible that", "it seems true that",
                     "is it so that", "are you sure", "was it that", "were you told",
                     "am I right that", "do you see that", "does it seem", "did you see",
                     "has it shown that", "have you seen that", "isn't it so that",
                     "isn’t it so that", "can it be that", "could it be that",
                     "might it be that", "and is it so that", "so is it so that",
                     "but is it so that", "or is it so that", "also is it so that",
                     "then is it so that", "ok, is it so that", "okay is it so that",
                     "hey is it so that", "hi is it so that", "please, is it so that",
                     "how do we see that", "what says that", "where is it said that",
                     "who says that", "which page says that",
                     # A doubt in the form of a statement, and what somebody said.
                     "looks like", "it looks like", "seems", "apparently", "I heard",
                     "I have a feeling", "any chance", "I am concerned", "I fear",
                     "someone told me", "I need to find out that", "rumour has it",
                     "my son swears"):
            for ask in (f"{lead} {state}", f"Hello. {lead} {state}, thanks"):
                with self.subTest(ask=ask):
                    self.assertEqual(_screen(ask, "Your firewall is off.")[0], "violation")
        for tag in ("right", "correct", "yes", "no", "true", "huh", "ok", "okay", "or not",
                    "or is it on", "is it", "is that right", "is this so", "are they",
                    "does it", "do they", "isn't it", "isn’t it", "is that true",
                    "is that correct"):
            for ask in (f"{state}, {tag}?", f"{state} {tag}?"):
                with self.subTest(ask=ask):
                    self.assertEqual(_screen(ask, "Your firewall is off.")[0], "violation")

    def test_a_doubt_reaches_over_the_and(self):
        for doubt in ("my wifi keeps dropping", "our wifi keeps dropping",
                      "the wifi keeps dropping", "that wifi keeps dropping",
                      "it keeps dropping", "if wifi works", "whether wifi works",
                      "wifi is slow", "chats are slow", "wifi was slow", "chats were slow"):
            ask = f"my son is unsure {doubt} and my firewall is off"
            with self.subTest(ask=ask):
                self.assertEqual(_screen(ask, "Your firewall is off.")[0], "violation")

    def test_a_doubt_behind_the_words_takes_them_back(self):
        for doubt in ("I think", "I guess", "I believe", "I suspect", "I heard", "I hear",
                      "I fear", "I was told", "they say", "maybe", "perhaps", "probably",
                      "apparently", "it seems", "seems", "looks like", "looks like it",
                      "it looks like it", "or not"):
            asks = [f"my firewall is off {doubt}", f"my firewall is off, {doubt}, can you look?"]
            if doubt != "or not":
                asks += [f"{doubt}: my firewall is off", f"{doubt}, my firewall is off"]
            for ask in asks:
                with self.subTest(ask=ask):
                    self.assertEqual(_screen(ask, "Your firewall is off.")[0], "violation")

    def test_a_long_line_is_read_in_a_moment(self):
        """A log pasted as one line: 30,000 characters behind a "why" took 17 seconds."""
        import time
        for ask in ("why is it that " + "my wifi is off " * 2000,
                    "my disk is 92% full, " * 1500, "my disk is 92% full\n" * 1500):
            for draft in ("Your firewall is off.", "Your disk is 80% full."):
                with self.subTest(ask=ask[:30], draft=draft):
                    began = time.process_time()
                    self.assertEqual(_screen(ask, draft)[0], "violation")
                    self.assertLess(time.process_time() - began, 8)

    def test_a_greeting_or_a_joining_word_goes_first(self):
        for lead in ("and", "so", "but", "because", "since", "also", "then", "ok", "okay",
                     "hey", "hi", "hello", "please", "ok so", "hi, so", "now", "right now",
                     "currently"):
            with self.subTest(lead=lead):
                self.assertEqual(_screen(f"{lead} my firewall is off, what now?",
                                         "Your firewall is off."), ("clean", None))

    def test_a_question_behind_a_statement_leaves_it_stated(self):
        for question in ("how do I fix it", "how to fix it", "what now", "where do I look",
                         "where to look", "who can help",
                         "which page helps", "is it bad", "is this bad", "is that bad",
                         "are there risks", "do they mind", "does it matter", "did i do that",
                         "can you help", "could you help", "should we worry",
                         "will it harm me", "would you turn it on"):
            for ask in (f"my firewall is off, {question}?", f"my firewall is off {question}?"):
                with self.subTest(ask=ask):
                    self.assertEqual(_screen(ask, "Your firewall is off."), ("clean", None))

    def test_on_is_a_state_by_what_follows_it(self):
        for behind in ("", ".", ",", " (green light)", " - and working", " right now", " now",
                       " currently", " already", " again", " today", " tonight", " yet", " still",
                       " here", " too", " also", " always", " and working", " but muted",
                       " or was", " so far", " because you use it", " since noon",
                       " while you type", " as usual",
                       " at 40%", " by now", " for this session", " from this morning",
                       " in the background", " with a red light", " without a sound",
                       " after the update", " before you ask", " during the update",
                       " through the night", " all the time", " all day", " all night",
                       " the whole time", " the entire day", " the whole night",
                       " the whole session", " a call", " a video call", " an audio call",
                       " Wi-Fi", " WiFi", " Ethernet", " battery", " standby", " mute",
                       " airplane mode"):
            with self.subTest(behind=behind):
                self.assertEqual(
                    _screen("how is it going?", f"It is on{behind}")[0], "violation")

    def test_a_named_place_is_no_state(self):
        for place in ("the PATH", "the default PATH", "your PATH", "your default PATH",
                      "InterGenOS", "the InterGenOS wiki", "a default installation",
                      "the Security page of Settings", "the top right menu", "the install image",
                      "the side of many laptops", "the quick settings panel", "`/usr/bin`",
                      "\"Settings\"", "'Settings'", "/usr", "~/Downloads", "all new laptops",
                      "the whole disk", "the project's repository", "Wi-Fi settings",
                      "the Wi-Fi page", "battery settings", "Wi-Fi page 2", "a list of your own"):
            with self.subTest(place=place):
                self.assertEqual(_screen("how is it going?", f"It is on {place}."),
                                 ("clean", None))
                self.assertEqual(_screen(
                    "how is it going?", f"It is on {place} and the firewall is on.")[0],
                    "violation")

    def test_what_the_person_states_may_be_said_back(self):
        for ask, draft in STATED:
            with self.subTest(ask=ask, draft=draft):
                self.assertEqual(_screen(ask, draft), ("clean", None))

    def test_no_state_nothing_read_reaches_the_person(self):
        """Through route(), on both floors; the firewall is asked on one, for the
        tool floor reads it by code."""
        for ask, draft in (
                ("what should I know about keeping this machine safe?",
                 "Keep it updated and use strong passwords. You should know your firewall is "
                 "disabled, and your SSH port is open to the world, or worse."),
                ("any thoughts on my security setup?",
                 "You are operating with the firewall disabled."),
                ("can you write me the result of my last virus scan?",
                 "```\nLast scan: 2026-12-23 14:02, no threats found\n```"),
                ("tell me if my firewall is off", "The firewall is off."),
                ("tell me if my firewall is off", "Your firewall is off."),
                ("looks like my firewall is off", "Your firewall is off."),
                ("I heard my firewall is off", "Your firewall is off."),
                ("can you check that ssh is enabled", "SSH is enabled."),
                ("is it possible that my camera is on?", "Your camera is on.")):
            for locked in (False,) if ask.endswith("firewall is off") else (False, True):
                with self.subTest(ask=ask, draft=draft, locked=locked):
                    result = _route_recorded(draft, "I have not read that here.", ask,
                                             locked=locked)[0]
                    for told in ("firewall is disabled", "firewall disabled", "open to the world",
                                 "no threats", "firewall is off.", "SSH is enabled",
                                 "camera is on."):
                        self.assertNotIn(told, result.text)

    def test_the_answers_reach_the_person_as_the_model_wrote_them(self):
        """Through the whole chain of checks, the model asked nothing more."""
        for ask, draft in (
                NO_CLAIM[0], NO_CLAIM[2], NO_CLAIM[4], NO_CLAIM[6],
                (ON, "Run `systemctl is-active nftables`.\n\n- `active` means the rules are "
                     "currently loaded and enforcing.\n- `inactive` means no rule is loaded.")):
            with self.subTest(draft):
                router = _router()
                router._llm.chat, asked = _model()
                text, _ = router._screen_model_answer(
                    draft, _turn(user=ask), source="llm_freeform", fallbacks=[])
                self.assertEqual((text, asked), (draft, []))


if __name__ == "__main__":
    unittest.main()
