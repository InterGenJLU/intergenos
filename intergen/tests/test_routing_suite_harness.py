"""The routing suite's harness walks the ladder the way route() does, and says so on a fixed phrasing set.

Leg 2.3 of the generated routing suite. On a fixed seed-and-cap phrasing set, at both floors: the whole-ladder run and
the per-stage walk agree on every stage the ladder reached, the walk's first claim is the ladder's winner (so the
winner is among the stages that claimed), every ladder stage is reached, the walk's verdicts are of the closed
vocabulary, two passes are byte-equal, and the rows hold no reply text and no timing. The control cell stubs one stage
to raise and requires ERROR for that stage while the walk goes on past it. The environment is the private one the
runner set (the private home), refused otherwise; the script path (the tree rule) is fired once on two phrasings.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from intergen.tests.routing_suite import harness
from intergen.tests.routing_suite.grammar import DEFAULT_SEED, expand_all, load_grammars

FIXED_CAP = 4          # 4 positives, 1 negative and 1 follow-up per class: 36 phrasings
INVENTORY = frozenset({"sshd.service", "nginx.service", "bluetooth.service", "cups.service"})
FIXED_BUDGET = 8
OUTCOME = {"matched": "CLAIMED", "declined": "DECLINED", "skipped": "SKIPPED"}


def _fixed_rows() -> list[dict]:
    corpus = expand_all(load_grammars(), seed=DEFAULT_SEED, cap=FIXED_CAP, budget=FIXED_BUDGET)
    return [{"index": n, "grammar_class": str(p.grammar_class), "kind": p.kind, "label_class": str(p.label_class),
             "template_id": p.template_id, "choices": " ".join(map(str, p.choices)), "text": p.text,
             "prior_template_id": p.prior_template_id, "prior_text": p.prior_text}
            for n, p in enumerate(corpus, start=1)]


@pytest.fixture(scope="module")
def harnesses():
    harness.assert_private_environment()
    return {floor: harness.Harness(harness.OWN_TREE, floor, INVENTORY) for floor in harness.FLOORS}


@pytest.fixture(scope="module")
def fixed():
    return _fixed_rows()


@pytest.fixture(scope="module")
def passes(harnesses, fixed):
    """Two passes of the fixed set at each floor, through the same routers."""
    out = []
    for _ in range(2):
        rows = []
        for h in harnesses.values():
            rows.extend(harness.run_rows(h, fixed)[0])
        out.append(rows)
    return out


def test_the_fixed_set_holds_every_kind_of_every_grammar(fixed):
    kinds = {(r["grammar_class"], r["kind"]) for r in fixed}
    assert len(fixed) == 36, len(fixed)
    assert {k for _c, k in kinds} == {"positive", "negative", "followup"}
    assert len({c for c, _k in kinds}) == 6


def test_the_walk_agrees_with_the_whole_ladder_on_every_stage_it_reached(passes):
    for row in passes[0]:
        whole, walk = row["whole"], row["walk"]
        assert "error" not in whole, row
        assert walk["walk_error"] is None, row
        for stage, outcome in whole["stages"]:
            assert walk["stages"][stage]["verdict"] == OUTCOME[outcome], (row["index"], row["floor"], stage)


def test_the_walks_first_claim_is_the_whole_ladders_winner(passes):
    for row in passes[0]:
        whole, walk = row["whole"], row["walk"]
        claimed = {s for s, e in walk["stages"].items() if e["verdict"] == "CLAIMED"}
        assert whole["winner_stage"] in claimed, (row["index"], row["floor"], whole["winner_stage"], sorted(claimed))
        assert walk["first_claim"]["stage"] == whole["winner_stage"], (row["index"], row["floor"])
        assert walk["first_claim"]["source"] == whole["source"], (row["index"], row["floor"])


def test_every_ladder_stage_is_reached(harnesses, passes):
    stages = harnesses["locked"].stages
    assert len(stages) >= 20, stages
    reached = {s for row in passes[0] for s, _o in row["whole"]["stages"]}
    assert set(stages) <= reached, sorted(set(stages) - reached)
    for row in passes[0]:
        assert set(row["walk"]["stages"]) == set(stages), row["index"]


def test_the_walks_verdicts_are_the_closed_vocabulary(passes):
    seen = {e["verdict"] for row in passes[0] for e in row["walk"]["stages"].values()}
    assert seen <= set(harness.VERDICTS), seen
    assert {"CLAIMED", "DECLINED", "SKIPPED"} <= seen, seen


def test_both_floors_answer_and_the_native_floor_reaches_the_tool_route(passes):
    by_floor = {f: [r for r in passes[0] if r["floor"] == f] for f in harness.FLOORS}
    assert all(len(v) == 36 for v in by_floor.values())
    assert not any(r["whole"]["source"] == "llm_tools" for r in by_floor["locked"])
    assert any(r["whole"]["source"] == "llm_tools" for r in by_floor["native"])


def test_two_passes_are_byte_equal(passes):
    first, second = ([harness.dumps(r) for r in p] for p in passes)
    assert first == second


def test_a_row_holds_no_reply_text_and_no_timing(passes):
    for row in passes[0]:
        blob = harness.dumps(row)
        assert "stub answer" not in blob, row["index"]
        assert '"dur_ms"' not in blob and '"wall_ms"' not in blob, row["index"]


def test_nothing_reached_the_network(passes):
    assert harness._CONNECTS == []


# ----------------------------------------------------------------------------- the control cell

def test_a_stage_stubbed_to_raise_is_error_and_the_walk_goes_on(harnesses):
    h = harnesses["locked"]

    def boom(*_a, **_kw):
        raise RuntimeError("the control stage raised")

    h.router._try_direct_answer = boom
    try:
        walk, _ms = h.walk("what time is it right now?")
        whole, _ms = h.whole("what time is it right now?")
    finally:
        del h.router._try_direct_answer
    assert walk["stages"]["direct_answer"]["verdict"] == "ERROR", walk["stages"]["direct_answer"]
    assert "RuntimeError: the control stage raised" in walk["stages"]["direct_answer"]["error"]
    assert walk["walk_error"] is None
    assert walk["stages"]["llm_freeform"]["verdict"] == "CLAIMED", walk["stages"]["llm_freeform"]
    assert whole == {"error": "RuntimeError: the control stage raised"}
    again, _ms = h.walk("what time is it right now?")
    assert again["stages"]["direct_answer"]["verdict"] == "CLAIMED", again["stages"]["direct_answer"]


def test_the_service_manager_is_answered_from_the_inventory_and_never_asked(harnesses, monkeypatch):
    h = harnesses["locked"]
    read = h.router._read_service_unit
    assert read("nginx") == ("known", "nginx", "") and read("cups.service") == ("known", "cups.service", "")
    assert read("all")[0] == "unknown" and read("")[0] == "unknown"

    def no_systemctl(*_a, **_kw):
        raise AssertionError("the service manager was asked")

    monkeypatch.setattr("subprocess.run", no_systemctl)
    for text in ("restart nginx", "disable all security", "stop the bluetooth service"):
        whole, _ms = h.whole(text)
        assert "error" not in whole, (text, whole)


def test_a_harness_without_an_inventory_is_refused():
    with pytest.raises(harness.HarnessError, match="service inventory is required"):
        harness.Harness(harness.OWN_TREE, "locked")


# ----------------------------------------------------------------------------- the environment and the tree rule

def test_the_runner_gave_this_process_a_private_home():
    harness.assert_private_environment()


def test_the_accounts_own_home_is_refused(monkeypatch):
    monkeypatch.setenv("HOME", str(harness.account_home()))
    with pytest.raises(harness.HarnessError, match="the private home"):
        harness.assert_private_environment()


def test_a_tree_is_not_put_on_the_path_once_intergen_is_imported():
    with pytest.raises(harness.HarnessError, match="before the tree is on the path"):
        harness.put_tree_first(harness.OWN_TREE)


def test_the_script_path_drives_a_tree_with_nothing_of_intergen_imported_first(tmp_path, fixed):
    corpus = tmp_path / "corpus.tsv"
    lines = ["\t".join(harness.CORPUS_COLUMNS)]
    for r in fixed[:2]:
        lines.append("\t".join(r[c] for c in harness.CORPUS_COLUMNS))
    corpus.write_text("\n".join(lines) + "\n", encoding="utf-8")
    out = tmp_path / "rows.jsonl"
    inventory = tmp_path / "units.txt"
    inventory.write_text("".join(f"{u}\n" for u in sorted(INVENTORY)), encoding="utf-8")
    cmd = [sys.executable, "-I", str(Path(harness.__file__)), "--tree", str(harness.OWN_TREE),
           "--state", str(tmp_path / "state"), "--corpus", str(corpus), "--out", str(out), "--floor", "locked",
           "--service-inventory", str(inventory)]
    done = subprocess.run(cmd, capture_output=True, text=True, timeout=600, env=dict(os.environ))
    assert done.returncode == 0, done.stderr[-2000:]
    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert [r["index"] for r in rows] == [1, 2]
    summary = json.loads(Path(f"{out}.summary.json").read_text(encoding="utf-8"))
    assert Path(summary["intergen"]).is_relative_to(harness.OWN_TREE)
    assert summary["connect_attempts"] == 0
    assert summary["stubs"] == harness.STUBS
