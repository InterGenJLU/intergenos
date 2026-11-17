"""The routing suite's mutation gate: named mutants of the ladder and of the contract, each of which the suite must
notice (the generated routing suite, leg 2.5).

    python3 -m intergen.tests.routing_suite.mutate --corpus <corpus.tsv> --scratch <empty dir> --out-dir <dir> \
        --service-inventory <units.txt> --service-inventory-sha256 <its sha256> [--jobs N]

Each mutant is an exact edit, applied exactly once, to a SCRATCH COPY of the tree's ``intergen`` package (or of the
contract table) — never to the tree itself. The gate routes the corpus through the unmutated copy and through every
mutant with the harness (as a script, at both floors) and judges every row with the failure table. A row is RED under a
mutant when its verdict or the clause it broke differs from the unmutated copy's; a mutant is CAUGHT when at least one
row is RED, and MISSED otherwise (a MISSED mutant names the classes it would hide: the classes of the rows whose route
it changed without changing a verdict). The unmutated copy is GREEN when a second run of it reproduces its own
verdicts row for row, and its rows equal the tree's own, so the gate's RED is the mutant's and not the copy's or the
dice's. The same script is the landing gate of a later ladder change: its own mutants, the suite noticing each.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from intergen.tests.routing_suite.contract import CONTRACT_TSV, load_contract
from intergen.tests.routing_suite.report import failure_rows, read_rows

HERE = Path(__file__).resolve().parent
TREE = HERE.parents[2]
HARNESS = HERE / "harness.py"


@dataclass(frozen=True)
class Mutant:
    name: str
    kind: str          # stage_removed | stages_swapped | gate_inverted | clause_loosened
    target: str        # "router" (intergen/router.py of the copy) or "contract" (the copy's contract table)
    old: str
    new: str
    note: str


# The direct answer's entry is a claim and an act: the act's attempt, and the
# claim's reading of the split, each found once.
_DA_ATTEMPT = ("        _kind, since = claim.act\n"
               "        _da = self._try_direct_answer(turn.user_input, turn.original_input, turn.t0)\n")
_DA_SPLIT = ("        if turn.decomposition.needs_decomposition:\n"
             "            return Claim(\"direct_answer\", why=(\"skipped\", _s, (\n")
_KW_START = "        # P1: Keyword/regex match. Not asked for a request held whole: the\n"
# The keyword block ends where its declined stage row names the run's reason
# (_declined_run_reason): the block's last two lines, found once.
_KW_END = ("                        reason=_declined_run_reason(\n"
           "                            result, \"no keyword rule answered\"))\n")
_GUARD_START = "        # ROUTE-TO-TOOLS GUARD (pre-P3): a DIRECT system-state question that P1/P2\n"
_GUARD_END = ("                            else \"held whole for the model \"\n"
              "                                 \"(route_compound_whole)\"))\n")
_CONTRACT_2_OLD = ("2\twhat is running\tdeterministic\tkeyword,semantic,system_map,llm_tools,direct_answer,cache,decomposed\t"
                   "current_data_offer,explicit_web_search,search_offer_run,llm_freeform,explain,memory,capability_question\t")
_CONTRACT_2_NEW = ("2\twhat is running\tdeterministic\tkeyword,semantic,system_map,llm_tools,direct_answer,cache,decomposed,"
                   "current_data_offer\texplicit_web_search,search_offer_run,llm_freeform,explain,memory,capability_question\t")

MUTANTS = (
    Mutant("direct_answer_removed", "stage_removed", "router", _DA_ATTEMPT,
           _DA_ATTEMPT.replace("_da = self._try_direct_answer(turn.user_input, turn.original_input, turn.t0)",
                               "_da = None"),
           "the direct-answer stage never answers: its turns fall to the stages below it"),
    Mutant("keyword_and_state_guard_swapped", "stages_swapped", "router", "", "",
           "the keyword stage and the state-question guard exchange places (the guard first, the keyword stage "
           "after the destructive barrier)"),
    Mutant("direct_answer_gate_inverted", "gate_inverted", "router", _DA_SPLIT,
           _DA_SPLIT.replace("if turn.decomposition.needs_decomposition:",
                             "if not turn.decomposition.needs_decomposition:"),
           "the direct answer runs only for a request the decomposer splits"),
    Mutant("class2_allows_the_current_data_offer", "clause_loosened", "contract", _CONTRACT_2_OLD, _CONTRACT_2_NEW,
           "class 2 moves current_data_offer from its forbidden to its allowed sources"),
)


def _block(text: str, start: str, end: str) -> tuple[int, int]:
    """The span of the block that opens with `start` and closes with `end`, each
    found EXACTLY once; an anchor found 0 or 2 or more times fails by its first
    line and its count."""
    for anchor in (start, end):
        found = text.count(anchor)
        if found != 1:
            raise ValueError(f"a block is not where the mutant expects it, once: "
                             f"{anchor.strip().splitlines()[0]!r} found {found} times")
    a = text.index(start)
    b = text.index(end, a) + len(end)
    return a, b


def _swap_blocks(text: str) -> str:
    """Exchange the keyword block with the state-question-guard block below it (each found once, whole)."""
    a0, a1 = _block(text, _KW_START, _KW_END)
    b0, b1 = _block(text, _GUARD_START, _GUARD_END)
    if not a1 <= b0:
        raise ValueError("the keyword block does not come before the guard block")
    return text[:a0] + text[b0:b1] + text[a1:b0] + text[a0:a1] + text[b1:]


def apply_mutant(m: Mutant, router_text: str, contract_text: str) -> tuple[str, str]:
    """The mutated (router.py, contract.tsv) texts; an edit that does not apply exactly once raises."""
    if m.kind == "stages_swapped":
        return _swap_blocks(router_text), contract_text
    source = router_text if m.target == "router" else contract_text
    if source.count(m.old) != 1:
        raise ValueError(f"mutant {m.name}: its edit applies {source.count(m.old)} times, not once")
    mutated = source.replace(m.old, m.new)
    return (mutated, contract_text) if m.target == "router" else (router_text, mutated)


def scratch_copy(tree: Path, dest: Path) -> Path:
    """A copy of the tree's intergen package (without its tests and bytecode) and of the contract table."""
    shutil.copytree(tree / "intergen", dest / "intergen",
                    ignore=shutil.ignore_patterns("__pycache__", "tests"))
    (dest / "contract.tsv").write_text(CONTRACT_TSV.read_text(encoding="utf-8"), encoding="utf-8")
    return dest


