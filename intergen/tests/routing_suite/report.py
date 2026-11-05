"""The routing suite's first-run tables: the failure table per class and the capture matrix (the generated routing
suite, leg 2.4), read from the harness's rows.

    python3 -m intergen.tests.routing_suite.report --rows <tree>=<rows.jsonl> [--rows ...] --out-dir <dir>

The failure table judges each phrasing's whole-ladder winner against the contract row of the class the phrasing
BELONGS to (its label: a negative template's phrasing is a near-miss labelled with another class). The winner's facets
are its source, its stage (where the tree records ladder stages), the intent its keyword or semantic match returned
(when the winner is that stage) and every tool it dispatched. The verdict, in this order:

* FAIL ``route_error`` — route() raised;
* FAIL ``forbidden_<facet>:<name>`` — the winner is forbidden for the class (sources, stages, intents, tools in turn);
* PASS — the source allowed, the stage allowed (or not recorded by the tree), the intent allowed (or none matched),
  every dispatched tool allowed, and, for a class that names a required argument, a dispatched tool call carrying one
  of the phrasing's content words (``required_argument``: the contract's words read by this shared-word proxy). A tool
  route decided without a call yet (decide_only hands the turn to the model, which makes the call later) is PASS with
  the clause ``unread:required_argument``: the argument cannot be read before the call exists;
* NEAR-MISS ``near_miss:<class>`` — not allowed for the class, not forbidden, and allowed for one of its near-miss
  classes (the confusion the contract names);
* FAIL ``not_allowed_<facet>:<name>`` otherwise.

The capture matrix counts, per tree, floor, class and stage, the phrasings the stage CLAIMED in the per-stage walk and
the phrasings it WON in the whole ladder. A tree that records no ladder stages has no stage axis: its claims are keyed
``source:<source>`` instead, and its stage clauses are not read (the table names it).
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from intergen.tests.routing_suite.contract import ClassContract, load_contract

VERDICT_ORDER = ("PASS", "FAIL", "NEAR-MISS")
_WORD = re.compile(r"[a-z][a-z0-9._+-]{2,}")
_STOP = frozenset("the and you your my me for can could would please just tell show what why how is are was it its "
                  "this that with from have has had not don't does doesn't now right again also too any all".split())
ROW_COLUMNS = ("tree", "floor", "index", "grammar_class", "label_class", "kind", "template_id", "verdict", "clause",
               "winner_stage", "source", "intent", "tools", "text")
TABLE_COLUMNS = ("tree", "floor", "class", "rows", "PASS", "FAIL", "NEAR-MISS", "pass_notes", "fail_clauses",
                 "shortest_failing")
MATRIX_COLUMNS = ("tree", "floor", "class", "stage", "claimed", "won")


def read_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle]


def winner_intent(whole: dict) -> str | None:
    stage, source = whole.get("winner_stage"), whole.get("source")
    intents = whole.get("intents") or {}
    kind = "keyword" if "keyword" in (stage, source) else "semantic" if "semantic" in (stage, source) else None
    if kind is None:
        return None
    named = [i for i in intents.get(kind, []) if i]
    return named[-1] if named else None


def winner_tools(whole: dict) -> list[str]:
    return sorted({*whole.get("tool_calls", []), *(d[0] for d in whole.get("dispatched", []))})


def _carries_argument(whole: dict, text: str) -> bool:
    words = {w for w in _WORD.findall(text.lower()) if w not in _STOP}
    for _name, arguments in whole.get("dispatched", []):
        blob = json.dumps(arguments, sort_keys=True).lower()
        if any(w in blob for w in words):
            return True
    return False


def _allowed_facets(c: ClassContract, source, stage, intent, tools) -> str | None:  # noqa: ANN001
    """The first facet the class does not allow, or None when every facet is allowed."""
    if source not in c.allowed_sources:
        return f"not_allowed_sources:{source}"
    if stage is not None and stage not in c.allowed_stages:
        return f"not_allowed_stages:{stage}"
    if intent is not None and intent not in c.allowed_intents:
        return f"not_allowed_intents:{intent}"
    extra = [t for t in tools if t not in c.allowed_tools]
    if extra:
        return f"not_allowed_tools:{extra[0]}"
    return None


def judge(row: dict, contract: dict[int, ClassContract], records_stages: bool) -> tuple[str, str]:
    """(verdict, clause) for one harness row against its label class's contract row."""
    whole = row["whole"]
    if "error" in whole:
        return "FAIL", "route_error"
    c = contract[int(row["label_class"])]
    source = whole.get("source")
    stage = whole.get("winner_stage") if records_stages else None
    intent = winner_intent(whole)
    tools = winner_tools(whole)
    if source in c.forbidden_sources:
        return "FAIL", f"forbidden_sources:{source}"
    if stage is not None and stage in c.forbidden_stages:
        return "FAIL", f"forbidden_stages:{stage}"
    if intent is not None and intent in c.forbidden_intents:
        return "FAIL", f"forbidden_intents:{intent}"
    bad = [t for t in tools if t in c.forbidden_tools]
    if bad:
        return "FAIL", f"forbidden_tools:{bad[0]}"
    missing = _allowed_facets(c, source, stage, intent, tools)
    if missing is None:
        if c.required_argument and not whole.get("dispatched") and source == "llm_tools" and not whole.get("handled"):
            # decide_only: the tool route hands the turn on and the model makes the call later; nothing to read yet
            return "PASS", "unread:required_argument"
        if c.required_argument and not _carries_argument(whole, row["text"]):
            return "FAIL", "required_argument"
        return "PASS", ""
    for near in sorted(c.near_miss_classes):
        if _allowed_facets(contract[near], source, stage, intent, tools) is None:
            return "NEAR-MISS", f"near_miss:{near}"
    return "FAIL", missing


