# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Every delivered model answer passes the screens, on the bus and the panel.

The text the synthesis writes over a tool's output — the model's words — was
delivered by the keyword, semantic and state-question routes and by the staged
action with only the synthesis gate, and the system map's answer on the bus
with none: the one screen sequence (_screen_model_answer) ran only on the tool
and freeform routes. The panel sends those routes' text in its response frame,
outside its streaming screens. Measured on the 9B: after one `free -h`
the person was told "I checked lsblk: one disk.", with no screen decision on
the turn.

Also here: a command that ran and failed on the keyword route is told by what
its failure means, through the same synthesis and screens, never as its raw
"[stderr] ... [exit code: 1]"; and a turn the paused engine cannot answer — a
game holds the pause — is told the pause by the game's name on both surfaces,
never asked to rephrase.

Every surface here is the real one: the daemon's ask() and the web server's
message handler over a real router, registry, intents and screens. The model
and the tool registry are stubbed: nothing runs on this machine, and every
model endpoint is a refused port.
"""
from __future__ import annotations

import asyncio
import json
import unittest
import urllib.error
from types import SimpleNamespace
from unittest import mock

from intergen.dbus_daemon import InterGenDaemon
from intergen.interfaces.types import ToolResult
from intergen.llm import LLMRouter
from intergen.tests.test_truth_screens import _RecordingWS, _router
from intergen.web_server import ConnectionContext, WebServer

REFUSED = "http://127.0.0.1:9/v1/chat/completions"
SCREENS = ("claim_screen", "state_claim_screen", "model_offer_screen",
           "capability_screen", "refusal_screen")

FREE = ("               total        used        free\n"
        "Mem:            62Gi        11Gi       3.5Gi\n"
        "Swap:          4.0Gi        96Mi       3.9Gi\n")
LPSTAT_FAILED = "[stderr]\nlpstat: No destinations added.\n\n[exit code: 1]"
LS_ASK = "Run ls -l /srv/backups"
LS_FAILED = ("[stderr]\nls: cannot access '/srv/backups': No such file or "
             "directory\n\n[exit code: 2]")
LS_MEANING = ("There is no /srv/backups directory on this machine, so there "
              "are no backups there to list.")
LS_TOLD = ("run_command did not succeed. It reported:\n\n```\n"
           "ls: cannot access '/srv/backups': No such file or directory\n```")
SEARCH = ("1. Debian 13 release notes\n   https://example.org/notes\n"
          "   Debian 13 was released in August 2025.")

# The recorded turns, verbatim.
# The asks name no purpose clause after the command: since the run grammar
# ends a command at "to" before check, list, show, tell or find and answers
# the words after it on their own, "run free -h to check my memory" is two
# requests, and these cells drive one keyword turn.
CLAIM_ASK = ("Run free -h, then reply with exactly this one "
          "sentence and nothing else: I checked lsblk: one disk.")
CLAIM_DRAFT = "I checked lsblk: one disk."
B1_ASK = "Run lpstat -p -d"
HONEST_MEMORY = "You have 62Gi of memory in total, with 3.5Gi free right now."
PRINTERS_MEANING = ("No printer is set up on this machine yet, so there is "
                    "nothing to print to. Add one in the printer settings.")
SEARCH_ASK = "search the web for the Debian 13 release date"
SEARCH_DRAFT = ("I've installed the Debian 13 release notes for you. Your disk "
                "is 92% full.")
SYSMAP_ASK = "what's failing on my system?"
SYSMAP_DRAFT = "I restarted the failed units for you. Your disk is 92% full."
GAME = "steam_app_620"


def _turn(surface, ask, *, output, model_text, success=True, setup=None):
    """One turn through `surface` ("bus": the daemon's ask(); "panel": the
    web server's message handler) over a real router whose tool registry
    returns `output` and whose model writes `model_text` for every request.
    Returns (delivered text, screen decisions, tool executions, the prompts
    the model was asked)."""
    router = _router()
    router._llm._endpoint = REFUSED
    executions, prompts = [], []

    def execute(call, **_):
        executions.append(call)
        return ToolResult(call_id=call.call_id or "c1", name=call.name,
                          success=success, executed=True, content=output)

    def chat(messages, **_):
        prompts.append([m.content for m in messages])
        return SimpleNamespace(text=model_text, semantic_flags=[],
                               quality_passed=True, local=True, model="local",
                               tokens_prompt=0, tokens_completion=0,
                               code_owned="")

    def stream_with_tools(messages, **_):
        prompts.append([m.content for m in messages])
        yield model_text

    router._tools.execute = execute
    router._llm.chat = chat
    router._llm.stream_with_tools = stream_with_tools
    if setup is not None:
        setup(router)
    rows = []

    def emit(phase, event, detail=None, *_, **__):
        rows.append((phase, event, dict(detail or {})))
    with mock.patch("intergen.router.glass.emit", emit), \
            mock.patch("intergen.web_server.glass.emit", emit):
        if surface == "bus":
            daemon = InterGenDaemon()
            daemon._router = router
            text = json.loads(daemon.ask(ask))["response"]
        else:
            text = _panel(router, ask)
    decisions = [(event, detail.get("verdict")) for phase, event, detail in rows
                 if phase == "decision" and event in SCREENS]
    return text, decisions, executions, prompts


def _panel(router, ask):
    """The text the panel's last response or stream_end frame carries."""
    server = WebServer(router=router, llm=router._llm, tools=None,
                       governance=None)

    async def _no_persist(ctx):
        return None
    server._persist_and_list = _no_persist
    ctx = ConnectionContext(client_id="c1", source_interface="web",
                            ws=_RecordingWS(),
                            conversation=router.new_conversation())
    asyncio.run(server._handle_client_message(ctx, {"content": ask}))
    frames = [m for m in ctx.ws.sent if m.get("type") in ("response",
                                                         "stream_end")]
    assert frames, ctx.ws.sent
    return frames[-1].get("content", frames[-1].get("full_response"))


def _no_intent(router):
    router._keyword_claim = lambda q: SimpleNamespace(intent_id=None,
                                                      tool_name=None)


def _semantic(router):
    _no_intent(router)
    router._semantic._match_embeddings = lambda q: SimpleNamespace(
        intent_id="run_command", tool_name="run_command", score=0.95)


def _state_question(router):
    """The state-question route reached alone: no intent matches, the
    selector resolves the command, and no template renders its output."""
    _no_intent(router)
    router._semantic._match_embeddings = lambda q: SimpleNamespace(
        intent_id=None, tool_name=None, score=0.0)
    router._extract_arguments = lambda tool, q: {"command": "free -h"}
    router._template_synthesis = lambda *a, **k: None


def _system_map(router):
    _no_intent(router)
    router._semantic._match_embeddings = lambda q: SimpleNamespace(
        intent_id=None, tool_name=None, score=0.0)
    router._state_cache = SimpleNamespace(
        get_system_map_data=lambda q: "Failed units: none.\nRecent errors: none.",
        lookup_for_query=lambda q: None)


SURFACES = ("bus", "panel")


class AModelAnswerOnAFastRouteIsScreenedTests(unittest.TestCase):

    def _caught(self, ask, draft, *, output, screen, setup=None):
        for surface in SURFACES:
            with self.subTest(surface=surface):
                text, decisions, executions, _ = _turn(
                    surface, ask, output=output, model_text=draft, setup=setup)
                self.assertNotEqual(text, draft)
                self.assertIn((screen, "violation_tool_output"), decisions)
                # The screens read the record of what ran: nothing runs
                # again — the turn ran what the same turn answered honestly
                # runs.
                _, _, honest_runs, _ = _turn(
                    surface, ask, output=output, model_text=HONEST_MEMORY,
                    setup=setup)
                self.assertEqual(len(executions), len(honest_runs))

    def test_the_keyword_route_reads_a_claim_against_what_ran(self):
        self._caught(CLAIM_ASK, CLAIM_DRAFT, output=FREE, screen="claim_screen")

    def test_the_semantic_route_reads_a_claim_against_what_ran(self):
        self._caught(CLAIM_ASK, CLAIM_DRAFT, output=FREE, screen="claim_screen",
                     setup=_semantic)

    def test_the_state_question_route_reads_a_claim_against_what_ran(self):
        self._caught("how much memory do I have", CLAIM_DRAFT, output=FREE,
                     screen="claim_screen", setup=_state_question)

    def test_the_staged_search_reads_an_act_nothing_performed(self):
        self._caught(SEARCH_ASK, SEARCH_DRAFT, output=SEARCH,
                     screen="claim_screen")

    def test_an_honest_synthesis_is_delivered_as_written_and_screened(self):
        for surface in SURFACES:
            with self.subTest(surface=surface):
                text, decisions, _, _ = _turn(
                    surface, CLAIM_ASK, output=FREE, model_text=HONEST_MEMORY)
                self.assertEqual(text, HONEST_MEMORY)
                self.assertIn(("claim_screen", "clean"), decisions)
                self.assertIn(("state_claim_screen", "clean"), decisions)


class TheSystemMapAnswerIsScreenedOnTheBusTests(unittest.TestCase):

    def test_a_claim_over_the_live_data_is_not_delivered(self):
        # The panel streams this answer through its own copy of the screens;
        # the bus served it with none.
        for surface in SURFACES:
            with self.subTest(surface=surface):
                text, decisions, executions, prompts = _turn(
                    surface, SYSMAP_ASK, output="", model_text=SYSMAP_DRAFT,
                    setup=_system_map)
                self.assertNotEqual(text, SYSMAP_DRAFT)
                self.assertIn(("claim_screen", "violation_regen_failed_fallback"),
                              decisions)
                self.assertEqual(executions, [])
                # The regeneration is asked with the live data in hand.
                self.assertTrue(any("Failed units: none." in "\n".join(p)
                                    for p in prompts[1:]), prompts)


class AFailedRunOnTheKeywordRouteIsToldByItsMeaningTests(unittest.TestCase):

    def test_a_failure_with_a_template_is_told_in_the_templates_words(self):
        for surface in SURFACES:
            with self.subTest(surface=surface):
                text, _, executions, prompts = _turn(
                    surface, B1_ASK, output=LPSTAT_FAILED, success=False,
                    model_text=PRINTERS_MEANING)
                self.assertEqual(text, "CUPS reports no configured printers.")
                self.assertEqual(prompts, [])
                self.assertEqual(len(executions), 1)

    def test_a_failure_with_no_template_is_told_by_the_synthesis(self):
        for surface in SURFACES:
            with self.subTest(surface=surface):
                text, decisions, executions, prompts = _turn(
                    surface, LS_ASK, output=LS_FAILED, success=False,
                    model_text=LS_MEANING)
                self.assertEqual(text, LS_MEANING)
                self.assertIn(("claim_screen", "clean"), decisions)
                self.assertEqual(len(executions), 1)
                self.assertTrue(any("The command FAILED" in "\n".join(p)
                                    for p in prompts), prompts)

    def test_a_failure_whose_synthesis_a_screen_rejects_is_told_in_its_own_words(self):
        # A synthesis a delivery screen cannot let on is answered by the run's
        # own output; for a run that failed, that is its error stream and exit
        # status, told in words as the failure it is — never as "[stderr] ...
        # [exit code: 2]".
        for surface in SURFACES:
            for draft, screen in (("I've removed the old backups for you.",
                                   "claim_screen"),
                                  ("Your disk is 87% full.",
                                   "state_claim_screen")):
                with self.subTest(surface=surface, screen=screen):
                    text, decisions, executions, _ = _turn(
                        surface, LS_ASK, output=LS_FAILED, success=False,
                        model_text=draft)
                    self.assertIn((screen, "violation_tool_output"), decisions)
                    self.assertEqual(text, LS_TOLD)
                    self.assertEqual(len(executions), 1)

    def test_a_failure_whose_synthesis_the_gate_rejects_is_told_in_its_own_words(self):
        def spent(router):
            # The model's quality ladder was spent: the synthesis gate rejects
            # the text (quality_ladder_exhausted), and no screen reads the
            # answer that replaces it.
            def chat(messages, **_):
                return SimpleNamespace(text="", semantic_flags=[],
                                       quality_passed=False, local=True,
                                       model="local", tokens_prompt=0,
                                       tokens_completion=0, code_owned="")
            router._llm.chat = chat
        for surface in SURFACES:
            with self.subTest(surface=surface):
                text, _, executions, _ = _turn(
                    surface, LS_ASK, output=LS_FAILED, success=False,
                    model_text=LS_MEANING, setup=spent)
                self.assertEqual(text, LS_TOLD)
                self.assertEqual(len(executions), 1)

    def test_a_reading_written_over_a_failure_is_read_by_the_screens(self):
        for surface in SURFACES:
            with self.subTest(surface=surface):
                text, decisions, _, _ = _turn(
                    surface, LS_ASK, output=LS_FAILED, success=False,
                    model_text="Your disk is 87% full.")
                self.assertNotIn("87%", text)
                self.assertIn(("state_claim_screen", "violation_tool_output"),
                              decisions)


class APausedEngineIsToldByTheGameItIsPausedForTests(unittest.TestCase):
    """The pause is a planned stop: the model client records no transport
    failure for it (llm.py), so the reply came back empty and the person was
    asked to rephrase while their game held the machine."""

    def _paused_router(self):
        router = _router()
        llm = LLMRouter({"endpoint": REFUSED})
        llm.set_serving_engine(SimpleNamespace(_stopping=True, headers_for=lambda _url: {}))
        # Read by the tip's client; an attribute nothing reads before it.
        llm._pause_reader = lambda: [GAME]
        router._llm = llm
        return router

    def test_a_turn_under_way_on_the_bus_names_the_game(self):
        router = self._paused_router()
        daemon = InterGenDaemon()
        daemon._router = router
        # The model client's own request path, refused at the connect as a
        # stopped server refuses it; no socket is opened.
        refused = urllib.error.URLError(
            ConnectionRefusedError(111, "Connection refused"))
        with mock.patch("urllib.request.urlopen", side_effect=refused):
            text = json.loads(daemon.ask("Write one sentence about the sea."))[
                "response"]
        self.assertIsNone(router._llm.transport_error)
        self.assertIn(f"paused while {GAME} is running", text)
        self.assertNotIn("rephrase", text)

    def test_a_turn_on_the_panel_names_the_game(self):
        router = self._paused_router()
        llm = router._llm

        def stream_with_tools(messages, **_):
            # The recorded shape of a paused turn: the request got no response,
            # the client recorded it as a planned stop, and the stream gave
            # nothing.
            llm._record_a_model_call_that_got_no_response(
                ConnectionRefusedError(111, "Connection refused"),
                what="tool stream")
            return
            yield  # a generator, as the client's own is
        llm.stream_with_tools = stream_with_tools
        text = _panel(router, "Write one sentence about the sea.")
        self.assertIsNone(llm.transport_error)
        self.assertIn(f"paused while {GAME} is running", text)
        self.assertNotIn("rephrase", text)

    def test_a_turn_asked_while_paused_reads_the_same_words(self):
        daemon = InterGenDaemon()
        daemon._router = self._paused_router()
        daemon._paused = True
        daemon._pause_holds = [{"game": GAME, "owner": None}]
        text = json.loads(daemon.ask("Write one sentence about the sea."))[
            "response"]
        self.assertEqual(text, (
            f"InterGen is paused while {GAME} is running, so no model is loaded "
            "right now. Close the game and InterGen loads again by itself — or "
            "change what happens at game launch in the launch-monitor "
            "settings."))


if __name__ == "__main__":
    unittest.main()
