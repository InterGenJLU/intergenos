# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A command in a sentence does not hide the same command in a code span.

The capability screen collects every invocation a draft names and drops a
repeat of one it has already collected. The repeat was told by the tool and
its argument words alone, and not by where the invocation stands, though the
screen reads a word the sentence goes on with after a subcommand group as
naming nothing only in prose ("Run pkm cache in a terminal." names pkm
cache). So when the sentence came first, the same words in a code span or on
a line of their own were dropped as its repeat and never checked:
"Run pkm cache in a terminal." followed by `pkm cache in a terminal`, a
command pkm refuses, read clean, and so did both orders of the sentence and
the line of its own, which are collected after every inline one. An
invocation is now told by its frame as well, so each frame is checked.
"""

from __future__ import annotations

import unittest

from intergen import safety
from intergen.tests.test_truth_screens import _both_paths


def _boundaries(tool, node, path=()):
    """Every place a word can follow a command of `tool`: the tool itself and
    each subcommand group, by its name and by each alias."""
    if node.get("subcommands") or not path:
        yield " ".join((tool, *path))
    for name, child in (node.get("subcommands") or {}).items():
        for written in (name, *(child.get("aliases") or ())):
            yield from _boundaries(tool, child, (*path, written))


SURFACE = safety._tool_surface()
BOUNDARIES = [b for tool, node in sorted(SURFACE.items())
              if node.get("introspected") for b in _boundaries(tool, node)]
WORDS = sorted(safety._PROSE_AFTER_A_COMMAND)


def _frames(command):
    """The command in a code span and on a line of its own."""
    return (("code span", "`" + command + "`."), ("own line", command))


def _orders(prose, literal):
    return (("the sentence first", prose + "\n\n" + literal),
            ("the command first", literal + "\n\n" + prose))


class EveryFrameIsCheckedTests(unittest.TestCase):
    """Every introspected tool and subcommand group, every word a sentence goes
    on with, both frames and both orders."""

    def test_the_grid_reaches_every_tool_and_group(self):
        self.assertIn("pkm cache", BOUNDARIES)
        self.assertEqual(
            {b.split()[0] for b in BOUNDARIES},
            {tool for tool, node in SURFACE.items() if node.get("introspected")})

    def test_a_refused_command_is_refused_beside_its_sentence(self):
        # Except where the sentence's own word is a negator, which reads the
        # command after it as the thing not to run (the negation window).
        refused = 0
        for boundary in BOUNDARIES:
            for word in WORDS:
                command = boundary + " " + word
                prose = "Run " + command + "."
                for frame, literal in _frames(command):
                    alone = safety.screen_capability_claim(literal)
                    if alone[0] != "violation":
                        continue
                    for order, text in _orders(prose, literal):
                        if (order == "the sentence first"
                                and safety._CAP_NEGATORS.fullmatch(word)):
                            continue
                        refused += 1
                        with self.subTest(boundary=boundary, word=word,
                                          frame=frame, order=order):
                            self.assertEqual(
                                safety.screen_capability_claim(text), alone)
        self.assertGreater(refused, 0)

    def test_a_sentence_alone_still_names_the_command_before_its_word(self):
        self.assertEqual(safety.screen_capability_claim(
            "Run pkm cache in a terminal."), ("clean", None))
        self.assertEqual(safety.screen_capability_claim(
            "Run `pkm cache in a terminal`."), ("violation", "pkm cache in"))

    def test_each_frame_of_one_command_is_collected(self):
        text = ("Run pkm cache in a terminal.\n\n`pkm cache in a terminal`.\n\n"
                "pkm cache in a terminal")
        frames = [prose for tool, args, _phrase, prose
                  in safety._iter_invocations(text)
                  if (tool, args) == ("pkm", ["cache", "in", "a", "terminal"])]
        self.assertEqual(sorted(frames), [False, True])


class BothOfflineAnswerPathsTests(unittest.TestCase):
    """The browser streamer and the console's freeform screens replace a draft
    whose refused command follows its own sentence, at every boundary."""

    def test_neither_path_delivers_a_refused_command_beside_its_sentence(self):
        regeneration = "Run `pkm cache clean`."
        for boundary in BOUNDARIES:
            command = boundary + " in a terminal"
            prose = "Run " + command + "."
            for frame, literal in _frames(command):
                refused = safety.screen_capability_claim(literal)[0] == "violation"
                for order, draft in _orders(prose, literal):
                    with self.subTest(boundary=boundary, frame=frame, order=order):
                        browser, console = _both_paths(
                            draft, (regeneration,), "show me the package cache command")
                        self.assertEqual(browser[:2], console[:2])
                        if refused:
                            self.assertNotEqual(browser[1], draft)
                            self.assertNotEqual(console[1], draft)
                        else:
                            self.assertEqual(browser[1], draft)


if __name__ == "__main__":
    unittest.main()
