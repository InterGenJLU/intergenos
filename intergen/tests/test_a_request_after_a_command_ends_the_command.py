# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A request of its own after a command to run ends the command.

THE DEFECT. Each of the splitter's split points begins a request of its own,
but the run grammar's boundary ended the command at none of them, and a
prohibition inside the command's operands ("echo do not stop") opened the
splitter's negation scope, which kept the request in the command's clause:
"run echo do not stop, then tell me the time" ran echo with the request as
its arguments, and the answer read echo's output as the time.

THE RULE PINNED HERE. The splitter and the run grammar read their split
points from one table: at each, with the verb or question word it needs, the
command ends, runs as typed, and the request after it is its own, with a
prohibition in the command's operands or without one. A comma, an and or a
then of the command's own that none follows, and any quoted one, ends nothing.
"""

from __future__ import annotations

from intergen.decomposer import analyze_query, command_before_purpose, split_compound
from intergen.interfaces.types import HardwareTierLevel
from intergen.request_frames import read_request_frame
from intergen.tests.test_a_typed_command_reaches_the_run_grammar import TypedCommandCase

# Every split point of the splitter's, after a command whose operands hold a
# prohibition and after one whose operands hold none.
SPLIT_POINTS = (
    ", then tell me the time", " and then list the files", " and tell me the time",
    " and tell me what it says", " and open firefox", " and what time is it", ", open firefox",
    " after that list the files", " additionally list the files", " and also list the files",
    " then list the files", " then also list the files",
)
# The request each split point begins, as the splitter hands it on.
REQUESTS = dict(zip(SPLIT_POINTS, (
    "tell me the time", "list the files", "tell me the time", "tell me what it says",
    "open firefox", "what time is it", "open firefox", "list the files", "list the files",
    "list the files", "list the files", "list the files")))
ITS_RESULT = " and tell me what it says"
COMMANDS = ("echo do not stop", "echo never stop", "echo hello")
ENDED = tuple((f"run {command}{tail}", command) for command in COMMANDS for tail in SPLIT_POINTS)
WHOLE = (
    "run echo salt and pepper",
    "run echo now and then",
    "run echo do not panic",
    "run echo 'x, then tell me'",
    "run git commit -m 'fix it and then test'",
    "run awk -F, '{print $1}' data.csv",
    "run sort -t, -k2 data.csv",
    'run echo "and tell me the time"',
    "run grep -c 'tell me' notes.txt",
)


def _ran(dispatched):
    return [arguments["command"] for name, arguments in dispatched if name == "run_command"]


class ARequestAfterACommandEndsIt(TypedCommandCase):
    def test_the_splitter_and_the_run_grammar_end_it_at_the_same_point(self):
        for ask, command in ENDED:
            with self.subTest(ask=ask):
                split = analyze_query(ask, HardwareTierLevel.TIER_2)
                if ask.endswith(ITS_RESULT):
                    # The wish to see what the command prints is no request of
                    # its own: one request, and its command ends at that point.
                    self.assertFalse(split.needs_decomposition, ask)
                    self.assertEqual(read_request_frame(ask).text, f"run {command}")
                    continue
                self.assertTrue(split.needs_decomposition, ask)
                self.assertEqual(split.sub_queries[0], f"run {command}")

    def test_the_parts_are_the_ones_the_splitter_hands_on(self):
        # Both parts are handed on as the splitter hands on the parts it cuts
        # there: the request without the full stop that closed the sentence,
        # with a prohibition in the command or without one ("Run lpstat -p -d
        # to check my printers, then tell me in one sentence what it
        # printed." kept its full stop once its command ended at "then").
        for command in COMMANDS:
            for tail in SPLIT_POINTS:
                ask = f"run {command}{tail}."
                with self.subTest(ask=ask):
                    self.assertEqual(split_compound(ask), [f"run {command}", REQUESTS[tail]])

    def test_the_run_grammar_ends_the_command_where_the_request_begins(self):
        for ask, command in ENDED:
            with self.subTest(ask=ask):
                self.assertEqual(command_before_purpose(ask[len("run "):]), command)

    def test_the_command_runs_as_typed_and_the_request_is_its_own(self):
        for ask, command in ENDED:
            with self.subTest(ask=ask):
                self._turn(self._router(), ask)
                ran = _ran(self.dispatched)
                self.assertEqual(ran[:1], [command], ran)
                self.assertEqual([c for c in ran if c.startswith(command) and c != command], [], ran)

    def test_an_and_a_then_or_a_comma_of_the_commands_own_ends_nothing(self):
        for ask in WHOLE:
            with self.subTest(ask=ask):
                self._turn(self._router(), ask)
                self.assertEqual(self.dispatched, [("run_command", {"command": ask[len("run "):]})])
