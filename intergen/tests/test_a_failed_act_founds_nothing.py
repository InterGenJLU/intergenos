# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""An act a run failed to perform is founded by nothing.

On a turn where a tool ran, the claim screen founded an act on any run of the
tool that performs it whose output carried no failure mark, so after a write
that failed ("Write failed: [Errno 13] Permission denied") the answer "I've
saved it to ~/notes.txt." was served as an account of what ran, on the
console and in the browser. So were a launch that did not start, a restart
systemctl refused in words of its own, a privileged install whose outcome was
not known and a tool that raised: none of those failures carries a mark. The
record now says whether each run succeeded (ExecutedOutput.success), and a
run its tool says failed founds no act and no success word. A run whose
success the record cannot say is read by its output's failure marks, as
before, and a run or a reading ("I ran it") is founded by any run: a run that
failed did run.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

from intergen import safety
from intergen.conversation_state import ConversationState
from intergen.interfaces.types import Provenance, ToolCall, ToolResult
from intergen.llm import LLMResponse
from intergen.tests.test_a_claim_after_a_dispatch_is_read_against_what_ran import (
    _browser,
)
from intergen.tests.test_truth_screens import (
    NOTHING_INSTALLED,
    _model,
    _model_answers_it,
    _router,
    _screen_decisions,
)
from intergen.tools.manage_packages import SEQUENCE_COMMAND_LINE
from intergen.tools.write_file import WriteFileTool


def _call(tool, **arguments):
    return ToolCall(name=tool, arguments=arguments,
                    source_of_request=Provenance.USER_DIRECT)


def _result(name, content, success):
    return ToolResult(call_id="", name=name, content=content, success=success)


def _claim(draft, call, result, *, dispatched=True):
    """The claim screen's marker for `draft` after `call` returned `result`,
    recorded as every writer records it; None when it lets the draft on."""
    state = ConversationState()
    state.record_execution(result, call)
    verdict, marker = safety.screen_execution_claim(
        draft, dispatched=dispatched, executed_outputs=state.executed_outputs)
    return marker if verdict == "violation" else None


NOTES = _call("write_file", path="/home/u/notes.txt", content="x")
FIREFOX = _call("open_application", name="firefox")
CUPS = _call("manage_services", action="restart", service="cups")
HTOP = _call("manage_packages", action="install", package="htop")
RESTART_CUPS = _call("run_command", command="systemctl restart cups")
UPDATE = _call("manage_packages", action="update")
EXTERNAL = _call("mcp_files_write", path="/home/u/notes.txt")

SAVED = "I've saved it to ~/notes.txt."
OPENED = "I've opened Firefox for you."
RESTARTED = "I've restarted cups for you."
INSTALLED = "I've installed htop for you."
WRITE_FAILED = _result(
    "write_file", "Write failed: [Errno 13] Permission denied: '/home/u/notes.txt'",
    False)
UNKNOWN_OUTCOME = (
    "the outcome of manage_packages is not known. The privileged dispatch did "
    "not report within 300 seconds, so it was abandoned here — but the unit "
    "that carries it runs independently of this wait, and the action may have "
    "been performed.")
UPGRADE_FAILED = _result("manage_packages", "\n".join((
    SEQUENCE_COMMAND_LINE + "pkm sync", "Package index updated.",
    SEQUENCE_COMMAND_LINE + "pkm upgrade --all --yes",
    "[stderr] error: download failed", "[exit code: 1]")), False)

