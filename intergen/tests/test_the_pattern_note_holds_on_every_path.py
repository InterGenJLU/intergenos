# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The pattern note holds on every path that tells it, and only there.

The second reading of the pattern note found five places where the paths
that tell it part ways:

(1) the panel's result-owned answer (a run whose content was withheld) ended
    before the reply's note was joined, so a run the bus tells was not told on
    the panel;
(2) the note was joined to every card the review surface was shown, the card
    an ingress scan shows after a call RAN among them; it belongs on the card
    of a run held before it runs alone;
(3) the panel asked the router's as-typed gate through getattr with a
    default and dispatched the call ungated when the gate was absent; it now
    asks the gate directly, so a router without one fails the turn closed;
(4) the panel's review bridge joined the note before its fail-closed try, so a
    failure there escaped the bridge; it is inside the try;
(5) a list of pattern words read "`*.txt`, `*.md` are not expanded", and the
    reader split a command at any Unicode blank, where the run tool's shlex
    splits at the ASCII blanks alone: the list reads "`*.txt` and `*.md`", and
    the reader splits where the tool splits.

The router, registry and matcher are real; every tool's execute is a recorder
and the model a stand-in (the harness of
test_a_pattern_operand_is_told_it_is_not_expanded.py); no child process starts.
"""
import asyncio
import shlex
import unittest
from unittest import mock

from intergen import semantic
from intergen.interfaces.provenance import DispatchDecision, Provenance
from intergen.router import ConversationRouter, _pattern_words_sentence, pattern_note_on_decision
from intergen.tests.test_a_pattern_operand_is_told_it_is_not_expanded import (
    NOTE, _bus, _call, _panel)
from intergen.tests.test_the_tool_route_reads_the_text_as_typed import _WS, _Turns
from intergen.tool_registry import REVIEW_FAILED
from intergen.web_server import ConnectionContext, WebServer

_RECORDER = _Turns._recorder


def _recording(made, *, withheld=False):
    """_Turns' recorder, each run's command appended to ``made``; with
    ``withheld``, a run's result says its content was withheld."""
    def recorder(self, name):
        execute = _RECORDER(self, name)

        def run(arguments):
            if name == "run_command":
                made.append((arguments or {}).get("command"))
            result = execute(arguments)
            if withheld and name == "run_command":
                result.content_withheld = True
                result.withheld_reason = "The output was withheld for this test."
            return result
        return run
    return recorder


class ThePatternNoteHoldsOnEveryPath(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch("intergen.wiki_retrieval.WikiRetrieval", lambda *a, **k: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_1_a_withheld_run_is_told_on_the_panel_as_on_the_bus(self):
        made = []
        with mock.patch.object(_Turns, "_recorder", _recording(made, withheld=True)):
            _runs, bus_told, _cards = _bus("run ls *.txt", locked=False)
            runs, told, _cards, source = _panel("what is the output of ls *.txt", _call("ls *.txt"))
        self.assertIn(NOTE.format(w="*.txt"), bus_told)
        self.assertEqual(source, "llm_tools")
        self.assertEqual(runs, ["ls *.txt"])
        self.assertIn("withheld", told)
        self.assertIn(NOTE.format(w="*.txt"), told)

    def test_2_the_note_joins_no_card_shown_after_a_call_ran(self):
        # The card an ingress scan shows after a call ran is built from the
        # call's own decision with the scan's reason (tool_registry.py).
        after = DispatchDecision(
            action="execute", effective_provenance=Provenance.USER_DIRECT,
            needs_pkexec=False,
            reason="Sentinel ingress scan flagged the returned content: a test")
        self.assertIs(pattern_note_on_decision(_call("ls *.txt"), after), after)

    def test_3_a_panel_whose_router_has_no_gate_runs_nothing(self):
        made = []
        failed = None
        with mock.patch.object(_Turns, "_recorder", _recording(made)), \
                mock.patch.object(ConversationRouter, "model_call_refused", None):
            try:
                _panel("what is the output of ls notes.txt", _call("ls notes.txt"))
            except Exception as exc:  # noqa: BLE001 — a turn that fails closed may raise
                failed = exc
        self.assertEqual(made, [], f"the call was dispatched ungated (the turn raised {failed!r})")

    def test_4_the_bridge_fails_closed_when_the_note_cannot_be_joined(self):
        turns = _Turns(locked=False)
        router = turns.router
        server = WebServer(router=router, llm=router._llm, tools=router._tools, governance=None)
        ctx = ConnectionContext(client_id="c1", source_interface="web", ws=_WS(),
                                conversation=router.new_conversation())
        loop = asyncio.new_event_loop()
        self.addCleanup(loop.close)
        bridge = server._make_web_review_callback(ctx, "t1", loop)
        held = DispatchDecision(action="hold_for_review",
                                effective_provenance=Provenance.USER_DIRECT,
                                needs_pkexec=False, reason="held for review")
        with mock.patch("intergen.web_server.pattern_note_on_decision",
                        side_effect=RuntimeError("the note could not be joined")):
            try:
                answer = bridge(_call("rm *.txt"), held)
            except RuntimeError as exc:
                self.fail(f"the failure escaped the bridge's fail-closed try: {exc!r}")
        self.assertEqual(answer, REVIEW_FAILED)

    def test_5_a_list_of_pattern_words_reads_a_and_b(self):
        self.assertIn("`*.txt` and `*.md` are not expanded",
                      _pattern_words_sentence(("*.txt", "*.md")))
        self.assertIn("`a*`, `b*` and `c*` are not expanded",
                      _pattern_words_sentence(("a*", "b*", "c*")))
        self.assertIn("`*.txt` is not expanded", _pattern_words_sentence(("*.txt",)))

    def test_5_the_reader_splits_a_command_where_the_run_tool_splits_it(self):
        for command in ("ls a *.txt", "ls *.txt", "ls a b*", "ls\t*.txt\n*.md"):
            with self.subTest(command=command):
                words = shlex.split(command)
                told = tuple(word for word in words[1:] if set(word) & set("*?["))
                self.assertEqual(semantic.unexpanded_pattern_words(command), told)


if __name__ == "__main__":
    unittest.main()
