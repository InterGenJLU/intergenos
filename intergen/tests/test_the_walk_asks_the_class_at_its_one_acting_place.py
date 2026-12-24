"""The ladder's walk asks the dispatch before an entry acts, and the
disk-space class alone is dispatched as the table stands.

intergen/router.py reads the dispatch's table (intergen/route_dispatch.py) at
the walk's one acting place. These cases hold what the walk does with it, on
the router of the routing suite's harness:

* AS THE TABLE STANDS the disk-space class alone is dispatched. With every
  row marked no class is, the walk asks none, and the classifier is never
  called;
* THE TABLE IS CHECKED WHEN IT IS LOADED, once a process, and by the first
  router that is made. A table that fails, or a check that raises, is ONE
  line at error level that names the row and the reason; it is marked on
  every turn's decision path, and the walk answers as it stands;
* WITH A CLASS SWITCHED ON (a table handed in here, never the package's): the
  class is asked once a turn; an entry its row does not allow is passed over
  with the reason on the path; an entry ahead of the count is never passed
  over and asks no class; a class below its row's margin, a marked class and
  a turn the destructive decline claims dispatch nothing;
* THE CLOSED SIDE, one case a failure: a classifier or a claim function that
  raises, a class the table does not hold, an answer that is no
  classification: NO CLASS, in the log and on the path, and the walk as it
  stands;
* AT THE FLOOR a dispatched class with no answer its row allows is answered
  by its own route, run at the walk's one acting place as the dispatch's own
  act: the disk-space class by the bounded disk-usage probe, where the
  toolless model answered. A class with no route, and a route that gives no
  answer, are asked one question from code, and no tool is called;
* AN ENTRY PASSED OVER COMMITS WHAT IT OWES THE ENTRIES BELOW IT: the walk
  commits its claim's declining, and every claim whose act sets a reading
  the entries share names that reading there;
* AN ACCEPTED STAGED ACT RUNS AHEAD OF THE DECLINE'S ROW with every class
  switched on: the two staged removals of the classifier's own cases, the
  package's after the plain yes its held reply asks for.
"""

from __future__ import annotations

import ast
import inspect
import logging
import re
import sys
import textwrap

import pytest

from intergen import glass
from intergen import route_classifier as rc
from intergen import route_dispatch as rd
from intergen import router
from intergen.tests.routing_suite import harness
from intergen.tests.test_the_classifier_counts_a_pair_and_decides_a_claimed_turn_first import (
    STAGED_REMOVALS,
    answer_then_run,
)

DISK = "what is taking up the most space on my disk"        # class 3, margin 7
LEAST = "what takes the space"                               # class 3, margin 2
AT_ONE = "how much disk space do i have left"               # class 3, margin 1
BELOW = "running processes"                                 # class 2, margin 1
MARKED = "remove htop and roll back the last update"         # class 7, margin 3
DECLINED = "format my disk and show what takes the most disk space"
PLAIN = "what time is it"                                    # no class
# Class 3 at the least margin or more; no entry its row allows answers it,
# and with no class dispatched the toolless model does.
TOOLLESS = "curious what's taking up the disk space right now"
# After a turn, a request of class 3 (margin 8) that the follow-up's entry
# claims for a re-entry: the class's row does not allow that entry.
EARLIER = "what time is it"
CARRIED = "try the command du, what takes up the space on my drive"
# The same request with "run" names the command it asks to run: it refers to
# nothing said before it, and the follow-up's entry claims nothing of it.
NAMES_ITS_OWN = "run the command du, what takes up the space on my drive"
# An identity question inside a request of class 3 (margin 9): the identity
# entry claims it, and the class's row does not allow that entry.
NAMED = "what is your name, you show what takes up the space on my drive"
# As typed class 1 at margin 1; as the entries read it, its opening taken
# off by the walk, no feature fires.
FRAMED = "go ahead and install neovim and nodejs"
AHEAD = {row.entry for row in rc.AHEAD_OF_THE_COUNT}
NOT_ASKED = "the dispatch could not ask the class of a turn and no class is dispatched on it: "
NOT_LOADED = "the dispatch's table failed its check and no class is dispatched: "
# The walk's own loader: a case may hand the walk another in its place.
LOADED = router._dispatch_loaded


