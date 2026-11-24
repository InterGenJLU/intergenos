# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A pattern a run hands on as typed is told it is not expanded.

The run tool runs one command without a shell, so a word a shell would expand
("ls *.txt") reaches the program as typed and names no file. Nothing said so:
the run was made and its answer read as if the pattern had matched. The
person is now told, in one sentence shared with the final-mark refusal
(_without_a_shell): on the card of a held run, before consent
(review_with_pattern_note); in the reply of a run that was made
(unexpanded_pattern_note), at the route's exit and on the panel; and in the
run tool's description, which the model reads. A quoted or escaped pattern,
an operand with no pattern, the program's own word, a denied card and a run
that was not made carry no note.

The router, registry and matcher are real; every tool's execute is a recorder
and the model a stand-in (_Turns, the harness of
test_the_tool_route_reads_the_text_as_typed.py); no child process starts.
"""
import asyncio
import dataclasses
import unittest
from unittest import mock

from intergen import semantic
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall
from intergen.router import ConversationRouter
from intergen.tests.test_the_tool_route_reads_the_text_as_typed import _WS, _Turns
from intergen.tools.run_command import RunCommandTool
from intergen.web_server import ConnectionContext, WebServer

NOTE = ("It runs without a shell, so `{w}` is not expanded: the program is "
        "handed the words as typed. To act on the files it matches, type their "
        "names in the command; to mean the characters themselves, quote the word.")

# (command, the words a shell would expand and the run hands on as typed)
READER = (("ls *.txt", ("*.txt",)),
          ("rm *.txt", ("*.txt",)),
          ("ls file[12].txt", ("file[12].txt",)),
          ("ls b?.md", ("b?.md",)),
          ("ls *.txt *.txt b?.md", ("*.txt", "b?.md")),
          ('ls "*.txt"', ()),
          ("ls '*.txt'", ()),
          ("ls \\*.txt", ()),
          ('ls a"*"b', ()),
          ('ls "a b"*c', ('"a b"*c',)),
          ("ls report.txt", ()),
          ("ls {a,b}.txt", ()),
          ("ls ~/notes", ()),
          ("*.sh -x", ()),
          ("", ()))


@dataclasses.dataclass
class _Decision:
    reason: str
    # The registry's card of a call it holds before the call runs carries
    # this (DispatchDecision.held_before_run); the note joins that card alone.
    held_before_run: bool = True


def _call(command, call_id="model-1"):
    return ToolCall(name="run_command", arguments={"command": command},
                    call_id=call_id, source_of_request=Provenance.USER_DIRECT)


class _Cards:
    """A review surface that records each card's reason and answers ``answer``."""

    def __init__(self, answer="allow_once"):
        self.reasons, self.answer = [], answer

    def __call__(self, call, decision, *_a, **_k):
        self.reasons.append((call.name, dict(call.arguments or {}), decision.reason))
        return self.answer


def _bus(turn, *, locked, command=None, answer="allow_once"):
    """One turn on the bus: route(), the cards recorded."""
    turns = _Turns(locked=locked, command=command)
    cards = _Cards(answer)
    turns._review = cards
    result = turns.route(turn)
    return turns.runs, result.text or "", cards.reasons


def _panel(turn, call, *, answer="allow_once"):
    """One turn on the panel: route() with decide_only, then the panel's
    stream on the model's route; the panel's review surface recorded."""
    turns = _Turns(locked=False, call=lambda seen: call)
    router = turns.router
    conversation = router.new_conversation()
    server = WebServer(router=router, llm=router._llm, tools=router._tools,
                       governance=None)
    ws = _WS()
    ctx = ConnectionContext(client_id="c1", source_interface="web", ws=ws,
                            conversation=conversation)
    cards = _Cards(answer)

    async def card(_ctx, _turn_id, call, _risk_tier, decision, *_a, **_k):
        # The page's card, answered at once: the panel's own review bridge
        # (_make_web_review_callback) runs whole up to the card it renders.
        cards(call, decision)
        return {"allow_once": "approved", "deny": "denied"}[answer]
    server._render_review_card = card
    with mock.patch("subprocess.Popen", side_effect=OSError("no child process here")):
        decided = router.route(turn, decide_only=True, conversation=conversation)
        if decided.source == "llm_tools" and not decided.handled:
            asyncio.run(server._stream_llm_response(ctx, "t1", turn, decided))
    told = (decided.text or "") if decided.handled else "".join(
        m.get("token", "") for m in ws.sent if m.get("type") == "stream_token")
    ended = [m for m in ws.sent if m.get("type") == "stream_end"]
    final = (ended[-1].get("full_response") or "") if ended else ""
    return turns.runs, told + "\n" + str(final), cards.reasons, decided.source


