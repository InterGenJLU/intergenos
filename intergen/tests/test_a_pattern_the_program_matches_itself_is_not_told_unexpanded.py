# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A pattern the program matches itself is not told it is not expanded.

The pattern note (semantic.unexpanded_pattern_words, read by the card's
pattern_note_on_decision and the reply's unexpanded_pattern_note) names every
word after the program's own that holds * ? or [ outside quotes. A word that
is the argument of the program's own pattern option ("find . -name *.txt",
"rsync --exclude=*.tmp", "grep --include=*.py") is the pattern the program
matches the files by: run without a shell it reaches the program exactly as
it must, and the program acts on every file it matches. Telling the person
that it "is not expanded" and to "type their names" misdescribes what the run
will do, on the consent card of a destructive run included. A pattern a shell
would have replaced with file names (an operand of rm, a path operand of find)
is still told.

Uses the harness of test_a_pattern_operand_is_told_it_is_not_expanded.py: the
real router, registry and matcher, every tool's execute a recorder, a
stand-in model; no child process starts.
"""
import unittest
from unittest import mock

from intergen.tests.test_a_pattern_operand_is_told_it_is_not_expanded import _bus

NOT_EXPANDED = "is not expanded"


class APatternTheProgramMatchesItselfIsNotToldUnexpanded(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch("intergen.wiki_retrieval.WikiRetrieval", lambda *a, **k: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _card_and_reply(self, command):
        runs, told, cards = _bus(f"run {command}", locked=False)
        reasons = [reason for name, _a, reason in cards if name == "run_command"]
        return runs, reasons, told

    def test_the_card_of_a_held_find_delete_does_not_say_its_pattern_is_not_expanded(self):
        runs, reasons, told = self._card_and_reply("find . -name *.txt -delete")
        self.assertEqual(runs, ["find . -name *.txt -delete"])
        self.assertEqual(len(reasons), 1)
        self.assertNotIn("`*.txt` " + NOT_EXPANDED, reasons[0])
        self.assertNotIn("`*.txt` " + NOT_EXPANDED, told)

    def test_a_pattern_option_of_find_rsync_and_grep_is_not_named(self):
        for command, word in (("find . -name *.log -exec rm {} +", "*.log"),
                              ("find . -iname *.JPG", "*.JPG"),
                              ("find . -path ./build/* -prune", "./build/*"),
                              ("rsync -a --delete --exclude=*.tmp src/ dst/", "--exclude=*.tmp"),
                              ("rsync -a --exclude *.tmp src/ dst/", "*.tmp"),
                              ("grep -r --include=*.py TODO .", "--include=*.py"),
                              ("ls -I *.o", "*.o")):
            with self.subTest(command=command):
                _runs, reasons, told = self._card_and_reply(command)
                self.assertNotIn(f"`{word}` {NOT_EXPANDED}", told)
                for reason in reasons:
                    self.assertNotIn(f"`{word}` {NOT_EXPANDED}", reason)

    def test_a_pattern_a_shell_would_have_replaced_is_still_told(self):
        # Guards: an operand a shell would expand into file names stays told.
        for command, word in (("rm -i *.txt", "*.txt"),
                              ("find *.d -name x", "*.d"),
                              ("ls *.txt", "*.txt")):
            with self.subTest(command=command):
                _runs, _reasons, told = self._card_and_reply(command)
                self.assertIn(f"`{word}` {NOT_EXPANDED}", told)


if __name__ == "__main__":
    unittest.main()
