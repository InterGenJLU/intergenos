"""The routing suite's claims driver: every entry of the ladder asked for its claim on every phrasing (the generated
routing suite, the measure a classifier's table is stated from).

    python3 -I <tree>/intergen/tests/routing_suite/classify.py --tree <tree> --state <empty dir> --corpus <corpus.tsv> \
        --out <claims.jsonl> --service-inventory <file> --service-inventory-sha256 <sha256>

For every phrasing of the corpus, on each floor, ONE JSON row: the corpus columns and two passes over the ladder, both
through the harness beside this file (its private home, its stubs, its pinned readings, its seed, its stated package
record, its stop where an ask of the package manager was not stated):

* ``a``, THE CLAIMS ALONE: a turn is made and every step of ``LADDER_STEPS`` is called on it in order. A step that
  returns a claim is noted by one cell; a claim that does not claim the turn has its changes committed by the walk's
  own ``_commit_declining``, as the ladder commits them; NO ACT IS RUN and no note of a claim is written. While a step
  runs, every call of the trace's writers, of the router's trail and history writers, of a tool, of the model and of a
  socket is counted, and a step that made one is named in ``a_writes`` with its counts: a claim's evaluation is to
  write nothing, and this pass is where a write shows (``TRACE_READINGS`` names the one counted call that is a
  reading; the summary counts it apart). A step that raises is the cell ``!`` and is named in
  ``a_errors``; the pass goes on to the next step.
* ``b``, THE SUITE'S OWN WALK: the harness's ``walk`` (the tree's ``_route_impl`` with every return a recorded claim,
  each act run under the harness's stubs), with every claim the walk notes on its own turn kept as a cell, in the
  order of the steps that return a claim. A claim noted on another turn while the walk runs (an act that walks the
  ladder again for a text of its own) is counted (``b_nested``) and is no cell; the claims of a follow-up's prior
  turn, which the harness routes whole before the walk, are neither.

A cell: ``-`` a step that returned no claim; ``s`` or ``d`` a claim that does not claim the turn (its path-stage note
says skipped or declined; ``n`` where it gives none); ``!`` a step that raised (pass ``a``); for a claim that claims
the turn the list ``[outcome, answerer, intent, tool, act, gates, argument names, decline]``, the outcome ``f`` (firm)
or ``c`` (conditional), the act by its kind, and whether a decline is already made.

The summary (``<out>.summary.json``) names the steps in their order, the writers counted, and the counts of rows
with an error, a write, an ask the stated record does not hold, and a walk that ended early. ``--plant write`` is the
control: one step is made to write a trace record before it answers, so every row names that step in ``a_writes``.
``--order ba`` runs pass ``b`` before pass ``a`` on every row: the rows are the same where neither pass leaves
anything behind for the other. Determinism is the harness's: two runs of one corpus at one tree are byte-equal.

THE COUNTS (``--counts <file>``, ``--check-counts <file>``): from the rows as written, for pass ``a``, the rows each
pattern entry/outcome/answerer/intent/tool stands in by labelled class, and the rows of each class by kind, with the
sha256 of the rows and of the corpus they were counted from. ``claims_counts.json`` beside this file is that file
for the corpus at the seed of record: the table of intergen/route_classifier.py is stated from it, and its test
recomputes the table's criterion from it. ``--check-counts`` runs the measure again, compares the counts byte for
byte and exits 1 on a difference, so the kept file is the counts of the tree it stands in or the check fails. Both
forms want the whole measure: both floors in the order ab, with no --limit, --shard or --plant. The two forms together
are refused (exit 64): the check holds a KEPT file to the run, and a file the same run wrote is no kept file.

THE ERROR CELLS ride the counts too (``error_cells``). Pass ``a`` runs no act, so a step that reads a field of the turn
which only the act of an earlier claim would have set raises, and its cell is ``!``: a pattern is counted only where a
cell is a claim, so THE MEASURE IS BLIND at such a cell. The counts name each step that raised with the cells of each
field of the turn its error names (the error's type where it names none), and for each labelled class the rows that
hold such a cell: what the measure did not see is held by the kept file like every count of what it did see.

THE TEXT PASS rides the counts (``text`` in the counts file). The classifier's second family reads the turn's own text:
its tokens, and its verbs through the forms of the leaf, by the one rule of intergen/route_classifier.py, the module OF
THE TREE. A row's text is the corpus's own, so nothing here asks the router. A template is on the HELD side where the
last byte of the sha256 of the classifier's SIDE_CONSTANT, a colon and the template's id is odd, and on the READ side
otherwise. THE SET is fixed from the READ rows alone, which are all that the function that fixes it is handed: every
word and every verb that stands in at least LEAST_ROWS read phrasings, at least SHARE of them labelled one class, on at
least LEAST_TEMPLATES read templates of that class (a row counts by its label, whatever its kind; a feature of a class
the text names none of is counted and left out). The set's sha256 is printed, and ONLY THEN is the held side counted:
for each feature its held phrasings, those of its class and the held templates of its class it stands on. The counts
carry that sha256 beside the number of sets counted on the held side so far, and for each labelled class and kind the
templates and the phrasings of each side, 0 written as 0. Every floor must give the one set and the one count, or the
run is refused: a text reads nothing a floor changes.

THE PAIR FAMILY rides the text pass too (``pairs`` in the text counts): a pair is two features of one turn's own text,
written in the order of the sorted features. ITS SET is fixed by the same rule from the READ rows alone and its own
sha256 is printed before a held row is counted; the counts carry each pair with the columns of a feature, the pair's
two features where a feature has its kind and its word. It is a COUNT and no more: the table of
intergen/route_classifier.py states no pair and the classifier reads none.

BESIDE THEM the counts carry what no rule reads: the same sides by the class of the GRAMMAR a template is written in (a
near miss stands beside one grammar and is labelled with another class); for each feature its held phrasings under
another label and its held near-miss phrasings beside the grammar of its own class; for each side the phrasings that
hold an apostrophe, a quoting apostrophe (one with no letter or digit on one of its sides), a typographic apostrophe
or quote, a double quote; THE TEXTS ON BOTH SIDES (a text two templates write may stand on the READ side and on the
HELD side, and a held count takes its held phrasings as unseen): how many there are and, for each labelled class, the
READ and the HELD phrasings of them, by the text itself and by its tokens under the classifier's one rule; and THE
CLASSES BELOW A FLOOR OF THE SIDES, by name: by label, each class whose positive
templates stand below LEAST_TEMPLATES on a side; by label and by the class of the grammar, each class whose near-miss
templates all stand on one side. That last count is a REPORT, printed on a line of the run and written in the counts:
no run is refused for it.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import itertools
import json
import os
import random
import re
import subprocess
import sys
import time
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
# The trace's functions a route calls, counted while a step runs (each passed on).
TRACE_WRITERS = ("emit", "calling", "called", "path_entry", "path_note", "path_take_note", "path_why", "path_stages",
                 "path_stage", "path_final", "route_path", "model_request", "bind_context")
# The router's own writers below the hold, counted the same way.
ROUTER_WRITERS = ("_trail_note", "_append_history")
# A counted call that the claims' own static reach names a reading, not a write (the note a retrieval left for its
# caller, handed over and removed inside the one question): counted apart.
TRACE_READINGS = ("trace.path_take_note",)
PLANTED_STEP = "_claim_identity"
SUMMED = ("rows", "a_rows_with_errors", "a_error_cells", "a_write_cells_in_claims", "a_reading_cells_in_claims",
          "a_write_cells_in_other_steps", "a_rows_not_stated", "b_rows_ended_early", "b_nested_claims",
          "connect_attempts")


def load_harness():  # noqa: ANN201
    """The harness beside this file, loaded by its path: it imports nothing of the package at its head, so the tree
    rule is its own to keep."""
    spec = importlib.util.spec_from_file_location("routing_suite_harness", HERE / "harness.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class Counts:
    """How often each counted writer was called, and what the harness itself captured."""

    def __init__(self, h, harness):  # noqa: ANN001
        self.h, self.harness, self.calls, self._undo = h, harness, {}, []

    def _counted(self, name, real):  # noqa: ANN001, ANN202
        def counted(*args, **kwargs):  # noqa: ANN002, ANN003
            self.calls[name] = self.calls.get(name, 0) + 1
            return real(*args, **kwargs)
        return counted

    def install(self, trace) -> list[str]:  # noqa: ANN001
        names = []
        for name in TRACE_WRITERS:
            real = getattr(trace, name, None)
            if callable(real):
                setattr(trace, name, self._counted(f"trace.{name}", real))
                self._undo.append((trace, name, real, True))
                names.append(f"trace.{name}")
        for name in ROUTER_WRITERS:
            real = getattr(self.h.router, name, None)
            if callable(real):
                setattr(self.h.router, name, self._counted(f"router.{name}", real))
                self._undo.append((self.h.router, name, real, False))
                names.append(f"router.{name}")
        return names + ["dispatch", "model", "connect"]

    def remove(self) -> None:
        for owner, name, real, put_back in reversed(self._undo):
            if put_back:
                setattr(owner, name, real)
            else:
                delattr(owner, name)
        del self._undo[:]

    def now(self) -> dict:
        return dict(self.calls, dispatch=len(self.h.calls), model=self.h.model_calls["n"],
                    connect=len(self.harness._CONNECTS))

    @staticmethod
    def since(before: dict, after: dict) -> dict:
        return {name: after[name] - before.get(name, 0) for name in sorted(after)
                if after[name] != before.get(name, 0)}


def cell(router_module, said):  # noqa: ANN001, ANN201
    """What one step said, as a cell (the module's docstring)."""
    if not isinstance(said, router_module.Claim):
        return "-" if said is None else "answered"
    if said.outcome == "none":
        return said.why[0][0] if said.why else "n"
    arguments = [a[0] if isinstance(a, tuple) and a else str(a) for a in (said.arguments or ())]
    return [said.outcome[0], said.answerer, said.intent, said.tool, said.act[0] if said.act else None,
            list(said.gates), arguments, bool(said.decline)]


def claims_alone(h, harness, counts, text: str, prior: str) -> dict:  # noqa: ANN001
    """Pass ``a``: every step asked on one turn, no act run."""
    router_module, router = h.router_module, h.router
    h._fresh(prior)
    random.seed(harness.SEED)
    turn = router_module._LadderTurn(text, decide_only=True, review_callback=None)
    cells, errors, writes, not_stated = [], [], [], []
    for name in router_module.LADDER_STEPS:
        before = counts.now()
        try:
            said = getattr(router, name)(turn)
            if isinstance(said, router_module.Claim) and said.outcome == "none":
                router._commit_declining(turn, said)
            cells.append(cell(router_module, said))
        except (Exception, harness.PackageNameNotStated) as exc:
            cells.append("!")
            errors.append([name, harness._scrub(f"{type(exc).__name__}: {exc}")[:160]])
        wrote = counts.since(before, counts.now())
        if wrote:
            writes.append([name, wrote])
        if h.package_asks_not_stated:
            not_stated.append([name, harness._scrub(repr(h.package_asks_not_stated))[:160]])
            del h.package_asks_not_stated[:]
    return {"a": cells, "a_errors": errors, "a_writes": writes, "a_not_stated": not_stated}


def suites_walk(h, harness, text: str, prior: str) -> dict:  # noqa: ANN001
    """Pass ``b``: the harness's walk, with every claim it notes kept as a cell."""
    router_module, router = h.router_module, h.router
    seen, turns, nested, walking = [], [], [], []
    real, fresh = router._note_claim, h._fresh

    def note(turn, claim):  # noqa: ANN001, ANN202
        if walking:
            if not turns:
                turns.append(turn)
            if turn is turns[0]:
                seen.append(cell(router_module, claim))
            else:   # an act that walks the ladder again does it on a turn of its own
                nested.append(claim.stage)
        return real(turn, claim)

    def fresh_then_walking(before: str) -> None:
        fresh(before)   # a follow-up's prior turn is routed here, whole: its claims are not this walk's
        walking.append(True)

    router._note_claim = note
    h._fresh = fresh_then_walking
    try:
        walk, _ms = h.walk(text, prior)
    finally:
        del router._note_claim
        del h._fresh
    first = walk["first_claim"]
    return {"b": seen, "b_first": [first["stage"], first["source"]] if first else None,
            "b_error": walk["walk_error"], "b_stage_errors": len(walk["errors"]), "b_nested": len(nested)}


def run_floor(h, harness, rows: list[dict], order: str, plant: str) -> tuple[list[dict], list[str]]:  # noqa: ANN001
    from intergen import glass as trace
    counts = Counts(h, harness)
    counted = counts.install(trace)
    planted = None
    if plant == "write":
        planted = getattr(h.router, PLANTED_STEP)

        def writes_first(turn):  # noqa: ANN001, ANN202
            trace.emit("decision", "planted_by_the_control", detail={"control": True})
            return planted(turn)

        setattr(h.router, PLANTED_STEP, writes_first)
    out = []
    try:
        for row in rows:
            prior = row.get("prior_text", "")
            if order == "ab":
                a = claims_alone(h, harness, counts, row["text"], prior)
                b = suites_walk(h, harness, row["text"], prior)
            else:
                b = suites_walk(h, harness, row["text"], prior)
                a = claims_alone(h, harness, counts, row["text"], prior)
            out.append({**row, "floor": h.floor, **a, **b})
    finally:
        if planted is not None:
            delattr(h.router, PLANTED_STEP)
        counts.remove()
    return out, counted


def summarize(rows: list[dict]) -> dict:
    cells = [(step, set(wrote) - set(TRACE_READINGS), set(wrote) & set(TRACE_READINGS))
             for r in rows for step, wrote in r["a_writes"]]
    in_claims = sum(1 for step, wrote, _ in cells if wrote and step.startswith("_claim_"))
    readings = sum(1 for step, _, read in cells if read and step.startswith("_claim_"))
    in_other = sum(1 for step, wrote, _ in cells if wrote and not step.startswith("_claim_"))
    return {"rows": len(rows),
            "a_rows_with_errors": sum(1 for r in rows if r["a_errors"]),
            "a_error_cells": sum(len(r["a_errors"]) for r in rows),
            "a_write_cells_in_claims": in_claims, "a_reading_cells_in_claims": readings,
            "a_write_cells_in_other_steps": in_other,
            "a_rows_not_stated": sum(1 for r in rows if r["a_not_stated"]),
            "b_rows_ended_early": sum(1 for r in rows if r["b_error"] is not None),
            "b_nested_claims": sum(r["b_nested"] for r in rows)}


def counts_of(rows: list[dict], steps: list[str]) -> dict:
    """For pass ``a``: the rows each pattern stands in by labelled class, and the rows of each class by kind."""
    entries = [(i, step[len("_claim_"):]) for i, step in enumerate(steps) if step.startswith("_claim_")]
    patterns: dict = {}
    by_class: dict = {}
    for row in rows:
        label = str(row["label_class"])
        kinds = by_class.setdefault(label, {})
        kinds[row["kind"]] = kinds.get(row["kind"], 0) + 1
        for pattern in {f"{entry}/" + "/".join(str(field) for field in row["a"][i][:4])
                        for i, entry in entries if isinstance(row["a"][i], list)}:
            stands = patterns.setdefault(pattern, {})
            stands[label] = stands.get(label, 0) + 1
    return {"patterns": patterns, "rows_by_class_and_kind": by_class}


# What an error of pass ``a`` says where it names a field of the turn that nothing set.
MISSING_FIELD = re.compile(r"has no attribute '(\w+)'")


def error_cells_of(rows: list[dict]) -> dict:
    """For pass ``a``: the cells of each step that raised, by the field of the turn its error names (the error's type
    where it names none), and the rows that hold such a cell by labelled class."""
    cells: dict = {}
    by_class: dict = {}
    for row in rows:
        if row["a_errors"]:
            label = str(row["label_class"])
            by_class[label] = by_class.get(label, 0) + 1
        for step, said in row["a_errors"]:
            named = MISSING_FIELD.search(said)
            field = named.group(1) if named else said.split(":", 1)[0]
            of_step = cells.setdefault(step, {})
            of_step[field] = of_step.get(field, 0) + 1
    return {"cells_by_step_and_field": cells, "rows_by_class": by_class}


TEXT_COLUMNS = ("kind", "word", "class", "read phrasings", "read phrasings of the class",
                "read templates of the class", "held phrasings", "held phrasings of the class",
                "held templates of the class", "held phrasings under another label",
                "held near-miss phrasings beside the grammar of the class")
# A pair's columns: its two features, each [kind, word], then the columns of a feature from the class on.
PAIR_COLUMNS = ("first", "second", *TEXT_COLUMNS[2:])
# The quoting characters a phrasing may hold, each counted by its own pattern.
QUOTING = (("apostrophe", re.compile("'")),
           ("quoting_apostrophe", re.compile(r"(?<![^\W_])'|'(?![^\W_])")),
           ("typographic_apostrophe_or_quote", re.compile("[‘’“”]")),
           ("double_quote", re.compile('"')))


def load_classifier(tree: Path):  # noqa: ANN201
    """intergen/route_classifier.py OF THE TREE: the tree is put first on the path where nothing of the package is
    imported yet (the parent of --jobs), and what was imported is asserted to be the tree's own."""
    harness = sys.modules["routing_suite_harness"]
    if not harness.intergen_modules():
        harness.put_tree_first(tree)
    harness.assert_tree_imported(tree)
    from intergen import route_classifier
    if not Path(route_classifier.__file__).resolve().is_relative_to(tree.resolve()):
        raise harness.HarnessError(f"the classifier was imported from {route_classifier.__file__}, not from {tree}")
    return route_classifier


def side_of(template_id: str, constant: str) -> str:
    """HELD or READ: a function of the template's own id and the one constant."""
    return "HELD" if hashlib.sha256(f"{constant}:{template_id}".encode("utf-8")).digest()[-1] & 1 else "READ"


def one_feature(classifier, text: str):  # noqa: ANN001, ANN201
    """THE SET's family: each feature the classifier's one rule reads of a text, its (kind, word)."""
    return classifier.text_features(text)


def two_features(classifier, text: str):  # noqa: ANN001, ANN201
    """THE PAIR FAMILY: every two features of one text, each pair in the order of the sorted features."""
    return itertools.combinations(sorted(classifier.text_features(text)), 2)


def text_stands(rows: list[dict], classifier, family=one_feature) -> dict:  # noqa: ANN001
    """For each feature of the text (each pair, with the pair family): the rows it stands in, by labelled class, the
    templates of each class, and its near-miss rows by the class of the grammar they are written beside."""
    stands: dict = {}
    for row in rows:
        label = int(row["label_class"])
        for feature in family(classifier, row["text"]):
            seen = stands.setdefault(feature, {"rows": 0, "by_class": {}, "templates": {}, "near_misses": {}})
            seen["rows"] += 1
            seen["by_class"][label] = seen["by_class"].get(label, 0) + 1
            seen["templates"].setdefault(label, set()).add(row["template_id"])
            if row["kind"] == "negative":
                beside = int(row["grammar_class"])
                seen["near_misses"][beside] = seen["near_misses"].get(beside, 0) + 1
    return stands


def text_set(read_rows: list[dict], classifier, family=one_feature) -> tuple[list[list], int]:  # noqa: ANN001
    """THE SET, from the READ rows alone: [kind, word, class, read phrasings, those of the class, read templates of
    the class] for every feature the rule takes, and how many more the rule would take for a class the text names
    none of. With the pair family a row is a pair: its two features stand where the kind and the word do."""
    taken, silent = [], 0
    for (kind, word), seen in sorted(text_stands(read_rows, classifier, family).items()):
        names, most = sorted(seen["by_class"].items(), key=lambda of: (-of[1], of[0]))[0]
        if seen["rows"] < classifier.LEAST_ROWS or Fraction(most, seen["rows"]) < classifier.SHARE \
                or len(seen["templates"][names]) < classifier.LEAST_TEMPLATES:
            continue
        if names in classifier.TEXT_NAMES_NO:
            silent += 1
            continue
        taken.append([kind, word, names, seen["rows"], most, len(seen["templates"][names])])
    return taken, silent


def text_held(features: list[list], held_rows: list[dict], classifier,  # noqa: ANN001
              family=one_feature) -> list[list]:
    """Each feature of the set (each pair of the pair set) with its held phrasings, those of its class, the held
    templates of its class, its held phrasings under another label and its held near-miss phrasings beside the
    grammar of its class."""
    stands = text_stands(held_rows, classifier, family)
    nothing = {"rows": 0, "by_class": {}, "templates": {}, "near_misses": {}}
    counted = []
    for feature in features:
        seen = stands.get((feature[0], feature[1]), nothing)
        of_the_class = seen["by_class"].get(feature[2], 0)
        counted.append([*feature, seen["rows"], of_the_class, len(seen["templates"].get(feature[2], ())),
                        seen["rows"] - of_the_class, seen["near_misses"].get(feature[2], 0)])
    return counted


def text_sides(rows: list[dict], constant: str, by: str = "label_class") -> dict:
    """For each class and kind: [templates, phrasings] of the READ side and of the HELD side, 0 as 0. The class is
    the one a row is labelled with, or with ``by`` the class of the grammar its template is written in."""
    kinds = sorted({row["kind"] for row in rows})
    labels = sorted({int(row[by]) for row in rows})
    seen = {(label, kind, side): [set(), 0] for label in labels for kind in kinds for side in ("READ", "HELD")}
    for row in rows:
        on = seen[(int(row[by]), row["kind"], side_of(row["template_id"], constant))]
        on[0].add(row["template_id"])
        on[1] += 1
    return {str(label): {kind: {side: [len(seen[(label, kind, side)][0]), seen[(label, kind, side)][1]]
                                for side in ("READ", "HELD")} for kind in kinds} for label in labels}


def text_quoting(rows: list[dict], constant: str) -> dict:
    """For each side: the phrasings that hold each quoting character of QUOTING, 0 as 0."""
    counted = {side: {name: 0 for name, _ in QUOTING} for side in ("READ", "HELD")}
    for row in rows:
        on = counted[side_of(row["template_id"], constant)]
        for name, pattern in QUOTING:
            on[name] += 1 if pattern.search(row["text"]) else 0
    return counted


def texts_on_both_sides(rows: list[dict], constant: str, classifier) -> dict:  # noqa: ANN001
    """THE TEXTS ON BOTH SIDES, by the text itself and by its tokens under the classifier's one rule: how many stand
    on the READ side and on the HELD side, and for each labelled class [READ phrasings, HELD phrasings] of them, 0 as
    0."""
    labels = sorted({int(row["label_class"]) for row in rows})
    counted = {}
    for name, read_as in (("by_the_text", str), ("by_the_tokens", classifier.tokens)):
        sides: dict = {}
        for row in rows:
            sides.setdefault(read_as(row["text"]), set()).add(side_of(row["template_id"], constant))
        by_label = {str(label): [0, 0] for label in labels}
        for row in rows:
            if len(sides[read_as(row["text"])]) == 2:
                side = side_of(row["template_id"], constant)
                by_label[str(int(row["label_class"]))][("READ", "HELD").index(side)] += 1
        counted[name] = {"texts": sum(1 for on in sides.values() if len(on) == 2), "phrasings_by_label": by_label}
    return counted


def sides_below(by_label: dict, by_grammar: dict, least: int) -> dict:
    """THE CLASSES BELOW A FLOOR OF THE SIDES, a report, each class as [class, READ templates, HELD templates]: by
    label, each class whose positive templates stand below ``least`` on a side; by label and by the class of the
    grammar a template is written in, each class whose near-miss templates all stand on one side."""
    def named(sides: dict, kind: str, below) -> list[list]:  # noqa: ANN001
        found = []
        for name in sorted(sides, key=int):
            read, held = (sides[name].get(kind, {}).get(side, [0, 0])[0] for side in ("READ", "HELD"))
            if below(read, held):
                found.append([int(name), read, held])
        return found

    def few(read: int, held: int) -> bool:
        return min(read, held) < least

    def on_one_side(read: int, held: int) -> bool:
        return read + held > 0 and min(read, held) == 0

    return {"positive_templates_below_the_least_on_a_side": named(by_label, "positive", few),
            "near_miss_templates_on_one_side_only": {
                "by_label": named(by_label, "negative", on_one_side),
                "by_grammar_class": named(by_grammar, "negative", on_one_side)}}


def text_counts(rows: list[dict], floors: list[str], classifier) -> dict:  # noqa: ANN001
    """The text pass (the module's docstring): the set and the pair set from the READ rows alone, the sha256 of each
    printed, and only then the held side counted; every floor gives the one set, the one pair set and the one count
    or the run is refused."""
    harness = sys.modules["routing_suite_harness"]
    constant = classifier.SIDE_CONSTANT
    astray = sorted({row["template_id"] for row in rows
                     if row["kind"] == "positive" and int(row["label_class"]) != int(row["grammar_class"])})
    if astray:                                  # the positive floor is counted by the label: the two are one class
        raise harness.HarnessError("a positive row is labelled with a class that is not its grammar's: "
                                   + ", ".join(astray))
    by_floor = [[row for row in rows if row["floor"] == floor] for floor in floors]
    on_side = {side: [[row for row in of_floor if side_of(row["template_id"], constant) == side]
                      for of_floor in by_floor] for side in ("READ", "HELD")}
    sets = [text_set(read, classifier) for read in on_side["READ"]]
    pair_sets = [text_set(read, classifier, two_features) for read in on_side["READ"]]
    if any(found != sets[0] for found in sets[1:]) or any(found != pair_sets[0] for found in pair_sets[1:]):
        raise harness.HarnessError("the floors do not give one set of the text's features")
    features, silent = sets[0]
    pairs, silent_pairs = pair_sets[0]
    set_sha256 = hashlib.sha256(json.dumps([feature[:3] for feature in features]).encode("utf-8")).hexdigest()
    pair_set_sha256 = hashlib.sha256(json.dumps([pair[:3] for pair in pairs]).encode("utf-8")).hexdigest()
    print(f"TEXT SET sha256 {set_sha256}: {len(features)} features fixed from the READ rows alone, {silent} more "
          f"left out for a class the text names none of", file=sys.stderr)
    print(f"TEXT PAIR SET sha256 {pair_set_sha256}: {len(pairs)} pairs fixed from the READ rows alone, "
          f"{silent_pairs} more left out for a class the text names none of", file=sys.stderr)
    print(f"TEXT SETS COUNTED ON THE HELD SIDE WITH THESE: {classifier.SETS_COUNTED_ON_THE_HELD_SIDE}; NO HELD ROW "
          f"IS COUNTED YET", file=sys.stderr)
    held = [text_held(features, held_rows, classifier) for held_rows in on_side["HELD"]]
    pair_held = [text_held(pairs, held_rows, classifier, two_features) for held_rows in on_side["HELD"]]
    sides = [text_sides(of_floor, constant) for of_floor in by_floor]
    beside = [(text_sides(of_floor, constant, "grammar_class"), text_quoting(of_floor, constant),
               texts_on_both_sides(of_floor, constant, classifier)) for of_floor in by_floor]
    if any(found != held[0] for found in held[1:]) or any(found != pair_held[0] for found in pair_held[1:]) \
            or any(found != sides[0] for found in sides[1:]) or any(found != beside[0] for found in beside[1:]):
        raise harness.HarnessError("the floors do not give one held count of the text's features")
    print(f"TEXT HELD SIDE COUNTED for the set {set_sha256} and the pair set {pair_set_sha256}: {len(held[0])} "
          f"features and {len(pair_held[0])} pairs on {len(floors)} floors, one count", file=sys.stderr)
    print("TEXT ON BOTH SIDES (a report; texts, their HELD phrasings): " + "; ".join(
        f"{name.replace('_', ' ')}: {found['texts']}, {sum(on[1] for on in found['phrasings_by_label'].values())}"
        for name, found in beside[0][2].items()), file=sys.stderr)
    below = sides_below(sides[0], beside[0][0], classifier.LEAST_TEMPLATES)
    shown = [("positive templates below the least on a side", below["positive_templates_below_the_least_on_a_side"])]
    shown += [(f"near-miss templates on one side only, {by.replace('_', ' ')}", found)
              for by, found in below["near_miss_templates_on_one_side_only"].items()]
    print("TEXT SIDES, CLASSES BELOW A FLOOR (a report; READ/HELD templates): " + "; ".join(
        f"{name}: " + (", ".join(f"{of} ({read}/{on_held})" for of, read, on_held in found) or "none")
        for name, found in shown), file=sys.stderr)
    return {"side_constant": constant, "least_rows": classifier.LEAST_ROWS,
            "least_templates": classifier.LEAST_TEMPLATES, "share": str(classifier.SHARE),
            "names_no_class_of": sorted(classifier.TEXT_NAMES_NO),
            "sets_counted_on_the_held_side": classifier.SETS_COUNTED_ON_THE_HELD_SIDE, "set_sha256": set_sha256,
            "read_features_left_out_for_a_class_the_text_names_none_of": silent,
            "sides_by_class_and_kind": sides[0], "sides_by_grammar_class_and_kind": beside[0][0],
            "quoting_characters_by_side": beside[0][1], "texts_on_both_sides": beside[0][2],
            "classes_below_a_floor_of_the_sides": below,
            "feature_columns": list(TEXT_COLUMNS), "features": held[0],
            "pair_set_sha256": pair_set_sha256,
            "read_pairs_left_out_for_a_class_the_text_names_none_of": silent_pairs,
            "pair_columns": list(PAIR_COLUMNS), "pairs": pair_held[0]}


def counts_text(out: Path, corpus: Path, summary: dict) -> str:
    """The text of the counts file, counted from the rows AS WRITTEN (``out`` is read back)."""
    written = out.read_bytes()
    rows = [json.loads(line) for line in written.decode("utf-8").splitlines()]
    counted_from = {"rows": len(rows), "rows_sha256": hashlib.sha256(written).hexdigest(),
                    "corpus_sha256": hashlib.sha256(corpus.read_bytes()).hexdigest(),
                    "seed": summary["seed"], "floors": summary["floors"], "order": summary["order"]}
    text = text_counts(rows, summary["floors"], load_classifier(Path(summary["tree"])))
    return json.dumps(dict(counts_of(rows, summary["steps"]), counted_from=counted_from,
                           error_cells=error_cells_of(rows), text=text), sort_keys=True, indent=1) + "\n"


def counts_differ(text: str, kept: Path) -> bool:
    """Is ``kept`` anything but ``text``, byte for byte? A file that is not there differs."""
    return not kept.is_file() or kept.read_bytes() != text.encode("utf-8")


def counts_forms(args, summary: dict) -> int:  # noqa: ANN001
    """``--counts`` writes the counts of this run; ``--check-counts`` holds a kept file to them (exit 1)."""
    if not (args.counts or args.check_counts):
        return 0
    text = counts_text(Path(args.out), Path(args.corpus), summary)
    sha256 = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if args.counts:
        Path(args.counts).write_text(text, encoding="utf-8")
        print(f"COUNTS WRITTEN {args.counts} sha256 {sha256}", file=sys.stderr)
    if args.check_counts:
        if counts_differ(text, Path(args.check_counts)):
            print(f"COUNTS DIFFERENT: {args.check_counts} is absent or is not the counts of this run "
                  f"(sha256 {sha256})", file=sys.stderr)
            return 1
        print(f"COUNTS EQUAL {args.check_counts} sha256 {sha256}", file=sys.stderr)
    return 0


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tree", required=True, help="the tree to drive")
    ap.add_argument("--state", required=True, help="an empty directory: the private root of HOME and XDG")
    ap.add_argument("--corpus", required=True, help="the corpus TSV (grammar.py's columns)")
    ap.add_argument("--out", required=True, help="the JSONL to write (one row per phrasing and floor)")
    ap.add_argument("--service-inventory", required=True, help="the recorded unit names the harness answers from")
    ap.add_argument("--service-inventory-sha256", required=True, help="the inventory's sha256, asserted by every shard")
    ap.add_argument("--floor", choices=("locked", "native", "both"), default="both")
    ap.add_argument("--jobs", type=int, default=1, help="child processes, each a shard of the corpus")
    ap.add_argument("--shard", help="k/n: only every n-th row from row k (a child of --jobs)")
    ap.add_argument("--limit", type=int, default=0, help="only the first N corpus rows (0 = all)")
    ap.add_argument("--order", choices=("ab", "ba"), default="ab", help="which pass runs first on every row")
    ap.add_argument("--plant", choices=("none", "write"), default="none", help="the control: one step writes")
    ap.add_argument("--counts", help="write the counts of this run's rows to this file (the whole measure)")
    ap.add_argument("--check-counts", help="hold this file to the counts of this run's rows, byte for byte: "
                                           "exit 1 on a difference")
    return ap


def run_jobs(args, harness) -> int:  # noqa: ANN001
    """Split the corpus over N child processes, each with its own router and private root, then merge their rows in
    corpus order and sum their counts. A shard that fails ends the run with nothing merged."""
    out = Path(args.out).resolve()
    children = []
    for k in range(args.jobs):
        cmd = [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--tree", args.tree,
               "--state", str(Path(args.state).resolve() / f"shard-{k}"), "--corpus", args.corpus,
               "--floor", args.floor, "--limit", str(args.limit), "--order", args.order, "--plant", args.plant,
               "--service-inventory", args.service_inventory,
               "--service-inventory-sha256", args.service_inventory_sha256,
               "--shard", f"{k}/{args.jobs}", "--out", f"{out}.shard-{k}"]
        children.append((k, subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)))
    failed = 0
    for k, proc in children:
        _, err = proc.communicate()
        if proc.returncode != 0:
            failed += 1
            print(f"shard {k} exited {proc.returncode}\n{err[-2000:]}", file=sys.stderr)
    if failed:
        return 2
    merged, summaries = [], []
    for k in range(args.jobs):
        with open(f"{out}.shard-{k}", encoding="utf-8") as handle:
            merged.extend(json.loads(line) for line in handle)
        with open(f"{out}.shard-{k}.summary.json", encoding="utf-8") as handle:
            summaries.append(json.load(handle))
    same = {json.dumps([s[key] for key in ("steps", "counted", "floors", "order", "plant", "seed", "limit",
                                           "service_inventory_sha256")]) for s in summaries}
    if len(same) != 1:
        print("REFUSED: the shards did not run with one set of options", file=sys.stderr)
        return 2
    floors = list(harness.FLOORS)
    merged.sort(key=lambda r: (floors.index(r["floor"]), r["index"]))
    with out.open("w", encoding="utf-8") as handle:
        for row in merged:
            handle.write(harness.dumps(row) + "\n")
    summary = dict(summaries[0], jobs=args.jobs, shard=None)
    for key in SUMMED:
        summary[key] = sum(s[key] for s in summaries)
    summary["seconds"] = round(max(s["seconds"] for s in summaries), 1)
    Path(f"{out}.summary.json").write_text(json.dumps(summary, sort_keys=True, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({key: summary[key] for key in SUMMED}), file=sys.stderr)
    return counts_forms(args, summary)


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    harness = load_harness()
    if args.counts and args.check_counts:
        raise harness.HarnessError("--counts and --check-counts together: the check holds a KEPT file to this run, "
                                   "and a file this run wrote is no kept file")
    if (args.counts or args.check_counts) and (args.limit or args.shard or args.plant != "none"
                                                or args.order != "ab" or args.floor != "both"):
        raise harness.HarnessError("the counts are of the whole measure: both floors in the order ab, with no "
                                   "--limit, --shard or --plant")
    inventory, replay = harness.inventory_replay(Path(args.service_inventory), args.service_inventory_sha256)
    tree = Path(args.tree).resolve()
    os.environ["INTERGEN_TRACE"] = ""
    rows = harness.read_corpus(Path(args.corpus))
    if args.limit:
        rows = rows[:args.limit]
    rows = harness._shard(rows, args.shard)
    if args.jobs > 1:
        if args.shard:
            raise harness.HarnessError("--jobs and --shard together")
        Path(args.state).mkdir(parents=True, exist_ok=True)
        harness.private_environment(Path(args.state) / "parent")
        return run_jobs(args, harness)
    harness.private_environment(Path(args.state))
    harness.put_tree_first(tree)
    imported_from = harness.assert_tree_imported(tree)
    floors = list(harness.FLOORS) if args.floor == "both" else [args.floor]
    all_rows, counted, steps = [], [], []
    t0 = time.perf_counter()
    for floor in floors:
        with harness.Harness(tree, floor, inventory) as h:
            steps = list(h.router_module.LADDER_STEPS)
            out_rows, counted = run_floor(h, harness, rows, args.order, args.plant)
        all_rows.extend(out_rows)
    with open(args.out, "w", encoding="utf-8") as handle:
        for row in all_rows:
            handle.write(harness.dumps(row) + "\n")
    summary = dict(summarize(all_rows), steps=steps, counted=counted, floors=floors, order=args.order,
                   plant=args.plant, seed=harness.SEED, limit=args.limit, shard=args.shard, tree=str(tree),
                   intergen=imported_from, corpus=str(Path(args.corpus).resolve()),
                   connect_attempts=len(harness._CONNECTS), seconds=round(time.perf_counter() - t0, 1),
                   service_inventory_sha256=replay["service_inventory_sha256"])
    Path(f"{args.out}.summary.json").write_text(json.dumps(summary, sort_keys=True, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({key: summary[key] for key in SUMMED}), file=sys.stderr)
    return counts_forms(args, summary)


if __name__ == "__main__":
    harness_error = None
    try:
        sys.exit(main())
    except RuntimeError as exc:   # the harness's own refusals (HarnessError)
        harness_error = exc
    print(f"REFUSED: {harness_error}", file=sys.stderr)
    sys.exit(64)
