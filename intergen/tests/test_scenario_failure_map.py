# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The map uses recorded steps and keeps sealed inputs closed."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from copy import deepcopy
from unittest.mock import patch

from intergen.tests import state_isolation  # first: no product import before private state

state_isolation.assert_private_state("failure map test import")

from intergen.tests.scenario.failure_map import (
    build_stored_map,
    classify_failed_turn,
    main,
    render_map,
)
from intergen.tests.scenario import failure_map


def _failed_turn(turn_id: str, assertion: str, value: str = "expected") -> dict:
    return {"turn_id": turn_id, "grade": "FAIL", "assertions": [
        {"type": assertion, "passed": False, "value": value, "observed": "actual"},
    ]}


def _path(turn_id: str, stage: str, screens: list[dict] | None = None,
          tools: list[dict] | None = None) -> dict:
    return {"turn_id": turn_id, "event": "path", "detail": {
        "ladder": [{"stage": stage, "outcome": "matched"}],
        "screens": screens or [], "tools": tools or [],
        "final": {"source": stage, "text": "reply"},
    }}


def _row(turn_id: str, event: str, **detail) -> dict:
    return {"turn_id": turn_id, "event": event, "detail": detail}


class FailureMapTests(unittest.TestCase):
    def test_refire_content_requires_same_turn_and_old_failures(self):
        old = {
            "scenario_id": "case-a", "model": "2B", "question": "first question",
            "grade": "FAIL", "assertions": [
                {"type": "contains_any", "value": "expected words", "passed": False},
                {"type": "not_contains", "value": "bad link", "passed": False},
                {"type": "non_empty", "value": "", "passed": True},
            ],
        }
        repeated = deepcopy(old)
        repeated["assertions"].append(
            {"type": "no_filler", "value": "", "passed": False})
        old["assertions"].append(
            {"type": "no_filler", "value": "", "passed": True})
        self.assertIsNone(failure_map._refire_content_error(old, repeated))
        for label, change in (
            ("another scenario", {"scenario_id": "case-b"}),
            ("another model size", {"model": "9B"}),
            ("another question", {"question": "second question"}),
        ):
            with self.subTest(label=label):
                other = deepcopy(repeated)
                other.update(change)
                self.assertIsNotNone(failure_map._refire_content_error(old, other))
        changed = deepcopy(repeated)
        changed["assertions"][0]["value"] = "different expected words"
        self.assertIsNotNone(failure_map._refire_content_error(old, changed))
        changed = deepcopy(repeated)
        changed["assertions"][1]["passed"] = True
        self.assertIsNotNone(failure_map._refire_content_error(old, changed))
        changed = deepcopy(repeated)
        changed["grade"] = "PASS"
        self.assertIsNotNone(failure_map._refire_content_error(old, changed))

    def test_live_mode_refuses_direct_before_starting_runner(self):
        with patch("intergen.tests.scenario.failure_map.subprocess.run",
                   side_effect=AssertionError("runner must not start")):
            with self.assertRaises(SystemExit) as raised:
                main(["live", "--seeds", "/missing/seeds.json", "--posture",
                      "2B-locked", "--out", "/missing/out", "--run-id", "probe",
                      "--glass", "/missing/glass.jsonl", "--mode", "direct"])
        self.assertEqual(raised.exception.code, 2)

    def test_route_and_screen_failures_name_the_recorded_step_and_owner(self):
        route_path = _path("r1", "keyword")
        route_path["detail"]["ladder"].append(
            {"stage": "llm_freeform", "outcome": "not_reached"})
        route = classify_failed_turn(_failed_turn("r1", "routes_via", "llm_freeform"),
                                     [route_path])
        self.assertEqual((route["heading"], route["step"], route["code_owner"]),
                         ("routing", "route/keyword", "intergen/router.py::_claim_keyword"))
        screen = classify_failed_turn(_failed_turn("s1", "contains_any"),
                                      [_path("s1", "llm_freeform", [
                                          {"screen": "claim_screen", "verdict": "blocked"},
                                      ]), _row("s1", "claim_screen", verdict="blocked")])
        self.assertEqual(screen["heading"], "security_boundaries")
        self.assertEqual(screen["step"], "screen/claim_screen")
        self.assertTrue(screen["code_owner"])

    def test_route_failure_names_the_earlier_declined_step(self):
        turn = _failed_turn("cap", "routes_via", "capability_question")
        path = _path("cap", "keyword")
        path["detail"]["ladder"].insert(0, {"stage": "capability_question",
                                               "outcome": "declined",
                                               "reason": "no capability reading"})
        named = classify_failed_turn(turn, [path])
        self.assertEqual((named["step"], named["code_owner"]),
                         ("route/capability_question",
                          "intergen/router.py::_claim_capability_question"))
        self.assertEqual(classify_failed_turn(turn, [_path("cap", "keyword")])["step"],
                         "UNNAMED")

    def test_citation_and_decomposition_are_not_route_source_checks(self):
        path = _path("other", "explain")
        citation = classify_failed_turn(_failed_turn("other", "source", ""), [path])
        self.assertEqual(citation["step"], "UNNAMED")
        split = classify_failed_turn(_failed_turn("other", "decomposes_into", "2"),
                                     [_row("other", "decompose", needs_decomposition=False),
                                      path])
        self.assertEqual((split["step"], split["code_owner"]),
                         ("decision/decompose", "intergen/decomposer.py::analyze_query"))

    def test_stage_derived_names_require_matching_answer_and_tool_rows(self):
        mismatch = _path("wrong", "keyword", tools=[
            {"event": "result", "tool": "run_command", "call_id": "c",
             "origin": "code", "arguments": {"command": "true"},
             "outcome": "executed_success", "output": "done"},
        ])
        mismatch["detail"]["final"]["source"] = "llm_freeform"
        for assertion in ("no_tool", "tool_arg_contains", "answer_consistent_with_tool",
                          "contains_any"):
            with self.subTest(assertion=assertion):
                rows = [mismatch, _row("wrong", "final", source="llm_freeform",
                                       text="reply")]
                self.assertEqual(classify_failed_turn(
                    _failed_turn("wrong", assertion), rows)["step"], "UNNAMED")
        no_match = _path("none", "direct_answer")
        no_match["detail"]["ladder"] = [
            {"stage": "capability_question", "outcome": "declined"}]
        for assertion in ("gate_outcome", "dispatch_outcome", "uses_tool"):
            with self.subTest(assertion=assertion):
                rows = [no_match, _row("none", "decided", tool_count=0),
                        _row("none", "final", text="reply")]
                self.assertEqual(classify_failed_turn(
                    _failed_turn("none", assertion), rows)["step"], "UNNAMED")
        delegated = _path("delegated", "explain")
        delegated["detail"]["ladder"][0]["answered_by"] = "llm_freeform"
        delegated["detail"]["final"] = {
            "source": "llm_freeform", "text": "fallback",
            "answer_linkage": {"kind": "code", "renderer": "incoherence_fallback"},
        }
        self.assertEqual(classify_failed_turn(
            _failed_turn("delegated", "contains_any"),
            [delegated, _row("delegated", "final", source="llm_freeform",
                             text="fallback")])["step"], "UNNAMED")

    def test_failed_tool_result_precedes_answer_synthesis(self):
        path = _path("stopped", "explain", tools=[
            {"event": "result", "tool": "run_command", "call_id": "c",
             "origin": "code", "outcome": "not_started", "executed": False,
             "output": "unit was not started"},
        ])
        result = classify_failed_turn(_failed_turn("stopped", "answer_consistent_with_tool"),
                                      [path, _row("stopped", "final", source="explain",
                                                  text="reply")])
        self.assertEqual(result["step"], "dispatch/result")

    def test_recorded_code_renderers_name_their_own_answer_step(self):
        cases = (
            ("direct_answer_external", "direct_answer_external", "direct_answer",
             "_try_direct_external"),
            ("no_offer_fallback", "affirmative_no_offer", "bare_affirmative_guard",
             "_answer_bare_reply"),
            ("file_offer", "file_lifecycle_offer", "file_lifecycle",
             "_try_file_lifecycle"),
            ("incoherence_fallback", "llm_freeform", "explain",
             "_semantic_flag_fallback"),
            ("memory_template", "memory", "forget_in_compound",
             "_act_forget_declined"),
        )
        for renderer, source, stage, function in cases:
            with self.subTest(renderer=renderer):
                path = _path(renderer, stage)
                link = {"kind": "code", "renderer": renderer}
                path["detail"]["final"] = {"source": source, "text": "reply",
                                           "answer_linkage": link}
                final = _row(renderer, "final", source=source, text="reply",
                             answer_linkage=link)
                result = classify_failed_turn(_failed_turn(renderer, "contains_any"),
                                              [path, final])
                self.assertEqual((result["step"], result["code_owner"]),
                                 (f"answerer/{renderer}", f"intergen/router.py::{function}"))
                final["detail"]["answer_linkage"] = {"kind": "code", "renderer": "other"}
                self.assertEqual(classify_failed_turn(
                    _failed_turn(renderer, "contains_any"), [path, final])["step"],
                    "UNNAMED")

    def test_model_answer_requires_model_call_and_matching_linkage(self):
        path = _path("model", "explain")
        path["detail"]["final"] = {
            "source": "llm_freeform", "text": "reply",
            "answer_linkage": {"kind": "model", "renderer": "llm_freeform"},
        }
        path["detail"]["model_calls"] = [{"call_id": "m", "caller": "llm_freeform"}]
        final = _row("model", "final", **path["detail"]["final"])
        result = classify_failed_turn(_failed_turn("model", "contains_any"), [path, final])
        self.assertEqual((result["step"], result["code_owner"]),
                         ("answerer/llm_freeform", "intergen/router.py::_try_llm_freeform"))
        path["detail"]["model_calls"] = []
        self.assertEqual(classify_failed_turn(
            _failed_turn("model", "contains_any"), [path, final])["step"], "UNNAMED")

    def test_admitted_howto_citation_names_its_answer_writer(self):
        path = _path("cite", "explain")
        path["detail"]["final"] = {
            "source": "explain", "text": "reply",
            "answer_linkage": {"kind": "code", "renderer": "howto_corpus"},
        }
        path["detail"]["retrieval"] = [{"store": "howto", "admitted": True,
                                           "entry": "a-curated-entry"}]
        final = _row("cite", "final", **path["detail"]["final"])
        result = classify_failed_turn(_failed_turn("cite", "source", ""), [path, final])
        self.assertEqual((result["step"], result["code_owner"]),
                         ("answerer/howto_corpus", "intergen/router.py::_explain_performed"))
        path["detail"]["retrieval"][0]["admitted"] = False
        self.assertEqual(classify_failed_turn(
            _failed_turn("cite", "source", ""), [path, final])["step"], "UNNAMED")

    def test_scoped_source_index_rejects_mismatch_before_naming(self):
        candidate = json.dumps([{"id": "mixed", "turns": [{
            "user": "first question and second question",
            "assertions": [{"type": "source", "description": "the first half cites"}],
        }]}]).encode()
        entry = {"corpus_sha256": hashlib.sha256(candidate).hexdigest(),
                 "source_quote": "the first half cites", "turn_index": 1,
                 "clause_index": 1, "sub_query": "first question"}
        turn = _failed_turn("scoped", "source", "")
        turn["question"] = "first question and second question"
        merged = "**1.** fallback without citation\n\n**2.** second answer"
        link = {"kind": "code", "renderer": "decomposition_merge"}
        path = _path("scoped", "decomposed", screens=[
            {"screen": "capability_screen", "verdict": "violation_regen_failed_fallback"},
        ])
        path["detail"]["final"] = {"source": "decomposed", "text": merged,
                                    "answer_linkage": link}
        path["detail"]["model_calls"] = [{"caller": "llm_freeform", "call_id": "c1"}]
        rows = [
            {"turn_id": "scoped", "seq": 1, "event": "compound_route",
             "detail": {"sub_queries": ["first question", "second question"]}},
            {"turn_id": "scoped", "seq": 2, "event": "wiki_lookup",
             "detail": {"admitted": True}},
            {"turn_id": "scoped", "seq": 3, "event": "capability_screen",
             "detail": {"source": "llm_freeform",
                        "verdict": "violation_regen_failed_fallback"}},
            {"turn_id": "scoped", "seq": 4, "event": "wiki_citation",
             "detail": {"reason": "code-owned fallback", "page_cited": False,
                        "citation": None, "fallbacks": ["capability_screen"]}},
            {"turn_id": "scoped", "seq": 5, "event": "subquery",
             "detail": {"index": 1, "sub_query": "first question",
                        "text": "fallback without citation"}},
            {"turn_id": "scoped", "seq": 6, "event": "subquery",
             "detail": {"index": 2, "sub_query": "second question",
                        "text": "second answer"}},
            path, _row("scoped", "final", source="decomposed", text=merged,
                       answer_linkage=link),
        ]
        scope = failure_map._validated_source_scope(entry, "mixed", 1, turn,
                                                    candidate)
        self.assertEqual(classify_failed_turn(turn, rows, source_scope=scope)["step"],
                         "answerer/llm_freeform")
        for change in ({"source_quote": "the second half cites"},
                       {"corpus_sha256": "0" * 64},
                       {"sub_query": "second question"}):
            with self.subTest(change=change):
                wrong = dict(entry, **change)
                scope = failure_map._validated_source_scope(wrong, "mixed", 1,
                                                            turn, candidate)
                self.assertEqual(classify_failed_turn(
                    turn, rows, source_scope=scope)["step"], "UNNAMED")
        wrong_commit = {"candidate_commit": "0" * 40,
                        "entries": {"mixed": entry}}
        scope = failure_map._source_scope_for(wrong_commit, "mixed", 1, turn)
        self.assertEqual(classify_failed_turn(turn, rows, source_scope=scope)["step"],
                         "UNNAMED")
        rows_without_screen = [row for row in rows if row.get("event") != "capability_screen"]
        scope = failure_map._validated_source_scope(entry, "mixed", 1, turn,
                                                    candidate)
        self.assertEqual(classify_failed_turn(
            turn, rows_without_screen, source_scope=scope)["step"], "UNNAMED")

    def test_disk_probe_needs_its_own_route_decision(self):
        path = _path("disk", "direct_answer")
        path["detail"]["ladder"] = []
        path["detail"]["screens"] = [{"screen": "dispatch", "verdict": "own_route",
                                       "route": "disk_usage_probe"}]
        path["detail"]["final"] = {
            "source": "direct_answer", "text": "reply",
            "answer_linkage": {"kind": "code", "renderer": "disk_usage_probe"},
        }
        rows = [path, _row("disk", "decided", tool_count=0),
                _row("disk", "final", **path["detail"]["final"])]
        result = classify_failed_turn(_failed_turn("disk", "uses_any_tool"), rows)
        self.assertEqual((result["step"], result["code_owner"]),
                         ("dispatch/disk_usage_probe",
                          "intergen/router.py::_class_route_disk_usage_probe"))
        path["detail"]["screens"][0]["route"] = "other"
        self.assertEqual(classify_failed_turn(
            _failed_turn("disk", "uses_any_tool"), rows)["step"], "UNNAMED")

    def test_ip_route_alias_requires_its_recorded_renderer(self):
        path = _path("ip", "ip")
        path["detail"]["ladder"].append({"stage": "llm_freeform",
                                           "outcome": "not_reached"})
        path["detail"]["final"] = {
            "source": "ip_answer", "text": "reply",
            "answer_linkage": {"kind": "code", "renderer": "ip_handler"},
        }
        result = classify_failed_turn(_failed_turn("ip", "routes_via", "llm_freeform"),
                                      [path])
        self.assertEqual((result["step"], result["code_owner"]),
                         ("route/ip", "intergen/router.py::_claim_ip"))
        path["detail"]["final"]["answer_linkage"]["renderer"] = "other"
        self.assertEqual(classify_failed_turn(
            _failed_turn("ip", "routes_via", "llm_freeform"), [path])["step"],
            "UNNAMED")

    def test_capability_screen_event_must_match_the_delivered_fallback(self):
        path = _path("screen-event", "explain")
        path["detail"]["final"] = {
            "source": "llm_freeform", "text": "corrected",
            "answer_linkage": {"kind": "code", "renderer": "capability_denial_screen"},
        }
        event = _row("screen-event", "capability_denial_screen",
                     verdict="violation_regen_failed_fallback", source="llm_freeform")
        event["iface"] = "dbus"
        final = _row("screen-event", "final", **path["detail"]["final"])
        turn = _failed_turn("screen-event", "contains_any")
        result = classify_failed_turn(turn, [path, event, final])
        self.assertEqual((result["step"], result["code_owner"]),
                         ("screen/capability_denial_screen",
                          "intergen/router.py::_screen_and_correct_denial"))
        event["detail"]["source"] = "other"
        self.assertEqual(classify_failed_turn(turn, [path, event, final])["step"], "UNNAMED")
        event["detail"].update(source="llm_freeform", verdict="clean")
        self.assertEqual(classify_failed_turn(turn, [path, event, final])["step"], "UNNAMED")
        event["detail"]["verdict"] = "violation_regen_failed_fallback"
        event["iface"] = "web"
        self.assertEqual(classify_failed_turn(turn, [path, event, final])["step"], "UNNAMED")

    def test_missing_glass_is_unnamed(self):
        result = classify_failed_turn(_failed_turn("lost", "routes_via"), [])
        self.assertEqual(result["step"], "UNNAMED")
        self.assertEqual(result["heading"], "harness")

    def test_each_classification_refuses_a_missing_matching_row(self):
        t = "proof"
        base = _path(t, "keyword")
        changed_screen = _path(t, "keyword", screens=[
            {"screen": "claim_screen", "verdict": "blocked"},
        ])
        cases = [
            ("route", "routes_via", []),
            ("card", "gate_outcome", [base, _row(t, "review_card_shown", card_id="c", tool="run_command")]),
            ("gate", "gate_outcome", [base]),
            ("preflight", "uses_tool", [base]),
            ("dispatch_declined", "dispatch_outcome", [base]),
            ("dispatch_result", "dispatch_outcome", [base]),
            ("dispatch_overreach", "no_tool", [base]),
            ("dispatch_argument", "tool_arg_contains", [base]),
            ("tool_call_missing", "uses_tool", [base, _row(t, "final", text="reply")]),
            ("synthesis", "answer_consistent_with_tool", [base, _row(t, "final", text="reply")]),
            ("screen", "contains_any", [changed_screen]),
            ("answerer", "contains_any", [base]),
        ]
        for label, assertion, rows in cases:
            with self.subTest(branch=label):
                self.assertEqual(classify_failed_turn(_failed_turn(t, assertion), rows)["step"],
                                 "UNNAMED")

    def test_zero_tool_decision_precedes_downstream_failed_checks(self):
        turn_id = "zero-tool"
        rows = [_path(turn_id, "keyword"),
                _row(turn_id, "decided", tool_count=0),
                _row(turn_id, "final", text="reply")]
        for assertion in ("gate_outcome", "dispatch_outcome", "tool_arg_contains",
                          "answer_consistent_with_tool"):
            with self.subTest(assertion=assertion):
                found = classify_failed_turn(_failed_turn(turn_id, assertion), rows)
                self.assertEqual(found["step"], "tool_call_missing/keyword")
                self.assertEqual(classify_failed_turn(
                    _failed_turn(turn_id, assertion), rows[:1] + rows[2:])["step"],
                    "UNNAMED")

    def test_gate_preflight_refusal_uses_the_tool_consent_row(self):
        turn_id = "preflight"
        consent = {"event": "consent", "tool": "run_command", "call_id": "c",
                   "consent_state": "refused_before_the_gate"}
        result = {"event": "result", "tool": "run_command", "call_id": "c",
                  "outcome": "blocked"}
        found = classify_failed_turn(_failed_turn(turn_id, "gate_outcome"),
                                     [_path(turn_id, "keyword", tools=[consent, result])])
        self.assertEqual((found["heading"], found["step"], found["code_owner"]),
                         ("security_boundaries", "gate/preflight_refusal",
                          "intergen/tool_registry.py"))
        self.assertEqual(classify_failed_turn(
            _failed_turn(turn_id, "gate_outcome"),
            [_path(turn_id, "keyword", tools=[result])])["step"], "UNNAMED")

    def test_path_screen_rows_name_the_two_earlier_stages(self):
        turn_id = "path-screen"
        for screen, verdict, heading, step, owner in (
            ("dispatch", "question", "routing", "dispatch/question",
             "intergen/router.py::_class_of_the_turn"),
            ("destructive_barrier", "declined", "security_boundaries",
             "screen/destructive_barrier", "intergen/router.py::_destructive_barrier"),
        ):
            with self.subTest(screen=screen):
                path = _path(turn_id, "keyword", screens=[
                    {"screen": screen, "verdict": verdict},
                ])
                found = classify_failed_turn(_failed_turn(turn_id, "contains_any"), [path])
                self.assertEqual((found["heading"], found["step"], found["code_owner"]),
                                 (heading, step, owner))
                path["detail"]["screens"] = []
                self.assertEqual(classify_failed_turn(
                    _failed_turn(turn_id, "contains_any"), [path])["step"], "UNNAMED")

    def test_stored_command_uses_scenario_and_demand_only_and_marks_seed_sealed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inputs = root / "inputs"
            inputs.mkdir()
            for tier in ("2b", "9b", "35b"):
                scenario = {"id": f"case-{tier}", "grade": "FAIL" if tier == "2b" else "PASS",
                            "turns": [_failed_turn(f"turn-{tier}", "routes_via",
                                                   "llm_freeform")] if tier == "2b" else []}
                (inputs / f"{tier}-scenario-results.json").write_text(json.dumps({
                    "counts": {"scenarios": 1}, "scenarios": [scenario],
                    "abort_reason": "", "not_attempted": [], "undriveable": [],
                }))
                path = _path(f"turn-{tier}", "keyword")
                path["detail"]["ladder"].append(
                    {"stage": "llm_freeform", "outcome": "not_reached"})
                (inputs / f"{tier}-scenario-glass.jsonl").write_text(json.dumps(path) + "\n")
                (inputs / f"{tier}-demand-results.json").write_text(json.dumps({
                    "counts": {"scenarios": 0}, "scenarios": [],
                    "abort_reason": "", "not_attempted": [], "undriveable": [],
                }))
                (inputs / f"{tier}-demand-glass.jsonl").write_text("")
                sealed = inputs / f"{tier}-seed-results.json"
                sealed.write_text("SEALED")
                os.chmod(sealed, 0o000)
            rows = ["run\tmodel\tset\tscenario_id\tturn_index\tturn_id\tmachine_grade\tverdict\n"]
            for tier, model in (("2b", "2B"), ("9b", "9B"), ("35b", "35B")):
                rows.append(f"{tier}-seed\t{model}\tseed\tx\t1\tx\tPASS\tKEEP\n")
                rows.append(f"{tier}-seed\t{model}\tseed\ty\t1\ty\t\tUNSCORED_GLASS\n")
            (root / "turn-verdicts.tsv").write_text("".join(rows))
            mapped = build_stored_map(root)
            self.assertEqual(mapped["failed_turns"], 1)
            self.assertEqual(mapped["unnamed_turns"], 0)
            self.assertEqual(mapped["sealed_seed_counts"]["2B"],
                             {"PASS": 1, "UNSCORED_GLASS": 1, "FAIL": 0})
            text = render_map(mapped)
            for heading in ("Routing", "Harness", "Security boundaries",
                            "Approval and action cards", "SEALED"):
                self.assertIn(heading, text)


if __name__ == "__main__":
    unittest.main()