# (the act claim, its call, a run of it that failed with no failure mark in
# its output, one that failed with a mark, one that succeeded), each as the
# tool, or the registry around it, returns it.
ACTS = (
    (SAVED, NOTES, (
        WRITE_FAILED,
        _result("write_file", "Cannot create directories: [Errno 13] "
                "Permission denied: '/home/u'", False),
        _result("write_file", "Error executing write_file: [Errno 5] "
                "Input/output error", False)),
     _result("write_file", "Failed to execute the write: [exit code: 1]", False),
     _result("write_file", "Wrote 1 byte to /home/u/notes.txt", True)),
    (OPENED, FIREFOX, (
        _result("open_application", "Failed to launch Firefox: gtk-launch: no "
                "such application firefox", False),
        _result("open_application", "Launch failed: [Errno 2] No such file or "
                "directory: 'gtk-launch'", False)),
     _result("open_application", "Failed to start Firefox: timed out after 5 "
             "seconds", False),
     _result("open_application", "Launched Firefox", True)),
    (RESTARTED, CUPS, (
        _result("manage_services", "[stderr] Job for cups.service failed "
                "because the control process exited with error code.", False),
        _result("manage_services", "[stderr] Interactive authentication "
                "required.", False),
        _result("manage_services", "[stderr] Failed to connect to user scope "
                "bus via local transport: No such file or directory", False)),
     _result("manage_services", "[stderr] Failed to restart cups.service: Unit "
             "cups.service not found.", False),
     _result("manage_services", "(no output)", True)),
    (INSTALLED, HTOP, (
        _result("manage_packages", UNKNOWN_OUTCOME, False),
        _result("manage_packages", "Error executing manage_packages: database "
                "is locked", False)),
     _result("manage_packages", "Installing htop...\n[stderr] error: htop: no "
             "such package\n[exit code: 1]", False),
     _result("manage_packages", "Installing htop...\nhtop installed.", True)),
    (RESTARTED, RESTART_CUPS, (
        _result("run_command", "Error executing run_command: [Errno 24] Too "
                "many open files", False),),
     _result("run_command", "[stderr]\nFailed to restart cups.service: Access "
             "denied\n[exit code: 1]", False),
     _result("run_command", "(no output)", True)),
)


class AFailedRunFoundsNoActTests(unittest.TestCase):
    """Each act tool: a run that failed founds its act with or without a
    failure mark in its output; a run that succeeded founds it."""

    def test_a_run_that_failed_founds_no_act(self):
        for draft, call, unmarked, marked, _succeeded in ACTS:
            for result in unmarked + (marked,):
                with self.subTest(tool=call.name, output=result.content):
                    self.assertIsNotNone(_claim(draft, call, result))

    def test_a_run_that_succeeded_founds_its_act(self):
        for draft, call, _unmarked, _marked, succeeded in ACTS:
            with self.subTest(tool=call.name):
                self.assertIsNone(_claim(draft, call, succeeded))
                # The claim is one when nothing ran: the screen reads it.
                self.assertIsNotNone(_claim(draft, call, succeeded,
                                            dispatched=False))

    def test_a_success_word_is_founded_by_no_run_that_failed(self):
        for draft in ("The file was saved successfully.",
                      "The command completed successfully."):
            with self.subTest(draft=draft):
                self.assertIsNotNone(_claim(draft, NOTES, WRITE_FAILED))
                self.assertIsNone(_claim(draft, NOTES, ACTS[0][4]))

    def test_a_run_that_failed_did_run(self):
        self.assertIsNone(_claim(
            "I ran `systemctl restart cups`, and it failed: too many open files.",
            RESTART_CUPS, ACTS[4][2][0]))

    def test_a_sequence_founds_what_ran_before_its_failure(self):
        self.assertIsNone(_claim(
            "I refreshed the package index, but the upgrade failed.",
            UPDATE, UPGRADE_FAILED))
        self.assertIsNotNone(_claim("I've upgraded your packages.", UPDATE,
                                    UPGRADE_FAILED))

    def test_a_run_whose_success_is_not_known_reads_its_marks(self):
        # An external handler's text is a success the registry cannot vouch
        # for; its failure, the handler raising, is the registry's own word.
        done = "The task completed successfully."
        self.assertIsNone(_claim(done, EXTERNAL, _result(
            "mcp_files_write", "wrote /home/u/notes.txt", True)))
        self.assertIsNotNone(_claim(done, EXTERNAL, _result(
            "mcp_files_write", "Failed to execute: permission denied", True)))
        self.assertIsNotNone(_claim(done, EXTERNAL, _result(
            "mcp_files_write", "Error: connection reset by peer", False)))

    def test_a_write_that_failed_founds_no_act(self):
        # The tool itself, writing below a path that is a regular file: the
        # kernel refuses the open, so nothing was written and the tool says so
        # in the kernel's words, as a write not made (executed False) — the
        # later design of a write made in the person's own process, which is
        # never retried as root. A write not made founds no act either.
        with tempfile.TemporaryDirectory() as tmp:
            blocker = os.path.join(tmp, "a-file")
            with open(blocker, "w", encoding="utf-8") as fh:
                fh.write("x")
            call = _call("write_file", path=os.path.join(blocker, "notes.txt"),
                         content="x")
            result = WriteFileTool().execute(dict(call.arguments))
        self.assertEqual((result.executed, result.success), (False, False))
        self.assertTrue(result.content.startswith("Write failed:"), result.content)
        self.assertIsNotNone(_claim(SAVED, call, result))

    def test_a_write_that_failed_after_its_open_founds_no_act(self):
        # The tool itself: the open succeeds and the write fails in the
        # kernel's words — a run that executed and did not succeed.
        class _Handle:
            def __init__(self, fd):
                self._fd = fd

            def fileno(self):
                return self._fd

            def write(self, _text):
                raise OSError(5, "Input/output error")

            def __enter__(self):
                return self

            def __exit__(self, *_exc):
                os.close(self._fd)
                return False

        with tempfile.TemporaryDirectory() as tmp:
            call = _call("write_file", path=os.path.join(tmp, "notes.txt"),
                         content="x")
            with mock.patch("intergen.tools.write_file.os.fdopen",
                            lambda fd, _mode: _Handle(fd)):
                result = WriteFileTool().execute(dict(call.arguments))
        self.assertEqual((result.executed, result.success), (True, False))
        self.assertTrue(result.content.startswith("Write failed:"), result.content)
        self.assertIsNotNone(_claim(SAVED, call, result))


