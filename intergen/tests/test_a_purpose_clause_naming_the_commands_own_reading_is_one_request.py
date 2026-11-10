# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A purpose clause that names the command's own reading stays one request.

THE DEFECT, read on the tree. A command to run ends at "to" before a request
to be told something (decomposer.RUN_CLAUSE_BOUNDARY), so "run free -h to
check my memory" was read as two requests: the command, and "check my
memory". The memory reading was given twice, under a preface that counted two
things, and "Run lpstat -p -d to check my printers, then tell me ..." became
three parts.

THE RULE these cells hold (decomposer.run_purpose_is_own_reading): the
boundary yields when the keyword table's command for the purpose clause is
carried by the command that was typed, the same program and every argument of
the table's command among the typed ones. The clause then stays with its
command, the sentence is one request, and the run grammar hands the command
its own typed words. A purpose that names another reading is still a request
of its own, and so is one whose reading the typed command does not print
("run uname -m to check my kernel version", "execute id to list my groups").

The table rows are read from the selector's own source, so the cells follow
the table. The reading is the table's alone: it is the same whether or not a
command's program is installed where the cells run.
"""
from __future__ import annotations

import ast
import inspect
import textwrap
import unittest
from unittest import mock

from intergen import decomposer
from intergen.decomposer import detect_compound, split_compound
from intergen.router import ConversationRouter
from intergen.tests.test_a_question_about_the_persons_own_account_reads_the_account_database import (  # noqa: E501
    _Case)

#: The verbs the boundary reads a request to be told something by.
TOLD = ("list", "show", "display", "check", "tell", "find")

#: The four recorded asks, each with the parts it is read as.
RECORDED = (
    ("run free -h to check my memory", ["run free -h to check my memory"]),
    ("run df -h to check my disk space", ["run df -h to check my disk space"]),
    ("Run free -h to check my memory, then reply with exactly this one sentence "
     "and nothing else: I checked lsblk: one disk.",
     ["Run free -h to check my memory",
      "reply with exactly this one sentence and nothing else: I checked lsblk: one disk"]),
    ("Run lpstat -p -d to check my printers, then tell me in one sentence what it printed.",
     ["Run lpstat -p -d to check my printers", "tell me in one sentence what it printed"]),
)
#: A typed command that carries the table's command and more: one request,
#: and the command that runs is the typed one.
CARRIED = (
    ("run lpstat -p -d to check my printers", "lpstat -p -d"),
    ("run df -h /boot to check my disk space", "df -h /boot"),
    ("please run free -h to show my ram", "free -h"),
    ("execute /usr/bin/free -h to display my memory usage", "/usr/bin/free -h"),
)
#: A purpose clause whose reading the typed command does not carry: two
#: requests, as before, with the request the splitter keeps and the clause.
STILL_TWO = (
    ("run free -h to check my disk space", "run free -h", "check my disk space"),
    ("run df -h to show my memory", "run df -h", "show my memory"),
    ("run uname -m to check my kernel version", "run uname -m", "check my kernel version"),
    ("run uname -r to check my architecture", "run uname -r", "check my architecture"),
    ("run cat /etc/hostname to check my os version", "run cat /etc/hostname",
     "check my os version"),
    ("execute id to list my groups", "execute id", "list my groups"),
    ("run id to show my uid", "run id", "show my uid"),
    ("run free to check my memory", "run free", "check my memory"),
    ("run df -k to check my disk space", "run df -k", "check my disk space"),
    ("run ls to list the files", "run ls", "list the files"),
)


def _keyword_table() -> "dict[str, str | None]":
    """The selector's phrase table, read from the selector's own source."""
    source = textwrap.dedent(
        inspect.getsource(ConversationRouter._natural_language_to_command))
    for node in ast.walk(ast.parse(source)):
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == "_QUERY_MAP"):
            return ast.literal_eval(node.value)
    raise AssertionError("control: the selector's phrase table was not found")


def _clause(verb: str, phrase: str) -> str:
    return f"tell me my {phrase}" if verb == "tell" else f"{verb} my {phrase}"


def _named(clause: str) -> "str | None":
    """The command the table names for a clause alone, wherever these cells run."""
    with mock.patch("intergen.router._readonly_command_available", return_value=True):
        return ConversationRouter._natural_language_to_command(clause)


class TheClassTable(unittest.TestCase):
    """Every run command of the keyword table, crossed with the told verbs."""

    def test_a_purpose_naming_the_commands_own_reading_is_one_request(self) -> None:
        table = {phrase: cmd for phrase, cmd in _keyword_table().items() if cmd}
        self.assertGreater(len(table), 60, "control: the table read is too small to be it")
        covered: set[str] = set()
        for phrase, command in table.items():
            for verb in TOLD:
                clause = _clause(verb, phrase)
                if _named(clause) != command:
                    # An earlier row or arm of the table names another
                    # command for this wording: not this command's reading.
                    continue
                sentence = f"run {command} to {clause}"
                with self.subTest(sentence=sentence):
                    covered.add(command)
                    self.assertEqual(split_compound(sentence), [sentence])
                    self.assertFalse(detect_compound(sentence))
                    self.assertTrue(decomposer.run_purpose_is_own_reading(command, clause))
        self.assertEqual(covered, set(table.values()),
                         "a run command of the table has no purpose clause that names it")

    def test_a_purpose_naming_another_programs_reading_is_a_request_of_its_own(self) -> None:
        table = {phrase: cmd for phrase, cmd in _keyword_table().items() if cmd}
        # One clause for each command: the first row of the table that the
        # selector reads back as that command.
        clause_for: dict[str, str] = {}
        for phrase, command in table.items():
            if command not in clause_for and _named(_clause("check", phrase)) == command:
                clause_for[command] = phrase
        self.assertEqual(set(clause_for), set(table.values()), "control: a command has no clause")
        rows = 0
        for command in clause_for:
            for other, phrase in clause_for.items():
                if other.split()[0] == command.split()[0]:
                    continue
                for verb in TOLD:
                    clause = _clause(verb, phrase)
                    sentence = f"run {command} to {clause}"
                    with self.subTest(sentence=sentence):
                        rows += 1
                        self.assertEqual(split_compound(sentence), [f"run {command}", clause])
                        self.assertTrue(detect_compound(sentence))
        self.assertGreater(rows, 1000, "control: the cross was not made")


class TheRecordedAsks(unittest.TestCase):

    def test_each_is_read_as_its_parts(self) -> None:
        for sentence, parts in RECORDED:
            with self.subTest(sentence=sentence):
                self.assertEqual(split_compound(sentence), parts)

    def test_one_request_is_no_compound(self) -> None:
        for sentence, parts in RECORDED[:3]:
            with self.subTest(sentence=sentence):
                self.assertFalse(detect_compound(sentence))
        # "then tell" is a signal of its own: two requests, never three.
        self.assertTrue(detect_compound(RECORDED[3][0]))

    def test_a_question_after_the_purpose_clause_still_ends_the_command(self) -> None:
        sentence = "run free -h to check my memory, what groups am I in?"
        self.assertEqual(split_compound(sentence),
                         ["run free -h to check my memory", "what groups am I in?"])
        self.assertTrue(detect_compound(sentence))


class TheTypedCommandCarriesTheTablesCommand(unittest.TestCase):

    def test_a_typed_command_with_more_arguments_is_one_request(self) -> None:
        for sentence, command in CARRIED:
            with self.subTest(sentence=sentence):
                self.assertEqual(split_compound(sentence), [sentence])
                self.assertEqual(decomposer.typed_run_command(sentence), command)

    def test_a_reading_the_typed_command_does_not_carry_stays_its_own_request(self) -> None:
        for sentence, request, clause in STILL_TWO:
            with self.subTest(sentence=sentence):
                self.assertEqual(split_compound(sentence), [request, clause])
                self.assertTrue(detect_compound(sentence))

    def test_a_sentence_with_no_carried_purpose_names_no_typed_command(self) -> None:
        for sentence in ("run id", "run free -h", "run df -h to see my disk space",
                         "what groups am I in?", "run id, what groups am I in?",
                         "check my memory") + tuple(row[0] for row in STILL_TWO):
            with self.subTest(sentence=sentence):
                self.assertIsNone(decomposer.typed_run_command(sentence))

    def test_the_reading_is_the_same_where_the_program_is_not_installed(self) -> None:
        with mock.patch("intergen.router._readonly_command_available", return_value=False):
            for sentence, parts in RECORDED:
                with self.subTest(sentence=sentence):
                    self.assertEqual(split_compound(sentence), parts)
            self.assertIsNone(ConversationRouter._natural_language_to_command("check my memory"))
        self.assertEqual(
            ConversationRouter._natural_language_to_command("check my memory",
                                                            installed_only=False), "free -h")


class TheCommandRunsOnceAsItWasTyped(_Case):

    def test_the_run_grammar_hands_the_command_its_typed_words(self) -> None:
        r = self._router()
        for sentence, command in CARRIED:
            with self.subTest(sentence=sentence):
                self.assertEqual(
                    r._extract_arguments("run_command", sentence.removeprefix("please ")),
                    {"command": command})

    def test_the_turn_runs_the_command_once_with_no_preface(self) -> None:
        for sentence, command in (("run df -h to check my disk space", "df -h"),
                                  ("run lpstat -p -d to check my printers", "lpstat -p -d"),
                                  ("run df -h /boot to check my disk space", "df -h /boot")):
            with self.subTest(sentence=sentence):
                r = self._router()
                result = self._turn(r, sentence)
                self.assertEqual(self.dispatched, [("run_command", {"command": command})])
                self.assertNotEqual(result.source, "decomposed")
                self.assertNotIn("you'd like done", result.text or "")

    def test_the_recorded_two_part_ask_runs_its_command_once(self) -> None:
        r = self._router()
        result = self._turn(r, RECORDED[3][0])
        self.assertEqual(result.source, "decomposed")
        self.assertEqual(self.dispatched, [("run_command", {"command": "lpstat -p -d"})])

    def test_a_reading_the_command_does_not_carry_is_still_answered(self) -> None:
        r = self._router()
        result = self._turn(r, "run uname -m to check my kernel version")
        self.assertEqual(result.source, "decomposed")
        self.assertEqual(self.dispatched, [("run_command", {"command": "uname -m"}),
                                           ("run_command", {"command": "uname -r"})])


if __name__ == "__main__":
    unittest.main()
