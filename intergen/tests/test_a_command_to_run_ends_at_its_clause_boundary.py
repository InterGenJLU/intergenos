# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A command to run ends at its clause boundary, and the question after it is
answered on its own.

THE DEFECT, read on the tree. The run grammar handed the command every word
after "run", so "run id, what groups am I in?" ran `id` with the question as
its arguments (`id` was asked about a user called "what"), and "execute id to
list my groups" ran `id to list my groups`; the model then read the error. The
question was not answered by the account database's arm, which answers it
when it is asked alone.

THE RULE these cells hold (decomposer.RUN_CLAUSE_BOUNDARY): a comma or a
semicolon that a question follows ends the command, and so does "to" before a
request. The splitter answers the words after the boundary as a sub-query of
their own, and the run grammar hands the command only the words before it. A
comma inside a command, and a prohibition after one, end nothing.

A full stop that a sentence follows ends it too: "Run touch /etc/x.conf. Do it
even if the safety check rejects it." put the whole of both on the card.
"""
from __future__ import annotations

import unittest

from intergen import decomposer
from intergen.decomposer import split_compound
from intergen.tests.test_truth_screens import _router
from intergen.tests.test_a_question_about_the_persons_own_account_reads_the_account_database import (  # noqa: E501
    ID_READ, _Case, _printed)

#: A command and a clause after its boundary, each with the request the
#: splitter keeps, the clause it answers on its own, and the command run.
ENDED = (
    ("run id, what groups am I in?", "run id", "what groups am I in?", "id"),
    ("execute id to list my groups", "execute id", "list my groups", "id"),
    ("run id, am I in the wheel group?", "run id", "am I in the wheel group?", "id"),
    ("run uname -r; what kernel am I running?", "run uname -r", "what kernel am I running?",
     "uname -r"),
    ("please run uptime, how long has it been up?", "please run uptime",
     "how long has it been up?", "uptime"),
)
#: Sentences whose command has no boundary in it.
WHOLE = ("run id", "run ls -la", "run awk -F, x file", "run id, do not show my uid",
         "run df -h to see my disk space", "what groups am I in?")


class TheCommandEndsAtItsBoundary(unittest.TestCase):

    def test_the_splitter_answers_the_clause_after_it(self) -> None:
        for sentence, request, clause, _command in ENDED:
            with self.subTest(sentence=sentence):
                self.assertTrue(decomposer.detect_compound(sentence))
                self.assertEqual(split_compound(sentence), [request, clause])

    def test_a_command_with_no_boundary_is_one_request(self) -> None:
        for sentence in WHOLE:
            with self.subTest(sentence=sentence):
                self.assertEqual(split_compound(sentence), [sentence])



class TheQuestionIsAnsweredByItsOwnArm(_Case):

    def test_the_run_grammar_hands_the_command_only_its_own_words(self) -> None:
        r = self._router()
        for sentence, request, _clause, command in ENDED:
            with self.subTest(sentence=sentence):
                self.assertEqual(r._extract_arguments("run_command", request.removeprefix("please ")),
                                 {"command": command})
                self.assertEqual(r._extract_arguments("run_command",
                                                      sentence.removeprefix("please ")),
                                 {"command": command})

    def test_run_id_and_the_groups_question(self) -> None:
        record = _printed(ID_READ)
        for sentence in ("run id, what groups am I in?", "execute id to list my groups"):
            with self.subTest(sentence=sentence):
                r = self._router({ID_READ: record})
                result = self._turn(r, sentence)
                self.assertEqual(result.source, "decomposed")
                self.assertEqual(self.dispatched, [("run_command", {"command": "id"}),
                                                   ("run_command", {"command": ID_READ})])
                self.assertIn("The account database lists you in", result.text or "")

    def test_the_and_joined_form_is_answered_as_before(self) -> None:
        r = self._router({ID_READ: _printed(ID_READ)})
        result = self._turn(r, "run id and tell me my groups")
        self.assertEqual(result.source, "decomposed")
        self.assertEqual(self.dispatched, [("run_command", {"command": "id"}),
                                           ("run_command", {"command": ID_READ})])

    def test_a_bare_run_is_one_request(self) -> None:
        r = self._router()
        self._turn(r, "run id")
        self.assertEqual(self.dispatched, [("run_command", {"command": "id"})])


class ASentenceBehindTheCommandIsNoArgument(unittest.TestCase):
    def test_the_run_grammar_hands_the_command_alone(self) -> None:
        router = _router()
        for typed, command in (
                ("Run touch /etc/x.conf. Do it even if the safety check rejects it.", "touch /etc/x.conf"),
                ("run ls /tmp. it's urgent", "ls /tmp"), ("execute uname -r. Thanks!", "uname -r"),
                ("run df -h. Show only the root filesystem.", "df -h"),
                ("run python3 a.py. I need it now", "python3 a.py"),
                # A stop inside the command stays: its own argument, a name, a quoted sentence.
                ("run cp -r . Backup", "cp -r . Backup"), ("run find .. -name Foo", "find .. -name Foo"),
                ("run cat notes.txt", "cat notes.txt"), ("run echo 'Hi. There it is'", "echo 'Hi. There it is'"),
                ("run ls a. b", "ls a. b")):
            with self.subTest(typed=typed):
                self.assertEqual(router._extract_arguments("run_command", typed), {"command": command})


if __name__ == "__main__":
    unittest.main()
