# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A purpose ends the typed command without becoming another command operand."""
from intergen import decomposer
from intergen.tests.test_a_quoted_operand_stays_in_the_typed_command import (
    quoted_operand_cases)
from intergen.tests.test_a_typed_command_keeps_its_operands import (
    QUOTED, commands_with_operands)
from intergen.tests.test_a_typed_command_reaches_the_run_grammar import TypedCommandCase


PURPOSES = {
    "to": "to see the time",
    "in order to": "in order to see the time",
    "so that": "so that I can see the time",
}
RECORDED = (
    ("run df -h /home to see my disk space", "df -h /home"),
    ("run date to see the time", "date"),
)


class ThePurposeIsNotAnOperand(TypedCommandCase):
    def test_the_recorded_asks_dispatch_only_the_typed_command(self):
        for sentence, command in RECORDED:
            with self.subTest(sentence=sentence):
                instance = self._router()
                self._turn(instance, sentence)
                self.assertEqual(self.dispatched, [("run_command", {"command": command})])

    def test_every_command_and_operand_with_each_purpose_connector(self):
        for command in commands_with_operands():
            for purpose in PURPOSES.values():
                with self.subTest(command=command, purpose=purpose):
                    instance = self._router()
                    self._turn(instance, f"run {command} {purpose}")
                    self.assertEqual(self.dispatched, [("run_command", {"command": command})])

    def test_the_builder_and_reader_agree_in_both_directions(self):
        reader = getattr(decomposer, "command_before_purpose", None)
        self.assertIsNotNone(reader)
        self.assertEqual(set(decomposer.RUN_PURPOSE_CONNECTORS), set(PURPOSES))
        instance = self._router()
        for command in commands_with_operands():
            for purpose in ("", *PURPOSES.values()):
                body = f"{command} {purpose}".rstrip()
                with self.subTest(body=body):
                    self.assertEqual(reader(body), command)
                    self.assertEqual(instance._extract_arguments("run_command", "run " + body),
                                     {"command": reader(body)})
        for command in QUOTED:
            with self.subTest(command=command):
                self.assertEqual(reader(command), command)
                self.assertEqual(instance._extract_arguments("run_command", "run " + command),
                                 {"command": command})
        for _sentence, command, closed in quoted_operand_cases():
            purposes = ("", *PURPOSES.values()) if closed else ("",)
            for purpose in purposes:
                body = f"{command} {purpose}".rstrip()
                with self.subTest(body=body, closed=closed):
                    self.assertEqual(reader(body), command)
                    self.assertEqual(instance._extract_arguments("run_command", "run " + body),
                                     {"command": reader(body)})

    def test_the_told_and_non_told_twins_end_at_the_same_command(self):
        reader = getattr(decomposer, "command_before_purpose", None)
        self.assertIsNotNone(reader)
        for command in (*commands_with_operands(), "echo"):
            told = decomposer._run_clause(f"run {command} to check the time")
            self.assertIsNotNone(told)
            for purpose in PURPOSES.values():
                with self.subTest(command=command, purpose=purpose):
                    self.assertEqual(reader(f"{command} {purpose}"), told[0])

    def test_quoted_and_escaped_connectors_are_kept(self):
        reader = getattr(decomposer, "command_before_purpose", None)
        self.assertIsNotNone(reader)
        for purpose in PURPOSES.values():
            for quote in ("'", '"'):
                command = f"echo {quote}{purpose}{quote}"
                with self.subTest(command=command):
                    self.assertEqual(reader(command), command)
                    self.assertEqual(reader(command + " to see the output"), command)
        for command in (r"echo x\ to see", r'echo "x\" to see"', "echo to", "echo into", "echo tomorrow"):
            with self.subTest(command=command):
                self.assertEqual(reader(command), command)

    def test_the_ambiguous_echo_twins_dispatch_the_same_command(self):
        calls = []
        for sentence in ("run echo to see the time", "run echo to check the time"):
            instance = self._router()
            self._turn(instance, sentence)
            # The dispatch THIS sentence made: _Case._router makes self.dispatched anew for each router,
            # and one dispatch per sentence is asserted (the count alone would pass a sentence that
            # dispatched nothing).
            self.assertEqual(len(self.dispatched), 1, self.dispatched)
            calls.append(self.dispatched[0])
        self.assertEqual(calls, [("run_command", {"command": "echo"})] * 2)