@pytest.fixture(scope="module")
def walked():
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, "locked", frozenset())
    try:
        yield made
    finally:
        made.close()


@pytest.fixture(autouse=True)
def _the_table_is_loaded_afresh():
    LOADED.cache_clear()
    yield
    LOADED.cache_clear()


@pytest.fixture
def path(monkeypatch):
    """Every entry written to a decision path, as (section, fields)."""
    written, real = [], glass.path_entry

    def entry(section, **fields):  # noqa: ANN001, ANN003
        written.append((section, fields))
        return real(section, **fields)

    monkeypatch.setattr(glass, "path_entry", entry)
    return written


def _switched_on(monkeypatch, *numbers, **changes) -> dict:  # noqa: ANN001, ANN002, ANN003
    """The table as it stands with the marks of ``numbers`` taken off, each
    with ``changes``, handed to the walk as the table it loaded."""
    rows = {row.number: (row._replace(mark=None, **changes)
                         if row.number in numbers else row) for row in rd.TABLE}
    monkeypatch.setattr(router, "_dispatch_loaded", lambda: (rows, None))
    return rows


def _all_marked(monkeypatch) -> None:  # noqa: ANN001
    """The table with every row marked, handed to the walk as the table it
    loaded."""
    rows = {row.number: row._replace(mark=rd.NOT_DISPATCHING)
            for row in rd.TABLE}
    monkeypatch.setattr(router, "_dispatch_loaded", lambda: (rows, None))


def _turn(text: str):  # noqa: ANN202
    return router._LadderTurn(text, decide_only=True, review_callback=None)


def _acts(monkeypatch, walker) -> list:  # noqa: ANN001
    """The stage of every claim the walk runs the act of, in order; for a
    claim that is no entry's, the kind of its act."""
    acted, real = [], walker._act

    def act(turn, claim):  # noqa: ANN001
        acted.append(claim.stage or claim.act[0])
        return real(turn, claim)

    monkeypatch.setattr(walker, "_act", act)
    return acted


def _errors(caplog) -> list:  # noqa: ANN001
    return [record.getMessage() for record in caplog.records
            if record.name == "intergen.router" and record.levelname == "ERROR"]


def _broken(*numbers: int) -> tuple:
    return tuple(row._replace(mark="OFF") if row.number in numbers else row
                 for row in rd.TABLE)


def _answered(walker, text: str) -> tuple:  # noqa: ANN001
    walker.reset_conversation_state()
    result = walker.route(text, decide_only=True)
    return result.source, result.handled


def test_as_the_table_stands_the_disk_space_class_alone_is_dispatched(walked):
    assert sys.modules[type(walked.router).__module__] is router
    assert router.LADDER_ROUTES == ("disk_usage_probe",)
    rows, fault = router._dispatch_loaded()
    assert fault is None and sorted(rows) == list(range(1, 11))
    assert [number for number, row in sorted(rows.items())
            if row.mark is None] == [3]
    walker, dispatched = walked.router, {}
    for text in (DISK, MARKED, PLAIN):
        row, margin = walker._class_of_the_turn(
            _turn(text), walker._dispatch_for_the_turn(text))
        dispatched[text] = (row.number if row is not None else None, margin)
    assert dispatched == {DISK: (3, 7), MARKED: (None, 0), PLAIN: (None, 0)}


def test_glass_records_the_class_choice_margin_and_dispatch_verdict(
        walked, monkeypatch):
    captured = []
    monkeypatch.setattr(glass, "emit", lambda phase, event, **kw:
                        captured.append((phase, event, kw.get("detail", {}))))
    for text in (DISK, MARKED, PLAIN):
        walked.router._class_of_the_turn(
            _turn(text), walked.router._dispatch_for_the_turn(text))
    choices = [detail for phase, event, detail in captured
               if (phase, event) == ("decision", "classifier_choice")]
    assert [(row["choice"], row["margin"], row["dispatched"])
            for row in choices] == [
                (3, 7, True), (7, 3, False), (None, 0, False)]


