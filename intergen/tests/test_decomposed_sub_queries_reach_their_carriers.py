# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A decomposed clause must reach a carrier, and never dispatch a pronoun.

Two defects measured on a real re-drive, both on the compound path. ONE WAS FIXED
HERE AND ONE WAS PINNED; the pin has since been retired — read the split before
reading the results:

  * Defect 2, the pronoun argument, is FIXED and asserted. Nine of these tests
    fail at base and pass on the branch.
  * Defect 1, the uncarried clause, WAS pinned here rather than fixed, because the
    rung that might already have been claiming those clauses in production is the
    semantic one and no embedding backend runs in this context. That measurement
    was taken on 2026-08-26 against the live embedding server on a dual-GPU
    workstation, and the clauses were confirmed to reach a no-tool freeform turn
    IN PRODUCTION as well — for two different reasons, neither of them the one the
    pin assumed. THE PIN IS NOW RETIRED and the two tests that carried it assert
    the fixed behaviour instead; the fix itself, its measurement and its controls
    live in test_uncarried_clause_reaches_a_carrier.py.

1. A CLAUSE NO DETERMINISTIC CARRIER CLAIMS IS ANSWERED BY A MODEL TURN WITH NO
   TOOLS. `_handle_compound` (router.py) routes each clause through
   `_route_single`, whose ladder is keyword -> semantic -> a state-gated
   deterministic fallback -> `_try_llm_tools` -> `_try_llm_freeform`.
   `_try_llm_tools` returns handled=False AT ITS ENTRY whenever dispatch is
   locked, deliberately, so on a locked lane an action clause like "find a pdf
   editor" or "check if docker is installed" lands in `_try_llm_freeform`, whose
   messages are built with_tools=False. The model then invents system state or
   hedges about data it was never given a way to read, while the assistant HAS
   manage_packages and run_command. The decomposer's own contract says each part
   routes independently "so none is silently dropped"; an action clause answered
   by a no-tool model turn is a drop wearing an answer.

2. A CLAUSE WHOSE OBJECT IS A PRONOUN DISPATCHES THE PRONOUN. `_extract_arguments`
   takes the token after the verb, so "install it" dispatches
   manage_packages(action=install, package="it") and "restart the one that's
   stopped" dispatches manage_services(action=restart, service="the"). Measured
   against the real extractor, both exactly as the re-drive recorded them. The
   service branch even has a `_scan_service_name` fallback, and it never runs,
   because "the" is a non-empty string and the guard tests emptiness.

TIER SCOPE — the answer differs by tier for (1) and not at all for (2), and both
halves are derived from the product's own policy rather than assumed here.

  `lock_dispatch` is `dispatch_mode is LOCKED_DOWN` (dispatch_policy.py), and the
  daemon resolves the mode with `resolve_dispatch_for_model`, which grants NATIVE
  only when the resolved model's tier is in SHIPPED_LOGIC_LANES — a set holding
  TIER_2 alone. So the 2B floors LOCKED, the 9B runs NATIVE, and the 35B, having
  no shipped logic lane of its own, ALSO floors to LOCKED (fell_back_to_floor).
  The re-drive's 35B evidence is therefore a locked-floor box, not a large model
  hedging. These tests read that resolution rather than hardcoding a table, so a
  future shipped lane moves the expectation automatically.

  Defect (2) has no tier-conditional branch at all: `_extract_arguments` reads no
  tier, and `split_compound` returns the same clauses on all three (measured in
  `test_the_split_is_identical_on_every_tier`).

NAMED LIMIT: no embedding backend runs in this test context, so the SEMANTIC rung
of the ladder cannot be exercised and registration logs nine "Embedding intent
… PENDING" lines. That does not weaken these tests — the defect is precisely
about a clause that NO carrier claims, which is forced deterministically here —
but the semantic carrier's own behaviour is not measured by this file.

Model stubbed at BOTH LLM boundaries — `chat` for the freeform rung and
`stream_with_tools` for the native tier's tools rung; no engine, no bus, no
dispatch execution. `TheseCasesReachNothingLive` asserts that against a
network boundary armed to raise, so the isolation is measured, not claimed.
"""

from __future__ import annotations

import unittest
from unittest import mock

from intergen.decomposer import analyze_query, split_compound
from intergen.dispatch_policy import (
    SHIPPED_LOGIC_LANES,
    DispatchMode,
    resolve_dispatch_for_model,
)
from intergen.interfaces.types import HardwareTierLevel
from intergen.llm import LLMRouter
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher
from intergen.tool_registry import ToolRegistry

# The daemon's three serving tiers, named as the battery names them.
TIERS = (
    ("2B", HardwareTierLevel.TIER_1),
    ("9B", HardwareTierLevel.TIER_2),
    ("35B", HardwareTierLevel.TIER_3),
)


def locked_for(tier: HardwareTierLevel) -> bool:
    """Whether the daemon would run this tier with dispatch LOCKED — asked of the
    product's own resolver, never tabulated here."""
    return resolve_dispatch_for_model(
        tier, detected_tier=tier).dispatch_mode is DispatchMode.LOCKED_DOWN