class APatternOperandIsToldItIsNotExpanded(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch("intergen.wiki_retrieval.WikiRetrieval", lambda *a, **k: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_reader_names_each_word_a_shell_would_expand(self):
        for command, words in READER:
            with self.subTest(command=command):
                self.assertEqual(semantic.unexpanded_pattern_words(command), words)

    def test_a_run_made_on_each_posture_is_told_in_its_reply(self):
        for posture, locked, command, turn in (
                ("locked, the typed run", True, None, "run ls *.txt"),
                ("unlocked, the typed run", False, None, "run ls *.txt"),
                ("unlocked, the model's run", False, "ls *.txt",
                 "what is the output of ls *.txt")):
            with self.subTest(posture=posture):
                runs, told, _cards = _bus(turn, locked=locked, command=command)
                self.assertEqual(runs, ["ls *.txt"])
                self.assertIn(NOTE.format(w="*.txt"), told)

    def test_a_held_run_says_it_on_the_card_before_consent_and_in_the_reply(self):
        runs, told, cards = _bus("run rm *.txt", locked=False)
        self.assertEqual(runs, ["rm *.txt"])
        reasons = [reason for name, _a, reason in cards if name == "run_command"]
        self.assertEqual(len(reasons), 1)
        self.assertTrue(reasons[0].endswith(" | " + NOTE.format(w="*.txt")), reasons[0])
        self.assertIn(NOTE.format(w="*.txt"), told)

    def test_a_bare_command_the_model_proposes_is_told_on_its_card_and_reply(self):
        runs, told, cards = _bus("rm *.txt", locked=False, command="rm *.txt")
        self.assertEqual(runs, ["rm *.txt"])
        self.assertTrue(any(reason.endswith(NOTE.format(w="*.txt"))
                            for name, _a, reason in cards if name == "run_command"))
        self.assertIn(NOTE.format(w="*.txt"), told)

    def test_a_bracket_pattern_is_named_as_typed(self):
        runs, told, _cards = _bus("run ls notes[12].txt", locked=False)
        self.assertEqual(runs, ["ls notes[12].txt"])
        self.assertIn(NOTE.format(w="notes[12].txt"), told)

    def test_a_quoted_pattern_and_a_plain_operand_carry_no_note(self):
        for turn, command in (('run ls "*.txt"', 'ls "*.txt"'),
                              ("run ls report.txt", "ls report.txt")):
            with self.subTest(turn=turn):
                runs, told, cards = _bus(turn, locked=False)
                self.assertEqual(runs, [command])
                self.assertNotIn("not expanded", told)
                self.assertFalse(any("not expanded" in reason for _n, _a, reason in cards))

    def test_a_denied_card_says_it_before_consent_and_no_reply_note(self):
        runs, told, cards = _bus("run rm *.txt", locked=False, answer="deny")
        self.assertEqual(runs, [])
        self.assertTrue(any(reason.endswith(NOTE.format(w="*.txt"))
                            for name, _a, reason in cards if name == "run_command"))
        self.assertNotIn("not expanded", told)

    def test_a_run_that_was_not_made_carries_no_note(self):
        from intergen.router import unexpanded_pattern_note
        call = _call("ls *.txt")
        from intergen.interfaces.types import ToolResult
        made = ToolResult(call_id="model-1", name="run_command", content="x", success=True)
        refused = ToolResult(call_id="model-1", name="run_command", content="x",
                             success=False, executed=False, outcome="denied")
        self.assertEqual(unexpanded_pattern_note([call], [made]), NOTE.format(w="*.txt"))
        self.assertIsNone(unexpanded_pattern_note([call], [refused]))
        self.assertIsNone(unexpanded_pattern_note([call], []))

    def test_the_panels_model_built_run_is_told_in_its_reply_and_on_its_card(self):
        for command in ("ls *.txt", "rm *.txt"):
            with self.subTest(command=command):
                runs, told, cards, source = _panel(
                    f"what is the output of {command}", _call(command))
                self.assertEqual(source, "llm_tools")
                self.assertEqual(runs, [command])
                self.assertIn(NOTE.format(w="*.txt"), told)
                if command.startswith("rm"):
                    self.assertTrue(any(reason.endswith(NOTE.format(w="*.txt"))
                                        for name, _a, reason in cards
                                        if name == "run_command"))

    def test_the_panel_tells_no_note_for_a_plain_or_quoted_run(self):
        for command in ("ls report.txt", 'ls "*.txt"'):
            with self.subTest(command=command):
                runs, told, _cards, _source = _panel(
                    f"what is the output of {command}", _call(command))
                self.assertEqual(runs, [command])
                self.assertNotIn("not expanded", told)

    def test_the_card_says_it_once_when_two_surfaces_join_it(self):
        # The route's surface joins the sentence and the panel's own review
        # bridge joins it again: the card carries it once.
        from intergen.router import pattern_note_on_decision, review_with_pattern_note
        seen = []

        def bridge(call, decision):
            seen.append(pattern_note_on_decision(call, decision).reason)
            return "allow_once"
        review_with_pattern_note(bridge)(_call("rm *.txt"), _Decision("held for review"))
        self.assertEqual(seen, ["held for review | " + NOTE.format(w="*.txt")])

    def test_the_final_mark_refusal_keeps_its_words(self):
        self.assertEqual(
            ConversationRouter._final_mark_why("ls *.tx", ("ls *.tx?", "ls *.tx")),
            "the `?` right after its last word can be part of that word as well as "
            "end your question, so it can also be read as `ls *.tx?`. It runs "
            "without a shell, so neither reading's pattern is expanded: the program "
            "is handed the words as typed. To say which, quote the last word, with "
            "the `?` inside the quotes or after them")

    def test_the_run_tools_description_says_patterns_are_not_expanded(self):
        self.assertIn("Patterns such as *.txt are not expanded: the program is "
                      "handed the words as typed", RunCommandTool().description)
        # A pattern the program matches itself is handed to it as it must be:
        # the sentence never steers a find -name or a grep --include away.
        self.assertIn("a pattern the program matches itself, as find -name and "
                      "grep --include, is handed to it as it must be",
                      RunCommandTool().description)


if __name__ == "__main__":
    unittest.main()
