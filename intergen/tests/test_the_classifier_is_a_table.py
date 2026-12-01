"""The routing classifier is a table a reviewer reads and one pure function.

intergen/route_classifier.py states the ten classes of the routing contract as
rows and, beside them, the features that name a class. These cases hold the
table to what it is stated from and the function to its shape:

* the classes are the ten of routing_suite/contract.tsv, none more and none
  fewer; every feature reads fields a claim holds, of an entry the ladder has;
  the module imports nothing that acts;
* THE CRITERION IS RECOMPUTED: routing_suite/claims_counts.json holds, for the
  corpus at the seed of record, the rows each pattern stands in by labelled
  class (the claims driver beside it writes that file, and its --check-counts
  holds the file to a fresh run of the measure). From those counts and the
  module's own SHARE and LEAST_ROWS the features are computed again, with
  their counts and their LOW SUPPORT marks, and so are the marks of the
  classes: NO FEATURE where no feature names the class, PROVISIONAL where the
  class holds no positive row;
* the function is pure: the same answer on a second call and in any order of
  the claims or of the table, nothing written; and it fails closed, one case
  for each way: ABSTAIN with its reason;
* NO MARKED ROW STANDS BESIDE A SET MARGIN: while a class is PROVISIONAL or has
  NO FEATURE, or a feature carries a mark, the function's one constant stays
  unset. A table with an assumption in it cannot gate a route.

The driver's own counting is held here too, on planted rows. The features of
the turn's own text have their cases in
test_the_classifier_reads_the_turns_own_text.py, the pairs of it and the
entries whose claim is decided ahead of the count in
test_the_classifier_counts_a_pair_and_decides_a_claimed_turn_first.py.
"""

from __future__ import annotations

import argparse
import ast
import dataclasses
import hashlib
import importlib.util
import fnmatch
import json
import re
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import pytest

from intergen import route_classifier as rc
from intergen import router

SUITE = Path(__file__).resolve().parent / "routing_suite"
COUNTS = SUITE / "claims_counts.json"

DECLINE = ("destructive_decline", "firm", "decline", None, None)
REENTRY = ("destructive_decline", "firm", "re-entry", None, None)
BARE_YES = ("bare_affirmative_guard", "firm", "code", None, None)
NO_FEATURE_OF_IT = ("keyword", "conditional", "tool", "system_info", "run_command")
EXPLAIN = ("explain", "firm", "model", None, None)
IDENTITY = ("identity", "firm", "code", None, None)
FOLLOW_UP = ("follow_up_action", "conditional", "re-entry", None, None)
BY_RULE = "an entry ahead of the count names the class"


def _feature(claim):
    (feature,) = [f for f in rc.FEATURES if f[:len(rc.FIELDS)] == claim]
    return feature


def _pattern(feature):
    """A feature as the counts file writes its pattern."""
    return "/".join([feature.entry, feature.outcome[0], str(feature.answerer),
                     str(feature.intent), str(feature.tool)])


@pytest.fixture
def planted(monkeypatch):
    """Two patterns planted as features that count. No pattern of today's
    table does: the two that name a class are the destructive decline's, and
    its turn is decided ahead of the count."""
    monkeypatch.setattr(rc, "FEATURES", rc.FEATURES + (
        rc.Feature(*EXPLAIN, 6, 40, 40), rc.Feature(*IDENTITY, 6, 30, 30)))


