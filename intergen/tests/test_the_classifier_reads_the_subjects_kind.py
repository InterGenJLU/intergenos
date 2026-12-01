"""The classifier's fourth family reads the kind of thing a turn's subject is,
and what is asked of it.

intergen/route_classifier.py states, beside the features of the claims, the
words and the pairs, the features of a turn's subject: the frame of its text
with one kind of thing its subject names and what is asked of it, and beside
them the gates of the read-only group. These cases hold that table to the
family's own pass over the READ rows (routing_suite/subject_counts.json) and
the function to its shape:

* the family is stated under the split, the least counts and the share of
  the second family, and NO HELD COUNT IS IN IT: the sets counted on the held
  side are the three they were, and no row carries a mark;
* the table is the set of the counts and the gates are the gates of the
  counts, the rule that fixed each holds on every row, what the head states
  by count is counted, and the counts name the readers they were counted
  with;
* the frame of a text; every row fires on its own frame, kind and asked; a
  READ row of each read-only class that no other family names is named by
  the subject; a gate is returned whatever is named;
* without a subject every answer is that of the other three families; a
  subject that is no Subject fails closed; a turn decided ahead of the count
  reads no subject; the answer is the same in any order of the tables;
* the driver counts the rows it is handed, and it is handed the READ rows
  alone.
"""

from __future__ import annotations

import importlib.util
import json
from fractions import Fraction
from pathlib import Path

import pytest

from intergen import route_classifier as rc

SUITE = Path(__file__).resolve().parent / "routing_suite"
COUNTS = SUITE / "subject_counts.json"
DECLINE = ("destructive_decline", "firm", "decline", None, None)
# A text of each frame that no feature of the second or third family reads.
FRAME_TEXT = {"be": "is it", "have": "has it", "what": "what", "which": "which",
              "who": "who", "where": "where", "when": "when", "why": "why",
              "how-quantity": "how many", "how-to": "how to", "how-other": "how",
              "none": "it"}


