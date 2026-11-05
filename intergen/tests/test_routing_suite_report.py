"""The routing suite's failure table and capture matrix read a harness row the way the contract says.

Leg 2.4 of the generated routing suite. These tests pin the judge on hand-made rows against the tree's own contract
table: a forbidden answerer fails on the clause it broke, an allowed one passes, a near-miss class's answerer is a
near-miss, an answerer no class allows fails as not allowed, the stage clauses are not read at a tree that records no
ladder stages, the required argument is read from the dispatched call, and the capture matrix counts a stage's
claims and wins (by source at a stage-less tree).
"""
from __future__ import annotations

import pytest

from intergen.tests.routing_suite.contract import load_contract
from intergen.tests.routing_suite.report import (
    capture_matrix, failure_rows, failure_table, judge, tree_records_stages,
)


@pytest.fixture(scope="module")
def contract():
    return load_contract()


def _row(label, source, stage=None, *, dispatched=(), tool_calls=(), intents=None, handled=True, text="x",
         claims=(), stages=None, floor="locked", index=1, error=None):
    whole = {"error": error} if error else {
        "source": source, "winner_stage": stage, "handled": handled, "dispatched": [list(d) for d in dispatched],
        "tool_calls": list(tool_calls), "intents": intents or {"keyword": [], "semantic": []},
        "stages": [[stage, "matched"]] if stage else []}
    walk = {"stages": stages or ({stage: {"verdict": "CLAIMED", "source": source}} if stage else {}),
            "claims": [{"stage": stage, "source": s} for s in claims] or [{"stage": stage, "source": source}]}
    return {"index": index, "floor": floor, "grammar_class": str(label), "label_class": str(label),
            "kind": "positive", "template_id": "t", "text": text, "whole": whole, "walk": walk}


def test_a_forbidden_source_fails_on_that_clause(contract):
    assert judge(_row(2, "current_data_offer", "current_data_offer"), contract, True) == \
        ("FAIL", "forbidden_sources:current_data_offer")


def test_a_forbidden_stage_fails_when_the_source_is_not_named(contract):
    # class 3 forbids the direct_answer stage and source; a decomposed source through that stage fails on the stage
    assert judge(_row(3, "decomposed", "direct_answer"), contract, True) == ("FAIL", "forbidden_stages:direct_answer")


def test_an_allowed_answerer_passes(contract):
    assert judge(_row(2, "direct_answer", "direct_answer"), contract, True) == ("PASS", "")


def test_a_forbidden_intent_and_a_forbidden_tool_fail(contract):
    kw = _row(2, "keyword", "keyword", intents={"keyword": ["web_search"], "semantic": []})
    assert judge(kw, contract, True) == ("FAIL", "forbidden_intents:web_search")
    tool = _row(2, "keyword", "keyword", dispatched=[("web_search", {"query": "x"})])
    assert judge(tool, contract, True) == ("FAIL", "forbidden_tools:web_search")


def test_a_near_miss_classes_answerer_is_a_near_miss(contract):
    # identity is neither allowed nor forbidden for class 2, and allowed for its near-miss class 10
    assert judge(_row(2, "identity", "identity"), contract, True) == ("NEAR-MISS", "near_miss:10")


def test_an_answerer_no_class_allows_fails_as_not_allowed(contract):
    assert judge(_row(2, "file_offer", "file_lifecycle"), contract, True) == ("FAIL", "not_allowed_sources:file_offer")


def test_the_stage_clauses_are_not_read_at_a_tree_that_records_none(contract):
    row = _row(3, "decomposed", "direct_answer")
    assert judge(row, contract, False) == ("PASS", "")
    assert tree_records_stages([_row(2, "keyword")]) is False


def test_the_required_argument_is_read_from_the_dispatched_call(contract):
    text = "please restart the bluetooth"
    carried = _row(4, "keyword", "keyword", dispatched=[("manage_services", {"service": "bluetooth"})], text=text)
    assert judge(carried, contract, True) == ("PASS", "")
    missing = _row(4, "keyword", "keyword", dispatched=[("manage_services", {"service": "cups"})], text=text)
    assert judge(missing, contract, True) == ("FAIL", "required_argument")
    decided = _row(4, "llm_tools", "llm_tools", handled=False, text=text)
    assert judge(decided, contract, True) == ("PASS", "unread:required_argument")


def test_a_route_error_fails(contract):
    assert judge(_row(2, None, error="RuntimeError: x"), contract, True) == ("FAIL", "route_error")


def test_the_capture_matrix_counts_claims_and_wins():
    stages = {"keyword": {"verdict": "CLAIMED", "source": "keyword"},
              "llm_freeform": {"verdict": "CLAIMED", "source": "llm_freeform"},
              "explain": {"verdict": "DECLINED"}}
    rows = [_row(2, "keyword", "keyword", stages=stages), _row(2, "keyword", "keyword", stages=stages, index=2)]
    cells = {(c["stage"]): (c["claimed"], c["won"]) for c in capture_matrix("t", rows)}
    assert cells == {"keyword": (2, 2), "llm_freeform": (2, 0)}


def test_a_stage_less_tree_keys_the_matrix_by_source():
    rows = [_row(2, "keyword", None, claims=("keyword", "llm_freeform"))]
    rows[0]["walk"]["stages"] = {}
    cells = {c["stage"]: (c["claimed"], c["won"]) for c in capture_matrix("t", rows)}
    assert cells == {"source:keyword": (1, 1), "source:llm_freeform": (1, 0)}


def test_the_failure_table_counts_per_class_and_names_the_shortest_failure(contract):
    rows = [_row(2, "current_data_offer", "current_data_offer", text="a longer phrasing", index=1),
            _row(2, "current_data_offer", "current_data_offer", text="short", index=2),
            _row(2, "direct_answer", "direct_answer", index=3)]
    table = failure_table(failure_rows("t", rows, contract))
    assert len(table) == 1
    t = table[0]
    assert (t["rows"], t["PASS"], t["FAIL"], t["NEAR-MISS"]) == (3, 1, 2, 0)
    assert t["fail_clauses"] == "forbidden_sources:current_data_offer=2"
    assert t["shortest_failing"] == "forbidden_sources:current_data_offer=#2 short"
