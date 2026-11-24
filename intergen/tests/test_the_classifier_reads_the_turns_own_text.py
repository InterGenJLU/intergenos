"""The classifier's second family reads the turn's own text.

intergen/route_classifier.py states, beside the features over what an entry
claims, the features of the text: one word of the turn's own text, or one verb
read through the forms of the leaf, that names a class. These cases hold that
table to the text pass of the measure it is stated from
(routing_suite/claims_counts.json, ``text``) and the function to its shape:

* THE SPLIT IS FROZEN: the constant that puts a template of the corpus on the
  READ side or the HELD side, the least counts and the number of sets counted
  on the held side are the ones the counts were taken under;
* the table is the set of the counts, every row with its held counts, and the
  rule that fixed the set from the READ rows holds on every row;
* EVERY MARK IS RECOMPUTED from the counts: LOW SUPPORT, NOT HELD and NO HELD
  NEAR MISS, and the held near misses the head states for each class; what the
  head states by count is counted;
* a word feature is no verb of the leaf and no form the leaf maps, a verb
  feature is a verb of the leaf, and no feature of the text names class 9;
* ONLY A FEATURE WITH NO MARK NAMES A CLASS: a marked feature fires and names
  nothing; a feature of the text counts in the one count with a feature of a
  claim; without a text the answer is that of the claims alone.
"""

from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path

import pytest

from intergen import route_classifier as rc

COUNTS = Path(__file__).resolve().parent / "routing_suite" / "claims_counts.json"
MARKS = (rc.LOW_SUPPORT, rc.NOT_HELD, rc.NO_HELD_NEAR_MISS)
COLUMNS = ["kind", "word", "class", "read phrasings", "read phrasings of the class",
           "read templates of the class", "held phrasings",
           "held phrasings of the class", "held templates of the class",
           "held phrasings under another label",
           "held near-miss phrasings beside the grammar of the class"]
DECLINE = ("destructive_decline", "firm", "decline", None, None)
REENTRY = ("destructive_decline", "firm", "re-entry", None, None)
EXPLAIN = ("explain", "firm", "model", None, None)
IDENTITY = ("identity", "firm", "code", None, None)


@pytest.fixture(scope="module")
def text():
    return json.loads(COUNTS.read_text(encoding="utf-8"))["text"]


def _marks(text, names, held, of_the_class, templates):
    """The marks of one feature, by the criterion, from its held counts."""
    marks = ()
    if held < rc.LEAST_ROWS or templates < rc.LEAST_TEMPLATES:
        marks += (rc.LOW_SUPPORT,)
    if held and Fraction(of_the_class, held) < rc.SHARE:
        marks += (rc.NOT_HELD,)
    if text["sides_by_class_and_kind"][str(names)]["negative"]["HELD"][1] == 0:
        marks += (rc.NO_HELD_NEAR_MISS,)
    return marks


def _recomputed(text):
    """{(kind, word): (class, held, of the class, held templates, marks)}."""
    return {(kind, word): (names, held, of_the_class, templates,
                           _marks(text, names, held, of_the_class, templates))
            for kind, word, names, _read, _of_it, _on, held, of_the_class,
            templates, _other, _near in text["features"]}


def test_the_split_is_frozen(text):
    assert rc.SIDE_CONSTANT == "3" == text["side_constant"]
    assert rc.LEAST_TEMPLATES == 3 == text["least_templates"]
    assert rc.LEAST_ROWS == text["least_rows"]
    assert str(rc.SHARE) == text["share"]
    assert rc.SETS_COUNTED_ON_THE_HELD_SIDE == 3 == text["sets_counted_on_the_held_side"]
    assert rc.TEXT_NAMES_NO == frozenset({9}) == frozenset(text["names_no_class_of"])


def test_the_table_is_the_set_of_the_counts(text):
    assert text["feature_columns"] == COLUMNS
    stated = {(f.kind, f.word): (f.names, f.held, f.of_the_class, f.held_templates, f.marks)
              for f in rc.TEXT_FEATURES}
    assert len(stated) == len(rc.TEXT_FEATURES) == 68
    assert stated == _recomputed(text)
    order = [(f.names, f.kind, f.word) for f in rc.TEXT_FEATURES]
    assert order == sorted(order)


def test_the_rule_that_fixed_the_set_holds_on_every_row(text):
    for (kind, word, names, read, of_it, on, _held, _of_the_class, _templates,
         _other, _near) in text["features"]:
        assert kind in ("verb", "word"), word
        assert read >= rc.LEAST_ROWS and on >= rc.LEAST_TEMPLATES, word
        assert Fraction(of_it, read) >= rc.SHARE, word
        assert names not in rc.TEXT_NAMES_NO, word


def test_every_mark_is_recomputed_from_the_counts(text):
    recomputed = _recomputed(text)
    for feature in rc.TEXT_FEATURES:
        assert set(feature.marks) <= set(MARKS), feature
        assert feature.marks == recomputed[(feature.kind, feature.word)][4], feature
    carried = [mark for feature in rc.TEXT_FEATURES for mark in feature.marks]
    assert [carried.count(mark) for mark in MARKS] == [34, 22, 0]
    assert {f.kind for f in rc.TEXT_FEATURES if not f.marks} == {"word"}
    standing = [(f.names, f.word) for f in rc.TEXT_FEATURES if not f.marks]
    assert standing == [(4, word) for word in (
        "battery", "browser", "clock", "frozen", "loud", "noise", "vpn")] + [
        (5, word) for word in (
            "bash", "count", "csv", "duplicate", "function", "host", "javascript",
            "json", "liner", "lines", "lua", "sql", "string")] + [
        (7, "downgrade"), (7, "roll"), (10, "said")]


