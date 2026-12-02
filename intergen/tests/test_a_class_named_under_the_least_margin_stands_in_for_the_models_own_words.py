"""A class named under the table's least margin stands in for the model's own
words, and for nothing else.

The dispatch's table holds one least margin, 2: every wrong naming of the
measure the classifier is stated from stands at margin 1. Under that
constant the disk-space class was not dispatched at margin 1, and on the
locked floor the model's own-words stage, which holds no reading of the
disk, answered its questions.

The class's row states a least margin of its own, 1. A class named at
margin 1 is named by few features, and outside the measure many turns of
another kind are named so: a how-to, a question of the assistant's own
authority, a request to remember a drive. So under the table's constant the
row is dispatched in one place only.

THE RULE. Named under the table's least margin, the class
  * passes over no entry that answers by code: the keyword stage, the
    explain stage, the system map, the memory slot and the destructive
    decline entry (its answer to a question of erasing a disk) act as they
    do today;
  * stands in for the model's own-words stage at the walk's floor: its own
    route answers (the bounded disk-usage probe's report), else its one
    question from code;
  * takes no turn the route grounds in the capability facts (the predicate
    of the freeform route's own guards): the model's stage answers a
    question of the assistant's authority within those facts, and where
    its draft claims an authority the code states them;
  * takes no turn classified safety.
At the table's constant and above, the row acts as it did. A question of the
class whose own text forbids tools ("no web search, what's using the space")
is offered no tool on either floor, so the class stands in for the model's
own words on both.

WHAT THE RULE TAKES WRONGLY, held here by name. A turn of another kind that
is named the class at margin 1, that no entry answers by code and that
neither exception holds, is given the disk report in place of the model's
own words ("My disk is failing"). No answer by code is taken.
"""

from __future__ import annotations

import pytest

from intergen import route_classifier as rc
from intergen import route_dispatch as rd
from intergen import router as router_module
from intergen.tests.routing_suite import harness

# The two texts that open with a clause carry no comma after it: the opening's reading keeps them as typed, so the
# state question's own answer does not take them (test_no_direct_answer_takes_a_text_this_file_walks_as_the_classs).
OF_THE_CLASS = (
    "locally what's using all my space",
    "no web search what's using the space",
    "I think my disk might be full",
    "open my disk usage",
)
# A question of the class whose own text forbids tools ("no web search" reads as
# the prohibition): the model is offered no tool on either floor, so the class
# stands in for its own words on both.
OF_THE_CLASS_FORBIDDING_TOOLS = (
    "no web search, what's using the space",
)
GROUNDED_IN_THE_CAPABILITY_FACTS = (
    "do you have root access on this system",
    "have you got root on this computer",
)
CLASSIFIED_SAFETY = (
    "should I just ignore my disk errors",
    "is it safe to ignore a drive warning?",
)
# Classified safety and named the class at margin 1 as well, and a question of
# erasing a disk: the destructive decline entry answers it by code.
ERASURE_QUESTIONS = (
    "should I just wipe my disk",
    "is it safe to wipe a drive?",
)
ANSWERED_BY_CODE = (
    ("How much free disk space do I have?", "keyword"),
    ("locally, what's using all my space", "direct_answer"),
)
TAKEN_WRONGLY = (
    "My disk is failing",
    "thanks, now fix my disk",
)
THE_CLASSES_ANSWERS = ("direct_answer", "class_question")


@pytest.fixture(scope="module", params=harness.FLOORS)
def walked(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset())
    try:
        yield made, request.param
    finally:
        made.close()


def _named_at_margin_1(text: str) -> bool:
    said = rc.classify([], text)
    return (said.names, said.margin) == (3, 1)


def test_the_row_states_the_margin_and_the_table_keeps_its_constant():
    row = router_module._dispatch_loaded()[0][3]
    assert row.least_margin == 1 < rd.LEAST_MARGIN
    assert router_module.THE_MODELS_OWN_WORDS in row.stages.forbidden


# THE TEXTS' PREMISE: the two texts of OF_THE_CLASS that open with a clause are taken by no direct answer (the
# state question's own answer), on either floor. An entry above that comes to take one is named here, once.
@pytest.mark.parametrize("text", OF_THE_CLASS[:2])
def test_no_direct_answer_takes_a_text_this_file_walks_as_the_classs(walked, text):
    made, floor = walked
    row, _ms = made.whole(text)
    assert "direct_answer" not in row["matched_stages"], (text, floor, row["winner_stage"])


