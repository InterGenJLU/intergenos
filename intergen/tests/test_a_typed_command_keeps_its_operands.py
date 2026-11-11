# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A typed command and its operands take precedence over phrase selection."""
import unittest

from intergen.tests.test_a_purpose_clause_naming_the_commands_own_reading_is_one_request import (
    _keyword_table)
from intergen.tests.test_a_typed_command_reaches_the_run_grammar import TypedCommandCase


OPERANDS = {
    "cat /etc/os-release": " /etc/hostname",
    "date": " -u",
    "df -h": " /home",
    "free -h": " -t",
    "hostname": " --fqdn",
    "hostnamectl": " status",
    "lpstat -p": " -d",
    "lsblk": " -f",
    "lscpu": " --extended",
    "lspci": " -v",
    "lsusb": " -v",
    "ps -eo pcpu,pmem,comm --sort=-pcpu --no-headers": " -A",
    "ps aux": " --sort=-pid",
    "uname -m": " -s",
    "uname -r": " -s",
    "uptime": " -s",
}
QUOTED = (
    'echo "to see the time"',
    'grep -r "so that" /etc',
    'printf \'%s\\n\' "in order to"',
)


def commands_with_operands():
    commands = set(command for command in _keyword_table().values() if command)
    if commands != set(OPERANDS):
        raise AssertionError("the operand controls must cover the selector's commands")
    for command in sorted(commands):
        yield command
        yield command + OPERANDS[command]


class TheTypedCommandKeepsItsOperands(TypedCommandCase):
    def test_every_selector_command_with_and_without_extra_operands(self):
        for command in commands_with_operands():
            with self.subTest(command=command):
                instance = self._router()
                self._turn(instance, "run " + command)
                self.assertEqual(self.dispatched, [("run_command", {"command": command})])

    def test_a_file_operand_does_not_select_another_program(self):
        instance = self._router()
        self._turn(instance, "run cat /etc/hostname")
        self.assertEqual(self.dispatched, [("run_command", {"command": "cat /etc/hostname"})])

    def test_quoted_purpose_words_stay_operands(self):
        for command in QUOTED:
            with self.subTest(command=command):
                instance = self._router()
                self._turn(instance, "run " + command)
                self.assertEqual(self.dispatched, [("run_command", {"command": command})])


if __name__ == "__main__":
    unittest.main()
