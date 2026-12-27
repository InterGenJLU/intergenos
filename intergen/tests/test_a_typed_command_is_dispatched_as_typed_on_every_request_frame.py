# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A command typed for the run tool is dispatched as typed, on every request
frame and every dispatch path: Layer 0's corrections serve matching only.

Layer 0 (SemanticMatcher._normalize_input) corrects words and collapses
whitespace, protecting a quoted span only after a run introducer, so an output
request ("what does echo "x   y" print") and any unquoted operand ("run cat
memroy") reached the run tool altered. The command is now cut from the turn's
text as typed, and a typed read that is not the one reading of that text is
not run: the person is told what was read.
"""
import ast
import inspect
import threading
from types import SimpleNamespace
from unittest import mock

from intergen import router as router_module
from intergen.router import RouteResult
from intergen.semantic import SemanticMatcher
from intergen.tests.test_a_typed_command_reaches_the_run_grammar import TypedCommandCase


FRAMES = ("run {c}", "execute {c}", "shell {c}", "$ {c}", "please run {c} for me",
          "what does {c} print", "summarize the output of {c}",
          "could you interpret the output of {c} on this machine")
OPERANDS = ('"x   y"', "'x\ty'", '"x memroy y"', "'x dont y'", '"x\ny"',
            "'x and then y'", '"x Whats Y"', '"x   y', "'x dont y", '"x Whats Y',
            "x   y", "x\ty", "x memroy y", "x dont y", "x Whats Y")
UNQUOTED = ("x   y", "x\ty", "x memroy y", "x dont y", "x Whats Y")


def _typed(frame, operand):
    """The command as typed: an unclosed operand after a typed introducer runs
    through the end of the request (command_quote_spans' rule)."""
    command = "echo alpha " + operand
    if frame.startswith("please run") and operand.count(operand[0]) == 1 \
            and operand[0] in "'\"":
        return command + " for me"
    return command


class ATypedCommandIsDispatchedAsTyped(TypedCommandCase):
    def _stand_in_the_embedding_stage(self, instance):
        instance._try_keyword_match = lambda *a, **k: RouteResult(handled=False)
        instance._semantic._match_embeddings = lambda q: SimpleNamespace(
            intent_id="run_command", tool_name="run_command", score=0.99)

    def test_every_request_frame_dispatches_the_command_as_typed(self):
        for frame in FRAMES:
            for operand in OPERANDS:
                with self.subTest(frame=frame, operand=operand):
                    self._turn(self._router(), frame.format(c="echo alpha " + operand))
                    self.assertEqual(self.dispatched,
                                     [("run_command", {"command": _typed(frame, operand)})])

    def test_the_embedding_stage_and_the_decomposer_dispatch_it_as_typed(self):
        for frame in FRAMES[::2]:
            for operand in OPERANDS[::2]:
                for path in ("semantic", "compound"):
                    if path == "compound" and "\n" in operand and "output" in frame:
                        # Inside a compound the run introducer keeps the quoted
                        # newline, and the output request's frame reads one line:
                        # the clause is the model's, before and after this change.
                        continue
                    with self.subTest(frame=frame, operand=operand, path=path):
                        instance = self._router()
                        ask = frame.format(c="echo alpha " + operand)
                        expected = [("run_command", {"command": _typed(frame, operand)})]
                        if path == "semantic":
                            self._stand_in_the_embedding_stage(instance)
                        else:
                            ask = "run printf marker and then " + ask
                            expected.insert(0, ("run_command", {"command": "printf marker"}))
                        self._turn(instance, ask)
                        self.assertEqual(self.dispatched, expected)

    def test_an_unclosed_operand_keeps_its_trailing_blanks(self):
        # An unclosed operand at the end of the request runs through its end,
        # the blanks with it, on every path (the first author's rows of
        # trailing blanks, dispatched as typed at the base).
        for lead in ("", "please "):
            for quote in ("'", '"'):
                command = f"echo alpha omega {quote}x  "
                for path in ("direct", "semantic", "compound"):
                    with self.subTest(lead=lead, quote=quote, path=path):
                        instance = self._router()
                        ask = f"{lead}run {command}"
                        expected = [("run_command", {"command": command})]
                        if path == "semantic":
                            self._stand_in_the_embedding_stage(instance)
                        elif path == "compound":
                            ask = "run printf marker and then " + ask
                            expected.insert(0, ("run_command", {"command": "printf marker"}))
                        self._turn(instance, ask)
                        self.assertEqual(self.dispatched, expected)

    def test_a_reentry_runs_the_command_as_it_was_shown(self):
        # The one read its turn's text does not hold that is handed over: the
        # follow-up reader's "run <the command shown earlier>".
        for shown in ("cat alpha 'x   y'", "cat alpha x memroy y", 'cat "x dont y" omega'):
            for reply in ("run that command", "run it"):
                with self.subTest(shown=shown, reply=reply):
                    instance = self._router()
                    instance._append_history("how would I print that?",
                                             f"You could run `{shown}` to see it.")
                    self._turn(instance, reply)
                    self.assertEqual(self.dispatched, [("run_command", {"command": shown})])

    def test_a_typed_read_that_is_not_the_text_as_typed_is_not_run(self):
        # The hand-over's check, on each path, with the builder's cut stood
        # aside (the builder hands on what it read from the normalized text).
        original = router_module.ConversationRouter._typed_command

        def uncut(instance, command, clause, reader):
            original(instance, command, clause, reader)
            return command

        for path, ask in (("direct", "run echo alpha x dont y"),
                          ("direct", 'what does echo "x   y" print'),
                          ("semantic", "run cat alpha x memroy y"),
                          ("compound", "run printf marker and then run echo alpha x Whats Y")):
            with self.subTest(path=path, ask=ask), \
                    mock.patch.object(router_module.ConversationRouter, "_typed_command", uncut):
                instance = self._router()
                if path == "semantic":
                    self._stand_in_the_embedding_stage(instance)
                result = self._turn(instance, ask)
                runs = [args["command"] for name, args in self.dispatched]
                self.assertEqual(runs, ["printf marker"] if path == "compound" else [])
                self.assertIn("I read the command as", result.text)
                self.assertIn("that is not what you typed", result.text)

    def test_a_text_that_holds_the_command_two_ways_runs_neither(self):
        instance = self._router()
        result = self._turn(instance, "run echo memroy and then run echo memory")
        self.assertEqual(self.dispatched, [])
        self.assertIn("typed more than one way", result.text)

    def test_a_typed_hand_over_with_no_text_as_typed_is_not_run(self):
        instance = self._router()
        call, result = instance._execute_tool_for_intent("run_command", "run echo hello")
        self.assertEqual(self.dispatched, [])
        self.assertFalse(result.executed)
        self.assertEqual(result.outcome, "not_as_typed")
        self.assertIn("no text as you typed it", result.refusal)

    def test_a_later_turn_cannot_read_an_earlier_turns_text(self):
        instance = self._router()
        self._turn(instance, "run cat alpha memroy")
        self._turn(instance, "run cat alpha memory")
        self.assertEqual(self.dispatched, [("run_command", {"command": "cat alpha memroy"}),
                                           ("run_command", {"command": "cat alpha memory"})])
        self.assertEqual(instance._turn_typed_text, "run cat alpha memory")
        seen = []
        other = threading.Thread(target=lambda: seen.append(instance._turn_typed_text))
        other.start()
        other.join()
        self.assertEqual(seen, [None])

    def test_the_text_as_typed_is_read_only_by_the_cut_and_the_model_route_and_written_once(self):
        # The turn's text as typed is read by the typed readers' cut and by the
        # model route (the question the llm_tools entry's act hands the model, a
        # clause's or a reply tail's run of it, and the check on the model's
        # call), and by the held offer that distinguishes a request to revert
        # from an update. A search detail must be the whole reply as typed.
        # Only the ladder's opening writes it. The hand-over's
        # check reads the cut's note of it. Beside them the floor on a call that
        # leaves the machine reads it, and only as the argument of clause_residue,
        # _asked_clauses or turn_clauses (whether a call is held, where a held search's own
        # target ends, which typed clauses a follow-up's reader read whole, and
        # whether an address question says more than the question, which its
        # offer goes by) or of offered_tool_schemas: a check that holds a call,
        # never the text a call is built from. The offer of a call the model made reads it too,
        # for the words it is told in (offer_a_held_model_call).
        source = inspect.getsource(router_module)
        uses, through_a_check = {}, {}
        package_checks = []
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.FunctionDef):
                checked = set()
                # The package builder reads the original punctuation only to
                # reject a request inside quoted or supplied text.
                for branch in ast.walk(node):
                    if not isinstance(branch, ast.If) or not isinstance(branch.test, ast.BoolOp):
                        continue
                    guard = branch.test.values[-1]
                    if (isinstance(branch.test.op, ast.And) and isinstance(guard, ast.Call)
                            and isinstance(guard.func, ast.Name) and guard.func.id == "_package_act_in_text"
                            and len(branch.body) == 1 and isinstance(branch.body[0], ast.Return)
                            and isinstance(branch.body[0].value, ast.Constant) and branch.body[0].value.value is None):
                        for arg in ast.walk(guard):
                            if isinstance(arg, ast.Attribute) and arg.attr == "_turn_typed_text":
                                package_checks.append(node.name)
                                checked.add(id(arg))
                for call in ast.walk(node):
                    if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) \
                            and call.func.id in ("clause_residue", "_asked_clauses", "turn_clauses",
                                                 "offered_tool_schemas"):
                        checked.update(id(n) for arg in call.args for n in ast.walk(arg))
                for inner in ast.walk(node):
                    if isinstance(inner, ast.Attribute) and inner.attr == "_turn_typed_text":
                        if isinstance(inner.ctx, ast.Store):
                            uses.setdefault(node.name, set()).add("write")
                        elif id(inner) in checked:
                            through_a_check.setdefault(node.name, set()).add("read")
                        else:
                            uses.setdefault(node.name, set()).add("read")
        self.assertEqual(package_checks, ["_built_arguments"])
        self.assertEqual(set(through_a_check),
                         {"_built_arguments", "_claim_llm_tools", "_run_staged_action", "_run_fixed_command",
                          "_execute_tool_for_intent", "_offer_the_held_call", "_try_llm_tools",
                          "_turn_reach", "_act_referent_gap_resolved", "_act_pro_verb_resolved",
                          "_act_typed_command_re_entry", "_act_follow_up_re_entry",
                          "_address_read_here"})
        self.assertEqual(uses, {"_ladder_opening": {"write"}, "_act_llm_tools_route": {"read"},
                                "_typed_command": {"read"},
                                "_typed_arguments": {"read"}, "_typed_search": {"read"},
                                "_search_with_detail": {"read"},
                                "_text_as_typed": {"read"},
                                "_model_call_not_as_typed": {"read"},
                                "offer_a_held_model_call": {"read"}})

    def test_layer_0_is_read_word_for_word_by_the_cut(self):
        # Every text Layer 0 normalizes is found again in the text as typed:
        # the cut models each change Layer 0 makes.
        from intergen.semantic import typed_command_spans
        for frame in FRAMES:
            for operand in OPERANDS + ("x, memroy. dont? y", "WHATS   Up"):
                typed = frame.format(c="echo alpha " + operand)
                with self.subTest(typed=typed):
                    normalized = SemanticMatcher._normalize_input(typed)
                    self.assertTrue(typed_command_spans(normalized, typed), normalized)
        self.assertEqual(typed_command_spans("echo don't", "run echo dont"),
                         frozenset({"echo dont"}))
        self.assertEqual(typed_command_spans("cat memory", "run cat memory"),
                         frozenset({"cat memory"}))
        self.assertEqual(typed_command_spans("ls", "uname -a"), frozenset())
        # Blanks after the last word are the person's only when the command
        # was read with them.
        self.assertEqual(typed_command_spans("run echo 'x  ", "run echo 'x  "),
                         frozenset({"run echo 'x  "}))
        self.assertEqual(typed_command_spans("run ls", "run ls  "), frozenset({"run ls"}))

    def test_an_ordinary_question_is_still_corrected_for_matching(self):
        self.assertEqual(SemanticMatcher._normalize_input("whats   my hostnam"),
                         "what's my hostname")
        for unquoted in UNQUOTED:
            with self.subTest(unquoted=unquoted):
                self.assertNotEqual(SemanticMatcher._normalize_input("run echo " + unquoted),
                                    "run echo " + unquoted)
