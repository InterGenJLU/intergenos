"""The routing suite's mutation gate applies each named mutant exactly once and notices it.

Leg 2.5 of the generated routing suite. The fixed mutant set is a ratchet on the tree: a mutant whose edit no longer
applies exactly once to router.py or the contract table fails here, so the gate is kept in step with the ladder. Every
mutated router.py still compiles, the swap exchanges its two blocks whole, the loosened contract still loads and keeps
the contract's own invariants, and the comparison counts a changed verdict as RED. One mutant is fired end to end on
four phrasings the direct answer serves: the unmutated copy reproduces itself and the tree (GREEN) and the mutant is
CAUGHT, every leg replaying the one service inventory at its asserted sha256.
"""
from __future__ import annotations

import ast
import hashlib
import json

import pytest

from intergen.tests.routing_suite import harness
from intergen.tests.routing_suite.contract import CONTRACT_TSV, load_contract
from intergen.tests.routing_suite.mutate import MUTANTS, TREE, apply_mutant, compare, main

ROUTER = (TREE / "intergen" / "router.py").read_text(encoding="utf-8")
CONTRACT = CONTRACT_TSV.read_text(encoding="utf-8")


def test_the_fixed_mutant_set_covers_the_four_kinds():
    assert {m.kind for m in MUTANTS} == {"stage_removed", "stages_swapped", "gate_inverted", "clause_loosened"}
    assert len({m.name for m in MUTANTS}) == len(MUTANTS)


@pytest.mark.parametrize("mutant", MUTANTS, ids=lambda m: m.name)
def test_every_mutant_applies_once_changes_its_target_and_compiles(mutant):
    router, contract = apply_mutant(mutant, ROUTER, CONTRACT)
    changed = router if mutant.target == "router" else contract
    original = ROUTER if mutant.target == "router" else CONTRACT
    assert changed != original
    assert (router == ROUTER) == (mutant.target == "contract")
    ast.parse(router)


def _the_steps(router_text: str) -> list[str]:
    (table,) = [node.value for node in ast.parse(router_text).body if isinstance(node, ast.Assign)
                and any(getattr(target, "id", None) == "LADDER_STEPS" for target in node.targets)]
    return [entry.value for entry in table.elts]


def test_the_swap_exchanges_the_two_entries_in_the_table_of_steps_and_nothing_else():
    mutant = next(m for m in MUTANTS if m.kind == "stages_swapped")
    swapped, _contract = apply_mutant(mutant, ROUTER, CONTRACT)
    assert sorted(swapped.split()) == sorted(ROUTER.split())
    before, after = _the_steps(ROUTER), _the_steps(swapped)
    keyword, guard = before.index("_claim_keyword"), before.index("_ladder_state_question_guard")
    assert keyword < guard
    assert (after[keyword], after[guard]) == ("_ladder_state_question_guard", "_claim_keyword")
    assert [name for at, name in enumerate(after) if at not in (keyword, guard)] == [
        name for at, name in enumerate(before) if at not in (keyword, guard)]
    # The reading the entries between the two read is committed above both, in the swapped table too.
    assert after.index("_claim_system_noun_teach") < min(after.index("_ladder_semantic"), after.index("_ladder_system_map"))


def test_the_loosened_contract_loads_and_keeps_its_invariants(tmp_path):
    m = next(m for m in MUTANTS if m.kind == "clause_loosened")
    _router, contract = apply_mutant(m, ROUTER, CONTRACT)
    path = tmp_path / "contract.tsv"
    path.write_text(contract, encoding="utf-8")
    rows = load_contract(path)
    assert "current_data_offer" in rows[2].allowed_sources
    assert "current_data_offer" not in rows[2].forbidden_sources
    for row in rows.values():
        assert not row.allowed_sources & row.forbidden_sources


def test_a_mutant_that_no_longer_applies_is_refused():
    m = next(m for m in MUTANTS if m.kind == "gate_inverted")
    with pytest.raises(ValueError, match="not once"):
        apply_mutant(m, ROUTER.replace(m.old, ""), CONTRACT)


def test_the_comparison_counts_a_changed_verdict_or_clause_as_red():
    ref = {("locked", 1): ("PASS", "", "2"), ("locked", 2): ("FAIL", "forbidden_sources:x", "2")}
    assert compare(ref, dict(ref))["red"] == 0
    moved = {**ref, ("locked", 2): ("FAIL", "forbidden_stages:x", "2")}
    assert compare(ref, moved) == {"red": 1, "turns": {"FAIL->FAIL": 1}, "red_classes": {"2": 1}}


def test_the_gate_catches_an_inverted_gate_and_the_unmutated_copy_is_green(tmp_path):
    texts = ("what time is it", "what is the uptime", "what's my hostname", "how much free space is on the disk")
    corpus = tmp_path / "corpus.tsv"
    lines = ["\t".join(harness.CORPUS_COLUMNS)]
    lines += ["\t".join(("2", "positive", "2", "t", "0 0", t, "", "")) for t in texts]
    corpus.write_text("\n".join(lines) + "\n", encoding="utf-8")
    out = tmp_path / "out"
    inventory = tmp_path / "units.txt"
    head = "".join(f"# {key}: the named test's fixture\n" for key in ("machine", "recorded", "tree", "command"))
    inventory.write_text(head + "sshd.service\n", encoding="utf-8")
    sha = hashlib.sha256(inventory.read_bytes()).hexdigest()
    rc = main(["--corpus", str(corpus), "--scratch", str(tmp_path / "scratch"), "--out-dir", str(out),
               "--only", "direct_answer_gate_inverted", "--service-inventory", str(inventory),
               "--service-inventory-sha256", sha])
    report = json.loads((out / "mutation-report.json").read_text(encoding="utf-8"))
    assert report["service_inventory_sha256"] == sha
    assert report["unmutated"]["GREEN"] is True, report["unmutated"]
    assert report["unmutated"]["equals_the_tree"] is True
    m = report["mutants"]["direct_answer_gate_inverted"]
    assert m["verdict"] == "CAUGHT", m
    assert m["red"] >= 1 and m["routes_moved"] >= 1
    assert rc == 0
