# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The record of what ran says whether each run succeeded.

The record kept each run's tool, its command line and what it returned, and
nothing of whether it succeeded: a write that failed with "Write failed:
[Errno 13] Permission denied" stood on it as a run like any other, and a
reader could tell the two apart only by a failure mark in the text, which
most tools' failures do not carry. Each run now keeps its tool's own word
(ExecutedOutput.success): False when the result says the run failed, True
when a tool whose results say so says it succeeded, and None, not known, for
a result that cannot say: an external handler's text, which the registry
records as a success whatever it says. Every place a result comes back from
the registry writes it.
"""

from __future__ import annotations

import ast
import asyncio
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from intergen import conversation_state
from intergen.conversation_state import ConversationState, ExecutedOutput
from intergen.interfaces.types import Provenance, ToolCall, ToolResult
from intergen.llm import LLMResponse
from intergen.router import RouteResult
from intergen.tests.test_truth_screens import (
    _model,
    _model_answers_it,
    _RecordingWS,
    _router,
)
from intergen.tool_registry import ToolRegistry
from intergen.tools.manage_packages import SEQUENCE_COMMAND_LINE, SEQUENCE_NOT_RUN
from intergen.web_server import ConnectionContext, WebServer

PACKAGE = Path(__file__).resolve().parents[1]


def _call(name, **arguments):
    return ToolCall(name=name, arguments=arguments,
                    source_of_request=Provenance.USER_DIRECT)


def _result(name, content, success):
    return ToolResult(call_id="", name=name, content=content, success=success)


def _recorded(call, result):
    state = ConversationState()
    state.record_execution(result, call)
    return state.executed_outputs


NOTES = _call("write_file", path="/home/u/notes.txt", content="x")
WRITE_FAILED = _result(
    "write_file", "Write failed: [Errno 13] Permission denied: '/home/u/notes.txt'",
    False)
WROTE = _result("write_file", "Wrote 1 byte to /home/u/notes.txt", True)
EXTERNAL = _call("mcp_files_write", path="/home/u/notes.txt")
UPDATE = _call("manage_packages", action="update")
DATE = _call("run_command", command="date")
DATE_FAILED = _result("run_command", "date: invalid date\n[exit code: 1]", False)
DATE_RAN = _result("run_command", "Wed Nov  4 09:00:00 CST 2026", True)


def _update(*lines, success):
    return _result("manage_packages", "\n".join(lines), success)


class EachRunKeepsItsToolsWordTests(unittest.TestCase):

    def test_a_run_keeps_whether_it_succeeded(self):
        for result, word in ((WRITE_FAILED, False), (WROTE, True),
                             (DATE_FAILED, False), (DATE_RAN, True)):
            with self.subTest(content=result.content):
                self.assertEqual([run.success for run in _recorded(NOTES, result)],
                                 [word])

    def test_a_result_that_cannot_say_is_recorded_as_not_known(self):
        # An external handler's text is recorded as a success whatever it
        # says; its failure, the handler raising, is the registry's own word.
        self.assertIsNone(_recorded(EXTERNAL, _result(
            "mcp_files_write", "wrote /home/u/notes.txt", True))[0].success)
        self.assertIs(_recorded(EXTERNAL, _result(
            "mcp_files_write", "Error: connection reset by peer", False))[0].success,
            False)
        said_nothing = SimpleNamespace(
            name="write_file", content="Wrote 1 byte", executed=True,
            blocked=False, model_summary=None, success="yes")
        self.assertIsNone(_recorded(NOTES, said_nothing)[0].success)

    def test_a_run_recorded_without_its_word_is_not_known(self):
        self.assertIsNone(ExecutedOutput("run_command", "date", ("x",)).success)

    def test_a_sequence_keeps_each_commands_word(self):
        # The update stops at its first command that fails: a refresh that ran
        # before a failed upgrade succeeded.
        sync = SEQUENCE_COMMAND_LINE + "pkm sync"
        upgrade = SEQUENCE_COMMAND_LINE + "pkm upgrade --all --yes"
        for name, result, runs in (
                ("the upgrade failed", _update(
                    sync, "Package index updated.", upgrade,
                    "[stderr] error: download failed", "[exit code: 1]",
                    success=False),
                 [("pkm sync", True), ("pkm upgrade --all --yes", False)]),
                ("the refresh failed", _update(
                    sync, "[stderr] error: mirror unreachable", "[exit code: 1]",
                    SEQUENCE_NOT_RUN + "pkm upgrade --all --yes", success=False),
                 [("pkm sync", False)]),
                ("both succeeded", _update(
                    sync, "Package index updated.", upgrade,
                    "All packages are up to date.", success=True),
                 [("pkm sync", True), ("pkm upgrade --all --yes", True)])):
            with self.subTest(name):
                self.assertEqual([(run.command, run.success)
                                  for run in _recorded(UPDATE, result)], runs)


def _console(result):
    """A real router whose registry returns `result` for every call, and whose
    model answers every completion with "It ran." (a synthesis, never a call)."""
    router = _router()
    router._tools.execute = mock.Mock(return_value=result)
    router._llm.chat, _seen = _model(*["It ran."] * 5)
    router._llm.continue_after_tool_call = mock.Mock(
        return_value=LLMResponse(text="It ran.", model="local"))
    return router


def _browser(router):
    server = WebServer(router=router, llm=router._llm, tools=router._tools,
                       governance=None)
    ctx = ConnectionContext(client_id="c1", source_interface="web",
                            ws=_RecordingWS(),
                            conversation=router.new_conversation())
    return server, ctx


def _staged_action(result):
    router = _console(result)
    with mock.patch("intergen.router.glass.emit"):
        router._run_staged_action("date")
    return router._conv.executed_outputs


def _fixed_command(result):
    router = _console(result)
    with mock.patch("intergen.router.glass.emit"):
        router._run_fixed_command("date", keep_failed=True)
    return router._conv.executed_outputs


def _model_call(result):
    router = _console(result)
    router._llm.stream_with_tools = lambda messages, **_: iter([DATE])
    with mock.patch("intergen.router.glass.emit"), _model_answers_it():
        router.route("Run date for me, please.")
    return router._conv.executed_outputs


def _intent(result):
    router = _console(result)
    router._extract_arguments = lambda tool_name, user_input: {"command": "date"}
    with mock.patch("intergen.router.glass.emit"):
        router._execute_tool_for_intent("run_command", "what is the date?")
    return router._conv.executed_outputs


def _user_invoked(result):
    server, ctx = _browser(_console(result))
    with mock.patch("intergen.router.glass.emit"), \
            mock.patch("intergen.web_server.glass.emit"):
        asyncio.run(server._run_user_invoked_tool(
            ctx, "run_command", {"command": "date"}, raise_card=False))
    return ctx.conversation.executed_outputs


def _browser_model_call(result):
    router = _console(result)
    router._llm.stream_with_tools = lambda messages, **_: iter([DATE])
    server, ctx = _browser(router)
    with mock.patch("intergen.router.glass.emit"), \
            mock.patch("intergen.web_server.glass.emit"):
        asyncio.run(server._stream_llm_response(
            ctx, "turn1", "Run date for me, please.",
            RouteResult(text="", source="llm_tools", handled=False)))
    return ctx.conversation.executed_outputs


# Each place a result comes back from the registry, as the census below finds
# it, and a way to drive it with the registry's result.
WRITERS = {
    ("router.py", "_run_staged_action"): _staged_action,
    ("router.py", "_run_fixed_call"): _fixed_command,
    # The model's call is dispatched by _execute_the_models_call, which the
    # tool route's loop and a screen's regeneration both reach (the later
    # design); route() drives it through the loop.
    ("router.py", "_execute_the_models_call"): _model_call,
    ("router.py", "_execute_tool_for_intent"): _intent,
    ("web_server.py", "_run_user_invoked_tool"): _user_invoked,
    ("web_server.py", "_process_llm_stream"): _browser_model_call,
}


def _functions(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [fn for fn in ast.walk(tree)
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))]


def _source_files():
    return [path for path in sorted(PACKAGE.rglob("*.py"))
            if "tests" not in path.relative_to(PACKAGE).parts]


class TheRecordCensusTests(unittest.TestCase):
    """Every writer of the record passes its run's word."""

    def test_every_writer_records_the_results_word(self):
        sites = []
        for path in _source_files():
            for fn in _functions(path):
                for node in ast.walk(fn):
                    if (isinstance(node, ast.Call)
                            and isinstance(node.func, ast.Attribute)
                            and node.func.attr == "record_execution"):
                        sites.append((str(path.relative_to(PACKAGE)), fn.name,
                                      node))
        self.assertEqual(sorted(site[:2] for site in sites), sorted(WRITERS))
        # Each passes the result its registry call returned, as it returned it:
        # a name the function binds from an expression reaching the
        # registry's execute, directly or through a name bound from one.
        for file, name, node in sites:
            fn = next(f for f in _functions(PACKAGE / file) if f.name == name)
            first = node.args[0]
            binds = {}
            for assign in ast.walk(fn):
                if isinstance(assign, ast.Assign):
                    for target in assign.targets:
                        if isinstance(target, ast.Name):
                            binds.setdefault(target.id, []).append(assign.value)

            def reaches_execute(value, depth=0):
                for sub in ast.walk(value):
                    if isinstance(sub, ast.Attribute) and sub.attr == "execute":
                        return True
                    if (depth == 0 and isinstance(sub, ast.Name)
                            and sub.id in binds and sub.id != first.id
                            and any(reaches_execute(v, 1)
                                    for v in binds[sub.id])):
                        return True
                return False
            with self.subTest(writer=(file, name)):
                self.assertIsInstance(first, ast.Name)
                self.assertTrue(any(reaches_execute(value)
                                    for value in binds.get(first.id, [])))
        # And each, driven with a result that failed and one that succeeded,
        # records the result's own word.
        for writer, drive in WRITERS.items():
            for result, word in ((DATE_FAILED, False), (DATE_RAN, True)):
                with self.subTest(writer=writer, success=result.success):
                    record = drive(result)
                    self.assertEqual(len(record), 1, record)
                    self.assertIs(record[-1].success, word)

    def test_the_record_writes_a_runs_word_in_one_place(self):
        made = []
        for path in _source_files():
            for fn in _functions(path):
                for node in ast.walk(fn):
                    if (isinstance(node, ast.Call)
                            and getattr(node.func, "id", None) == "ExecutedOutput"):
                        made.append((str(path.relative_to(PACKAGE)), fn.name,
                                     sorted(k.arg for k in node.keywords)))
        self.assertEqual(made, [("conversation_state.py", "record_execution",
                                 ["capture_source", "command", "resolved_path",
                                  "success", "texts", "tool"])])

    def test_the_tools_whose_results_say_are_the_registrys_own(self):
        registry = ToolRegistry()
        count = registry.discover_tools()
        says = conversation_state._RESULTS_SAY_SUCCESS
        self.assertEqual(count, len(says))
        for name in sorted(says):
            with self.subTest(tool=name):
                self.assertIsNotNone(registry.get_tool(name))
        # And every result each of them, or the registry around them, builds
        # says its own success: none takes the result's default.
        defaulted = []
        for path in sorted((PACKAGE / "tools").glob("*.py")) + [
                PACKAGE / "tool_registry.py"]:
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if (isinstance(node, ast.Call)
                        and getattr(node.func, "id", None) == "ToolResult"
                        and "success" not in {k.arg for k in node.keywords}):
                    defaulted.append((path.name, node.lineno))
        self.assertEqual(defaulted, [])


if __name__ == "__main__":
    unittest.main()