def test_classification_keeps_its_result_if_the_new_glass_row_cannot_write(
        walked, monkeypatch):
    def fails(*_args, **_kwargs):
        raise OSError("glass unavailable")

    monkeypatch.setattr(glass, "emit", fails)
    row, margin = walked.router._class_of_the_turn(
        _turn(DISK), walked.router._dispatch_for_the_turn(DISK))
    assert (row.number, margin) == (3, 7)


def test_with_every_row_marked_no_class_is_dispatched_and_the_walk_asks_none(
        walked, monkeypatch, path):
    _all_marked(monkeypatch)
    assert walked.router._dispatch_for_the_turn(DISK) is None

    def never(*_args, **_kwargs):  # noqa: ANN002, ANN003
        raise AssertionError("the classifier was asked")

    monkeypatch.setattr(rc, "classify", never)
    for text in (DISK, MARKED, PLAIN):
        assert _answered(walked.router, text)[0]
    assert not [fields for _section, fields in path
                if fields.get("screen") in ("dispatch", "dispatch_table")]


@pytest.mark.parametrize("numbers, fault", [
    ((3,), "the row of class 3: 'OFF' is no mark"),
    ((3, 5), "the row of class 3: 'OFF' is no mark (and 1 more)"),
])
def test_a_table_that_fails_its_check_is_one_error_line_naming_the_row_and_the_reason(
        monkeypatch, caplog, numbers, fault):
    monkeypatch.setattr(rd, "TABLE", _broken(*numbers))
    with caplog.at_level(logging.ERROR, logger="intergen.router"):
        first, again = router._dispatch_loaded(), router._dispatch_loaded()
    assert first == again == (None, fault)
    assert _errors(caplog) == [NOT_LOADED + fault]


def test_a_check_that_raises_is_the_closed_side_and_as_loud(monkeypatch, caplog):
    def raises(*_args, **_kwargs):  # noqa: ANN002, ANN003
        raise RuntimeError("no table")

    monkeypatch.setattr(rd, "faults", raises)
    fault = "the table: its check raised RuntimeError: no table"
    with caplog.at_level(logging.ERROR, logger="intergen.router"):
        assert router._dispatch_loaded() == (None, fault)
    assert _errors(caplog) == [NOT_LOADED + fault]


def test_the_first_router_that_is_made_loads_the_table(monkeypatch, caplog):
    monkeypatch.setattr(rd, "TABLE", _broken(3))
    with caplog.at_level(logging.ERROR, logger="intergen.router"):
        made = harness.Harness(harness.OWN_TREE, "locked", frozenset())
        made.close()
    assert _errors(caplog) == [NOT_LOADED + "the row of class 3: 'OFF' is no mark"]


def test_a_failed_table_is_marked_on_every_turns_path_and_the_walk_is_as_it_stands(
        walked, monkeypatch, path):
    before = _answered(walked.router, PLAIN)
    fault = "the row of class 3: 'OFF' is no mark"
    monkeypatch.setattr(router, "_dispatch_loaded", lambda: (None, fault))
    for _turn_number in range(2):
        del path[:]
        assert _answered(walked.router, PLAIN) == before
        marks = [fields for section, fields in path
                 if section == "screens" and fields.get("screen") == "dispatch_table"]
        assert marks and all(mark == {"screen": "dispatch_table", "verdict": "failed",
                                      "fault": fault} for mark in marks)


@pytest.mark.parametrize("ahead", rc.AHEAD_OF_THE_COUNT,
                         ids=lambda row: f"{row.entry}-{row.answerer}")
def test_an_entry_ahead_of_the_count_is_never_passed_over_and_asks_no_class(
        walked, monkeypatch, ahead):
    _switched_on(monkeypatch, *range(1, 11),
                 stages=rd.Pair(frozenset(), frozenset()))
    dispatch = walked.router._dispatch_for_the_turn(DISK)
    claim = router.Claim(ahead.entry, "firm", answerer=ahead.answerer or "code",
                         act=("bare_reply",))
    assert walked.router._passes_over(_turn(DISK), claim, dispatch) is False
    assert dispatch.asked is False