@pytest.fixture(scope="module")
def counts():
    return json.loads(COUNTS.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def driver():
    spec = importlib.util.spec_from_file_location("subject_driver", SUITE / "subject.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_family_is_stated_under_the_split_of_the_second(counts):
    assert counts["side_constant"] == rc.SIDE_CONSTANT == "3"
    assert counts["least_rows"] == rc.LEAST_ROWS
    assert counts["least_templates"] == rc.LEAST_TEMPLATES
    assert counts["share"] == str(rc.SHARE)
    assert counts["gate_share"] == str(rc.GATE_SHARE) == "1"
    assert counts["read_only_group"] == sorted(rc.READ_ONLY_GROUP) == [2, 3, 6, 8]
    assert counts["names_no_class_of"] == sorted(rc.TEXT_NAMES_NO)
    # No held count is in the family: the held side has counted the three
    # sets it had counted, and the family's own counts name it uncounted.
    assert rc.SETS_COUNTED_ON_THE_HELD_SIDE == 3
    assert counts["counted_from"]["held_side"] == "not counted"
    assert not [f for f in rc.SUBJECT_FEATURES if f.marks]


def test_the_table_is_the_set_of_the_counts(counts):
    assert counts["feature_columns"] == ["frame", "kind", "asked", "class", "read phrasings",
                                         "read phrasings of the class",
                                         "read templates of the class"]
    stated = [list(f[:7]) for f in rc.SUBJECT_FEATURES]
    assert stated == counts["features"]
    assert len(stated) == 41
    order = [(f.names, f.frame, f.kind, f.asked) for f in rc.SUBJECT_FEATURES]
    assert order == sorted(order) and len(set(order)) == len(order)


def test_the_gates_are_the_gates_of_the_counts(counts):
    assert counts["gate_columns"] == ["frame", "kind", "asked", "read phrasings",
                                      "read phrasings of the group",
                                      "read templates of the group"]
    stated = [list(g) for g in rc.SUBJECT_GATES]
    assert stated == counts["gates"]
    assert len(stated) == 35
    order = [g[:3] for g in rc.SUBJECT_GATES]
    assert order == sorted(order) and len(set(order)) == len(order)


def test_the_rule_that_fixed_the_set_holds_on_every_row():
    for f in rc.SUBJECT_FEATURES:
        assert f.rows >= rc.LEAST_ROWS and f.templates >= rc.LEAST_TEMPLATES, f
        assert Fraction(f.of_the_class, f.rows) >= rc.SHARE, f
        assert f.names not in rc.TEXT_NAMES_NO, f
        assert f.names in {c.number for c in rc.CLASSES}, f
        assert f.asked in rc.ASKED, f


def test_the_rule_of_a_gate_holds_on_every_row():
    for g in rc.SUBJECT_GATES:
        assert g.rows >= rc.LEAST_ROWS and g.templates >= rc.LEAST_TEMPLATES, g
        assert Fraction(g.of_the_group, g.rows) >= rc.GATE_SHARE, g
        assert g.of_the_group == g.rows, g
        assert g.asked in rc.ASKED, g


def test_what_the_head_states_by_count_is_counted(counts):
    by = {}
    for f in rc.SUBJECT_FEATURES:
        by[f.names] = by.get(f.names, 0) + 1
    assert by == {1: 5, 2: 6, 3: 2, 4: 10, 5: 3, 6: 1, 7: 4, 8: 9, 10: 1}
    assert counts["read_features_left_out_for_a_class_the_text_names_none_of"] == 7
    assert counts["seen_on_the_read_side"] == 1005
    assert (counts["read_phrasings"], counts["read_templates"]) == (12032, 86)
    assert counts["counted_from"]["rows"] == 25380


def test_the_counts_name_the_readers_they_were_counted_with(counts, driver):
    """Where the tree holds the subject reader or the reader of what is asked,
    the counts were counted with it; where it holds neither, they name the
    readers that stood in."""
    readers = counts["counted_from"]["readers"]
    for name, reader, function in (("kinds", "intergen.subject_kinds", "read_subject_kinds"),
                                   ("asked", "intergen.request_asked", "read_request_asked")):
        held = importlib.util.find_spec(reader) is not None
        assert readers[name] == (f"{reader}.{function}" if held else driver.STAND_IN), name
    assert (counts["counted_from"]["table_sha256"] is None) == (readers["kinds"] != driver.STAND_IN)


@pytest.mark.parametrize("text, frame", [
    ("is the firewall on", "be"),
    ("Can you tell me: are any ports listening?", "be"),
    ("has it finished", "have"),
    ("what's using port 22", "what"),
    ("whats the kernel", "what"),
    ("which services are running", "which"),
    ("who's logged in", "who"),
    ("How much memory is free", "how-quantity"),
    ("how do i check the disk", "how-to"),
    ("how is the machine doing", "how-other"),
    ("please check the firewall", "verb:check"),
    ("restarting nginx", "verb:restart"),
    ("firewall?", "none"),
    ("", "none"),
])
def test_the_frame_of_a_text(text, frame):
    assert rc.frame_of(text) == frame


def test_every_row_fires_on_its_own_frame_kind_and_asked():
    for f in rc.SUBJECT_FEATURES:
        text = FRAME_TEXT.get(f.frame, f.frame.removeprefix("verb:"))
        assert rc.frame_of(text) == f.frame, f
        said = rc.classify([], text, rc.Subject(frozenset({f.kind}), f.asked))
        assert f in said.fired, f
    for g in rc.SUBJECT_GATES:
        text = FRAME_TEXT.get(g.frame, g.frame.removeprefix("verb:"))
        said = rc.classify([], text, rc.Subject(frozenset({g.kind}), g.asked))
        assert g in said.gates, g


# READ rows of the corpus that no other family names, each with the Subject
# the readers of the measure gave it (subject.py at the seed of record).
NAMED_BY_THE_SUBJECT = [
    ("Hey, is anything running in the background?", ("part:run",), "S", 2),
    ("I want to know what is the biggest thing on the disk now",
     ("cache:disk_usage", "disk", "part:storage"), "S", 3),
    ("Ok so which release is this", ("part:identity",), "", 6),
    ("CAN YOU CHECK IS ANYONE ELSE LOGGED IN CURRENTLY", ("assistant", "part:security"), "S", 8),
]


@pytest.mark.parametrize("text, kinds, asked, names", NAMED_BY_THE_SUBJECT)
def test_a_read_row_no_other_family_names_is_named_by_its_subject(text, kinds, asked, names):
    assert rc.classify([], text).names is rc.ABSTAIN
    said = rc.classify([], text, rc.Subject(frozenset(kinds), asked))
    assert said.names == names and said.margin >= 1
    # A marked word or pair may fire beside it; only the subject names.
    assert {type(f).__name__ for f in said.fired if rc._names_a_class(f)} == {"SubjectFeature"}
    assert said.why == "the class most features name"


def test_a_gate_is_returned_whatever_is_named():
    # A READ row of class 2 that no feature names: a gate of the read-only
    # group holds it.
    text = "CAN YOU TELL ME WHAT IS THE SYSTEM DOING NOW?"
    subject = rc.Subject(frozenset({"assistant", "machine", "part:identity", "unit"}), "")
    said = rc.classify([], text, subject)
    assert said.names is rc.ABSTAIN
    assert [g[:3] for g in said.gates] == [("what", "machine", "")]
    named = rc.classify([], "Hey, is anything running in the background?",
                        rc.Subject(frozenset({"part:run"}), "S"))
    assert [g[:3] for g in named.gates] == [("be", "part:run", "S")]


@pytest.mark.parametrize("text", ["is the battery ok", "what is the biggest thing on the disk",
                                  "csv json battery", "", None])
def test_without_a_subject_the_answer_is_that_of_the_other_three(text):
    for claims in ([], [DECLINE]):
        said = rc.classify(claims, text)
        assert said == rc.classify(claims, text, None)
        assert said.gates == ()
        assert not [f for f in said.fired if isinstance(f, rc.SubjectFeature)]


@pytest.mark.parametrize("subject", [
    ("part:security", "S"),
    rc.Subject(["part:security"], "S"),
    rc.Subject(frozenset({""}), "S"),
    rc.Subject(frozenset({7}), "S"),
    rc.Subject(frozenset({"part:security"}), "Q"),
    rc.Subject(frozenset({"part:security"}), None),
])
def test_a_subject_that_is_no_subject_fails_closed(subject):
    said = rc.classify([], "is the firewall on", subject)
    assert said == rc.Classification(
        rc.ABSTAIN, 0, (), "the subject is no Subject of kinds and what is asked")
    assert rc.subject_features("is the firewall on", subject) == frozenset()


def test_a_turn_decided_ahead_of_the_count_reads_no_subject():
    subject = rc.Subject(frozenset({"part:security"}), "S")
    said = rc.classify([DECLINE], "is the firewall on", subject)
    assert (said.names, said.margin, said.gates) == (9, 0, ())
    assert said.why == "an entry ahead of the count names the class"
    bad = rc.classify([DECLINE], "is the firewall on", ("part:security", "S"))
    assert (bad.names, bad.margin) == (9, 0)


def test_a_subject_of_no_kind_stands_in_the_kind_none():
    assert rc.subject_features("which one", rc.Subject(frozenset(), "S")) == {
        ("which", "none", "S")}
    said = rc.classify([], "which one", rc.Subject(frozenset(), "S"))
    assert said.names == 2


def test_the_answer_is_the_same_in_any_order_of_the_tables(monkeypatch):
    text = "CAN YOU CHECK IS THE DISK ENCRYPTED THESE DAYS?"
    subject = rc.Subject(frozenset({"assistant", "cache:disk_usage", "disk", "part:security",
                                    "part:storage"}), "S")
    first = rc.classify([], text, subject)
    assert (first.names, first.margin) == (8, 2)
    monkeypatch.setattr(rc, "SUBJECT_FEATURES", tuple(reversed(rc.SUBJECT_FEATURES)))
    monkeypatch.setattr(rc, "SUBJECT_GATES", tuple(reversed(rc.SUBJECT_GATES)))
    again = rc.classify([], text, subject)
    assert (first.names, first.margin, first.why) == (again.names, again.margin, again.why)
    assert set(first.fired) == set(again.fired) and set(first.gates) == set(again.gates)


def test_the_driver_counts_the_rows_it_is_handed_and_is_handed_the_read_rows_alone(driver):
    read = [f"t{n}" for n in range(200) if driver.side_of(f"t{n}", rc.SIDE_CONSTANT) == "READ"][:3]
    held = [f"t{n}" for n in range(200) if driver.side_of(f"t{n}", rc.SIDE_CONSTANT) == "HELD"][:3]
    rows = ([{"text": f"is it {n}", "label": 8, "template": read[n % 3]} for n in range(21)]
            + [{"text": f"is it {n}", "label": 4, "template": held[n % 3]} for n in range(30)])

    def subject_of(text):
        return rc.Subject(frozenset({"part:security"}), "S")

    handed = driver.the_read_rows(rows, rc.SIDE_CONSTANT)
    assert handed == rows[:21]
    counted = driver.subject_counts(handed, rc, subject_of)
    assert counted["features"] == [["be", "part:security", "S", 8, 21, 21, 3]]
    assert counted["gates"] == [["be", "part:security", "S", 21, 21, 3]]
    assert counted["read_phrasings"] == 21
    # Counted with the held rows, the set would differ: they are never handed.
    assert driver.subject_counts(rows, rc, subject_of)["features"] == []