def _router(tier: HardwareTierLevel, *, replies=()) -> ConversationRouter:
    """A router built the way the daemon builds it — intents registered (they are
    consulted BEFORE the model sees a turn, and a router without them measures a
    different program) and the dispatch posture taken from the resolver for this
    tier rather than chosen by the test."""
    from intergen.intents import register_all_intents
    reg = ToolRegistry()
    reg.discover_tools()
    matcher = SemanticMatcher(embedder=None)
    register_all_intents(matcher)
    r = ConversationRouter(
        tool_registry=reg, semantic_matcher=matcher, llm=LLMRouter(config=None),
        lock_dispatch=locked_for(tier), hardware_tier=tier)
    seq = list(replies)
    calls = {"n": 0, "with_tools": []}

    def _chat(messages, **kw):
        calls["n"] += 1
        return seq[min(calls["n"] - 1, len(seq) - 1)] if seq else _Resp("")

    def _stream_with_tools(messages, *, tools=(), **kw):
        """The rung `chat` does not cover, stubbed at the same boundary.

        `_try_llm_tools` calls THIS method, not `chat`, and only the native
        tier reaches it — the other two floor to LOCKED and are refused at its
        entry gate — so a chat-only stub left exactly one tier of this file
        talking to whatever model server the machine running the suite happens
        to have up. It yields the reply as streamed text and no ToolCall: the
        "the model answered without calling a tool" shape, which dispatches
        nothing.
        """
        calls["with_tools"].append(len(tools))
        text = seq[min(len(calls["with_tools"]) - 1, len(seq) - 1)].text if seq else ""
        if text:
            yield text

    r._llm.chat = _chat
    r._llm.stream_with_tools = _stream_with_tools
    r._chat_calls = calls
    # The service manager's answer about a unit, stood in: these cases measure
    # the argument builder, never the units of the machine running the suite.
    r._read_service_unit = lambda name, **_kw: (
        ("known", name, "") if name == "sshd"
        else ("unknown", "", "the service manager knows no unit named %r" % name))
    return r


def _route_clause(r: ConversationRouter, clause: str):
    """Route one clause the way `_handle_compound` reaches `_route_single` — with
    the per-turn query type already classified.

    `_route_impl` sets `_current_query_type` before it routes anything
    (router.py:2055) and `_try_llm_freeform` reads it, so calling `_route_single`
    without it raises AttributeError. That is an instrument error, not a defect:
    a red that fires on a missing test-side attribute proves nothing about the
    product. Mirroring the real caller here is what makes the assertion below
    measure the routing decision instead of my own wiring.
    """
    r._current_query_type = r._classify_query_type(clause)
    r._route_trail = []
    return r._route_single(clause, trail_scope="sub_query:1")


