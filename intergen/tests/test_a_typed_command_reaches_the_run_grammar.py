# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An explicit command keeps its typed form through the direct-answer stage."""
from __future__ import annotations

from intergen import router
from intergen.interfaces.types import ToolResult
from intergen.tests.test_a_purpose_clause_naming_the_commands_own_reading_is_one_request import (
    TOLD, _clause, _keyword_table, _named)
from intergen.tests.test_a_question_about_the_persons_own_account_reads_the_account_database import (
    _Case)


READINGS = {
    "uptime": " 18:15:00 up 3:14, 1 user, load average: 0.10, 0.20, 0.30\n",
    "uptime -p": "up 3 hours, 14 minutes\n",
    "date": "Tue Nov 10 18:15:00 CST 2026\n",
    "date '+%-I:%M %p %Z'": "6:15 PM CST\n",
    "date '+%A, %B %-d, %Y'": "Tuesday, November 10, 2026\n",
    "hostname": "example-machine\n",
    "df -h": "Filesystem Size Used Avail Use% Mounted on\n/dev/example 100G 40G 60G 40% /\n",
    "df -h --output=size,avail /": " Size Avail\n 100G 60G\n",
    "free -h": ("               total used free shared buff/cache available\n"
               "Mem:           15Gi 6.0Gi 2.0Gi 1.0Gi 7.0Gi 8.0Gi\n"
               "Swap:          4.0Gi 0B 4.0Gi\n"),
}
READING_WORD = {"uptime": "3:14", "date": "18:15", "hostname": "example-machine",
                "df -h": "free", "free -h": "available"}


def command_rows():
    """The selector's commands also held by a direct probe, and their clauses."""
    programs = {command.split()[0] for _, _, command, _ in router._DA_LOCAL_PROBES}
    table = {phrase: command for phrase, command in _keyword_table().items()
             if command and command.split()[0] in programs}
    for command in dict.fromkeys(table.values()):
        yield f"run {command}", command
    for phrase, command in table.items():
        for verb in TOLD:
            clause = _clause(verb, phrase)
            if _named(clause) == command:
                yield f"run {command} to {clause}", command


class TypedCommandCase(_Case):
    def _router(self, printed=None):
        instance = super()._router()
        readings = READINGS if printed is None else printed

        def execute(call, *args, **kwargs):
            arguments = dict(call.arguments or {})
            self.dispatched.append((call.name, arguments))
            content = readings.get(arguments.get("command", ""), "the command's output")
            return ToolResult(call_id=call.call_id, name=call.name, content=content, success=True)

        instance._tools.execute = execute
        return instance


class TheTypedCommandReachesTheRunGrammar(TypedCommandCase):
    def test_the_direct_probes_commands_and_each_told_verb(self):
        covered = set()
        for sentence, command in command_rows():
            with self.subTest(sentence=sentence):
                instance = self._router()
                result = self._turn(instance, sentence)
                covered.add(command)
                self.assertEqual(self.dispatched, [("run_command", {"command": command})])
                self.assertNotEqual(result.source, "direct_answer")
        self.assertEqual(covered, set(READING_WORD))