@pytest.fixture(scope="module")
def counts():
    return json.loads(COUNTS.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def driver():
    spec = importlib.util.spec_from_file_location(
        "routing_suite_claims_driver", SUITE / "classify.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_classes_are_the_ten_of_the_contract():
    lines = (SUITE / "contract.tsv").read_text(encoding="utf-8").splitlines()
    head = lines[0].split("\t")
    rows = [dict(zip(head, line.split("\t"))) for line in lines[1:]]
    contract = sorted((int(row["class"]), row["name"], row["group"]) for row in rows)
    assert len(contract) == 10
    assert sorted((c.number, c.name, c.group) for c in rc.CLASSES) == contract
    assert [c.number for c in rc.CLASSES] == sorted({c.number for c in rc.CLASSES})


def test_every_feature_reads_fields_a_claim_holds():
    held = {field.name for field in dataclasses.fields(router.Claim)}
    assert rc.Feature._fields[:len(rc.FIELDS)] == rc.FIELDS
    assert rc.FIELDS[0] == "entry" and set(rc.FIELDS[1:]) <= held
    numbers = {c.number for c in rc.CLASSES}
    for feature in rc.FEATURES:
        assert f"_claim_{feature.entry}" in router.LADDER_STEPS, feature
        assert feature.outcome in rc.OUTCOMES, feature
        assert all(field is None or isinstance(field, str)
                   for field in feature[:len(rc.FIELDS)]), feature
        assert feature.names in numbers, feature
        assert feature.mark in (None, rc.LOW_SUPPORT), feature
    patterns = [feature[:len(rc.FIELDS)] for feature in rc.FEATURES]
    assert len(patterns) == len(set(patterns))


def _of_the_package(path):
    """The modules of the package a file imports, each by its name, and the
    two ways a file imports a module by a computed name, each named: a
    statement that imports importlib or a name of it, and the name
    __import__."""
    found = set()
    for node in ast.walk(ast.parse(Path(path).read_text(encoding="utf-8"))):
        if isinstance(node, ast.Name) and node.id == "__import__":
            found.add("the name __import__")
        if isinstance(node, (ast.Import, ast.ImportFrom)) and "importlib" in {
                name.split(".")[0] for name in [alias.name for alias in node.names]
                + [getattr(node, "module", None) or ""]}:
            found.add("the module importlib")
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names
                      if alias.name.split(".")[0] == "intergen"}
        elif isinstance(node, ast.ImportFrom) and node.level:
            found.add("a relative import")
        elif isinstance(node, ast.ImportFrom) and (
                node.module or "").split(".")[0] == "intergen":
            found |= ({f"intergen.{alias.name}" for alias in node.names}
                      if node.module == "intergen" else {node.module})
    return found


def test_the_classifier_imports_nothing_that_acts():
    """It reads the leaf of the verbs' forms and the leaf of a request's
    frame, and neither leaf reads anything of the package."""
    assert _of_the_package(rc.__file__) == {"intergen.verb_forms",
                                            "intergen.request_frames"}
    assert _of_the_package(Path(rc.__file__).with_name("verb_forms.py")) == set()
    assert _of_the_package(Path(rc.__file__).with_name("request_frames.py")) == set()


DYNAMIC_FORMS = {
    "importlib imported": (
        'import importlib\n'
        'router = importlib.import_module("intergen.router")\n',
        {"the module importlib"}),
    "a name of importlib imported": (
        'from importlib import import_module\n'
        'router = import_module("intergen.router")\n',
        {"the module importlib"}),
    "the builtin called": (
        'router = __import__("intergen.router")\n',
        {"the name __import__"}),
}


@pytest.mark.parametrize("form", sorted(DYNAMIC_FORMS))
def test_an_import_by_a_computed_name_is_named(form, tmp_path):
    """No import statement names the package where a module is imported by a
    computed name, so the two names that make such an import are named
    instead: a file that holds one is not read as importing nothing."""
    source, named = DYNAMIC_FORMS[form]
    path = tmp_path / "module.py"
    path.write_text(source, encoding="utf-8")
    assert _of_the_package(path) == named


def _recomputed_features(counts):
    """{pattern: (class, rows, rows of the class, mark)} by the criterion."""
    features = {}
    for pattern, by_class in counts["patterns"].items():
        rows = sum(by_class.values())
        largest = min(by_class, key=lambda label: (-by_class[label], int(label)))
        if Fraction(by_class[largest], rows) >= rc.SHARE:
            features[pattern] = (
                int(largest), rows, by_class[largest],
                None if rows >= rc.LEAST_ROWS else rc.LOW_SUPPORT)
    return features


def test_the_criterion_is_written_in_the_head_of_the_table():
    assert rc.SHARE == Fraction(95, 100)
    assert rc.LEAST_ROWS == 20
    # The least count at which one row of another class leaves the share.
    assert Fraction(rc.LEAST_ROWS - 1, rc.LEAST_ROWS) >= rc.SHARE
    assert Fraction(rc.LEAST_ROWS - 2, rc.LEAST_ROWS - 1) < rc.SHARE


def test_the_features_are_recomputed_from_the_counts(counts):
    stated = {_pattern(f): (f.names, f.rows, f.of_the_class, f.mark)
              for f in rc.FEATURES}
    assert stated == _recomputed_features(counts)
    assert [f.mark for f in rc.FEATURES].count(rc.LOW_SUPPORT) == 2


def _named_by_the_text(counts):
    """The classes a feature of the text names: no mark, by the counts."""
    text = counts["text"]
    sides = text["sides_by_class_and_kind"]
    return {names for _kind, _word, names, _read, _of_it, _on, held, of_the_class,
            templates, _other, _near in text["features"]
            if held >= rc.LEAST_ROWS and templates >= rc.LEAST_TEMPLATES
            and Fraction(of_the_class, held) >= rc.SHARE
            and sides[str(names)]["negative"]["HELD"][1] > 0}


def _named_by_a_pair(counts):
    """The classes a pair of the text names: no mark, by the counts."""
    text = counts["text"]
    sides = text["sides_by_class_and_kind"]
    return {names for _first, _second, names, _read, _of_it, _on, held, of_the_class,
            templates, _other, _near in text["pairs"]
            if held >= rc.LEAST_ROWS and templates >= rc.LEAST_TEMPLATES
            and Fraction(of_the_class, held) >= rc.SHARE
            and sides[str(names)]["negative"]["HELD"][1] > 0}


def test_the_marks_of_the_classes_are_recomputed_from_the_counts(counts):
    named = {names for names, _rows, _hits, mark
             in _recomputed_features(counts).values() if mark is None}
    assert _named_by_the_text(counts) == {4, 5, 7, 10}
    assert _named_by_a_pair(counts) == {1, 2, 3, 4, 5, 6, 7}
    named |= _named_by_the_text(counts) | _named_by_a_pair(counts)
    by_kind = counts["rows_by_class_and_kind"]
    assert sorted(by_kind, key=int) == [str(c.number) for c in rc.CLASSES]
    for row in rc.CLASSES:
        marks = ()
        if not by_kind[str(row.number)].get("positive"):
            marks += (rc.PROVISIONAL,)
        if row.number not in named:
            marks += (rc.NO_FEATURE,)
        assert row.marks == marks, row
    assert [c.number for c in rc.CLASSES if not c.marks] == [1, 2, 3, 4, 5, 6, 7, 9, 10]


def test_the_counts_name_the_rows_they_were_counted_from(counts):
    counted_from = counts["counted_from"]
    assert sorted(counted_from) == [
        "corpus_sha256", "floors", "order", "rows", "rows_sha256", "seed"]
    for key in ("rows_sha256", "corpus_sha256"):
        assert re.fullmatch(r"[0-9a-f]{64}", counted_from[key]), key
    assert counted_from["order"] == "ab" and len(counted_from["floors"]) == 2
    by_kind = counts["rows_by_class_and_kind"]
    assert sum(sum(kinds.values()) for kinds in by_kind.values()) == counted_from["rows"]
    for pattern, by_class in counts["patterns"].items():
        entry, outcome, _answerer, _intent, _tool = pattern.split("/")
        assert f"_claim_{entry}" in router.LADDER_STEPS, pattern
        assert outcome in {word[0] for word in rc.OUTCOMES}, pattern
        for label, rows in by_class.items():
            assert 0 < rows <= sum(by_kind[label].values()), pattern


def test_a_class_is_named_by_the_features_that_fire(planted):
    one = rc.classify([EXPLAIN, NO_FEATURE_OF_IT])
    assert one == rc.Classification(
        6, 1, (_feature(EXPLAIN),), "the class most features name")
    two = rc.classify([EXPLAIN, IDENTITY])
    assert (two.names, two.margin) == (6, 2)
    assert two.fired == (_feature(EXPLAIN), _feature(IDENTITY))
    more = rc.classify([EXPLAIN, IDENTITY], "battery")
    assert (more.names, more.margin) == (6, 1)
    assert len(more.fired) == 3


def test_the_declines_claim_names_its_class_ahead_of_the_count():
    one = rc.classify([DECLINE, NO_FEATURE_OF_IT])
    assert one == rc.Classification(9, 0, (_feature(DECLINE),), BY_RULE)
    two = rc.classify([DECLINE, REENTRY], "battery")
    assert two == rc.Classification(
        9, 0, (_feature(DECLINE), _feature(REENTRY)), BY_RULE)


FAILS_CLOSED = {
    "no claims": ([], "no entry claims the turn"),
    "not a sequence": (None, "the claims are not a sequence of claims"),
    "a claim that is no sequence": ([5], "the claims are not a sequence of claims"),
    "a claim of two fields": ([("explain", "firm")],
                              "a claim is not five fields, each a word or None"),
    "a field that is no word": ([("explain", "firm", "model", None, 3)],
                                "a claim is not five fields, each a word or None"),
    "a field that is a list": ([("explain", "firm", "model", None, [])],
                               "a claim is not five fields, each a word or None"),
    "no feature of the claims": ([NO_FEATURE_OF_IT],
                                 "no feature that names a class fired"),
    "a feature with low support alone": ([FOLLOW_UP],
                                         "no feature that names a class fired"),
    "an entry ahead of the count that names no class": (
        [BARE_YES], "the turn is its entry's: no class of its text is asked"),
}


@pytest.mark.parametrize("way", sorted(FAILS_CLOSED))
def test_it_fails_closed(way):
    claims, why, *text = FAILS_CLOSED[way]
    said = rc.classify(claims, *text)
    assert said.names is rc.ABSTAIN and rc.ABSTAIN is None
    assert (said.margin, said.why) == (0, why)


def test_a_tie_fails_closed(planted):
    said = rc.classify([EXPLAIN], "battery")
    assert (said.names, said.margin, said.why) == (
        rc.ABSTAIN, 0, "two classes are named by as many features")


def test_a_feature_with_low_support_fires_and_names_no_class(planted):
    alone = rc.classify([FOLLOW_UP])
    assert alone.fired == (_feature(FOLLOW_UP),) and alone.names is rc.ABSTAIN
    beside = rc.classify([FOLLOW_UP, EXPLAIN])
    assert (beside.names, beside.margin) == (6, 1)
    assert _feature(FOLLOW_UP) in beside.fired
    tie_but_for_it = rc.classify([FOLLOW_UP, EXPLAIN], "battery")
    assert tie_but_for_it.names is rc.ABSTAIN


def test_a_margin_below_a_set_margin_fails_closed(monkeypatch, planted):
    monkeypatch.setattr(rc, "MARGIN", 2)
    below = rc.classify([EXPLAIN])
    assert (below.names, below.margin, below.why) == (
        rc.ABSTAIN, 0, "the margin is below the least margin")
    assert below.fired == (_feature(EXPLAIN),)
    at_it = rc.classify([EXPLAIN, IDENTITY])
    assert (at_it.names, at_it.margin) == (6, 2)


def test_the_function_is_pure_ahead_of_the_count():
    claims = [DECLINE, NO_FEATURE_OF_IT, REENTRY, BARE_YES]
    first = rc.classify(claims, "battery")
    assert (first.names, first.margin, first.why) == (9, 0, BY_RULE)
    assert rc.classify(reversed(claims), "battery") == first
    assert rc.classify(tuple(claims) + tuple(claims), "battery") == first
    assert rc.classify((claim for claim in claims), "battery") == first


def test_the_function_is_pure(monkeypatch, planted):
    claims = [EXPLAIN, NO_FEATURE_OF_IT, IDENTITY, FOLLOW_UP]
    before = (list(claims), rc.FEATURES, rc.CLASSES, rc.MARGIN)
    first = rc.classify(claims)
    assert rc.classify(claims) == first
    assert (claims, rc.FEATURES, rc.CLASSES, rc.MARGIN) == before
    assert rc.classify(reversed(claims)) == first
    assert rc.classify(tuple(claims) + tuple(claims)) == first
    assert rc.classify(claim for claim in claims) == first
    monkeypatch.setattr(rc, "FEATURES", tuple(reversed(rc.FEATURES)))
    turned = rc.classify(claims)
    assert (turned.names, turned.margin) == (first.names, first.margin)
    assert sorted(turned.fired) == sorted(first.fired)


def _marked_beside_a_set_margin(margin, classes, features, of_the_text, pairs):
    """The marked rows, where the margin is set: an empty list is wanted."""
    if margin is None:
        return []
    return ([f"class {c.number}: {' and '.join(c.marks)}" for c in classes if c.marks]
            + [f"{_pattern(f)}: {f.mark}" for f in features if f.mark]
            + [f"{f.kind} {f.word}: {' and '.join(f.marks)}" for f in of_the_text if f.marks]
            + [f"{p.first[1]} with {p.second[1]}: {' and '.join(p.marks)}"
               for p in pairs if p.marks])


def test_no_marked_row_stands_beside_a_set_margin():
    assert rc.MARGIN is None or (isinstance(rc.MARGIN, int) and rc.MARGIN >= 1)
    assert _marked_beside_a_set_margin(
        rc.MARGIN, rc.CLASSES, rc.FEATURES, rc.TEXT_FEATURES, rc.TEXT_PAIRS) == []
    # The case bites: with the margin set, every marked row of today's table
    # is named, and a table without a mark passes.
    named = _marked_beside_a_set_margin(
        1, rc.CLASSES, rc.FEATURES, rc.TEXT_FEATURES, rc.TEXT_PAIRS)
    assert named[0] == "class 8: NO FEATURE"
    assert named[2] == "bare_affirmative_guard/f/code/None/None: LOW SUPPORT"
    assert " with " in named[-1]
    assert len(named) == (len([c for c in rc.CLASSES if c.marks])
                          + len([f for f in rc.FEATURES if f.mark])
                          + len([f for f in rc.TEXT_FEATURES if f.marks])
                          + len([p for p in rc.TEXT_PAIRS if p.marks])) == 1 + 2 + 45 + 368
    assert _marked_beside_a_set_margin(
        1, [c for c in rc.CLASSES if not c.marks],
        [f for f in rc.FEATURES if not f.mark],
        [f for f in rc.TEXT_FEATURES if not f.marks],
        [p for p in rc.TEXT_PAIRS if not p.marks]) == []


STEPS = ["_ladder_opening", "_claim_identity", "_claim_explain"]
CODE = ["f", "code", None, None, "an_act", [], [], False]
MODEL = ["f", "model", None, None, None, [], [], False]
NO_FIELD = "AttributeError: '_LadderTurn' object has no attribute '%s'"
PLANTED_ROWS = [
    {"label_class": "6", "kind": "positive", "a": ["-", CODE, "s"], "a_errors": []},
    {"label_class": "10", "kind": "negative", "a": ["-", CODE, MODEL], "a_errors": []},
    {"label_class": "6", "kind": "followup", "a": ["!", "d", "-"],
     "a_errors": [["_ladder_opening", NO_FIELD % "lower_input"]]},
]


def test_the_driver_counts_each_pattern_by_labelled_class(driver):
    assert driver.counts_of(PLANTED_ROWS, STEPS) == {
        "patterns": {"identity/f/code/None/None": {"6": 1, "10": 1},
                     "explain/f/model/None/None": {"10": 1}},
        "rows_by_class_and_kind": {"6": {"positive": 1, "followup": 1},
                                   "10": {"negative": 1}},
    }


def test_the_driver_counts_the_error_cells_by_step_and_field(driver, counts):
    """Pass a runs no act, so a step that reads a field only an act sets
    raises, and its cell is no claim: the measure is blind there. The counts
    name each such step with the field its error names, or the error's type
    where it names none, and the rows that hold such a cell by labelled
    class; the kept counts hold them."""
    rows = PLANTED_ROWS + [
        {"label_class": "2", "kind": "positive", "a": ["-", "!", "!"],
         "a_errors": [["_claim_identity", NO_FIELD % "lower_input"],
                      ["_claim_explain", "PackageNameNotStated: no answer"]]},
        {"label_class": "6", "kind": "positive", "a": ["!", "-", "-"],
         "a_errors": [["_ladder_opening", NO_FIELD % "carried_subject"]]},
    ]
    assert driver.error_cells_of(rows) == {
        "cells_by_step_and_field": {
            "_ladder_opening": {"lower_input": 1, "carried_subject": 1},
            "_claim_identity": {"lower_input": 1},
            "_claim_explain": {"PackageNameNotStated": 1}},
        "rows_by_class": {"6": 2, "2": 1}}
    kept = counts["error_cells"]
    assert sorted(kept) == ["cells_by_step_and_field", "rows_by_class"]
    cells = kept["cells_by_step_and_field"]
    assert set(cells) <= set(router.LADDER_STEPS)
    assert {field for of_step in cells.values() for field in of_step} == {
        "carried_subject", "explain_prior", "lower_input", "route_compound_whole"}
    by_kind = counts["rows_by_class_and_kind"]
    for label, rows_of_it in kept["rows_by_class"].items():
        assert 0 < rows_of_it <= sum(by_kind[label].values()), label
    assert (sum(sum(of_step.values()) for of_step in cells.values()),
            sum(kept["rows_by_class"].values())) == (10568, 5234)


def test_the_check_form_of_the_driver_tells_a_difference(
        driver, tmp_path, capsys, monkeypatch):
    # The text pass rides the counts: it reads the classifier of the tree the
    # summary names, through the harness beside the driver, and each row's
    # own floor, template, text and the class of its grammar.
    monkeypatch.setitem(sys.modules, "routing_suite_harness", None)
    driver.load_harness()
    planted = [dict(row, floor="locked", template_id=f"t{at}", text="what is it",
                    grammar_class=row["label_class"])
               for at, row in enumerate(PLANTED_ROWS)]
    rows = tmp_path / "claims.jsonl"
    rows.write_text("".join(json.dumps(row) + "\n" for row in planted),
                    encoding="utf-8")
    corpus = tmp_path / "corpus.tsv"
    corpus.write_text("a corpus\n", encoding="utf-8")
    kept = tmp_path / "counts.json"
    summary = {"steps": STEPS, "seed": 1, "floors": ["locked"], "order": "ab",
               "tree": str(Path(rc.__file__).resolve().parents[1])}

    def forms(**given):
        args = argparse.Namespace(out=str(rows), corpus=str(corpus),
                                  counts=None, check_counts=None)
        vars(args).update(given)
        return driver.counts_forms(args, summary)

    assert forms() == 0 and not kept.exists()
    assert forms(check_counts=str(kept)) == 1, "a kept file that is not there"
    assert (f"COUNTS DIFFERENT: {kept} is absent or is not the counts of this run"
            in capsys.readouterr().err)
    assert forms(counts=str(kept)) == 0
    written = json.loads(kept.read_text(encoding="utf-8"))
    assert written["counted_from"]["rows"] == 3
    assert written["patterns"] == driver.counts_of(PLANTED_ROWS, STEPS)["patterns"]
    assert written["error_cells"] == driver.error_cells_of(PLANTED_ROWS)
    assert written["text"]["features"] == []
    assert (written["text"]["sets_counted_on_the_held_side"]
            == rc.SETS_COUNTED_ON_THE_HELD_SIDE)
    assert forms(check_counts=str(kept)) == 0
    assert "COUNTS EQUAL" in capsys.readouterr().err
    kept.write_text(kept.read_text(encoding="utf-8").replace('"10": 1', '"10": 2', 1),
                    encoding="utf-8")
    assert forms(check_counts=str(kept)) == 1
    assert "COUNTS DIFFERENT" in capsys.readouterr().err
    rows.write_text(rows.read_text(encoding="utf-8") + json.dumps(planted[0]) + "\n",
                    encoding="utf-8")
    assert forms(counts=str(kept)) == 0
    assert json.loads(kept.read_text(encoding="utf-8"))["counted_from"]["rows"] == 4


# Template ids whose side at the classifier's constant is typed here; the first
# case below holds each to the rule's own words, computed without the driver.
ON_THE_READ_SIDE = ("6.p02", "6.p05", "6.p06", "9.p02", "9.p03", "9.p06", "9.n02")
ON_THE_HELD_SIDE = ("6.p01", "6.p03", "6.p04", "6.n04", "2.n01", "9.p01")
BY_LABEL = {
    "2": {"negative": {"READ": [1, 1], "HELD": [1, 2]},
          "positive": {"READ": [0, 0], "HELD": [0, 0]}},
    "6": {"negative": {"READ": [0, 0], "HELD": [1, 1]},
          "positive": {"READ": [3, 20], "HELD": [3, 6]}},
    "9": {"negative": {"READ": [0, 0], "HELD": [0, 0]},
          "positive": {"READ": [3, 20], "HELD": [1, 1]}},
}
BY_GRAMMAR = {
    "2": {"negative": {"READ": [0, 0], "HELD": [1, 1]},
          "positive": {"READ": [0, 0], "HELD": [0, 0]}},
    "6": {"negative": {"READ": [0, 0], "HELD": [1, 2]},
          "positive": {"READ": [3, 20], "HELD": [3, 6]}},
    "9": {"negative": {"READ": [1, 1], "HELD": [0, 0]},
          "positive": {"READ": [3, 20], "HELD": [1, 1]}},
}


def _planted(template_id, kind, grammar, label, *texts):
    return [{"floor": "locked", "template_id": template_id, "kind": kind,
             "grammar_class": str(grammar), "label_class": str(label), "text": text}
            for text in texts]


def _planted_text_rows():
    """A corpus for the text pass alone. On the read side: the word zebra in
    20 phrasings of class 6 on three templates, the word quokka the same for
    class 9 (a class the text names none of), and one near miss beside the
    grammar of class 9. On the held side: zebra under its own label, under
    another, in a near miss beside its own grammar and in one beside
    another. Quoting characters stand on both sides."""
    return (
        _planted("6.p02", "positive", 6, 6, *["zebra"] * 6, 'zebra "so"', 'zebra "so"')
        + _planted("6.p05", "positive", 6, 6, *["zebra"] * 6, "zebra 'so", "zebra so'")
        + _planted("6.p06", "positive", 6, 6, *["zebra don't"] * 4)
        + _planted("9.p02", "positive", 9, 9, *["quokka"] * 7)
        + _planted("9.p03", "positive", 9, 9, *["quokka"] * 7)
        + _planted("9.p06", "positive", 9, 9, "quokka", "quokka", "quokka ‘",
                   "quokka ’", "quokka “", "quokka ”")
        + _planted("9.n02", "negative", 9, 2, "plain")
        + _planted("6.p01", "positive", 6, 6, "zebra", "zebra", "zebra ’so’")
        + _planted("6.p03", "positive", 6, 6, "zebra", "zebra")
        + _planted("6.p04", "positive", 6, 6, "zebra")
        + _planted("6.n04", "negative", 6, 2, "zebra isn't", "zebra isn't")
        + _planted("2.n01", "negative", 2, 6, "zebra")
        + _planted("9.p01", "positive", 9, 9, "quokka zebra"))


def _text_counts(driver, monkeypatch, rows, floors=("locked",)):
    monkeypatch.setitem(sys.modules, "routing_suite_harness", None)
    driver.load_harness()
    return driver.text_counts(rows, list(floors), rc)


def test_the_text_pass_fixes_the_set_from_the_read_rows_alone(driver, monkeypatch):
    """The set is fixed from the read rows and the held side is counted from
    the held rows: a side taken the other way round, a word taken for a class
    the text names none of, and a held count read off the read rows each move
    a number here."""
    for template_id, side in ([(found, "READ") for found in ON_THE_READ_SIDE]
                              + [(found, "HELD") for found in ON_THE_HELD_SIDE]):
        odd = hashlib.sha256(
            f"{rc.SIDE_CONSTANT}:{template_id}".encode("utf-8")).digest()[-1] % 2
        assert ("HELD" if odd else "READ") == side, template_id
        assert driver.side_of(template_id, rc.SIDE_CONSTANT) == side, template_id
    text = _text_counts(driver, monkeypatch, _planted_text_rows())
    assert [row[:9] for row in text["features"]] == [
        ["word", "zebra", 6, 20, 20, 3, 10, 7, 4]]
    assert text["read_features_left_out_for_a_class_the_text_names_none_of"] == 1
    assert text["set_sha256"] == hashlib.sha256(
        json.dumps([["word", "zebra", 6]]).encode("utf-8")).hexdigest()
    assert text["sides_by_class_and_kind"] == BY_LABEL


def test_the_text_pass_counts_beside_the_set_what_no_rule_reads(
        driver, monkeypatch, capsys):
    """Beside the set: the sides by the class of the grammar, two more held
    columns a feature, the quoting characters of each side, the texts that
    stand on both sides, by the text and by its tokens (a quoted word of the
    held side is the tokens of a read phrasing and no text of one), and the
    classes below a floor of the sides, reported by name and refusing
    nothing."""
    text = _text_counts(driver, monkeypatch, _planted_text_rows())
    said = capsys.readouterr().err
    assert text["feature_columns"] == list(driver.TEXT_COLUMNS)
    assert driver.TEXT_COLUMNS[9:] == (
        "held phrasings under another label",
        "held near-miss phrasings beside the grammar of the class")
    assert text["features"] == [["word", "zebra", 6, 20, 20, 3, 10, 7, 4, 3, 2]]
    assert text["sides_by_grammar_class_and_kind"] == BY_GRAMMAR
    assert text["quoting_characters_by_side"] == {
        "READ": {"apostrophe": 6, "quoting_apostrophe": 2,
                 "typographic_apostrophe_or_quote": 4, "double_quote": 2},
        "HELD": {"apostrophe": 2, "quoting_apostrophe": 0,
                 "typographic_apostrophe_or_quote": 1, "double_quote": 0}}
    assert text["texts_on_both_sides"] == {
        "by_the_text": {"texts": 1, "phrasings_by_label": {
            "2": [0, 0], "6": [12, 6], "9": [0, 0]}},
        "by_the_tokens": {"texts": 2, "phrasings_by_label": {
            "2": [0, 0], "6": [14, 7], "9": [0, 0]}}}
    assert ("TEXT ON BOTH SIDES (a report; texts, their HELD phrasings): "
            "by the text: 1, 6; by the tokens: 2, 7") in said
    assert text["classes_below_a_floor_of_the_sides"] == {
        "positive_templates_below_the_least_on_a_side": [[2, 0, 0], [9, 3, 1]],
        "near_miss_templates_on_one_side_only": {
            "by_label": [[6, 0, 1]],
            "by_grammar_class": [[2, 0, 1], [6, 0, 1], [9, 1, 0]]}}
    assert ("TEXT SIDES, CLASSES BELOW A FLOOR (a report; READ/HELD templates): "
            "positive templates below the least on a side: 2 (0/0), 9 (3/1); "
            "near-miss templates on one side only, by label: 6 (0/1); ") in said
    assert said.rstrip().endswith(
        "near-miss templates on one side only, by grammar class: "
        "2 (0/1), 6 (0/1), 9 (1/0)")


def test_the_text_pass_holds_every_floor_to_the_counts_beside_the_set(
        driver, monkeypatch):
    """A text reads nothing a floor changes: two floors that give one count
    give the count of one, and a quoting character on one floor alone, which
    moves no feature and no side, is refused."""
    rows = _planted_text_rows()
    other = [dict(row, floor="native") for row in rows]
    one = _text_counts(driver, monkeypatch, rows)
    assert driver.text_counts(rows + other, ["locked", "native"], rc) == one
    other[0] = dict(other[0], text=other[0]["text"] + ' "')
    with pytest.raises(RuntimeError, match="the floors do not give one held count"):
        driver.text_counts(rows + other, ["locked", "native"], rc)


def test_the_text_pass_refuses_a_positive_row_labelled_with_another_class(
        driver, monkeypatch):
    """The positive floor is counted by the label alone, because a positive
    row carries the class of its grammar: a row that no grammar writes,
    positive and labelled with another class, is refused with its template
    named before any side is counted."""
    rows = _planted_text_rows() + _planted("6.p07", "positive", 6, 9, "zebra")
    with pytest.raises(RuntimeError, match="a positive row is labelled with a "
                       "class that is not its grammar's: 6.p07$"):
        _text_counts(driver, monkeypatch, rows)


def _planted_pair_rows():
    """A corpus for the pair family alone. On the read side: the words alpha
    and beta together in 20 phrasings of class 6 on three templates, each of
    the two alone in three phrasings of class 9 (so neither is taken by
    itself), and gamma and delta together the same for class 9 (a class the
    text names none of). On the held side: the pair under its own label,
    under another, in a near miss beside its own grammar and in one beside
    another; one word of the pair alone; and epsilon and zeta together in 20
    phrasings of class 6 that no read row holds."""
    return (
        _planted("6.p02", "positive", 6, 6, *["alpha beta"] * 7)
        + _planted("6.p05", "positive", 6, 6, *["beta alpha"] * 7)
        + _planted("6.p06", "positive", 6, 6, *["alpha or beta"] * 6)
        + _planted("9.p02", "positive", 9, 9, *["gamma delta"] * 7, *["alpha"] * 3)
        + _planted("9.p03", "positive", 9, 9, *["gamma delta"] * 7, *["beta"] * 3)
        + _planted("9.p06", "positive", 9, 9, *["delta gamma"] * 6)
        + _planted("6.p01", "positive", 6, 6, *["alpha beta"] * 3, "alpha",
                   *["epsilon zeta"] * 7)
        + _planted("6.p03", "positive", 6, 6, "alpha beta", "beta alpha",
                   *["epsilon zeta"] * 7)
        + _planted("6.p04", "positive", 6, 6, "alpha beta", "beta or alpha",
                   *["epsilon zeta"] * 6)
        + _planted("6.n04", "negative", 6, 2, "alpha beta", "alpha beta")
        + _planted("2.n01", "negative", 2, 6, "alpha beta")
        + _planted("9.p01", "positive", 9, 9, "alpha beta"))


def test_the_text_pass_counts_the_pair_family_beside_the_set(
        driver, monkeypatch, capsys):
    """A pair is two features of one text, whatever stands between them and
    in whatever order. Its set is fixed from the read rows alone by the rule
    of the set, a pair of a class the text names none of is counted and left
    out, the sha256 of the pair set is said before a held row is counted, and
    the held side gives a pair the columns of a feature. A word of the pair
    alone is no pair, and a pair only the held rows hold is in no set."""
    text = _text_counts(driver, monkeypatch, _planted_pair_rows())
    said = capsys.readouterr().err
    assert text["features"] == []
    assert text["read_features_left_out_for_a_class_the_text_names_none_of"] == 2
    assert text["pair_columns"] == ["first", "second", *driver.TEXT_COLUMNS[2:]]
    assert text["pairs"] == [
        [("word", "alpha"), ("word", "beta"), 6, 20, 20, 3, 11, 8, 4, 3, 2]]
    assert text["read_pairs_left_out_for_a_class_the_text_names_none_of"] == 1
    assert text["pair_set_sha256"] == hashlib.sha256(json.dumps(
        [[["word", "alpha"], ["word", "beta"], 6]]).encode("utf-8")).hexdigest()
    assert text["pair_set_sha256"] != text["set_sha256"]
    assert (said.index(f"TEXT PAIR SET sha256 {text['pair_set_sha256']}: 1 pairs")
            < said.index("NO HELD ROW IS COUNTED YET")
            < said.index("TEXT HELD SIDE COUNTED for the set"))
    # Every floor gives the one pair set and the one held count of it: a
    # read text and a held text that only the pairs count are moved in turn.
    rows = _planted_pair_rows()
    other = [dict(row, floor="native") for row in rows]
    assert driver.text_counts(rows + other, ["locked", "native"], rc) == text
    for moved, why in (("alpha or beta", "the floors do not give one set"),
                       ("beta or alpha", "the floors do not give one held count")):
        changed = [dict(row, text="or or") if row["text"] == moved else row
                   for row in other]
        with pytest.raises(RuntimeError, match=why):
            driver.text_counts(rows + changed, ["locked", "native"], rc)


def test_the_driver_refuses_the_two_forms_of_the_counts_together(tmp_path):
    """One path under both forms would be written and then held to itself: the
    driver refuses the pair (exit 64) before it reads anything, and writes nothing."""
    kept = tmp_path / "counts.json"
    cmd = [sys.executable, "-I", "-B", str(SUITE / "classify.py"),
           "--tree", str(tmp_path), "--state", str(tmp_path / "state"),
           "--corpus", str(tmp_path / "corpus.tsv"),
           "--out", str(tmp_path / "claims.jsonl"),
           "--service-inventory", str(tmp_path / "inventory"),
           "--service-inventory-sha256", "0" * 64,
           "--counts", str(kept), "--check-counts", str(kept)]
    done = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    assert done.returncode == 64, done.stderr[-2000:]
    assert done.stderr.startswith(
        "REFUSED: --counts and --check-counts together"), done.stderr[-2000:]
    assert list(tmp_path.iterdir()) == [], "the refusal wrote nothing"


def _copies_of_the_suite(script):
    """(pattern, into) of each source a copy statement of the build script
    takes from the routing suite: the pattern below the suite's directory and
    the directory below the installed suite it is copied into."""
    held, copies = "", []
    for line in script.splitlines():
        if line.endswith("\\"):
            held += line[:-1].strip() + " "
            continue
        words, held = (held + line.strip()).split(), ""
        if words[:2] != ["cp", "-a"]:
            continue
        _, under, into = words[-1].strip('"').partition(
            "/intergen/tests/routing_suite/")
        copies += [(word.partition("/intergen/tests/routing_suite/")[2], into)
                   for word in words[2:-1]
                   if under and "/intergen/tests/routing_suite/" in word]
    return copies


def _copied(name, copies):
    folder, _, base = name.rpartition("/")
    return any(pattern.rpartition("/")[0] == folder
               and into == (folder and folder + "/")
               and fnmatch.fnmatchcase(base, pattern.rpartition("/")[2])
               for pattern, into in copies)


def test_the_build_script_copies_every_file_of_the_suite():
    """The suite's files reach an installed tree only by the globs of the
    build script's copy statements, which no run of the tree reads: each file
    of the suite's directory is matched by one of them, into its own
    directory, or is named here as one that stays in the source tree, and a
    name that stays is not copied."""
    script = (Path(__file__).resolve().parents[2]
              / "packages/ai/intergen/build.sh")
    if not script.is_file():
        pytest.skip("the packaging source is not present in this installation")
    copies = _copies_of_the_suite(script.read_text(encoding="utf-8"))
    files = sorted(path.relative_to(SUITE).as_posix()
                   for path in SUITE.rglob("*")
                   if path.is_file() and "__pycache__" not in path.parts)
    opened = {"claims_counts.json", "contract.tsv", "grammars/_common.grammar"}
    assert opened <= set(files), "the files the shipped modules open"
    stays = {"README.md"}
    assert stays <= set(files), "a name that stays stands in the directory"
    assert [name for name in files
            if _copied(name, copies) == (name in stays)] == [], (
        "copied by the build script, or named as one that stays")
