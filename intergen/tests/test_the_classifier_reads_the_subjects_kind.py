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
* the frame of a text; where it is what, the form of the what question the
  subject carries is the frame's value, and the counts' reader of that form
  reads the forms page's lines; every row fires on its own frame, kind and
  asked; a READ row of each read-only class that no other family names is
  named by the subject, and one of each that only the form names is named
  with it and not without it; a gate is returned whatever is named;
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


def _frame_and_form(frame):
    """A frame of the table and the form of a what question it is stated with:
    what-doing is the frame what with the form doing."""
    if frame.startswith("what-"):
        return "what", frame.removeprefix("what-")
    return frame, ""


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
    assert len(stated) == 55
    order = [(f.names, f.frame, f.kind, f.asked) for f in rc.SUBJECT_FEATURES]
    assert order == sorted(order) and len(set(order)) == len(order)


def test_the_gates_are_the_gates_of_the_counts(counts):
    assert counts["gate_columns"] == ["frame", "kind", "asked", "read phrasings",
                                      "read phrasings of the group",
                                      "read templates of the group"]
    stated = [list(g) for g in rc.SUBJECT_GATES]
    assert stated == counts["gates"]
    assert len(stated) == 49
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
    assert by == {1: 5, 2: 12, 3: 8, 4: 10, 5: 2, 6: 3, 7: 4, 8: 10, 10: 1}
    assert counts["read_features_left_out_for_a_class_the_text_names_none_of"] == 7
    assert counts["seen_on_the_read_side"] == 1123
    assert (counts["read_phrasings"], counts["read_templates"]) == (12032, 86)
    assert counts["counted_from"]["rows"] == 25380


def test_the_counts_name_the_readers_they_were_counted_with(counts, driver):
    """Where the tree holds the subject reader, the reader of what is asked or
    the reader of a what question's form, the counts were counted with it;
    where it holds none, they name the readers that stood in."""
    readers = counts["counted_from"]["readers"]
    assert set(readers) == {"kinds", "asked", "what"}
    for name, reader, function in (("kinds", "intergen.subject_kinds", "read_subject_kinds"),
                                   ("asked", "intergen.request_asked", "read_request_asked"),
                                   ("what", "intergen.request_asked", "read_what_form")):
        held = (importlib.util.find_spec(reader) is not None
                and hasattr(importlib.import_module(reader), function))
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
        frame, form = _frame_and_form(f.frame)
        assert form in rc.WHAT_FORMS, f
        text = FRAME_TEXT.get(frame, frame.removeprefix("verb:"))
        assert rc.frame_of(text) == frame, f
        said = rc.classify([], text, rc.Subject(frozenset({f.kind}), f.asked, form))
        assert f in said.fired, f
    for g in rc.SUBJECT_GATES:
        frame, form = _frame_and_form(g.frame)
        assert form in rc.WHAT_FORMS, g
        text = FRAME_TEXT.get(frame, frame.removeprefix("verb:"))
        said = rc.classify([], text, rc.Subject(frozenset({g.kind}), g.asked, form))
        assert g in said.gates, g


def test_the_form_of_a_what_question_is_the_frames_value_where_the_frame_is_what():
    memory = frozenset({"part:resource"})
    for form in rc.WHAT_FORMS[1:]:
        assert rc.subject_features("what is using my memory", rc.Subject(memory, "", form)) == {
            (f"what-{form}", "part:resource", "")}
    # A what question handed in without a form keeps the frame what, which no
    # row of the table holds: the counts read a form for every what question.
    assert rc.subject_features("what is using my memory", rc.Subject(memory, "")) == {
        ("what", "part:resource", "")}
    assert not [f for f in rc.SUBJECT_FEATURES + rc.SUBJECT_GATES if f.frame == "what"]
    # Where the frame is not what, a form changes nothing.
    assert rc.subject_features("is the memory full", rc.Subject(memory, "S", "doing")) == {
        ("be", "part:resource", "S")}