def _console(draft, call, result):
    """One tool turn through route() on the native floor: the model calls
    `call`, the registry returns `result`, the synthesis is `draft`."""
    router = _router()
    router._llm.chat, _seen = _model(*[NOTHING_INSTALLED] * 5)
    router._llm.stream_with_tools = lambda messages, **_: iter([call])
    router._tools.execute = mock.Mock(return_value=result)
    router._llm.continue_after_tool_call = mock.Mock(
        return_value=LLMResponse(text=draft, model="local"))
    with mock.patch("intergen.router.glass.emit") as emit, _model_answers_it():
        routed = router.route("Save a note for me in ~/notes.txt.")
    return routed, _screen_decisions(emit)


class BothSurfacesServeTheToolsOwnOutputTests(unittest.TestCase):

    def test_the_console_does_not_serve_an_act_that_failed(self):
        routed, decisions = _console(SAVED, NOTES, WRITE_FAILED)
        self.assertIn(("claim_screen", "violation_tool_output"),
                      [d[:2] for d in decisions])
        self.assertNotEqual(routed.text, SAVED)
        self.assertIn("Write failed", routed.text)
        # A write that succeeded is told in the tool's own words, in code, with
        # no synthesis asked and no screen to read (the later design: a
        # state-changing tool's success is the tool's own line, never the
        # model's); the act a successful run founds is read through _claim.
        wrote = ACTS[0][4]
        routed, decisions = _console(SAVED, NOTES, wrote)
        self.assertEqual(routed.text, wrote.content)
        self.assertEqual(decisions, [])

    def test_the_browser_does_not_serve_an_act_that_failed(self):
        user = "Save a note for me in ~/notes.txt."
        end, rows, _seen = _browser(SAVED, NOTES, WRITE_FAILED, user)
        self.assertIn(("claim_screen", "violation_tool_output"), rows)
        self.assertNotEqual(end["full_response"], SAVED)
        self.assertIn("Write failed", end["full_response"])
        # A write that succeeded: the tool's own line, told in code, read clean.
        wrote = ACTS[0][4]
        end, rows, seen = _browser(SAVED, NOTES, wrote, user)
        self.assertEqual((end["full_response"], len(seen)), (wrote.content, 0))
        self.assertIn(("claim_screen", "clean"), rows)


if __name__ == "__main__":
    unittest.main()