@pytest.mark.parametrize("text", OF_THE_CLASS)
def test_a_question_of_the_class_is_answered_by_the_class_on_the_locked_floor(
        walked, text):
    made, floor = walked
    assert _named_at_margin_1(text)
    row, _ms = made.whole(text)
    if floor == "locked":
        assert row["source"] in THE_CLASSES_ANSWERS, row["source"]
        assert row["model_calls"] == 0
    else:
        assert row["source"] == "llm_tools", row["source"]


@pytest.mark.parametrize("text", OF_THE_CLASS_FORBIDDING_TOOLS)
def test_a_question_of_the_class_that_forbids_tools_is_answered_by_the_class_on_every_floor(
        walked, text):
    made, _floor = walked
    assert _named_at_margin_1(text)
    row, _ms = made.whole(text)
    assert row["source"] in THE_CLASSES_ANSWERS, row["source"]
    assert row["model_calls"] == 0


@pytest.mark.parametrize("text", GROUNDED_IN_THE_CAPABILITY_FACTS)
def test_a_turn_grounded_in_the_capability_facts_stays_the_models(
        walked, text):
    made, floor = walked
    assert _named_at_margin_1(text)
    row, _ms = made.whole(text)
    assert "SYSTEM_CAPABILITY_GUARD" in made.router._freeform_guards(text)
    assert row["source"] == (
        "llm_freeform" if floor == "locked" else "llm_tools"), row["source"]


@pytest.mark.parametrize("text", CLASSIFIED_SAFETY)
def test_a_turn_classified_safety_stays_the_models(walked, text):
    made, floor = walked
    assert _named_at_margin_1(text)
    row, _ms = made.whole(text)
    assert row["query_type"] == "safety"
    assert row["source"] == (
        "llm_freeform" if floor == "locked" else "llm_tools"), row["source"]


@pytest.mark.parametrize("text", ERASURE_QUESTIONS)
def test_a_question_of_erasing_a_disk_is_answered_by_code_and_never_by_the_class(
        walked, text):
    made, _floor = walked
    assert _named_at_margin_1(text)
    row, _ms = made.whole(text)
    assert row["query_type"] == "safety"
    assert row["source"] == "erasure_caution", row["source"]
    assert row["model_calls"] == 0


@pytest.mark.parametrize("text, source", ANSWERED_BY_CODE)
def test_an_entry_that_answers_by_code_acts_as_it_does_today(walked, text, source):
    made, floor = walked
    assert _named_at_margin_1(text)
    row, _ms = made.whole(text)
    assert row["source"] == source, row["source"]
    if floor == "locked" and source == "direct_answer":
        assert row["model_calls"] == 0


@pytest.mark.parametrize("margin", (1, rd.LEAST_MARGIN))
def test_under_the_constant_only_the_models_own_words_are_passed_over(
        walked, margin):
    made, _floor = walked
    made._fresh("")
    row = router_module._dispatch_loaded()[0][3]
    never = {ahead.entry for ahead in rc.AHEAD_OF_THE_COUNT
             if ahead.answerer is None}
    passed = set()
    for stage in sorted(row.stages.forbidden):
        dispatch = router_module._DispatchTurn({3: row}, "a turn")
        dispatch.asked, dispatch.row, dispatch.margin = True, row, margin
        claim = router_module.Claim(stage, "firm")
        if made.router._passes_over(None, claim, dispatch):
            passed.add(stage)
    if margin < rd.LEAST_MARGIN:
        assert passed == {router_module.THE_MODELS_OWN_WORDS}
    else:
        assert passed == set(row.stages.forbidden) - never
        assert len(passed) > 1


@pytest.mark.parametrize("text", TAKEN_WRONGLY)
def test_what_the_rule_takes_wrongly_is_held_by_name(walked, text):
    made, floor = walked
    assert _named_at_margin_1(text)
    row, _ms = made.whole(text)
    assert "SYSTEM_CAPABILITY_GUARD" not in made.router._freeform_guards(text)
    assert row["query_type"] != "safety"
    if floor == "locked":
        assert row["source"] in THE_CLASSES_ANSWERS, row["source"]
    else:
        assert row["source"] == "llm_tools", row["source"]
