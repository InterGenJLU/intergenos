# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A quoted operand stays whole even when its words describe a purpose."""
from intergen.tests.test_a_purpose_clause_naming_the_commands_own_reading_is_one_request import (
    TOLD)
from intergen.tests.test_a_typed_command_reaches_the_run_grammar import TypedCommandCase


READINGS = {
    "hostname": "hostname",
    "uptime": "how long it has been up",
    "df -h": "disk space",
}
PURPOSE_WORDS = (
    "to see the reading",
    "in order to see the reading",
    "so that I can see the reading",
)
RECORDED = (
    'hostname "x to check my hostname"',
    "hostname 'x to check my hostname'",
    'uptime "x to check how long it has been up"',
    'df -h "x to check my disk space"',
    'hostname "x so that I can see it"',
)


def quoted_operand_cases():
    """The command, quote state and request for each operand position."""
    for program, reading in READINGS.items():
        clauses = ["to " + (f"tell me my {reading}" if verb == "tell"
                            else f"{verb} my {reading}") for verb in TOLD]
        for clause in (*clauses, *PURPOSE_WORDS):
            for quote in ("'", '"'):
                for closed in (True, False):
                    operand = quote + "x " + clause + (quote if closed else "")
                    for operands in ((operand, "alpha", "omega"),
                                     ("alpha", "omega", operand),
                                     ("alpha", operand, "omega")):
                        command = program + " " + " ".join(operands)
                        yield "run " + command, command, closed
    for command in RECORDED:
        yield "run " + command, command, True


class AQuotedOperandStaysInTheTypedCommand(TypedCommandCase):
    def test_every_quoted_operand_is_kept_by_the_builder(self):
        instance = self._router()
        for sentence, command, closed in quoted_operand_cases():
            with self.subTest(sentence=sentence, closed=closed):
                self.assertEqual(instance._build_arguments("run_command", sentence),
                                 {"command": command})

    def test_the_recorded_commands_reach_dispatch_whole(self):
        for command in (*RECORDED, 'hostname "x to check my hostname',
                        "df -h 'x to check my disk space"):
            with self.subTest(command=command):
                instance = self._router()
                self._turn(instance, "run " + command)
                self.assertEqual(self.dispatched, [("run_command", {"command": command})])
