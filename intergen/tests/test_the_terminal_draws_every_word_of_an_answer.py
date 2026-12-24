# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The terminal draws every word of an answer, a word in angle brackets too.

An answer is Markdown, and Markdown takes a word in angle brackets outside code for a mark of a web page. A
browser may use one; a terminal draws nothing in its place, so "Install it with pkm install <package>." was
read as "Install it with pkm install .", and "press <Ctrl>+<Alt>+T" as "press ++T". Nothing told the person
that a word was missing.
"""
from __future__ import annotations

import re

import pytest

from intergen.console.shell import _every_word_of

from intergen.tests.test_zz192_p2_01 import _new_shell

ANSWERS = [  # the answer, what the person reads of it
    ("Install it with pkm install <package>.", "Install it with pkm install <package>."),
    ("Press <Ctrl>+<Alt>+T for a terminal.", "Press <Ctrl>+<Alt>+T for a terminal."),
    ("End it with kill <PID>, then look again.", "End it with kill <PID>, then look again."),
    ("- pick <name>\n- then <address>", "• pick <name> • then <address>"),
    ("Take **<user>** out, or <!-- not --> leave it.", "Take <user> out, or <!-- not --> leave it."),
    ("| key | does |\n|---|---|\n| <Esc> | closes |", "<Esc> closes"),
    ("> quoted <word>", "quoted <word>"),
    # a block of such marks, and one that only opens a line
    ("Your page:\n\n<title>My Site</title>\n<body>\n<h1>Welcome</h1>\n</body>", "<title>My Site</title> <body> <h1>Welcome</h1> </body>"),
    ("<package>\nis the name of it.", "<package> is the name of it."),
]
AS_BEFORE = [
    ("Run `pkm install <package>` as you are.", "Run pkm install <package> as you are."),
    ("```bash\nmount <server>:/share /mnt\n```", "mount <server>:/share /mnt"),
    ("See <https://example.org/a> for **more**.", "See https://example.org/a for more."),
    ("2 < 3, and 5 > 4.", "2 < 3, and 5 > 4."),
]


def _drawn(answer: str) -> str:
    """What stands on the screen for this answer, without its colours, its frame and its line breaks."""
    shell = _new_shell()
    shell._add_message("assistant", answer, source="llm_freeform")
    plain = re.sub(r"\x1b(?:\[[0-9;:]*[A-Za-z]|\]8;[^\x1b\x07]*(?:\x1b\\|\x07))", "", shell._render_chat().value)
    return " ".join(re.sub(r"[│╭╮╰╯─▌]", " ", plain).split())


@pytest.mark.parametrize("answer, read", ANSWERS + AS_BEFORE)
def test_every_word_of_an_answer_is_drawn(answer, read):
    assert read in _drawn(answer)


def test_a_block_of_such_marks_is_words_and_no_command_block():
    body = _every_word_of("Read:\n\n<title>My Site</title>\nsudo reboot\n\nand <so> on.")
    assert not [token for token in body.parsed if token.type in ("code_block", "fence", "html_block")]


def test_an_escape_in_an_answer_is_still_taken_out():
    assert "\x1b[2J" not in _new_shell_with("before \x1b[2J<b>after").value


def _new_shell_with(answer: str):
    shell = _new_shell()
    shell._add_message("assistant", answer, source="llm_freeform")
    return shell._render_chat()