def run_harness(tree: Path, corpus: Path, state: Path, out: Path, jobs: int, inventory: Path,
                inventory_sha256: str) -> None:
    cmd = [sys.executable, "-I", "-B", str(HARNESS), "--tree", str(tree), "--state", str(state), "--corpus",
           str(corpus), "--out", str(out), "--floor", "both", "--jobs", str(jobs),
           "--service-inventory", str(inventory), "--service-inventory-sha256", inventory_sha256]
    done = subprocess.run(cmd, capture_output=True, text=True)
    if done.returncode != 0:
        raise RuntimeError(f"the harness exited {done.returncode} for {tree}: {done.stderr[-2000:]}")
    replayed = json.loads(Path(f"{out}.summary.json").read_text(encoding="utf-8")).get("service_inventory_sha256")
    if replayed != inventory_sha256:
        raise RuntimeError(f"the harness run for {tree} names the inventory {replayed}, not {inventory_sha256}")


def verdicts(rows_path: Path, contract_path: Path) -> dict[tuple, tuple]:
    judged = failure_rows("gate", read_rows(rows_path), load_contract(contract_path))
    return {(j["floor"], j["index"]): (j["verdict"], j["clause"], j["label_class"]) for j in judged}


def compare(reference: dict, mutant: dict) -> dict:
    red = [k for k in reference if reference[k][:2] != mutant.get(k, (None, None))[:2]]
    turns = Counter(f"{reference[k][0]}->{mutant[k][0]}" for k in red if k in mutant)
    return {"red": len(red), "turns": dict(sorted(turns.items())),
            "red_classes": dict(sorted(Counter(reference[k][2] for k in red).items()))}