def test_what_the_head_states_by_count_is_counted(text):
    held = {int(names): tuple(kinds["negative"]["HELD"])
            for names, kinds in text["sides_by_class_and_kind"].items()}
    assert dict(rc.TEXT_HELD_NEAR_MISSES) == held
    assert sorted(held) == [c.number for c in rc.CLASSES]
    assert all(phrasings > 0 for _templates, phrasings in held.values())
    assert not [f for f in rc.TEXT_FEATURES if rc.NO_HELD_NEAR_MISS in f.marks]
    standing = [f for f in rc.TEXT_FEATURES if not f.marks]
    assert len(standing) == 23 and {f.names for f in standing} == {4, 5, 7, 10}
    of_none = [f for f in rc.TEXT_FEATURES if f.names in (1, 2, 3, 6, 8)]
    assert len(of_none) == 13 and all(f.marks for f in of_none)
    of_class_6 = [f for f in rc.TEXT_FEATURES if f.names == 6]
    assert len(of_class_6) == 4 and all(rc.LOW_SUPPORT in f.marks for f in of_class_6)


def test_a_word_feature_is_no_verb_and_no_form_the_leaf_maps():
    verbs = set(rc.VERB_OF_A_FORM.values())
    for feature in rc.TEXT_FEATURES:
        assert rc.tokens(feature.word) == (feature.word,), feature
        if feature.kind == "verb":
            assert feature.word in verbs, feature
        else:
            assert feature.kind == "word", feature
            assert feature.word not in rc.VERB_OF_A_FORM, feature
    assert {feature.kind for feature in rc.TEXT_FEATURES} == {"verb", "word"}


def test_no_feature_of_the_text_names_class_9():
    assert 9 in rc.TEXT_NAMES_NO
    assert not [f for f in rc.TEXT_FEATURES if f.names in rc.TEXT_NAMES_NO]
    assert {f.names for f in rc.TEXT_FEATURES} <= {c.number for c in rc.CLASSES}


def test_a_verb_is_read_through_the_forms_of_the_leaf():
    form, verb = next((form, verb) for form, verb in rc.VERB_OF_A_FORM.items()
                      if form != verb)
    assert rc.text_features(f"{form} 22") == {("verb", verb), ("word", "22")}
    assert rc.text_features(verb) == {("verb", verb)}


def test_the_rule_of_a_token():
    assert rc.tokens("What's LISTENING, on port 22?") == (
        "what's", "listening", "on", "port", "22")
    # An apostrophe that quotes a word stays in its token: the quoted word is
    # no token of the bare word.
    assert rc.tokens("the 'var' tree") == ("the", "'var'", "tree")
    assert rc.text_features(None) == rc.text_features(22) == frozenset()


def test_only_a_feature_with_no_mark_names_a_class():
    # The word, and beside it one pair of the third family: the two count
    # in the one count.
    said = rc.classify([], "is the battery ok")
    assert (said.names, said.margin) == (4, 2)
    assert rc.classify([], "battery").margin == 1
    for feature in rc.TEXT_FEATURES:
        said = rc.classify([], feature.word)
        assert said.fired == (feature,), feature
        if feature.marks:
            assert said == rc.Classification(
                rc.ABSTAIN, 0, (feature,), "no feature that names a class fired")
        else:
            assert (said.names, said.margin) == (feature.names, 1), feature


def test_a_feature_of_the_text_counts_in_the_one_count_with_a_claims(monkeypatch):
    # Two patterns planted as features that count: the two of today's table
    # that name a class are the destructive decline's, ahead of the count.
    monkeypatch.setattr(rc, "FEATURES", rc.FEATURES + (
        rc.Feature(*EXPLAIN, 6, 40, 40), rc.Feature(*IDENTITY, 6, 30, 30)))
    assert rc.classify([EXPLAIN]).names == 6
    tied = rc.classify([EXPLAIN], "battery")
    assert tied.names is rc.ABSTAIN
    assert tied.why == "two classes are named by as many features"
    assert [type(feature).__name__ for feature in tied.fired] == ["Feature", "TextFeature"]
    more = rc.classify([EXPLAIN, IDENTITY], "battery")
    assert (more.names, more.margin) == (6, 1)


def test_the_declines_turn_is_decided_before_a_word_is_counted():
    for claims in ([DECLINE], [DECLINE, REENTRY]):
        said = rc.classify(claims, "battery")
        assert (said.names, said.margin) == (9, 0)
        assert said.why == "an entry ahead of the count names the class"
        assert {type(feature).__name__ for feature in said.fired} == {"Feature"}


@pytest.mark.parametrize("no_text", [None, 22, b"listening", ("listening",), ""])
def test_without_a_text_the_answer_is_that_of_the_claims_alone(no_text):
    for claims in ([], [DECLINE], [DECLINE, REENTRY]):
        assert rc.classify(claims, no_text) == rc.classify(claims)
    assert rc.classify([], no_text).why == "no entry claims the turn"


def test_the_answer_is_the_same_in_any_order_of_the_table(monkeypatch):
    asked = "battery json csv"
    first = rc.classify([], asked)
    assert (first.names, first.margin) == (5, 1)
    monkeypatch.setattr(rc, "TEXT_FEATURES", tuple(reversed(rc.TEXT_FEATURES)))
    again = rc.classify([], "csv json battery")
    assert (first.names, first.margin, first.why) == (again.names, again.margin, again.why)
    assert set(first.fired) == set(again.fired) and len(first.fired) == 3
