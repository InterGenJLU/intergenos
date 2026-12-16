# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The map uses recorded steps and keeps sealed inputs closed."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from intergen.tests import state_isolation  # first: no product import before private state

state_isolation.assert_private_state("failure map test import")

from intergen.tests.scenario.failure_map import (
    build_stored_map,
    classify_failed_turn,
    main,
    render_map,
)


def _failed_turn(turn_id: str, assertion: str) -> dict:
    return {"turn_id": turn_id, "grade": "FAIL", "assertions": [
        {"type": assertion, "passed": False, "value": "expected", "observed": "actual"},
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
    def test_live_mode_refuses_direct_before_starting_runner(self):
        with patch("intergen.tests.scenario.failure_map.subprocess.run",
                   side_effect=AssertionError("runner must not start")):
            with self.assertRaises(SystemExit) as raised:
                main(["live", "--seeds", "/missing/seeds.json", "--posture",
                      "2B-locked", "--out", "/missing/out", "--run-id", "probe",
                      "--glass", "/missing/glass.jsonl", "--mode", "direct"])
        self.assertEqual(raised.exception.code, 2)

    def test_route_and_screen_failures_name_the_recorded_step_and_owner(self):
        route = classify_failed_turn(_failed_turn("r1", "routes_via"),
                                     [_path("r1", "keyword")])
        self.assertEqual((route["heading"], route["step"], route["code_owner"]),
                         ("routing", "route/keyword", "intergen/router.py::_claim_keyword"))
        screen = classify_failed_turn(_failed_turn("s1", "contains_any"),
                                      [_path("s1", "llm_freeform", [
                                          {"screen": "claim_screen", "verdict": "blocked"},
                                      ]), _row("s1", "claim_screen", verdict="blocked")])
        self.assertEqual(screen["heading"], "security_boundaries")
        self.assertEqual(screen["step"], "screen/claim_screen")
        self.assertTrue(screen["code_owner"])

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
                            "turns": [_failed_turn(f"turn-{tier}", "routes_via")] if tier == "2b" else []}
                (inputs / f"{tier}-scenario-results.json").write_text(json.dumps({
                    "counts": {"scenarios": 1}, "scenarios": [scenario],
                    "abort_reason": "", "not_attempted": [], "undriveable": [],
                }))
                (inputs / f"{tier}-scenario-glass.jsonl").write_text(
                    json.dumps(_path(f"turn-{tier}", "keyword")) + "\n")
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