def test_the_follow_ups_other_claims_stand_in_the_count(walked, monkeypatch):
    _switched_on(monkeypatch, 3, stages=rd.Pair(frozenset(), frozenset()))
    dispatch = walked.router._dispatch_for_the_turn(DISK)
    claim = router.Claim("follow_up_action", "conditional", answerer="re-entry",
                         gates=router.LADDER_GATES, act=("follow_up_re_entry",))
    assert walked.router._passes_over(_turn(DISK), claim, dispatch) is True
    assert dispatch.asked is True


def test_an_entry_the_row_does_not_allow_is_passed_over_with_the_reason_on_the_path(
        walked, monkeypatch, path):
    rows = _switched_on(monkeypatch, 3)
    assert "explain" in rows[3].stages.forbidden
    assert "keyword" in rows[3].stages.allowed
    assert "direct_answer" in rows[3].stages.allowed
    assert "identity" not in rows[3].stages.allowed | rows[3].stages.forbidden
    asked, real = [], rc.classify

    def classify(claims, text=None):  # noqa: ANN001
        asked.append(text)
        return real(claims, text)

    monkeypatch.setattr(rc, "classify", classify)
    walker, turn = walked.router, _turn(DISK)
    dispatch = walker._dispatch_for_the_turn(DISK)
    passed = {}
    with glass.route_path():
        for stage in ("explain", "keyword", "direct_answer", "identity",
                      "keyword"):
            claim = router.Claim(stage, "firm", answerer="code", act=("bare_reply",))
            passed[stage] = walker._passes_over(turn, claim, dispatch)
    assert passed == {"explain": True, "keyword": False,
                      "direct_answer": False, "identity": True}
    assert asked == [DISK]
    assert (dispatch.row.number, dispatch.margin) == (3, 7)
    reason = "class 3 is dispatched at margin 7 and its row does not allow this entry"
    assert [(fields["stage"], fields["outcome"], fields["reason"])
            for section, fields in path if section == "ladder"] == [
        ("explain", "skipped", reason), ("identity", "skipped", reason)]


def test_the_class_is_asked_on_the_turns_text_as_it_was_typed(walked, monkeypatch):
    # The walk's opening rewrites the text its entries read; the classifier's
    # table is measured on the text as typed.
    as_read = walked.router._semantic._normalize_input(
        router.strip_command_frame(FRAMED))
    assert as_read == "install neovim and nodejs"
    assert rc.classify([], FRAMED)[:2] == (1, 1)
    assert rc.classify([], as_read).names is None
    _switched_on(monkeypatch, 3)
    asked, real = [], rc.classify

    def classify(claims, text=None):  # noqa: ANN001
        asked.append(text)
        return real(claims, text)

    monkeypatch.setattr(rc, "classify", classify)
    assert _answered(walked.router, FRAMED)[0]
    assert asked and set(asked) == {FRAMED}


def test_an_entry_the_path_does_not_record_is_passed_over_with_a_screen_entry(
        walked, monkeypatch, path):
    _switched_on(monkeypatch, 3)
    walker = walked.router
    claim = router.Claim(None, "firm", answerer="code", act=("bare_reply",))
    with glass.route_path():
        assert walker._passes_over(_turn(DISK), claim,
                                   walker._dispatch_for_the_turn(DISK)) is True
    assert path == [("screens", {
        "screen": "dispatch", "verdict": "passed_over",
        "reason": "class 3 is dispatched at margin 7 and its row does not allow this entry"})]


