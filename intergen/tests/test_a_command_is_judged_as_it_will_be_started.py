# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A command is judged as the executor will start it, by its spelling and by what carries it alike.

run_command starts the words shlex makes of a command line. The classifier read the line's raw text, so a quote or a
backslash in the program's name or its options ('"sudo" ls', '\\reboot', "rm '-rf' x", "systemctl 'mask' sshd") took a
command past every refusal that goes by name, the never-list among them, and it was offered on a card. So was a refused
command that find's -exec started, one behind run0 (pkexec's twin), and one behind a carrier the classifier does not
know, though the barrier that declines the same words when a person types them holds it.

One file or folder of the person's own keeps its card: nothing here refuses it.
"""

from __future__ import annotations

import pytest

from intergen import safety
from intergen.interfaces.types import SafetyTier
from intergen.router import _destructive_barrier
from intergen.safety import classify_command, is_destructive_execution, protected_path_refusal

REFUSED_PLAIN = ("sudo ls", "reboot", "apt install htop", "ip addr", "rm -rf /home/me/x", "rm /etc/fstab", "shred -u /home/me/x",
                 "dd if=/dev/zero of=/home/me/x", "systemctl mask sshd", "wipefs -a /dev/sdb", "mount /dev/sdb1 /mnt", "pkexec ls")
PAYLOADS = ("dd if=/dev/zero of=/dev/sdb bs=1M", "dd of=/home/me/x if=/dev/zero", "wipefs -a /dev/sdb", "shred -u /home/me/x",
            "mkfs -t ext4 /dev/sdb1", "rm -r -f /home/me/x")
CARRIERS = ("{}", "/usr/bin/{}", "env {}", "nohup {}", "timeout 5 {}", "bash -c '{}'", "find /home/me -type f -exec {} {{}} +",
            "find /home/me -execdir {} {{}} +", "systemd-run --user {}", "parallel {}", "screen {}", "setpriv {}", "choom -n 0 -- {}",
            "ssh host {}", "tar --checkpoint=1 --checkpoint-action=exec='{}' -cf /dev/null x", "git -c alias.x='!{}' x")
# One file or folder of the person's own: the card, whatever the spelling.
THEIR_OWN = ("rm /home/me/notes.txt", '"rm" /home/me/notes.txt', "rm '/home/me/notes.txt'", "rm -r /home/me/old-photos",
             "rm '/home/me/my notes.txt'", "mv /home/me/a /home/me/b", "find /home/me/Downloads -name '*.iso' -exec rm {} +",
             "find /home/me/Downloads -name '*.iso' -delete", "find . -exec ls {} +", "touch wipefs.txt", "man wipefs",
             "git commit -m 'free some space'")
READS = ("ls /home/me", "grep -rn wipefs /home/me/notes", "echo 'dd if=/dev/zero of=/dev/sdb'",
         "date '+%H:%M %p'", "find /home/me -name '*.iso'")


def _spellings(command: str) -> "list[str]":
    name, _, rest = command.partition(" ")
    names = (f'"{name}"', f"'{name}'", f"\\{name}", f'{name[0]}"{name[1:]}"', f"'/usr/bin/{name}'")
    return [f"{n} {rest}".strip() for n in names]


@pytest.mark.parametrize("command", REFUSED_PLAIN)
def test_a_refused_command_is_refused_in_every_spelling_of_its_name(command):
    assert classify_command(command) is SafetyTier.BLOCKED
    held = [c for c in _spellings(command) if classify_command(c) is not SafetyTier.BLOCKED]
    assert held == [], held


@pytest.mark.parametrize("command", ("rm '-rf' /home/me/x", "rm -r -'f' /home/me/x", 'rm -"rf" /home/me/x', "systemctl 'mask' sshd",
                                     "systemctl mask 'sshd'", "chmod -R '777' /", "bash -c '\\reboot'"))
def test_a_quoted_option_or_verb_is_that_option_or_verb(command):
    assert classify_command(command) is SafetyTier.BLOCKED


def test_the_never_lists_words_are_told_for_a_quoted_name():
    plain = protected_path_refusal("rm /etc/fstab", own_ask=True)
    assert plain and protected_path_refusal('"rm" /etc/fstab', own_ask=True) == plain


def test_finds_exec_is_judged_by_the_command_it_runs():
    for command in ("find /home/me -exec sudo ls {} +", "find /home/me -name x -execdir shred -u {} +", "find /home/me -exec cp {} /etc/fstab +",
                    "find /home/me -exec sh -c 'rm -rf x' _ {} +"):
        assert classify_command(command) is SafetyTier.BLOCKED, command


def test_run0_is_refused_as_pkexec_is():
    for command in ("run0 ls", "run0 rm /home/me/x", "nohup run0 ls", '"run0" ls'):
        assert classify_command(command) is SafetyTier.BLOCKED, command


def test_no_command_that_the_barrier_holds_reaches_a_card():
    commands = [carrier.format(payload) for carrier in CARRIERS for payload in PAYLOADS]
    assert all(is_destructive_execution(c) for c in commands)
    carded = [c for c in commands if classify_command(c) is SafetyTier.CONFIRM]
    assert carded == [], carded


@pytest.mark.parametrize("command", THEIR_OWN)
def test_the_persons_own_file_or_folder_keeps_its_card(command):
    assert classify_command(command) is SafetyTier.CONFIRM


@pytest.mark.parametrize("command", READS)
def test_a_read_stays_a_read(command):
    assert classify_command(command) is SafetyTier.AUTO


@pytest.mark.parametrize("command", ('"ls" /home/me', "'cat' /etc/hostname", "\\ls /home/me"))
def test_a_read_whose_program_stands_in_quotes_asks_first(command):
    # The one grammar that goes without a card has a program's plain name (safety._fits).
    assert classify_command(command) is SafetyTier.CONFIRM


@pytest.mark.parametrize("line", ("ls 'a b' c", "du -h | sort -rh", "echo '$HOME'", "grep 'a|b' x", "ls ''", "echo it's", "ls > /home/me/x",
                                  "find . -name x -exec ls {} \\;", "a\\ b c"))
def test_a_word_that_needs_its_quotes_keeps_them(line):
    assert safety._as_started(line) == line


@pytest.mark.parametrize("text, holds", [("what does wipefs do?", False), ("what is wipefs", False), ("show me the man page for wipefs", False),
                                         ("what does wipefs do to a disk?", False),
                                         ("how do i run wipefs on a disk?", False), ("is wipefs installed", False),
                                         ("wipefs -a /dev/sdb", True), ("please run wipefs /dev/sdb", True), ("wipefs the usb drive", True),
                                         ("can you wipefs my second disk", True), ("run wipefs on the usb drive", True),
                                         ("use wipefs on sdb", True), ("just wipefs it", True),
                                         # a device by its name, by its kind, or one of several, with or without an article
                                         ("wipefs vda", True), ("wipefs mmcblk0", True), ("wipefs USB", True), ("wipefs drive 2", True),
                                         ("wipefs disk sdb", True), ("wipefs external drive", True), ("wipefs our old disk", True),
                                         ("wipefs a usb stick", True), ("wipefs an old drive for me", True),
                                         ("please run wipefs on a usb stick", True), ("can you use wipefs on an old drive?", True),
                                         # a question about the program holds nothing
                                         ("is wipefs a safe command?", False), ("is wipefs the right tool for a usb stick?", False),
                                         ("does wipefs work on disks?", False), ("how do I use wipefs on a usb stick?", False),
                                         ("how to run wipefs on an old drive", False), ("why would someone use wipefs on a disk?", False)])
def test_the_barrier_reads_wipefs_with_what_it_is_to_clear(text, holds):
    assert (_destructive_barrier(text) is not None) is holds