class _Resp:
    """A completion carrying only what the freeform path reads."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.quality_passed = True
        self.escalated = False
        self.local = True
        self.model = "stub"
        self.tokens_prompt = 0
        self.tokens_completion = 0
        self.semantic_flags = []


# The two clauses the re-drive recorded reaching a no-tool model turn.
UNCARRIED_ACTION_CLAUSES = ("find a pdf editor", "check if docker is installed")


class _NetworkBoundaryReached(BaseException):
    """Deliberately NOT an Exception.

    Every HTTP call in intergen/llm.py sits inside `except Exception`, which
    logs the failure and returns an empty stream; the router reads that as an
    unhandled rung and walks on. A control that raised a plain Exception would
    therefore be swallowed and the case would pass WITH the connection already
    made — measured on this file before the stub below covered both boundaries.
    """


class TheseCasesReachNothingLive(unittest.TestCase):
    """The isolation this file's header claims, asserted rather than assumed.

    `_router` replaces both model entry points because the ladder's last two
    rungs take different ones: `_try_llm_freeform` calls `chat`, and the native
    tier's `_try_llm_tools` calls `stream_with_tools`. While only `chat` was
    replaced, one cell of the nine below — the native tier answering the
    knowledge clause — opened the daemon's own chat-completions endpoint with
    the real tool schemas attached, so whether these cases passed depended on
    whether a model server happened to be listening on the machine running
    them, and a live answer could have chosen a tool during a unit test.

    `urllib.request.urlopen` is the single boundary every one of those paths
    takes, so arming it to record and refuse states the whole claim at once.
    """

    CLAUSES = ("what is a pdf",) + UNCARRIED_ACTION_CLAUSES

    def test_no_routed_clause_opens_a_connection(self) -> None:
        for name, tier in TIERS:
            for clause in self.CLAUSES:
                with self.subTest(tier=name, clause=clause):
                    r = _router(tier, replies=[_Resp("A PDF is a document format.")])
                    opened: list[str] = []

                    def _refuse(req, *_a, **_kw):
                        opened.append(getattr(req, "full_url", repr(req)))
                        raise _NetworkBoundaryReached(opened[-1])

                    result = None
                    try:
                        with mock.patch("urllib.request.urlopen", _refuse):
                            result = _route_clause(r, clause)
                    except _NetworkBoundaryReached:
                        pass
                    self.assertEqual(
                        opened, [],
                        f"[{name}] {clause!r} reached the network — a model "
                        f"entry point this file believes it has stubbed")
                    self.assertTrue(
                        result.handled,
                        f"[{name}] {clause!r} was not handled with the model "
                        f"stubbed at both boundaries")


class TheTierPostureIsTheProductsOwn(unittest.TestCase):
    """The premise the per-tier table rests on, asserted rather than asserted-in-prose."""

    def test_only_tier_2_ships_a_native_logic_lane(self) -> None:
        self.assertEqual(SHIPPED_LOGIC_LANES, frozenset({HardwareTierLevel.TIER_2}))

    def test_the_floor_and_the_top_tier_both_run_locked(self) -> None:
        self.assertTrue(locked_for(HardwareTierLevel.TIER_1), "the 2B floor is locked")
        self.assertFalse(locked_for(HardwareTierLevel.TIER_2), "the 9B runs native")
        self.assertTrue(
            locked_for(HardwareTierLevel.TIER_3),
            "the 35B has no shipped logic lane, so the daemon floors it to LOCKED — "
            "which is why the re-drive's 35B answers were no-tool model turns")

    def test_the_top_tier_floors_rather_than_walking_down(self) -> None:
        res = resolve_dispatch_for_model(HardwareTierLevel.TIER_3,
                                         detected_tier=HardwareTierLevel.TIER_3)
        self.assertTrue(res.fell_back_to_floor)
        self.assertEqual(res.tier, HardwareTierLevel.TIER_1)


class AnUncarriedActionClauseReachesACarrier(unittest.TestCase):
    """Defect 1, and the two tests that used to pin it rather than assert it.

    Both were written as statements about the defect and both now state its
    absence, so this file records what was measured at each step instead of
    losing the history to a deletion."""

    def test_a_deterministic_carrier_now_claims_these_clauses(self) -> None:
        """RETIRED PIN, HALF ONE. This asserted the OPPOSITE while defect 1 stood:
        that no deterministic rung claimed these clauses, which is what sent them
        to the ladder's last rung. Both are now recognised by the package
        carrier's keyword patterns, so the claim is inverted rather than deleted —
        the file still says what it measured, and a regression that takes the
        recognition away fails here."""
        for name, tier in TIERS:
            r = _router(tier)
            for clause in UNCARRIED_ACTION_CLAUSES:
                with self.subTest(tier=name, clause=clause):
                    m = r._semantic._match_keywords(clause)
                    self.assertEqual(
                        m.intent_id, "manage_packages",
                        f"[{name}] {clause!r} must be claimed by the package "
                        f"carrier before any model turn sees it")

    def test_an_action_clause_reaches_its_carrier_not_a_no_tool_model_turn(
            self) -> None:
        """RETIRED PIN, HALF TWO — this is the assertion the pin was written from.

        WHAT THE PIN SAID, and what the measurement found. The pin recorded that
        both clauses fell to `_try_llm_freeform`, and said the reason could not be
        established without a live embedder. Measured on 2026-08-26 against the
        embedding server the daemon itself uses, the two clauses turned out to
        fail for DIFFERENT reasons, which is why one explanation could not have
        fixed both:

          * "find a pdf editor" was never RECOGNISED — best similarity across the
            whole intent corpus 0.5968, under every intent's own threshold, so the
            semantic rung had no candidate at all. Its arguments already extracted
            correctly; only the recognition was missing.
          * "check if docker is installed" WAS recognised — 0.9387 against
            manage_packages, over both that intent's threshold and the router's
            0.85 admission bar — and was dropped anyway, because
            `_extract_arguments` had no branch for the question and returned None,
            which makes `_execute_tool_for_intent` return (None, None) and every
            rung that recognised the clause report handled=False.

        Both were confirmed on the live daemon (glass turns bca447f55988c2d4 and
        43ac041305fde8d9: source=llm_freeform, tool_count=0 in both, with those
        exact semantic scores recorded on the turn). Both are fixed, and the fix,
        its live measurement and its eighteen controls are in
        test_uncarried_clause_reaches_a_carrier.py."""
        for name, tier in TIERS:
            for clause in UNCARRIED_ACTION_CLAUSES:
                with self.subTest(tier=name, clause=clause):
                    r = _router(tier, replies=[_Resp("qpdf is available.")])
                    result = _route_clause(r, clause)
                    self.assertNotEqual(
                        result.source, "llm_freeform",
                        f"[{name}] {clause!r} fell to the no-tool model turn "
                        f"again — this is the defect the retired pin recorded")

    def test_the_native_tier_has_a_tools_path_at_all(self) -> None:
        """The 9B's half of the per-tier answer: its clause is not refused at the
        `_try_llm_tools` entry gate, because that lane is not locked. This is the
        policy fact, not a claim about what the model chooses."""
        self.assertFalse(locked_for(HardwareTierLevel.TIER_2))
        r = _router(HardwareTierLevel.TIER_2)
        self.assertFalse(r._lock_dispatch,
                         "the native lane must not refuse the tools path at entry")

    def test_a_knowledge_clause_still_reaches_the_model(self) -> None:
        """CONTROL. The fix must not drag a pure-knowledge clause onto an action
        path — "what is a pdf" has nothing to dispatch and the model is right."""
        for name, tier in TIERS:
            with self.subTest(tier=name):
                r = _router(tier, replies=[_Resp("A PDF is a document format.")])
                result = _route_clause(r, "what is a pdf")
                self.assertTrue(result.handled)


class APronounIsNeverDispatchedAsAnArgument(unittest.TestCase):
    """Defect 2. RED at base; measured against the real extractor."""

    def test_install_it_does_not_dispatch_the_pronoun(self) -> None:
        for name, tier in TIERS:
            with self.subTest(tier=name):
                args = _router(tier)._extract_arguments("manage_packages", "install it")
                if args is not None:
                    self.assertNotEqual(
                        args.get("package"), "it",
                        f"[{name}] the pronoun was dispatched as the package name")

    def test_restart_the_one_does_not_dispatch_a_determiner(self) -> None:
        for name, tier in TIERS:
            with self.subTest(tier=name):
                args = _router(tier)._extract_arguments(
                    "manage_services", "restart the one that's stopped")
                if args is not None:
                    self.assertNotEqual(
                        args.get("service"), "the",
                        f"[{name}] a determiner was dispatched as the service name")

    def test_a_real_object_still_dispatches_unchanged(self) -> None:
        """CONTROL, and the thing a careless guard would break."""
        for name, tier in TIERS:
            with self.subTest(tier=name):
                r = _router(tier)
                self.assertEqual(
                    r._extract_arguments("manage_packages", "install firefox"),
                    {"action": "install", "package": "firefox"})
                self.assertEqual(
                    r._extract_arguments("manage_services", "restart sshd"),
                    {"action": "restart", "service": "sshd"})

    def test_the_service_scan_is_reached_when_the_name_is_elsewhere(self) -> None:
        """The existing `_scan_service_name` fallback exists for exactly this and
        was unreachable, because a determiner is a non-empty string."""
        for name, tier in TIERS:
            with self.subTest(tier=name):
                args = _router(tier)._extract_arguments(
                    "manage_services", "restart the sshd service")
                self.assertIsNotNone(args)
                self.assertEqual(args.get("service"), "sshd")


class TheDecompositionCarriesItsReferent(unittest.TestCase):
    """Defect 2's compound half: the clause that names the object comes first."""

    def test_the_split_is_identical_on_every_tier(self) -> None:
        """No tier-conditional branch in the splitter — asserted, not assumed."""
        for name, tier in TIERS:
            with self.subTest(tier=name):
                d = analyze_query("find a pdf editor and install it", tier)
                self.assertTrue(d.is_compound)
                self.assertEqual(d.sub_queries, ["find a pdf editor", "install it"])

    def test_the_referent_clause_precedes_the_pronoun_clause(self) -> None:
        self.assertEqual(split_compound("find a pdf editor and install it"),
                         ["find a pdf editor", "install it"])

    def test_the_single_clause_case_is_not_a_split_at_all(self) -> None:
        """Correcting the record: "restart the one that's stopped" carries no
        conjunction, so its bad argument is the extractor's alone and no amount of
        referent-carrying in the decomposer would have reached it."""
        self.assertEqual(split_compound("restart the one that's stopped"),
                         ["restart the one that's stopped"])


if __name__ == "__main__":
    unittest.main()