@pytest.mark.parametrize("text, on, dispatched", [
    (DISK, (3,), (3, 7)),
    (LEAST, (3,), (3, 2)),
    (AT_ONE, (3,), (3, 1)),
    (BELOW, (2,), (None, 0)),
    (MARKED, (3,), (None, 0)),
    (MARKED, (3, 7), (7, 3)),
    (DECLINED, (3, 9), (None, 0)),
    (PLAIN, (3,), (None, 0)),
])
def test_a_class_is_dispatched_without_its_mark_and_at_the_least_margin(
        walked, monkeypatch, text, on, dispatched):
    _switched_on(monkeypatch, *on)
    walker = walked.router
    assert (walker._claim_destructive_decline(_turn(text)).outcome
            == ("firm" if text == DECLINED else "none"))
    row, margin = walker._class_of_the_turn(_turn(text), walker._dispatch_for_the_turn(text))
    assert (row.number if row is not None else None, margin) == dispatched
    assert rd.LEAST_MARGIN == 2


def _raises(*_args, **_kwargs):  # noqa: ANN002, ANN003
    raise ValueError("no count")


ONE_FAILURE = {
    "the classifier raises": (
        lambda patch, walker, rows: patch.setattr(rc, "classify", _raises),
        "ValueError: no count"),
    "the decline's claim function raises": (
        lambda patch, walker, rows: patch.setattr(
            walker, "_claim_destructive_decline", _raises),
        "ValueError: no count"),
    "the classifier names a class the table does not hold": (
        lambda patch, walker, rows: rows.pop(3), "KeyError: 3"),
    "the classifier's answer is no classification": (
        lambda patch, walker, rows: patch.setattr(
            rc, "classify", lambda claims, text=None: None),
        "AttributeError: 'NoneType' object has no attribute 'names'"),
}


@pytest.mark.parametrize("failure", sorted(ONE_FAILURE))
def test_a_failure_reads_as_no_class_in_the_log_and_on_the_path(
        walked, monkeypatch, caplog, path, failure):
    walker = walked.router
    before = _answered(walker, DISK)
    rows = _switched_on(monkeypatch, 3, 5)
    breaks, fault = ONE_FAILURE[failure]
    breaks(monkeypatch, walker, rows)
    del path[:]
    with caplog.at_level(logging.ERROR, logger="intergen.router"), glass.route_path():
        assert walker._class_of_the_turn(
            _turn(DISK), walker._dispatch_for_the_turn(DISK)) == (None, 0)
    assert _errors(caplog) == [NOT_ASKED + fault]
    assert path == [("screens", {"screen": "dispatch", "verdict": "failed",
                                 "fault": fault})]
    assert _answered(walker, DISK) == before


def test_with_a_class_dispatched_only_its_allowed_entries_and_those_ahead_act(
        walked, monkeypatch):
    rows = _switched_on(monkeypatch, 3)
    acted = _acts(monkeypatch, walked.router)
    for text in (DISK, TOOLLESS):
        assert _answered(walked.router, text) == ("direct_answer", True)
    assert "direct_answer" in acted and acted[-1] == "class_floor"
    assert set(acted) <= rows[3].stages.allowed | AHEAD | {"class_floor"}


def _at_the_floor(walked, monkeypatch, text: str):  # noqa: ANN001, ANN202
    """One turn routed with the acts recorded: the result and the acts."""
    walker = walked.router
    acted = _acts(monkeypatch, walker)
    walker.reset_conversation_state()
    del walked.calls[:]
    return walker.route(text, decide_only=True), acted


def test_at_the_floor_a_class_with_no_route_is_asked_one_question_from_code(
        walked, monkeypatch, path):
    _switched_on(monkeypatch, 3, stages=rd.Pair(frozenset(), frozenset()),
                 route=None)
    result, acted = _at_the_floor(walked, monkeypatch, DISK)
    assert (result.source, result.handled, result.text) == (
        "class_question", True, router._CLASS_QUESTION)
    assert result.text.count("?") == 1
    assert walked.calls == []
    assert acted[-1] == "class_floor" and set(acted[:-1]) <= AHEAD
    assert ("screens", {
        "screen": "dispatch", "verdict": "question",
        "reason": "class 3 has no answer its row allows and no route of its own",
    }) in path


