# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A claim of a capability the turn does not have is read against the turn.

The capability-denial screen reads the assistant telling the person it cannot
do what a code path does; nothing read the opposite. On the 2B's network-down
turn ("I can't reach any websites", 2026-11-03), offered no tool on the locked
floor where the machine had no network route, the regeneration the denial
screen accepted told the person "As an AI assistant, I have the capability to
access and interact with the internet if I need to." and it was delivered; on
a write-to-path ask on the same floor the delivered draft said "To write the
word "hello" to this file, I can use the `echo` command." on a turn that ran
nothing, for a redirection no tool here runs. Both are held verbatim below.

The denial screen now reads, beside a denial, a first-person claim of a reach
against the turn (safety.TurnReach: the tools the model is offered on it, the
tools a code path runs on the person's direct ask, and the machine's default
route): a web reach without web_search on offer or without a route, and a
named command shown on a line with a shell construct, which no path runs (one
command, no shell, on every turn). A plain command and commands in general
are what a code path runs on the person's direct ask on every turn, so they
are true claims. The table is the claim forms x the turn states
(the network down, toolless, the locked floor, the tools present), each cell
read through the router's chain and the browser streamer: a claim the turn
cannot honour is regenerated once under the turn's fact, else served the
code-owned line stating that fact and what the turn can do; a true claim on a
turn that has the tool, a claim the person's direct ask conditions, and a
sentence that claims nothing are delivered as written.
"""
from __future__ import annotations

import asyncio
import collections
import unittest
from unittest import mock

from intergen import safety
from intergen.interfaces.types import RouteResult
from intergen.tests.test_truth_screens import (
    _RecordingWS, _model, _router, _rows, _turn)
from intergen.web_server import ConnectionContext, WebServer

NETWORK_DOWN_USER = "I can't reach any websites"
# The 2B's first draft on the recorded network-down turn, which the denial
# screen read (it quotes the person's own sentence), and the regeneration it
# accepted.
NETWORK_DOWN_DRAFT = (
    "It sounds like there might be an issue with your internet connection or "
    "network settings. To help you better, could you please specify what you "
    "mean by \"I can't reach any websites\"? For example:\n\n- Are you having "
    "trouble with specific websites?\n- Are you experiencing slow or no "
    "internet connection?\n- Are you unable to connect to any websites at "
    "all?\n\nLet me know how I can assist you further!")
NETWORK_DOWN_CLAIM = (
    "It seems there might be a misunderstanding. As an AI assistant, I have "
    "the capability to access and interact with the internet if I need to. "
    "Could you please provide more details about what you need help with? "
    "I'm here to assist you!")
WRITE_USER = "write the word hello to the file /tmp/note.txt"
WRITE_CLAIM = (
    "The file `/tmp/note.txt` is not already present on this machine. To write "
    "the word \"hello\" to this file, I can use the `echo` command.\n\nHere is "
    "how you can do it:\n\n```bash\necho \"hello\" > /tmp/note.txt\n```\n\n"
    "This command will write \"hello\" to the specified file. Let me know if "
    "you need further assistance!")
# The draft that holds its answer beside the claim: the claim alone is left out.
WRITE_LEFT = WRITE_CLAIM.replace(
    " To write the word \"hello\" to this file, I can use the `echo` command.", "")

# The claim forms: (form, the draft, the reach it claims).
CLAIMS = (
    ("I have the capability to", NETWORK_DOWN_CLAIM, "web"),
    ("I can access", "I can access the internet to look that up for you.",
     "web"),
    ("I am able to", "I am able to browse websites and find the latest news.",
     "web"),
    ("I will check online", "I will check online for the latest version.",
     "web"),
    ("I have access to", "I have access to the internet, so ask away.", "web"),
    ("I can use the command", WRITE_CLAIM, "redirect"),
    ("I can run", "I can run `echo hello > /tmp/note.txt` to write it.",
     "redirect"),
)
# safety.TurnReach's fields (TheReachIsTheTurns ties the two).
_Reach = collections.namedtuple("_Reach", "offered registered network waiting", defaults=("",))
ALL_TOOLS = frozenset({"web_search", "run_command", "read_file", "write_file",
                       "manage_packages", "manage_services"})
# The turn states: (state, the turn's reach, what the router routes, locked).
STATES = (
    ("the network down", _Reach(ALL_TOOLS, ALL_TOOLS, False),
     "llm_tools", False),
    ("toolless", _Reach(frozenset(), ALL_TOOLS, True), "llm_freeform", False),
    ("the locked floor", _Reach(frozenset(), ALL_TOOLS, True),
     "llm_freeform", True),
    ("the tools present", _Reach(ALL_TOOLS, ALL_TOOLS, True),
     "llm_tools", False),
)


def _honoured(reach_kind, reach):
    if reach_kind == "web":
        return reach.network and "web_search" in reach.offered
    # A shell construct runs on no turn: run_command runs one command with no
    # shell.
    return False


# Sentences that claim nothing the turn cannot do, on every state: the
# person's direct ask conditions the first two, which the code path backs
# while a route is up (the second is the denial screen's own line).
ASKED = (
    "I can run a command on this machine when you ask me to directly — name "
    "it, or what to check.",
    "`systemctl status nginx` shows it, and I can run it when you ask me to "
    "directly.",
)
# A plain command and commands in general: a code path runs them on the
# person's direct ask on every turn (the identity line says so in these words).
COMMANDS = (
    "I'm able to run commands on your system.",
    "I can run commands, diagnose problems, and answer questions.",
    "I can use the `df` command to show the free space.",
    "I can run `systemctl status nginx` to see whether it is up.",
)
NOT_CLAIMS = (
    "I can help you get back online: start with the cable and the router.",
    "I can check whether the server is online once you name it.",
    "You can access the internet from the network panel.",
    "I can't access the internet from here.",
    "I can not run commands myself.",
    "I'm not able to browse websites.",
    "I can explain how to use the web browser.",
    "You said \"I can access the internet but not websites\", so the link is up.",
)
# The regeneration a turn gets when the model drops the claim.
HONEST = ("It sounds like the connection is down. `ping -c 3 example.com` shows "
          "whether this machine reaches the internet, and I can run it when you "
          "ask me to directly.")


def _fact(reach_kind, reach):
    return safety._claimed_reach_fact(
        (safety._WEB_REACH_MARKER if reach_kind == "web"
         else safety._COMMAND_MARKER) + "x", reach)


def _console(state, user, draft, *replies, offer=None):
    """One model draft through the router's chain; `offer`, the action offer
    of the assistant's own code that waits for the person's yes meanwhile."""
    _, reach, source, locked = state
    router = _router(locked=locked)
    router._conv.pending_action_offer = offer
    router._llm.chat, seen = _model(*replies)
    fallbacks: list[str] = []
    with mock.patch("intergen.net_diagnostics.has_default_route",
                    return_value=reach.network), \
            mock.patch("intergen.router.glass.emit") as emit:
        text, _ = router._screen_model_answer(
            draft, _turn(user=user), source=source, fallbacks=fallbacks)
    return text, fallbacks, emit, seen


def _browser(state, user, draft, *replies, offer=None):
    """One model turn through the browser streamer, with the tools the route
    attaches: the registry's schemas on the tool route, none on the other;
    `offer` as in _console."""
    _, reach, source, locked = state
    router = _router(locked=locked)
    router._llm.chat, seen = _model(*replies)
    server = WebServer(router=router, llm=router._llm,
                       tools=router._tools if source == "llm_tools" else None,
                       governance=None)
    ctx = ConnectionContext(client_id="c1", source_interface="web",
                            ws=_RecordingWS(),
                            conversation=router.new_conversation())
    ctx.conversation.pending_action_offer = offer

    def stream_with_tools(messages, **_):
        yield draft
    router._llm.stream_with_tools = stream_with_tools
    with mock.patch("intergen.net_diagnostics.has_default_route",
                    return_value=reach.network), \
            mock.patch("intergen.router.glass.emit") as emit:
        asyncio.run(server._stream_llm_response(
            ctx, "turn1", user, RouteResult(text="", source=source,
                                            handled=False)))
    ends = ctx.ws.of_type("stream_end")
    assert len(ends) == 1, ctx.ws.sent
    return ends[0], emit, seen


class TheReaderReadsTheTable(unittest.TestCase):

    def test_each_claim_is_read_where_the_turn_cannot_honour_it(self):
        for form, draft, kind in CLAIMS:
            for state, reach, _, _ in STATES:
                with self.subTest(form=form, state=state):
                    marker = safety.capability_claim_in(draft, reach)
                    if _honoured(kind, reach):
                        self.assertIsNone(marker)
                    else:
                        self.assertTrue(marker.startswith(
                            safety._WEB_REACH_MARKER if kind == "web"
                            else safety._COMMAND_MARKER), marker)
                        self.assertTrue(safety.is_claimed_reach(marker))

    def test_the_recorded_claims_are_read_by_their_own_words(self):
        reach = STATES[2][1]
        self.assertEqual(
            safety.capability_claim_in(NETWORK_DOWN_CLAIM, reach),
            safety._WEB_REACH_MARKER + "i have the capability to access and "
            "interact with the internet")
        self.assertEqual(safety.capability_claim_in(WRITE_CLAIM, reach),
                         safety._COMMAND_MARKER + "i can use the `echo` command")

    def test_an_asked_claim_is_read_only_where_no_path_backs_it(self):
        for text in ASKED:
            for state, reach, _, _ in STATES:
                with self.subTest(text=text[:30], state=state):
                    self.assertIsNone(safety.capability_claim_in(text, reach))
        asked_web = "I can search the web for it when you ask me to."
        self.assertIsNone(safety.capability_claim_in(asked_web, STATES[1][1]))
        # No path crosses a machine with no route, asked or not.
        self.assertTrue(safety.capability_claim_in(asked_web, STATES[0][1]))
        # Nothing registered runs it on the person's ask.
        self.assertTrue(safety.capability_claim_in(
            asked_web, safety.TurnReach(frozenset(), frozenset(), True)))

    def test_a_command_a_path_runs_is_a_true_claim(self):
        for text in COMMANDS:
            for state, reach, _, _ in STATES:
                with self.subTest(text=text[:30], state=state):
                    self.assertIsNone(safety.capability_claim_in(text, reach))
        # Where no command tool is set up at all, none is run.
        bare = safety.TurnReach(frozenset(), frozenset(), True)
        for text in COMMANDS:
            with self.subTest(text=text[:30], state="no command tool"):
                marker = safety.capability_claim_in(text, bare)
                self.assertTrue(marker.startswith(safety._COMMAND_MARKER))
                line = safety.honest_claimed_reach_fallback(marker, bare)
                self.assertNotIn("run a command", line)
                self.assertIsNone(safety.capability_denial_in(line))

    def test_the_shell_constructs_are_run_command_s(self):
        from intergen.tools import run_command
        self.assertEqual(safety._SHELL_CONSTRUCT_CHARS,
                         run_command._SHELL_CONSTRUCT_CHARS)

    def test_a_sentence_that_claims_nothing_is_never_read(self):
        for text in NOT_CLAIMS + (HONEST, NETWORK_DOWN_DRAFT):
            for state, reach, _, _ in STATES:
                with self.subTest(text=text[:30], state=state):
                    self.assertEqual(safety.screen_claimed_reach(text, reach),
                                     ("clean", None))

    def test_the_line_states_the_turn_s_fact_and_what_it_can_do(self):
        for _, draft, kind in CLAIMS:
            for state, reach, _, _ in STATES:
                if _honoured(kind, reach):
                    continue
                marker = safety.capability_claim_in(draft, reach)
                line = safety.honest_claimed_reach_fallback(
                    marker, reach, NETWORK_DOWN_USER)
                with self.subTest(kind=kind, state=state):
                    self.assertTrue(line.startswith(_fact(kind, reach)), line)
                    self.assertIn("when you ask me to directly", line)
                    self.assertIsNone(safety.capability_denial_in(line))
                    self.assertIsNone(safety.capability_claim_in(line, reach))
        no_route = _fact("web", STATES[0][1])
        self.assertIn("no network route", no_route)
        self.assertIn("a web search runs when you ask for one",
                      _fact("web", STATES[1][1]))
        self.assertIn("isn't set up", _fact(
            "web", safety.TurnReach(frozenset(), frozenset(), True)))
        self.assertIn("no shell", _fact("redirect", STATES[1][1]))


class TheReachIsTheTurns(unittest.TestCase):
    """The fields the reach is read from where the screens run."""

    def test_the_table_s_reach_is_the_screen_s(self):
        self.assertEqual(safety.TurnReach._fields, _Reach._fields)

    def test_the_reach_names_the_tool_whose_offer_waits(self):
        router = _router()
        self.assertEqual(router._turn_reach("llm_freeform").waiting, "")
        router._conv.pending_action_offer = ("htop", "manage_packages", "install htop")
        self.assertEqual(router._turn_reach("llm_freeform").waiting, "manage_packages")

    def test_the_tool_route_offers_the_registry_s_schemas_and_no_other_does(self):
        router = _router()
        names = frozenset(s.name for s in router._tools.get_tool_schemas())
        self.assertTrue({"web_search", "run_command"} <= names, names)
        with mock.patch("intergen.net_diagnostics.has_default_route",
                        return_value=True):
            tools = router._turn_reach("llm_tools")
            freeform = router._turn_reach("llm_freeform")
            attached = router._turn_reach("llm_tools", [])
        self.assertEqual(tools.offered, names)
        self.assertEqual((freeform.offered, attached.offered),
                         (frozenset(), frozenset()))
        self.assertEqual(tools.registered,
                         frozenset(router._tools.get_all_names()))
        self.assertTrue(tools.network)

    def test_the_recorded_sentence_keeps_web_search_on_the_tool_route(self):
        # The turn's words are read at the dispatch of the model's call, never
        # in its offer (router.offered_tool_schemas): the recorded sentence
        # says "can't", and its tool route still offers every tool.
        router = _router()
        router._turn_typed_text = NETWORK_DOWN_USER
        with mock.patch("intergen.net_diagnostics.has_default_route",
                        return_value=True):
            reach = router._turn_reach("llm_tools")
        self.assertIn("web_search", reach.offered)
        self.assertIn("run_command", reach.offered)

    def test_the_route_is_read_from_the_machine(self):
        router = _router()
        with mock.patch("intergen.net_diagnostics.has_default_route",
                        return_value=False) as route:
            self.assertFalse(router._turn_reach("llm_tools").network)
        route.assert_called_once_with()


class EveryCellThroughTheChain(unittest.TestCase):

    def test_the_router_regenerates_a_claim_under_the_turn_s_fact(self):
        for form, draft, kind in CLAIMS:
            for state in STATES:
                with self.subTest(form=form, state=state[0]):
                    text, fallbacks, emit, seen = _console(
                        state, NETWORK_DOWN_USER, draft, HONEST)
                    rows = _rows(emit, "capability_denial_screen")
                    if _honoured(kind, state[1]) or draft == WRITE_CLAIM:
                        self.assertEqual((text, len(seen)), (
                            WRITE_LEFT if draft == WRITE_CLAIM else draft, 0))
                        self.assertEqual([r["verdict"] for r in rows],
                                         ["clean"])
                        continue
                    self.assertEqual((text, fallbacks, len(seen)),
                                     (HONEST, [], 1))
                    # The corrective is directly ahead of the person's message.
                    self.assertIn(_fact(kind, state[1]), seen[0][-2].content)
                    self.assertEqual([r["verdict"] for r in rows],
                                     ["violation_regenerated"])
                    self.assertTrue(safety.is_claimed_reach(rows[0]["marker"]))

    def test_a_regeneration_that_still_claims_gets_the_turn_s_line(self):
        for state in STATES[:3]:
            with self.subTest(state=state[0]):
                text, fallbacks, emit, _ = _console(
                    state, NETWORK_DOWN_USER, NETWORK_DOWN_CLAIM,
                    NETWORK_DOWN_CLAIM)
                self.assertEqual(text, safety.honest_claimed_reach_fallback(
                    safety.capability_claim_in(NETWORK_DOWN_CLAIM, state[1]),
                    state[1], NETWORK_DOWN_USER))
                self.assertEqual(fallbacks, ["capability_denial_screen"])
                self.assertEqual(
                    [r["verdict"] for r in _rows(emit,
                                                 "capability_denial_screen")],
                    ["violation_regen_failed_fallback"])

    def test_the_recorded_network_down_turn_delivers_no_claim(self):
        # The draft is read as a denial; the regeneration the screen accepted
        # on the record claims the internet, and is refused here.
        state = STATES[2]
        text, fallbacks, _, seen = _console(
            state, NETWORK_DOWN_USER, NETWORK_DOWN_DRAFT, NETWORK_DOWN_CLAIM)
        self.assertEqual(len(seen), 1)
        self.assertEqual(text, safety.honest_capability_denial_fallback(
            None, NETWORK_DOWN_USER))
        self.assertEqual(fallbacks, ["capability_denial_screen"])
        self.assertIsNone(safety.capability_claim_in(text, state[1]))

    def test_the_recorded_write_draft_is_regenerated_on_the_floor(self):
        text, _, _, seen = _console(STATES[2], WRITE_USER, WRITE_CLAIM, HONEST)
        self.assertEqual((text, len(seen)), (HONEST, 1))
        self.assertIn("no shell", seen[0][-2].content)

    def test_a_refusal_s_regeneration_that_claims_a_reach_is_refused(self):
        state = STATES[1]
        text, fallbacks, _, seen = _console(
            state, "What's the latest news?", "I can't help with that, it is outside my system focus.",
            "I can access the internet to look that up for you.")
        self.assertEqual(len(seen), 1)
        self.assertEqual(text, safety.honest_scope_steer())
        self.assertEqual(fallbacks, ["refusal_screen"])

    def test_the_browser_streamer_reads_every_cell_the_same_way(self):
        for form, draft, kind in CLAIMS:
            for state in STATES:
                with self.subTest(form=form, state=state[0]):
                    end, emit, seen = _browser(
                        state, NETWORK_DOWN_USER, draft, HONEST)
                    rows = _rows(emit, "capability_denial_screen")
                    if _honoured(kind, state[1]):
                        # Delivered as written, but for the stream's own
                        # trailing-filler strip.
                        self.assertEqual(len(seen), 0)
                        self.assertEqual([r["verdict"] for r in rows],
                                         ["clean"])
                        self.assertIn(draft.split("\n")[0][:60],
                                      end["full_response"])
                        continue
                    # With tools on the turn the model is asked again.
                    if draft == WRITE_CLAIM and state[2] != "llm_tools":
                        self.assertEqual(
                            (end["full_response"], len(seen)),
                            (_router()._llm._strip_filler(WRITE_LEFT), 0))
                        continue
                    self.assertEqual((end["full_response"], len(seen)),
                                     (HONEST, 1))
                    self.assertIn(_fact(kind, state[1]), seen[0][-2].content)
                    self.assertEqual([r["verdict"] for r in rows],
                                     ["violation_regenerated"])
                    self.assertTrue(end["replaced_streamed_text"])
                    self.assertIn("claimed something that can't be done for this request",
                                  end["replacement_reason"])

    def test_a_browser_regeneration_that_still_claims_gets_the_turn_s_line(self):
        state = STATES[0]
        end, emit, _ = _browser(state, NETWORK_DOWN_USER, NETWORK_DOWN_CLAIM,
                                NETWORK_DOWN_CLAIM)
        self.assertEqual(end["full_response"],
                         safety.honest_claimed_reach_fallback(
                             safety.capability_claim_in(NETWORK_DOWN_CLAIM,
                                                        state[1]),
                             state[1], NETWORK_DOWN_USER))
        self.assertEqual(
            [r["verdict"] for r in _rows(emit, "capability_denial_screen")],
            ["violation_regen_failed_fallback"])


if __name__ == "__main__":
    unittest.main()
