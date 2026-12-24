# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A typed command whose last word holds a pattern character and is followed by
a "?" is not run: that "?" can belong to the word as well as end the question,
so the person is told both readings and asked which one to run.

The typed cut leaves a closing mark beside a command's last word out of the
command ("can you run ls  -la?" runs ls -la). Where the word holds a pattern
character (* ? or [), the "?" right after it is a pattern character too:
"can you run ls *.tx?" ran ls *.tx, a command the person may not have typed.
That turn now runs nothing on either posture, before any card, and the refusal
names both readings and says the command runs without a shell, so neither
reading's pattern is expanded. A word without a pattern character, a word a
quote closes, braces, a leading tilde and any mark other than "?" keep the
closing-mark reading, and a quoted last word says which: the "?" inside
the quotes is the word's, after them the question's; a "?" inside backticks
around the whole command is the word's too, and only the reading without it is
refused.

The router, registry and matcher are real; every tool's execute is a recorder,
the review a recorder that approves once, the model a stand-in that proposes
the run tool with the command it is given (_Turns, the harness of
test_the_tool_route_reads_the_text_as_typed.py); no child process starts.
"""
import os
import unittest
from unittest import mock

from intergen import semantic
from intergen.tests.test_the_tool_route_reads_the_text_as_typed import _Turns

# A run names the home folder where ~ was typed (tool_registry.with_home_folder).
# One outside /tmp, whose paths the run tool refuses.
HOME = "/home/someone"

# (name, locked, which reading the model's stand-in proposes on the tool route)
POSTURES = (("locked", True, None),
            ("unlocked, the model proposing the reading with the mark", False, "with"),
            ("unlocked, the model proposing the reading without it", False, "without"))

# A pattern character in the last word, and a "?" right after it: (turn, the
# reading without the mark).
ASKED = (("can you run ls *.tx?", "ls *.tx"),
         ("can you run ls file?.txt?", "ls file?.txt"),
         ("can you run ls notes[12]?", "ls notes[12]"),
         ("run ls *.tx?", "ls *.tx"),
         ("can you run rm *.tx?", "rm *.tx"),
         ("can you run chmod 600 *.tx?", "chmod 600 *.tx"))

# The mark is the sentence's: (turn, the command that runs).
CLOSING = (("can you run ls  -la?", "ls  -la"),
           ("can you run ls notes?", "ls notes"),
           ('can you run ls "*.tx"?', 'ls "*.tx"'),
           ("can you run ls {a,b}.txt?", "ls {a,b}.txt"),
           ("can you run ls ~/notes?", "ls ~/notes"),
           ("please run ls *.tx.", "ls *.tx"),
           ("can you run ls *.tx -la?", "ls *.tx -la"))


class AFinalMarkAfterATypedPatternIsAsked(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch("intergen.wiki_retrieval.WikiRetrieval", lambda *a, **k: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _route(self, turn, locked, proposes, with_mark, without):
        command = {"with": with_mark, "without": without}.get(proposes)
        turns = _Turns(locked=locked, command=command)
        return turns, turns.route(turn)

    def test_a_question_mark_after_a_pattern_runs_nothing_and_both_readings_are_told(self):
        for turn, without in ASKED:
            with_mark = without + "?"
            for posture, locked, proposes in POSTURES:
                with self.subTest(turn=turn, posture=posture):
                    turns, result = self._route(turn, locked, proposes, with_mark, without)
                    self.assertEqual(turns.runs, [])
                    self.assertEqual([a for n, a in turns.reviews if n == "run_command"], [])
                    self.assertIn(f"`{without}`", result.text)
                    self.assertIn(f"`{with_mark}`", result.text)
                    self.assertIn("without a shell", result.text)

    def test_a_closing_mark_the_rule_does_not_reach_runs_as_before(self):
        for turn, command in CLOSING:
            for posture, locked, proposes in POSTURES:
                with self.subTest(turn=turn, posture=posture):
                    with mock.patch.dict(os.environ, {"HOME": HOME}):
                        turns, _result = self._route(turn, locked, proposes, command, command)
                    self.assertEqual(turns.runs, [command.replace("~", HOME)])

    def test_a_quoted_last_word_says_which_and_runs_as_typed(self):
        for turn, command in (('run ls "*.tx?"', 'ls "*.tx?"'), ('can you run ls "*.tx?"', 'ls "*.tx?"'),
                              ("run ls '*.tx?'", "ls '*.tx?'"), ('can you run ls "*.tx"?', 'ls "*.tx"')):
            for posture, locked, proposes in POSTURES:
                with self.subTest(turn=turn, posture=posture):
                    turns, _result = self._route(turn, locked, proposes, command, command)
                    self.assertEqual(turns.runs, [command])

    def test_on_the_models_route_every_frame_asks_and_a_backticked_mark_is_the_words(self):
        for frame in ("try running {c}", "what is the output of {c}", "{c}", "use the shell to run {c}",
                      "execute the command {c}", "run this command: {c}"):
            turn = frame.format(c="ls *.tx") + "?"
            for proposes in ("ls *.tx?", "ls *.tx"):
                with self.subTest(turn=turn, proposes=proposes):
                    turns = _Turns(locked=False, command=proposes)
                    result = turns.route(turn)
                    self.assertEqual(turns.runs, [])
                    self.assertIn("`ls *.tx`", result.text)
                    self.assertIn("`ls *.tx?`", result.text)
        for proposes, runs in (("ls *.tx?", ["ls *.tx?"]), ("ls *.tx", [])):
            with self.subTest(turn="I need the output of `ls *.tx?`", proposes=proposes):
                turns = _Turns(locked=False, command=proposes)
                turns.route("I need the output of `ls *.tx?`")
                self.assertEqual(turns.runs, runs)

    def test_in_a_compound_turn_neither_reading_runs(self):
        turn = "can you run ls *.tx? and then show the date"
        for posture, locked, proposes in POSTURES:
            with self.subTest(posture=posture):
                turns, result = self._route(turn, locked, proposes, "ls *.tx?", "ls *.tx")
                self.assertEqual([run for run in turns.runs if run.startswith("ls")], [])
                self.assertIn("`ls *.tx`", result.text)
                self.assertIn("`ls *.tx?`", result.text)

    def test_the_reading_names_each_pattern_character_and_nothing_else(self):
        read = getattr(semantic, "typed_final_mark_readings", None)
        self.assertIsNotNone(read, "semantic.typed_final_mark_readings is the rule's one reader")
        for typed, command, expected in (
                ("can you run ls *.tx?", "ls *.tx", ("ls *.tx?", "ls *.tx")),
                ("can you run ls a?b?", "ls a?b", ("ls a?b?", "ls a?b")),
                ("can you run ls a[bc]?", "ls a[bc]", ("ls a[bc]?", "ls a[bc]")),
                ("can you run ls *.tx?!", "ls *.tx", ("ls *.tx?", "ls *.tx")),
                ("can you run ls -la?", "ls -la", None),
                ("can you run ls {a,b}?", "ls {a,b}", None),
                ("can you run ls ~/a?", "ls ~/a", None),
                ('can you run ls "*.tx"?', 'ls "*.tx"', None),
                ("can you run ls '*.tx'?", "ls '*.tx'", None),
                ("can you run ls *.tx.", "ls *.tx", None),
                ("can you run ls *.tx!?", "ls *.tx", None),
                ("can you run ls *.tx? please", "ls *.tx", ("ls *.tx?", "ls *.tx")),
                ("run ls *.tx?", "ls *.tx?", ("ls *.tx?", "ls *.tx")),
                ("run ls *.tx?x", "ls *.tx?x", None),
                ("can you run ls *.tx?x", "ls *.tx", None),
                ('run ls "*.tx?"', 'ls "*.tx?"', None),
                ("can you run tools *.tx?", "ls *.tx", None),
                ("I need the output of `ls *.tx?`", "ls *.tx?", None),
                ("I need the output of `ls *.tx?`", "ls *.tx", ("ls *.tx?", "ls *.tx")),
                ("can you run ls *.txt", "ls *.txt", None)):
            with self.subTest(typed=typed):
                self.assertEqual(read(typed, command), expected)


if __name__ == "__main__":
    unittest.main()