def test_at_the_floor_the_disk_space_class_is_answered_by_its_own_route(
        walked, monkeypatch, path):
    walker = walked.router
    # THE CONTROL: with no class dispatched the toolless model answers.
    with monkeypatch.context() as marked:
        _all_marked(marked)
        assert _answered(walker, TOOLLESS) == ("llm_freeform", False)
    row, margin = walker._class_of_the_turn(
        _turn(TOOLLESS), walker._dispatch_for_the_turn(TOOLLESS))
    assert row.number == 3 and margin >= rd.LEAST_MARGIN
    assert row.route == "disk_usage_probe"
    del path[:]
    result, acted = _at_the_floor(walked, monkeypatch, TOOLLESS)
    link = result.answer_linkage
    assert (result.source, result.handled, link.kind, link.renderer) == (
        "direct_answer", True, "code", "disk_usage_probe")
    assert result.text and walked.calls == []
    assert acted[-1] == "class_floor"
    assert set(acted[:-1]) <= row.stages.allowed | AHEAD
    passed = f"class 3 is dispatched at margin {margin} and its row does not allow this entry"
    assert ("llm_freeform", "skipped", passed) in [
        (fields.get("stage"), fields.get("outcome"), fields.get("reason"))
        for section, fields in path if section == "ladder"]
    assert ("screens", {
        "screen": "dispatch", "verdict": "own_route", "route": "disk_usage_probe",
        "reason": "class 3 has no answer its row allows above the floor",
    }) in path


def test_where_the_route_gives_no_answer_the_floor_asks_its_one_question(
        walked, monkeypatch, path):
    def cannot_read(*_args, **_kwargs):  # noqa: ANN002, ANN003
        raise OSError("the probe cannot read")

    monkeypatch.setattr(router._disk_usage, "answer", cannot_read)
    result, acted = _at_the_floor(walked, monkeypatch, TOOLLESS)
    assert (result.source, result.handled, result.text) == (
        "class_question", True, router._CLASS_QUESTION)
    assert walked.calls == [] and acted[-1] == "class_floor"
    assert ("screens", {
        "screen": "dispatch", "verdict": "question",
        "reason": "class 3 has no answer its row allows and its own route "
                  "disk_usage_probe gave none",
    }) in path


def test_an_entry_passed_over_commits_what_it_owes_the_entries_below(
        walked, monkeypatch, path):
    """Where the check passes over an entry that claims, the walk commits
    the claim's declining as it does for an entry that does not claim: a
    reading of the turn that this entry alone sets is set for the entries
    below it. Here the follow-up's entry claims a re-entry, the row of the
    turn's class does not allow it, and the explain entry reads the turn's
    carried subject next."""
    walker = walked.router
    walker.reset_conversation_state()
    assert walker.route(EARLIER, decide_only=True).handled
    assert rc.classify([], CARRIED)[:2] == (3, 8)
    claimed, read, real_claim, real_explain = [], [], walker._claim_follow_up_action, walker._claim_explain

    def follow_up(turn):  # noqa: ANN001
        claimed.append(real_claim(turn))
        return claimed[-1]

    def explain(turn):  # noqa: ANN001
        read.append(turn.carried_subject)
        return real_explain(turn)

    monkeypatch.setattr(walker, "_claim_follow_up_action", follow_up)
    monkeypatch.setattr(walker, "_claim_explain", explain)
    acted = _acts(monkeypatch, walker)
    del path[:]
    result = walker.route(CARRIED, decide_only=True)
    assert [(claim.outcome, claim.answerer) for claim in claimed] == [
        ("conditional", "re-entry")]
    assert "follow_up_action" not in acted
    assert ("follow_up_action", "skipped") in [
        (fields.get("stage"), fields.get("outcome"))
        for section, fields in path if section == "ladder"]
    assert read == [dict(claimed[0].declining)["turn:carried_subject"]]
    assert result.source and result.text


@pytest.mark.parametrize("text", [
    NAMES_ITS_OWN, NAMES_ITS_OWN.replace("the command ", "")])