# The forms page's lines, as the counts' reader of a what question's form
# reads them (the reader the tree holds, or the page's standing in for it).
WHAT_FORM_OF = [
    ("what does swap mean", "means"),
    ("what is swap short for", "means"),
    ("what is using my memory", "doing"),
    ("what's eating the disk", "doing"),
    ("what fills the system drive", "doing"),
    ("what is the load", "is"),
    ("what's my ip", "is"),
    ("what do i have installed", "do"),
    ("what kernel is this", "noun"),
    ("tell me what is using the disk", "doing"),
    ("can you tell me what is using the disk", "doing"),
    ("is the firewall on", ""),
    ("show me what is using the disk", ""),
]


@pytest.mark.parametrize("text, form", WHAT_FORM_OF)
def test_the_counts_read_the_form_of_a_what_question_as_the_forms_page_does(driver, text, form):
    what_of, _ = driver.what_form_reader(rc)
    assert what_of(text) == form
    assert (form != "") == (rc.frame_of(text) == "what")


def test_a_form_is_read_exactly_where_the_frame_is_what_over_the_corpus(driver):
    """Over every phrasing the routing suite's grammars expand to (its default seed, cap and budget), the reader of
    a what question's form gives a form exactly where the frame is what: a what question read without one keeps the
    bare frame, which no row of the table holds, and a form given elsewhere would change nothing it should."""
    from intergen.tests.routing_suite import grammar
    what_of, _ = driver.what_form_reader(rc)
    corpus = grammar.expand_all(grammar.load_grammars(), seed=grammar.DEFAULT_SEED, cap=grammar.DEFAULT_CAP,
                                budget=grammar.PER_TEMPLATE_BUDGET)
    texts = sorted({phrasing.text for phrasing in corpus})
    forms = [text for text in texts if what_of(text)]
    apart = [(text, what_of(text), rc.frame_of(text)) for text in texts
             if (what_of(text) != "") != (rc.frame_of(text) == "what")]
    assert not apart, apart[:10]
    assert forms and len(forms) < len(texts)            # both sides are met: what questions and other questions


# READ rows of the corpus that no other family names, each with the Subject
# the readers of the measure gave it (subject.py at the seed of record).
NAMED_BY_THE_SUBJECT = [
    ("Hey, is anything running in the background?", ("part:run",), "S", "", 2),
    ("I want to know what is the biggest thing on the disk now",
     ("cache:disk_usage", "disk", "part:storage"), "S", "is", 3),
    ("Ok so which release is this", ("part:identity",), "", "", 6),
    ("CAN YOU CHECK IS ANYONE ELSE LOGGED IN CURRENTLY", ("assistant", "part:security"), "S", "",
     8),
]


@pytest.mark.parametrize("text, kinds, asked, what, names", NAMED_BY_THE_SUBJECT)
def test_a_read_row_no_other_family_names_is_named_by_its_subject(text, kinds, asked, what,
                                                                 names):
    assert rc.classify([], text).names is rc.ABSTAIN
    said = rc.classify([], text, rc.Subject(frozenset(kinds), asked, what))
    assert said.names == names and said.margin >= 1
    # A marked word or pair may fire beside it; only the subject names.
    assert {type(f).__name__ for f in said.fired if rc._names_a_class(f)} == {"SubjectFeature"}
    assert said.why == "the class most features name"


# READ rows of the corpus, one of each read-only class, that the model
# answered in its own words, that no other family names and that the subject
# names only with the form of its what question.
NAMED_BY_THE_WHAT_FORM = [
    ("Please what is the gpu doing?", ("cache:gpu_info", "part:resource"), "", "doing", 2),
    ("HEY, WHAT IS FILLING UP /HOME AT THE MOMENT?", ("dir", "unit"), "S", "doing", 3),
    ("HEY, WHAT VERSION OF INTERGENOS IS THIS", ("part:identity",), "", "noun", 6),
    ("LOCALLY, WHAT PORTS ARE OPEN", ("part:security",), "S", "noun", 8),
]