def tree_records_stages(rows: list[dict]) -> bool:
    return any(r["whole"].get("stages") for r in rows)


def failure_rows(tree: str, rows: list[dict], contract: dict[int, ClassContract]) -> list[dict]:
    stages = tree_records_stages(rows)
    out = []
    for r in rows:
        verdict, clause = judge(r, contract, stages)
        w = r["whole"]
        out.append({"tree": tree, "floor": r["floor"], "index": r["index"], "grammar_class": r["grammar_class"],
                    "label_class": r["label_class"], "kind": r["kind"], "template_id": r["template_id"],
                    "verdict": verdict, "clause": clause, "winner_stage": w.get("winner_stage") or "",
                    "source": w.get("source") or "", "intent": winner_intent(w) or "",
                    "tools": ",".join(winner_tools(w)), "text": r["text"]})
    return out


def failure_table(judged: list[dict]) -> list[dict]:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for j in judged:
        groups[(j["tree"], j["floor"], int(j["label_class"]))].append(j)
    out = []
    for (tree, floor, cls), items in sorted(groups.items()):
        counts = Counter(j["verdict"] for j in items)
        clauses = Counter(j["clause"] for j in items if j["verdict"] != "PASS")
        notes = Counter(j["clause"] for j in items if j["verdict"] == "PASS" and j["clause"])
        shortest = {}
        for j in items:
            if j["verdict"] != "PASS":
                best = shortest.get(j["clause"])
                if best is None or (len(j["text"]), j["index"]) < (len(best["text"]), best["index"]):
                    shortest[j["clause"]] = j
        out.append({"tree": tree, "floor": floor, "class": cls, "rows": len(items),
                    **{v: counts.get(v, 0) for v in VERDICT_ORDER},
                    "pass_notes": ";".join(f"{k}={n}" for k, n in sorted(notes.items())),
                    "fail_clauses": ";".join(f"{k}={n}" for k, n in sorted(clauses.items(), key=lambda kv: (-kv[1], kv[0]))),
                    "shortest_failing": ";".join(f"{k}=#{shortest[k]['index']} {shortest[k]['text']}"
                                                 for k, _n in sorted(clauses.items(), key=lambda kv: (-kv[1], kv[0])))})
    return out


def capture_matrix(tree: str, rows: list[dict]) -> list[dict]:
    stages = tree_records_stages(rows)
    claimed: Counter = Counter()
    won: Counter = Counter()
    for r in rows:
        cls = int(r["label_class"])
        w, k = r["whole"], r["walk"]
        if stages:
            for stage, entry in k["stages"].items():
                if entry["verdict"] == "CLAIMED":
                    claimed[(r["floor"], cls, stage)] += 1
            if w.get("winner_stage"):
                won[(r["floor"], cls, w["winner_stage"])] += 1
        else:
            for src in {c["source"] for c in k["claims"] if c.get("source")}:
                claimed[(r["floor"], cls, f"source:{src}")] += 1
            if w.get("source") and "error" not in w:
                won[(r["floor"], cls, f"source:{w['source']}")] += 1
    keys = sorted(set(claimed) | set(won), key=lambda t: (t[0], t[1], t[2]))
    return [{"tree": tree, "floor": f, "class": c, "stage": s, "claimed": claimed.get((f, c, s), 0),
             "won": won.get((f, c, s), 0)} for f, c, s in keys]


def write_tsv(path: Path, columns: tuple[str, ...], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        w = csv.writer(handle, delimiter="\t", lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
        w.writerow(columns)
        for r in rows:
            w.writerow([r[c] for c in columns])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rows", action="append", required=True, help="<tree label>=<harness rows.jsonl>")
    ap.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args(argv)
    contract = load_contract()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    judged_all, table, matrix = [], [], []
    for spec in args.rows:
        tree, _, path = spec.partition("=")
        rows = read_rows(Path(path))
        judged = failure_rows(tree, rows, contract)
        write_tsv(args.out_dir / f"failure-rows-{tree}.tsv", ROW_COLUMNS, judged)
        judged_all.extend(judged)
        matrix.extend(capture_matrix(tree, rows))
        print(f"{tree}: {len(rows)} rows, ladder stages recorded: {tree_records_stages(rows)}; "
              + ", ".join(f"{v} {sum(1 for j in judged if j['verdict'] == v)}" for v in VERDICT_ORDER))
    table = failure_table(judged_all)
    write_tsv(args.out_dir / "failure-table.tsv", TABLE_COLUMNS, table)
    write_tsv(args.out_dir / "capture-matrix.tsv", MATRIX_COLUMNS, matrix)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