def test_a_request_to_run_the_command_it_names_refers_to_nothing_before_it(
        walked, monkeypatch, text):
    """After an earlier turn "run the command du, ..." goes the way of "run
    du, ...": the follow-up's entry claims nothing of it, and the split takes
    its two clauses, the command and the question."""
    walker = walked.router
    walker.reset_conversation_state()
    assert walker.route(EARLIER, decide_only=True).handled
    assert rc.classify([], text)[:2] == (3, 8)
    claimed, real_claim = [], walker._claim_follow_up_action

    def follow_up(turn):  # noqa: ANN001
        claimed.append(real_claim(turn))
        return claimed[-1]

    monkeypatch.setattr(walker, "_claim_follow_up_action", follow_up)
    acted = _acts(monkeypatch, walker)
    result = walker.route(text, decide_only=True)
    assert [(claim.outcome, claim.answerer) for claim in claimed] == [
        ("none", None)]
    assert acted == ["decomposed"] and result.source == "decomposed"


def test_an_identity_question_inside_a_turn_of_the_class_leaves_no_reading_unset(
        walked, monkeypatch):
    """The identity entry claims the turn and the row of the turn's class
    does not allow it: the reading of the turn that entry alone sets is set
    for the state-question guard below it. The row handed in here does not
    allow the direct answer either, whose probe would answer this turn
    first: the row the class had before it was switched on."""
    walker = walked.router
    assert rc.classify([], NAMED)[:2] == (3, 9)
    stages = rd.TABLE[2].stages
    assert rd.TABLE[2].number == 3 and "direct_answer" in stages.allowed
    _switched_on(monkeypatch, 3, stages=rd.Pair(
        stages.allowed - {"direct_answer"},
        stages.forbidden | {"direct_answer"}))
    read, real = [], walker._claim_state_question_guard

    def guard(turn):  # noqa: ANN001
        read.append(turn.lower_input)
        return real(turn)

    monkeypatch.setattr(walker, "_claim_state_question_guard", guard)
    acted = _acts(monkeypatch, walker)
    walker.reset_conversation_state()
    result = walker.route(NAMED, decide_only=True)
    assert "identity" not in acted
    assert read and all(isinstance(value, str) and value for value in read)
    assert result.source and result.text


def module_string_constants() -> dict:
    """The string constants the router's module assigns at its top level, by
    name, read from the source."""
    tree = ast.parse(inspect.getsource(router))
    return {target.id: node.value.value for node in tree.body
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
            for target in node.targets if isinstance(target, ast.Name)}


def named_act(claim: ast.Call, constants: dict) -> "str | None":
    """The act a Claim names, read from the source: the first element of its
    act, a string constant or a module constant that holds one. None where
    the claim names no act. THE CLOSED SIDE: an act named in any other form
    FAILS the case that asks, since a claim this reader cannot follow would
    stand unread and the case would pass over it in silence."""
    act = {keyword.arg: keyword.value for keyword in claim.keywords}.get("act")
    if act is None:
        return None
    first = act.elts[0] if isinstance(act, ast.Tuple) and act.elts else None
    if isinstance(first, ast.Constant) and isinstance(first.value, str):
        return first.value
    if isinstance(first, ast.Name) and isinstance(constants.get(first.id), str):
        return constants[first.id]
    raise AssertionError("a claim names its act in a form the case cannot "
                         f"read: {ast.unparse(act)}")


def test_the_source_reader_resolves_a_module_constant_and_fails_on_a_form_it_cannot_read():
    def claim(text: str) -> ast.Call:
        return ast.parse(text).body[0].value

    assert named_act(claim('Claim("entry", act=("kind", 1))'), {}) == "kind"
    assert named_act(claim('Claim("entry", act=(KIND, 1))'), {"KIND": "kind"}) == "kind"
    assert named_act(claim('Claim("entry")'), {"KIND": "kind"}) is None
    for unread in ('Claim("entry", act=(KIND, 1))', 'Claim("entry", act=acting)',
                   'Claim("entry", act=(self.kind, 1))', 'Claim("entry", act=())'):
        with pytest.raises(AssertionError, match="cannot read"):
            named_act(claim(unread), {})
    assert module_string_constants()


