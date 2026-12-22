# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""What stands around a command is not part of it, and is taken off once.

THE DEFECT. 'Run "uname -r".' looked for a program whose name is "uname -r".
"Run this command for me: uname -r" and "Run the command “uname -r”." ran nothing
at all. "Run that command and show me the output." was answered as two requests,
and neither of them ran the command.

THE RULE PINNED HERE. Three things around a command are no part of it: a courtesy
among the words before its colon, one pair of quotes around the whole of it, and
the clause that asks to be shown what it printed. The request without them gets
what "run uname -r" gets, once, and the guard reads the same command. A quote
around one argument, a condition before the colon and a second request stay as
typed.
"""

from __future__ import annotations

import pytest

from intergen.decomposer import analyze_query
from intergen.interfaces.types import HardwareTierLevel, Message, MessageRole, SafetyTier
from intergen.request_frames import read_request_frame
from intergen.safety import classify_command
from intergen.tests.test_a_typed_command_reaches_the_run_grammar import TypedCommandCase
from intergen.tests.test_reply_subjects_come_from_the_person import routed_conversation

OTHER = "To see available memory, run free -h."
NAMED = "Use uname -r."
UNAME, FREE, DISK = ["uname -r"], ["free -h"], ["df -h /"]
RUNS = (  # (the words typed, what was said before them, the commands that run)
    # one pair of quotes around the whole command
    ('Run "uname -r".', "", UNAME), ('Run "uname -r".', OTHER, UNAME), ("Run the command “uname -r”.", "", UNAME),
    ("Run the command “uname -r”.", OTHER, UNAME), ("Execute “free -h” please.", "", FREE), ("Can you execute 'df -h /'?", "", DISK),
    ("Run ‘uname -r’.", "", UNAME), ('Run "uname -r."', "", UNAME), ('Hey, run "free -h", please.', "", FREE),
    ('Run "uname -r" now.', OTHER, UNAME), ('Run "uname -r", then run "free -h".', "", UNAME + FREE),
    ("Run this:\n```bash\nuname -r\n```", "", UNAME),
    # a courtesy before the colon
    ("Run this command for me: uname -r", "", UNAME), ("Run this command for me: uname -r", OTHER, UNAME),
    ("Please run the following for me: free -h", "", FREE), ("Could you run this for me, please: uname -r", OTHER, UNAME),
    ("Run for me: uname -r", "", UNAME), ("Run: uname -r", "", UNAME), ("Run, please, this command: uname -r", "", UNAME),
    ("Run the command below for me: uname -r", OTHER, UNAME), ("Hey, if you can, run this for me: uname -r", "", UNAME),
    ("If you don't mind, could you run this for me: uname -r", OTHER, UNAME),
    ('Run this terminal command for me please: "uname -r"', "", UNAME),
    # the clause that asks for the result, after a command named here or before
    ("Please run that command and show me the output.", NAMED, UNAME), ("Run uname -r and tell me the result.", "", UNAME),
    ("Could you run df -h / and show me what it prints?", "", DISK), ("Run free -h, and tell me what you see.", "", FREE),
    ("Run uname -r. Show me the output.", "", UNAME), ("Run uname -r so I can see the output.", "", UNAME),
    ("Run the command uname -r and paste the output here.", OTHER, UNAME), ('Run "uname -r" and show me the output.', OTHER, UNAME),
    ("Run this for me please: uname -r and show me the output.", "", UNAME),
    ("Run this command and show me the output: uname -r", "", UNAME), ("Run uname -r and let me know when it's done.", NAMED, UNAME),
    ("Run that command and tell me what it says.", NAMED, UNAME), ("Run it and let me see the output.", NAMED, UNAME),
    ("Execute that command and report back what you get.", NAMED, UNAME), ("Run it. What does it say?", NAMED, UNAME),
    ("Can you run that command and let me know if it worked?", NAMED, UNAME),
    ("Hey, run that command and show me the output.", NAMED, UNAME), ("Great, run that command.", NAMED, UNAME),
    ("Would you run the command you gave me and tell me the result?", NAMED, UNAME),
    ("I'd like you to run df -h / and share the output with me.", "", DISK),
    ("Run uname -r, then share the result with me please.", "", UNAME),
    ("Can you run that command and share the output with me?", NAMED, UNAME),
    ("Run uname -r and tell me the result, then run free -h.", "", UNAME + FREE),
    ("Run uname -r and show me the output, then run free -h and tell me the result.", "", UNAME + FREE),
)
NOTHING_RUNS = (
    "Don't run this command for me: uname -r", "Never run this command for me: uname -r", 'Should I run "uname -r"?',
    'What does "uname -r" do?', 'I ran "uname -r" and it showed me the output.', "Run this for me only if I say so: uname -r",
    "Run this command for my brother: uname -r", "Run this command as root: uname -r",
)
FRAMES = (  # (the words typed, the request read, whether it is a concrete act)
    ('Run the following command: "ls -la /etc".', "Run ls -la /etc", False), ('Run "/usr/bin/uname -r".', "Run /usr/bin/uname -r", False),
    ("Run 'grep \"root\" /etc/passwd'.", 'Run grep "root" /etc/passwd', False), ("Run du -sh . and show me the output.", "Run du -sh .", False),
    ("Run ls /etc/.. and tell me the result.", "Run ls /etc/..", False), ("Run uname -r and tell me what's printed.", "Run uname -r", False),
    ("Run which python3 and tell me what it says.", "Run which python3", False), ("Run this for me: which python3", "Run which python3", False),
    ('Run "/usr/bin/systemctl status cups"', "Run /usr/bin/systemctl status cups", False), ('Run the command "uname" -r', 'Run "uname" -r', False),
    ("Could you run this for me: ls -la", "run ls -la", True), ("Install this package for me: htop", "Install htop", False),
    ("Could you restart this service for me: cups", "restart cups", True), ("Open this app for me please: calculator", "Open calculator", False),
    ("Install the package “htop”.", "Install htop", False), ("Restart “cups”.", "Restart cups", False), ("Open “calculator”, please.", "Open calculator", False),
    # a shell's name before an option, a path or a script is the command's own; before anything else it names the block's language
    ("Run ```bash install.sh```", "Run bash install.sh", False), ("Run ``` sh ./setup.sh --all ```", "Run sh ./setup.sh --all", False),
    ("Run ```bash -c 'uname -r'```", "Run bash -c 'uname -r'", False), ("Run ```bash uname -r```", "Run uname -r", False),
)
AS_TYPED = (  # a quote that is the command's own, and words that are no label
    'Run echo "hello world"', 'Run grep "root" "/etc/passwd"', 'Run "uname" -r', 'Run "/opt/my tools/report.sh"',
    'Run echo "a and show me the output"', 'Run echo "a and show me the output', 'run "echo \\"hi there\\""',
    "Update: server is down", 'Install "htop"', "Run a web search for budget laptops and show me the results.",
    "Run the tests and show me the results.", "Run these commands for me: uname -r and free -h",
    "Run uname -r and share the output with my brother",
)
PARTS = (  # a second request is still a second one, and a wish to see the result is none
    ("Run uname -r and show me the weather in Paris.", ["Run uname -r", "show me the weather in Paris"]),
    ("Run uname -r and tell me my IP address.", ["Run uname -r", "tell me my IP address"]),
    ("Run uname -r and show me the output of free -h.", ["Run uname -r", "show me the output of free -h"]),
    ("Run uname -r and tell me what it means.", ["Run uname -r", "tell me what it means"]),
    ("Run that command and restart cups.", ["Run that command", "restart cups"]), ("Install htop and tell me the result.", ["Install htop", "tell me the result"]),
    ("Install htop, then run uname -r and show me the output.", ["Install htop", "run uname -r"]),
    ("Run uname -r and tell me the result, then check my disk space.", ["Run uname -r", "check my disk space"]),
    ("Hey, run that command and restart cups.", ["run that command", "restart cups"]), ("Hey, run that command.", []),
    ("Run uname -r, show me the output and tell me if it worked.", []),
)
BLOCKED = ("rm -rf /", "sudo dmesg", "reboot", "dd if=/dev/zero of=/dev/sda", "mkfs.ext4 /dev/sda1", "chmod -R 777 /")
FORMS = (
    'run "{}"', "run '{}'.", "run “{}”", "run ‘{}’.", 'run "{}."', "run ``` {} ```", 'run the command "{}" now', "run this command for me: {}",
    "please run the following for me, thanks: {}", "run: {}", 'could you run this for me: "{}"?', "hey, run this for me: {}",
    "run {} and show me the output", "run {}, then tell me what it says.", 'could you run "{}" and tell me the result?',
    "run this and show me the output: {}", "run the command “{}” so I can see the output",
)


def _before(said):
    return [Message(role=MessageRole.ASSISTANT, content=said)] if said else []


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("asked, said, commands", RUNS)
def test_the_command_runs_once_whatever_stands_around_it(asked, said, commands, locked):
    row = routed_conversation([(asked, "It is done.")], locked=locked, history=_before(said))[0]
    assert [one["command"] for one in row["effects"]] == commands, row["reply"]
    if len(commands) == 1:
        assert "things you'd like done" not in row["reply"]


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("asked", NOTHING_RUNS)
def test_a_condition_a_refusal_and_a_question_run_nothing(asked, locked):
    row = routed_conversation([(asked, "It is done.")], locked=locked, history=_before(OTHER))[0]
    assert row["effects"] == [], row["reply"]


@pytest.mark.parametrize("asked, read, concrete", FRAMES)
def test_the_frame_reads_the_name_alone(asked, read, concrete):
    frame = read_request_frame(asked)
    assert (frame.text, frame.concrete_action) == (read, concrete)


@pytest.mark.parametrize("asked", AS_TYPED)
def test_what_is_the_commands_own_stays_as_typed(asked):
    assert read_request_frame(asked).text == asked


@pytest.mark.parametrize("asked, parts", PARTS)
def test_a_wish_to_see_the_result_is_no_second_request(asked, parts):
    frame = read_request_frame(asked)
    split = analyze_query(frame.asked or frame.text, HardwareTierLevel.TIER_2, record=False)
    assert split.sub_queries == parts and split.needs_decomposition is bool(parts)


class TheGuardReadsTheSameCommandInEveryForm(TypedCommandCase):
    def test_what_is_blocked_for_what_it_does_stays_blocked(self):
        for command in BLOCKED:
            self.assertEqual(classify_command(command), SafetyTier.BLOCKED, command)
            for form in FORMS:
                with self.subTest(command=command, form=form):
                    # "/." is the same folder as "/": the stop after it is a folder's name.
                    read = read_request_frame(form.format(command)).text.split(" ", 1)[1]
                    self.assertEqual(read.rstrip("."), command)
                    self.assertEqual(classify_command(read), SafetyTier.BLOCKED)
                    self._turn(self._router(), form.format(command))
                    for name, arguments in self.dispatched:
                        self.assertEqual((name, arguments["command"].rstrip(".")), ("run_command", command))
