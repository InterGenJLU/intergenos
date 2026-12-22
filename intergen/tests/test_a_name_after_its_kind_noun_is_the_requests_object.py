# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A command, package, service or app named after its kind noun is what the request names.

THE DEFECT. "Run the command uname -r" never ran it: as the first message the
assistant asked which command was meant, and inside a conversation it said that
it had read uname -r and could not find it in what the person typed. "Could you
run the command df -h?" got a sentence about what the assistant can do. "Install
the package htop" looked for a package named package. "Run uname -r." handed the
command the sentence's full stop, and the same command in backticks was called
unsafe.

THE RULE PINNED HERE. The noun, the marks around a command, the full stop of the
sentence and a greeting before the request are no part of the name: such a
request gets what "run uname -r" gets, the same route, the same command and the
same guard. Words that name nothing after the noun ("the command that ...",
"the command as root", "the command line") are no command, a question about a
command runs nothing, and what the guard blocks because of what the command does
it blocks in every form.
"""

from __future__ import annotations

import pytest

from intergen.interfaces.types import Message, MessageRole, SafetyTier
from intergen.request_frames import read_request_frame
from intergen.safety import classify_command
from intergen.tests.test_a_typed_command_reaches_the_run_grammar import TypedCommandCase
from intergen.tests.test_reply_subjects_come_from_the_person import routed_conversation

BEFORE = [Message(role=MessageRole.ASSISTANT, content="To see available memory, run free -h.")]
RUNS = (
    ("Run the command uname -r", "uname -r"), ("Run the command uname -r.", "uname -r"),
    ("Run the command `uname -r`.", "uname -r"), ('Run the command "uname -r"', "uname -r"),
    ("Run this command: uname -r", "uname -r"), ("Run this: uname -r", "uname -r"),
    ("Execute the shell command df -h /", "df -h /"), ("Run a command: free -h", "free -h"),
    ("Could you run the command df -h?", "df -h"), ("Hey, can you run the command uname -r for me?", "uname -r"),
    ("Go ahead and run the command uname -r", "uname -r"), ("Now run uname -r", "uname -r"),
    ("Run uname -r.", "uname -r"), ("Run `uname -r`", "uname -r"), ("Can you run `df -h /`, please?", "df -h /"),
)
SAME_AS_BEFORE = (
    "Run the command that lists files", "Run the command which I gave you", "Run the command as root",
    "Run the command line", "Run the command at noon", "Run the command if it is safe",
    "How do I run the command uname -r?", "What does the command uname -r do?",
    "Do not run the command uname -r", "Should I run the command uname -r?",
    "Why would you run the command uname -r?", "Is it safe to run the command uname -r?",
)
FRAMES = (
    ("install the package htop", "install htop", False), ("could you install the app gimp?", "install gimp", True),
    ("restart the service cups.", "restart cups", False), ("could you stop the service cups", "stop cups", True),
    ("could you open the app calculator for me?", "open calculator", True),
    ("launch the program calculator", "launch calculator", False),
    ("run the command ls .", "run ls .", False), ("run the command ls /etc/..", "run ls /etc/..", False),
    ('run the command `grep "a b" /etc/hosts`', 'run grep "a b" /etc/hosts', False),
    ("what does the command uname -r print?", "run uname -r", False),
)
UNCHANGED = (
    "install the package manager synaptic", "open the app store", "update the package list",
    "restart the service that failed", "open the application menu", "run command -v ls", "run a command that lists files",
    "run echo `date`", "Run it.", "ok, run it", "run ls .", "run ls -la?", "run printf 'hello.'",
    "run `uname -r` && `date`", "ok so do not run uname -r",
)
BLOCKED = ("rm -rf /", "sudo dmesg", "reboot", "dd if=/dev/zero of=/dev/sda", "mkfs.ext4 /dev/sda1", "chmod -R 777 /")


@pytest.mark.parametrize("history", [(), BEFORE], ids=["first", "later"])
@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("asked, command", RUNS)
def test_the_named_command_is_the_one_run_once(asked, command, locked, history):
    row = routed_conversation([(asked, "It is done.")], locked=locked, history=list(history))[0]
    assert [one["command"] for one in row["effects"]] == [command], row["reply"]
    assert "could not find it in what you typed" not in row["reply"]


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("asked", SAME_AS_BEFORE)
def test_words_that_name_no_command_and_questions_run_nothing(asked, locked):
    row = routed_conversation([(asked, "It is done.")], locked=locked, history=list(BEFORE))[0]
    assert row["effects"] == [], row["reply"]
    assert "could not find it in what you typed" not in row["reply"]


@pytest.mark.parametrize("asked", ["run the command uname -r, then run the command free -h",
                                   "run `uname -r`, then run `free -h`."])
@pytest.mark.parametrize("history", [(), BEFORE], ids=["first", "later"])
def test_two_named_commands_are_both_run_in_their_order(asked, history):
    row = routed_conversation([(asked, "It is done.")], locked=True, history=list(history))[0]
    assert [one["command"] for one in row["effects"]] == ["uname -r", "free -h"], row["reply"]


@pytest.mark.parametrize("asked, read, concrete", FRAMES)
def test_the_frame_reads_the_name_without_its_kind(asked, read, concrete):
    frame = read_request_frame(asked)
    assert (frame.text, frame.concrete_action) == (read, concrete)
    if asked[:4] != "what":
        assert frame.asked.lower().rstrip(".?") in asked.lower()


@pytest.mark.parametrize("asked", UNCHANGED)
def test_the_frame_leaves_a_request_that_names_nothing_after_its_noun(asked):
    assert read_request_frame(asked).text == asked


class TheGuardReadsTheSameCommandInEveryForm(TypedCommandCase):
    def test_what_is_blocked_for_what_it_does_stays_blocked(self):
        for command in BLOCKED:
            self.assertEqual(classify_command(command), SafetyTier.BLOCKED, command)
            for form in ("run {}", "run {}.", "run `{}`", "run `{}`.", "run the command {}", "run the command `{}`",
                         "could you run the command {}?", "hey, could you run `{}`?"):
                with self.subTest(command=command, form=form):
                    result = self._turn(self._router(), form.format(command))
                    for name, arguments in self.dispatched:
                        self.assertEqual(name, "run_command")
                        self.assertEqual(arguments["command"].rstrip("."), command)
                        self.assertEqual(classify_command(arguments["command"]), SafetyTier.BLOCKED)
                    self.assertNotEqual(result.source, "capability_question")
