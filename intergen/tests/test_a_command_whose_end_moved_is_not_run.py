# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A command whose end Layer 0 moved is not run.

THE DEFECT. The run tool's readers cut a command from Layer 0's text and hand
it over as typed, and an edit of Layer 0's could move where the command ends:
"run touch im and then list the files" read "im" as "i'm", whose apostrophe
opened a quote that ran through the next request, so touch was handed that
request as its operands where the tool had refused the altered command
before; a newline Layer 0 collapsed no longer ended the command's line; and
"whats" read as "what's" made a boundary the person did not type. The kill
pattern took the whole request as its command, across a newline too.

THE RULE PINNED HERE. Where the command ends is read by the same cut, the
same splitter and the same reader, over the text as typed and over Layer 0's
text; a command whose end moved is not run, and the person is told where the
typed command ends. A command Layer 0 corrected without moving its end runs
as typed, and the kill pattern's command ends where a command to run ends. A
cut the builder did not make moves nothing (an output request's frame is read
whole, and the splitter cuts inside its quote), nor does the courtesy that
closes the request, and neither cut is recorded as the turn's decision.
"""

from __future__ import annotations

from unittest import mock

from intergen import glass
from intergen.decomposer import analyze_query
from intergen.interfaces.types import HardwareTierLevel
from intergen.tests.test_a_typed_command_reaches_the_run_grammar import TypedCommandCase

MOVED = (
    ("run touch im and then list the files", "touch"),
    ("run echo whats up and then run ls", "echo"),
    ("run echo dont stop, then tell me the time", "echo"),
    ("run echo dont and tell me the time", "echo"),
    ("run echo cant stop, what time is it?", "echo"),
    ("run echo hello\nlist the files", "echo"),
    ("run echo hello, whats up", "echo"),
    # The splitter's own split points read over the text as typed: no quote
    # there, so "and open" and ", open" begin a request of their own.
    ("run echo whats up and open firefox", "echo"),
    ("run echo im here, open firefox", "echo"),
    # The splitter's last resort over the text as typed, "first ... then":
    # Layer 0's apostrophe opens a quote there, and its text is not cut.
    ("run touch im first, then second", "touch"),
    ("kill 4242\nlist the files", "kill"),
    ("kill 4242, whats up", "kill"),
    ("kill dont and then list the files", "kill"),
)
AS_TYPED = (
    ("run echo dont", "echo dont"),
    ("run echo dont panic", "echo dont panic"),
    ("kill 4242", "kill 4242"),
    ("kill 4242 and then list the files", "kill 4242"),
    ("run echo what is up and then run ls", "echo what is up"),
    # The splitter's last resort, a "then" alone, cuts the same over both
    # texts: nothing moved, and the command before it runs.
    ("run echo first, then second", "echo first"),
    # An output request's frame is read whole; the splitter, which the
    # builder did not ask, cuts inside the quote over both texts alike.
    ("summarize the output of echo alpha 'x and then y'", "echo alpha 'x and then y'"),
)


def _ran(dispatched):
    return [arguments["command"] for name, arguments in dispatched if name == "run_command"]


class ACommandWhoseEndMovedIsNotRun(TypedCommandCase):
    def test_a_command_whose_end_moved_is_not_run(self):
        for ask, program in MOVED:
            with self.subTest(ask=ask):
                self._turn(self._router(), ask)
                ran = _ran(self.dispatched)
                self.assertEqual([c for c in ran if c.split()[0] == program], [], ran)

    def test_the_person_is_told_where_the_typed_command_ends(self):
        r = self._router()
        ask = "run touch im and then list the files"
        r._turn_typed_text = ask
        clause = r._semantic._normalize_input(ask)
        self.assertFalse(analyze_query(clause, HardwareTierLevel.TIER_2).needs_decomposition)
        built = r._build_arguments("run_command", clause)
        refused = r._not_as_typed("run_command", built)
        self.assertIsNotNone(refused, built)
        call, result = refused
        self.assertFalse(result.executed)
        self.assertEqual(result.outcome, "not_as_typed")
        self.assertIn("I read the command as `touch i'm and then list the files`", result.refusal)
        self.assertIn("as you typed it, the command reads `touch im`", result.refusal)

    def test_the_kill_command_read_from_layer_0s_text_ends_where_a_command_ends(self):
        # The refusal names the command Layer 0's text gave the kill pattern,
        # ended before the question its corrected word made, beside the
        # command as typed, which no question ends.
        result = self._turn(self._router(), "kill 4242, whats up")
        self.assertEqual(_ran(self.dispatched), [])
        self.assertIn("I read the command as `kill 4242`,", result.text)
        self.assertIn("as you typed it, the command reads `kill 4242, whats up`", result.text)

    def test_a_correction_that_moves_no_end_runs_as_typed(self):
        for ask, command in AS_TYPED:
            with self.subTest(ask=ask):
                self._turn(self._router(), ask)
                ran = _ran(self.dispatched)
                self.assertEqual(ran[:1], [command], ran)
                self.assertEqual([c for c in ran if c.startswith(command) and c != command], [], ran)

    def test_the_courtesy_that_closes_the_request_moves_no_end(self):
        # Inside a compound turn Layer 0 keeps the closing courtesy, and the
        # apostrophe it gives "whats" opens a quote through it: its command
        # runs on over "for me" alone, and the command as typed stands.
        self._turn(self._router(), "run printf marker and then please run echo x whats y for me")
        self.assertEqual(_ran(self.dispatched), ["printf marker", "echo x whats y"])

    def test_the_cut_over_both_texts_records_no_decision(self):
        # The turn's record holds the decisions the turn made: the router's
        # own verdict on this request, which it answered whole, and no
        # verdict of the check's cut over the text as typed.
        for ask in ("run touch im and then list the files",
                    "summarize the output of echo alpha 'x and then y'"):
            with self.subTest(ask=ask):
                rows = []
                with mock.patch.object(glass, "emit", lambda phase, event, **kw: rows.append(
                        (phase, event, kw.get("detail") or {}))):
                    self._turn(self._router(), ask)
                verdicts = [detail.get("is_compound") for phase, event, detail in rows
                            if (phase, event) == ("decision", "decompose")]
                self.assertEqual(verdicts, [False])