def _routes(path: Path) -> dict[tuple, tuple]:
    out = {}
    for r in read_rows(path):
        w = r["whole"]
        out[(r["floor"], r["index"])] = (w.get("source"), w.get("winner_stage"), r["label_class"])
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--corpus", type=Path, required=True)
    ap.add_argument("--scratch", type=Path, required=True, help="an empty directory for the copies and their state")
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--service-inventory", type=Path, required=True, help="the harness's recorded unit names")
    ap.add_argument("--service-inventory-sha256", required=True,
                    help="the inventory's sha256: every harness run asserts it and names it in its summary")
    ap.add_argument("--only", action="append", help="run only the named mutant (repeatable)")
    args = ap.parse_args(argv)
    if args.scratch.exists() and any(args.scratch.iterdir()):
        raise SystemExit(f"REFUSED: {args.scratch} is not empty")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    router_text = (TREE / "intergen" / "router.py").read_text(encoding="utf-8")
    contract_text = CONTRACT_TSV.read_text(encoding="utf-8")
    inventory, inventory_sha = args.service_inventory.resolve(), args.service_inventory_sha256.strip().lower()
    report: dict = {"corpus": str(args.corpus.resolve()), "tree": str(TREE), "mutants": {},
                    "service_inventory": str(inventory), "service_inventory_sha256": inventory_sha}

    def leg(name: str, r_text: str, c_text: str) -> tuple[Path, Path]:
        copy = scratch_copy(TREE, args.scratch / name)
        (copy / "intergen" / "router.py").write_text(r_text, encoding="utf-8")
        (copy / "contract.tsv").write_text(c_text, encoding="utf-8")
        rows = args.out_dir / f"rows-{name}.jsonl"
        run_harness(copy, args.corpus, args.scratch / f"{name}-state", rows, args.jobs, inventory, inventory_sha)
        return rows, copy / "contract.tsv"

    ref_rows, ref_contract = leg("unmutated", router_text, contract_text)
    again_rows, _ = leg("unmutated-again", router_text, contract_text)
    tree_rows = args.out_dir / "rows-tree.jsonl"
    run_harness(TREE, args.corpus, args.scratch / "tree-state", tree_rows, args.jobs, inventory, inventory_sha)
    reference = verdicts(ref_rows, ref_contract)
    green = compare(reference, verdicts(again_rows, ref_contract))
    report["unmutated"] = {"rows": len(reference), "PASS": sum(v[0] == "PASS" for v in reference.values()),
                           "again_red": green["red"],
                           "equals_the_tree": ref_rows.read_bytes() == tree_rows.read_bytes(),
                           "GREEN": green["red"] == 0 and ref_rows.read_bytes() == tree_rows.read_bytes()}
    ref_routes = _routes(ref_rows)
    for m in MUTANTS:
        if args.only and m.name not in args.only:
            continue
        r_text, c_text = apply_mutant(m, router_text, contract_text)
        rows, contract_path = leg(m.name, r_text, c_text)
        result = compare(reference, verdicts(rows, contract_path))
        routes = _routes(rows)
        moved = [k for k in ref_routes if ref_routes[k][:2] != routes.get(k, (None, None))[:2]]
        result.update({"kind": m.kind, "target": m.target, "note": m.note, "routes_moved": len(moved),
                       "verdict": "CAUGHT" if result["red"] else "MISSED",
                       "hidden_classes": dict(sorted(Counter(ref_routes[k][2] for k in moved).items()))
                       if not result["red"] else {}})
        report["mutants"][m.name] = result
    (args.out_dir / "mutation-report.json").write_text(json.dumps(report, sort_keys=True, indent=1) + "\n",
                                                       encoding="utf-8")
    for name, r in report["mutants"].items():
        print(f"{r['verdict']} {name} ({r['kind']}): {r['red']} rows RED {r['turns']}; routes moved {r['routes_moved']}")
    print(f"unmutated GREEN={report['unmutated']['GREEN']} (again RED {green['red']}, "
          f"equals the tree {report['unmutated']['equals_the_tree']})")
    print(f"every leg replayed the service inventory {inventory} at sha256 {inventory_sha}")
    caught = all(r["verdict"] == "CAUGHT" for r in report["mutants"].values())
    return 0 if caught and report["unmutated"]["GREEN"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
