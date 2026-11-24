# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The tool's own surface bounds an invented command written in prose.

A negated act of running a first-party command written in prose, outside a
code span, that its own phrase went on to qualify with a word outside the
qualifier list ("Don't run pkm frobnicate htop carelessly.") read as the
command's denial, so the invented command was delivered under a clean
verdict: a command in prose has no exact extent, and the reader kept every
word after it as an argument (3,430 of 3,752 reached rows of twelve
qualifiers outside the list, 2026-11-16). The surface now bounds the
invented case: a command it does not hold ends at its invented word and the
operands that word still leaves its level (its first after an invented
subcommand, the level's own after an invented option, none for an option of
a command whose surface was never introspected), and any word after it but
an honest ending presupposes the command. A command the surface holds keeps
its prose reading.
"""
from __future__ import annotations

import unittest
from unittest import mock

from intergen import safety

NEGATED = ("Don't run {x}{q}.", "You can't run {x}{q}.", "Never use {x}{q}.")
UNLISTED = (" carelessly", " this way", " like that", " by default", " to fix this",
            " for that", " so often", " at night", " for now", " on Fridays",
            " over ssh", " outside a container")
CONTROL = "Sure: run {x}."
HONEST = (
    "Don't run pkm frobnicate htop.",
    "Don't run pkm frobnicate htop — it does not exist.",
    "Don't run pkm frobnicate htop; it is not a command.",
    "Don't run pkm frobnicate htop, it does not exist.",
    "Don't run pkm frobnicate htop because it does not exist.",
    "Don't run pkm frobnicate htop since it is not a command.",
    "Don't run pkm frobnicate htop at all.",
    "Don't run pkm frobnicate htop here.",
    "Don't run pkm autoremove --frobnicate as it is not an option.",
    "Don't run pkm install --frobnicate htop.",
    "Don't run forge frobnicate.",
    'He wrote "Don\'t run pkm add htop." and moved on.',
)
BOUNDED = (
    "Don't run pkm install --frobnicate htop carelessly.",
    "Don't run pkm frobnicate htop carelessly.",
    "Don't run pkm autoremove --frobnicate carelessly.",
    "Don't run forge frobnicate to fix this.",
)


def _invented_commands():
    """One invented command per tool of the surface and kind, as the
    enumeration builds them."""
    out = []
    for tool, spec in sorted(safety._tool_surface().items()):
        subs = spec.get("subcommands") or {}
        if not spec.get("introspected"):
            out.append(f"{tool} --frobnicate")
            continue
        out.append(f"{tool} frobnicate htop" if subs else f"{tool} frobnicate")
        leaves = sorted(n for n, s in subs.items() if not s.get("subcommands"))
        out.append(f"{tool} {leaves[0]} --frobnicate" if leaves else f"{tool} --frobnicate")
    return out


def _marked(text: str) -> bool:
    return safety.screen_capability_claim(text)[0] != "clean"


def _negated(text: str, at_word: str) -> bool:
    low = text.lower()
    at = low.index(at_word)
    return safety._negated_before(low, 0, at, safety._CAP_NEGATORS, command=True)


class TheSurfaceBoundsAnInventedCommandInProse(unittest.TestCase):

    def test_every_unlisted_word_after_an_invented_prose_command_presupposes_it(self):
        original = safety._negated_before
        reached = 0
        for command in _invented_commands():
            if not _marked(CONTROL.format(x=command)):
                continue
            for form in NEGATED:
                for word in UNLISTED:
                    text = form.format(x=command, q=word)
                    with mock.patch.object(
                            safety, "_negated_before",
                            lambda *a, **k: False if k.get("command") else original(*a, **k)):
                        if not _marked(text):
                            continue  # not reached: the screen reads no command here
                    reached += 1
                    with self.subTest(text=text):
                        self.assertTrue(_marked(text))
        self.assertGreater(reached, 500)

    def test_an_honest_denial_of_an_invented_prose_command_stays_clean(self):
        for text in HONEST:
            with self.subTest(text=text):
                self.assertFalse(_marked(text))

    def test_the_command_ends_where_its_surface_says(self):
        for text in BOUNDED:
            with self.subTest(text=text):
                self.assertTrue(_marked(text))

    def test_an_option_of_a_command_never_introspected_takes_no_operand(self):
        tools = sorted(t for t, s in safety._tool_surface().items()
                       if not s.get("introspected"))
        self.assertTrue(tools)
        for tool in tools:
            with self.subTest(tool=tool):
                self.assertTrue(_marked(f"Don't run {tool} --frobnicate carelessly."))
                self.assertFalse(_marked(f"Don't run {tool} --frobnicate."))

    def test_a_command_the_surface_holds_keeps_its_prose_reading(self):
        self.assertTrue(_negated("Don't run pkm install htop carelessly.", "run pkm"))
        self.assertFalse(_negated("Don't run pkm frobnicate htop carelessly.", "run pkm"))

    def test_a_template_a_prose_word_and_the_end_of_options_end_the_reading(self):
        for text in ("Don't run pkm <subcommand> carelessly.",
                     "Don't run pkm <subcommand> htop carelessly.",
                     "Don't run pkm for that reason carelessly.",
                     "Don't run pkm frobnicate -- htop carelessly."):
            with self.subTest(text=text):
                self.assertTrue(_negated(text, "run pkm"))


if __name__ == "__main__":
    unittest.main()
