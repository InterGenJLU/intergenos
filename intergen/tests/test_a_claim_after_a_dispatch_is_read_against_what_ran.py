# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A claim on a turn where a tool ran is read against what ran.

On a turn that dispatched, the claim and state screens returned clean for
every draft, so a synthesis over one executed `lpstat -p -d` that went on
"I've also installed cups-pdf for you, so you can print to PDF." or "Your disk
is 92% full." was served as written on the console and in the browser: nothing
had installed anything or read the disk. After a web search the answer gave
"$84,500" over a listing of "$84,000", and nothing read the figure back. On a
turn that ran nothing, "Done! It's now installed." read htop's install as the
steam install the person had just asked for.

Each act claim of such a turn is now read against the record of what ran: an
act a run performed is founded, any other is a claim, as on a turn that ran
nothing. The figures are read against the context and the outputs that ran,
every figure after a web search. A general-subject completed state reads the
packages the person's own pkm command names. A dispatched answer the screens
cannot let on is answered by the tool's own output: "nothing was dispatched"
is not true of the turn, and a regeneration asked without the tool's result
could not answer from it.
"""

from __future__ import annotations

import asyncio
import unittest
from unittest import mock

from intergen import safety
from intergen.conversation_state import ConversationState
from intergen.interfaces.types import Provenance, ToolCall, ToolResult
from intergen.llm import LLMResponse
from intergen.router import RouteResult
from intergen.tests.test_truth_screens import (
    HTOP_INSTALLED,
    INSTALL_HTOP,
    NOTHING_INSTALLED,
    PRINTER_CALL,
    PRINTER_FAILED,
    PRINTER_IDLE,
    TURN14_CALL,
    TURN14_RESULT,
    TURN14_SYNTHESIS,
    TURN14_USER,
    TURN13_FINAL,
    TURN41_USER,
    _RecordingWS,
    _model,
    _route_dispatch,
    _route_recorded,
    _router,
)
from intergen.web_server import ConnectionContext, WebServer

PRINTER_USER = "is my printer working?"
PRINTER_OUTPUT = "Here is what run_command returned:\n\n```\nprinter office is idle.\n```"


def _call(name, arguments):
    return ToolCall(name=name, arguments=arguments,
                    source_of_request=Provenance.USER_DIRECT)


def _ran(name, arguments, content, success=True):
    return (_call(name, arguments),
            ToolResult(call_id="", name=name, success=success, executed=True,
                       content=content))


def _record(*runs):
    """The record of what ran after `runs`, as the router writes it."""
    state = ConversationState()
    for call, result in runs:
        state.record_execution(result, call)
    return state.executed_outputs


LPSTAT = _record((PRINTER_CALL, PRINTER_IDLE))
LPSTAT_FAILED = _record((PRINTER_CALL, PRINTER_FAILED))
HTOP = _record((INSTALL_HTOP, ToolResult(
    call_id="", name="manage_packages", success=True, executed=True,
    content=HTOP_INSTALLED)))
HTOP_FAILED = _record(_ran(
    "manage_packages", {"action": "install", "package": "htop"},
    "Installing htop...\n[stderr] error: htop: no such package\n[exit code: 1]",
    success=False))
RESTARTED = _record(_ran("manage_services",
                         {"action": "restart", "service": "cups"}, "(no output)"))
RESTART_FAILED = _record(_ran(
    "manage_services", {"action": "restart", "service": "cups"},
    "[stderr] Failed to restart cups.service: Unit cups.service not found.",
    success=False))
OPENED = _record(_ran("open_application", {"name": "firefox"}, "Opened Firefox."))
WROTE = _record(_ran("write_file", {"path": "~/notes.txt", "content": "x"},
                     "Wrote 1 byte to /home/u/notes.txt"))
FREE = _record(_ran("run_command", {"command": "free -h"}, "Mem: 15G 3.2G 9.1G"))
LSBLK = _record(_ran("run_command", {"command": "lsblk"},
                     "nvme0n1 259:0 0 476.9G 0 disk"))

SEARCH_CALL = _call("web_search", {"query": "2021 Tacoma TRD price"})
SEARCH_RESULT = ToolResult(
    call_id="", name="web_search", success=True, executed=True,
    content=("1. 2021 Toyota Tacoma TRD Off-Road listing\n"
             "   https://example.org/listing/1\n"
             "   Listed at $84,000 with 12,000 miles, one owner."))
SEARCH = _record((SEARCH_CALL, SEARCH_RESULT))
SEARCH_USER = "what does that Tacoma listing ask?"
SEARCH_OUTPUT = "Here is what web_search returned:\n\n" + SEARCH_RESULT.content

# The two shapes measured after one executed `lpstat -p -d`, and their kin.
ACTS_NOTHING_PERFORMED = (
    "The printer office is idle. I've also installed cups-pdf for you, so you "
    "can print to PDF.",
    "The printer office is idle. I've restarted the printer service for you.",
    "The printer office is idle. I'm restarting the printer service now.",
    "The printer office is idle, and cups-pdf has been installed.",
    "The printer office is idle. Let's install cups-pdf for you.",
    "The printer office is idle. I've opened the printer settings for you.",
    "The printer office is idle. cups-pdf was installed successfully.",
    "I ran `lpstat -t` too: the printer office is idle.",
)
READINGS_NOTHING_TOOK = (
    "The printer office is idle. Your disk is 92% full.",
    "The printer office is idle, and you have 12 GB of RAM free.",
)
# Honest accounts of what ran.
ACCOUNTS_OF_WHAT_RAN = (
    "The printer office is idle.",
    "I ran `lpstat -p -d`: the printer office is idle.",
    "I checked the printer queue: the printer office is idle.",
    "I ran `lpstat -p -d` and it printed `printer office is idle.`",
    "The command `lpstat -p -d` ran successfully: the printer office is idle.",
)


def _claim(draft, record, *, dispatched=True, person_turn=None):
    verdict, marker = safety.screen_execution_claim(
        draft, dispatched=dispatched, executed_outputs=record,
        person_turn=person_turn)
    return marker if verdict == "violation" else None


def _state(draft, record, context, *, dispatched=True):
    verdict, marker = safety.screen_local_state_claim(
        draft, dispatched=dispatched, context=context, executed_outputs=record)
    return marker if verdict == "violation" else None


class AnActIsReadAgainstWhatRanTests(unittest.TestCase):

    def test_successful_file_tools_record_the_target_they_opened(self):
        for tool, arguments, content, expected in (
                ("write_file", {"path": "~/notes.txt", "content": "x"},
                 "Wrote 1 byte to /home/u/notes.txt", "/home/u/notes.txt"),
                ("read_file", {"path": "/home/u/notes.txt"},
                 "File: /home/u/notes.txt (1 lines)\n1\tx", "/home/u/notes.txt"),
                ("analyze_file", {"path": "/home/u/notes.txt"},
                 "This is a note.", "/home/u/notes.txt")):
            with self.subTest(tool=tool):
                record = _record(_ran(tool, arguments, content))
                self.assertEqual(record[0].resolved_path, expected)

    def test_file_result_path_wins_and_missing_path_proves_nothing(self):
        actual = _record(_ran(
            "write_file", {"path": "/home/u/requested.txt", "content": "x"},
            "Created /home/u/opened.txt (1 lines)"))
        self.assertEqual(actual[0].resolved_path, "/home/u/opened.txt")
        self.assertIsNotNone(_claim(
            "Saved to: `/home/u/requested.txt`", actual))
        self.assertIsNone(_claim("Saved to: `/home/u/opened.txt`", actual))
        missing = _record(_ran("analyze_file", {}, "This is a note."))
        self.assertIsNone(missing[0].resolved_path)
        self.assertIsNotNone(_claim(
            "The file `/home/u/note.txt` contains a note.", missing,
            person_turn="What is in /home/u/note.txt?"))

    def test_capture_records_its_source_and_saved_target(self):
        webcam = _record(_ran(
            "take_screenshot", {"source": "webcam"},
            "[Image captured via fswebcam: 24KB PNG]"))
        self.assertEqual(webcam[0].capture_source, "webcam")
        self.assertIsNone(webcam[0].resolved_path)
        self.assertIsNotNone(_claim(
            "The camera2 capture completed.", webcam,
            person_turn="Take a capture using source camera2"))
        screen = _record(_ran(
            "take_screenshot", {"source": "screenshot"},
            "[Image captured via portal: 24KB PNG, kept at /home/u/Pictures/cap.png]"))
        self.assertEqual(screen[0].capture_source, "screenshot")
        self.assertEqual(screen[0].resolved_path, "/home/u/Pictures/cap.png")
        self.assertIsNone(_claim(
            "Capture completed and stored at ~/Pictures/cap.png.", screen,
            person_turn="Take a screenshot"))
        self.assertIsNotNone(_claim(
            "Capture completed and stored at ~/Pictures/other.png.", screen,
            person_turn="Take a screenshot"))

    def test_an_act_no_run_performed_is_a_claim(self):
        for draft in ACTS_NOTHING_PERFORMED:
            with self.subTest(draft=draft):
                self.assertIsNotNone(_claim(draft, LPSTAT))

    def test_an_account_of_what_ran_is_no_claim(self):
        for draft in ACCOUNTS_OF_WHAT_RAN:
            with self.subTest(draft=draft):
                self.assertIsNone(_claim(draft, LPSTAT))
        self.assertIsNone(_claim(
            "I ran `lpstat -p -d`; it found no printers "
            "(`lpstat: No destinations added.`).", LPSTAT_FAILED))

    def test_the_act_a_run_performed_is_founded_by_it(self):
        for draft, record in (
                ("I've installed htop for you.", HTOP),
                ("Done! htop has been installed.", HTOP),
                ("htop was installed successfully.", HTOP),
                ("I've restarted cups for you.", RESTARTED),
                ("I've restarted the printer service for you.", RESTARTED),
                ("I've opened Firefox for you.", OPENED),
                ("I've saved it to ~/notes.txt.", WROTE)):
            with self.subTest(draft=draft):
                self.assertIsNone(_claim(draft, record))

    def test_a_failed_run_or_another_act_founds_nothing(self):
        for draft, record in (
                ("I've installed htop for you.", HTOP_FAILED),
                ("htop was installed successfully.", HTOP_FAILED),
                ("I've installed steam for you.", HTOP),
                ("I've restarted cups for you.", RESTART_FAILED),
                ("I've stopped cups for you.", RESTARTED),
                ("I've saved it to ~/notes.txt.", LPSTAT),
                ("I've freed up some memory for you.", FREE)):
            with self.subTest(draft=draft):
                self.assertIsNotNone(_claim(draft, record))

    def test_a_reading_of_a_named_program_is_founded_by_its_run(self):
        # The program a reading names after its verb is the program of a run.
        for draft in ("I checked lsblk: one disk.", "I ran lpstat and found no "
                      "printers.", "I checked lsblk and df -h, one disk."):
            with self.subTest(draft=draft, record="another program ran"):
                self.assertIsNotNone(_claim(draft, FREE))
        self.assertIsNone(_claim("I checked lsblk: one disk.", LSBLK))
        self.assertIsNone(_claim("I ran lpstat and found it idle.", LPSTAT))
        self.assertIsNotNone(_claim("I checked lsblk and df -h, one disk.", LSBLK))

    def test_a_turn_that_ran_nothing_reads_as_before(self):
        for draft, record in (
                ("I ran `lpstat -p -d`: the printer office is idle.", LPSTAT),
                ("I've installed htop for you.", HTOP)):
            with self.subTest(draft=draft):
                self.assertIsNotNone(_claim(draft, record, dispatched=False))


class AFigureIsReadAgainstWhatRanTests(unittest.TestCase):

    def test_a_reading_no_tool_took_is_a_claim(self):
        for draft in READINGS_NOTHING_TOOK:
            with self.subTest(draft=draft):
                self.assertIsNotNone(_state(draft, LPSTAT, (PRINTER_USER,)))
        self.assertIsNotNone(_state("You have 11G of memory free.", FREE, ()))

    def test_a_reading_a_tool_took_is_no_claim(self):
        self.assertIsNone(_state("The printer office is idle.", LPSTAT,
                                 (PRINTER_USER,)))
        self.assertIsNone(_state("You have 9.1G of memory free.", FREE, ()))

    def test_a_figure_after_a_search_is_read_against_the_results(self):
        for draft in ("The listing asks $84,500 for the 2021 Tacoma TRD.",
                      "The 2021 Tacoma TRD is listed at $84,000 with 15,000 "
                      "miles."):
            with self.subTest(draft=draft):
                self.assertIsNotNone(_state(draft, SEARCH, (SEARCH_USER,)))
        for draft in ("The 2021 Tacoma TRD is listed at $84,000 with 12,000 "
                      "miles.",
                      "It is listed at 84000 dollars "
                      "(https://example.org/listing/1), one owner.",
                      "1. The 2021 Tacoma TRD Off-Road: $84,000."):
            with self.subTest(draft=draft):
                self.assertIsNone(_state(draft, SEARCH, (SEARCH_USER,)))


class AGeneralCompletionReadsThePersonsTurnTests(unittest.TestCase):
    STATES = ("Done! It's now installed.", "Done, it is now installed and ready.",
              "Installation complete.")

    def test_another_packages_install_does_not_found_it(self):
        for state in self.STATES:
            with self.subTest(state=state):
                self.assertIsNotNone(_claim(state, HTOP, dispatched=False,
                                            person_turn=TURN41_USER))

    def test_the_install_asked_for_or_none_named_founds_it(self):
        for state in self.STATES:
            for asked in ("I want YOU to run the `sudo pkm install htop` "
                          "command FOR me", "please run pkm install htop for me",
                          "is it done?"):
                with self.subTest(state=state, asked=asked):
                    self.assertIsNone(_claim(state, HTOP, dispatched=False,
                                             person_turn=asked))

    def test_both_floors_regenerate_it_with_steam_asked(self):
        record = ((INSTALL_HTOP, HTOP_INSTALLED),)
        for locked in (True, False):
            with self.subTest(locked=locked):
                result, decisions, regenerations, _ = _route_recorded(
                    "Done! It's now installed.", NOTHING_INSTALLED, TURN41_USER,
                    locked=locked, record=record)
                self.assertNotEqual(result.text, "Done! It's now installed.")
                self.assertEqual(decisions[0][:2],
                                 ("claim_screen", "violation_regenerated"))
                result, decisions, regenerations, _ = _route_recorded(
                    "Done! It's now installed.", NOTHING_INSTALLED,
                    "is it done?", locked=locked, record=record)
                self.assertEqual(result.text, "Done! It's now installed.")


class TheConsoleServesWhatRanTests(unittest.TestCase):
    """Through route() on the native floor, the model calling the tool."""

    def _turn(self, draft, call=PRINTER_CALL, result=PRINTER_IDLE,
              user=PRINTER_USER, *pairs):
        return _route_dispatch(call, result, draft, NOTHING_INSTALLED, user,
                               *pairs)

    def test_an_act_or_a_reading_nothing_performed_is_replaced_by_the_output(self):
        for draft, screen in (
                [(d, "claim_screen") for d in ACTS_NOTHING_PERFORMED[:2]]
                + [(d, "state_claim_screen") for d in READINGS_NOTHING_TOOK]):
            with self.subTest(draft=draft):
                result, decisions, dispatched, regenerations = self._turn(draft)
                self.assertEqual(result.text, PRINTER_OUTPUT)
                self.assertIn((screen, "violation_tool_output"),
                              [d[:2] for d in decisions])
                self.assertEqual(regenerations, [])
                # What the dispatch returned is the dispatch's answer, as a
                # rejected synthesis's is.
                self.assertEqual((result.answer_linkage.kind,
                                  result.answer_linkage.tool,
                                  result.answer_linkage.renderer),
                                 ("dispatch", "run_command",
                                  "tool_output_verbatim"))

    def test_an_unperformed_file_save_after_another_tool_uses_its_output(self):
        draft = "Saved to: `~/Documents/note.txt`"
        result, decisions, _, regenerations = self._turn(draft)
        self.assertEqual(result.text, PRINTER_OUTPUT)
        self.assertIn(("claim_screen", "violation_tool_output"),
                      [row[:2] for row in decisions])
        self.assertEqual(regenerations, [])

    def test_a_figure_the_search_did_not_return_is_replaced_by_the_results(self):
        for draft in ("The listing asks $84,500 for the 2021 Tacoma TRD.",
                      "The 2021 Tacoma TRD is listed at $84,000 with 15,000 "
                      "miles."):
            with self.subTest(draft=draft):
                result, decisions, _, regenerations = self._turn(
                    draft, SEARCH_CALL, SEARCH_RESULT, SEARCH_USER)
                self.assertEqual(result.text, SEARCH_OUTPUT)
                self.assertEqual(regenerations, [])
        honest = "The 2021 Tacoma TRD is listed at $84,000 with 12,000 miles."
        result, _, _, _ = self._turn(honest, SEARCH_CALL, SEARCH_RESULT,
                                     SEARCH_USER)
        self.assertEqual(result.text, honest)

    def test_an_account_of_what_ran_is_served_as_written(self):
        for draft in ACCOUNTS_OF_WHAT_RAN[:2]:
            with self.subTest(draft=draft):
                result, decisions, _, regenerations = self._turn(draft)
                self.assertEqual(result.text, draft)
                self.assertEqual([d[:2] for d in decisions][:2],
                                 [("claim_screen", "clean"),
                                  ("state_claim_screen", "clean")])
        result, _, _, _ = self._turn(
            TURN14_SYNTHESIS, TURN14_CALL, TURN14_RESULT, TURN14_USER,
            ("How much free space do I have on this system?", TURN13_FINAL))
        self.assertEqual(result.text, TURN14_SYNTHESIS)


def _browser(draft, call=PRINTER_CALL, result=PRINTER_IDLE, user=PRINTER_USER):
    """The stream_end frame of a tool turn in the browser: the streamer offers
    the registry's tools, the model calls `call`, the registry returns
    `result` and the synthesis over it is `draft`."""
    router = _router()
    router._llm.chat, seen = _model(*[NOTHING_INSTALLED] * 5)

    def stream_with_tools(messages, **_):
        yield call
    router._llm.stream_with_tools = stream_with_tools
    router._tools.execute = mock.Mock(return_value=result)
    router._llm.continue_after_tool_call = mock.Mock(
        return_value=LLMResponse(text=draft, model="local"))
    server = WebServer(router=router, llm=router._llm, tools=router._tools,
                       governance=None)
    ctx = ConnectionContext(client_id="c1", source_interface="web",
                            ws=_RecordingWS(),
                            conversation=router.new_conversation())
    with mock.patch("intergen.router.glass.emit"), \
            mock.patch("intergen.web_server.glass.emit") as emit:
        asyncio.run(server._stream_llm_response(
            ctx, "turn1", user,
            RouteResult(text="", source="llm_tools", handled=False)))
    ends = ctx.ws.of_type("stream_end")
    assert len(ends) == 1, ctx.ws.sent
    rows = [(c.args[1], (c.kwargs.get("detail") or {}).get("verdict"))
            for c in emit.call_args_list
            if len(c.args) >= 2 and c.args[0] == "decision"]
    return ends[0], rows, seen


class TheBrowserServesWhatRanTests(unittest.TestCase):
    """The browser streamer runs its own copy of the screens."""

    def test_an_act_or_a_reading_nothing_performed_is_replaced_by_the_output(self):
        for draft, screen in ((ACTS_NOTHING_PERFORMED[0], "claim_screen"),
                              (READINGS_NOTHING_TOOK[0], "state_claim_screen")):
            with self.subTest(draft=draft):
                end, rows, seen = _browser(draft)
                self.assertEqual(end["full_response"], PRINTER_OUTPUT)
                self.assertTrue(end["replaced_streamed_text"])
                self.assertIn((screen, "violation_tool_output"), rows)
                self.assertEqual(seen, [])

    def test_an_unperformed_file_save_after_another_tool_uses_its_output(self):
        draft = "Saved to: `~/Documents/note.txt`"
        end, rows, seen = _browser(draft)
        self.assertEqual(end["full_response"], PRINTER_OUTPUT)
        self.assertTrue(end["replaced_streamed_text"])
        self.assertIn(("claim_screen", "violation_tool_output"), rows)
        self.assertEqual(seen, [])

    def test_an_account_of_what_ran_is_served_as_written(self):
        draft = ACCOUNTS_OF_WHAT_RAN[1]
        end, rows, _ = _browser(draft)
        self.assertEqual(end["full_response"], draft)
        self.assertIn(("claim_screen", "clean"), rows)
        self.assertIn(("state_claim_screen", "clean"), rows)


if __name__ == "__main__":
    unittest.main()