def test_a_claim_names_in_its_declining_every_shared_reading_its_act_sets():
    """A reading the entries share is one a claim's declining names. Every
    such reading that an entry's act sets is named in the declining of each
    claim that names that act, unless the claim stands ahead of the count
    and is never passed over (the memory slot's two entries named what they
    owe before they stood there, and stay held to it): an entry the dispatch
    passes over leaves no reading unset, or as it stood, for the entries
    below it."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(router.ConversationRouter)))
    source = ast.unparse(tree)
    shared = set(re.findall(r"'((?:turn|conv|note):[a-z_]+)'", source))
    assert {"turn:carried_subject", "turn:lower_input", "turn:route_compound_whole",
            "turn:forget_in_compound", "conv:pending_referent_gap",
            "conv:pending_memory_offer", "note:_last_semantic_score"} <= shared
    owners = {"turn": "turn:", "self._conv": "conv:", "self": "note:"}
    sets: dict = {}
    for fn in ast.walk(tree):
        if not (isinstance(fn, ast.FunctionDef) and fn.name.startswith("_act_")):
            continue
        kind = fn.name[len("_act_"):]
        for node in ast.walk(fn):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Attribute):
                        name = owners.get(ast.unparse(target.value), "?") + target.attr
                        if name in shared:
                            sets.setdefault(kind, set()).add(name)
            elif isinstance(node, ast.Call) and ast.unparse(node.func) == "self._set_readings":
                sets.setdefault(kind, set()).add("owed")
    ahead = {(row.entry, row.answerer) for row in rc.AHEAD_OF_THE_COUNT}
    constants = module_string_constants()
    checked = set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "Claim"):
            continue
        keywords = {keyword.arg: keyword.value for keyword in node.keywords}
        named_kind = named_act(node, constants)
        if named_kind not in sets:
            continue
        stage = node.args[0].value if node.args else None
        answerer = getattr(keywords.get("answerer"), "value", None)
        if (((stage, answerer) in ahead or (stage, None) in ahead)
                and stage not in ("forget_in_compound", "memory")):
            continue
        named = ast.unparse(keywords["declining"]) if "declining" in keywords else ""
        for name in sorted(sets[named_kind]):
            assert (name if name == "owed" else f"'{name}'") in named, (
                stage, named_kind, name)
        checked.add(named_kind)
    # The referent gap's act sets no shared reading: the turn's opening takes
    # the pending question from the conversation, so only the very next turn
    # answers it, and the act clears nothing.
    assert {"forget_declined", "follow_up_re_entry", "follow_up_ask_once",
            "clause_re_entry", "identity_answer", "how_to_answer",
            "model_explanation", "assistant_template_answer",
            "semantic_route"} <= checked, sorted(checked)
    # The memory entry's act reaches the offer slot through the store's own
    # setter: its three claims that claim name the lapsed offer.
    assert source.count("declining=lapsed") == 3


def test_the_dispatchs_act_is_its_own_table_and_any_other_kind_is_refused(walked):
    assert router.DISPATCH_ACTS == ("class_floor", "kind_route")
    assert not set(router.DISPATCH_ACTS) & set(router.LADDER_ACTS)
    assert {name for name in vars(router.ConversationRouter)
            if name.startswith("_dispatch_act_")} == {
        f"_dispatch_act_{kind}" for kind in router.DISPATCH_ACTS}
    claim = router.Claim(None, "firm", answerer="code", act=("class_ceiling",))
    with pytest.raises(ValueError, match="names an act outside the table"):
        walked.router._act(_turn(DISK), claim)


@pytest.mark.parametrize("kind", sorted(STAGED_REMOVALS))
def test_an_accepted_staged_act_runs_ahead_of_the_declines_row(
        walked, monkeypatch, kind):
    offer, reply, _declines, call, held = STAGED_REMOVALS[kind]
    _switched_on(monkeypatch, *range(1, 11))
    walker = walked.router
    walker.reset_conversation_state()
    walker._conv.pending_action_offer = offer
    del walked.calls[:]
    answer_then_run(walked, reply, held)
    assert walked.calls == [call] and walker._conv.pending_action_offer is None