@pytest.mark.parametrize("text, kinds, asked, what, names", NAMED_BY_THE_WHAT_FORM)
def test_a_read_row_only_the_form_names_is_named_with_it_and_not_without(text, kinds, asked,
                                                                        what, names):
    assert rc.classify([], text).names is rc.ABSTAIN
    assert rc.classify([], text, rc.Subject(frozenset(kinds), asked)).names is rc.ABSTAIN
    said = rc.classify([], text, rc.Subject(frozenset(kinds), asked, what))
    assert said.names == names and said.margin >= 1
    assert {f.frame for f in said.fired if isinstance(f, rc.SubjectFeature)} == {f"what-{what}"}


def test_the_safe_rules_constant_stands_under_the_dispatchs_least_margin():
    from intergen import route_dispatch
    assert 1 <= rc.SUBJECT_MARGIN < route_dispatch.LEAST_MARGIN


# READ rows the explain stage answers by code on the locked floor, which the
# subject alone names their own class: without THE SAFE RULE each was named
# at the dispatch's least margin or above, where the walk passes over what
# a row does not allow (the measure's safe line).
HELD_UNDER_THE_LEAST_MARGIN = [
    ("can you tell me which services are running now?",
     ("assistant", "cache:service_list", "part:run"), "S", "", 2),
    ("hey, is full disk encryption on",
     ("cache:disk_usage", "disk", "part:security", "part:storage"), "S", "", 8),
    ("please what is using the memory right now",
     ("cache:memory_usage", "part:resource", "reading"), "", "doing", 2),
]


@pytest.mark.parametrize("text, kinds, asked, what, names", HELD_UNDER_THE_LEAST_MARGIN)
def test_a_class_the_subject_alone_names_stands_under_the_least_margin(text, kinds, asked,
                                                                      what, names):
    assert rc.classify([], text).names is rc.ABSTAIN
    said = rc.classify([], text, rc.Subject(frozenset(kinds), asked, what))
    assert (said.names, said.margin) == (names, rc.SUBJECT_MARGIN)


# READ rows another family names, whose margin the subject's own features
# for the same class would raise: the margin stays the other families'.
LIFTED_BY_THE_SUBJECT = [
    ("CAN YOU TELL ME IS ANYTHING RUNNING IN THE BACKGROUND AT THE MOMENT?",
     ("assistant", "part:run"), "S", "", (2, 1)),
    ("Can you please go ahead and install cmake for me",
     ("assistant", "package", "program"), "A", "", (1, 1)),
    ("CAN YOU TELL ME WHAT IS THE CPU DOING AT THE MOMENT",
     ("assistant", "cache:cpu_info", "part:resource", "reading"), "", "doing", (2, 2)),
]


@pytest.mark.parametrize("text, kinds, asked, what, without", LIFTED_BY_THE_SUBJECT)
def test_the_subject_never_lifts_the_margin_the_other_families_give(text, kinds, asked, what,
                                                                    without):
    alone = rc.classify([], text)
    assert (alone.names, alone.margin) == without
    said = rc.classify([], text, rc.Subject(frozenset(kinds), asked, what))
    assert any(isinstance(f, rc.SubjectFeature) and f.names == without[0] for f in said.fired)
    assert (said.names, said.margin) == without


def test_a_gate_is_returned_whatever_is_named():
    # A READ row of class 2 that no feature names: a gate of the read-only
    # group holds it.
    text = "CAN YOU TELL ME WHAT IS THE SYSTEM DOING NOW?"
    subject = rc.Subject(frozenset({"assistant", "machine", "part:identity", "unit"}), "", "doing")
    said = rc.classify([], text, subject)
    assert said.names is rc.ABSTAIN
    assert [g[:3] for g in said.gates] == [("what-doing", "machine", "")]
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
    # Built in the case: a form that is none of WHAT_FORMS, and no form.
    lambda: rc.Subject(frozenset({"part:security"}), "S", "where"),
    lambda: rc.Subject(frozenset({"part:security"}), "S", None),
])
def test_a_subject_that_is_no_subject_fails_closed(subject):
    if callable(subject):
        subject = subject()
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
    assert (first.names, first.margin) == (8, rc.SUBJECT_MARGIN)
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
